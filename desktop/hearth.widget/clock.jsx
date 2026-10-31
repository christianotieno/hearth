// The centre clock: big time under the day's sun arc (sunrise to sunset, the sun riding it),
// with the date, the next op and the next sunrise or sunset underneath. Reads the shared caches.
import { css } from "uebersicht";
import { SH, FEEDS, lines, keep, C, F, events, sun, hm, pad, until, longDate } from "./lib/hud.jsx";

export const refreshFrequency = 1000;
export const command = `${SH}${FEEDS.cal}\n${FEEDS.wx}`;
export const initialState = { cal: null, wx: null, ok: null };
export const updateState = keep(out => { const [cal, wx] = lines(out); return { cal, wx }; });
export const className = css`
  top: 268px; left: 50%; transform: translateX(-50%); width: 560px;
  color: ${C.ink}; text-align: center; -webkit-font-smoothing: antialiased;
`;

const W = 560, H = 150, RX = 230, RY = 110, CX = W / 2, BASE = 138;
const s = {
  wrap: css`position: relative; height: ${H}px;`,
  time: css`position: absolute; left: 0; right: 0; bottom: 6px; font-family: ${F.num}; font-weight: 600; font-size: 118px; line-height: .8;
    font-variant-numeric: tabular-nums; letter-spacing: -.01em; text-shadow: 0 2px 24px rgb(0 0 0 / .45);`,
  colon: css`display: inline-block; width: 18px; height: 18px; border-radius: 50%; background: ${C.copper}; margin: 0 14px; vertical-align: 26px; opacity: .85;`,
  sec: css`font-size: 22px; color: ${C.faint}; font-weight: 500; margin-left: 8px; vertical-align: 2px; display: inline-block; width: 24px; text-align: left;`,
  sunLabel: css`position: absolute; bottom: 0; font-family: ${F.wide}; font-size: 8px; letter-spacing: .12em; color: ${C.faint};`,
  line: css`margin-top: 14px; display: flex; justify-content: center; flex-wrap: wrap; gap: 6px 26px;
    font-family: ${F.wide}; font-size: 8.5px; letter-spacing: .16em; text-transform: uppercase; color: ${C.dim};`,
};

export const render = ({ cal, wx }) => {
  const now = new Date();
  const today = sun(wx, now), tomorrow = sun(wx, new Date(now.getTime() + 864e5));
  const next = events(cal).find(e => !e.allDay && e.start > now);

  // Sun position along the arc: 0 at sunrise, 1 at sunset; outside daylight it rests below the line.
  let dot = null, nextSun = null;
  if (today) {
    const f = (now - today.rise) / (today.set - today.rise);
    if (f >= 0 && f <= 1) dot = { x: CX - RX * Math.cos(Math.PI * f), y: BASE - RY * Math.sin(Math.PI * f) };
    nextSun = now < today.rise ? ["Sunrise", today.rise] : now < today.set ? ["Sunset", today.set] : tomorrow ? ["Sunrise", tomorrow.rise] : null;
  }

  return (
    <div>
      <div className={s.wrap}>
        <svg width={W} height={H} style={{ position: "absolute", inset: 0 }}>
          <defs>
            <linearGradient id="arc" x1="0" x2="1">
              <stop offset="0" stopColor={C.copper} stopOpacity=".15" />
              <stop offset=".5" stopColor={C.copper} stopOpacity=".8" />
              <stop offset="1" stopColor={C.copper} stopOpacity=".15" />
            </linearGradient>
          </defs>
          <line x1={CX - RX - 20} y1={BASE} x2={CX + RX + 20} y2={BASE} stroke={`rgb(${C.hairline} / .12)`} />
          <path d={`M ${CX - RX} ${BASE} A ${RX} ${RY} 0 0 1 ${CX + RX} ${BASE}`} fill="none" stroke="url(#arc)" strokeWidth="1.2" />
          {dot && <g>
            <circle cx={dot.x} cy={dot.y} r="9" fill={C.copper} opacity=".18" />
            <circle cx={dot.x} cy={dot.y} r="3.5" fill={C.amber} />
          </g>}
        </svg>
        {today && <span className={s.sunLabel} style={{ left: CX - RX - 26 }}>↑ {hm(today.rise)}</span>}
        {today && <span className={s.sunLabel} style={{ left: CX + RX - 6 }}>↓ {hm(today.set)}</span>}
        <div className={s.time}>
          {pad(now.getHours())}<span className={s.colon} />{pad(now.getMinutes())}<span className={s.sec}>{pad(now.getSeconds())}</span>
        </div>
      </div>
      <div className={s.line}>
        <span>{longDate(now)}</span>
        {next && <span>Next · <span style={{ color: C.ink }}>{next.title}</span> <span style={{ color: C.copper }}>in {until(next.start - now)}</span></span>}
        {nextSun && <span>{nextSun[0]} in {until(nextSun[1] - now)}</span>}
      </div>
    </div>
  );
};
