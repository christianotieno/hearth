"""Home network for the personal control room: the router's traffic, uptime and connection over UPnP
(no admin password needed), latency to the router and to the internet, the public IP, and how many
devices this Mac can see on the network.

A background sampler reads the router every minute: speeds come from the change in its byte counters,
and each day's download and upload totals are added up in the metrics table.
"""

import asyncio
import re
import socket
import subprocess
import time
from collections import deque

import httpx

WAN_IF = "urn:schemas-upnp-org:service:WANCommonInterfaceConfig:1"
WAN_IP = "urn:schemas-upnp-org:service:WANIPConnection:1"
COUNTER = 2 ** 32  # MiniUPnPd's byte counters are 32-bit and wrap at 4 GiB
SAMPLE_EVERY = 60
KEEP = 24 * 60     # a day of one-minute samples


def local_addresses() -> list[str]:
    """This Mac's addresses on Ethernet and Wi-Fi. The search has to leave through one of them:
    with Tailscale or OrbStack running, the default route for multicast can point elsewhere."""
    out = []
    for i in range(6):
        try:
            ip = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", f"en{i}"], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            continue
        if ip:
            out.append(ip)
    return out


def discover(timeout: float = 3) -> str | None:
    """The router's UPnP description URL, found with an SSDP search on each local interface."""
    msg = "\r\n".join(["M-SEARCH * HTTP/1.1", "HOST: 239.255.255.250:1900", 'MAN: "ssdp:discover"', "MX: 2",
                       "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1", "", ""]).encode()
    for ip in local_addresses() or [None]:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            if ip:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
            s.sendto(msg, ("239.255.255.250", 1900))
            try:
                data, _ = s.recvfrom(4096)
            except socket.timeout:
                continue
        m = re.search(r"(?im)^location:\s*(\S+)", data.decode(errors="replace"))
        if m:
            return m.group(1)
    return None


def soap_body(service: str, action: str) -> str:
    return (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            f's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:{action} xmlns:u="{service}"/></s:Body></s:Envelope>')


def counter_delta(new: int, old: int) -> int:
    return new - old if new >= old else new + COUNTER - old


