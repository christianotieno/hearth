"use strict";
/* Personal control room: launch goals, jobs, the Sunday review, GitHub, messages and social accounts. Served only to the Mac Hearth runs on. */
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = n => String(n).padStart(2, "0");
const hm = d => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const compact = n => n == null ? "–" : new Intl.NumberFormat("en", { notation: n >= 10000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(n);
function ago(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "now";
  if (s < 3600) return `${Math.round(s / 60)}m`;
  if (s < 86400) return `${Math.round(s / 3600)}h`;
  if (s < 86400 * 7) return `${Math.round(s / 86400)}d`;
  return new Date(iso).toLocaleDateString([], { day: "numeric", month: "short" });
}
const ok = d => d && d.status === "ok";
let data = null, toastTimer;
function toast(msg) { $("#toast-msg").textContent = msg; $("#toast").hidden = false; $("#toast-undo").hidden = true; undoFn = null; clearTimeout(toastTimer); toastTimer = setTimeout(() => { $("#toast").hidden = true; }, 5000); }
function setConn(cls, text) { const el = $("#conn"); el.className = `conn ${cls}`; el.textContent = text; }

/* ---------- Shared bits ---------- */
function setupNote(d, what) {
  if (d?.status === "error") return `<p class="stale">${esc(what)}: ${esc(d.error)}</p>`;
  return `<div class="setup"><span class="label">Not connected</span><p>${esc(d?.setup || "")}</p></div>`;
}
function staleNote(d) { return d?.stale ? `<p class="stale">Showing the last good update. ${esc(d.error || "")}</p>` : ""; }
/* A small trend line over the recorded days, with the change over 30 days. */
function trend(series) {
  if (!series || series.length < 2) return { svg: "", delta: "" };
  const vals = series.map(p => p[1]), lo = Math.min(...vals), hi = Math.max(...vals), w = 120, h = 28;
  const pts = vals.map((v, i) => `${(i / (vals.length - 1) * w).toFixed(1)},${(h - 2 - (hi === lo ? .5 : (v - lo) / (hi - lo)) * (h - 4)).toFixed(1)}`);
  const cutoff = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const base = series.find(p => p[0] >= cutoff) || series[0], diff = vals[vals.length - 1] - base[1];
  return {
    svg: `<svg class="spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><polyline points="${pts.join(" ")}" fill="none" stroke="var(--copper)" stroke-width="1.5"/></svg>`,
    delta: diff ? `<span class="delta ${diff > 0 ? "up" : "down"}">${diff > 0 ? "+" : "−"}${compact(Math.abs(diff))} in 30d</span>` : `<span class="delta">No change in 30d</span>`,
  };
}

/* ---------- Telemetry ---------- */
function renderTele() {
  const m = data.messages, g = data.github, s = data.social;
  const sources = [["Gmail", m.gmail], ["Messages", m.imessage], ["WhatsApp", m.whatsapp]];
  const unread = sources.reduce((t, [, d]) => t + (ok(d) ? d.unread : 0), 0);
  $("#t-msg").innerHTML = `${unread}<small>unread</small>`;
  $("#t-msg-s").innerHTML = sources.map(([n, d]) => `${n} <b>${ok(d) ? d.unread : "–"}</b>`).join(" · ");
  $("#t-msg-c").className = `t ${unread ? "warm" : ""}`;
  $("#nav-msg").textContent = unread || "";
  if (ok(g)) {
    $("#t-gh").innerHTML = `${compact(g.contributions.total)}<small>contributions</small>`;
    $("#t-gh-s").innerHTML = `Streak <b>${plural(g.contributions.current, "day")}</b> · longest ${g.contributions.longest}`;
    $("#t-rev").innerHTML = `${g.reviews.count}<small>${g.reviews.count === 1 ? "review" : "reviews"}</small>`;
    $("#t-rev-s").innerHTML = `<b>${g.pulls.open}</b> open PRs · ${g.notifications == null ? "–" : g.notifications >= 50 ? "50+" : g.notifications} notifications`;
    $("#t-rev-c").className = `t ${g.reviews.count ? "hot" : ""}`;
    $("#nav-gh").textContent = g.reviews.count || "";
  } else { $("#t-gh").textContent = "–"; $("#t-gh-s").textContent = "GitHub not connected"; $("#t-rev").textContent = "–"; $("#t-rev-s").textContent = ""; }
  const accounts = [["X", ok(s.x) && s.x.followers], ["Instagram", ok(s.instagram) && s.instagram.followers], ["LinkedIn", s.linkedin.manual.followers]];
  const reach = accounts.reduce((t, [, n]) => t + (n || 0), 0);
  $("#t-soc").innerHTML = `${compact(reach)}<small>followers</small>`;
  $("#t-soc-s").innerHTML = accounts.map(([n, v]) => `${n} <b>${v ? compact(v) : "–"}</b>`).join(" · ");

  const bits = [];
  if (unread) bits.push(`<strong>${plural(unread, "unread message")}</strong>`);
  if (ok(g) && g.reviews.count) bits.push(`<span class="hot">${plural(g.reviews.count, "review")} waiting on you</span>`);
  if (ok(g)) bits.push(g.contributions.current ? `a ${g.contributions.current}-day contribution streak` : "no contributions yet today");
  $("#brief").innerHTML = bits.length ? `${bits.join(", ").replace(/^./, c => c.toUpperCase())}.` : "GitHub, messages and social accounts.";
}

/* ---------- GitHub ---------- */
function heatmap(days) {
  const counts = days.map(d => d.count).filter(Boolean).sort((a, b) => a - b);
  const q = p => counts.length ? counts[Math.min(counts.length - 1, Math.floor(p * counts.length))] : 1;
  const steps = [q(.25), q(.5), q(.75)];
  const level = n => !n ? 0 : n <= steps[0] ? 1 : n <= steps[1] ? 2 : n <= steps[2] ? 3 : 4;
  const lead = new Date(`${days[0].date}T12:00`).getDay();  // GitHub's weeks start on Sunday
  const S = 11, G = 2, cells = [], months = [];
  let lastMonth = -1;
  days.forEach((d, i) => {
    const k = i + lead, col = Math.floor(k / 7), row = k % 7, dt = new Date(`${d.date}T12:00`);
    if (row === 0 && dt.getMonth() !== lastMonth && dt.getDate() <= 7) { months.push(`<text x="${col * (S + G)}" y="8">${dt.toLocaleDateString([], { month: "short" })}</text>`); lastMonth = dt.getMonth(); }
    cells.push(`<rect x="${col * (S + G)}" y="${14 + row * (S + G)}" width="${S}" height="${S}" class="l${level(d.count)}"><title>${d.count ? plural(d.count, "contribution") : "No contributions"} on ${dt.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}</title></rect>`);
  });
  const cols = Math.ceil((days.length + lead) / 7), w = cols * (S + G), h = 14 + 7 * (S + G);
  return `<div class="heat-wrap"><svg class="heat" viewBox="0 0 ${w} ${h}" role="img" aria-label="Contribution calendar for the last year">${months.join("")}${cells.join("")}</svg></div>
    <div class="heat-key"><span>Less</span>${[0, 1, 2, 3, 4].map(l => `<i class="l${l}"></i>`).join("")}<span>More</span></div>`;
}
function renderGitHub() {
  const g = data.github;
  if (!ok(g)) { $("#gh").innerHTML = setupNote(g, "GitHub"); $("#gh-hint").textContent = ""; return; }
  const c = g.contributions, t = trend(data.history["github.followers"]);
  $("#gh-hint").innerHTML = `<a href="${esc(g.url)}" target="_blank" rel="noopener">@${esc(g.login)} ↗</a>`;
  const reviewRows = g.reviews.items.map(p => `<li><a href="${esc(p.url)}" target="_blank" rel="noopener"><span class="row-title">${esc(p.title)}</span><span class="row-sub">${esc(p.repo)}${p.author ? ` · ${esc(p.author)}` : ""}</span></a><span class="row-time">${ago(p.updated)}</span></li>`).join("");
  const prRows = g.pulls.items.slice(0, 5).map(p => `<li><a href="${esc(p.url)}" target="_blank" rel="noopener"><span class="row-title">${p.draft ? `<i class="tag">Draft</i>` : p.review === "APPROVED" ? `<i class="tag ok">Approved</i>` : p.review === "CHANGES_REQUESTED" ? `<i class="tag hot">Changes</i>` : ""}${esc(p.title)}</span><span class="row-sub">${esc(p.repo)}</span></a><span class="row-time">${ago(p.updated)}</span></li>`).join("");
  const langTotal = g.languages.reduce((t, l) => t + l.repos, 0) || 1;
  $("#gh").innerHTML = `${staleNote(g)}
    ${heatmap(c.days)}
    <div class="stat-row">
      <div><b>${compact(c.total)}</b><span>Contributions</span></div>
      <div><b>${compact(c.commits)}</b><span>Commits</span></div>
      <div><b>${compact(c.prs)}</b><span>Pull requests</span></div>
      <div><b>${compact(c.reviews)}</b><span>Reviews</span></div>
      <div><b>${compact(g.followers)}</b><span>Followers</span>${t.delta}</div>
      <div><b>${compact(g.stars)}</b><span>Stars</span></div>
    </div>
    <div class="sub-head"><span class="label">Reviews waiting</span><span class="hint">${g.reviews.count}</span></div>
    ${g.reviews.count ? `<ul class="rows">${reviewRows}</ul>` : `<p class="note">No pull requests waiting for your review.</p>`}
    <div class="sub-head"><span class="label">Your open pull requests</span><span class="hint">${g.pulls.open}</span></div>
    ${g.pulls.open ? `<ul class="rows">${prRows}</ul>` : `<p class="note">No open pull requests.</p>`}
    <div class="sub-head"><span class="label">Top repositories</span><span class="hint">${g.repos} public</span></div>
    <ul class="rows repos">${g.top.map(r => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener"><span class="row-title">${r.color ? `<i class="dot" style="background:${esc(r.color)}"></i>` : ""}${esc(r.name)}</span><span class="row-sub">${esc(r.language || "")}${r.views != null ? ` · ${plural(r.views, "view")} in 14 days` : ""}</span></a><span class="row-num">★ ${r.stars}</span></li>`).join("")}</ul>
    <div class="langs" aria-label="Languages by repository">${g.languages.map(l => `<i style="flex:${l.repos};background:${esc(l.color || "var(--faint)")}" title="${esc(l.name)}: ${plural(l.repos, "repo")}"></i>`).join("")}</div>
    <div class="lang-key">${g.languages.map(l => `<span><i style="background:${esc(l.color || "var(--faint)")}"></i>${esc(l.name)} ${Math.round(l.repos / langTotal * 100)}%</span>`).join("")}</div>`;
}

/* ---------- Health (Apple Health via Health Auto Export) ---------- */
const HM = {  // what to show, in order: label, unit, decimals, whether higher is better (for the "vs usual" colour)
  resting_heart_rate: ["Resting heart rate", "bpm", 0, false], heart_rate_variability: ["Heart rate variability", "ms", 0, true],
  step_count: ["Steps", "", 0, true], active_energy: ["Active energy", "kcal", 0, true], apple_exercise_time: ["Exercise", "min", 0, true],
  walking_running_distance: ["Walk + run", "km", 1, true], vo2_max: ["VO₂ max", "", 1, true], weight_body_mass: ["Weight", "kg", 1, null],
  body_fat_percentage: ["Body fat", "%", 1, null], blood_oxygen_saturation: ["Blood oxygen", "%", 0, true], respiratory_rate: ["Breathing rate", "/min", 1, null],
  flights_climbed: ["Floors climbed", "", 0, true],
};
const hours = h => `${Math.floor(h)}h ${pad(Math.round(h % 1 * 60))}m`;
function usual(series, days = 30) {
  const cutoff = new Date(Date.now() - days * 864e5).toLocaleDateString("en-CA"), today = new Date().toLocaleDateString("en-CA");
  const vals = series.filter(p => p[0] >= cutoff && p[0] < today).map(p => p[1]);
  return vals.length >= 3 ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
}
function versus(value, base, higherBetter) {
  if (base == null || !base) return "";
  const pct = (value - base) / base * 100;
  if (Math.abs(pct) < 3) return `<span class="delta">About your usual</span>`;
  const good = higherBetter == null ? null : (pct > 0) === higherBetter;
  return `<span class="delta ${good == null ? "" : good ? "up" : "down"}">${pct > 0 ? "+" : "−"}${Math.abs(Math.round(pct))}% vs 30-day usual</span>`;
}
function healthSetup(h) {
  const urls = h.urls.length ? h.urls : ["http://<this Mac>.local:8787/api/health/ingest"];
  return `<div class="setup"><span class="label">Not connected</span><p>${esc(h.setup)}</p></div>
    <ol class="steps">
      <li>Install <b>Health Auto Export</b> on the iPhone and allow it to read Health.</li>
      <li>Automations → <b>New automation</b> → <b>REST API</b>. URL, at home: <code>${esc(urls[0])}</code>${urls[1] ? `<br>Away too, through Tailscale: <code>${esc(urls[1])}</code>` : ""}</li>
      <li>Headers → add <code>X-Hearth-Key</code> with the key: <button type="button" class="linkish" id="hl-key">Show key</button> <code id="hl-key-val" hidden></code></li>
      <li>Export format <b>JSON</b>, <b>Aggregate data</b> on, aggregation <b>Days</b>, date range covering the <b>last 7 days</b>, sync <b>hourly</b>.</li>
      <li>Metrics: sleep analysis, resting heart rate, heart rate variability, heart rate, step count, active energy, exercise time, walking + running distance, VO₂ max, weight, blood oxygen, respiratory rate.</li>
      <li>For history, run it once by hand with the last 60 days.</li>
    </ol>`;
}
function renderHealth() {
  const h = data.health;
  if (!ok(h)) { $("#hl-hint").textContent = ""; $("#hl").innerHTML = healthSetup(h); return; }
  const s = h.series, mins = (Date.now() - new Date(h.synced)) / 6e4;
  $("#hl-hint").innerHTML = `Synced <span class="${mins > 360 ? "unread" : ""}">${ago(h.synced)}${mins < 1 ? "" : " ago"}</span> · <button type="button" class="linkish" id="hl-setup">Setup</button>`;
  const sleep = s.sleep_analysis || [], night = sleep[sleep.length - 1];
  const sleepAvg = usual(sleep);
  const stage = night ? night[2] : {}, stageTotal = (stage.deep || 0) + (stage.core || 0) + (stage.rem || 0) + (stage.awake || 0) || 1;
  const nights = sleep.slice(-14), most = Math.max(...nights.map(n => n[1]), 8);
  const sleepCard = night ? `<div class="hl-sleep">
      <div><span class="label">Sleep / ${new Date(`${night[0]}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>
        <b class="big">${hours(night[1])}</b>${versus(night[1], sleepAvg, true)}
        ${stage.deep || stage.rem ? `<div class="stages">${["deep", "core", "rem", "awake"].map(k => stage[k] ? `<i class="st-${k}" style="flex:${stage[k] / stageTotal}" title="${k}: ${hours(stage[k])}"></i>` : "").join("")}</div>
        <div class="stage-key">${["deep", "core", "rem", "awake"].filter(k => stage[k]).map(k => `<span><i class="st-${k}"></i>${k === "rem" ? "REM" : k[0].toUpperCase() + k.slice(1)} ${hours(stage[k])}</span>`).join("")}</div>` : ""}</div>
      <div class="nights" aria-label="Sleep, last ${nights.length} nights">${nights.map(n => `<div title="${new Date(`${n[0]}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}: ${hours(n[1])}"><i style="height:${n[1] / most * 100}%" class="${n[1] < 6 ? "short" : ""}"></i></div>`).join("")}</div></div>` : "";
  const today = new Date().toLocaleDateString("en-CA");
  const tiles = Object.entries(HM).filter(([k]) => s[k]?.length).map(([k, [label, unit, dp, better]]) => {
    const pts = s[k], last = pts[pts.length - 1], isToday = last[0] === today;
    const t = trend(pts.map(p => [p[0], p[1]]));
    const val = last[1].toLocaleString("en", { maximumFractionDigits: dp, minimumFractionDigits: dp });
    return `<div class="hl-tile"><span class="label">${label}</span><div><b>${val}</b><small>${unit}</small></div>
      <span class="small">${isToday ? "Today" : new Date(`${last[0]}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric" })}</span>${versus(last[1], usual(pts), better)}${t.svg}</div>`;
  });
  const hrv = s.heart_rate_variability, rhr = s.resting_heart_rate;
  let recovery = "";
  if (hrv?.length && rhr?.length) {
    const dh = (hrv[hrv.length - 1][1] - (usual(hrv) || hrv[hrv.length - 1][1])) / (usual(hrv) || 1), dr = rhr[rhr.length - 1][1] - (usual(rhr) || rhr[rhr.length - 1][1]);
    recovery = dh > .05 && dr <= 1 ? "Heart rate variability is above your usual and resting heart rate isn't up: your body looks well recovered."
      : dh < -.1 || dr >= 4 ? "Heart rate variability is below your usual or resting heart rate is up: a sign of strain, short sleep or illness. An easier day may suit."
      : "Heart rate variability and resting heart rate are near your usual.";
  }
  $("#hl").innerHTML = `${sleepCard}${recovery ? `<p class="recovery">${recovery}</p>` : ""}<div class="hl-tiles">${tiles.join("")}</div>
    <p class="small">From Apple Health through Health Auto Export. Not medical advice; your doctor knows best.</p><div id="hl-setup-box" hidden>${healthSetup({ ...h, setup: "Health Auto Export is sending data. These are the settings it uses." })}</div>`;
}
$("#hl").addEventListener("click", async e => {
  if (e.target.id === "hl-key") {
    const v = $("#hl-key-val");
    if (!v.hidden) { v.hidden = true; e.target.textContent = "Show key"; return; }
    try { v.textContent = (await (await fetch("/api/control/health/key")).json()).key || "(no key set)"; v.hidden = false; e.target.textContent = "Hide"; } catch { toast("Couldn't load the key"); }
  }
});
document.addEventListener("click", e => { if (e.target.id === "hl-setup") $("#hl-setup-box").hidden = !$("#hl-setup-box").hidden; });

/* ---------- Fitness (Strava) ---------- */
const SPORT = { Run: "Run", TrailRun: "Trail run", Walk: "Walk", Hike: "Hike", Ride: "Ride", VirtualRide: "Indoor ride", GravelRide: "Gravel ride",
  MountainBikeRide: "MTB ride", Swim: "Swim", WeightTraining: "Weights", Workout: "Workout", Yoga: "Yoga", Rowing: "Row" };
const dur = s => s >= 3600 ? `${Math.floor(s / 3600)}h ${pad(Math.round(s % 3600 / 60))}m` : `${Math.round(s / 60)} min`;
const km = n => n >= 100 ? Math.round(n).toString() : n.toFixed(1);
function pace(a) {
  if (!a.km || !a.secs) return "";
  if (/Run|Walk|Hike/.test(a.type)) { const s = a.secs / a.km; return `${Math.floor(s / 60)}:${pad(Math.round(s % 60))} /km`; }
  if (a.type === "Swim") { const s = a.secs / (a.km * 10); return `${Math.floor(s / 60)}:${pad(Math.round(s % 60))} /100m`; }
  return `${(a.km / (a.secs / 3600)).toFixed(1)} km/h`;
}
/* Strava's route shape: Google's polyline encoding at five decimals, drawn as a small outline. */
function routeSvg(encoded) {
  if (!encoded) return `<span class="route none"></span>`;
  const pts = []; let i = 0, lat = 0, lon = 0;
  while (i < encoded.length) {
    for (const axis of [0, 1]) {
      let shift = 0, result = 0, b;
      do { b = encoded.charCodeAt(i++) - 63; result |= (b & 31) << shift; shift += 5; } while (b >= 32);
      const d = result & 1 ? ~(result >> 1) : result >> 1;
      if (axis === 0) lat += d; else lon += d;
    }
    pts.push([lon / 1e5, lat / 1e5]);
  }
  if (pts.length < 2) return `<span class="route none"></span>`;
  const k = Math.cos(pts[0][1] * Math.PI / 180), xs = pts.map(p => p[0] * k), ys = pts.map(p => p[1]);
  const x0 = Math.min(...xs), y0 = Math.max(...ys), span = Math.max(Math.max(...xs) - x0, y0 - Math.min(...ys)) || 1;
  const path = pts.map((p, j) => `${j ? "L" : "M"}${(4 + (xs[j] - x0) / span * 32).toFixed(1)},${(4 + (y0 - ys[j]) / span * 32).toFixed(1)}`).join("");
  return `<svg class="route" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true"><path d="${path}" fill="none" stroke="var(--copper)" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
}
function renderFitness() {
  const f = data.fitness;
  if (!ok(f)) {
    $("#fit-hint").textContent = "";
    $("#fit").innerHTML = setupNote(f, "Strava") + (f?.connect ? `<a class="btn connect" href="/control/strava/connect">Connect Strava →</a>` : "");
    return;
  }
  const week = f.weeks[f.weeks.length - 1], top = Math.max(...f.weeks.map(w => w.km), 1), t = f.totals;
  $("#fit-hint").innerHTML = `<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.name)} ↗</a>`;
  $("#fit").innerHTML = `${staleNote(f)}
    <div class="stat-row">
      <div><b>${km(week.km)}</b><span>km this week</span></div>
      <div><b>${week.secs ? dur(week.secs) : "–"}</b><span>${plural(week.count, "activity").replace("activitys", "activities")}</span></div>
      <div><b>${km(t.run.recent.km)}</b><span>km run, 4 weeks</span></div>
      <div><b>${km(t.run.ytd.km)}</b><span>km run this year</span></div>
      <div><b>${km(t.ride.ytd.km)}</b><span>km ridden this year</span></div>
      <div><b>${compact(Math.round(t.run.all.km + t.ride.all.km + t.swim.all.km))}</b><span>km all time</span></div>
    </div>
    <div class="weeks" role="img" aria-label="Distance per week for the last ${f.weeks.length} weeks">${f.weeks.map((w, i) => `<div class="${i === f.weeks.length - 1 ? "now" : ""}" title="Week of ${new Date(`${w.start}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })}: ${km(w.km)} km in ${plural(w.count, "activity").replace("activitys", "activities")}"><i style="height:${Math.max(w.km ? 3 : 1, w.km / top * 100)}%"></i><span>${new Date(`${w.start}T12:00`).getDate()}</span></div>`).join("")}</div>
    <div class="sub-head"><span class="label">Recent activities</span><span class="hint"><button type="button" class="linkish" id="strava-off">Disconnect</button></span></div>
    ${f.recent.length ? `<ul class="rows acts">${f.recent.map(a => `<li>${routeSvg(a.route)}<a href="${esc(a.url)}" target="_blank" rel="noopener"><span class="row-title">${esc(a.name)}</span><span class="row-sub">${esc(SPORT[a.type] || a.type)} · ${a.km ? `${km(a.km)} km · ` : ""}${dur(a.secs)}${pace(a) ? ` · ${pace(a)}` : ""}${a.hr ? ` · ♥ ${Math.round(a.hr)}` : ""}${a.climb >= 20 ? ` · ↑ ${Math.round(a.climb)} m` : ""}</span></a><span class="row-time">${ago(a.at.replace("Z", ""))}</span></li>`).join("")}</ul>`
      : `<p class="note">No activities in the last ${f.weeks.length} weeks.</p>`}`;
}
$("#fit").addEventListener("click", async e => {
  if (e.target.id !== "strava-off") return;
  if (!e.target.classList.contains("armed")) { e.target.classList.add("armed"); e.target.textContent = "Disconnect Strava?"; return; }
  await fetch("/api/control/strava/disconnect", { method: "POST" });
  toast("Strava disconnected. Remove Hearth under Strava → Settings → My Apps too."); load();
});
{
  const q = new URLSearchParams(location.search).get("strava");
  if (q) { toast(q === "connected" ? "Strava connected" : q); history.replaceState(null, "", "/control#fitness"); }
}

/* ---------- Advent of Code ---------- */
function countdown(iso) {
  const s = Math.max(0, (new Date(iso) - Date.now()) / 1000), d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600);
  return d ? `${d}d ${h}h` : `${h}h ${Math.floor(s % 3600 / 60)}m`;
}
function renderAoc() {
  const a = data.aoc;
  const next = new Date(a.next_start).getFullYear();
  $("#aoc-hint").innerHTML = a.live ? `<b class="unread">Day ${Math.min(a.puzzles, new Date().getUTCDate())} is open</b>` : `${next} starts in <b>${countdown(a.next_start)}</b>`;
  $("#aoc-sub").textContent = `${a.year} event · ${a.puzzles} puzzles`;
  if (!ok(a)) { $("#aocb").innerHTML = setupNote(a, "Advent of Code"); return; }
  const me = a.me, maxStars = Math.max(...a.years.map(y => y.stars), 1);
  const grid = me ? `<div class="aoc-days" style="--n:${a.puzzles}">${me.days.map((n, i) => `<span class="s${n}" title="Day ${i + 1}: ${n ? plural(n, "star") : "not solved"}"><i>${i + 1}</i>${n === 2 ? "★" : n === 1 ? "☆" : ""}</span>`).join("")}</div>` : "";
  $("#aocb").innerHTML = `${staleNote(a)}
    <div class="stat-row">
      <div><b>${a.this_year}</b><span>Stars in ${a.year} of ${a.puzzles * 2}</span></div>
      <div><b>${a.total}</b><span>Stars all time</span></div>
      ${me ? `<div><b>${me.score}</b><span>Leaderboard score</span></div><div><b>${me.rank ? `#${me.rank}` : "–"}</b><span>of ${a.board.size} on the board</span></div>` : ""}
    </div>
    ${grid}
    ${a.board ? `<div class="sub-head"><span class="label">Private leaderboard</span><span class="hint"><a href="${esc(a.board.url)}" target="_blank" rel="noopener">Open ↗</a></span></div>
      <ul class="rows">${a.board.top.map((m, i) => `<li class="${m.me ? "is-me" : ""}"><span class="row-title">${i + 1}. ${esc(m.name)}${m.me ? ` <i class="tag ok">You</i>` : ""}</span><span class="row-num">${m.score} pts · ★ ${m.stars}</span></li>`).join("")}</ul>`
      : `<p class="small">Add HEARTH_AOC_LEADERBOARD to .env to see a leaderboard and your stars by day.</p>`}
    <div class="sub-head"><span class="label">Stars by year</span><span class="hint">${a.years.filter(y => y.stars).length} of ${a.years.length} events played</span></div>
    <div class="aoc-years">${a.years.map(y => `<div title="${y.year}: ${y.stars} of ${y.max} stars"><i style="height:${Math.max(2, y.stars / maxStars * 100)}%" class="${y.stars >= y.max ? "full" : ""}"></i><span>${String(y.year).slice(2)}</span></div>`).join("")}</div>`;
}

/* ---------- Network ---------- */
const mbit = b => b == null ? "–" : b >= 1e6 ? (b / 1e6).toFixed(b >= 1e8 ? 0 : 1) : (b / 1e6).toFixed(2);
const bytes = n => n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
const uptime = s => s == null ? "–" : s >= 86400 ? `${Math.floor(s / 86400)}d ${Math.floor(s % 86400 / 3600)}h` : `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m`;
function trafficChart(series) {
  if (series.length < 2) return `<p class="note">The traffic chart fills in over the next few minutes.</p>`;
  const w = 600, h = 110, top = Math.max(...series.map(s => Math.max(s.down, s.up)), 1e5);
  const t0 = series[0].t, t1 = series[series.length - 1].t, x = t => ((t - t0) / Math.max(1, t1 - t0) * w).toFixed(1);
  const y = v => (h - v / top * (h - 6)).toFixed(1);
  const area = key => `M0,${h} ${series.map(s => `L${x(s.t)},${y(s[key])}`).join(" ")} L${w},${h} Z`;
  const line = key => series.map((s, i) => `${i ? "L" : "M"}${x(s.t)},${y(s[key])}`).join(" ");
  const lat = series.filter(s => s.ms != null), lt = Math.max(...lat.map(s => s.ms), 20);
  const ly = v => (40 - v / lt * 36).toFixed(1);
  return `<svg class="traffic" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Download and upload over the last day">
      <path d="${area("down")}" fill="rgb(var(--copper-rgb) / .18)"/><path d="${line("down")}" fill="none" stroke="var(--copper)" stroke-width="1.5" vector-effect="non-scaling-stroke"/>
      <path d="${line("up")}" fill="none" stroke="var(--ink)" stroke-width="1" stroke-dasharray="3 2" vector-effect="non-scaling-stroke" opacity=".7"/></svg>
    <div class="chart-key"><span><i class="k-down"></i>Download</span><span><i class="k-up"></i>Upload</span><span class="hint">Peak ${mbit(top)} Mbit/s · since ${hm(new Date(t0 * 1000))}</span></div>
    ${lat.length > 1 ? `<svg class="latency" viewBox="0 0 ${w} 40" preserveAspectRatio="none" role="img" aria-label="Internet latency"><path d="${lat.map((s, i) => `${i ? "L" : "M"}${x(s.t)},${ly(s.ms)}`).join(" ")}" fill="none" stroke="var(--amber)" stroke-width="1.2" vector-effect="non-scaling-stroke"/></svg>
    <div class="chart-key"><span><i class="k-lat"></i>Internet latency</span><span class="hint">up to ${Math.round(lt)} ms</span></div>` : ""}`;
}
function renderNetwork() {
  const n = data.network;
  if (!ok(n)) { $("#net").innerHTML = setupNote(n, "Network"); $("#net-hint").textContent = ""; $("#nav-net").textContent = ""; return; }
  const g = n.gateway || {}, i = n.internet || {}, bad = n.connection !== "Connected" || (i.loss ?? 0) > 0;
  $("#net-hint").innerHTML = `${esc(n.router)} · <span class="${n.connection === "Connected" ? "" : "unread"}">${esc(n.connection || "Unknown")}</span>`;
  $("#nav-net").textContent = bad ? "!" : "";
  const days = new Map();
  for (const [d, v] of n.usage.down) days.set(d, { down: v, up: 0 });
  for (const [d, v] of n.usage.up) days.set(d, { ...(days.get(d) || { down: 0 }), up: v });
  const list = [...days.entries()].sort(), today = list.find(([d]) => d === new Date().toLocaleDateString("en-CA"))?.[1];
  const most = Math.max(...list.map(([, v]) => v.down + v.up), 1);
  $("#net").innerHTML = `
    <div class="stat-row">
      <div><b>${mbit(n.down_bps)}</b><span>Mbit/s down now</span></div>
      <div><b>${mbit(n.up_bps)}</b><span>Mbit/s up now</span></div>
      <div><b class="${(i.ms ?? 0) > 60 ? "warm" : ""}">${i.ms == null ? "–" : Math.round(i.ms)}</b><span>ms to the internet${i.loss ? ` · <span class="unread">${i.loss}% lost</span>` : ""}</span></div>
      <div><b>${g.ms == null ? "–" : g.ms.toFixed(1)}</b><span>ms to the router</span></div>
      <div><b>${uptime(n.uptime)}</b><span>Router uptime</span></div>
      ${n.devices ? `<div><b>${n.devices}</b><span>Devices seen</span></div>` : `<div><b>${today ? bytes(today.down + today.up) : "–"}</b><span>Used today</span></div>`}
    </div>
    ${trafficChart(n.series)}
    <div class="sub-head"><span class="label">Daily use</span><span class="hint">${today ? `Today ${bytes(today.down)} down · ${bytes(today.up)} up` : "Counting from now"}</span></div>
    ${list.length ? `<div class="usage">${list.map(([d, v]) => `<div title="${new Date(`${d}T12:00`).toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" })}: ${bytes(v.down)} down, ${bytes(v.up)} up"><i class="u-up" style="height:${v.up / most * 100}%"></i><i class="u-down" style="height:${v.down / most * 100}%"></i></div>`).join("")}</div>` : ""}
    <p class="small">Public IP <b>${esc(n.public.ip || "–")}</b>${n.public.country ? ` · ${esc(n.public.country)}` : ""}${n.public.edge ? ` · via Cloudflare ${esc(n.public.edge)}` : ""}. Jitter ${i.jitter == null ? "–" : i.jitter.toFixed(1)} ms.</p>`;
}

/* ---------- Messages ---------- */
function renderMessages() {
  const m = data.messages;
  const block = (name, d, link, src) => `<div class="msg-block"><div class="sub-head"><span class="label">${name}</span><span class="hint">${ok(d) ? `${d.unread ? `<b class="unread">${d.unread} unread</b>` : "All read"}${d.items.length > 4 ? ` · ${d.items.length} recent` : ""}` : ""}${link && ok(d) ? ` · <a href="${link}" target="_blank" rel="noopener">Open ↗</a>` : ""}</span></div>
    ${ok(d) ? staleNote(d) + (d.items.length ? `<ul class="rows msgs ${d.items.length > 4 ? "scrolls" : ""}" aria-label="${name} conversations">${d.items.map(i => `<li class="${i.unread ? "is-unread" : ""} ${reading && reading.src === src && String(reading.id) === String(i.id) ? "open" : ""}"><button type="button" class="msg-open" data-src="${src}" data-id="${esc(i.id)}" data-name="${esc(i.name)}"><span class="who-dot" aria-hidden="true"></span><div><span class="row-title">${esc(i.name)}${i.unread > 1 ? ` <i class="tag">${i.unread}</i>` : ""}</span><span class="row-sub">${i.mine ? "You: " : ""}${esc(i.preview)}</span></div><span class="row-time">${ago(i.at)}</span></button></li>`).join("")}</ul>` : `<p class="note">Nothing here.</p>`) : setupNote(d, name)}</div>`;
  // Keep each list's scroll position across the minute-by-minute refresh.
  const scroll = [...document.querySelectorAll("#msg .rows.msgs")].map(l => l.scrollTop);
  $("#msg").innerHTML = block("Gmail", m.gmail, "https://mail.google.com/mail/u/0/#inbox", "gmail") + block("iMessage / SMS", m.imessage, "", "imessage") + block("WhatsApp", m.whatsapp, "", "whatsapp");
  document.querySelectorAll("#msg .rows.msgs").forEach((l, i) => { l.scrollTop = scroll[i] || 0; });
}

/* ---------- Reading a conversation ---------- */
let reading = null;
const SOURCE = { gmail: "Gmail", imessage: "iMessage / SMS", whatsapp: "WhatsApp" };
function dayLabel(d) {
  const n = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
  return n === 0 ? "Today" : n === 1 ? "Yesterday" : d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" });
}
async function openConversation(src, id, name) {
  reading = { src, id };
  $("#reader-src").textContent = SOURCE[src];
  $("#reader-h").textContent = name;
  $("#reader-body").innerHTML = `<p class="note">Opening…</p>`;
  $("#reader-links").innerHTML = "";
  $("#reader").hidden = false;
  document.querySelectorAll("#msg li.open").forEach(li => li.classList.remove("open"));
  document.querySelector(`#msg .msg-open[data-src="${src}"][data-id="${CSS.escape(String(id))}"]`)?.closest("li").classList.add("open");
  try {
    const res = await fetch(`/api/control/messages/${src}/${encodeURIComponent(id)}`);
    if (!res.ok) throw new Error((await res.json()).detail || res.status);
    const t = await res.json();
    if (reading?.src !== src || reading?.id !== id) return;
    $("#reader-h").textContent = t.title;
    let html = "", lastDay = "";
    for (const m of t.messages) {
      const at = m.at ? new Date(m.at) : null, day = at ? at.toDateString() : "";
      if (day && day !== lastDay) { html += `<div class="r-day label">${esc(dayLabel(at))}</div>`; lastDay = day; }
      html += src === "gmail"
        ? `<article class="r-mail"><div class="r-from"><b>${esc(m.from)}</b>${at ? `<span>${hm(at)}</span>` : ""}</div><div class="r-text">${esc(m.text) || "<i>No readable text in this email.</i>"}</div>${m.attachment ? `<span class="r-att">Has attachments</span>` : ""}</article>`
        : `<div class="bubble ${m.mine ? "mine" : ""}">${m.from ? `<span class="r-who">${esc(m.from)}</span>` : ""}${m.text ? `<span class="r-text">${esc(m.text)}</span>` : ""}${m.attachment ? `<span class="r-att">Attachment</span>` : ""}<span class="r-time">${at ? hm(at) : ""}</span></div>`;
    }
    $("#reader-body").innerHTML = html || `<p class="note">No messages to show.</p>`;
    if (src !== "gmail") $("#reader-body").scrollTop = $("#reader-body").scrollHeight;  // newest at the bottom
    $("#reader-links").innerHTML = t.reply ? `<a href="${esc(t.reply)}">Reply in ${src === "whatsapp" ? "WhatsApp" : "Messages"} ↗</a>` : t.open ? `<a href="${esc(t.open)}" target="_blank" rel="noopener">Open in Gmail ↗</a>` : "";
  } catch (err) {
    $("#reader-body").innerHTML = `<p class="stale">Couldn't open this conversation. ${esc(err.message || "")}</p>`;
  }
}
function closeReader() { reading = null; $("#reader").hidden = true; document.querySelectorAll("#msg li.open").forEach(li => li.classList.remove("open")); }
$("#msg").addEventListener("click", e => { const b = e.target.closest(".msg-open"); if (b) openConversation(b.dataset.src, b.dataset.id, b.dataset.name); });
$("#reader-close").addEventListener("click", closeReader);
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#reader").hidden) closeReader(); });

