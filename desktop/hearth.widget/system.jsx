// SYSTEM / <this Mac>, right edge: CPU with a three-minute trace, load, memory and disk, then the
// busiest processes grouped by name (so twenty "Code Helper"s read as one line).
import { css } from "uebersicht";
import { C, F, S, panel, Head, Bar, Spark, keep, bytes } from "./lib/hud.jsx";

export const refreshFrequency = 3000;
export const command = `scutil --get ComputerName
top -l 2 -n 0 -s 1 | awk '/^CPU usage/ { print 100 - $7 }' | tail -1
sysctl -n hw.ncpu hw.memsize vm.loadavg kern.boottime
vm_stat
df -k /System/Volumes/Data | tail -1
echo ---
ps -Aeo pcpu=,rss=,comm= -r | head -60`;

const HISTORY = 60;
const parse = (out, prev) => {
  const [head, procs] = out.split("\n---\n");
  const l = head.split("\n");
  const page = Number((head.match(/page size of (\d+)/) || [])[1] || 16384);
  const vm = k => Number((head.match(new RegExp(`${k}:\\s+(\\d+)`)) || [])[1] || 0) * page;
  const df = l.find(x => x.includes("/System/Volumes/Data")).trim().split(/\s+/);
  const groups = {};
  for (const row of (procs || "").trim().split("\n")) {
    const m = row.trim().match(/^([\d.]+)\s+(\d+)\s+(.+)$/);
    if (!m) continue;
    const name = m[3].split("/").pop();
    const g = groups[name] || (groups[name] = { name, cpu: 0, rss: 0, n: 0 });
    g.cpu += Number(m[1]); g.rss += Number(m[2]) * 1024; g.n++;
  }
  const cpu = Number(l[1]);
  return {
    host: l[0], cpu, cores: Number(l[2]), mem: Number(l[3]),
    load: l[4].replace(/[{}]/g, "").trim().split(/\s+/).map(Number),
    boot: Number((l[5].match(/sec = (\d+)/) || [])[1]) * 1000,
    used: vm("Anonymous pages") - vm("Pages purgeable") + vm("Pages wired down") + vm("Pages occupied by compressor"),
    disk: { used: Number(df[2]) * 1024, total: Number(df[1]) * 1024 },
    procs: Object.values(groups).sort((a, b) => b.cpu - a.cpu).slice(0, 12),
    trace: [...(prev.trace || []), cpu].slice(-HISTORY),
  };
};
export const initialState = { trace: [], ok: null };
export const updateState = keep(parse);
export const className = css`top: 48px; right: 24px; width: 260px;`;

const s = {
  big: css`display: flex; justify-content: space-between; align-items: baseline;`,
  pct: css`font-family: ${F.num}; font-weight: 600; font-size: 30px; line-height: 1; color: ${C.copper}; font-variant-numeric: tabular-nums;`,
  stat: css`display: grid; gap: 5px; margin-top: 10px;`,
  row: css`display: flex; justify-content: space-between; align-items: baseline; gap: 8px;`,
  proc: css`display: grid; grid-template-columns: minmax(0, 1fr) 46px 38px; gap: 8px; padding: 2.5px 0; font-size: 11px; align-items: baseline;`,
};
const uptime = ms => { const m = Math.floor(ms / 6e4), d = Math.floor(m / 1440), h = Math.floor(m / 60) % 24; return d ? `${d}d ${h}h` : `${h}h ${m % 60}m`; };

export const render = ({ host, cpu, cores, mem, load, boot, used, disk, procs, trace, ok }) => {
  if (cpu == null) return <div className={panel}><Head title="System" meta="Sampling" /></div>;
  return (
    <div className={panel}>
      <Head title={`System / ${host}`} meta={`Up ${uptime(Date.now() - boot)}`} live={ok !== false} />
      <div className={s.big}>
        <span className={S.label}>CPU · {cores} cores</span>
        <span className={s.pct}>{Math.round(cpu)}<small style={{ fontSize: 13, color: C.faint, marginLeft: 3 }}>%</small></span>
      </div>
      <div style={{ marginTop: 8 }}><Spark values={trace} width={230} height={34} max={100} /></div>
      <div className={S.meta} style={{ marginTop: 5 }}>Load {load.map(v => v.toFixed(2)).join(" · ")}</div>

      <div className={s.stat}>
        <div className={s.row}><span className={S.label}>Memory</span><span className={S.num}><b>{(used / 1e9).toFixed(1)}</b> <span style={{ color: C.faint }}>/ {(mem / 1e9).toFixed(1)} GB</span></span></div>
        <Bar value={used / mem} color={used / mem > .85 ? C.amber : C.copper} />
        <div className={s.row} style={{ marginTop: 6 }}><span className={S.label}>Disk</span><span className={S.num}><b>{(disk.used / 1e9).toFixed(1)}</b> <span style={{ color: C.faint }}>/ {(disk.total / 1e9).toFixed(0)} GB</span></span></div>
        <Bar value={disk.used / disk.total} color={disk.used / disk.total > .9 ? C.red : C.copper} />
      </div>

      <div className={S.rule} />
      <div className={s.proc} style={{ paddingBottom: 4 }}><span className={S.label}>Top processes</span><span className={S.label} style={{ textAlign: "right" }}>Mem</span><span className={S.label} style={{ textAlign: "right" }}>CPU</span></div>
      {procs.map(p => (
        <div className={s.proc} key={p.name}>
          <span className={S.ell} style={{ color: C.dim }}>{p.name}{p.n > 1 && <span style={{ color: C.faint }}> ×{p.n}</span>}</span>
          <span className={S.num} style={{ textAlign: "right", color: C.faint }}>{bytes(p.rss)}</span>
          <span className={S.num} style={{ textAlign: "right", fontWeight: 600, color: p.cpu > 50 ? C.amber : C.ink }}>{p.cpu.toFixed(1)}%</span>
        </div>
      ))}
    </div>
  );
};
