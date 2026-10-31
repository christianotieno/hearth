// NETWORK / <interface>, bottom left beside the brand: live down/up rates with a three-minute trace,
// then the tailnet's machines and whether they're online.
import { css } from "uebersicht";
import { C, F, S, panel, Head, Spark, keep } from "./lib/hud.jsx";

export const refreshFrequency = 3000;
export const command = `PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
IF=$(route -n get default 2>/dev/null | awk '/interface:/ { print $2 }')
echo "$IF"
ipconfig getifaddr "$IF" || echo
netstat -ibn -I "$IF" | awk 'NR == 2 { print $7, $10 }'
networksetup -listallhardwareports | awk -v i="$IF" '/Hardware Port/ { p = substr($0, 16) } $2 == i { print p }'
(tailscale status --json 2>/dev/null || echo null) | tr -d '\\n'`;

const HISTORY = 60;
const parse = (out, prev) => {
  const [iface, ip, counters, port, ts] = out.split("\n");
  const [rx, tx] = counters.split(" ").map(Number);
  const at = Date.now(), dt = (at - (prev.at || at)) / 1000;
  const fresh = dt > 0 && prev.iface === iface && rx >= prev.rx;
  const down = fresh ? (rx - prev.rx) / dt : 0, up = fresh ? (tx - prev.tx) / dt : 0;
  let tail = null;
  try {
    const j = JSON.parse(ts);
    if (j?.Self) tail = [j.Self, ...Object.values(j.Peer || {})].map(p => ({
      name: (p.HostName || "").replace(/’/g, "'"), os: p.OS, ip: (p.TailscaleIPs || [])[0], online: p.Online || p === j.Self, self: p === j.Self,
    }));
  } catch {}
  return {
    iface, ip, port: port || iface, rx, tx, at, down, up, tail,
    downs: [...(prev.downs || []), down].slice(-HISTORY), ups: [...(prev.ups || []), up].slice(-HISTORY),
  };
};
export const initialState = { downs: [], ups: [], ok: null };
export const updateState = keep(parse);
export const className = css`bottom: 24px; left: 460px; width: 264px;`;

const rate = n => n >= 1e6 ? [(n / 1e6).toFixed(1), "MB/s"] : [Math.round(n / 1e3), "KB/s"];
const s = {
  rates: css`display: grid; grid-template-columns: 1fr 1fr; gap: 10px;`,
  val: css`font-family: ${F.num}; font-weight: 600; font-size: 24px; line-height: 1.1; font-variant-numeric: tabular-nums;`,
  peer: css`display: grid; grid-template-columns: 8px minmax(0, 1fr) auto; gap: 7px; align-items: center; padding: 2px 0; font-size: 11px;`,
};

export const render = ({ iface, ip, port, down, up, downs, ups, tail, ok }) => {
  const top = Math.max(...downs, ...ups, 50e3);
  const [dv, du] = rate(down || 0), [uv, uu] = rate(up || 0);
  return (
    <div className={panel}>
      <Head title={`Network / ${port || "—"}`} meta={ip || "No address"} live={ok !== false} />
      <div className={s.rates}>
        <div><div className={S.label}>↓ Down</div><span className={s.val}>{dv}</span> <span style={{ color: C.faint, fontSize: 10 }}>{du}</span></div>
        <div><div className={S.label}>↑ Up</div><span className={s.val}>{uv}</span> <span style={{ color: C.faint, fontSize: 10 }}>{uu}</span></div>
      </div>
      <div style={{ position: "relative", height: 34, marginTop: 6 }}>
        <div style={{ position: "absolute", inset: 0 }}><Spark values={downs} width={234} height={34} max={top} /></div>
        <div style={{ position: "absolute", inset: 0 }}><Spark values={ups} width={234} height={34} max={top} color={C.dim} fill={false} /></div>
      </div>
      {tail && <div>
        <div className={S.rule} />
        <div className={S.label} style={{ marginBottom: 4 }}>Tailscale</div>
        {tail.map(p => (
          <div className={s.peer} key={p.ip || p.name}>
            <span style={{ width: 6, height: 6, background: p.online ? C.copper : "transparent", border: `1px solid ${p.online ? C.copper : C.faint}` }} />
            <span className={S.ell} style={{ color: p.online ? C.ink : C.faint }}>{p.name}{p.self && <span style={{ color: C.faint }}> · this Mac</span>}</span>
            <span className={S.meta}>{p.online ? p.ip : "Offline"}</span>
          </div>
        ))}
      </div>}
    </div>
  );
};
