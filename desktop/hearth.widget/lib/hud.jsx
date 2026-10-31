// Shared pieces for the Hearth desktop HUD: palette, panel styles, data fetching and the
// helpers static/hearth.js uses. Übersicht skips files under lib/, so this is never a widget itself.
import { css } from "uebersicht";

export const C = {
  ink: "#edebe4", dim: "#a3a199", faint: "#8a877f", hairline: "255 250 235",
  copper: "#e2773d", amber: "#e9a83a", red: "#f0503f", blue: "#5fa8d3",
};
C.line = `rgb(${C.hairline} / .085)`;
const wide = `"Michroma", "Eurostile", "Arial Black", sans-serif`;
const num = `"Barlow Semi Condensed", "Barlow", "Arial Narrow", sans-serif`;
export const F = { wide, num, body: `"Barlow", "Helvetica Neue", system-ui, sans-serif` };

/* ---------- Data ----------
   Every widget's command starts with SH. `c NAME URL MAXAGE` prints a cached JSON document on one line
   (or null), refetching it when older than MAXAGE seconds, so the panels share one copy of each feed.
   `age NAME` prints how many seconds ago it was last fetched. `wx` prints the forecast for Hearth's home,
   rounded to about 1 km: enough for weather, without sending Open-Meteo the exact address. */
export const SH = `U=$(cat "$HOME/.config/hearth/url" 2>/dev/null || echo http://localhost:8787)
D="$HOME/.cache/hearth"; mkdir -p "$D"
c() { f="$D/$1"; if [ ! -s "$f" ] || [ $(( $(date +%s) - $(stat -f %m "$f") )) -ge "$3" ]; then t="$f.$$"; if curl -fsm 8 "$2" -o "$t"; then mv "$t" "$f"; else rm -f "$t"; fi; fi; if [ -s "$f" ]; then tr -d '\\n' < "$f"; else printf null; fi; echo; }
age() { if [ -s "$D/$1" ]; then echo $(( $(date +%s) - $(stat -f %m "$D/$1") )); else echo -1; fi; }
wx() {
  a=$(age wx.json); u=""
  if [ "$a" -lt 0 ] || [ "$a" -ge 900 ]; then
    h=$(c home.json "$U/api/home" 3600)
    la=$(printf %s "$h" | sed -nE 's/.*"lat": *(-?[0-9.]+).*/\\1/p'); lo=$(printf %s "$h" | sed -nE 's/.*"lon": *(-?[0-9.]+).*/\\1/p')
    u="https://api.open-meteo.com/v1/forecast?latitude=$(printf %.2f "\${la:-41.15}")&longitude=$(printf %.2f "\${lo:--8.61}")&timezone=auto&forecast_days=6&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day&hourly=temperature_2m,weather_code,precipitation_probability,is_day&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
  fi
  c wx.json "$u" 900
}
`;
export const FEEDS = {
  state: `c state.json "$U/api/state" 10`,
  cal: `c cal.json "$U/api/calendar" 120`,
  wx: `wx`,
};
export const lines = output => String(output || "").split("\n").map(l => { try { return JSON.parse(l); } catch { return null; } });
// Keeps the last good data when a refresh fails, so a blip doesn't blank the panel.
export const keep = parse => (event, prev) => {
  if (event.error || !event.output) return { ...prev, ok: false };
  try { return { ...prev, ...parse(event.output, prev), ok: true }; } catch { return { ...prev, ok: false }; }
};

