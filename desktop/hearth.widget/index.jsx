// Hearth on the desktop (Übersicht). A read-only slice of the control room: clock, the three
// telemetry counts, the next few ops and the standing orders that need attention.
// Reads the Hearth address from ~/.config/hearth/url (written by scripts/install-desktop.sh).
import { css } from "uebersicht";

export const refreshFrequency = 15000;
export const command = `U=$(cat "$HOME/.config/hearth/url" 2>/dev/null || echo http://localhost:8787)
s=$(curl -fsm 4 "$U/api/state") || exit 1
c=$(curl -fsm 8 "$U/api/calendar") || c=null
printf '{"url":"%s","state":%s,"cal":%s}' "$U" "$s" "$c"`;

export const initialState = { data: null, ok: null, at: null };
export const updateState = (event, prev) => {
  if (event.error || !event.output) return { ...prev, ok: false };
  try { return { data: JSON.parse(event.output), ok: true, at: new Date() }; }
  catch { return { ...prev, ok: false }; }
};

/* Same helpers and status rules as static/hearth.js. */
const DAY = 864e5;
const MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
const WD = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
const pad = n => String(n).padStart(2, "0");
const hm = d => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const sod = d => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
const dayDiff = (a, b) => Math.round((sod(b) - sod(a)) / DAY);
const parseDay = s => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const city = Intl.DateTimeFormat().resolvedOptions().timeZone.split("/").pop().replace(/_/g, " ");
const isoWeek = d => { const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())); const n = t.getUTCDay() || 7; t.setUTCDate(t.getUTCDate() + 4 - n); const y = new Date(Date.UTC(t.getUTCFullYear(), 0, 1)); return Math.ceil(((t - y) / DAY + 1) / 7); };
function zoneLetter(d) {
  const off = -d.getTimezoneOffset() / 60;
  if (!Number.isInteger(off)) return "J";
  if (off === 0) return "Z";
  if (off > 0 && off <= 12) return "ABCDEFGHIKLM"[off - 1];
  if (off < 0 && off >= -12) return "NOPQRSTUVWXY"[-off - 1];
  return "J";
}
const dtg = d => `${pad(d.getDate())}${pad(d.getHours())}${pad(d.getMinutes())}${zoneLetter(d)}${MON[d.getMonth()]}${String(d.getFullYear()).slice(2)}`;
function until(ms) {
  const m = Math.round(ms / 6e4);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60), r = m % 60;
  return h < 24 ? `${h}h${r ? ` ${r}m` : ""}` : `${Math.round(h / 24)}d`;
}
function rhythmStatus(r) {
  if (!r.last) return { state: "new", label: "Not done yet" };
  const left = r.every - dayDiff(parseDay(r.last), new Date());
  const label = left < 0 ? `${plural(-left, "day")} over` : left === 0 ? "Due today" : left === 1 ? "Due tomorrow" : `In ${left} days`;
  const state = left < 0 ? "over" : left <= Math.max(1, Math.round(r.every * 0.2)) ? "soon" : "ok";
  return { state, label, left };
}
const rank = { over: 0, new: 1, soon: 2, ok: 3 };
const dayLabel = (d, now) => { const n = dayDiff(now, d); return n === 0 ? "TODAY" : n === 1 ? "TOMORROW" : `${WD[d.getDay()]} ${pad(d.getDate())}`; };

/* ---------- Look ---------- */
const wide = `"Michroma", "Eurostile", "Arial Black", sans-serif`;
const num = `"Barlow Semi Condensed", "Barlow", "Arial Narrow", sans-serif`;
export const className = css`
  top: 64px; left: 40px; width: 340px;
  color: #edebe4; font: 13px/1.45 "Barlow", "Helvetica Neue", system-ui, sans-serif;
  -webkit-font-smoothing: antialiased;
  display: grid; gap: 10px;
`;
const label = css`font-family: ${wide}; font-size: 8.5px; letter-spacing: .16em; text-transform: uppercase; color: #a3a199;`;
const card = css`
  position: relative; background: rgb(22 22 20 / .72); border: 1px solid rgb(255 250 235 / .085);
  -webkit-backdrop-filter: blur(18px); backdrop-filter: blur(18px);
  padding: 12px 14px;
`;
const panel = css`
  ${card}; padding: 14px 16px 12px;
  &::before { content: ""; position: absolute; top: -1px; left: -1px; width: 22px; height: 2px; background: #e2773d; }
  &::after { content: ""; position: absolute; top: -1px; left: -1px; width: 2px; height: 10px; background: #e2773d; }
`;
const s = {
  brand: css`display: grid; gap: 7px; margin-bottom: 4px;`,
  logo: css`font-family: ${wide}; font-size: 17px; letter-spacing: .42em; text-shadow: 0 1px 8px rgb(0 0 0 / .5);`,
  brandSub: css`border-left: 2px solid #e2773d; padding-left: 9px; display: grid; gap: 2px;`,
  unit: css`display: flex; align-items: center; gap: 7px; &::before { content: ""; width: 6px; height: 6px; background: var(--dot); }`,
  clock: css`font-family: ${num}; font-weight: 600; font-size: 46px; line-height: 1; font-variant-numeric: tabular-nums; margin-top: 6px;`,
  sub: css`font-size: 12px; color: #6c6a63; & b { color: #a3a199; font-weight: 600; }`,
  tele: css`display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;`,
  t: css`${card}; padding: 10px 11px; display: grid; gap: 2px; min-width: 0;`,
  tVal: css`font-family: ${num}; font-weight: 600; font-size: 26px; line-height: 1.05; font-variant-numeric: tabular-nums; margin-top: 3px;`,
  tSub: css`font-size: 11px; color: #6c6a63; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;`,
  h2: css`font-family: ${wide}; font-size: 11px; letter-spacing: .06em; text-transform: uppercase; margin: 4px 0 8px;`,
  row: css`display: grid; grid-template-columns: 74px minmax(0, 1fr); gap: 2px 10px; padding: 6px 0; border-top: 1px solid rgb(255 250 235 / .085); &:first-of-type { border-top: 0; }`,
  time: css`font-family: ${num}; font-weight: 500; font-variant-numeric: tabular-nums; color: #a3a199;`,
  title: css`white-space: nowrap; overflow: hidden; text-overflow: ellipsis;`,
  cal: css`font-family: ${wide}; font-size: 7px; letter-spacing: .14em; text-transform: uppercase; color: #6c6a63; border: 1px solid rgb(255 250 235 / .085); padding: 1px 5px; margin-left: 6px; vertical-align: 1px;`,
  order: css`display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; border-top: 1px solid rgb(255 250 235 / .085); &:first-of-type { border-top: 0; }`,
  pill: css`font-family: ${num}; font-size: 12px; font-weight: 600; white-space: nowrap; color: var(--c, #a3a199);`,
  note: css`margin: 0; color: #6c6a63; font-size: 12px;`,
};
const tone = { over: "#f0503f", new: "#f0503f", soon: "#e9a83a", ok: "#a3a199" };

