"use strict";
const $ = s => document.querySelector(s);
const DAY = 864e5;
const PALETTE = ["#e2773d", "#5fa8d3", "#9b8cf2", "#6fbf73", "#e9a83a", "#e86a9a"];
const state = { events: null, calendar: null, members: [], rhythms: null, list: null, me: null, filter: "all" };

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
const city = Intl.DateTimeFormat().resolvedOptions().timeZone.split("/").pop().replace(/_/g, " ");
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
    state.members = s.members; state.rhythms = s.rhythms; state.list = s.items;
    if (state.me && !member(state.me)) setMe(null);
    renderAll();
  } catch {
    toast("Can't reach Hearth. Check the Mac mini is on.");
  }
}
function renderAll() { renderPeople(); renderOwnerSelect(); renderRhythms(); renderList(); renderHeader(); }

/* Live updates: any change from any device triggers a reload. */
function connectStream() {
  const es = new EventSource("/api/stream");
  let t;
  es.addEventListener("change", () => { clearTimeout(t); t = setTimeout(loadState, 120); });
  es.onopen = () => { setConn("live", "Live"); loadState(); };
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
    $("#t-ops-s").innerHTML = next ? `Next <b>${esc(next.title)}</b> in ${until(next.start - now)}` : "Nothing else this week";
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
  return `<b>${esc(d.toLocaleDateString([], { weekday: "long" }))}</b> / ${date}`;
}
function weekMessage(html) { $("#week").innerHTML = `<p class="note">${html}</p>`; }
function renderWeek() {
  const cal = state.calendar;
  if (!cal) return;
  if (!cal.configured) {
    $("#t-ops-s").textContent = "Calendar not set up";
    return weekMessage(`No calendar connected yet. In Google Calendar open <b>Settings → your calendar → Integrate calendar</b>, copy the <b>Secret address in iCal format</b>, and add it to <code>HEARTH_CALENDARS</code> in Hearth's <code>.env</code> file.`);
  }
  if (!state.events) return;
  const now = new Date();
  const evs = state.events.filter(e => e.allDay ? e.end > sod(now) : e.end > sod(now));
  const many = new Set(state.events.map(e => e.calendar)).size > 1;
  let html = "";
  if (!evs.length) html = `<p class="note">Nothing on the calendar for the next seven days.</p>`;
  else {
    const next = evs.find(e => !e.allDay && e.start > now);
    const live = evs.find(e => !e.allDay && e.start <= now && e.end > now);
    if (live) html += `<div class="next-up"><span class="k">LIVE</span><span class="label">In progress / until ${hm(live.end)}</span><span>${esc(live.title)}</span></div>`;
    else if (next) html += `<div class="next-up"><span class="k">T-${esc(until(next.start - now).toUpperCase())}</span><span class="label">Next up / ${hm(next.start)}</span><span>${esc(next.title)}</span></div>`;
    const groups = new Map();
    for (const e of evs) { const k = isoDay(e.allDay && e.start < now ? now : e.start); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(e); }
    for (const [k, list] of groups) {
      html += `<div class="day"><div class="day-label label">${dayName(parseDay(k))}</div>`;
      for (const e of list) {
        const cls = !e.allDay && e.end <= now ? "past" : !e.allDay && e.start <= now ? "now" : "";
        const time = e.allDay ? "All day" : `${hm(e.start)}–${hm(e.end)}`;
        const tag = many ? `<span class="ev-cal">${esc(e.calendar)}</span>` : "";
        const join = e.join && e.end > now ? `<a class="join" href="${esc(e.join)}" target="_blank" rel="noopener">Join ↗</a>` : "<span></span>";
        html += `<div class="ev ${cls}" data-i="${state.events.indexOf(e)}"><span class="ev-time">${time}</span><div><span class="ev-title">${esc(e.title)}</span>${tag}${e.where ? `<div class="ev-meta">${esc(e.where)}</div>` : ""}</div>${join}</div>`;
      }
      html += `</div>`;
    }
  }
  if (cal.errors?.length) html += `<p class="stale">Couldn't refresh ${esc(cal.errors.join(", "))}.${cal.stale ? " Showing the last update." : ""}</p>`;
  $("#week").innerHTML = html;
}
async function loadCalendar(refresh = false) {
  try {
    const cal = await api("GET", `/api/calendar${refresh ? "?refresh=1" : ""}`);
    state.calendar = cal;
    state.events = cal.configured ? cal.events.map(toEvent) : null;
    $("#week-hint").textContent = cal.fetchedAt ? `Updated ${hm(new Date(cal.fetchedAt))}` : "";
    renderWeek(); renderHeader();
  } catch {
    if (!state.events) weekMessage("Couldn't load the calendar. It'll try again in a few minutes.");
  }
}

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

/* ---------- Navigation ---------- */
const navLinks = [...document.querySelectorAll("nav a")];
function markNav() {
  let on = "top";
  for (const id of ["supply", "orders", "ops"]) { const el = document.getElementById(id); if (el && el.getBoundingClientRect().top < innerHeight * 0.35) { on = id; break; } }
  if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) on = "supply";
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
  if (state.events) state.events.forEach((e, n) => {
    if (e.end <= now) return;
    const day = dayDiff(now, e.start) <= 0 ? "Today" : dayDiff(now, e.start) === 1 ? "Tomorrow" : e.start.toLocaleDateString([], { weekday: "long" });
    out.push({ kind: "Event", text: e.title, sub: `${day} · ${e.allDay ? "All day" : hm(e.start)}`, run: () => goTo(`#week .ev[data-i="${n}"]`) });
  });
  const acts = [
    ["Add order", () => goToForm("orders", "rh-name")],
    ["Add supply", () => goToForm("supply", "li-text")],
    ["Switch person", openPeople],
    [state.filter === "mine" ? "Show all orders" : "Show my orders", () => setFilter(state.filter === "mine" ? "all" : "mine")],
    ["Refresh calendar", () => { loadCalendar(true); toast("Refreshing calendar…"); }],
    ["Ops schedule", () => goTo("#ops")], ["Standing orders", () => goTo("#orders")], ["Supply run", () => goTo("#supply")],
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
document.querySelectorAll("[data-filter]").forEach(x => x.setAttribute("aria-pressed", String(x.dataset.filter === state.filter)));
renderHeader();
requestAnimationFrame(tick);
loadState().then(() => { if (!state.me || !member(state.me)) openPeople(); else setMe(state.me); });
loadCalendar();
connectStream();
setInterval(() => { renderHeader(); renderWeek(); renderRhythms(); }, 30000);
setInterval(() => renderClock(new Date()), 1000);
setInterval(() => loadCalendar(), 5 * 6e4);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { loadState(); loadCalendar(); } });
