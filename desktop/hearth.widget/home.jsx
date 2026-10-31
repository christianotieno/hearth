// HEARTH / HOME, top left: clock, this week's ops, standing orders and the supply run.
import { css } from "uebersicht";
import { SH, FEEDS, lines, keep, C, F, S, panel, Head, Bar, hm, pad, DAYS, MON, WD, dayDiff, rhythmStatus, RANK, TONE, events } from "./lib/hud.jsx";

export const refreshFrequency = 10000;
export const command = `${SH}${FEEDS.state}\n${FEEDS.cal}\nage state.json`;
export const initialState = { state: null, cal: null, age: -1, ok: null };
export const updateState = keep(out => { const [state, cal, age] = lines(out); return { state, cal, age }; });
export const className = css`top: 48px; left: 24px; width: 300px;`;

const s = {
  clock: css`display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 4px;`,
  time: css`font-family: ${F.num}; font-weight: 600; font-size: 40px; line-height: .95; font-variant-numeric: tabular-nums;`,
  date: css`text-align: right; font-family: ${F.wide}; font-size: 8.5px; letter-spacing: .14em; line-height: 1.7; text-transform: uppercase; color: ${C.dim};`,
  day: css`font-family: ${F.wide}; font-size: 8px; letter-spacing: .16em; color: ${C.faint}; margin: 7px 0 3px;`,
  ev: css`display: grid; grid-template-columns: 34px minmax(0, 1fr) auto; gap: 8px; align-items: baseline; padding: 2px 0;`,
  cal: css`font-family: ${F.wide}; font-size: 8px; letter-spacing: .14em; text-transform: uppercase; color: ${C.faint};`,
  order: css`display: grid; gap: 4px; padding: 5px 0;`,
  orderRow: css`display: flex; justify-content: space-between; gap: 10px;`,
  chips: css`display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px;`,
  chip: css`border: 1px solid rgb(${C.hairline} / .18); padding: 2px 7px; font-size: 11px;`,
};

const dayHead = (d, now) => { const n = dayDiff(now, d); return n === 0 ? "TODAY" : n === 1 ? "TOMORROW" : `${WD[d.getDay()]} ${d.getDate()} ${MON[d.getMonth()]}`; };

export const render = ({ state, cal, age, ok }) => {
  const now = new Date();
  const live = ok !== false && age >= 0 && age < 60;

  // Rest of today and the coming week, grouped by day.
  const week = events(cal).filter(e => (e.allDay ? dayDiff(now, e.start) >= 0 : e.end > now) && dayDiff(now, e.start) < 7).slice(0, 8);
  const groups = [];
  for (const e of week) {
    const label = dayHead(e.start, now);
    if (!groups.length || groups[groups.length - 1].label !== label) groups.push({ label, items: [] });
    groups[groups.length - 1].items.push(e);
  }
  const orders = (state?.rhythms || []).map(r => ({ ...r, st: rhythmStatus(r) }))
    .sort((a, b) => RANK[a.st.state] - RANK[b.st.state] || (a.st.left ?? -1e9) - (b.st.left ?? -1e9)).slice(0, 6);
  const open = (state?.items || []).filter(i => !i.done);

  return (
    <div className={panel}>
      <Head title="Hearth / Home" meta={ok === null ? "Linking" : live ? "Live" : "Stale"} live={live || ok === null} />
      <div className={s.clock}>
        <span className={s.time}>{hm(now)}</span>
        <span className={s.date}>{DAYS[now.getDay()]}<br />{pad(now.getDate())} {MON[now.getMonth()]} {now.getFullYear()}</span>
      </div>

      <div className={S.rule} />
      <div className={S.label}>This week</div>
      {cal && !cal.configured && <p className={S.note}>No calendars connected.</p>}
      {cal?.configured && !groups.length && <p className={S.note}>Nothing on the schedule.</p>}
      {groups.map(g => (
        <div key={g.label}>
          <div className={s.day}>{g.label}</div>
          {g.items.map(e => (
            <div className={s.ev} key={e.id}>
              <span className={S.num} style={{ fontWeight: 600 }}>{e.allDay ? "ALL" : hm(e.start)}</span>
              <span className={S.ell}>{e.title}</span>
              <span className={s.cal}>{e.calendar}</span>
            </div>
          ))}
        </div>
      ))}

      <div className={S.rule} />
      <div className={S.label} style={{ marginBottom: 2 }}>Standing orders</div>
      {orders.map(r => (
        <div className={s.order} key={r.id}>
          <div className={s.orderRow}>
            <span className={S.ell}>{r.name}</span>
            <span className={S.num} style={{ color: TONE[r.st.state], fontWeight: 600 }}>{r.st.left == null ? "NEW" : r.st.left < 0 ? `${-r.st.left}D OVER` : `${r.st.left}D`}</span>
          </div>
          <Bar value={r.st.used} color={TONE[r.st.state]} />
        </div>
      ))}
      {state && !orders.length && <p className={S.note}>No standing orders yet.</p>}

      <div className={S.rule} />
      <div className={s.orderRow}>
        <span className={S.label}>Supply run</span>
        <span className={S.meta}>{open.length === 1 ? "1 item" : `${open.length} items`}</span>
      </div>
      {open.length ? <div className={s.chips}>{open.slice(0, 12).map(i => <span className={s.chip} key={i.id}>{i.text}</span>)}</div>
        : <p className={S.note} style={{ marginTop: 4 }}>Nothing to pick up.</p>}
    </div>
  );
};
