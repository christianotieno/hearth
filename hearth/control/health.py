"""Apple Health for the personal control room, sent by the Health Auto Export app on the iPhone.

Garmin syncs into Apple Health; Health Auto Export posts Apple Health's numbers to Hearth on a schedule
(REST API automation, JSON, aggregated by day). Hearth keeps one value per metric per day, replacing a
day when it arrives again, so overlapping exports never double-count.

The receiving address has to accept the phone over Wi-Fi or Tailscale, so it isn't limited to this Mac:
every request must carry the secret key from HEARTH_HEALTH_KEY.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta

# Apple Health names as Health Auto Export sends them, with how a day's points combine.
SUM = {"step_count", "active_energy", "basal_energy_burned", "walking_running_distance", "apple_exercise_time",
       "flights_climbed", "apple_stand_hour", "cycling_distance"}
MEAN = {"resting_heart_rate", "heart_rate_variability", "respiratory_rate", "blood_oxygen_saturation",
        "walking_heart_rate_average"}
LAST = {"weight_body_mass", "vo2_max", "body_fat_percentage", "body_mass_index"}
KEPT = SUM | MEAN | LAST | {"heart_rate", "sleep_analysis"}

TO_STANDARD = {"kJ": ("kcal", 1 / 4.184), "mi": ("km", 1.609344), "lb": ("kg", 0.45359237), "m": ("km", 0.001)}


def _day(stamp: str) -> str:
    """Health Auto Export dates look like '2026-10-29 00:00:00 +0000' (or ISO). The day is the local date written."""
    return stamp.strip()[:10]


def _convert(value: float, units: str) -> float:
    return value * TO_STANDARD[units][1] if units in TO_STANDARD else value


def parse(payload: dict) -> list[tuple[str, str, float, dict]]:
    """(metric, day, value, extra) rows from one export. Unknown metrics are skipped."""
    metrics = (payload.get("data") or {}).get("metrics") or []
    rows = []
    for m in metrics:
        name, units, points = m.get("name"), m.get("units", ""), m.get("data") or []
        if name not in KEPT:
            continue
        if name == "sleep_analysis":
            for p in points:
                total = p.get("totalSleep") or p.get("asleep") or 0
                if not total:
                    total = sum(p.get(k) or 0 for k in ("core", "deep", "rem"))
                if not total:
                    continue
                woke = p.get("sleepEnd") or p.get("inBedEnd") or p.get("date")
                stages = {k: round(p.get(k) or 0, 3) for k in ("core", "deep", "rem", "awake", "inBed")}
                rows.append((name, _day(woke), round(total, 3), {**stages, "start": p.get("sleepStart"), "end": p.get("sleepEnd")}))
            continue
        if name == "heart_rate":
            by_day = defaultdict(list)
            for p in points:
                by_day[_day(p["date"])].append(p)
            for day, ps in by_day.items():
                avgs = [p.get("Avg") for p in ps if p.get("Avg") is not None]
                if avgs:
                    rows.append((name, day, round(sum(avgs) / len(avgs), 1),
                                 {"min": min(p.get("Min", p["Avg"]) for p in ps if p.get("Avg") is not None),
                                  "max": max(p.get("Max", p["Avg"]) for p in ps if p.get("Avg") is not None)}))
            continue
        by_day = defaultdict(list)
        for p in sorted(points, key=lambda p: p.get("date", "")):
            if p.get("qty") is not None:
                by_day[_day(p["date"])].append(_convert(float(p["qty"]), units))
        for day, values in by_day.items():
            value = sum(values) if name in SUM else values[-1] if name in LAST else sum(values) / len(values)
            if name == "blood_oxygen_saturation" and value <= 1:
                value *= 100  # sometimes sent as a fraction
            rows.append((name, day, round(value, 3), {}))
    return rows


class Health:
    def __init__(self, store):
        self.store = store

    def ingest(self, payload: dict) -> dict:
        rows = parse(payload)
        for metric, day, value, extra in rows:
            self.store.put_health(metric, day, value, extra)
        self.store.set_pref("health_sync", {"at": datetime.now().isoformat(timespec="seconds"), "rows": len(rows)})
        return {"ok": True, "saved": len(rows), "metrics": sorted({r[0] for r in rows})}

    def snapshot(self, key_set: bool, urls: list[str]) -> dict:
        sync = self.store.get_pref("health_sync")
        setup = {"urls": urls, "key_set": key_set}
        if not key_set:
            return {"status": "setup", "setup": "Hearth needs HEARTH_HEALTH_KEY in .env before the phone can send data.", **setup}
        if not sync:
            return {"status": "setup", "setup": "Waiting for the first export from Health Auto Export. Set it up with the address and key below.", **setup}
        since = (date.today() - timedelta(days=60)).isoformat()
        series = self.store.health_series(since)
        return {"status": "ok", "synced": sync["at"], "series": series, **setup}

