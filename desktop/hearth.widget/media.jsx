// MEDIA / NOW PLAYING, top right: the track playing in Music or Spotify, with progress.
// Each app is only asked when it's already running, so the widget never launches one.
// The first time, macOS asks whether Übersicht may control Music/Spotify: allow it.
import { css } from "uebersicht";
import { C, F, S, panel, Head, Bar, keep, pad } from "./lib/hud.jsx";

export const refreshFrequency = 3000;
const ask = (app, durationScale) => `pgrep -xq ${app} && osascript -e 'tell application "${app}" to if player state is not stopped then return "${app}" & tab & (player state as text) & tab & name of current track & tab & artist of current track & tab & album of current track & tab & (player position as text) & tab & ((duration of current track) ${durationScale} as text)' 2>/dev/null`;
export const command = `${ask("Spotify", "/ 1000")} || ${ask("Music", "")} || true`;
export const initialState = { track: null, ok: null };
export const updateState = keep(out => {
  const f = out.trim().split("\t");
  if (f.length < 7) return { track: null };
  const num = v => Number(String(v).replace(",", "."));
  return { track: { app: f[0], state: f[1], name: f[2], artist: f[3], album: f[4], pos: num(f[5]), dur: num(f[6]) } };
});
export const className = css`top: 48px; right: 296px; width: 264px;`;

const mmss = t => `${Math.floor(t / 60)}:${pad(Math.floor(t % 60))}`;
const s = {
  name: css`font-size: 14px; font-weight: 600; margin-top: 2px;`,
  by: css`color: ${C.dim}; font-size: 11px;`,
  times: css`display: flex; justify-content: space-between; margin-top: 5px; font-family: ${F.num}; font-size: 10px; color: ${C.faint}; font-variant-numeric: tabular-nums;`,
};

export const render = ({ track }) => (
  <div className={panel}>
    <Head title="Media / Now playing" meta={track ? `${track.app} · ${track.state}` : "Idle"} />
    {track ? (
      <div>
        <div className={`${s.name} ${S.ell}`}>{track.name}</div>
        <div className={`${s.by} ${S.ell}`}>{track.artist}{track.album && <span style={{ color: C.faint }}> — {track.album}</span>}</div>
        <div style={{ marginTop: 10 }}><Bar value={track.dur ? track.pos / track.dur : 0} color={track.state === "playing" ? C.copper : C.faint} /></div>
        <div className={s.times}><span>{mmss(track.pos)}</span><span>{mmss(track.dur)}</span></div>
      </div>
    ) : <p className={S.note}>Nothing playing right now.</p>}
  </div>
);