/* ---------- Render ---------- */
export const render = ({ data, ok, at }) => {
  const now = new Date();
  const host = data ? data.url.replace(/^https?:\/\//, "").replace(/:\d+$/, "").toUpperCase() : "HEARTH";
  const link = ok === null ? "LINKING" : ok ? "LINK OK" : at ? `LINK LOST · ${hm(at)}` : "NO LINK";

  const events = (data?.cal?.events || []).map(e => ({ ...e, start: new Date(e.start), end: new Date(e.end) }));
  const left = events.filter(e => dayDiff(now, e.start) === 0 && (e.allDay || e.end > now));
  const next = events.find(e => !e.allDay && e.start > now);
  const upcoming = events.filter(e => e.allDay ? dayDiff(now, e.start) >= 0 : e.end > now).slice(0, 5);

  const rhythms = (data?.state?.rhythms || []).map(r => ({ ...r, st: rhythmStatus(r) }));
  const due = rhythms.filter(r => ["over", "new"].includes(r.st.state)).length;
  const soon = rhythms.filter(r => r.st.state === "soon").length;
  const orders = [...rhythms].sort((a, b) => rank[a.st.state] - rank[b.st.state] || (a.st.left ?? -1e9) - (b.st.left ?? -1e9)).slice(0, 5);

  const open = (data?.state?.items || []).filter(i => !i.done);

  return (
    <div>
      <div className={s.brand}>
        <div className={s.logo}>HEARTH</div>
        <div className={s.brandSub}>
          <span className={label} style={{ color: "#edebe4" }}>Home / Overview</span>
          <span className={`${label} ${s.unit}`} style={{ "--dot": ok === false ? "#f0503f" : "#e2773d" }}>{host} · {link}</span>
        </div>
      </div>

      <div className={card}>
        <div className={label}>{city} / Now</div>
        <div className={s.clock}>{hm(now)}</div>
        <div className={s.sub}>DTG <b>{dtg(now)}</b> · Week {isoWeek(now)}</div>
      </div>

      {data && (
        <div className={s.tele}>
          <div className={s.t}>
            <span className={label}>Ops</span>
            <span className={s.tVal}>{data.cal ? left.length : "–"}</span>
            <span className={s.tSub}>{next ? `next in ${until(next.start - now)}` : "left today"}</span>
          </div>
          <div className={s.t}>
            <span className={label}>Orders</span>
            <span className={s.tVal} style={{ color: due ? "#f0503f" : soon ? "#e9a83a" : "#edebe4" }}>{due}</span>
            <span className={s.tSub}>{due ? "overdue" : soon ? `${soon} coming due` : "on track"}</span>
          </div>
          <div className={s.t}>
            <span className={label}>Supply</span>
            <span className={s.tVal}>{open.length}</span>
            <span className={s.tSub}>{open.length ? open[open.length - 1].text : "nothing needed"}</span>
          </div>
        </div>
      )}

      {data?.cal?.configured && (
        <section className={panel}>
          <div className={label}>Calendar</div>
          <div className={s.h2}>Ops schedule</div>
          {upcoming.length ? upcoming.map(e => (
            <div className={s.row} key={e.id}>
              <span className={s.time}>{dayLabel(e.start, now)}<br />{e.allDay ? "ALL DAY" : hm(e.start)}</span>
              <span className={s.title}>{e.title}{e.calendar && <span className={s.cal}>{e.calendar}</span>}</span>
            </div>
          )) : <p className={s.note}>Nothing on the schedule this week.</p>}
        </section>
      )}

      {data && (
        <section className={panel}>
          <div className={label}>Chores</div>
          <div className={s.h2}>Standing orders</div>
          {orders.length ? orders.map(r => (
            <div className={s.order} key={r.id}>
              <span className={s.title}>{r.name}</span>
              <span className={s.pill} style={{ "--c": tone[r.st.state] }}>{r.st.label}</span>
            </div>
          )) : <p className={s.note}>No standing orders yet.</p>}
        </section>
      )}

      {!data && ok === false && (
        <section className={panel}>
          <p className={s.note}>Can't reach Hearth. Check that the Mac mini is awake and on the network.</p>
        </section>
      )}
    </div>
  );
};