/* ---------- Time (same rules as static/hearth.js) ---------- */
export const DAY = 864e5;
export const MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
export const WD = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
export const pad = n => String(n).padStart(2, "0");
export const hm = d => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
export const sod = d => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
export const dayDiff = (a, b) => Math.round((sod(b) - sod(a)) / DAY);
export const parseDay = s => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };
export const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
export const longDate = d => `${DAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
export function until(ms) {
  const m = Math.round(ms / 6e4);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60), r = m % 60;
  return h < 24 ? `${h}h${r ? ` ${r}m` : ""}` : `${Math.round(h / 24)}d`;
}
export function rhythmStatus(r) {
  if (!r.last) return { state: "new", label: "Not done yet", left: null, used: 1 };
  const left = r.every - dayDiff(parseDay(r.last), new Date());
  const label = left < 0 ? `${plural(-left, "day")} over` : left === 0 ? "Due today" : left === 1 ? "Due tomorrow" : `In ${left} days`;
  const state = left < 0 ? "over" : left <= Math.max(1, Math.round(r.every * 0.2)) ? "soon" : "ok";
  return { state, label, left, used: Math.min(1, Math.max(0, 1 - left / r.every)) };
}
export const RANK = { over: 0, new: 1, soon: 2, ok: 3 };
export const TONE = { over: C.red, new: C.red, soon: C.amber, ok: C.ink };
export const events = cal => (cal?.events || []).map(e => ({ ...e, start: new Date(e.start), end: new Date(e.end) }));
export const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e8 ? 0 : 1)} MB` : `${Math.round(n / 1e3)} KB`;

/* ---------- Look ---------- */
export const panel = css`
  position: relative; box-sizing: border-box;
  color: ${C.ink}; font: 12px/1.45 ${F.body}; -webkit-font-smoothing: antialiased;
  background: rgb(20 20 18 / .74); border: 1px solid ${C.line};
  -webkit-backdrop-filter: blur(20px) saturate(1.1); backdrop-filter: blur(20px) saturate(1.1);
  padding: 12px 14px;
`;
export const S = {
  head: css`display: flex; justify-content: space-between; align-items: baseline; gap: 10px; margin-bottom: 10px;`,
  title: css`font-family: ${wide}; font-size: 8px; letter-spacing: .16em; text-transform: uppercase; color: ${C.ink};
    border-left: 2px solid ${C.copper}; padding-left: 7px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0;`,
  meta: css`font-family: ${wide}; font-size: 8px; letter-spacing: .14em; text-transform: uppercase; color: ${C.faint}; white-space: nowrap;`,
  label: css`font-family: ${wide}; font-size: 8px; letter-spacing: .16em; text-transform: uppercase; color: ${C.faint};`,
  num: css`font-family: ${num}; font-variant-numeric: tabular-nums;`,
  rule: css`height: 1px; background: ${C.line}; margin: 10px 0;`,
  ell: css`white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0;`,
  note: css`color: ${C.faint}; font-size: 11px; margin: 0;`,
};

export const Head = ({ title, meta, live }) => (
  <div className={S.head}>
    <span className={S.title}>{title}</span>
    {meta != null && <span className={S.meta} style={live === false ? { color: C.red } : null}>{meta}</span>}
  </div>
);

