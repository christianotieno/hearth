// POWER / BATTERY, bottom right: charge, what it's drawing from, time left, the power flowing in
// or out of the battery, and its health.
import { css } from "uebersicht";
import { C, F, S, panel, Head, Bar, Spark, keep } from "./lib/hud.jsx";

export const refreshFrequency = 20000;
export const command = `pmset -g batt
ioreg -rc AppleSmartBattery -w0 | grep -oE '"(CycleCount|InstantAmperage|Voltage|Temperature)" = -?[0-9]+'
system_profiler SPPowerDataType 2>/dev/null | grep -E "Maximum Capacity|Condition|Wattage"`;

const HISTORY = 45;
const parse = (out, prev) => {
  const get = re => (out.match(re) || [])[1];
  const reg = k => { const v = get(new RegExp(`"${k}" = (-?\\d+)`)); return v == null ? null : Number(v); };
  // InstantAmperage is a signed 64-bit value printed unsigned.
  let amps = reg("InstantAmperage");
  if (amps != null && amps > 2 ** 62) amps -= 2 ** 64;
  const watts = amps != null && reg("Voltage") ? (amps * reg("Voltage")) / 1e6 : 0;
  return {
    pct: Number(get(/(\d+)%/)), source: get(/drawing from '([^']+)'/), status: get(/\d+%; ([^;]+);/),
    left: get(/(\d+:\d+) remaining/), cycles: reg("CycleCount"), temp: reg("Temperature"),
    health: get(/Maximum Capacity: (\d+%)/), condition: get(/Condition: (\w+)/), adapter: get(/Wattage \(W\): (\d+)/),
    watts, trace: [...(prev.trace || []), Math.abs(watts)].slice(-HISTORY),
  };
};
export const initialState = { trace: [], ok: null };
export const updateState = keep(parse);
export const className = css`bottom: 24px; right: 296px; width: 264px;`;

const s = {
  top: css`display: flex; justify-content: space-between; align-items: baseline;`,
  pct: css`font-family: ${F.num}; font-weight: 600; font-size: 30px; line-height: 1; font-variant-numeric: tabular-nums;`,
  grid: css`display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 10px;`,
  v: css`font-family: ${F.num}; font-weight: 600; font-size: 15px; font-variant-numeric: tabular-nums;`,
};

export const render = ({ pct, source, status, left, cycles, temp, health, condition, adapter, watts, trace, ok }) => {
  if (Number.isNaN(pct) || pct == null) return <div className={panel}><Head title="Power" meta={ok === false ? "No battery" : "Reading"} /></div>;
  const charging = status === "charging", onAC = source === "AC Power";
  const tone = pct <= 10 ? C.red : pct <= 20 ? C.amber : C.copper;
  const time = left && left !== "0:00" ? `${left} ${charging ? "to full" : "left"}` : charging ? "Estimating" : onAC ? "On adapter" : "Estimating";
  return (
    <div className={panel}>
      <Head title="Power / Battery" meta={onAC ? `AC${adapter ? ` · ${adapter}W` : ""}` : "On battery"} live={ok !== false} />
      <div className={s.top}>
        <span className={s.pct} style={{ color: tone }}>{pct}<small style={{ fontSize: 13, color: C.faint, marginLeft: 3 }}>%</small></span>
        <span className={S.meta}>{status} · {time}</span>
      </div>
      <div style={{ marginTop: 8 }}><Bar value={pct / 100} color={tone} height={3} /></div>
      <div style={{ marginTop: 10 }}><Spark values={trace} width={234} height={24} color={charging ? C.copper : C.dim} /></div>
      <div className={s.grid}>
        <div><div className={S.label}>{watts >= 0 ? "In" : "Out"}</div><span className={s.v}>{Math.abs(watts).toFixed(1)}</span> <span style={{ color: C.faint, fontSize: 10 }}>W</span></div>
        <div><div className={S.label}>Health</div><span className={s.v}>{health || "—"}</span> <span style={{ color: C.faint, fontSize: 10 }}>{condition}</span></div>
        <div><div className={S.label}>Cycles</div><span className={s.v}>{cycles ?? "—"}</span> {temp != null && <span style={{ color: C.faint, fontSize: 10 }}>{(temp / 100).toFixed(0)}°C</span>}</div>
      </div>
    </div>
  );
};