async def ping(host: str) -> dict | None:
    """Average round trip, jitter and loss over three quick pings."""
    proc = await asyncio.create_subprocess_exec("/sbin/ping", "-c", "3", "-i", "0.2", "-t", "4", "-q", host,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out = (await proc.communicate())[0].decode()
    loss = re.search(r"([\d.]+)% packet loss", out)
    rtt = re.search(r"= [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms", out)
    if not loss:
        return None
    return {"ms": float(rtt.group(1)) if rtt else None, "jitter": float(rtt.group(2)) if rtt else None, "loss": float(loss.group(1))}


def devices_seen() -> int | None:
    """Devices that answered on the local network recently, from this Mac's ARP table. None when
    macOS hides the table from this process (an empty table can't be right: the router is always in it)."""
    try:
        out = subprocess.run(["/usr/sbin/arp", "-an"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    macs = {m for m in re.findall(r"at ([0-9a-f:]{11,17}) on en\d", out) if m != "ff:ff:ff:ff:ff:ff" and not m.startswith("1:0:5e")}
    return len(macs) or None


class Network:
    def __init__(self, store, transport: httpx.AsyncBaseTransport | None = None):
        self.store = store
        self.transport = transport
        self.samples: deque = deque(maxlen=KEEP)
        self.desc: dict | None = None  # model and control URLs, found once
        self.public: tuple[float, dict] | None = None
        self.last: dict | None = None

    async def _describe(self, client: httpx.AsyncClient) -> dict | None:
        if self.desc:
            return self.desc
        location = await asyncio.to_thread(discover)
        if not location:
            return None
        xml = (await client.get(location, timeout=5)).text
        base = re.match(r"https?://[^/]+", location).group(0)
        controls = dict(re.findall(r"<serviceType>([^<]*)</serviceType>.*?<controlURL>([^<]*)</controlURL>", xml, re.S))
        model = re.search(r"<modelName>([^<]*)</modelName>", xml)
        maker = re.search(r"<manufacturer>([^<]*)</manufacturer>", xml)
        self.desc = {"base": base, "controls": controls, "model": " ".join(x.group(1) for x in (maker, model) if x)}
        return self.desc

    async def _soap(self, client: httpx.AsyncClient, service: str, action: str) -> dict:
        url = self.desc["base"] + self.desc["controls"][service]
        res = await client.post(url, content=soap_body(service, action), timeout=5,
                                headers={"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{service}#{action}"'})
        return dict(re.findall(r"<(New\w+)>([^<]*)</\1>", res.text))

    async def _public_ip(self, client: httpx.AsyncClient) -> dict:
        """Cloudflare's trace page names the address the internet sees, every 10 minutes at most."""
        if self.public and time.time() - self.public[0] < 600:
            return self.public[1]
        try:
            text = (await client.get("https://1.1.1.1/cdn-cgi/trace", timeout=5)).text
            info = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
            found = {"ip": info.get("ip"), "country": info.get("loc"), "edge": info.get("colo")}
        except httpx.HTTPError:
            found = {}
        self.public = (time.time(), found)
        return found

    async def sample(self) -> dict:
        async with httpx.AsyncClient(transport=self.transport) as client:
            desc = await self._describe(client)
            reading: dict = {"t": time.time()}
            if desc and WAN_IF in desc["controls"]:
                rx = await self._soap(client, WAN_IF, "GetTotalBytesReceived")
                tx = await self._soap(client, WAN_IF, "GetTotalBytesSent")
                reading["rx"], reading["tx"] = int(rx.get("NewTotalBytesReceived", 0)), int(tx.get("NewTotalBytesSent", 0))
            if desc and WAN_IP in desc["controls"]:
                status = await self._soap(client, WAN_IP, "GetStatusInfo")
                reading["status"], reading["uptime"] = status.get("NewConnectionStatus"), int(status.get("NewUptime") or 0)
            gateway, internet = await asyncio.gather(ping(desc["base"].split("//")[1].split(":")[0]) if desc else asyncio.sleep(0), ping("1.1.1.1"))
            reading["gateway"], reading["internet"] = gateway, internet
            reading["public"] = await self._public_ip(client)
        reading["devices"] = await asyncio.to_thread(devices_seen)

        prev = self.samples[-1] if self.samples else None
        if prev and "rx" in reading and "rx" in prev:
            secs = max(1.0, reading["t"] - prev["t"])
            down, up = counter_delta(reading["rx"], prev["rx"]), counter_delta(reading["tx"], prev["tx"])
            reading["down_bps"], reading["up_bps"] = down * 8 / secs, up * 8 / secs
            self.store.add_metric("router", "down", down)
            self.store.add_metric("router", "up", up)
        self.samples.append(reading)
        self.last = reading
        return reading

    async def run_forever(self) -> None:
        while True:
            try:
                await self.sample()
            except Exception:  # the router or Wi-Fi blinked; try again next minute
                pass
            await asyncio.sleep(SAMPLE_EVERY)

    def snapshot(self, since_day: str) -> dict:
        if not self.last:
            return {"status": "setup", "setup": "Reading the router. The first numbers appear within a minute. "
                                                "If they don't, turn on UPnP in the router's settings (TP-Link: Advanced → NAT Forwarding → UPnP)."}
        if not self.desc:
            return {"status": "error", "error": "No UPnP router answered on this network. Turn on UPnP in the router's settings."}
        five = []  # five-minute averages for the charts
        for s in self.samples:
            if "down_bps" not in s:
                continue
            bucket = int(s["t"] // 300 * 300)
            if not five or five[-1]["t"] != bucket:
                five.append({"t": bucket, "down": 0.0, "up": 0.0, "ms": [], "n": 0})
            b = five[-1]
            b["down"] += s["down_bps"]
            b["up"] += s["up_bps"]
            b["n"] += 1
            if s.get("internet") and s["internet"]["ms"] is not None:
                b["ms"].append(s["internet"]["ms"])
        series = [{"t": b["t"], "down": b["down"] / b["n"], "up": b["up"] / b["n"], "ms": sum(b["ms"]) / len(b["ms"]) if b["ms"] else None} for b in five]
        last = self.last
        peak = max((s["down"] for s in series), default=0)
        return {"status": "ok", "router": self.desc["model"], "connection": last.get("status"), "uptime": last.get("uptime"),
                "down_bps": last.get("down_bps"), "up_bps": last.get("up_bps"), "peak_down_bps": peak,
                "gateway": last.get("gateway"), "internet": last.get("internet"), "public": last.get("public") or {},
                "devices": last.get("devices"), "series": series,
                "usage": {"down": self.store.metric_series("router", "down", since_day), "up": self.store.metric_series("router", "up", since_day)}}