// A thin progress bar: hairline track, coloured fill.
export const Bar = ({ value, color = C.copper, height = 2 }) => (
  <div style={{ height, background: C.line, position: "relative" }}>
    <div style={{ position: "absolute", inset: 0, width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`, background: color }} />
  </div>
);

// Sparkline: values left to right, scaled to max (or the data's own max).
export function Spark({ values, width, height, max, color = C.copper, fill = true }) {
  if (!values || values.length < 2) return <svg width={width} height={height} />;
  const top = max || Math.max(...values, 1e-9);
  const step = width / (values.length - 1);
  const pts = values.map((v, i) => `${(i * step).toFixed(1)},${(height - 1 - (Math.min(v, top) / top) * (height - 2)).toFixed(1)}`);
  return (
    <svg width={width} height={height} style={{ display: "block" }}>
      <line x1="0" y1={height - 0.5} x2={width} y2={height - 0.5} stroke={C.line} />
      {fill && <polygon points={`0,${height} ${pts.join(" ")} ${width},${height}`} fill={color} opacity=".1" />}
      <polyline points={pts.join(" ")} fill="none" stroke={color} strokeWidth="1.2" strokeLinejoin="round" />
    </svg>
  );
}

/* ---------- Weather ---------- */
export function sky(code) {
  if (code === 0) return ["clear", "Clear"];
  if (code === 1) return ["clear", "Mainly clear"];
  if (code === 2) return ["partly", "Partly cloudy"];
  if (code === 3) return ["cloud", "Overcast"];
  if (code === 45 || code === 48) return ["fog", "Fog"];
  if (code >= 51 && code <= 57) return ["rain", "Drizzle"];
  if ((code >= 61 && code <= 67) || (code >= 80 && code <= 82)) return ["rain", code >= 80 ? "Showers" : "Rain"];
  if ((code >= 71 && code <= 77) || code === 85 || code === 86) return ["snow", "Snow"];
  if (code >= 95) return ["storm", "Thunderstorm"];
  return ["cloud", "—"];
}
const CLOUD = "M7.5 18h9.5a3.8 3.8 0 0 0 .3-7.6 5.6 5.6 0 0 0-10.8 1.4A3.1 3.1 0 0 0 7.5 18z";
export function Icon({ code, day = true, size = 16 }) {
  const [kind] = sky(code);
  const body = {
    clear: day
      ? <g><circle cx="12" cy="12" r="4" />{[0, 45, 90, 135, 180, 225, 270, 315].map(a => <line key={a} x1="12" y1="3" x2="12" y2="5.2" transform={`rotate(${a} 12 12)`} />)}</g>
      : <path d="M15.5 4.5a7.5 7.5 0 1 0 4 13.6A6.5 6.5 0 0 1 15.5 4.5z" />,
    partly: <g>{day ? <g><circle cx="9" cy="8.5" r="3" />{[0, 60, 120, 180, 300].map(a => <line key={a} x1="9" y1="3" x2="9" y2="4" transform={`rotate(${a} 9 8.5)`} />)}</g> : <path d="M10 3.5a5 5 0 1 0 2.7 9.3A4.3 4.3 0 0 1 10 3.5z" />}<path d={CLOUD} fill="#141412" /></g>,
    cloud: <path d={CLOUD} />,
    fog: <g><line x1="4" y1="9" x2="20" y2="9" /><line x1="6" y1="13" x2="18" y2="13" /><line x1="4" y1="17" x2="20" y2="17" /></g>,
    rain: <g><path d="M7.5 15h9.5a3.8 3.8 0 0 0 .3-7.6 5.6 5.6 0 0 0-10.8 1.4A3.1 3.1 0 0 0 7.5 15z" /><line x1="9" y1="17.5" x2="8" y2="20.5" /><line x1="13" y1="17.5" x2="12" y2="20.5" /><line x1="17" y1="17.5" x2="16" y2="20.5" /></g>,
    snow: <g><path d="M7.5 15h9.5a3.8 3.8 0 0 0 .3-7.6 5.6 5.6 0 0 0-10.8 1.4A3.1 3.1 0 0 0 7.5 15z" /><circle cx="9" cy="19" r=".6" /><circle cx="13" cy="20" r=".6" /><circle cx="17" cy="19" r=".6" /></g>,
    storm: <g><path d="M7.5 15h9.5a3.8 3.8 0 0 0 .3-7.6 5.6 5.6 0 0 0-10.8 1.4A3.1 3.1 0 0 0 7.5 15z" /><path d="M12.5 16l-2 3h3l-2 3" /></g>,
  }[kind];
  const tint = kind === "clear" && day ? C.amber : kind === "storm" ? C.amber : C.copper;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={tint} strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" style={{ display: "block" }}>
      {body}
    </svg>
  );
}
// Sunrise/sunset for a given day from the cached forecast, as Dates (or null).
export function sun(wx, day) {
  const i = (wx?.daily?.time || []).findIndex(t => dayDiff(parseDay(t), day) === 0);
  return i < 0 ? null : { rise: new Date(wx.daily.sunrise[i]), set: new Date(wx.daily.sunset[i]) };
}