/* ---------- Social ---------- */
function renderSocial() {
  const s = data.social;
  const account = (name, d, key) => {
    if (!ok(d)) return `<div class="acct"><div class="sub-head"><span class="label">${name}</span></div>${setupNote(d, name)}</div>`;
    const t = trend(data.history[`${key}.followers`]);
    return `<div class="acct"><div class="sub-head"><span class="label">${name}</span><span class="hint"><a href="${esc(d.url)}" target="_blank" rel="noopener">@${esc(d.handle)} ↗</a></span></div>
      ${staleNote(d)}<div class="acct-main"><div><b class="big">${compact(d.followers)}</b><span class="small">followers · ${compact(d.posts)} posts</span>${t.delta}</div>${t.svg}</div>
      ${d.recent.length ? `<ul class="rows posts">${d.recent.slice(0, 3).map(p => `<li><a href="${esc(p.url)}" target="_blank" rel="noopener"><span class="row-sub">${esc(p.text) || "(no caption)"}</span><span class="row-meta">♥ ${compact(p.likes)} · ↩ ${compact(p.replies)}${p.reposts != null ? ` · ⟲ ${compact(p.reposts)}` : ""}</span></a><span class="row-time">${ago(p.at)}</span></li>`).join("")}</ul>` : ""}</div>`;
  };
  const li = s.linkedin, man = li.manual || {}, t = trend(data.history["linkedin.followers"]);
  const mail = li.mail ? `<p class="small">Unread LinkedIn email in 30 days: <b>${li.mail.invitations}</b> invitations · <b>${li.mail.messages}</b> messages · ${li.mail.all} in all</p>` : `<p class="small">Connect Gmail to count LinkedIn invitations and messages.</p>`;
  const linkedin = `<div class="acct"><div class="sub-head"><span class="label">LinkedIn</span><span class="hint">${man.at ? `Updated ${new Date(`${man.at}T12:00`).toLocaleDateString([], { day: "numeric", month: "short" })}` : "Typed in by hand"}</span></div>
    ${man.followers != null ? `<div class="acct-main"><div><b class="big">${compact(man.followers)}</b><span class="small">followers${man.connections != null ? ` · ${compact(man.connections)} connections` : ""}</span>${t.delta}</div>${t.svg}</div>` : `<p class="note">${esc(li.setup)}</p>`}
    <form class="add li-form" id="li-form"><label>Followers <input type="number" id="li-followers" min="0" value="${man.followers ?? ""}" inputmode="numeric"></label><label>Connections <input type="number" id="li-connections" min="0" value="${man.connections ?? ""}" inputmode="numeric"></label><button class="rbtn" type="submit">Save</button></form>
    ${mail}</div>`;
  $("#soc").innerHTML = account("X", s.x, "x") + account("Instagram", s.instagram, "instagram") + linkedin;
}
$("#soc").addEventListener("submit", async e => {
  if (e.target.id !== "li-form") return;
  e.preventDefault();
  const num = id => { const v = $(id).value.trim(); return v === "" ? null : Math.max(0, parseInt(v, 10) || 0); };
  try {
    const res = await fetch("/api/control/linkedin", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ followers: num("#li-followers"), connections: num("#li-connections") }) });
    if (!res.ok) throw new Error();
    toast("LinkedIn numbers saved"); load();
  } catch { toast("That didn't save. Try again."); }
});

