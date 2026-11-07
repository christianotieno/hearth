"use strict";
const $ = s => document.querySelector(s);
const DAY = 864e5;
const PALETTE = ["#e2773d", "#5fa8d3", "#9b8cf2", "#6fbf73", "#e9a83a", "#e86a9a"];
const state = { kids: null, measure: "weight", showDone: new Set(), mfocus: {}, prepOpen: {}, events: null, calendar: null, places: null, trips: null, route: null, weather: null, checks: [], openChecks: new Set(), expanded: new Set(), members: [], rhythms: null, list: null, waits: null, me: null, filter: "all" };

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sod = d => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
const dayDiff = (a, b) => Math.round((sod(b) - sod(a)) / DAY);
const isoDay = d => { const x = new Date(d); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`; };
const parseDay = s => { const [y, m, d] = s.slice(0, 10).split("-").map(Number); return new Date(y, m - 1, d); };
const pad = n => String(n).padStart(2, "0");
const hm = d => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const mil = d => `${pad(d.getHours())}${pad(d.getMinutes())}`;
const isoWeek = d => { const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())); const n = t.getUTCDay() || 7; t.setUTCDate(t.getUTCDate() + 4 - n); const y = new Date(Date.UTC(t.getUTCFullYear(), 0, 1)); return Math.ceil(((t - y) / DAY + 1) / 7); };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"];
let city = "Home";  // the server's HEARTH_PLACE (Porto); the time zone would say Lisbon
/* NATO time-zone letter for the viewer's whole-hour UTC offset (Z = UTC, A–M east skipping J, N–Y west). */
function zoneLetter(d) {
  const off = -d.getTimezoneOffset() / 60;
  if (!Number.isInteger(off)) return "J";
  if (off === 0) return "Z";
  if (off > 0 && off <= 12) return "ABCDEFGHIKLM"[off - 1];
  if (off < 0 && off >= -12) return "NOPQRSTUVWXY"[-off - 1];
  return "J";
}
const dtg = d => `${pad(d.getDate())}${mil(d)}${zoneLetter(d)}${MON[d.getMonth()]}${String(d.getFullYear()).slice(2)}`;
function until(ms) {
  const m = Math.round(ms / 6e4);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60), r = m % 60;
  return h < 24 ? `${h}h${r ? ` ${r}m` : ""}` : `${Math.round(h / 24)}d`;
}
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch {} },
};

/* ---------- API ---------- */
async function api(method, path, body) {
  const res = await fetch(path, {
    method, headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`${method} ${path} → ${res.status}`);
  return res.status === 204 ? null : res.json();
}
const member = id => state.members.find(m => m.id === id);
const chip = id => {
  const m = member(id);
  return m ? `<span class="who" style="--c:${esc(m.color)}" title="${esc(m.name)}">${esc(m.name[0].toUpperCase())}</span>`
           : `<span class="who anyone" title="Anyone">·</span>`;
};

async function loadState() {
  try {
    const s = await api("GET", "/api/state");
    if (s.place) city = s.place;
    $("#nav-control").hidden = !s.local;  // the personal page only opens on the Mac Hearth runs on
    state.members = s.members; state.rhythms = s.rhythms; state.list = s.items; state.waits = s.waits || []; state.checks = s.checks || [];
    if (state.me && !member(state.me)) setMe(null);
    renderAll();
  } catch {
    toast("Can't reach Hearth. Check the Mac mini is on.");
  }
}
function renderAll() { renderPeople(); renderOwnerSelect(); renderRhythms(); renderList(); renderWaits(); renderWeek(); renderHeader(); }

/* Live updates: any change from any device triggers a reload. */
function connectStream() {
  const es = new EventSource("/api/stream");
  let t;
  es.addEventListener("change", ev => {
    let kind = "state"; try { kind = JSON.parse(ev.data).kind; } catch {}
    if (kind === "calendar") return loadCalendar();  // a venue or travel mode changed
    if (kind === "kids") return loadKids();
    clearTimeout(t); t = setTimeout(loadState, 120);
  });
  es.onopen = () => { setConn("live", "Live"); loadState(); loadKids(); };
  es.onerror = () => setConn("down", "Reconnecting");
}
function setConn(cls, text) { const el = $("#conn"); el.className = `conn ${cls}`; el.textContent = text; }

/* ---------- Household ---------- */
function setMe(id) {
  state.me = id; store.set("hearth.me", id);
  const m = member(id);
  $("#me-chip").innerHTML = m ? `${chip(id)} <span>${esc(m.name)}</span>` : "<span>No one picked</span>";
}
function openPeople() { renderPeople(); $("#people").hidden = false; setTimeout(() => $("#people .pick, #member-name")?.focus(), 0); }
function closePeople() { if (state.me) $("#people").hidden = true; }
function renderPeople() {
  const box = $("#people-list");
  box.innerHTML = state.members.length ? state.members.map(m => `
    <div class="person">
      <button type="button" class="pick" data-id="${esc(m.id)}" aria-current="${m.id === state.me}">${chip(m.id)}${esc(m.name)}</button>
      <button type="button" class="rbtn ghost" data-remove="${esc(m.id)}" aria-label="Remove ${esc(m.name)}">✕</button>
    </div>`).join("") : `<p class="note">No one yet. Add yourself to start.</p>`;
  const used = new Set(state.members.map(m => m.color));
  const pick = PALETTE.find(c => !used.has(c)) || PALETTE[0];
  $("#swatches").innerHTML = PALETTE.map(c => `<label style="--c:${c}" title="${c}"><input type="radio" name="color" value="${c}" ${c === pick ? "checked" : ""}></label>`).join("");
  if (state.me) setMe(state.me);
}
$("#switch").addEventListener("click", openPeople);
$("#people").addEventListener("click", async e => {
  if (e.target === e.currentTarget) return closePeople();
  const pick = e.target.closest(".pick");
  if (pick) { setMe(pick.dataset.id); renderAll(); return closePeople(); }
  const rm = e.target.closest("[data-remove]");
  if (rm) {
    if (!rm.classList.contains("armed")) { rm.classList.add("armed"); rm.textContent = "Remove?"; setTimeout(() => { rm.classList.remove("armed"); rm.textContent = "✕"; }, 3000); return; }
    try { await api("DELETE", `/api/members/${rm.dataset.remove}`); if (rm.dataset.remove === state.me) setMe(null); await loadState(); }
    catch { toast("That didn't save. Try again."); }
  }
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#people").hidden) closePeople(); });
$("#member-form").addEventListener("submit", async e => {
  e.preventDefault();
  const name = $("#member-name").value.trim(); if (!name) return;
  const color = document.querySelector('#swatches input:checked')?.value || PALETTE[0];
  try {
    const m = await api("POST", "/api/members", { name, color });
    $("#member-name").value = "";
    state.members.push(m);
    if (!state.me) { setMe(m.id); renderAll(); closePeople(); } else renderPeople();
  } catch { toast("That didn't save. Try again."); }
});
function renderOwnerSelect() {
  const sel = $("#rh-owner"), keep = sel.value;
  sel.innerHTML = `<option value="">Anyone</option>` + state.members.map(m => `<option value="${esc(m.id)}">${esc(m.name)}</option>`).join("");
  sel.value = member(keep) ? keep : "";
}

/* ---------- Overview ---------- */
function renderClock(now) { $("#t-now").innerHTML = `${hm(now)}<span class="sec">:${pad(now.getSeconds())}</span>`; }
function renderHeader() {
  const now = new Date(), h = now.getHours();
  const hello = h < 5 ? "Still up" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  renderClock(now);
  $("#t-now-l").textContent = `${city} / Now`;
  $("#t-now-s").innerHTML = `DTG <b>${dtg(now)}</b> · Week ${isoWeek(now)}`;
  $("#sampled").textContent = `Sampled ${hm(now)} · ${city}`;

  const bits = [];
  if (state.events) {
    const left = state.events.filter(e => dayDiff(now, e.start) === 0 && (e.allDay || e.end > now));
    const next = state.events.find(e => !e.allDay && e.start > now);
    $("#t-ops").innerHTML = `${left.length}<small>left today</small>`;
    const trip = next && state.trips?.[next.id], leave = trip && new Date(trip.leave);
    $("#t-ops-s").innerHTML = !next ? "Nothing else this week"
      : (trip ? `Next <b>${esc(next.title)}</b> · ${leave > now ? `leave in ${until(leave - now)}` : `<span class="late">leave now</span>`}`
      : `Next <b>${esc(next.title)}</b> in ${until(next.start - now)}`) + (checksLeft(next) ? ` · ${checksLeft(next)} to check` : "");
    $("#nav-ops").textContent = left.length || "";
    bits.push(left.length ? `<strong>${plural(left.length, "op")}</strong> left on today's schedule` : "schedule clear for the rest of today");
  }
  if (state.rhythms) {
    const scoped = visibleRhythms();
    const due = scoped.filter(r => ["over", "new"].includes(r.st.state)).length;
    const soon = scoped.filter(r => r.st.state === "soon").length;
    $("#t-ord").innerHTML = `${due}<small>overdue</small>`;
    $("#t-ord-s").innerHTML = `<b>${soon}</b> coming due · ${scoped.length} ${state.filter === "mine" ? "yours" : "total"}`;
    $("#t-ord-c").className = `t ${due ? "hot" : soon ? "warm" : ""}`;
    $("#nav-orders").textContent = due || "";
    $("#nav-orders").className = `count ${due ? "hot" : ""}`;
    if (due) bits.push(`<span class="hot">${plural(due, "order")} overdue</span>`);
    else if (soon) bits.push(`<span class="warm">${plural(soon, "order")} coming due</span>`);
    else if (scoped.length) bits.push("all standing orders on track");
  }
  if (state.list) {
    const open = state.list.filter(i => !i.done);
    $("#t-sup").innerHTML = `${open.length}<small>${open.length === 1 ? "item" : "items"}</small>`;
    $("#t-sup-s").innerHTML = open.length ? `Latest <b>${esc(open[open.length - 1].text)}</b>` : "Nothing to pick up";
    $("#nav-supply").textContent = open.length || "";
    if (open.length) bits.push(`${plural(open.length, "item")} on the supply run`);
  }
  if (state.waits) {
    const chase = state.waits.filter(w => waitStatus(w).state === "over").length;
    $("#nav-waiting").textContent = state.waits.length || "";
    $("#nav-waiting").className = `count ${chase ? "hot" : ""}`;
    const replies = n => `${n} ${n === 1 ? "reply" : "replies"}`;
    if (chase) bits.push(`<span class="hot">${replies(chase)} to chase</span>`);
    else if (state.waits.length) bits.push(`waiting on ${replies(state.waits.length)}`);
  }
  for (const k of state.kids || []) {
    const due = careDue(k);
    if (!due.length) continue;
    const cls = due.some(c => c.state === "over") ? "hot" : "warm";
    bits.push(due.length === 1 ? `<span class="${cls}">${esc(k.name)}'s ${esc(due[0].name)} ${/s$/.test(due[0].name) ? "are" : "is"} due</span>`
                               : `<span class="${cls}">${esc(k.name)} has ${due.length} things due at the health centre</span>`);
  }
  const name = member(state.me)?.name;
  const lead = `${hello}${name ? `, ${esc(name)}` : ""}.`;
  if (bits.length) {
    const last = bits.pop();
    const s = bits.length ? `${bits.join(", ")} and ${last}` : last;
    $("#brief").innerHTML = `${lead} ${s.charAt(0) === "<" ? s : s.charAt(0).toUpperCase() + s.slice(1)}.`;
  } else $("#brief").innerHTML = `${lead} Schedule, standing orders and supplies.`;
}

