// TIMELINE / NEXT 48 HOURS: from four hours ago to two days out. Night is shaded from the forecast's
// sunset and sunrise, ops sit on the first track and standing orders fall due on the second.
import { css } from "uebersicht";
import { SH, FEEDS, lines, keep, C, F, S, panel, Head, events, sun, hm, pad, WD, MON, parseDay, DAY, rhythmStatus, TONE } from "./lib/hud.jsx";

export const refreshFrequency = 30000;
export const command = `${SH}${FEEDS.state}\n${FEEDS.cal}\n${FEEDS.wx}`;
export const initialState = { state: null, cal: null, wx: null, ok: null };
export const updateState = keep(out => { const [state, cal, wx] = lines(out); return { state, cal, wx }; });
export const className = css`top: 520px; left: 336px; right: 296px;`;

const BEFORE = 4 * 36e5, SPAN = 48 * 36e5;
const s = {
  legend: css`display: flex; gap: 14px;`,
  key: css`display: inline-flex; align-items: center; gap: 5px; &::before { content: ""; width: 6px; height: 6px; background: var(--k); }`,
  chart: css`position: relative; height: 140px; margin-top: 2px;`,
  tick: css`position: absolute; top: 0; font-family: ${F.num}; font-size: 10px; color: ${C.faint}; transform: translateX(-50%); font-variant-numeric: tabular-nums;`,
  grid: css`position: absolute; top: 16px; bottom: 16px; width: 1px; background: ${C.line};`,
  dayLine: css`position: absolute; top: 14px; bottom: 16px; width: 1px; background: rgb(${C.hairline} / .2);`,
  dayLabel: css`position: absolute; top: 18px; font-family: ${F.wide}; font-size: 8.5px; letter-spacing: .14em; color: ${C.ink}; padding-left: 6px; white-space: nowrap;`,
  night: css`position: absolute; top: 16px; bottom: 16px; background: rgb(0 0 0 / .32);`,
  ev: css`position: absolute; top: 36px; height: 22px; box-sizing: border-box; background: ${C.copper}24; border-left: 2px solid ${C.copper};
    padding: 3px 6px; font-size: 10.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 6px;`,
  order: css`position: absolute; top: 68px; transform: translateX(-4px); display: flex; align-items: center; gap: 5px; font-size: 10px; color: ${C.dim}; white-space: nowrap;`,
  diamond: css`width: 7px; height: 7px; transform: rotate(45deg); flex: none;`,
  now: css`position: absolute; top: 12px; bottom: 16px; width: 1px; background: ${C.copper}; box-shadow: 0 0 8px ${C.copper};`,
  nowLabel: css`position: absolute; top: 0; transform: translateX(-50%); font-family: ${F.num}; font-weight: 600; font-size: 10px; color: ${C.copper}; background: rgb(20 20 18); padding: 0 3px;`,
  sunMark: css`position: absolute; bottom: 0; transform: translateX(-50%); font-family: ${F.num}; font-size: 10px; color: ${C.amber};`,
};

export const render = ({ state, cal, wx, ok }) => {
  const now = new Date(), t0 = now.getTime() - BEFORE, t1 = t0 + SPAN;
  const x = t => `${((t - t0) / SPAN) * 100}%`;
  const inside = t => t >= t0 && t <= t1;

  const ticks = [];
  for (let t = Math.ceil(t0 / (3 * 36e5)) * 3 * 36e5; t <= t1; t += 3 * 36e5) ticks.push(new Date(t));
  const midnights = [];
  for (let d = new Date(t0); d <= t1; d = new Date(d.getTime() + DAY)) { const m = new Date(d); m.setHours(24, 0, 0, 0); if (inside(m.getTime())) midnights.push(m); }

  // Nights: from each sunset to the next sunrise, clipped to the window.
  const nights = [], marks = [];
  for (let k = -1; k <= 2; k++) {
    const day = new Date(now.getTime() + k * DAY), a = sun(wx, day), b = sun(wx, new Date(day.getTime() + DAY));
    if (a && inside(a.rise.getTime())) marks.push(["↑", a.rise]);
    if (a && inside(a.set.getTime())) marks.push(["↓", a.set]);
    if (a && b) {
      const from = Math.max(t0, a.set.getTime()), to = Math.min(t1, b.rise.getTime());
      if (to > from) nights.push([from, to]);
    }
  }
  const evs = events(cal).filter(e => !e.allDay && e.end.getTime() > t0 && e.start.getTime() < t1);
  // Orders fall due at 09:00 on their due day; ones past that are pinned to now.
  const orders = (state?.rhythms || []).map(r => {
    const due = r.last ? parseDay(r.last).getTime() + r.every * DAY + 9 * 36e5 : now.getTime();
    return { ...r, due: Math.max(due, now.getTime()), st: rhythmStatus(r) };
  }).filter(r => inside(r.due)).sort((a, b) => a.due - b.due);
  // Stack labels that would overlap: each takes the first lane whose last label ends ~13% earlier.
  const ends = [];
  for (const r of orders) {
    const at = (r.due - t0) / SPAN;
    r.lane = ends.findIndex(e => e <= at);
    if (r.lane < 0) r.lane = ends.length;
    ends[r.lane] = at + 0.13;
  }

  return (
    <div className={panel}>
      <Head title="Timeline / Next 48 hours" live={ok !== false} meta={
        <span className={s.legend}>
          <span className={s.key} style={{ "--k": C.copper }}>Events</span>
          <span className={s.key} style={{ "--k": C.dim }}>Orders</span>
          <span className={s.key} style={{ "--k": C.amber }}>Sun</span>
        </span>} />
      <div className={s.chart}>
        {nights.map(([a, b]) => <div className={s.night} key={a} style={{ left: x(a), width: `${((b - a) / SPAN) * 100}%` }} />)}
        {ticks.map(t => <span key={+t}>
          <span className={s.grid} style={{ left: x(+t) }} />
          {t.getHours() !== 0 && Math.abs(t - now) > 1.25 * 36e5 && <span className={s.tick} style={{ left: x(+t) }}>{pad(t.getHours())}:00</span>}
        </span>)}
        {midnights.map(m => <span key={+m}>
          <span className={s.dayLine} style={{ left: x(+m) }} />
          <span className={s.dayLabel} style={{ left: x(+m) }}>{WD[m.getDay()]} {m.getDate()} {MON[m.getMonth()]}</span>
        </span>)}
        {evs.map(e => {
          const a = Math.max(t0, e.start.getTime()), b = Math.min(t1, e.end.getTime());
          return <div className={s.ev} key={e.id} style={{ left: x(a), width: `max(${((b - a) / SPAN) * 100}%, 120px)`, maxWidth: `calc(100% - ${x(a)})` }}>
            <span className={S.num} style={{ fontWeight: 600, marginRight: 6 }}>{hm(e.start)}</span>{e.title}
          </div>;
        })}
        {orders.map(r => (
          <div className={s.order} key={r.id} style={{ left: x(r.due), top: 66 + r.lane * 14 }}>
            <span className={s.diamond} style={{ background: r.st.state === "ok" ? C.dim : TONE[r.st.state] }} />{r.name}
          </div>
        ))}
        {marks.map(([k, t]) => <span className={s.sunMark} key={+t} style={{ left: x(+t) }}>{k} {hm(t)}</span>)}
        <span className={s.now} style={{ left: x(now.getTime()) }} />
        <span className={s.nowLabel} style={{ left: x(now.getTime()) }}>{hm(now)}</span>
      </div>
    </div>
  );
};