/* ---------- Launch ---------- */
let launch = null, undoFn = null;
const fmtDay = iso => new Date(`${iso}T12:00`).toLocaleDateString([], { day: "numeric", month: "short", year: iso.slice(0, 4) === String(new Date().getFullYear()) ? undefined : "numeric" });
const num = n => Number.isInteger(n) || Math.abs(n) >= 10 ? Math.round(n).toLocaleString("en") : n.toLocaleString("en", { maximumFractionDigits: 1 });
async function call(method, path, body) {
  const res = await fetch(path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) throw new Error(`${method} ${path} → ${res.status}`);
  return res.json();
}
function undoToast(msg, undo) {
  toast(msg); undoFn = undo; $("#toast-undo").hidden = !undo;
}
$("#toast-undo").addEventListener("click", async () => {
  const f = undoFn; undoFn = null; $("#toast").hidden = true; $("#toast-undo").hidden = true;
  if (f) { try { await f(); } catch { toast("That didn't undo. Try again."); } loadLaunch(); }
});
async function loadLaunch() {
  try { launch = await call("GET", "/api/launch"); renderLaunch(); } catch { $("#goals").innerHTML = `<li class="note">Can't load the launch goals.</li>`; }
}
function renderLaunch() {
  const { goals, gates } = launch;
  const late = goals.filter(g => ["behind", "over"].includes(g.status.state)).length;
  const gatesLate = gates.filter(g => g.state === "over").length;
  $("#nav-launch").textContent = late + gatesLate || "";
  $("#nav-launch").className = `count ${late + gatesLate ? "hot" : ""}`;
  $("#la-hint").textContent = goals.length ? (late ? `${late} behind pace` : "All on pace") : "";
  $("#goals").innerHTML = goals.length ? goals.map(g => {
    const fill = Math.min(1, g.progress / g.target), pace = Math.min(1, g.status.expected / g.target);
    const week = g.week ? ` · +${num(g.week)} this week` : "";
    return `
    <li class="r" data-state="${g.status.state}" data-id="${esc(g.id)}">
      <div><div class="r-head"><span class="r-name">${esc(g.name)}</span></div>
        <div class="r-meta"><span class="r-num">${num(g.progress)} / ${num(g.target)}</span> ${esc(g.unit)} · by ${fmtDay(g.due)}${week}</div></div>
      <div class="r-actions">
        <span class="pill">${esc(g.status.label)}</span>
        <button class="rbtn primary" type="button" data-act="plus" ${g.status.state === "done" ? "disabled" : ""} title="Log one ${esc(g.unit)}">+1</button>
        <button class="rbtn" type="button" data-act="log">Log…</button>
        <button class="rbtn ghost" type="button" data-act="remove" aria-label="Remove ${esc(g.name)}">✕</button>
      </div>
      <div class="gauge" aria-hidden="true"><i style="--fill:${fill.toFixed(3)}"></i>${g.status.state !== "done" ? `<b class="pace" style="--pace:${pace.toFixed(3)}" title="Where a steady pace would be today"></b>` : ""}</div>
    </li>`;
  }).join("") : `<li class="note">No goals yet. Add one below, with a number and a deadline.</li>`;
  $("#gates-hint").textContent = gates.length ? `${gates.filter(g => g.done).length} of ${gates.length} passed` : "";
  $("#gates").innerHTML = gates.length ? gates.map(g => `
    <li class="item" data-state="${g.state}" data-id="${esc(g.id)}">
      <input type="checkbox" id="gate-${esc(g.id)}" ${g.done ? "checked" : ""}>
      <label for="gate-${esc(g.id)}">${esc(g.name)}</label>
      <span class="g-due">${g.done ? `Passed ${fmtDay(g.done)}` : g.due ? `${g.state === "over" ? "Overdue · " : "By "}${fmtDay(g.due)}` : ""}</span>
      <button class="rbtn ghost" type="button" data-act="remove" aria-label="Remove ${esc(g.name)}">✕</button>
    </li>`).join("") : `<li class="note">No gates yet: the checks that must pass before the move, like "PR granted".</li>`;
}
async function logGoal(g, amount, note = "") {
  const row = await call("POST", `/api/launch/goals/${g.id}/log`, { amount, note });
  undoToast(`${g.name}: ${amount > 0 ? "+" : ""}${num(amount)} ${g.unit}`, () => call("DELETE", `/api/launch/log/${row.id}`));
  await loadLaunch();
}
$("#goals").addEventListener("click", async e => {
  const btn = e.target.closest("button"); if (!btn || !btn.dataset.act) return;
  const li = btn.closest(".r"), g = launch.goals.find(x => x.id === li.dataset.id); if (!g) return;
  try {
    if (btn.dataset.act === "plus") await logGoal(g, 1);
    else if (btn.dataset.act === "log") {
      const open = li.querySelector(".la-log");
      if (open) return open.remove();
      li.insertAdjacentHTML("beforeend", `<form class="la-log"><input type="number" step="any" value="1" aria-label="Amount" required><input type="text" maxlength="120" placeholder="Note (optional): chapter 5, mock with Ana…" aria-label="Note"><button class="rbtn" type="submit">Log</button></form>`);
      li.querySelector(".la-log input").select();
    } else if (btn.dataset.act === "remove") {
      if (!btn.classList.contains("armed")) { btn.classList.add("armed"); btn.textContent = "Remove?"; setTimeout(() => { btn.classList.remove("armed"); btn.textContent = "✕"; }, 3000); return; }
      await call("DELETE", `/api/launch/goals/${g.id}`); toast(`Removed ${g.name} and its log`); await loadLaunch();
    }
  } catch { toast("That didn't save. Try again."); }
});
$("#goals").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, g = launch.goals.find(x => x.id === f.closest(".r").dataset.id);
  const amount = parseFloat(f.querySelector("input[type=number]").value);
  if (!g || !amount) return;
  try { await logGoal(g, amount, f.querySelector("input[type=text]").value.trim()); } catch { toast("That didn't save. Try again."); }
});
$("#gates").addEventListener("change", async e => {
  const li = e.target.closest(".item"); if (!li) return;
  try { await call("PATCH", `/api/launch/gates/${li.dataset.id}`, { done: e.target.checked ? launch.today : null }); await loadLaunch(); } catch { toast("That didn't save. Try again."); }
});
$("#gates").addEventListener("click", async e => {
  const btn = e.target.closest("button[data-act=remove]"); if (!btn) return;
  if (!btn.classList.contains("armed")) { btn.classList.add("armed"); btn.textContent = "Remove?"; setTimeout(() => { btn.classList.remove("armed"); btn.textContent = "✕"; }, 3000); return; }
  try { await call("DELETE", `/api/launch/gates/${btn.closest(".item").dataset.id}`); await loadLaunch(); } catch { toast("That didn't save. Try again."); }
});
$("#goal-form").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await call("POST", "/api/launch/goals", { name: $("#g-name").value.trim(), target: parseFloat($("#g-target").value), unit: $("#g-unit").value.trim(), due: $("#g-due").value });
    e.target.reset(); await loadLaunch();
  } catch { toast("Check the goal: it needs a number and a deadline after today."); }
});
$("#gate-form").addEventListener("submit", async e => {
  e.preventDefault();
  try { await call("POST", "/api/launch/gates", { name: $("#gt-name").value.trim(), due: $("#gt-due").value || null }); e.target.reset(); await loadLaunch(); } catch { toast("That didn't save. Try again."); }
});