/* ---------- Scope ---------- */
let sweep = 0, lastFrame = 0;
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
function drawScope() {
  const c = $("#scope"); if (!c) return;
  const dpr = Math.min(2, devicePixelRatio || 1), S = c.clientWidth || 150;
  if (c.width !== S * dpr) { c.width = S * dpr; c.height = S * dpr; }
  const g = c.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const css = getComputedStyle(document.documentElement), v = n => css.getPropertyValue(n).trim();
  const ink = v("--scope-ink"), copper = v("--copper"), mid = S / 2, R = mid - 4;
  g.clearRect(0, 0, S, S);
  g.strokeStyle = ink; g.lineWidth = 1; g.globalAlpha = .18;
  for (const k of [1, .66, .33]) { g.beginPath(); g.arc(mid, mid, R * k, 0, Math.PI * 2); g.stroke(); }
  g.beginPath(); g.moveTo(mid - R, mid); g.lineTo(mid + R, mid); g.moveTo(mid, mid - R); g.lineTo(mid, mid + R); g.stroke();
  g.globalAlpha = .4;
  for (let i = 0; i < 36; i++) { const a = i * Math.PI / 18, l = i % 3 ? 2 : 5; g.beginPath(); g.moveTo(mid + Math.cos(a) * R, mid + Math.sin(a) * R); g.lineTo(mid + Math.cos(a) * (R - l), mid + Math.sin(a) * (R - l)); g.stroke(); }
  for (let i = 0; i < 24; i++) {
    g.globalAlpha = .18 * (1 - i / 24); g.fillStyle = copper; g.beginPath(); g.moveTo(mid, mid);
    g.arc(mid, mid, R, sweep - (i + 1) * .035, sweep - i * .035); g.closePath(); g.fill();
  }
  g.globalAlpha = .8; g.strokeStyle = copper; g.beginPath(); g.moveTo(mid, mid); g.lineTo(mid + Math.cos(sweep) * R, mid + Math.sin(sweep) * R); g.stroke();
  const list = state.rhythms ? visibleRhythms() : [];
  list.forEach((r, i) => {
    const a = (i / Math.max(1, list.length)) * Math.PI * 2 + 0.6;
    const rad = r.st.state === "new" || r.st.state === "over" ? 0.18 : 0.25 + r.st.fill * 0.65;
    const since = ((sweep - a) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
    const glow = reduceMotion ? 1 : Math.max(.4, 1 - since / (Math.PI * 2));
    const col = r.st.state === "ok" ? v("--ok") : r.st.state === "soon" ? v("--amber") : v("--red");
    const x = mid + Math.cos(a) * R * rad, y = mid + Math.sin(a) * R * rad;
    g.globalAlpha = glow * .3; g.fillStyle = col; g.beginPath(); g.arc(x, y, 6, 0, Math.PI * 2); g.fill();
    g.globalAlpha = glow; g.beginPath(); g.arc(x, y, 2.6, 0, Math.PI * 2); g.fill();
  });
  g.globalAlpha = 1;
}
function tick(t) {
  if (!reduceMotion) { sweep = (sweep + (t - (lastFrame || t)) / 1000 * 1.1) % (Math.PI * 2); lastFrame = t; }
  drawScope();
  if (!reduceMotion) requestAnimationFrame(tick);
}

/* ---------- Ops schedule ---------- */
function toEvent(e) {
  return { ...e, start: e.allDay ? parseDay(e.start) : new Date(e.start), end: e.allDay ? parseDay(e.end) : new Date(e.end) };
}
function dayName(d) {
  const n = dayDiff(new Date(), d), date = `${pad(d.getDate())} ${MON[d.getMonth()]}`;
  if (n === 0) return `<b>Today</b> / ${date}`;
  if (n === 1) return `<b>Tomorrow</b> / ${date}`;
  return `<b>${esc(d.toLocaleDateString([], { weekday: "long" }))}</b> / ${date}${n >= 7 ? ` · in ${until(sod(d) - sod(new Date()))}` : ""}`;
}
/* ---------- Sidebar month calendar ----------
   Dots mark days with events (Hearth reads 60 days ahead); clicking one shows that day. */
let mcOffset = 0;
function renderMiniCal() {
  const box = $("#mini-cal"); if (!box || !state.events) return;
  const now = new Date(), first = new Date(now.getFullYear(), now.getMonth() + mcOffset, 1);
  const counts = new Map();
  for (const e of state.events) {
    if (e.end <= sod(now)) continue;
    // All-day events that span several days mark each of them.
    for (let d = sod(e.start < now && e.allDay ? now : e.start); d < (e.allDay ? e.end : new Date(sod(e.start).getTime() + 1)); d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1))
      counts.set(isoDay(d), (counts.get(isoDay(d)) || 0) + 1);
  }
  const lead = (first.getDay() + 6) % 7;  // weeks start on Monday
  const cells = [];
  for (let i = 0; i < 42; i++) {
    const d = new Date(first.getFullYear(), first.getMonth(), 1 - lead + i), k = isoDay(d), n = counts.get(k) || 0;
    if (i >= 35 && d.getMonth() !== first.getMonth()) break;
    const cls = [d.getMonth() !== first.getMonth() && "out", k === isoDay(now) && "today", d < sod(now) && "past", n && "has"].filter(Boolean).join(" ");
    const label = `${d.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}${n ? `, ${plural(n, "event")}` : ""}`;
    cells.push(n ? `<button type="button" class="${cls}" data-day="${k}" aria-label="${esc(label)}" title="${esc(label)}">${d.getDate()}<i></i></button>`
                 : `<span class="${cls}" aria-hidden="true">${d.getDate()}</span>`);
  }
  box.innerHTML = `<div class="mc-head"><button type="button" data-mc="-1" aria-label="Previous month" ${mcOffset <= 0 ? "disabled" : ""}>‹</button>
    <span class="label">${esc(first.toLocaleDateString([], { month: "long", year: "numeric" }))}</span>
    <button type="button" data-mc="1" aria-label="Next month" ${mcOffset >= 2 ? "disabled" : ""}>›</button></div>
    <div class="mc-grid">${["M", "T", "W", "T", "F", "S", "S"].map(d => `<span class="mc-wd">${d}</span>`).join("")}${cells.join("")}</div>`;
}
function showDay(k) {
  const day = state.events.filter(e => isoDay(e.start) === k || (e.allDay && e.start <= parseDay(k) && e.end > parseDay(k)));
  if (!day.length) return;
  if (dayDiff(new Date(), parseDay(k)) < DETAIL_DAYS) return goTo(`#week .day[data-day="${k}"]`);
  day.forEach(e => state.expanded.add(e.id));
  state.showLater = true; renderWeek();
  goTo(`#week .ev[data-i="${state.events.indexOf(day[0])}"]`);
}
$("#mini-cal").addEventListener("click", e => {
  const nav = e.target.closest("[data-mc]");
  if (nav) { mcOffset = Math.max(0, Math.min(2, mcOffset + +nav.dataset.mc)); return renderMiniCal(); }
  const d = e.target.closest("button[data-day]"); if (d) showDay(d.dataset.day);
});

/* Opens an event's card wherever it is (folded under Coming up or not) and scrolls to it. */
function showEvent(e) {
  if (dayDiff(new Date(), e.start) >= DETAIL_DAYS) { state.expanded.add(e.id); state.showLater = true; renderWeek(); }
  goTo(`#week .ev[data-i="${state.events.indexOf(e)}"]`);
}
function weekMessage(html) { $("#week").innerHTML = `<p class="note">${html}</p>`; }
/* The next three days are shown in full; everything after is a compact "Coming up" list, one line
   per event (repeats folded), that opens into the full card on click. */
const DETAIL_DAYS = 3, COMPACT_SHOWN = 8;
function evCard(e, now, many) {
  const cls = !e.allDay && e.end <= now ? "past" : !e.allDay && e.start <= now ? "now" : "";
  const time = e.allDay ? "All day" : `${hm(e.start)}–${hm(e.end)}`;
  const tag = many ? `<span class="ev-cal">${esc(e.calendar)}</span>` : "";
  const join = e.join && e.end > now ? `<a class="join" href="${esc(e.join)}" target="_blank" rel="noopener">Join ↗</a>` : "<span></span>";
  return `<div class="ev ${cls}" data-i="${state.events.indexOf(e)}"><span class="ev-time">${time}${wxBit(e)}</span><div><span class="ev-title">${esc(e.title)}</span>${tag}${e.where ? (state.places?.places[e.where] ? `<button type="button" class="ev-meta ev-place" data-where="${esc(e.where)}" data-event="${esc(e.id)}" title="Show on the map">◎ ${esc(e.where)}</button>` : `<div class="ev-meta">${esc(e.where)}</div>`) : ""}${leaveLine(e, now)}${!e.where && e.end > now && e.uid ? `<button type="button" class="ev-add" data-venue="${esc(e.id)}">+ Add venue</button>` : ""}${checklist(e)}</div>${join}</div>`;
}
function period(now, d) {
  const n = dayDiff(now, d);
  if (n < 7) return "Later this week";
  if (n < 14) return "Next week";
  return d.getMonth() === now.getMonth() ? `Later in ${d.toLocaleDateString([], { month: "long" })}` : d.toLocaleDateString([], { month: "long", year: d.getFullYear() === now.getFullYear() ? undefined : "numeric" });
}
function repeatWord(list) {
  const gaps = list.slice(1).map((e, i) => dayDiff(list[i].start, e.start));
  return gaps.length && gaps.every(g => g === 7) ? "weekly" : gaps.length && gaps.every(g => g === 1) ? "daily" : "repeats";
}
function compactRow(e, now, more) {
  const n = state.events.indexOf(e), open = state.expanded.has(e.id);
  const w = state.weather?.[e.id], left = checksLeft(e), placed = e.where && state.places?.places[e.where];
  const marks = `${placed ? `<i title="Place known">◎</i>` : ""}${checksFor(e).length ? `<i class="${left ? "" : "ok"}" title="Checklist">${left ? `☐ ${left}` : "✓"}</i>` : ""}${w?.umbrella ? `<i class="wet" title="${esc(wxText(w))}">☂</i>` : ""}`;
  const row = `<button type="button" class="up ${open ? "open" : ""}" data-expand="${n}" aria-expanded="${open}">
    <span class="up-day">${esc(e.start.toLocaleDateString([], { weekday: "short" }))} <b>${e.start.getDate()}</b></span>
    <span class="up-time">${e.allDay ? "All day" : hm(e.start)}</span>
    <span class="up-title">${esc(e.title)}${more ? ` <small>· ${more}</small>` : ""}</span>
    <span class="up-marks">${marks}</span></button>`;
  return open ? row + `<div class="up-card">${evCard(e, now, true)}</div>` : row;
}
function renderWeek() {
  const cal = state.calendar;
  if (!cal) return;
  if (!cal.configured) {
    $("#t-ops-s").textContent = "Calendar not set up";
    return weekMessage(`No calendar connected yet. In Google Calendar open <b>Settings → your calendar → Integrate calendar</b>, copy the <b>Secret address in iCal format</b>, and add it to <code>HEARTH_CALENDARS</code> in Hearth's <code>.env</code> file.`);
  }
  if (!state.events) return;
  const now = new Date();
  const evs = state.events.filter(e => e.end > sod(now));
  const many = new Set(state.events.map(e => e.calendar)).size > 1;
  const soon = evs.filter(e => dayDiff(now, e.start) < DETAIL_DAYS), rest = evs.filter(e => dayDiff(now, e.start) >= DETAIL_DAYS);
  let html = "";
  const next = evs.find(e => !e.allDay && e.start > now);
  const live = evs.find(e => !e.allDay && e.start <= now && e.end > now);
  if (live) html += `<div class="next-up"><span class="k">LIVE</span><span class="label">In progress / until ${hm(live.end)}</span><span>${esc(live.title)}</span></div>`;
  else if (next) html += `<div class="next-up"><span class="k">T-${esc(until(next.start - now).toUpperCase())}</span><span class="label">Next up / ${dayDiff(now, next.start) ? `${esc(next.start.toLocaleDateString([], { weekday: "short" }))} ` : ""}${hm(next.start)}</span><span>${esc(next.title)}</span></div>`;

  const groups = new Map();
  for (const e of soon) { const k = isoDay(e.allDay && e.start < now ? now : e.start); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); }
  if (!soon.length) html += `<p class="note">Nothing in the next ${DETAIL_DAYS} days.</p>`;
  for (const [k, list] of groups) html += `<div class="day" data-day="${k}"><div class="day-label label">${dayName(parseDay(k))}</div>${list.map(e => evCard(e, now, many)).join("")}</div>`;

  // Coming up: one line per event; a repeating event shows once, with how many more follow.
  const seen = new Set(), rows = [];
  for (const e of rest) {
    if (e.uid && seen.has(e.uid) && !state.expanded.has(e.id)) continue;
    const repeats = rest.filter(x => x.uid && x.uid === e.uid && x.start > e.start);
    if (e.uid) seen.add(e.uid);
    rows.push({ e, more: repeats.length ? `${repeatWord([e, ...repeats])}, ${repeats.length} more` : "" });
  }
  if (rows.length) {
    html += `<div class="coming"><div class="coming-head"><span class="label">Coming up</span><span class="hint">${plural(rest.length, "event")} in the next ${Math.round((rest[rest.length - 1].start - sod(now)) / (7 * DAY)) || 1} weeks</span></div>`;
    const shown = state.showLater ? rows : rows.slice(0, COMPACT_SHOWN);
    let last = "";
    for (const r of shown) {
      const p = period(now, r.e.start);
      if (p !== last) { html += `<div class="up-period label">${esc(p)}</div>`; last = p; }
      html += compactRow(r.e, now, r.more);
    }
    if (rows.length > COMPACT_SHOWN) html += `<button type="button" class="later-toggle" aria-expanded="${state.showLater}">${state.showLater ? "Show fewer" : `Show all ${rows.length}`}<span class="chev">${state.showLater ? "▴" : "▾"}</span></button>`;
    html += `</div>`;
  }
  if (cal.errors?.length) html += `<p class="stale">Couldn't refresh ${esc(cal.errors.join(", "))}.${cal.stale ? " Showing the last update." : ""}</p>`;
  // Live updates redraw the week; keep whatever was being typed into a checklist.
  const typing = document.activeElement?.closest?.("#week .chk-add input");
  const keep = typing && { id: typing.id, value: typing.value, at: typing.selectionStart };
  $("#week").innerHTML = html;
  renderMiniCal();
  if (keep && document.getElementById(keep.id)) { const el = document.getElementById(keep.id); el.value = keep.value; el.focus(); el.setSelectionRange(keep.at, keep.at); }
}
async function loadCalendar(refresh = false) {
  try {
    const cal = await api("GET", `/api/calendar${refresh ? "?refresh=1" : ""}`);
    state.calendar = cal;
    state.events = cal.configured ? cal.events.map(toEvent) : null;
    $("#week-hint").textContent = cal.fetchedAt ? `Updated ${hm(new Date(cal.fetchedAt))}` : "";
    renderWeek(); renderHeader(); loadPlaces();
    if (state.route?.id && !state.events?.some(e => e.id === state.route.id)) closeRoute();
  } catch {
    if (!state.events) weekMessage("Couldn't load the calendar. It'll try again in a few minutes.");
  }
}
$("#week").addEventListener("click", e => {
  if (e.target.closest(".later-toggle")) { state.showLater = !state.showLater; store.set("hearth.later", state.showLater ? "1" : null); return renderWeek(); }
  const up = e.target.closest(".up[data-expand]");
  if (up) { const id = state.events[+up.dataset.expand].id; state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id); return renderWeek(); }
  if (e.target.closest(".ev-checks, .ev-chk")) return checkClick(e);
  const b = e.target.closest(".ev-place, .ev-leave, .ev-add"); if (!b) return;
  if (b.dataset.venue) return openVenue(b.dataset.venue);
  if (state.trips?.[b.dataset.event]) return showRoute(b.dataset.event);
  showPlace(b.dataset.where);
});

