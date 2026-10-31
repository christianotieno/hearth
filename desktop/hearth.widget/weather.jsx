// WEATHER / <PLACE>: now, the next 12 hours in two-hour steps, and five days with each day's
// range drawn against the week's. Open-Meteo, refetched every 15 minutes (see FEEDS.wx).
import { css } from "uebersicht";
import { SH, FEEDS, lines, keep, PLACE, C, F, S, panel, Head, Icon, sky, sun, hm, pad, WD, dayDiff, parseDay } from "./lib/hud.jsx";

export const refreshFrequency = 60000;
export const command = `${SH}${FEEDS.wx}`;
export const initialState = { wx: null, ok: null };
export const updateState = keep(out => ({ wx: lines(out)[0] }));
export const className = css`top: 48px; left: 336px; width: 264px;`;

const s = {
  now: css`display: grid; grid-template-columns: auto auto 1fr; gap: 10px; align-items: center;`,
  temp: css`font-family: ${F.num}; font-weight: 600; font-size: 34px; line-height: 1;`,
  side: css`text-align: right; font-family: ${F.wide}; font-size: 6.5px; letter-spacing: .12em; line-height: 1.9; text-transform: uppercase; color: ${C.faint};`,
  hours: css`display: grid; grid-template-columns: repeat(6, 1fr); text-align: center; gap: 2px; margin-top: 12px;`,
  hour: css`display: grid; justify-items: center; gap: 4px; font-family: ${F.num}; font-variant-numeric: tabular-nums;`,
  days: css`display: grid; gap: 6px; margin-top: 4px;`,
  day: css`display: grid; grid-template-columns: 30px 16px 30px 24px 1fr 24px; gap: 6px; align-items: center; font-family: ${F.num}; font-variant-numeric: tabular-nums;`,
  track: css`position: relative; height: 2px; background: ${C.line};`,
};

export const render = ({ wx, ok }) => {
  if (!wx?.current) return <div className={panel}><Head title={`Weather / ${PLACE.name}`} meta={ok === false ? "Offline" : "Loading"} live={ok !== false} /></div>;
  const now = new Date(), cur = wx.current, d = wx.daily, h = wx.hourly;
  const today = sun(wx, now);
  const first = h.time.findIndex(t => new Date(t) >= new Date(now.getTime() - 36e5));
  const hours = [0, 2, 4, 6, 8, 10].map(k => first + k).filter(i => i >= 0 && i < h.time.length);
  const days = d.time.map((t, i) => ({ t: parseDay(t), i })).filter(x => dayDiff(now, x.t) >= 1).slice(0, 5);
  const lo = Math.min(...days.map(x => d.temperature_2m_min[x.i])), hi = Math.max(...days.map(x => d.temperature_2m_max[x.i]));
  const span = Math.max(1, hi - lo);

  return (
    <div className={panel}>
      <Head title={`Weather / ${PLACE.name}`} meta={today ? `${hm(today.rise)} ↑ ${hm(today.set)} ↓` : null} live={ok !== false} />
      <div className={s.now}>
        <Icon code={cur.weather_code} day={!!cur.is_day} size={34} />
        <div>
          <div className={s.temp}>{Math.round(cur.temperature_2m)}°</div>
          <div style={{ color: C.dim, fontSize: 11 }}>{sky(cur.weather_code)[1]}</div>
        </div>
        <div className={s.side}>
          Feels {Math.round(cur.apparent_temperature)}°<br />
          Wind {Math.round(cur.wind_speed_10m)} km/h<br />
          Humidity {cur.relative_humidity_2m}%<br />
          H {Math.round(d.temperature_2m_max[0])}° · L {Math.round(d.temperature_2m_min[0])}°
        </div>
      </div>

      <div className={s.hours}>
        {hours.map(i => (
          <div className={s.hour} key={i}>
            <span className={S.label}>{pad(new Date(h.time[i]).getHours())}</span>
            <Icon code={h.weather_code[i]} day={!!h.is_day[i]} size={15} />
            <span style={{ fontWeight: 600 }}>{Math.round(h.temperature_2m[i])}°</span>
            <span style={{ color: C.faint, fontSize: 10 }}>{h.precipitation_probability[i] ?? 0}%</span>
          </div>
        ))}
      </div>

      <div className={S.rule} />
      <div className={s.days}>
        {days.map(({ t, i }) => {
          const a = d.temperature_2m_min[i], b = d.temperature_2m_max[i];
          return (
            <div className={s.day} key={i}>
              <span className={S.label} style={{ color: C.dim }}>{WD[t.getDay()]}</span>
              <Icon code={d.weather_code[i]} size={14} />
              <span style={{ color: C.faint, fontSize: 10 }}>{d.precipitation_probability_max[i] ?? 0}%</span>
              <span style={{ color: C.dim, textAlign: "right" }}>{Math.round(a)}°</span>
              <div className={s.track}>
                <div style={{ position: "absolute", top: 0, bottom: 0, left: `${((a - lo) / span) * 100}%`, width: `${Math.max(4, ((b - a) / span) * 100)}%`, background: `linear-gradient(90deg, ${C.copper}88, ${C.copper})` }} />
              </div>
              <span style={{ fontWeight: 600 }}>{Math.round(b)}°</span>
            </div>
          );
        })}
      </div>
    </div>
  );
};