/* ---------- Jobs ---------- */
let jobsState = null;
async function loadJobs() {
  try { jobsState = await call("GET", "/api/jobs"); renderJobs(); } catch { $("#joblist").innerHTML = `<li class="note">Can't load the jobs.</li>`; }
}
function renderJobs() {
  const all = jobsState.jobs, live = all.filter(j => j.state !== "closed"), closed = all.filter(j => j.state === "closed");
  const act = live.filter(j => ["over", "due", "stale"].includes(j.status.state)).length;
  $("#nav-jobs").textContent = act || ""; $("#nav-jobs").className = `count ${act ? "hot" : ""}`;
  $("#jb-hint").textContent = `${plural(jobsState.applied_this_week, "application")} this week`;
  $("#joblist").innerHTML = live.length ? live.map(j => `
    <li class="r" data-state="${j.status.state}" data-id="${esc(j.id)}">
      <div><div class="r-head"><span class="r-name">${esc(j.label)}</span></div>
        <div class="r-meta"><span class="j-stage">${esc(j.stage)}</span>${j.next ? ` → ${esc(j.next)}` : ""}${j.next_day ? ` · ${fmtDay(j.next_day)}` : ""}${j.note ? ` · ${esc(j.note)}` : ""}</div></div>
      <div class="r-actions">
        <span class="pill">${esc(j.status.label)}</span>
        <button class="rbtn" type="button" data-act="move">Update…</button>
        ${j.state === "open" ? `<button class="rbtn" type="button" data-act="offer">Offer</button>` : ""}
        <button class="rbtn ghost" type="button" data-act="close" aria-label="Close ${esc(j.label)}" title="The process ended">Closed</button>
      </div>
    </li>`).join("") : `<li class="note">No processes yet. Add one below, or from the terminal: apply COMPANY --stage "Recruiter call".</li>`;
  $("#jb-closed-sum").textContent = closed.length ? `Closed (${closed.length})` : "Closed";
  $("#jobs-closed").innerHTML = closed.length ? closed.map(j => `
    <li class="item" data-id="${esc(j.id)}"><span class="j-closed">${esc(j.label)}<span class="small">${esc(j.stage)}${j.note ? ` · ${esc(j.note)}` : ""} · ${fmtDay(j.touched)}</span></span>
      <button class="rbtn ghost" type="button" data-act="reopen">Reopen</button></li>`).join("") : `<li class="note">None closed yet.</li>`;
}
async function moveJob(id, fields, msg) {
  await call("PATCH", `/api/jobs/${id}`, fields); if (msg) toast(msg); await loadJobs(); loadReview();
}
$("#joblist").addEventListener("click", async e => {
  const btn = e.target.closest("button"); if (!btn || !btn.dataset.act) return;
  const li = btn.closest(".r"), j = jobsState.jobs.find(x => x.id === li.dataset.id); if (!j) return;
  try {
    if (btn.dataset.act === "move") {
      const open = li.querySelector(".la-log");
      if (open) return open.remove();
      li.insertAdjacentHTML("beforeend", `<form class="la-log j-move">
        <input type="text" name="stage" maxlength="60" value="${esc(j.stage)}" aria-label="Stage" required>
        <input type="text" name="next" maxlength="100" value="${esc(j.next)}" placeholder="Next step" aria-label="Next step">
        <input type="date" name="day" value="${esc(j.next_day || "")}" aria-label="Date of the next step">
        <button class="rbtn" type="submit">Save</button></form>`);
      li.querySelector(".j-move input[name=next]").focus();
    } else if (btn.dataset.act === "offer") await moveJob(j.id, { state: "offer", stage: "Offer" }, `Offer from ${j.company}!`);
    else if (btn.dataset.act === "close") {
      if (!btn.classList.contains("armed")) { btn.classList.add("armed"); btn.textContent = "Close it?"; setTimeout(() => { btn.classList.remove("armed"); btn.textContent = "Closed"; }, 3000); return; }
      await moveJob(j.id, { state: "closed" }, `Closed: ${j.company}`);
    }
  } catch { toast("That didn't save. Try again."); }
});
$("#joblist").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, id = f.closest(".r").dataset.id;
  try { await moveJob(id, { stage: f.stage.value.trim(), next: f.next.value.trim(), next_day: f.day.value || null }); } catch { toast("That didn't save. Try again."); }
});
$("#jobs-closed").addEventListener("click", async e => {
  const btn = e.target.closest("button[data-act=reopen]"); if (!btn) return;
  try { await moveJob(btn.closest(".item").dataset.id, { state: "open" }); } catch { toast("That didn't save. Try again."); }
});
$("#job-form").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    await call("POST", "/api/jobs", { company: $("#j-company").value.trim(), role: $("#j-role").value.trim(), stage: $("#j-stage").value.trim() || "Applied" });
    e.target.reset(); await loadJobs(); loadReview();
  } catch { toast("That didn't save. Try again."); }
});