/* ---------- Ops map ----------
   Drawn from map files on the Mac mini (scripts/fetch-map.sh): a low-detail country map under a
   street-detail city map. The server finds each event location once and remembers it. */
const MAP = {
  water: "#090a0a", earth: "#151513", green: "#171a14", landuse: "#191815", building: "#1e1d1a",
  minor: "#272622", major: "#36342e", highway: "#4d3a2c", border: "#4a4740", place: "#a3a199", road: "#6c6a63",
};
const roadWidth = (base, top) => ["interpolate", ["exponential", 1.6], ["zoom"], 10, base, 16, top];
const shown = ["<=", ["get", "min_zoom"], ["+", ["zoom"], 0]];
function mapLayers(src, labels) {
  const L = (id, type, layer, extra) => ({ id: `${src}-${id}`, type, source: src, "source-layer": layer, ...extra });
  const road = (kind, color, base, top, minzoom) => L(`road-${kind}`, "line", "roads",
    { minzoom, filter: ["all", ["==", ["get", "kind"], kind], ["!", ["to-boolean", ["get", "is_tunnel"]]]], layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": color, "line-width": roadWidth(base, top) } });
  const layers = [
    L("earth", "fill", "earth", { paint: { "fill-color": MAP.earth } }),
    L("landcover", "fill", "landcover", { paint: { "fill-color": MAP.green, "fill-opacity": .6 } }),
    L("landuse", "fill", "landuse", { paint: { "fill-color": ["match", ["get", "kind"], ["park", "forest", "wood", "nature_reserve", "grass", "garden", "golf_course", "playground", "cemetery", "farmland", "meadow", "scrub"], MAP.green, MAP.landuse] } }),
    L("water", "fill", "water", { filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": MAP.water } }),
    L("rivers", "line", "water", { filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": MAP.water, "line-width": roadWidth(.5, 3) } }),
    L("buildings", "fill", "buildings", { minzoom: 14, paint: { "fill-color": MAP.building } }),
    L("boundaries", "line", "boundaries", { paint: { "line-color": MAP.border, "line-width": 1, "line-dasharray": [3, 2] } }),
    road("path", MAP.minor, .3, 1, 14), road("other", MAP.minor, .3, 1.5, 13), road("minor_road", MAP.minor, .5, 5, 11),
    road("major_road", MAP.major, .8, 8, 7), road("highway", MAP.highway, 1, 10, 5),
  ];
  if (labels) layers.push(
    L("road-names", "symbol", "roads", { minzoom: 14, filter: ["in", ["get", "kind"], ["literal", ["major_road", "minor_road"]]],
      layout: { "symbol-placement": "line", "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 10.5 },
      paint: { "text-color": MAP.road, "text-halo-color": MAP.earth, "text-halo-width": 1.5 } }),
    L("water-names", "symbol", "water", { filter: ["all", ["has", "name"], ["==", ["geometry-type"], "Point"]],
      layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 11, "text-letter-spacing": .1 },
      paint: { "text-color": "#4f5452" } }),
    L("places", "symbol", "places", { filter: ["all", shown, ["in", ["get", "kind"], ["literal", ["locality", "neighbourhood", "macrohood", "region"]]]],
      layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Medium"], "text-transform": "uppercase", "text-letter-spacing": .12,
        "text-size": ["match", ["get", "kind"], "locality", 11.5, "region", 11, 9.5] },
      paint: { "text-color": ["match", ["get", "kind"], "locality", MAP.place, MAP.road], "text-halo-color": MAP.earth, "text-halo-width": 1.5 } }),
  );
  return layers;
}
let map = null, homeMarker = null, pinKey = "";
const pins = [];
function mapStyle(maps) {
  const sources = {}, layers = [{ id: "bg", type: "background", paint: { "background-color": MAP.water } }];
  for (const m of maps) {
    sources[m] = { type: "vector", url: `pmtiles://${location.origin}/map/${m}.pmtiles` };
    layers.push(...mapLayers(m, m === "city" || maps.length === 1));
  }
  // Country labels only where the city map has none of its own.
  if (maps.includes("region") && maps.includes("city")) layers.push({ ...mapLayers("region", true).find(l => l.id === "region-places"), maxzoom: 11 });
  return { version: 8, glyphs: `${location.origin}/static/vendor/glyphs/{fontstack}/{range}.pbf`, sources, layers };
}
function initMap(maps) {
  if (map || !maps.length || !window.maplibregl || !window.pmtiles) return;
  maplibregl.addProtocol("pmtiles", new pmtiles.Protocol().tilev4);  // MapLibre 4 calling convention
  const { lat, lon } = state.places.home;
  map = new maplibregl.Map({
    container: "map-view", style: mapStyle(maps), center: [lon, lat], zoom: 11.5, maxZoom: 17,
    attributionControl: { compact: true, customAttribution: '<a href="https://protomaps.com" target="_blank" rel="noopener">Protomaps</a>' },  // OpenStreetMap credit comes from the map files
    cooperativeGestures: true, dragRotate: false, pitchWithRotate: false, fadeDuration: 0,
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  const home = document.createElement("button"); home.type = "button"; home.className = "pin home"; home.textContent = "H";
  homeMarker = new maplibregl.Marker({ element: home }).setLngLat([lon, lat])
    .setPopup(new maplibregl.Popup({ offset: 14, closeButton: false, className: "hearth-pop", maxWidth: "260px" })).addTo(map);
}
function renderHome() {
  const h = state.places.home;
  $("#map-home").textContent = h.set ? "Change home" : "Set home";
  if (!homeMarker) return;
  homeMarker.setLngLat([h.lon, h.lat]);
  homeMarker.getElement().setAttribute("aria-label", h.set ? `Home, ${h.name}` : "Home not set: central Porto");
  homeMarker.getPopup().setHTML(`<span class="label">Home</span><b>${esc(h.set ? h.name : "Not set yet")}</b><span class="pop-where">${esc(h.set ? h.address : "Routes start from central Porto until you set it.")}</span><button type="button" class="pop-go" data-home>${h.set ? "Change home" : "Set home"} →</button>`);
}
/* One pin per location, numbered in the order you'll get there. */
function placeGroups() {
  if (!state.events || !state.places) return { groups: [], missing: 0 };
  const now = new Date(), byWhere = new Map();
  let missing = 0;
  for (const e of state.events) {
    if (!e.where || e.end <= now) continue;
    const at = state.places.places[e.where];
    if (at === undefined) continue;
    if (!at) { missing++; continue; }
    const k = `${at.lat.toFixed(5)},${at.lon.toFixed(5)}`;
    if (!byWhere.has(k)) byWhere.set(k, { where: e.where, at, events: [] });
    byWhere.get(k).events.push(e);
  }
  return { groups: [...byWhere.values()], missing };
}
const whenText = e => { const n = dayDiff(new Date(), e.start); return `${n <= 0 ? "Today" : n === 1 ? "Tomorrow" : e.start.toLocaleDateString([], { weekday: "short" })} · ${e.allDay ? "All day" : hm(e.start)}`; };
function renderMap() {
  if (!state.places) return;
  const { groups, missing } = placeGroups();
  $("#nav-map").textContent = groups.length || "";
  const waiting = state.places.pending ? `Finding ${plural(state.places.pending, "place")}…` : "";
  $("#map-hint").textContent = waiting || (missing ? `${plural(missing, "place")} not found` : "");
  $("#map-view").hidden = !state.places.maps.length;
  if (!state.places.maps.length) {
    $("#map-key").innerHTML = `<li class="note">No map downloaded yet. On the Mac mini run <code>./scripts/fetch-map.sh</code>, then reload.</li>`;
    return;
  }
  initMap(state.places.maps);
  renderHome();
  // Rebuild only when something moved, so an open pin card survives the 30-second refresh.
  const key = `${state.places.home.lat},${state.places.home.lon}|${isoDay(new Date())}|${groups.map(g => `${g.where}:${g.events.map(e => e.id).join()}`).join("|")}|${!!map}`;
  if (key === pinKey) return;
  pinKey = key;
  pins.splice(0).forEach(p => p.remove());
  const homeNote = state.places.home.set ? "" : `<li class="note">Home isn't set, so the H pin and every route start from central Porto. <button type="button" class="linkish" data-home>Set home</button></li>`;
  $("#map-key").innerHTML = homeNote + (groups.length ? groups.map((g, i) => `
    <li><button type="button" data-pin="${i}"><span class="pin">${i + 1}</span><span class="mk-title">${esc(g.events[0].title)}${g.events.length > 1 ? ` <i>+${g.events.length - 1}</i>` : ""}</span><span class="mk-when">${whenText(g.events[0])}</span><span class="mk-where">${esc(g.where)}</span></button></li>`).join("")
    : `<li class="note">${state.events?.some(e => e.where) ? "No upcoming events with a place this week." : "No events with a location this week. Add one in Google Calendar and it shows up here."}</li>`);
  if (!map) return;
  groups.forEach((g, i) => {
    const el = document.createElement("button");
    el.type = "button"; el.className = "pin"; el.textContent = i + 1; el.setAttribute("aria-label", `${g.events[0].title}, ${g.where}`);
    const popup = new maplibregl.Popup({ offset: 14, closeButton: false, className: "hearth-pop", maxWidth: "260px" }).setHTML(
      g.events.map(e => `<span class="label">${esc(whenText(e))}</span><b>${esc(e.title)}</b>`).join("") + `<span class="pop-where">${esc(g.where)}</span>` +
      (nextTimed(g) ? `<button type="button" class="pop-go" data-route="${esc(nextTimed(g).id)}">Directions →</button>` : ""));
    pins.push(new maplibregl.Marker({ element: el }).setLngLat([g.at.lon, g.at.lat]).setPopup(popup).addTo(map));
  });
  const homeAt = `${state.places.home.lat},${state.places.home.lon}`;
  if (map.hearthFitted !== homeAt) {  // fit once, and again when home moves
    map.hearthFitted = homeAt;
    const pts = [[state.places.home.lon, state.places.home.lat], ...groups.map(g => [g.at.lon, g.at.lat])];
    if (pts.length === 1) map.jumpTo({ center: pts[0], zoom: 14 });
    else map.fitBounds(pts.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds(pts[0], pts[0])), { padding: 48, maxZoom: 14, animate: false });
  }
}
function flyToPin(i) {
  const p = pins[i]; if (!map || !p) return;
  pins.forEach(x => x.getPopup().isOpen() && x.togglePopup());
  map.flyTo({ center: p.getLngLat(), zoom: Math.max(map.getZoom(), 14.5), duration: reduceMotion ? 0 : 900 });
  p.togglePopup();
}
function showPlace(where) {
  const i = placeGroups().groups.findIndex(g => g.events.some(e => e.where === where));
  goTo("#map"); if (i >= 0) setTimeout(() => flyToPin(i), reduceMotion ? 0 : 350);
}
const nextTimed = g => g.events.find(e => !e.allDay && e.start > new Date());
$("#map-key").addEventListener("click", e => {
  const b = e.target.closest("[data-pin]"); if (!b) return;
  const ev = nextTimed(placeGroups().groups[+b.dataset.pin] || { events: [] });
  ev && state.trips?.[ev.id] ? showRoute(ev.id) : flyToPin(+b.dataset.pin);
});
let placesTimer;
async function loadPlaces() {
  clearTimeout(placesTimer);
  try {
    state.places = await api("GET", "/api/places");
    renderMap(); renderWeek();
    if (state.places.pending) placesTimer = setTimeout(loadPlaces, 1500);  // the server finds a few places per call
    else { loadTrips(); loadWeather(); }
  } catch {
    $("#map-hint").textContent = "Couldn't load places";
  }
}

/* ---------- Leave by and directions ----------
   Travel times come from the Valhalla route planner in the media server's Docker stack. */
const mins = s => s < 3600 ? `${Math.max(1, Math.round(s / 60))} min` : `${Math.floor(s / 3600)} h ${pad(Math.round(s % 3600 / 60))} min`;
const dist = m => m < 1000 ? `${Math.round(m / 10) * 10} m` : `${(m / 1000).toFixed(1)} km`;
const modeWord = m => m === "walk" ? "walk" : "drive";
function leaveLine(e, now) {
  const trip = state.trips?.[e.id];
  if (!trip || e.start <= now) return "";
  const leave = new Date(trip.leave), late = leave <= now;
  return `<button type="button" class="ev-leave ${late ? "late" : ""}" data-event="${esc(e.id)}" title="Directions">${late ? "Leave now" : `Leave ${hm(leave)}`} · ${mins(trip.seconds)} ${modeWord(trip.mode)} →</button>`;
}
let routesReady = null;
async function loadTrips() {
  try {
    const r = await api("GET", "/api/trips");
    routesReady = r.ready; state.trips = r.trips;
    renderWeek(); renderHeader();
    if (!r.ready) setTimeout(loadTrips, 60000);  // the route planner is still starting
  } catch {}
}
/* ---------- Event weather ----------
   Open-Meteo's forecast at each event's place (or home), fetched by the server. */
const WX_WORDS = { clear: "Clear", partly: "Partly cloudy", cloud: "Overcast", fog: "Fog", rain: "Rain", snow: "Snow", storm: "Thunderstorm" };
function wxIcon(w, size = 15) {
  const s = `fill="none" stroke="var(--copper)" stroke-width="1.5" stroke-linecap="square"`;
  const sun = w.day ? `<g ${s}><circle cx="12" cy="12" r="4"/>${[0, 45, 90, 135, 180, 225, 270, 315].map(a => `<line x1="12" y1="3" x2="12" y2="5" transform="rotate(${a} 12 12)"/>`).join("")}</g>`
    : `<path d="M15 4a8 8 0 1 0 5 13 7 7 0 0 1-5-13z" ${s}/>`;
  const cloud = `<path d="M7 18h10a4 4 0 0 0 .6-7.95A5.5 5.5 0 0 0 7 11a3.5 3.5 0 0 0 0 7z" ${s} stroke="var(--ink)"/>`;
  const k = w.kind;
  return `<svg class="wx-i" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">${k === "clear" ? sun : ""}${k === "partly" ? `<g transform="translate(4 -3) scale(.7)">${sun}</g>` : ""}${k !== "clear" ? cloud : ""}${
    k === "rain" ? `<g ${s}><line x1="9" y1="20" x2="8" y2="23"/><line x1="13" y1="20" x2="12" y2="23"/><line x1="17" y1="20" x2="16" y2="23"/></g>` : ""}${
    k === "snow" ? `<g fill="var(--copper)"><rect x="8" y="20" width="2" height="2"/><rect x="12" y="21" width="2" height="2"/><rect x="16" y="20" width="2" height="2"/></g>` : ""}${
    k === "storm" ? `<path d="M13 17l-3 4h4l-2 3" ${s}/>` : ""}${k === "fog" ? `<line x1="5" y1="21" x2="19" y2="21" ${s} stroke="var(--dim)"/>` : ""}</svg>`;
}
const wxText = w => `${WX_WORDS[w.kind]}, ${w.low != null ? `${w.low}–` : ""}${w.temp}°, ${w.rain}% chance of rain`;
function wxBit(e) {
  const w = state.weather?.[e.id]; if (!w) return "";
  return `<span class="ev-wx" title="${esc(wxText(w))}">${wxIcon(w)}${w.temp}°${w.rain >= 20 ? `<i class="${w.umbrella ? "wet" : ""}">${w.rain}%</i>` : ""}</span>${w.umbrella ? `<span class="ev-umb">Umbrella</span>` : ""}`;
}
async function loadWeather() {
  try { state.weather = await api("GET", "/api/weather"); renderWeek(); if (state.route?.event) renderRoute(); } catch {}
}

/* ---------- Event checklists ----------
   One list per event, shared by every repeat of it; ticks start fresh on each date. */
const checksFor = e => e.uid ? state.checks.filter(c => c.uid === e.uid) : [];
const checksLeft = e => checksFor(e).filter(c => !(e.id in c.done)).length;
function checklist(e) {
  if (!e.uid) return "";
  const list = checksFor(e), open = state.openChecks.has(e.id), n = state.events.indexOf(e);
  const done = list.filter(c => e.id in c.done).length;
  const toggle = `<button type="button" class="ev-chk ${list.length && done === list.length ? "all" : ""}" data-toggle="${n}" aria-expanded="${open}">${
    list.length ? `${done === list.length ? "✓" : "☐"} Checklist ${done}/${list.length}` : "+ Checklist"}</button>`;
  if (!open) return toggle;
  return toggle + `<div class="ev-checks" data-n="${n}">${list.map(c => {
    const by = member(c.done[e.id]);
    return `<div class="chk ${e.id in c.done ? "done" : ""}" data-check="${esc(c.id)}">
      <input type="checkbox" id="chk-${n}-${esc(c.id)}" ${e.id in c.done ? "checked" : ""}><label for="chk-${n}-${esc(c.id)}">${esc(c.text)}</label>
      ${by ? chip(by.id) : "<span></span>"}<button type="button" class="rbtn ghost" data-remove-check="${esc(c.id)}" aria-label="Remove ${esc(c.text)}">✕</button></div>`;
  }).join("")}<form class="chk-add"><input type="text" id="chk-add-${n}" placeholder="${list.length ? "Add another" : "Bring the referral letter…"}" aria-label="Add to the checklist" maxlength="80" required><button class="rbtn" type="submit">Add</button></form>${
    list.length && e.start > new Date() && isRepeating(e) ? `<p class="chk-note">Used for every ${esc(e.title)}. Ticks reset each time.</p>` : ""}</div>`;
}
const isRepeating = e => state.events.filter(x => x.uid === e.uid).length > 1;
function checkClick(ev) {
  const t = ev.target.closest("[data-toggle]");
  if (t) {
    const e = state.events[+t.dataset.toggle];
    state.openChecks.has(e.id) ? state.openChecks.delete(e.id) : state.openChecks.add(e.id);
    renderWeek();
    if (state.openChecks.has(e.id) && !checksFor(e).length) document.getElementById(`chk-add-${t.dataset.toggle}`)?.focus();
    return;
  }
  const rm = ev.target.closest("[data-remove-check]");
  if (rm) {
    const c = state.checks.find(x => x.id === rm.dataset.removeCheck); if (!c) return;
    api("DELETE", `/api/checks/${c.id}`).then(() => toast(`Removed ${c.text}`, () => api("POST", "/api/checks", { id: c.id, uid: c.uid, text: c.text, at: c.at }).catch(fail))).catch(fail);
  }
}
$("#week").addEventListener("change", ev => {
  const box = ev.target.closest(".chk input[type=checkbox]"); if (!box) return;
  const e = state.events[+box.closest(".ev-checks").dataset.n], id = box.closest(".chk").dataset.check;
  api("PUT", `/api/checks/${id}/done`, { event: e.id, done: box.checked, by: state.me }).catch(fail);
});
$("#week").addEventListener("submit", ev => {
  const form = ev.target.closest(".chk-add"); if (!form) return;
  ev.preventDefault();
  const input = form.querySelector("input"), text = input.value.trim(); if (!text) return;
  const e = state.events[+form.closest(".ev-checks").dataset.n];
  api("POST", "/api/checks", { uid: e.uid, text }).then(() => { input.value = ""; }).catch(fail);
});

const TURN = { 1: "●", 2: "●", 3: "●", 4: "◉", 5: "◉", 6: "◉", 8: "↑", 9: "↗", 10: "↱", 11: "↱", 12: "↶", 13: "↶", 14: "↰", 15: "↰", 16: "↖", 17: "↑", 18: "↗", 19: "↖", 20: "↗", 21: "↖", 22: "↑", 23: "↗", 24: "↖", 25: "↑", 26: "↻", 27: "↻" };
async function showRoute(id) {
  const e = state.events?.find(x => x.id === id); if (!e) return;
  goTo("#map");
  state.route = { id };
  $("#directions").hidden = false;
  $("#dir-label").textContent = "Route / From home";
  $("#dir-title").textContent = e.title;
  $("#dir-sum").textContent = "Finding the way…";
  $("#dir-steps").innerHTML = ""; $("#dir-links").innerHTML = "";
  try {
    const r = await api("GET", `/api/route?event=${encodeURIComponent(id)}`);
    if (state.route?.id !== id) return;  // another route was asked for meanwhile
    state.route = { id, event: e, ...r };
    renderRoute();
  } catch {
    if (state.route?.id !== id) return;
    $("#dir-sum").textContent = routesReady === false ? "The route planner is still preparing Portugal's roads. Try again in a few minutes." : "Couldn't find a way there.";
    drawRoute(null);
  }
}
function renderRoute() {
  const r = state.route, e = r.event, leave = new Date(r.leave), now = new Date();
  $("#dir-label").textContent = `Route / ${r.mode === "walk" ? "Walk" : "Drive"} from home`;
  $("#dir-title").innerHTML = `${esc(e.title)} <small>${esc(r.to.where)}</small>`;
  const w = state.weather?.[e.id];
  $("#dir-sum").innerHTML = `<b>${mins(r.seconds)}</b> · ${dist(r.meters)} · ${leave > now ? `Leave by <b>${hm(leave)}</b> for ${hm(e.start)}` : `<span class="late">Leave now</span> for ${hm(e.start)}`}${
    w ? `<span class="dir-wx">${wxIcon(w, 16)} ${esc(wxText(w))}${w.umbrella ? " · <b>take an umbrella</b>" : ""}</span>` : ""}`;
  document.querySelectorAll("#directions [data-mode]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.mode === (r.chosen || ""))));
  const home = `${state.places.home.lat},${state.places.home.lon}`, to = `${r.to.lat},${r.to.lon}`;
  $("#dir-links").innerHTML = `
    <a href="https://maps.apple.com/?saddr=${home}&daddr=${to}&dirflg=${r.mode === "walk" ? "w" : "d"}" target="_blank" rel="noopener">Apple Maps ↗</a>
    <a href="https://www.google.com/maps/dir/?api=1&origin=${home}&destination=${to}&travelmode=${r.mode === "walk" ? "walking" : "driving"}" target="_blank" rel="noopener">Google Maps ↗</a>
    <button type="button" class="linkish" data-venue="${esc(e.id)}">${e.venue ? "Change venue" : "Wrong place?"}</button>`;
  $("#dir-steps").innerHTML = r.steps.map(st => `
    <li><span class="dir-i" aria-hidden="true">${TURN[st.type] || "↑"}</span><span>${esc(st.text)}</span><span class="dir-d">${st.meters ? dist(st.meters) : ""}</span></li>`).join("");
  drawRoute(r.path);
}
function drawRoute(path) {
  if (!map) return;
  const apply = () => {
    const data = { type: "FeatureCollection", features: path ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: path } }] : [] };
    if (map.getSource("route")) map.getSource("route").setData(data);
    else {
      map.addSource("route", { type: "geojson", data });
      const line = { type: "line", source: "route", layout: { "line-cap": "round", "line-join": "round" } };
      map.addLayer({ id: "route-casing", ...line, paint: { "line-color": "#0e0e0c", "line-width": 8 } });
      map.addLayer({ id: "route", ...line, paint: { "line-color": "#e2773d", "line-width": 4 } });
    }
    if (path?.length) map.fitBounds(path.reduce((b, p) => b.extend(p), new maplibregl.LngLatBounds(path[0], path[0])), { padding: 48, maxZoom: 15.5, duration: reduceMotion ? 0 : 800 });
  };
  map.isStyleLoaded() ? apply() : map.once("load", apply);
}
function closeRoute() { state.route = null; $("#directions").hidden = true; drawRoute(null); }
$("#dir-close").addEventListener("click", closeRoute);
$("#directions").addEventListener("click", async ev => {
  const v = ev.target.closest("[data-venue]"); if (v) return openVenue(v.dataset.venue);
  const b = ev.target.closest("[data-mode]"); const r = state.route; if (!b || !r?.event) return;
  try { await api("PUT", "/api/modes", { uid: r.event.uid, mode: b.dataset.mode || null }); showRoute(r.id); } catch { fail(); }
});
document.addEventListener("click", ev => { const b = ev.target.closest(".hearth-pop [data-route]"); if (b) showRoute(b.dataset.route); });

/* ---------- Venues ----------
   For events with no location in Google Calendar (or the wrong one). Saved in Hearth for every
   repeat of the event; Google Calendar itself is read-only here. */
let picker = null, venueHits = [];
/* One search dialog for event venues and for home: { title, query, clearLabel, pick(hit), clear() } */
function openPicker(p) {
  picker = p; venueHits = [];
  $("#venue-h").firstChild.textContent = p.kind === "home" ? "Home / " : "Venue / ";
  $("#venue-event").textContent = p.title;
  $("#venue-q").value = p.query || "";
  $("#venue-q").placeholder = p.kind === "home" ? "Street and number, town…" : "Clinic, café, street and number…";
  $("#venue-list").innerHTML = "";
  $("#venue-clear").hidden = !p.clear; $("#venue-clear").textContent = p.clearLabel || "Remove";
  $("#venue-foot").textContent = "Search sends only what you type to OpenStreetMap";
  $("#venue").hidden = false; $("#venue-q").focus();
}
function openVenue(id) {
  const e = state.events?.find(x => x.id === id); if (!e) return;
  openPicker({
    kind: "venue", title: e.title, query: e.venue ? "" : e.where || "", clearLabel: "Remove venue",
    pick: async h => {
      await api("PUT", "/api/venues", { uid: e.uid, ...h });
      toast(`${e.title}: ${h.name}`);
      if (state.route?.event?.uid === e.uid) setTimeout(() => showRoute(state.route.id), 800);
    },
    clear: e.venue && (async () => {
      await api("DELETE", `/api/venues?uid=${encodeURIComponent(e.uid)}`);
      toast(`Removed the venue for ${e.title}`);
      if (state.route?.event?.uid === e.uid) closeRoute();
    }),
  });
}
function openHome() {
  const h = state.places?.home;
  openPicker({
    kind: "home", title: h?.set ? h.name : "Where routes start", clearLabel: "Forget home",
    pick: async p => {
      await api("PUT", "/api/home", p);
      toast(`Home set: ${p.name}`);
      if (state.route) setTimeout(() => showRoute(state.route.id), 800);
    },
    clear: h?.set && (async () => { await api("DELETE", "/api/home"); toast("Home forgotten. Routes start from central Porto."); }),
  });
}
function closeVenue() { $("#venue").hidden = true; picker = null; }
$("#map-home").addEventListener("click", openHome);
document.addEventListener("click", ev => { if (ev.target.closest(".hearth-pop [data-home], #map-key [data-home]")) openHome(); });
$("#venue-form").addEventListener("submit", async ev => {
  ev.preventDefault();
  const q = $("#venue-q").value.trim(); if (q.length < 3) return;
  $("#venue-foot").textContent = "Searching…";
  try {
    venueHits = await api("GET", `/api/venues/search?q=${encodeURIComponent(q)}`);
    $("#venue-list").innerHTML = venueHits.length ? venueHits.map((h, i) => `
      <li><button type="button" class="venue-pick" data-i="${i}"><span class="find-text">${esc(h.name)}</span><span class="find-sub">${esc(h.address)}</span></button></li>`).join("")
      : `<li class="note">Nothing found. Try the street and number, or the name with the town.</li>`;
    $("#venue-foot").textContent = venueHits.length ? "Pick the right one" : "Search sends only what you type to OpenStreetMap";
  } catch { $("#venue-foot").textContent = "Search isn't available right now. Check the internet connection."; }
});
$("#venue-list").addEventListener("click", async ev => {
  const b = ev.target.closest(".venue-pick"), p = picker; if (!b || !p) return;
  try { closeVenue(); await p.pick(venueHits[+b.dataset.i]); } catch { fail(); }
});
$("#venue-clear").addEventListener("click", async () => {
  const p = picker; if (!p?.clear) return;
  try { closeVenue(); await p.clear(); } catch { fail(); }
});
$("#venue").addEventListener("click", ev => { if (ev.target === ev.currentTarget) closeVenue(); });
document.addEventListener("keydown", ev => { if (ev.key === "Escape" && !$("#venue").hidden) closeVenue(); });

/* ---------- Standing orders ---------- */
function rhythmStatus(r) {
  if (!r.last) return { state: "new", fill: 0, label: "Not done yet", ago: "not done yet" };
  const since = dayDiff(parseDay(r.last), new Date());
  const left = r.every - since;
  const fill = Math.max(0, Math.min(1, left / r.every));
  const ago = since === 0 ? "done today" : since === 1 ? "done yesterday" : `done ${since} days ago`;
  const label = left < 0 ? `${plural(-left, "day")} over` : left === 0 ? "Due today" : left === 1 ? "Due tomorrow" : `In ${left} days`;
  const st = left < 0 ? "over" : left <= Math.max(1, Math.round(r.every * 0.2)) ? "soon" : "ok";
  return { state: st, fill, label, ago };
}
const rank = { over: 0, new: 1, soon: 2, ok: 3 };
function visibleRhythms() {
  state.rhythms.forEach(r => r.st = rhythmStatus(r));
  return state.filter === "mine" && state.me ? state.rhythms.filter(r => !r.owner || r.owner === state.me) : state.rhythms;
}
function renderRhythms() {
  const ul = $("#rhythms");
  if (!state.rhythms) return;
  const list = visibleRhythms();
  if (!list.length) { ul.innerHTML = `<li class="note">${state.rhythms.length ? "Nothing assigned to you. Switch to All to see the rest." : "Add the jobs the house needs on a schedule: plants, sheets, filters, the bins."}</li>`; return; }
  const today = isoDay(new Date());
  ul.innerHTML = [...list].sort((a, b) => rank[a.st.state] - rank[b.st.state] || a.st.fill - b.st.fill).map(r => {
    const by = member(r.last_by);
    const meta = `Every ${plural(r.every, "day")} · ${r.st.ago}${by && r.last ? ` by ${esc(by.name)}` : ""}`;
    return `
    <li class="r" data-state="${r.st.state}" data-id="${esc(r.id)}">
      <div><div class="r-head">${chip(r.owner)}<span class="r-name">${esc(r.name)}</span></div><div class="r-meta">${meta}</div></div>
      <div class="r-actions">
        <span class="pill">${esc(r.st.label)}</span>
        <button class="rbtn primary" type="button" data-act="done" ${r.last === today ? "disabled" : ""}>Done</button>
        <button class="rbtn ghost" type="button" data-act="remove" aria-label="Remove ${esc(r.name)}">✕</button>
      </div>
      <div class="gauge" aria-hidden="true"><i style="--fill:${r.st.fill.toFixed(3)}"></i></div>
    </li>`;
  }).join("");
}
function setFilter(f) {
  if (f === "mine" && !state.me) return openPeople();
  state.filter = f; store.set("hearth.filter", f);
  document.querySelectorAll("[data-filter]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.filter === f)));
  renderRhythms(); renderHeader();
}
document.querySelectorAll("[data-filter]").forEach(b => b.addEventListener("click", () => setFilter(b.dataset.filter)));

let toastTimer, undoFn;
function toast(msg, undo) {
  $("#toast-msg").textContent = msg; undoFn = undo; $("#toast-undo").hidden = !undo; $("#toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $("#toast").hidden = true; undoFn = null; }, 6000);
}
$("#toast-undo").addEventListener("click", async () => { const f = undoFn; $("#toast").hidden = true; undoFn = null; if (f) await f(); });
const fail = () => toast("That didn't save. Try again.");

$("#rhythms").addEventListener("click", async e => {
  const btn = e.target.closest("button"); if (!btn) return;
  const id = btn.closest(".r").dataset.id;
  const r = state.rhythms.find(x => x.id === id); if (!r) return;
  if (btn.dataset.act === "done") {
    const prev = { last: r.last, last_by: r.last_by };
    try {
      await api("PATCH", `/api/rhythms/${id}`, { last: isoDay(new Date()), last_by: state.me });
      toast(`${r.name}: done`, () => api("PATCH", `/api/rhythms/${id}`, prev).catch(fail));
    } catch { fail(); }
  } else if (btn.dataset.act === "remove") {
    if (!btn.classList.contains("armed")) { btn.classList.add("armed"); btn.textContent = "Remove?"; setTimeout(() => { btn.classList.remove("armed"); btn.textContent = "✕"; }, 3000); return; }
    try {
      await api("DELETE", `/api/rhythms/${id}`);
      const { st, created, ...keep } = r;
      toast(`Removed ${r.name}`, () => api("POST", "/api/rhythms", keep).catch(fail));
    } catch { fail(); }
  }
});
$("#rh-form").addEventListener("submit", async e => {
  e.preventDefault();
  const name = $("#rh-name").value.trim(); if (!name) return;
  const every = Math.max(1, Math.min(365, parseInt($("#rh-every").value, 10) || 7));
  try { await api("POST", "/api/rhythms", { name, every, owner: $("#rh-owner").value || null }); $("#rh-name").value = ""; } catch { fail(); }
});

/* ---------- Supply run ---------- */
function renderList() {
  const ul = $("#list");
  if (!state.list) return;
  $("#clear-done").hidden = !state.list.some(i => i.done);
  if (!state.list.length) { ul.innerHTML = `<li class="note">Nothing on the supply run. Add the next thing you run out of.</li>`; return; }
  ul.innerHTML = state.list.map(i => `
    <li class="item ${i.done ? "done" : ""}" data-id="${esc(i.id)}">
      <input type="checkbox" id="li-${esc(i.id)}" ${i.done ? "checked" : ""}>
      <label for="li-${esc(i.id)}">${esc(i.text)}</label>
      ${i.by && member(i.by) ? chip(i.by) : ""}
    </li>`).join("");
}
$("#list").addEventListener("change", async e => {
  const id = e.target.closest(".item")?.dataset.id; if (!id) return;
  try { await api("PATCH", `/api/items/${id}`, { done: e.target.checked }); } catch { fail(); }
});
$("#li-form").addEventListener("submit", async e => {
  e.preventDefault();
  const text = $("#li-text").value.trim(); if (!text) return;
  try { await api("POST", "/api/items", { text, by: state.me }); $("#li-text").value = ""; } catch { fail(); }
});
$("#clear-done").addEventListener("click", async () => {
  try { const r = await api("POST", "/api/items/clear-done"); toast(`Cleared ${plural(r.cleared, "item")}`); } catch { fail(); }
});

/* ---------- Waiting on ---------- */
const shortDay = d => d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
function waitStatus(w) {
  if (!w.chase) return { state: "ok", label: "No chase date" };
  const left = dayDiff(new Date(), parseDay(w.chase));
  if (left < 0) return { state: "over", label: "Chase now" };
  if (left === 0) return { state: "over", label: "Chase today" };
  if (left <= 2) return { state: "soon", label: left === 1 ? "Chase tomorrow" : `Chase in ${left} days` };
  return { state: "ok", label: `Chase ${shortDay(parseDay(w.chase))}` };
}
function renderWaits() {
  const ul = $("#waits");
  if (!state.waits) return;
  if (!state.waits.length) { ul.innerHTML = `<li class="note">Nothing pending. Add a reply or a document you're waiting for, and when to chase it.</li>`; return; }
  const order = { over: 0, soon: 1, ok: 2 };
  ul.innerHTML = state.waits.map(w => ({ w, st: waitStatus(w) }))
    .sort((a, b) => order[a.st.state] - order[b.st.state] || a.w.since.localeCompare(b.w.since)).map(({ w, st }) => {
    const days = dayDiff(parseDay(w.since), new Date());
    const ago = days <= 0 ? "since today" : `since ${shortDay(parseDay(w.since))} · ${plural(days, "day")}`;
    return `
    <li class="r" data-state="${st.state}" data-id="${esc(w.id)}">
      <div><div class="r-head">${w.by && member(w.by) ? chip(w.by) : ""}<span class="r-name">${esc(w.who)}</span></div><div class="r-meta"><span class="w-text">${esc(w.text)}</span> · ${ago}</div></div>
      <div class="r-actions">
        <span class="pill">${esc(st.label)}</span>
        <button class="rbtn" type="button" data-act="nudged" title="You chased them: check again in a week">Nudged</button>
        <button class="rbtn primary" type="button" data-act="heard">Heard back</button>
      </div>
    </li>`;
  }).join("");
}
$("#waits").addEventListener("click", async e => {
  const btn = e.target.closest("button"); if (!btn) return;
  const id = btn.closest(".r").dataset.id;
  const w = state.waits.find(x => x.id === id); if (!w) return;
  if (btn.dataset.act === "nudged") {
    const prev = { chase: w.chase };
    try {
      await api("PATCH", `/api/waits/${id}`, { chase: isoDay(new Date(Date.now() + 7 * DAY)) });
      toast(`Nudged ${w.who}. Checking again in a week`, () => api("PATCH", `/api/waits/${id}`, prev).catch(fail));
    } catch { fail(); }
  } else if (btn.dataset.act === "heard") {
    try {
      await api("DELETE", `/api/waits/${id}`);
      toast(`Heard back from ${w.who}`, () => api("POST", "/api/waits", w).catch(fail));
    } catch { fail(); }
  }
});
$("#wa-form").addEventListener("submit", async e => {
  e.preventDefault();
  const text = $("#wa-text").value.trim(), who = $("#wa-who").value.trim(); if (!text || !who) return;
  const days = parseInt($("#wa-chase").value, 10);
  const chase = days > 0 ? isoDay(new Date(Date.now() + Math.min(90, days) * DAY)) : null;
  try { await api("POST", "/api/waits", { text, who, chase, by: state.me }); $("#wa-text").value = ""; $("#wa-who").value = ""; } catch { fail(); }
});

/* ---------- Children ----------
   Growth against the WHO curves, check-ups and vaccines, and firsts. The server works out the
   percentiles and what's due (hearth/kids.py); this draws it and sends taps back. */
const MEASURES = { weight: ["Weight", "kg", 0.01], length: ["Length", "cm", 0.1], head: ["Head", "cm", 0.1] };
const fmtDay = s => s ? shortDay(parseDay(s)) : "";
const num1 = n => (Math.round(n * 100) / 100).toString();
async function loadKids() {
  try { state.kids = (await api("GET", "/api/kids")).kids; renderKids(); renderHeader(); } catch {}
}
function careDue(k) { return k.care.filter(c => ["over", "due"].includes(c.state)); }
function renderKids() {
  if (!state.kids) return;
  const box = $("#kids"), open = document.activeElement?.closest("#kids form") && document.activeElement.id;
  const keep = [...box.querySelectorAll("form input")].map(i => [i.id, i.value]).filter(([, v]) => v);
  $("#nav-kids-name").textContent = state.kids.length === 1 ? state.kids[0].name : "Children";
  const due = state.kids.reduce((n, k) => n + careDue(k).length, 0);
  $("#nav-kids").textContent = due || "";
  $("#nav-kids").className = `count ${state.kids.some(k => k.care.some(c => c.state === "over")) ? "hot" : ""}`;
  box.innerHTML = state.kids.length ? state.kids.map(kidPanels).join("") : addKidPanel();
  for (const [id, v] of keep) { const el = document.getElementById(id); if (el && el.type !== "date") el.value = v; }  // a live update mid-typing keeps what's typed
  if (open) document.getElementById(open)?.focus();
}
function addKidPanel() {
  return `
  <section class="panel" aria-labelledby="kid-add-h">
    <div class="panel-head"><div><span class="label">Hearth / Family</span><h2 id="kid-add-h">Children / Add.</h2>
      <p class="panel-sub">Follow a child's growth on the WHO charts, their check-ups and vaccines, and their firsts</p></div></div>
    <form class="add" data-form="kid">
      <input type="text" id="kid-name" placeholder="Name" aria-label="Name" maxlength="40" required>
      <label for="kid-born">born <input type="date" id="kid-born" max="${isoDay(new Date())}" required></label>
      <select id="kid-sex" aria-label="Boy or girl, for the growth charts"><option value="boy">Boy</option><option value="girl">Girl</option></select>
      <button class="rbtn" type="submit">Add</button>
    </form>
  </section>`;
}
function kidPanels(k) {
  const id = esc(k.id);
  return `
  <div class="grid kid" data-kid="${id}">
    <div class="col">${growthPanel(k)}${milestonesPanel(k)}</div>
    <div class="col">${carePanel(k)}${firstsPanel(k)}</div>
  </div>`;
}

/* Growth: three tiles, the chart for the chosen measure, and the add form. */
function growthPanel(k) {
  const id = esc(k.id), m = state.measure, g = k.growth[m], today = isoDay(new Date());
  const tiles = Object.entries(MEASURES).map(([key, [name, unit]]) => {
    const p = k.growth[key].latest;
    return `<button type="button" class="kid-tile" data-act="measure" data-m="${key}" aria-pressed="${key === m}">
      <span class="label">${name}</span>
      <b>${p ? `${num1(p.value)}<small>${unit}</small>` : "–"}</b>
      <span>${p ? `${esc(p.label)} · ${fmtDay(p.day)}` : "Not measured yet"}</span></button>`;
  }).join("");
  const notes = Object.values(k.growth).flatMap(x => x.notes).map(n => `<p class="kid-note">${esc(n)}</p>`).join("");
  const rows = k.measurements.slice(0, 5).map(r => `
    <li class="item" data-id="${esc(r.id)}"><span class="ms-day">${fmtDay(r.day)}</span>
      <span class="ms-vals">${Object.entries(MEASURES).map(([key, [, unit]]) => r[key] == null ? "" : `${num1(r[key])} ${unit}`).filter(Boolean).join(" · ")}${r.note ? ` · ${esc(r.note)}` : ""}</span>
      <button type="button" class="rbtn ghost" data-act="del-growth" aria-label="Remove the measurement from ${fmtDay(r.day)}">✕</button></li>`).join("");
  return `
  <section class="panel" id="kid-${id}" aria-labelledby="kid-h-${id}">
    <div class="panel-head">
      <div><span class="label">Hearth / Family</span><h2 id="kid-h-${id}">${esc(k.name)} / Growth.</h2>
        <p class="panel-sub">${esc(k.age_text)} · born ${fmtDay(k.born)}</p></div>
      <span class="hint">WHO growth standards</span>
    </div>
    <div class="kid-tiles">${tiles}</div>
    ${growthChart(k, m)}
    ${notes}
    <form class="add" data-form="growth">
      <label for="g-day-${id}">on <input type="date" id="g-day-${id}" value="${today}" min="${esc(k.born)}" max="${today}" required></label>
      ${Object.entries(MEASURES).map(([key, [name, unit, step]]) => `<label for="g-${key}-${id}"><input type="number" id="g-${key}-${id}" data-m="${key}" step="${step}" min="0" inputmode="decimal" placeholder="${name.toLowerCase()}" aria-label="${name} in ${unit}"> ${unit}</label>`).join("")}
      <button class="rbtn" type="submit">Add</button>
    </form>
    ${rows ? `<ul class="list kid-ms" aria-label="Recent measurements">${rows}</ul>` : ""}
  </section>`;
}
function niceStep(span, n) {
  const raw = span / n, mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map(f => f * mag).find(s => s >= raw);
}
function growthChart(k, m) {
  const narrow = typeof innerWidth === "number" && innerWidth < 640;  // fewer units across, so the labels stay readable on a phone
  const g = k.growth[m], W = narrow ? 360 : 600, H = narrow ? 240 : 250, L = 30, R = 36, T = 10, B = 24;
  const end = k.chart_end, c = g.curves, pts = g.points;
  const vals = [...c["3"], ...c["97"]].map(p => p[1]).concat(pts.map(p => p.value));
  const step = niceStep(Math.max(...vals) - Math.min(...vals), 5);
  const lo = Math.floor(Math.min(...vals) / step) * step, hi = Math.ceil(Math.max(...vals) / step) * step;
  const x = d => L + (W - L - R) * d / end, y = v => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
  const line = pts => pts.map(([d, v], i) => `${i ? "L" : "M"}${x(d).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const band = (a, b) => `${line(c[a])}${c[b].slice().reverse().map(([d, v]) => `L${x(d).toFixed(1)},${y(v).toFixed(1)}`).join("")}Z`;
  const grid = [];
  for (let v = lo; v <= hi + 1e-9; v += step) grid.push(`<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="gc-grid"/><text x="${L - 6}" y="${y(v) + 3}" text-anchor="end">${num1(v)}</text>`);
  const months = end / 30.4375, every = months <= 12 ? 1 : months <= 24 ? 3 : 6;
  for (let mo = 0; mo <= months; mo += every) {
    const label = mo === 0 ? "Birth" : mo % 12 === 0 && mo >= 24 ? `${mo / 12}y` : `${mo}m`;
    grid.push(`<text x="${x(mo * 30.4375)}" y="${H - 6}" text-anchor="middle">${label}</text>`);
  }
  const labels = Object.keys(c).map(p => `<text x="${W - R + 5}" y="${y(c[p][c[p].length - 1][1]) + 3}" class="gc-p">${p === "3" ? "3rd" : `${p}th`}</text>`).join("");
  const dots = pts.map(p => `<circle cx="${x(p.age)}" cy="${y(p.value)}" r="3.6"><title>${fmtDay(p.day)}: ${num1(p.value)} ${g.unit}, ${esc(p.label)}</title></circle>`).join("");
  const today = k.age <= end ? `<line x1="${x(k.age)}" x2="${x(k.age)}" y1="${T}" y2="${H - B}" class="gc-today"/><text x="${x(k.age)}" y="${T + 8}" class="gc-today-l" text-anchor="middle">Today</text>` : "";
  return `
  <div class="gchart">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(k.name)}'s ${MEASURES[m][0].toLowerCase()} on the WHO percentile curves${pts.length ? `, latest ${esc(pts[pts.length - 1].label)}` : ""}">
      ${grid.join("")}
      <path d="${band("3", "97")}" class="gc-outer"/><path d="${band("15", "85")}" class="gc-inner"/>
      <path d="${line(c["50"])}" class="gc-mid"/><path d="${line(c["3"])}" class="gc-edge"/><path d="${line(c["97"])}" class="gc-edge"/>
      ${today}${labels}
      ${pts.length > 1 ? `<path d="${line(pts.map(p => [p.age, p.value]))}" class="gc-line"/>` : ""}
      <g class="gc-dots">${dots}</g>
    </svg>
    ${pts.length ? "" : `<p class="note">No ${MEASURES[m][0].toLowerCase()} yet. Add one below, from today or from the health booklet.</p>`}
  </div>`;
}

/* Care: what's due, things from before Hearth to confirm, what's coming, and what's done. */
function carePanel(k) {
  const id = esc(k.id);
  const ask = k.care.filter(c => c.state === "check");
  const now = k.care.filter(c => ["over", "due", "soon"].includes(c.state));
  const next = k.care.filter(c => c.state === "later").slice(0, Math.max(1, 3 - now.length));
  const done = k.care.filter(c => c.state === "done").reverse();
  const showDone = state.showDone.has(k.id);
  const row = c => `
    <li class="r" data-state="${c.state}" data-code="${esc(c.code || "")}" data-id="${esc(c.id || "")}">
      <div><div class="r-head"><span class="kind kind-${c.kind}" title="${c.kind === "shot" ? "Vaccine" : c.kind === "visit" ? "Check-up" : c.kind === "test" ? "Test" : "Extra"}"></span><span class="r-name">${esc(c.name)}</span></div>
        <div class="r-meta">${[esc(c.detail), c.kind === "extra" || ["later", "soon"].includes(c.state) ? "" : `${c.state === "done" ? "due " : ""}${fmtDay(c.due)}`].filter(Boolean).join(" · ")}</div></div>
      <div class="r-actions"><span class="pill">${esc(c.state === "done" && c.label.startsWith("Done ") ? `Done ${fmtDay(c.label.slice(5))}` : c.label)}</span>
        ${c.state === "done" ? `<button class="rbtn ghost" type="button" data-act="care-undo" aria-label="Not done: ${esc(c.name)}">✕</button>`
                             : `<button class="rbtn primary" type="button" data-act="care-done">Done</button>`}</div>
    </li>`;
  return `
  <section class="panel care" aria-labelledby="care-h-${id}">
    <div class="panel-head"><div><span class="label">Hearth / Care</span><h2 id="care-h-${id}">${esc(k.name)} / Care.</h2>
      <p class="panel-sub">Check-ups and vaccines from Portugal's national programmes</p></div></div>
    ${ask.length ? `
    <div class="kid-ask">
      <p>Hearth started following ${esc(k.name)} recently. Were these done? Tick the ones that were.</p>
      <ul class="list">${ask.map(c => `<li class="item" data-code="${esc(c.code)}"><input type="checkbox" id="ask-${id}-${esc(c.code)}" data-act="ask-tick"><label for="ask-${id}-${esc(c.code)}">${esc(c.name)} <span class="r-meta">· ${fmtDay(c.due)}</span></label></li>`).join("")}</ul>
      <button class="rbtn primary" type="button" data-act="catch-up">All of these were done</button>
    </div>` : ""}
    <ul class="rhythms">${now.concat(next).map(row).join("") || `<li class="note">Nothing due. All caught up.</li>`}</ul>
    ${done.length ? `<button type="button" class="linkish hint kid-more" data-act="show-done" aria-expanded="${showDone}">${showDone ? "Hide" : "Show"} ${done.length} done</button>` : ""}
    ${showDone ? `<ul class="rhythms kid-done">${done.map(row).join("")}</ul>` : ""}
    ${k.prep ? prepCard(k) : ""}
    <p class="kid-src">Following the PNV and PNSIJ schedules. The health booklet (boletim) and the nurse have the final word.</p>
    <form class="add" data-form="extra">
      <input type="text" id="x-name-${id}" placeholder="Something else: RSV antibody, flu vaccine…" aria-label="Something outside the schedule" maxlength="60" required>
      <label for="x-day-${id}">on <input type="date" id="x-day-${id}" value="${isoDay(new Date())}" min="${esc(k.born)}" max="${isoDay(new Date())}" required></label>
      <button class="rbtn" type="submit">Add</button>
    </form>
  </section>`;
}

/* Milestones: a timeline of what's been seen against the age most children do it by, the
   checklist for one age at a time, and play ideas towards it. Ticking one logs it as a first. */
const AREA_SHORT = { social: "Social", talk: "Talking", think: "Thinking", move: "Moving" };
const MONTH = 30.4375;
function milestonesPanel(k) {
  const id = esc(k.id), ms = k.milestones;
  const pick = state.mfocus[k.id] ?? ms.focus, cp = ms.checkpoints.find(c => c.months === pick) || ms.checkpoints[0];
  const tabs = ms.checkpoints.map(c => `<button type="button" data-act="mtab" data-months="${c.months}" aria-pressed="${c.months === cp.months}"
      class="${c.reached && c.seen < c.total ? "open" : ""}">${c.months < 24 ? `${c.months}m` : `${c.months / 12}y`}<small>${c.seen}/${c.total}</small></button>`).join("");
  const groups = Object.entries(ms.areas).map(([area, name]) => {
    const items = cp.items.filter(i => i.area === area);
    return `<div class="m-group"><span class="label">${esc(name)}</span><ul class="list">${items.map(i => `
      <li class="item m-item ${i.seen ? "done" : ""}" data-code="${esc(i.code)}" ${i.seen ? `data-id="${esc(i.seen.id)}"` : ""}>
        <input type="checkbox" id="m-${id}-${esc(i.code)}" data-act="mtick" ${i.seen ? "checked" : ""}>
        <label for="m-${id}-${esc(i.code)}">${esc(i.text)}</label>
        ${i.seen ? `<span class="m-day"><button type="button" data-act="mday-pick" title="Change the day">${parseDay(i.seen.day).toLocaleDateString([], { day: "numeric", month: "short" })}</button><input type="date" data-act="mday" value="${esc(i.seen.day)}" min="${esc(k.born)}" max="${isoDay(new Date())}" aria-label="Day first seen" tabindex="-1"></span>` : ""}
      </li>`).join("")}</ul></div>`;
  }).join("");
  const lead = cp.reached
    ? (cp.seen === cp.total ? `All ${cp.total} seen. Lovely.` : `${cp.seen} of ${cp.total} seen. Most children do these by ${cp.label}: tick them as you notice them, and mention any you haven't seen at the next check-up.`)
    : `Coming up: most children do these by ${cp.label}. ${cp.seen ? `${cp.seen} seen already.` : ""}`;
  return `
  <section class="panel" aria-labelledby="ms-h-${id}">
    <div class="panel-head"><div><span class="label">Hearth / Development</span><h2 id="ms-h-${id}">${esc(k.name)} / Milestones.</h2>
      <p class="panel-sub">${k.sex === "girl" ? "Her" : "His"} own pace, next to what most children do by each age</p></div><span class="hint">CDC checklists</span></div>
    ${timeline(k)}
    <div class="seg m-tabs" role="group" aria-label="Checklist by age">${tabs}</div>
    <p class="m-lead">${esc(lead)}</p>
    <div class="m-groups">${groups}</div>
    <div class="m-play"><span class="label">Play towards ${esc(cp.label)}</span><ul>${cp.play.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>
  </section>`;
}
function timeline(k) {
  const ms = k.milestones, own = k.firsts.filter(f => !f.code);
  const ageM = k.age / MONTH, endM = Math.min(24, Math.max(6, Math.ceil(ageM) + 3, ms.focus + 1));
  const narrow = typeof innerWidth === "number" && innerWidth < 640;
  const W = narrow ? 360 : 600, L = 58, R = 10, T = 6, RH = 24, rows = [...Object.keys(ms.areas), "own"], H = T + rows.length * RH + 22;
  const x = m => L + (W - L - R) * Math.min(m, endM) / endM, yRow = i => T + i * RH + RH / 2;
  const out = [];
  rows.forEach((r, i) => out.push(`<text x="${L - 8}" y="${yRow(i) + 3}" text-anchor="end">${r === "own" ? "Own firsts" : AREA_SHORT[r]}</text>`,
                                   `<line x1="${L}" x2="${W - R}" y1="${yRow(i)}" y2="${yRow(i)}" class="tl-row"/>`));
  for (const c of ms.checkpoints.filter(c => c.months <= endM))
    out.push(`<line x1="${x(c.months)}" x2="${x(c.months)}" y1="${T}" y2="${H - 22}" class="tl-cp"/><text x="${x(c.months)}" y="${H - 8}" text-anchor="middle">${c.months}m</text>`);
  out.push(`<text x="${x(0)}" y="${H - 8}" text-anchor="middle">Birth</text>`);
  if (ageM <= endM) out.push(`<line x1="${x(ageM)}" x2="${x(ageM)}" y1="${T}" y2="${H - 22}" class="gc-today"/>`);
  for (const c of ms.checkpoints.filter(c => c.months <= endM)) {
    rows.slice(0, 4).forEach((area, ri) => {
      const items = c.items.filter(i => i.area === area);
      items.forEach((it, j) => {
        const dy = (j - (items.length - 1) / 2) * Math.min(4, 14 / Math.max(1, items.length - 1)), y = yRow(ri) + dy;
        const by = `<circle cx="${x(c.months)}" cy="${y}" r="3" class="tl-by ${c.reached && !it.seen ? "open" : ""}"><title>${esc(it.text)}: most children by ${c.label}${it.seen ? "" : c.reached ? ", not ticked yet" : ""}</title></circle>`;
        if (!it.seen) return out.push(by);
        const sx = x(it.seen.age / MONTH);
        out.push(`<line x1="${sx}" x2="${x(c.months)}" y1="${y}" y2="${y}" class="tl-link"/>`, by,
                 `<circle cx="${sx}" cy="${y}" r="3.4" class="tl-seen"><title>${esc(it.text)}: ${fmtDay(it.seen.day)}, at ${esc(k.firsts.find(f => f.id === it.seen.id)?.age_text || "")}</title></circle>`);
      });
    });
  }
  own.filter(f => f.age / MONTH <= endM).forEach(f => {
    const cx = x(f.age / MONTH), cy = yRow(4);
    out.push(`<rect x="${cx - 3.2}" y="${cy - 3.2}" width="6.4" height="6.4" transform="rotate(45 ${cx} ${cy})" class="tl-own"><title>${esc(f.text)}: ${fmtDay(f.day)}, at ${esc(f.age_text)}</title></rect>`);
  });
  return `
  <div class="tl"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Timeline of ${esc(k.name)}'s milestones from birth to ${endM} months">${out.join("")}</svg>
    <p class="tl-key"><span><i class="k-seen"></i>Seen, at ${k.sex === "girl" ? "her" : "his"} age then</span><span><i class="k-by"></i>Age most children do it by</span><span><i class="k-open"></i>Not ticked yet</span></p></div>`;
}

/* Check-up prep: what to bring to the next visit. Open by default when the visit is close. */
function prepCard(k) {
  const id = esc(k.id), p = k.prep, close = ["over", "due", "soon"].includes(p.state);
  const open = state.prepOpen[k.id] ?? close;
  const qs = k.questions.filter(q => !q.asked);
  return `
  <div class="prep ${open ? "is-open" : ""}" data-state="${esc(p.state)}">
    <button type="button" class="prep-head" data-act="prep-toggle" aria-expanded="${open}">
      <span><span class="label">Check-up prep</span><b>${esc(p.visit)}</b></span><span class="pill">${esc(p.label)}</span></button>
    ${open ? `
    <div class="prep-body">
      <div><span class="label">Growth to compare</span>${p.growth.length ? `<ul>${p.growth.map(g => `<li>${esc(g).replace(/\((\d{4}-\d{2}-\d{2})\)$/, (_, d) => `<span class="r-meta">· ${fmtDay(d)}</span>`)}</li>`).join("")}</ul>` : `<p class="note">Nothing measured yet. The nurse will weigh and measure ${esc(k.name)}: add the numbers here after.</p>`}</div>
      <div><span class="label">New since ${fmtDay(p.since)}</span>${p.seen.length ? `<ul>${p.seen.map(f => `<li>${esc(f.text)} <span class="r-meta">· ${fmtDay(f.day)}</span></li>`).join("")}</ul>` : `<p class="note">Nothing logged since the last check-up.</p>`}</div>
      <div><span class="label">Not ticked yet</span>${p.not_seen.length ? `
        <p class="prep-hint">If you haven't seen these, mention them. The nurse can say whether anything needs a closer look; often it's just a matter of time.</p>
        <ul class="list">${p.not_seen.map(m => `<li class="item" data-code="${esc(m.code)}"><input type="checkbox" id="p-${id}-${esc(m.code)}" data-act="mtick"><label for="p-${id}-${esc(m.code)}">${esc(m.text)} <span class="r-meta">· by ${m.months} months</span></label></li>`).join("")}</ul>`
        : `<p class="note">Everything on the checklist so far has been seen.</p>`}</div>
      <div><span class="label">Questions to ask</span>
        <ul class="list">${qs.map(q => `<li class="item" data-qid="${esc(q.id)}"><input type="checkbox" id="q-${esc(q.id)}" data-act="asked"><label for="q-${esc(q.id)}">${esc(q.text)}</label><button type="button" class="rbtn ghost" data-act="del-q" aria-label="Remove the question">✕</button></li>`).join("")}</ul>
        <form class="add" data-form="question">
          <input type="text" id="q-text-${id}" placeholder="Sleep, feeding, a rash, vitamin D…" aria-label="A question for the nurse or doctor" maxlength="200" required>
          <button class="rbtn" type="submit">Add</button>
        </form></div>
    </div>` : ""}
  </div>`;
}

/* Firsts: the household's own moments, the ones on no checklist. */
function firstsPanel(k) {
  const id = esc(k.id), own = k.firsts.filter(f => !f.code);
  return `
  <section class="panel" aria-labelledby="firsts-h-${id}">
    <div class="panel-head"><div><span class="label">Hearth / Memories</span><h2 id="firsts-h-${id}">${esc(k.name)} / Firsts.</h2>
      <p class="panel-sub">The moments on no checklist: first bath, first visit to Grandma, first beach</p></div></div>
    <ul class="rhythms">${own.map(f => `
      <li class="r" data-id="${esc(f.id)}"><div><div class="r-name">${esc(f.text)}</div><div class="r-meta">${fmtDay(f.day)} · at ${esc(f.age_text)}</div></div>
        <div class="r-actions"><button class="rbtn ghost" type="button" data-act="del-first" aria-label="Remove ${esc(f.text)}">✕</button></div></li>`).join("")
      || `<li class="note">Nothing logged yet. The first one is always special.</li>`}</ul>
    <form class="add" data-form="first">
      <input type="text" id="f-text-${id}" placeholder="First bath, first trip to the sea…" aria-label="What happened" maxlength="80" required>
      <label for="f-day-${id}">on <input type="date" id="f-day-${id}" value="${isoDay(new Date())}" min="${esc(k.born)}" max="${isoDay(new Date())}" required></label>
      <button class="rbtn" type="submit">Add</button>
    </form>
  </section>`;
}

const kidOf = el => state.kids.find(k => k.id === el.closest("[data-kid]")?.dataset.kid);
$("#kids").addEventListener("click", async e => {
  const btn = e.target.closest("[data-act]"); if (!btn || btn.tagName === "INPUT") return;  // checkboxes and dates: see "change"
  const k = kidOf(btn), act = btn.dataset.act;
  if (act === "measure") { state.measure = btn.dataset.m; store.set("hearth.measure", state.measure); return renderKids(); }
  if (act === "show-done") { state.showDone.has(k.id) ? state.showDone.delete(k.id) : state.showDone.add(k.id); return renderKids(); }
  if (act === "mday-pick") { const input = btn.nextElementSibling; try { input.showPicker(); } catch { input.focus(); } return; }
  if (act === "mtab") { state.mfocus[k.id] = +btn.dataset.months; return renderKids(); }
  if (act === "prep-toggle") { state.prepOpen[k.id] = btn.getAttribute("aria-expanded") !== "true"; return renderKids(); }
  const li = btn.closest("[data-id], [data-code]"), rid = li?.dataset.id, code = li?.dataset.code;
  try {
    if (act === "care-done") {
      const row = await api("PUT", `/api/kids/${k.id}/care/${code}`, {});
      toast(`${k.name}: ${li.querySelector(".r-name").textContent} done`, () => api("DELETE", `/api/care/${row.id}`).catch(fail));
    } else if (act === "care-undo") {
      const c = k.care.find(x => x.id === rid);
      await api("DELETE", `/api/care/${rid}`);
      toast(`${c.name}: not done`, () => (c.code ? api("PUT", `/api/kids/${k.id}/care/${c.code}`, { day: c.day })
                                                  : api("POST", `/api/kids/${k.id}/care`, { name: c.name, day: c.day })).catch(fail));
    } else if (act === "catch-up") {
      const r = await api("POST", `/api/kids/${k.id}/care/catch-up`);
      toast(`Ticked ${plural(r.done.length, "earlier item")}`);
    } else if (act === "del-growth") {
      const r = k.measurements.find(x => x.id === rid);
      await api("DELETE", `/api/growth/${rid}`);
      toast(`Removed the measurement from ${fmtDay(r.day)}`, () => api("POST", `/api/kids/${k.id}/growth`, r).catch(fail));
    } else if (act === "del-first") {
      const f = k.firsts.find(x => x.id === rid);
      await api("DELETE", `/api/firsts/${rid}`);
      toast(`Removed ${f.text}`, () => api("POST", `/api/kids/${k.id}/firsts`, { id: f.id, text: f.text, day: f.day }).catch(fail));
    } else if (act === "del-q") {
      const q = k.questions.find(x => x.id === btn.closest("[data-qid]").dataset.qid);
      await api("DELETE", `/api/questions/${q.id}`);
      toast("Question removed", () => api("POST", `/api/kids/${k.id}/questions`, { id: q.id, text: q.text }).catch(fail));
    }
  } catch { fail(); }
});
$("#kids").addEventListener("change", async e => {
  const el = e.target, act = el.dataset.act; if (!act) return;
  const k = kidOf(el), li = el.closest("[data-code], [data-qid]");
  try {
    if (act === "ask-tick") await api("PUT", `/api/kids/${k.id}/care/${li.dataset.code}`, { day: null });
    else if (act === "mtick" && el.checked) {
      const f = await api("POST", `/api/kids/${k.id}/firsts`, { code: li.dataset.code });
      toast(`${k.name}: ${f.text}`, () => api("DELETE", `/api/firsts/${f.id}`).catch(fail));
    } else if (act === "mtick") {
      const f = k.firsts.find(x => x.code === li.dataset.code);
      await api("DELETE", `/api/firsts/${f.id}`);
      toast(`Unticked: ${f.text}`, () => api("POST", `/api/kids/${k.id}/firsts`, { id: f.id, code: f.code, day: f.day }).catch(fail));
    } else if (act === "mday" && el.value) await api("PATCH", `/api/firsts/${li.dataset.id}`, { day: el.value });
    else if (act === "asked") await api("PATCH", `/api/questions/${li.dataset.qid}`, { asked: isoDay(new Date()) });
  } catch { if (el.type === "checkbox") el.checked = !el.checked; fail(); }
});
$("#kids").addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, kind = f.dataset.form, k = kind === "kid" ? null : kidOf(f);
  const val = sel => f.querySelector(sel).value.trim();
  try {
    if (kind === "kid") {
      await api("POST", "/api/kids", { name: val("#kid-name"), born: val("#kid-born"), sex: val("#kid-sex") });
    } else if (kind === "growth") {
      const body = { day: val('input[type="date"]') };
      f.querySelectorAll("[data-m]").forEach(i => { const v = parseFloat(i.value.replace(",", ".")); if (v > 0) body[i.dataset.m] = v; });
      if (!body.weight && !body.length && !body.head) return toast("Add a weight, a length or a head size.");
      await api("POST", `/api/kids/${k.id}/growth`, body);
      f.querySelectorAll("[data-m]").forEach(i => i.value = "");
    } else if (kind === "extra") {
      await api("POST", `/api/kids/${k.id}/care`, { name: val('input[type="text"]'), day: val('input[type="date"]') });
      f.querySelector('input[type="text"]').value = "";
    } else if (kind === "first") {
      const text = val('input[type="text"]');
      await api("POST", `/api/kids/${k.id}/firsts`, { text, day: val('input[type="date"]') });
      f.querySelector('input[type="text"]').value = "";
      toast(`${k.name}: ${text}. Lovely.`);
    } else if (kind === "question") {
      await api("POST", `/api/kids/${k.id}/questions`, { text: val('input[type="text"]') });
      f.querySelector('input[type="text"]').value = "";
    }
  } catch { toast("That didn't save. Check the numbers and the date."); }
});

/* ---------- Navigation ---------- */
const navLinks = [...document.querySelectorAll("nav a")];
function markNav() {
  let on = "top";
  for (const id of ["kids", "waiting", "supply", "orders", "map", "ops"]) { const el = document.getElementById(id); if (el && el.getBoundingClientRect().top < innerHeight * 0.35) { on = id; break; } }
  if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) on = state.kids?.length ? "kids" : "waiting";
  navLinks.forEach(a => a.classList.toggle("on", a.getAttribute("href") === `#${on}`));
}
addEventListener("scroll", markNav, { passive: true });
document.querySelectorAll("[data-focus]").forEach(a => a.addEventListener("click", () => setTimeout(() => document.getElementById(a.dataset.focus)?.focus({ preventScroll: true }), 300)));

/* ---------- Finder (⌘K or /) ---------- */
/* Subsequence match: every query character must appear in order. Runs of adjacent characters and
   matches at word starts score higher, so "wp" finds "Water the plants" ahead of "Swap filter". */
function fuzzy(q, text) {
  const t = text.toLowerCase(), hits = [];
  let score = t.startsWith(q) ? 8 : t.includes(q) ? 4 : 0, from = 0, run = 0;
  for (const ch of q) {
    const i = t.indexOf(ch, from); if (i < 0) return null;
    run = hits.length && i === from ? run + 1 : 0;
    score += 1 + run * 2 + (i === 0 || /[\s\-_/·,.(]/.test(t[i - 1]) ? 3 : 0) - Math.min(2, (i - from) * .15);
    hits.push(i); from = i + 1;
  }
  return { score: score - t.length * .01, hits };
}
const marked = (text, hits = []) => { const h = new Set(hits); return [...text].map((c, i) => h.has(i) ? `<mark>${esc(c)}</mark>` : esc(c)).join(""); };

function flash(el) {
  if (!el) return;
  el.scrollIntoView({ block: "center", behavior: reduceMotion ? "auto" : "smooth" });
  el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
}
function goTo(sel) { flash(document.querySelector(sel)); }
function goToRhythm(id) {
  const sel = `.r[data-id="${CSS.escape(id)}"]`;
  if (!document.querySelector(sel)) setFilter("all");
  goTo(sel);
}
function goToForm(section, input, value) {
  goTo(`#${section}`);
  const el = document.getElementById(input);
  if (value != null) el.value = value;
  setTimeout(() => el.focus({ preventScroll: true }), 300);
}

function finderEntries(q) {
  const now = new Date(), out = [];
  if (state.rhythms) for (const r of [...state.rhythms].sort((a, b) => rank[a.st.state] - rank[b.st.state] || a.st.fill - b.st.fill)) {
    const by = member(r.owner);
    out.push({ kind: "Order", text: r.name, sub: `${r.st.label}${by ? ` · ${by.name}` : ""}`, run: () => goToRhythm(r.id) });
  }
  if (state.list) for (const i of state.list)
    out.push({ kind: "Supply", text: i.text, sub: i.done ? "Checked" : "On the run", run: () => goTo(`#list .item[data-id="${CSS.escape(i.id)}"]`) });
  if (state.waits) for (const w of state.waits)
    out.push({ kind: "Waiting", text: `${w.who}: ${w.text}`, sub: waitStatus(w).label, run: () => goTo(`#waits .r[data-id="${CSS.escape(w.id)}"]`) });
  if (state.events) state.events.forEach((e, n) => {
    if (e.end <= now) return;
    const day = dayDiff(now, e.start) <= 0 ? "Today" : dayDiff(now, e.start) === 1 ? "Tomorrow" : e.start.toLocaleDateString([], { weekday: "long" });
    out.push({ kind: "Event", text: e.title, sub: `${day} · ${e.allDay ? "All day" : hm(e.start)}`, run: () => showEvent(e) });
  });
  const acts = [
    ["Add order", () => goToForm("orders", "rh-name")],
    ["Add supply", () => goToForm("supply", "li-text")],
    ["Add something we're waiting for", () => goToForm("waiting", "wa-text")],
    ["Switch person", openPeople],
    [state.filter === "mine" ? "Show all orders" : "Show my orders", () => setFilter(state.filter === "mine" ? "all" : "mine")],
    ["Refresh calendar", () => { loadCalendar(true); toast("Refreshing calendar…"); }],
    ["Ops schedule", () => goTo("#ops")], ["Ops map", () => goTo("#map")], ["Standing orders", () => goTo("#orders")], ["Supply run", () => goTo("#supply")], ["Waiting on", () => goTo("#waiting")],
  ];
  if (state.list?.some(i => i.done)) acts.push(["Clear checked supplies", () => $("#clear-done").click()]);
  for (const [text, run] of acts) out.push({ kind: "Action", text, sub: "", run });

  if (!q) return out.filter(e => e.kind !== "Supply" || e.sub !== "Checked").slice(0, 40);
  const res = out.map(e => ({ ...e, m: fuzzy(q, e.text) })).filter(e => e.m).sort((a, b) => b.m.score - a.m.score).slice(0, 40);
  const raw = $("#find-q").value.trim();
  res.push({ kind: "New", text: `Add “${raw}” to the supply run`, sub: "", run: async () => {
    try { await api("POST", "/api/items", { text: raw.slice(0, 80), by: state.me }); toast(`Added ${raw}`); } catch { fail(); }
  } });
  res.push({ kind: "New", text: `New standing order “${raw}”`, sub: "", run: () => goToForm("orders", "rh-name", raw.slice(0, 60)) });
  return res;
}

const finder = { items: [], active: 0 };
function renderFinder() {
  const q = $("#find-q").value.toLowerCase().replace(/\s+/g, "");
  finder.items = finderEntries(q); finder.active = 0;
  $("#find-list").innerHTML = finder.items.map((e, i) => `
    <li role="option" id="find-${i}" data-i="${i}" class="find-${e.kind.toLowerCase()}">
      <span class="label">${e.kind}</span><span class="find-text">${marked(e.text, e.m?.hits)}</span>${e.sub ? `<span class="find-sub">${esc(e.sub)}</span>` : ""}
    </li>`).join("");
  setActive(0);
}
function setActive(i) {
  const n = finder.items.length; if (!n) return;
  finder.active = (i + n) % n;
  document.querySelectorAll("#find-list [role=option]").forEach((li, k) => li.setAttribute("aria-selected", String(k === finder.active)));
  $("#find-q").setAttribute("aria-activedescendant", `find-${finder.active}`);
  document.getElementById(`find-${finder.active}`)?.scrollIntoView({ block: "nearest" });
}
function openFinder() {
  if (!$("#people").hidden) return;
  if (state.rhythms) visibleRhythms();
  $("#finder").hidden = false; $("#find-q").value = ""; renderFinder(); $("#find-q").focus();
}
function closeFinder() { $("#finder").hidden = true; }
function runFinder(i) { const e = finder.items[i]; if (!e) return; closeFinder(); e.run(); }

$("#find-open").addEventListener("click", openFinder);
$("#find-q").addEventListener("input", renderFinder);
$("#find-q").addEventListener("keydown", e => {
  if (e.key === "ArrowDown" || (e.ctrlKey && e.key === "n")) { e.preventDefault(); setActive(finder.active + 1); }
  else if (e.key === "ArrowUp" || (e.ctrlKey && e.key === "p")) { e.preventDefault(); setActive(finder.active - 1); }
  else if (e.key === "Enter") { e.preventDefault(); runFinder(finder.active); }
});
$("#find-list").addEventListener("mousemove", e => { const li = e.target.closest("[data-i]"); if (li && +li.dataset.i !== finder.active) setActive(+li.dataset.i); });
$("#find-list").addEventListener("click", e => { const li = e.target.closest("[data-i]"); if (li) runFinder(+li.dataset.i); });
$("#finder").addEventListener("click", e => { if (e.target === e.currentTarget) closeFinder(); });
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return $("#finder").hidden ? openFinder() : closeFinder(); }
  if (e.key === "Escape" && !$("#finder").hidden) return closeFinder();
  if (e.key === "/" && $("#finder").hidden && !e.target.closest("input, select, textarea, [contenteditable]")) { e.preventDefault(); openFinder(); }
});

/* ---------- Boot ---------- */
state.me = store.get("hearth.me");
state.filter = store.get("hearth.filter") === "mine" ? "mine" : "all";
state.showLater = store.get("hearth.later") === "1";
if (MEASURES[store.get("hearth.measure")]) state.measure = store.get("hearth.measure");
document.querySelectorAll("[data-filter]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.filter === state.filter)));
renderHeader();
requestAnimationFrame(tick);
loadState().then(() => { if (!state.me || !member(state.me)) openPeople(); else setMe(state.me); });
loadCalendar();
loadKids();
connectStream();
setInterval(() => { renderHeader(); renderWeek(); renderRhythms(); renderMap(); }, 30000);
setInterval(() => renderClock(new Date()), 1000);
setInterval(() => loadCalendar(), 5 * 6e4);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { loadState(); loadCalendar(); loadKids(); } });