/* ---------- Money ---------- */
let money = null, moMonth = null;
const eur = (c, sign) => `${c < 0 ? "−" : sign && c > 0 ? "+" : ""}€${(Math.abs(c) / 100).toLocaleString("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const toCents = s => {
  let t = String(s).replace(/[€\s]/g, "");
  if (t.includes(",") && t.includes(".")) t = t.lastIndexOf(",") > t.lastIndexOf(".") ? t.replace(/\./g, "").replace(",", ".") : t.replace(/,/g, "");
  else t = t.replace(",", ".");
  const n = Number(t); return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : null;
};
const monthName = m => new Date(`${m}-01T12:00`).toLocaleDateString([], { month: "long", year: "numeric" });
const shiftMonth = (m, n) => { const d = new Date(`${m}-01T12:00`); d.setMonth(d.getMonth() + n); return d.toISOString().slice(0, 7); };
async function loadMoney() {
  try { money = await call("GET", `/api/money${moMonth ? `?month=${moMonth}` : ""}`); moMonth = money.month; renderMoney(); }
  catch { $("#mo-cats").innerHTML = `<li class="note">Can't load the money.</li>`; }
}
function catOptions(sel) {
  const groups = [["out", "Spending"], ["in", "Coming in"], ["move", "Between accounts"]];
  return `<option value="">Choose…</option>` + groups.map(([k, t]) => `<optgroup label="${t}">${money.cats.filter(c => c.kind === k)
    .map(c => `<option value="${esc(c.id)}"${c.id === sel ? " selected" : ""}>${esc(c.name)}</option>`).join("")}</optgroup>`).join("");
}
function renderMoney() {
  const m = money, names = Object.fromEntries(m.cats.map(c => [c.id, c.name]));
  const hot = m.unsorted_all + m.cats.filter(c => c.pace.state === "over").length;
  $("#nav-money").textContent = hot || ""; $("#nav-money").className = `count ${hot ? "hot" : ""}`;
  $("#mo-month").textContent = monthName(m.month);
  $("#mo-next").disabled = m.month >= m.today.slice(0, 7);
  $("#mo-sub").textContent = m.last_import ? `Bank last imported ${fmtDay(m.last_import)}` : "Import a bank CSV to start";
  $("#mo-totals").innerHTML = [["In", m.in, ""], ["Out", m.out, ""], ["Net", m.net, m.net < 0 ? "neg" : "pos"]]
    .map(([k, v, cls]) => `<div class="mo-total ${cls}"><span class="label">${k}</span><b>${eur(v, k === "Net")}</b></div>`).join("")
    + (m.budget ? `<div class="mo-total"><span class="label">Budget</span><b>${eur(m.budget_spent)}</b><span class="small">of ${eur(m.budget)}</span></div>` : "");

  const un = m.unsorted;
  $("#mo-sort").innerHTML = un.length ? `<div class="sub-head"><span class="label">To sort</span><span class="hint">${un.length}${m.unsorted_all > un.length ? ` this month · ${m.unsorted_all} in all` : ""}</span></div>
    <ul class="list mo-unsorted">${un.map(t => `<li class="item" data-id="${esc(t.id)}">
      <span class="mo-line"><span class="mo-day">${fmtDay(t.day)}</span><span class="mo-text">${esc(t.text)}</span><span class="mo-amt${t.amount_cents > 0 ? " pos" : ""}">${eur(t.amount_cents, true)}</span></span>
      <span class="mo-pick"><select aria-label="Category for ${esc(t.text)}">${catOptions(null)}</select>
      <label class="hint"><input type="checkbox" checked> always</label></span></li>`).join("")}</ul>` : "";

  const share = m.share, out = m.cats.filter(c => c.kind === "out" && (c.total || c.limit_cents));
  const inc = m.cats.filter(c => c.kind === "in" && c.total);
  const row = c => {
    const fill = c.limit_cents ? Math.min(c.total / c.limit_cents, 1) : 0;
    return `<li class="r" data-state="${c.pace.state}" data-id="${esc(c.id)}">
      <div><div class="r-head"><span class="r-name">${esc(c.name)}</span></div>
        <div class="r-meta"><span class="r-num">${eur(c.total)}</span>${c.limit_cents ? ` of ${eur(c.limit_cents)}` : c.kind === "out" ? ` · no limit` : ""}</div></div>
      <div class="r-actions">${c.pace.label ? `<span class="pill">${esc(c.pace.label)}</span>` : ""}${c.kind === "out" ? `<button class="rbtn ghost" type="button" data-act="limit">Limit…</button>` : ""}</div>
      ${c.limit_cents ? `<div class="gauge" aria-hidden="true"><i style="--fill:${fill.toFixed(3)}"></i><b class="pace" style="--pace:${share.toFixed(3)}" title="How much of the month has gone"></b></div>` : ""}
    </li>`;
  };
  $("#mo-cats").innerHTML = (out.length || inc.length) ? out.map(row).join("") + (inc.length ? `<li class="mo-sep label">Coming in</li>` + inc.map(row).join("") : "")
    : `<li class="note">Nothing this month yet. Import your Millennium export, or add cash below.</li>`;

  $("#mo-cat").innerHTML = catOptions(null);
  const bills = m.recurring.filter(b => !b.stopped);
  const monthly = bills.reduce((s, b) => s + (b.every ? -b.amount_cents * 30 / b.every : 0), 0);
  $("#mo-bills-sum").textContent = bills.length ? `Bills and subscriptions · about ${eur(Math.round(monthly))} a month` : "Bills and subscriptions";
  $("#mo-bills").innerHTML = bills.length ? bills.map(b => `<li class="item"><span class="mo-line"><span class="mo-text">${esc(b.payee)}${b.cat ? ` <span class="small">${esc(b.cat)}</span>` : ""}</span>
      <span class="mo-day">next ${fmtDay(b.next)}</span><span class="mo-amt">${eur(b.amount_cents)}</span></span></li>`).join("")
    : `<li class="note">Payments that repeat show here once they appear in two months.</li>`;
  $("#mo-tx-sum").textContent = `Every line in ${monthName(m.month).split(" ")[0]} (${m.tx.length})`;
  $("#mo-tx").innerHTML = m.tx.length ? m.tx.map(t => `<li class="item" data-id="${esc(t.id)}"><span class="mo-line"><span class="mo-day">${fmtDay(t.day)}</span>
      <span class="mo-text">${esc(t.note && t.note !== t.text ? `${t.text} · ${t.note}` : t.text)} <span class="small">${esc(names[t.cat] || "unsorted")}</span></span>
      <span class="mo-amt${t.amount_cents > 0 ? " pos" : ""}">${eur(t.amount_cents, true)}</span></span>
      ${t.source === "manual" ? `<button class="rbtn ghost" type="button" data-act="del" aria-label="Remove">Remove</button>` : ""}</li>`).join("")
    : `<li class="note">No lines this month.</li>`;
}
$("#mo-prev").addEventListener("click", () => { moMonth = shiftMonth(moMonth, -1); loadMoney(); });
$("#mo-next").addEventListener("click", () => { moMonth = shiftMonth(moMonth, 1); loadMoney(); });
$("#mo-sort").addEventListener("change", async e => {
  const sel = e.target.closest("select"); if (!sel || !sel.value) return;
  const li = sel.closest(".item"), learn = li.querySelector("input[type=checkbox]").checked;
  try {
    await call("PATCH", `/api/money/tx/${li.dataset.id}`, { cat: sel.value, learn });
    if (learn) toast("Sorted, and lines like it will sort themselves");
    await loadMoney(); loadReview();
  } catch { toast("That didn't save. Try again."); }
});
$("#mo-cats").addEventListener("click", async e => {
  const btn = e.target.closest("button[data-act=limit]"); if (!btn) return;
  const li = btn.closest(".r"), c = money.cats.find(x => x.id === li.dataset.id);
  const open = li.querySelector(".la-log"); if (open) return open.remove();
  li.insertAdjacentHTML("beforeend", `<form class="la-log mo-limit"><input type="text" name="limit" inputmode="decimal" placeholder="Monthly limit in €, blank for none"
    value="${c.limit_cents ? (c.limit_cents / 100).toFixed(2) : ""}" aria-label="Monthly limit"><button class="rbtn" type="submit">Save</button></form>`);
  li.querySelector(".mo-limit input").focus();
});
$("#mo-cats").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, id = f.closest(".r").dataset.id, v = f.limit.value.trim();
  const limit = v ? toCents(v) : null;
  if (v && limit === null) return toast("That isn't an amount.");
  try { await call("PATCH", `/api/money/cats/${id}`, { limit_cents: limit }); await loadMoney(); loadReview(); } catch { toast("That didn't save. Try again."); }
});
$("#mo-file").addEventListener("change", async e => {
  const file = e.target.files[0]; if (!file) return;
  $("#mo-import").textContent = "Reading…";
  try {
    const res = await fetch("/api/money/import", { method: "POST", headers: { "Content-Type": "text/csv" }, body: await file.arrayBuffer() });
    const r = await res.json();
    if (!res.ok) throw new Error(r.detail || "Couldn't read that file");
    $("#mo-import").textContent = `Added ${r.added}, skipped ${r.skipped} already in${r.unsorted ? `, ${r.unsorted} to sort` : ""}`;
    moMonth = null; await loadMoney(); loadReview();
  } catch (err) { $("#mo-import").textContent = ""; toast(err.message || "Couldn't read that file"); }
  e.target.value = "";
});
$("#mo-form").addEventListener("submit", async e => {
  e.preventDefault();
  const amount = toCents($("#mo-amount").value), cat = $("#mo-cat").value || null, note = $("#mo-note").value.trim();
  if (amount === null) return toast("That isn't an amount.");
  const label = note || (money.cats.find(c => c.id === cat) || {}).name || "Cash";
  try {
    await call("POST", "/api/money/tx", { amount_cents: Number($("#mo-dir").value) * amount, text: label, cat, note });
    e.target.reset(); toast(`Added ${eur(amount)}`); await loadMoney(); loadReview();
  } catch { toast("That didn't save. Try again."); }
});
$("#mo-tx").addEventListener("click", async e => {
  const btn = e.target.closest("button[data-act=del]"); if (!btn) return;
  if (!btn.classList.contains("armed")) { btn.classList.add("armed"); btn.textContent = "Remove it?"; setTimeout(() => { btn.classList.remove("armed"); btn.textContent = "Remove"; }, 3000); return; }
  try { await call("DELETE", `/api/money/tx/${btn.closest(".item").dataset.id}`); await loadMoney(); loadReview(); } catch { toast("That didn't save. Try again."); }
});

/* ---------- Sunday review ---------- */
async function loadReview() {
  try { renderReview(await call("GET", "/api/review")); } catch { $("#rv").innerHTML = `<p class="note">Can't gather the review.</p>`; }
}
function rvBlock(title, rows, empty) {
  return `<div class="rv-block"><div class="sub-head"><span class="label">${esc(title)}</span>${rows.length ? `<span class="hint">${rows.length}</span>` : ""}</div>
    ${rows.length ? `<ul class="list rv-list">${rows.join("")}</ul>` : `<p class="rv-empty">${esc(empty)}</p>`}</div>`;
}
const rvRow = (main, side, hot) => `<li class="rv-row${hot ? " hot" : ""}"><span>${main}</span>${side ? `<span class="rv-side">${side}</span>` : ""}</li>`;
function renderReview(r) {
  const n = r.needs;
  $("#nav-review").textContent = n || ""; $("#nav-review").className = `count ${n ? "hot" : ""}`;
  $("#rv-hint").textContent = n ? `${n} to look at` : "All clear";
  $("#rv-sub").textContent = `Week of ${fmtDay(r.week_start)}: what needs a look before it turns over`;
  const j = r.jobs, when = e => new Date(e.allDay ? `${e.start.slice(0, 10)}T12:00` : e.start);
  const jobRows = [
    rvRow(j.applied.length ? `Applied: ${esc(j.applied.join(", "))}` : "No applications this week", plural(j.applied.length, "application"), !j.applied.length),
    ...j.moved.map(m => rvRow(`${esc(m.label)} moved`, esc(m.stage))),
    ...(j.closed.length ? [rvRow(`Closed: ${esc(j.closed.join(", "))}`, "")] : []),
    ...j.update.map(u => rvRow(`Update ${esc(u.label)} <span class="small">${esc(u.stage)}</span>`, esc(u.status), true)),
    ...j.ahead.map(a => rvRow(`${esc(a.label)}: ${esc(a.next || "next step")}`, fmtDay(a.day))),
  ];
  $("#rv").innerHTML = [
    rvBlock("Chase", r.chase.map(c => rvRow(`<b>${esc(c.who)}</b>: ${esc(c.text)}`, `${esc(c.label)} · ${c.days}d`, true)), "No chases overdue."),
    rvBlock("Standing orders behind", r.orders.map(o => rvRow(esc(o.name), esc(o.label), true)), "Every standing order is on time."),
    rvBlock("Jobs", jobRows, ""),
    rvBlock("Launch", [
      ...r.goals.map(g => rvRow(esc(g.name), esc(g.week ? g.label : `${g.label} · nothing logged this week`), true)),
      ...r.gates.map(g => rvRow(`Gate: ${esc(g.name)}`, `${g.late ? "Overdue · " : "By "}${fmtDay(g.due)}`, g.late)),
    ], "Goals on pace, no gates due in the next 30 days."),
    ...(r.money ? [rvBlock("Money", [
      rvRow(`This month: in ${eur(r.money.in)}, out ${eur(r.money.out)}`, eur(r.money.net, true), r.money.net < 0),
      ...r.money.over.map(c => rvRow(`Over: ${esc(c.name)}`, esc(c.label), true)),
      ...r.money.ahead.map(c => rvRow(`Spending fast: ${esc(c.name)}`, esc(c.label))),
      ...(r.money.unsorted ? [rvRow(`<a href="#money">${plural(r.money.unsorted, "line")} to sort</a>`, "", true)] : []),
      ...(r.money.import_due ? [rvRow("Import the bank export", r.money.last_import ? `last ${fmtDay(r.money.last_import)}` : "never")] : []),
    ], "")] : []),
    ...(r.care.length ? [rvBlock("Check-ups and vaccines", r.care.map(c => rvRow(`${esc(c.child)}: ${esc(c.name)}`, esc(c.label))), "")] : []),
    rvBlock("The week ahead", r.ahead.map(e => rvRow(esc(e.title), `${when(e).toLocaleDateString([], { weekday: "short", day: "numeric" })}${e.allDay ? "" : ` ${hm(when(e))}`}`)), "Nothing on the calendar yet. Add next week's dates."),
  ].join("") + `<p class="note rv-foot">Then read the <a href="#plan">Command Centre</a> and update anything that changed.</p>`;
}

/* ---------- Load ---------- */
async function load(refresh = false) {
  try {
    const res = await fetch(`/api/control${refresh ? "?refresh=1" : ""}`);
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
    renderTele(); renderGitHub(); renderHealth(); renderFitness(); renderAoc(); renderNetwork(); renderMessages(); renderSocial();
    setConn("live", "Live"); $("#sampled").textContent = `Sampled ${hm(new Date())} · this Mac only`;
  } catch { setConn("down", "Can't reach Hearth"); }
}
$("#refresh").addEventListener("click", () => { toast("Refreshing every source…"); load(true); });
const navLinks = [...document.querySelectorAll("nav a[href^='#']")];
addEventListener("scroll", () => {
  let on = "launch";
  for (const id of ["social", "messages", "network", "plan", "review", "aoc", "fitness", "health", "github", "money", "jobs"]) { const el = document.getElementById(id); if (el.getBoundingClientRect().top < innerHeight * .35) { on = id; break; } }
  navLinks.forEach(a => a.classList.toggle("on", a.getAttribute("href") === `#${on}`));
}, { passive: true });
const loadMine = () => { loadLaunch(); loadJobs(); loadMoney(); loadReview(); };
load(); loadMine();
setInterval(() => { load(); loadMine(); }, 60000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { load(); loadMine(); } });
