(() => {
"use strict";
const $ = id => document.getElementById(id);
const app = $("app");
const fmt = n => "₺" + Math.round(n).toLocaleString("en-US");
// Many visitors think in Pakistani rupees: 1 TRY ≈ 6.67 PKR (the chat uses 1 PKR = 0.15 TRY).
const fmtPKR = n => "Rs " + (Math.round(n / 0.15 / 10) * 10).toLocaleString("en-US");
const fmtK = n => n >= 10000 ? "₺" + Math.round(n / 1000) + "k" : "₺" + (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const dist = m => m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1)} km`;
const sleep = ms => new Promise(r => setTimeout(r, ms));
function haversine(a1, o1, a2, o2){ const R = 6371000, r = Math.PI / 180, x = Math.sin((a2 - a1) * r / 2) ** 2 + Math.cos(a1 * r) * Math.cos(a2 * r) * Math.sin((o2 - o1) * r / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(x)); }
const api = (path, body) => fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {})
  .then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });

const NEED = [["place", "Where you'll be"], ["nights", "How long"], ["guests", "Guests"], ["room", "Place type"], ["budget", "Budget"]];
const PROVIDERS = {groq: "Groq", rules: "offline mode"};
const TOP = 3;   // how many listings get the "highly suggested" treatment

let P = null;                         // the current search
let results = [], hot = -1;
const intake = {messages: [], known: {}};
const refine = {messages: []};

/* ================= Nesto, the owl (Lottie) ================= */
const ANIM = {};
const animData = name => ANIM[name] ??= fetch(`/static/lottie/${name}.json`).then(r => r.json()).catch(() => null);
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
async function play(el, name, opts = {}){
  if (!el || !window.lottie) return null;
  const data = await animData(name);
  if (!data) return null;
  el.innerHTML = "";
  const a = lottie.loadAnimation({container: el, renderer: "svg", loop: opts.loop ?? true,
    autoplay: !opts.still && (!reduceMotion || opts.once), animationData: JSON.parse(JSON.stringify(data))});
  if (opts.speed) a.setSpeed(opts.speed);
  if (opts.still) a.goToAndStop(0, true);
  el._anim = a;
  return a;
}
/* Nesto stays still and only moves while a message is being written (yours or his). */
let heroOwl;
play($("owlHero"), "owl", {still: true}).then(a => heroOwl = a);
play($("fabOwl"), "owl", {still: true, speed: .8});
play($("ctaOwl"), "owl", {still: true});
let owlTimer = 0;
function owlsMove(on){
  const live = [heroOwl, $("fabOwl")._anim, ...[...document.querySelectorAll(".thread .owl-av")].slice(-1).map(e => e._anim)].filter(Boolean);
  clearTimeout(owlTimer);
  if (on && !reduceMotion) live.forEach(a => a.play());
  else live.forEach(a => a.pause());
}
function owlsNudge(){ owlsMove(true); owlTimer = setTimeout(() => owlsMove(false), 1400); }
["msg", "msg2"].forEach(id => $(id).addEventListener("input", owlsNudge));
function goChat(){
  // On the results page the button opens Nesto's chat; on the start page it scrolls up to it.
  if (app.dataset.view === "results"){ toggleDock(true); return; }
  window.scrollTo({top: 0, behavior: reduceMotion ? "auto" : "smooth"});
  setTimeout(() => $("msg").focus(), 400);
}
$("ctaBtn").onclick = goChat;
document.querySelector('[data-go="chat"]').onclick = e => { e.preventDefault(); goChat(); };
document.querySelector("[data-how]").onclick = () => $("howto").showModal();
function owlAvatars(){ document.querySelectorAll("[data-owl]:not([data-ready])").forEach(el => { el.dataset.ready = 1; play(el, "owl", {still: true, speed: .7}); }); }
owlAvatars();

/* ================= saved session (SQLite on the server) ================= */
let SID = null;
try { SID = localStorage.getItem("nestify_sid"); } catch {}
if (!SID){ SID = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)); try { localStorage.setItem("nestify_sid", SID); } catch {} }
let saveTimer = 0;
function save(){
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => fetch(`/api/session/${SID}`, {method: "PUT", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({data: {view: app.dataset.view, intake, refine, P, saved: Date.now()}})}).catch(() => {}), 400);
}

/* ================= start page: chat first ================= */
const thread = $("thread");
function say(box, role, text){
  const row = document.createElement("div");
  row.className = "row " + role.split(" ")[0];
  if (role.startsWith("a")){ const av = document.createElement("span"); av.className = "owl-av sm"; av.dataset.owl = ""; row.appendChild(av); }
  const d = document.createElement("div");
  d.className = "msg " + role; d.textContent = text;
  row.appendChild(d); box.appendChild(row); box.scrollTop = box.scrollHeight;
  owlAvatars();
  return row;
}
function typing(box){
  const row = say(box, "a typing", "");
  row.querySelector(".msg").innerHTML = '<span class="dots"><i></i><i></i><i></i></span>';
  owlsMove(true);
  return {remove(){ row.remove(); owlsMove(false); }};
}
function renderNeed(){ $("need").innerHTML = NEED.map(([k, l]) => `<span class="${intake.known[k] != null ? "ok" : ""}">${l}</span>`).join(""); }
function greet(){
  thread.innerHTML = "";
  say(thread, "a", "Hi, I'm Nesto! I'll find you a place close to where you'll be every day. Where will you work or study in Istanbul, and for how long?");
  renderNeed();
}
$("examples").addEventListener("click", e => { const b = e.target.closest("button"); if (b){ $("msg").value = b.textContent; $("composer").requestSubmit(); }});

let busy = false, chatGen = 0;
// "New chat": forget the conversation, what Nesto collected and any saved search, then greet again.
function newChat(){
  chatGen++;  // a reply still on its way belongs to the old chat and is dropped
  busy = false; $("sendBtn").disabled = false;
  P = null; intake.messages = []; intake.known = {}; refine.messages = [];
  $("prov").textContent = ""; $("examples").hidden = false; $("msg").value = "";
  save(); greet(); $("msg").focus();
}
$("newChat").onclick = newChat;
$("composer").addEventListener("submit", async e => {
  e.preventDefault();
  const text = $("msg").value.trim();
  if (!text || busy) return;
  const gen = chatGen;
  busy = true; $("sendBtn").disabled = true; $("examples").hidden = true;
  $("msg").value = ""; say(thread, "u", text);
  intake.messages.push({role: "user", content: text});
  const t = typing(thread);
  try {
    const r = await api("/api/chat", {messages: intake.messages.slice(-24), known: intake.known, mode: "intake"});
    t.remove();
    if (gen !== chatGen) return;
    intake.known = r.params;
    intake.messages.push({role: "assistant", content: r.reply});
    $("prov").textContent = PROVIDERS[r.provider] || r.provider;
    renderNeed(); say(thread, "a", r.reply);
    save();
    if (r.done) await handoff(r.params);
  } catch {
    t.remove();
    if (gen !== chatGen) return;
    say(thread, "sys", "Couldn't reach the server. Try again in a moment.");
    intake.messages.pop();
  }
  busy = false; $("sendBtn").disabled = false; $("msg").focus();
});

async function handoff(k){
  const h = document.createElement("div");
  h.className = "handoff"; h.innerHTML = '<span class="hand-anim"></span><b>Nesto is shortlisting your stays…</b>';
  thread.appendChild(h); thread.scrollTop = thread.scrollHeight;
  play(h.querySelector(".hand-anim"), "search", {speed: 1.4});
  P = {place: k.place, lat: k.lat, lng: k.lng, budget: k.budget, guests: k.guests, nights: k.nights, room: k.room, min_rating: null, max_km: 8};
  const gen = chatGen;
  await sleep(1600);
  h.remove();
  if (gen !== chatGen) return;  // "New chat" was pressed meanwhile
  refine.messages = [];
  save();
  // Nesto hands over a link to the custom shortlist; the link opens the listings + map page.
  const url = shortlistUrl(P);
  const card = document.createElement("div");
  card.className = "link-card";
  card.innerHTML = `<div class="lc-top"><span class="lc-ico">${PIN_ICON}</span><div><b>Your shortlist near ${esc(P.place)} is ready</b>
      <span class="lc-url">${esc(url.replace(/^https?:\/\//, ""))}</span></div></div>
    <div class="lc-acts"><a class="btn main" href="${esc(url)}">Open my shortlist</a><button class="btn" type="button">Copy link</button></div>`;
  card.querySelector("button").onclick = e => copyLink(url, e.currentTarget);
  thread.appendChild(card); thread.scrollTop = thread.scrollHeight;
}

/* ================= shortlist links: /s/<code> holds the whole search ================= */
const PIN_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-7-6.1-7-11.5a7 7 0 0 1 14 0C19 14.9 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/></svg>';
const ROOM_CODE = {any: "a", entire: "e", private: "p"};
function encodeP(p){
  const s = [(+p.lat).toFixed(5), (+p.lng).toFixed(5), Math.round(p.budget), p.guests, p.nights, ROOM_CODE[p.room] || "a",
    p.min_rating || 0, p.max_km || 8, String(p.place || "your pin").slice(0, 60)].join("~");
  return btoa(unescape(encodeURIComponent(s))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function decodeP(code){
  try {
    const s = decodeURIComponent(escape(atob(code.replace(/-/g, "+").replace(/_/g, "/"))));
    const [lat, lng, budget, guests, nights, room, rating, km, ...place] = s.split("~");
    const p = {lat: +lat, lng: +lng, budget: +budget, guests: +guests, nights: +nights,
      room: {a: "any", e: "entire", p: "private"}[room] || "any", min_rating: +rating || null, max_km: +km || 8, place: place.join("~") || "your pin"};
    const ok = p.lat > 40.8 && p.lat < 41.35 && p.lng > 28.4 && p.lng < 29.5 && p.budget > 0 && p.guests >= 1 && p.guests <= 16 && p.nights >= 1 && p.nights <= 365;
    return ok ? p : null;
  } catch { return null; }
}
const shortlistUrl = p => `${location.origin}/s/${encodeP(p)}`;
$("shareBtn").onclick = e => { if (P) copyLink(shortlistUrl(P), e.currentTarget); };
window.addEventListener("popstate", () => location.reload());
function copyLink(url, btn){
  const done = () => { if (btn){ const t = btn.textContent; btn.textContent = "Copied!"; setTimeout(() => btn.textContent = t, 1500); } };
  (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject()).then(done).catch(() => { prompt("Copy this link:", url); });
}

api("/api/areas").then(list => {
  $("areaGrid").innerHTML = list.map(a => `
    <button class="area" type="button" data-name="${esc(a.name)}">
      <img src="${esc(a.image)}" alt="${esc(a.name)}" loading="lazy" onload="this.parentNode.classList.add('ok')">
      <span class="area-txt"><b>${esc(a.name)}</b><span>${esc(a.blurb)}</span>
        <small>${a.stays.toLocaleString("en-US")} stays nearby${a.typical ? ` · typically ${fmt(a.typical)} a night` : ""}</small></span>
    </button>`).join("");
  $("areaGrid").onclick = e => {
    const b = e.target.closest(".area"); if (!b || busy) return;
    window.scrollTo({top: 0, behavior: reduceMotion ? "auto" : "smooth"});
    $("msg").value = `I'll be near ${b.dataset.name}`;
    $("composer").requestSubmit();
  };
}).catch(() => {});

/* ================= results page ================= */
let map, pin, ring, pills, poiLayer, dots, stationLayer;
let GOOGLE_KEY = null;
api("/api/config").then(c => { GOOGLE_KEY = c.google_maps_key; }).catch(() => {});

/* Base maps, like Google's "Layers" switcher. All free, no key needed. */
const ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
const MAP_RED = "#E03131";  // pins and rings on the map
const OSM_ATTR = "&copy; OpenStreetMap contributors";
const BASES = {
  // Esri's street map: served from a fast CDN, so the map appears right away.
  map: {label: "Map", layers: () => [L.tileLayer(ESRI + "World_Street_Map/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 19, maxZoom: 20, attribution: "&copy; Esri, HERE, Garmin, " + OSM_ATTR})]},
  satellite: {label: "Satellite", layers: () => [
    L.tileLayer(ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 19, maxZoom: 20, attribution: "Imagery &copy; Esri, Maxar, Earthstar Geographics"}),
    L.tileLayer(ESRI + "Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 19, maxZoom: 20}),
    L.tileLayer(ESRI + "Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 19, maxZoom: 20, opacity: .7})]},
  terrain: {label: "Terrain", layers: () => [L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", {maxNativeZoom: 17, maxZoom: 20, subdomains: "abc", attribution: OSM_ATTR + ", SRTM | &copy; OpenTopoMap"})]},
  light: {label: "Light", layers: () => [
    L.tileLayer(ESRI + "Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 16, maxZoom: 20, attribution: "&copy; Esri, HERE, Garmin, " + OSM_ATTR}),
    L.tileLayer(ESRI + "Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {maxNativeZoom: 16, maxZoom: 20})]},
};
let baseName = "map", baseGroup = null;
function setBase(name){
  baseName = name;
  if (baseGroup) map.removeLayer(baseGroup);
  baseGroup = L.layerGroup(BASES[name].layers()).addTo(map);
  baseGroup.eachLayer(l => l.bringToBack());
  document.querySelectorAll(".lay-btn").forEach(b => b.classList.toggle("on", b.dataset.base === name));
}

const streetViewUrl = (lat, lng) => `https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${lat},${lng}`;
function streetViewSrc(lat, lng){
  // Official Maps Embed API when a key is configured; otherwise Google's keyless Street View embed.
  return GOOGLE_KEY
    ? `https://www.google.com/maps/embed/v1/streetview?key=${encodeURIComponent(GOOGLE_KEY)}&location=${lat},${lng}&radius=150&fov=90`
    : `https://maps.google.com/maps?q=&layer=c&cbll=${lat},${lng}&cbp=11,0,0,0,0&output=svembed`;
}
/* Photo viewer: the whole photo fits; zoom with the wheel, pinch, double-click or the buttons, drag to look around. */
function zoomable(box, img, onSwipe){
  let z = 1, tx = 0, ty = 0, swipe = null;
  const pointers = new Map();
  let pinch = null, drag = null;
  const apply = () => {
    const w = box.clientWidth, h = box.clientHeight;
    tx = Math.min(0, Math.max(w - w * z, tx)); ty = Math.min(0, Math.max(h - h * z, ty));
    img.style.transform = z === 1 ? "" : `translate(${tx}px, ${ty}px) scale(${z})`;
    box.classList.toggle("zoomed", z > 1);
  };
  const zoomAt = (nz, cx, cy) => {
    nz = Math.min(5, Math.max(1, nz));
    tx = cx - (cx - tx) * (nz / z); ty = cy - (cy - ty) * (nz / z); z = nz; apply();
  };
  const rel = e => { const r = box.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  box.addEventListener("wheel", e => { e.preventDefault(); const [x, y] = rel(e); zoomAt(z * Math.exp(-e.deltaY * 0.0011), x, y); }, {passive: false});
  box.addEventListener("dblclick", e => { if (e.target.closest("button")) return; const [x, y] = rel(e); zoomAt(z > 1 ? 1 : 2.5, x, y); });
  box.addEventListener("pointerdown", e => {
    if (e.target.closest("button")) return;
    pointers.set(e.pointerId, rel(e)); box.setPointerCapture(e.pointerId);
    if (pointers.size === 2){ const [a, b] = [...pointers.values()]; pinch = {d: Math.hypot(a[0] - b[0], a[1] - b[1]), z}; drag = null; }
    else if (z > 1) drag = {x: rel(e)[0] - tx, y: rel(e)[1] - ty};
    else swipe = rel(e)[0];
  });
  box.addEventListener("pointermove", e => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, rel(e));
    if (pinch && pointers.size === 2){
      const [a, b] = [...pointers.values()];
      zoomAt(pinch.z * Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
    } else if (drag){ const [x, y] = rel(e); tx = x - drag.x; ty = y - drag.y; apply(); }
  });
  const up = e => {
    if (swipe != null && z === 1 && onSwipe){ const dx = rel(e)[0] - swipe; if (Math.abs(dx) > 50) onSwipe(dx < 0 ? 1 : -1); }
    swipe = null;
    pointers.delete(e.pointerId); if (pointers.size < 2) pinch = null; if (!pointers.size) drag = null; };
  box.addEventListener("pointerup", up); box.addEventListener("pointercancel", up);
  box.querySelector(".zoom-ctl").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    const cx = box.clientWidth / 2, cy = box.clientHeight / 2;
    if (b.dataset.z === "in") zoomAt(z * 1.5, cx, cy);
    else if (b.dataset.z === "out") zoomAt(z / 1.5, cx, cy);
    else { z = 1; tx = ty = 0; apply(); }
  });
  return {reset(){ z = 1; tx = ty = 0; apply(); }};
}

/* Street View inside a pane, with a loading animation until Google's viewer has loaded. */
function svInto(pane, lat, lng, note){
  pane.innerHTML = "";
  const wait = loader(pane, "Loading 360° view…", true);
  const f = document.createElement("iframe");
  f.className = "sv-frame"; f.title = "Street View 360°"; f.allowFullscreen = true;
  f.onload = () => setTimeout(() => wait.remove(), 700);
  setTimeout(() => wait.remove(), 15000);
  f.src = streetViewSrc(lat, lng);
  pane.appendChild(f);
  if (note){ const p = document.createElement("p"); p.className = "sv-note"; p.textContent = note; pane.appendChild(p); }
}
function streetView(lat, lng, title){
  const dlg = $("detail");
  dlg.innerHTML = `<button class="x-close" type="button" aria-label="Close">${X_ICON}</button>
    <div class="lst-grid">
      <div class="media"><div class="pane" id="svPane"></div></div>
      <div class="lst-side"><h2>${esc(title || "Street View")}</h2>
        <p class="muted">Drag to look around, click the arrows to walk. If Google has no photos exactly here, it shows the nearest street.</p>
        <p><a class="btn" href="${streetViewUrl(lat, lng)}" target="_blank" rel="noopener">Open in Google Maps</a></p></div>
    </div>`;
  dlg.querySelector(".x-close").onclick = () => dlg.close();
  svInto($("svPane"), lat, lng);
  if (!dlg.open) dlg.showModal();
}
function satelliteAt(lat, lng){ setBase("satellite"); map.setView([lat, lng], 18); }

function viewButtons(lat, lng, title){
  const box = document.createElement("div");
  box.className = "pop";
  box.innerHTML = `<b>${esc(title)}</b><div class="pop-acts">
    <button type="button" class="btn sm main" data-a="sv">Street View 360°</button>
    <button type="button" class="btn sm" data-a="sat">Satellite view</button></div>`;
  box.querySelector('[data-a="sv"]').onclick = () => streetView(lat, lng, title);
  box.querySelector('[data-a="sat"]').onclick = () => { map.closePopup(); satelliteAt(lat, lng); };
  return box;
}

function initMap(){
  map = L.map("map", {zoomControl: false, preferCanvas: true, maxZoom: 20, zoomSnap: .25, zoomDelta: .5,
    wheelPxPerZoomLevel: 140, wheelDebounceTime: 60}).setView([P.lat, P.lng], 15);
  L.control.zoom({position: "topright"}).addTo(map);
  setBase("map");
  dots = L.layerGroup();
  stationLayer = L.layerGroup().addTo(map);
  ring = L.circle([P.lat, P.lng], {radius: 2000, color: "#EE5A24", weight: 1.5, dashArray: "5 6", fill: false, interactive: false}).addTo(map);
  pin = L.marker([P.lat, P.lng], {
    icon: L.divIcon({className: "pin", iconSize: [30, 42], iconAnchor: [15, 42],
      html: `<svg viewBox="0 0 30 42"><path d="M15 41C15 41 1 25 1 15a14 14 0 0 1 28 0c0 10-14 26-14 26z" fill="#EE5A24" stroke="#fff" stroke-width="2"/><path d="M9.5 16.2L15 11.6l5.5 4.6v5.3h-3.6v-3.3h-3.8v3.3H9.5z" fill="#fff"/></svg>`}),
    draggable: true, zIndexOffset: 2000, keyboard: false
  }).addTo(map);
  pills = L.layerGroup().addTo(map);
  poiLayer = L.layerGroup().addTo(map);
  // The pin moves only by dragging it, or by pressing and holding a spot on the map.
  // Clicks and double-clicks just pan and zoom, as on any map.
  const pinPopup = (lat, lng, title) => L.popup({offset: [0, -36]}).setLatLng([lat, lng]).setContent(viewButtons(lat, lng, title)).openOn(map);
  let popupAfterRelease = null;
  const placePin = (lat, lng, later) => {
    map.closePopup(); movePin(lat, lng);
    if (later) popupAfterRelease = [lat, lng]; else pinPopup(lat, lng, "Around your new pin");
  };
  document.addEventListener("mouseup", () => {
    if (!popupAfterRelease) return;
    const [a, o] = popupAfterRelease; popupAfterRelease = null;
    setTimeout(() => pinPopup(a, o, "Around your new pin"), 30);
  });
  pin.on("dragstart", () => map.closePopup());
  pin.on("dragend", () => { const ll = pin.getLatLng(); placePin(ll.lat, ll.lng); });
  pin.on("click", () => { const ll = pin.getLatLng(); pinPopup(ll.lat, ll.lng, "Around your pin"); });
  let hold = null; const holdSvg = L.svg();
  const cancelHold = () => { if (hold){ clearTimeout(hold.t); hold.ring?.remove(); hold = null; } };
  map.on("mousedown", e => {
    if (e.originalEvent.button !== 0) return;
    cancelHold();
    const ring = L.circleMarker(e.latlng, {radius: 6, color: "#EE5A24", weight: 2, fillOpacity: .15, interactive: false, className: "hold-ring", renderer: holdSvg}).addTo(map);
    hold = {pt: e.containerPoint, ring, t: setTimeout(() => { const ll = e.latlng; cancelHold(); placePin(ll.lat, ll.lng, true); }, 650)};
  });
  map.on("mousemove", e => { if (hold && hold.pt.distanceTo(e.containerPoint) > 6) cancelHold(); });
  map.on("mouseup dragstart zoomstart movestart", cancelHold);
  // Touch screens: Leaflet turns a long press into "contextmenu".
  map.on("contextmenu", e => { cancelHold(); if (L.Browser.touch) placePin(e.latlng.lat, e.latlng.lng); });
  // Every other stay as a dot: only fetched when that layer is switched on.
  let dotsLoaded = false;
  dots.on("add", () => {
    if (dotsLoaded) return; dotsLoaded = true;
    api("/api/points").then(pts => {
      for (const [a, o] of pts) L.circleMarker([a, o], {radius: 1.6, stroke: false, fillColor: "#8a857d", fillOpacity: .7, interactive: false}).addTo(dots);
    }).catch(() => { dotsLoaded = false; });
  });

  // Layers panel: base maps + things to show
  $("layers").addEventListener("click", e => {
    const b = e.target.closest(".lay-btn"); if (b) setBase(b.dataset.base);
  });
  const toggles = {fStations: stationLayer, fPlaces: poiLayer, fStays: dots, fRing: ring};
  for (const [id, layer] of Object.entries(toggles))
    $(id).addEventListener("change", e => e.target.checked ? layer.addTo(map) : map.removeLayer(layer));
  $("layToggle").onclick = () => { const open = $("layPanel").hidden; $("layPanel").hidden = !open; $("layToggle").setAttribute("aria-expanded", String(open)); };
  $("layClose").onclick = () => { $("layPanel").hidden = true; $("layToggle").setAttribute("aria-expanded", "false"); };
  $("nearToggle").onclick = () => { $("near").hidden = !$("near").hidden; $("nearToggle").classList.toggle("on", !$("near").hidden); };
  $("layToggle").addEventListener("click", () => { if (!$("layPanel").hidden){ $("near").hidden = true; $("nearToggle").classList.remove("on"); } });
}

function renderStations(list){
  stationLayer.clearLayers();
  for (const s of list) L.marker([s.lat, s.lng], {
    icon: L.divIcon({className: "st-wrap", iconSize: [22, 22], iconAnchor: [11, 11], html: `<span class="st st-${s.type.toLowerCase()}">${s.type === "Ferry" ? "F" : s.type === "Tram" ? "T" : "M"}</span>`})
  }).bindTooltip(`${esc(s.name)} · ${esc(s.type)}`).addTo(stationLayer);
}

function showResults(){
  app.dataset.view = "results";
  window.scrollTo({top: 0});
  if (!map) initMap(); else map.invalidateSize();
  return search();
}
$("newSearch").onclick = () => {
  app.dataset.view = "chat";
  history.pushState(null, "", "/");
  intake.messages = []; intake.known = {}; refine.messages = []; P = null;
  save();
  $("examples").hidden = false; $("dock").hidden = true; $("fab").setAttribute("aria-expanded", "false");
  greet(); $("msg").focus();
};

let dropMarker = null;
function pinDrop(lat, lng){
  if (reduceMotion || !window.lottie) return;
  if (dropMarker) map.removeLayer(dropMarker);
  dropMarker = L.marker([lat, lng], {interactive: false, zIndexOffset: 3000,
    icon: L.divIcon({className: "drop-wrap", iconSize: [90, 90], iconAnchor: [45, 72], html: '<span class="drop-anim"></span>'})}).addTo(map);
  const el = dropMarker.getElement().querySelector(".drop-anim");
  pin.setOpacity(0);
  play(el, "pin", {loop: false, once: true, speed: 1.3}).then(a => {
    const done = () => { if (dropMarker){ map.removeLayer(dropMarker); dropMarker = null; } pin.setOpacity(1); };
    if (a) a.addEventListener("complete", done); else done();
    setTimeout(done, 1600);
  });
}
async function movePin(lat, lng){
  P.lat = lat; P.lng = lng; P.place = "your pin";
  pinDrop(lat, lng);
  await search();
  if (results.area?.district) { P.place = "your pin in " + results.area.district; renderHeader(); syncChips(); }
}

/* ---------- option chips ---------- */
const BUDGETS = [1500, 2500, 4000, 6000, 10000, 20000];
const NIGHTS = [[7, "1 week"], [14, "2 weeks"], [30, "1 month"], [60, "2 months"], [90, "3 months"], [180, "6 months"]];
function fillSelect(sel, items, val, custom){
  sel.innerHTML = "";
  if (!items.some(([v]) => +v === +val)) items = [[val, custom(val)], ...items];
  for (const [v, l] of items){ const o = new Option(l, v); o.selected = +v === +val; sel.add(o); }
}
function syncChips(){
  fillSelect($("budget"), BUDGETS.map(v => [v, fmt(v) + " / night"]), P.budget, v => fmt(v) + " / night");
  fillSelect($("nights"), NIGHTS, P.nights, v => v + " nights");
  fillSelect($("guests"), [1,2,3,4,5,6].map(v => [v, v + (v === 1 ? " guest" : " guests")]), P.guests, v => v + " guests");
  fillSelect($("maxkm"), [[1,"1 km"],[2,"2 km"],[4,"4 km"],[8,"8 km"],[15,"15 km"]], P.max_km || 8, v => v + " km");
  $("room").value = P.room;
  $("rated").checked = !!P.min_rating;
  $("placeLbl").textContent = P.place;
  $("rateChip").classList.toggle("on", !!P.min_rating);
}
["budget", "nights", "guests"].forEach(id => $(id).addEventListener("change", e => { P[id] = +e.target.value; search(); }));
$("maxkm").addEventListener("change", e => { P.max_km = +e.target.value; search(); });
$("room").addEventListener("change", e => { P.room = e.target.value; search(); });
$("rated").addEventListener("change", e => { P.min_rating = e.target.checked ? 4.7 : null; search(); });

/* ---------- search ---------- */
let seq = 0;
async function search(){
  const my = ++seq;
  syncChips();
  pin.setLatLng([P.lat, P.lng]); ring.setLatLng([P.lat, P.lng]); ring.setRadius(Math.min(2000, (P.max_km || 8) * 1000));
  $("resTitle").textContent = "Finding stays…";
  skeletonResults();
  try {
    const r = await api("/api/search", {lat: P.lat, lng: P.lng, budget: P.budget, guests: P.guests, nights: P.nights,
      room: P.room, min_rating: P.min_rating, max_km: P.max_km || 8, limit: 12});
    if (my !== seq) return;
    results = r.results; results.area = r.area; results.matching = r.matching;
    // Keep the address bar on the current shortlist, so the link can be shared at any time.
    const path = "/s/" + encodeP(P);
    if (location.pathname !== path) history.replaceState(null, "", path);
    hot = -1;
    renderHeader(); renderPicks(); renderCards(); renderPills(); renderArea(r.area);
    loadNearby(P.lat, P.lng);
    results.slice(0, TOP).forEach(prefetch);  // so the top picks open instantly
  } catch {
    $("resTitle").textContent = "Couldn't reach the Nestify server. Is it running?";
  }
}

/* Placeholder cards with a sliding shimmer, shaped like the real ones. */
function skeletonResults(){
  const line = w => `<i class="sk" style="width:${w}%"></i>`;
  $("picks").innerHTML = Array.from({length: TOP}, () => `<article class="pick sk-card"><div class="ph sk"></div>
    <div class="cb">${line(70)}${line(90)}${line(80)}${line(55)}${line(40)}</div></article>`).join("");
  $("cards").innerHTML = Array.from({length: 6}, () => `<article class="card sk-card"><div class="ph sk"></div>
    <div class="cb">${line(80)}${line(60)}${line(45)}</div></article>`).join("");
  $("moreTitle").hidden = false;
}
function renderHeader(){
  $("resTitle").textContent = results.length ? `Best stays near ${P.place}` : `Nothing fits near ${P.place}`;
  $("resSub").textContent = results.length
    ? `${results.matching.toLocaleString("en-US")} places fit within ${P.max_km || 8} km. These are the ${results.length} we'd look at first.`
    : "Try a higher budget, a longer stay, “Any place”, or ask the chat to look further away.";
}

/* Photos load straight from an image CDN (sharp, resized, cached worldwide); our server is the fallback. */
const CDN = (p, w) => `https://wsrv.nl/?url=a0.muscache.com/pictures/${p}&w=${w}&output=webp&q=82`;
const srcset = (p, widths) => widths.map(w => `${CDN(p, w)} ${w}w`).join(", ");
window.imgFallback = img => {
  const fb = img.dataset.fb;
  img.removeAttribute("srcset");
  if (fb && !img.dataset.tried){ img.dataset.tried = 1; img.src = fb; } else { img.parentNode?.classList.add("ok"); img.remove(); }
};
const photo = (x, big) => x.photo_path
  ? `<img src="${esc(CDN(x.photo_path, 720))}" srcset="${esc(srcset(x.photo_path, [480, 720, 1080]))}" sizes="${big ? "320px" : "280px"}" alt="" loading="${big ? "eager" : "lazy"}" decoding="async" data-fb="${esc(big ? x.photo_large : x.photo)}" onload="this.parentNode.classList.add('ok')" onerror="imgFallback(this)">`
  : x.photo ? `<img src="${esc(big ? x.photo_large : x.photo)}" alt="" loading="lazy" onload="this.parentNode.classList.add('ok')" onerror="this.parentNode.classList.add('ok');this.remove()">` : "";
const stars = x => `<span class="star">★ ${x.rating?.toFixed(2) ?? "–"} <small>(${x.reviews})</small></span>`;
const kind = x => `${esc(x.room)}${x.bedrooms ? " · " + x.bedrooms + (x.bedrooms > 1 ? " bedrooms" : " bedroom") : ""}`;
const station = x => x.station ? `<div class="nm">${x.station.type === "Ferry" ? "Ferry pier" : esc(x.station.type)} · ${esc(x.station.name)} · ${x.station.distance_m} m</div>` : "";

function pitch(x){
  const bits = [];
  bits.push(x.distance_m < 2500 ? `<b>${x.walk_min} min walk</b> to ${esc(P.place)}` : `<b>${dist(x.distance_m)}</b> from ${esc(P.place)}`);
  const booked = Math.round(x.parts.booking * 100);
  if (booked >= 70) bits.push(`booked more than ${booked}% of Istanbul stays`);
  if (x.parts.price_fit > 0.15) bits.push(`${fmt(P.budget - x.price)} under your budget`);
  if (x.superhost) bits.push("Superhost");
  return bits.join(", ") + ".";
}

function renderPicks(){
  const top = results.slice(0, TOP);
  $("picks").innerHTML = top.length ? top.map((x, k) => `
    <article class="pick" data-k="${k}" tabindex="0">
      <div class="ph${x.photo_path || x.photo ? "" : " ok"}">${photo(x, true)}<span class="rank">${x.rank}</span><span class="match">Match ${x.match}</span><span class="badge">${k === 0 ? "Best match" : "Highly suggested"}</span></div>
      <div class="cb">
        <div class="l1"><span>${kind(x)}</span>${stars(x)}</div>
        <div class="nm">${esc(x.name)} · ${esc(x.neighbourhood)}</div>
        <p class="pitch">${pitch(x)}</p>
        ${station(x)}
        <div class="pr"><b>${fmt(x.price)}</b> <span>night · ${fmt(x.total)} for ${P.nights} nights</span></div>
      </div>
    </article>`).join("") : `<div class="empty">No places fit all your options here yet.</div>`;
}

function renderCards(){
  const rest = results.slice(TOP);
  $("moreTitle").hidden = !rest.length;
  $("cards").innerHTML = rest.map((x, j) => {
    const k = j + TOP;
    const d = x.distance_m < 2500 ? `<em>${dist(x.distance_m)}</em> · ${x.walk_min} min walk` : `<em>${dist(x.distance_m)}</em> from your pin`;
    return `<article class="card" data-k="${k}" tabindex="0">
      <div class="ph${x.photo_path || x.photo ? "" : " ok"}">${photo(x)}<span class="rank">${x.rank}</span><span class="match">Match ${x.match}</span><span class="tag">${esc(x.neighbourhood)}</span></div>
      <div class="cb">
        <div class="l1"><span>${kind(x)}</span>${stars(x)}</div>
        <div class="nm">${esc(x.name)}</div>
        ${station(x)}
        <div class="dist">${d}</div>
        <div class="pr"><b>${fmt(x.price)}</b> <span>night · ${fmt(x.total)} total</span></div>
        <div class="why">${x.why.map(w => `<span>${esc(w)}</span>`).join("")}</div>
      </div></article>`;
  }).join("");
}

for (const id of ["picks", "cards"]){
  const box = $(id);
  box.addEventListener("mouseover", e => { const c = e.target.closest("[data-k]"); setHot(c ? +c.dataset.k : -1); });
  box.addEventListener("mouseleave", () => setHot(-1));
  box.addEventListener("click", e => { const c = e.target.closest("[data-k]"); if (c) openDetail(+c.dataset.k); });
  box.addEventListener("keydown", e => { if (e.key === "Enter"){ const c = e.target.closest("[data-k]"); if (c) openDetail(+c.dataset.k); }});
}

let pillMarkers = [], framed = false;
function renderPills(){
  pills.clearLayers();
  // Plain pins; hovering one (or its card) shows a small preview with the price.
  pillMarkers = results.map((x, k) => L.marker([x.lat, x.lng], {
    icon: L.divIcon({className: "lpin-wrap", iconSize: [22, 30], iconAnchor: [11, 29],
      html: `<svg class="lpin${k < TOP ? " top" : ""}" viewBox="0 0 22 30"><path d="M11 29S1 18 1 11a10 10 0 0 1 20 0c0 7-10 18-10 18z"/><circle cx="11" cy="11" r="3.6" fill="#fff"/></svg>`}),
    zIndexOffset: k < TOP ? 500 : 0, riseOnHover: true
  }).bindTooltip(() => previewHTML(x), {direction: "top", offset: [0, -30], className: "lprev", opacity: 1})
    .on("click", () => openDetail(k)).on("mouseover", () => setHot(k)).on("mouseout", () => setHot(-1)).addTo(pills));
  // Frame your pin and the top picks; glide there instead of jumping.
  const pts = [[P.lat, P.lng], ...results.slice(0, TOP).map(x => [x.lat, x.lng])];
  const bounds = L.latLngBounds(pts);
  const opts = {padding: [80, 80], maxZoom: 15};
  if (!framed){ framed = true; results.length ? map.fitBounds(bounds, opts) : map.setView([P.lat, P.lng], 15); return; }
  if (map.getBounds().pad(-0.08).contains(bounds)) return;   // already in view: don't move
  if (results.length) map.flyToBounds(bounds, {...opts, duration: .9, easeLinearity: .2});
  else map.flyTo([P.lat, P.lng], 15, {duration: .9});
}
function setHot(k){
  if (k === hot) return;
  hot = k;
  if (k >= 0) prefetch(results[k]);
  document.querySelectorAll("[data-k]").forEach(c => c.classList.toggle("hot", +c.dataset.k === k));
  pillMarkers.forEach((m, i) => {
    m.getElement()?.querySelector(".lpin")?.classList.toggle("hot", i === k);
    m.setZIndexOffset(i === k ? 1500 : i < TOP ? 500 : 0);
    if (i === k) m.openTooltip(); else m.closeTooltip();
  });
}
function previewHTML(x){
  const img = x.photo_path ? `<img src="${esc(CDN(x.photo_path, 480))}" alt="">` : x.photo ? `<img src="${esc(x.photo)}" alt="">` : "";
  return `<div class="pv">${img ? `<div class="pv-ph">${img}</div>` : ""}<div class="pv-b">
    <div class="pv-l1"><b>${fmt(x.price)}</b><span>night</span>${x.rating != null ? `<em>★ ${x.rating.toFixed(2)}</em>` : ""}</div>
    ${x.price ? `<div class="pv-pkr">≈ ${fmtPKR(x.price)} / night</div>` : ""}
    <div class="pv-nm">${esc(x.name)}</div><div class="pv-sub">${esc(x.room)} · ${dist(x.distance_m)} away</div></div></div>`;
}

function renderArea(a){
  // A small card: three numbers, the two closest stops, and what's nearby as chips.
  $("near").innerHTML = `<div class="nr-head"><b>Around your pin${a.district ? ` <span>· ${esc(a.district)}</span>` : ""}</b>
      <button type="button" class="nr-x" aria-label="Hide area info">${X_ICON}</button></div>
    <div class="nr-stats"><span><b>${a.stays_within_2km.toLocaleString("en-US")}</b> stays ≤ 2 km</span>
      <span><b>${a.median_price_2km ? fmtK(a.median_price_2km) : "–"}</b> median</span>
      <span><b>${results.length ? dist(results[0].distance_m) : "–"}</b> to #1</span></div>
    ${a.stations.length ? `<div class="nr-st">${a.stations.slice(0, 2).map(s => `<span>${esc(s.name)} <i>${esc(s.type)} · ${dist(s.distance_m)}</i></span>`).join("")}</div>` : ""}
    <div class="nr-cats" id="cats"></div>`;
  $("near").querySelector(".nr-x").onclick = () => { $("near").hidden = true; $("nearToggle").classList.remove("on"); };
  renderStations(a.stations_map || []);
}
let nearSeq = 0;
async function loadNearby(lat, lng){
  const my = ++nearSeq;
  poiLayer.clearLayers();
  try {
    const r = await api(`/api/nearby?lat=${lat}&lng=${lng}`);
    if (my !== nearSeq || !$("cats")) return;
    if (!r.ok){ $("cats").remove(); return; }
    $("cats").innerHTML = r.categories.filter(c => c.count).map(c => `<span title="${c.nearest[0] ? esc(c.nearest[0].name) + " · " + dist(c.nearest[0].distance_m) : ""}"><b>${c.count}</b> ${esc(c.name.split(/ & |,/)[0].toLowerCase())}</span>`).join("");
    for (const c of r.categories) for (const p of c.nearest)
      L.circleMarker([p.lat, p.lng], {radius: 4, color: "#fff", weight: 1.5, fillColor: "#6B6966", fillOpacity: 1}).bindTooltip(`${esc(p.name)} · ${esc(c.name)}`).addTo(poiLayer);
  } catch { if ($("cats")) $("cats").remove(); }
}

/* ---------- listing popup: everything about the place ---------- */
const X_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
const ICON = {
  guests: '<path d="M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-3.9 3.1-7 7-7s7 3.1 7 7M17 3.5a4 4 0 0 1 0 7.5M22 21c0-3-1.8-5.6-4.5-6.6"/>',
  bed: '<path d="M3 18V7M3 13h18v5M21 18v-3a3 3 0 0 0-3-3h-7v6M7 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4z"/>',
  door: '<path d="M5 21V4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v17M3 21h18M15 12h.01"/>',
  bath: '<path d="M4 12h16v3a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5zM6 12V5a2 2 0 0 1 4 0M7 20l-1 2M17 20l1 2"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  train: '<rect x="5" y="3" width="14" height="14" rx="3"/><path d="M5 11h14M9 21l-2-4M15 21l2-4M9 14h.01M15 14h.01"/>',
  pin: '<path d="M12 21s7-6.1 7-11.5A7 7 0 0 0 5 9.5C5 14.9 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
};
const ic = name => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICON[name]}</svg>`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const starRow = v => { const f = Math.round((v || 0) * 2) / 2; return "★".repeat(Math.floor(f)) + (f % 1 ? "⯪" : "") + "☆".repeat(5 - Math.ceil(f)); };

async function openDetail(k){
  const x = results[k]; if (!x) return;
  setHot(k); map.panTo([x.lat, x.lng]);
  openListing(x);
}
const NIGHTS_DEFAULT = 30;
const stayNights = () => (P && P.nights) || NIGHTS_DEFAULT;

// Listing details are fetched once and kept; the top picks are fetched ahead of time.
const detailCache = new Map();
function getDetail(id){
  if (!detailCache.has(id)) detailCache.set(id, api(`/api/listing/${encodeURIComponent(id)}`).catch(e => { detailCache.delete(id); throw e; }));
  return detailCache.get(id);
}
const prefetch = x => {
  if (!x) return;
  getDetail(x.id).then(d => {
    // A listing without a cover photo in the dataset gets the first photo from its gallery.
    if (x.photo_path || !d.photo_paths || !d.photo_paths.length) return;
    x.photo_path = d.photo_paths[0];
    const k = results.indexOf(x);
    const ph = k >= 0 && document.querySelector(`[data-k="${k}"] .ph`);
    if (ph && !ph.querySelector("img")) ph.insertAdjacentHTML("afterbegin", photo(x, k < TOP));
  }).catch(() => {});
};

/* A small "loading" block with Nesto's search animation. */
function loader(box, text, dark){
  const el = document.createElement("div");
  el.className = "loading" + (dark ? " dark" : "");
  el.innerHTML = `<span class="ld-anim"></span><b>${esc(text)}</b>`;
  box.appendChild(el);
  play(el.querySelector(".ld-anim"), "search", {speed: 1.4});
  return el;
}

const GAL_SIZES = "(min-width: 900px) 64vw, 100vw";
function galImg(path, fallback){
  return path ? {src: CDN(path, 1600), srcset: srcset(path, [960, 1600, 2400]), fb: fallback} : {src: fallback, srcset: "", fb: ""};
}

async function openListing(x){
  const dlg = $("detail");
  const cover = galImg(x.photo_path, x.photo_large);
  dlg.innerHTML = `<button class="x-close" type="button" aria-label="Close">${X_ICON}</button>
    <div class="lst-grid">
      <div class="media"><div class="pane"><div class="gal-main">${cover.src ? `<img src="${esc(cover.src)}" srcset="${esc(cover.srcset)}" sizes="${GAL_SIZES}" alt="">` : ""}</div></div></div>
      <div class="lst-side"><h2>${esc(x.name)}</h2><div id="lstWait"></div></div>
    </div>`;
  dlg.querySelector(".x-close").onclick = () => dlg.close();
  loader($("lstWait"), "Loading the details…");
  if (!dlg.open) dlg.showModal();
  let d;
  try { d = await getDetail(x.id); }
  catch { if ($("lstWait")) $("lstWait").innerHTML = '<p class="muted">Couldn\'t load the full details right now.</p>'; return; }
  if (!dlg.open) return;
  renderListing(dlg, x, d);
}

function renderListing(dlg, x, d){
  const paths = d.photo_paths && d.photo_paths.length ? d.photo_paths : null;
  const proxied = d.photos.length ? d.photos : (x.photo_large ? [x.photo_large] : []);
  const photos = paths ? paths.map((p, i) => galImg(p, proxied[i])) : proxied.map(u => galImg(null, u));
  const thumbs = paths ? paths.map(p => CDN(p, 240)) : (d.thumbs.length ? d.thumbs : proxied);
  const sub = [["Cleanliness", d.cleanliness], ["Accuracy", d.accuracy], ["Check-in", d.checkin], ["Communication", d.communication], ["Location", d.location], ["Value", d.value]].filter(([, v]) => v != null);
  const amen = d.amenities || [];
  const facts = [
    [ic("guests"), plural(d.accommodates, "guest")],
    d.bedrooms != null ? [ic("door"), plural(Math.round(d.bedrooms), "bedroom")] : null,
    d.beds != null ? [ic("bed"), plural(Math.round(d.beds), "bed")] : null,
    d.bathrooms_text ? [ic("bath"), esc(d.bathrooms_text)] : null,
  ].filter(Boolean);
  const years = d.first_review ? new Date().getFullYear() - +d.first_review.slice(0, 4) : null;
  const nights = stayNights();
  const nightsOk = d.minimum_nights <= nights;
  const total = x.total ?? (x.price ? x.price * nights : null);
  if (x.distance_m == null && P && P.lat != null && x.lat != null) x.distance_m = Math.round(haversine(P.lat, P.lng, x.lat, x.lng));

  dlg.innerHTML = `<button class="x-close" type="button" aria-label="Close">${X_ICON}</button>
   <div class="lst-grid">
    <div class="media">
      <div class="tabs" role="tablist">
        <button class="on" data-tab="photos" role="tab">Photos <small>${photos.length}</small></button>
        <button data-tab="sv" role="tab">Street View 360°</button>
        <button data-tab="sat" role="tab">Satellite</button>
      </div>
      <div class="pane" data-pane="photos">
        <div class="gal-main" id="galMain"><img id="galImg" alt="" sizes="${GAL_SIZES}"><button class="gal-nav prev" aria-label="Previous photo">‹</button><button class="gal-nav next" aria-label="Next photo">›</button><span class="gal-count" id="galCount"></span>
          <div class="zoom-ctl"><button type="button" data-z="out" aria-label="Zoom out">−</button><button type="button" data-z="in" aria-label="Zoom in">+</button><button type="button" data-z="fit" aria-label="Fit photo">Fit</button></div></div>
        <div class="gal-thumbs" id="galThumbs">${thumbs.map((t, i) => `<button data-i="${i}" aria-label="Photo ${i + 1}"><img src="${esc(t)}" alt="" loading="lazy" decoding="async" onload="this.parentNode.classList.add('ok')" onerror="this.style.visibility='hidden'"></button>`).join("")}</div>
      </div>
      <div class="pane" data-pane="sv" hidden></div>
      <div class="pane" data-pane="sat" hidden><div class="sat-map" id="satMap"></div></div>
    </div>
    <div class="lst-side">
      <div class="lst-main">
        <h2>${esc(d.name)}</h2>
        <p class="muted">${esc(d.property_type)} in ${esc(d.neighbourhood)}</p>
        <div class="facts">${facts.map(([i, t]) => `<span>${i}${t}</span>`).join("")}</div>
        <div class="rating-row">
          ${d.rating != null ? `<span class="big-star">★ ${d.rating.toFixed(2)}</span><span class="stars" aria-hidden="true">${starRow(d.rating)}</span><span class="muted">${plural(d.number_of_reviews, "review")}${years ? ` · on Airbnb for ${plural(years, "year")}` : ""}</span>` : `<span class="muted">No ratings yet</span>`}
          ${d.host_is_superhost ? `<span class="badge-sh">Superhost</span>` : ""}
        </div>
        <aside class="price-card">
          <div class="pc-price"><b>${fmt(x.price)}</b> <span>night</span></div>
          ${x.price ? `<div class="pc-pkr">≈ ${fmtPKR(x.price)} a night${total ? ` · ${fmtPKR(total)} total` : ""}</div>` : ""}
          <div class="pc-row"><span>${fmt(x.price)} × ${nights} nights</span><b>${fmt(total)}</b></div>
          <div class="pc-row"><span>${ic("moon")}Minimum stay</span><b class="${nightsOk ? "" : "warn"}">${plural(d.minimum_nights, "night")}</b></div>
          ${x.distance_m != null && P ? `<div class="pc-row"><span>${ic("pin")}From ${esc(P.place)}</span><b>${dist(x.distance_m)}</b></div>` : ""}
          ${x.station ? `<div class="pc-row"><span>${ic("train")}${esc(x.station.name)} ${esc(x.station.type.toLowerCase())}</span><b>${x.station.distance_m} m</b></div>` : ""}
          ${P && P.budget && x.price <= P.budget ? `<p class="fit">✓ Within your ${fmt(P.budget)} budget</p>` : ""}
          <a class="btn main wide" href="${esc(d.listing_url || x.url)}" target="_blank" rel="noopener">View on Airbnb</a>
          <p class="muted small">Prices from Sep 2026. Check current price and dates on Airbnb.</p>
        </aside>
        ${sub.length ? `<div class="subs">${sub.map(([l, v]) => `<div><span>${l}</span><i><b style="width:${(v / 5) * 100}%"></b></i><em>${v.toFixed(1)}</em></div>`).join("")}</div>` : ""}
        ${d.host_name ? `<div class="host">${d.host_picture ? `<img src="${esc(d.host_picture)}" alt="">` : `<span class="host-i">${esc(d.host_name[0])}</span>`}
          <div><b>Hosted by ${esc(d.host_name)}</b><span class="muted">${d.host_is_superhost ? "Superhost · " : ""}${d.host_listings ? plural(d.host_listings, "listing") : ""}</span></div></div>` : ""}
        ${d.description ? `<div class="desc clamp" id="desc">${esc(d.description).replace(/\n/g, "<br>")}</div><button class="link" id="descMore" type="button">Show more</button>` : ""}
        ${amen.length ? `<h3>What this place offers</h3><ul class="amen" id="amen">${amen.slice(0, 12).map(a => `<li>${esc(a)}</li>`).join("")}</ul>
          ${amen.length > 12 ? `<button class="link" id="amenMore" type="button">Show all ${amen.length} amenities</button>` : ""}` : ""}
        ${d.neighborhood_overview ? `<h3>The neighbourhood</h3><p class="desc">${esc(d.neighborhood_overview).replace(/\n/g, "<br>")}</p>` : ""}
      </div>
    </div>
   </div>`;

  dlg.querySelector(".x-close").onclick = () => dlg.close();
  // gallery: the whole photo always fits; a spinner shows while a photo is on its way
  let i = 0, galWait = null;
  const img = $("galImg");
  img.onload = () => { img.classList.add("in"); if (galWait){ galWait.remove(); galWait = null; } };
  img.onerror = () => {
    const ph = photos[i];
    if (ph && ph.fb && !img.dataset.tried){ img.dataset.tried = 1; img.removeAttribute("srcset"); img.src = ph.fb; }
    else if (galWait){ galWait.remove(); galWait = null; }
  };
  const zoom = zoomable($("galMain"), img, d => show(i + d));
  const show = n => {
    if (!photos.length) return;
    i = (n + photos.length) % photos.length;
    zoom.reset();
    const ph = photos[i];
    img.classList.remove("in"); delete img.dataset.tried;
    if (!galWait) galWait = loader($("galMain"), "Loading photo…", true);
    if (ph.srcset) img.srcset = ph.srcset; else img.removeAttribute("srcset");
    img.src = ph.src;
    if (img.complete && img.naturalWidth) img.onload();
    $("galCount").textContent = `${i + 1} / ${photos.length}`;
    $("galThumbs").querySelectorAll("button").forEach((b, j) => b.classList.toggle("on", j === i));
    $("galThumbs").children[i]?.scrollIntoView({block: "nearest", inline: "center", behavior: "smooth"});
    const nx = photos[i + 1];
    if (nx){ const pre = new Image(); pre.sizes = GAL_SIZES; if (nx.srcset) pre.srcset = nx.srcset; pre.src = nx.src; }
  };
  show(0);
  dlg.querySelector(".prev").onclick = () => show(i - 1);
  dlg.querySelector(".next").onclick = () => show(i + 1);
  $("galThumbs").onclick = e => { const b = e.target.closest("button"); if (b) show(+b.dataset.i); };
  dlg.onkeydown = e => { if (e.key === "ArrowRight") show(i + 1); if (e.key === "ArrowLeft") show(i - 1); };
  // tabs: photos / 360° street view / satellite
  let satMap = null;
  dlg.querySelector(".tabs").onclick = e => {
    const b = e.target.closest("button"); if (!b) return;
    dlg.querySelectorAll(".tabs button").forEach(t => t.classList.toggle("on", t === b));
    dlg.querySelectorAll(".pane").forEach(p => p.hidden = p.dataset.pane !== b.dataset.tab);
    if (b.dataset.tab === "sv"){
      const pane = dlg.querySelector('[data-pane="sv"]');
      if (!pane.firstChild) svInto(pane, x.lat, x.lng, "Street View shows the street nearest this listing. Exact addresses are hidden until booking.");
    }
    if (b.dataset.tab === "sat" && !satMap){
      const pane = dlg.querySelector('[data-pane="sat"]');
      const wait = loader(pane, "Loading satellite view…", true);
      satMap = L.map("satMap", {zoomControl: true, attributionControl: true}).setView([x.lat, x.lng], 18);
      const layers = BASES.satellite.layers();
      layers.forEach(l => l.addTo(satMap));
      layers[0].once("load", () => wait.remove());
      setTimeout(() => wait.remove(), 12000);
      L.circle([x.lat, x.lng], {radius: 60, color: MAP_RED, weight: 2, fillOpacity: .12}).addTo(satMap);
    }
  };
  // description and amenities
  const more = $("descMore");
  if (more){
    if ($("desc").scrollHeight <= $("desc").clientHeight + 4) more.remove();
    else more.onclick = () => { $("desc").classList.toggle("clamp"); more.textContent = $("desc").classList.contains("clamp") ? "Show more" : "Show less"; };
  }
  const am = $("amenMore");
  if (am) am.onclick = () => { $("amen").innerHTML = amen.map(a => `<li>${esc(a)}</li>`).join(""); am.remove(); };
}
$("detail").addEventListener("click", e => { if (e.target === $("detail")) $("detail").close(); });
$("howBtn").onclick = () => $("howto").showModal();
$("howto").addEventListener("click", e => { if (e.target === $("howto")) $("howto").close(); });

/* ================= floating chat: change the search ================= */
const dock = $("dock"), thread2 = $("thread2");
function toggleDock(open){
  dock.hidden = !open;
  $("fab").setAttribute("aria-expanded", String(open));
  if (open){ $("fabDot").hidden = true; $("msg2").focus(); thread2.scrollTop = thread2.scrollHeight; }
}
$("fab").onclick = () => toggleDock(dock.hidden);
$("dockClose").onclick = () => toggleDock(false);
document.addEventListener("pointerdown", e => {
  if (dock.hidden || dock.contains(e.target) || $("fab").contains(e.target)) return;
  toggleDock(false);
});
document.addEventListener("keydown", e => { if (e.key === "Escape" && !dock.hidden) toggleDock(false); });
$("examples2").addEventListener("click", e => { const b = e.target.closest("button"); if (b){ $("msg2").value = b.textContent; $("composer2").requestSubmit(); }});

let busy2 = false;
$("composer2").addEventListener("submit", async e => {
  e.preventDefault();
  const text = $("msg2").value.trim();
  if (!text || busy2) return;
  busy2 = true; $("sendBtn2").disabled = true;
  $("msg2").value = ""; say(thread2, "u", text);
  refine.messages.push({role: "user", content: text});
  const t = typing(thread2);
  try {
    const r = await api("/api/chat", {messages: refine.messages.slice(-12), known: P, mode: "refine"});
    t.remove();
    refine.messages.push({role: "assistant", content: r.reply});
    $("prov2").textContent = PROVIDERS[r.provider] || r.provider;
    const k = r.params;
    const changed = ["lat", "lng", "budget", "guests", "nights", "room", "min_rating", "max_km"].some(f => (k[f] ?? null) !== (P[f] ?? null));
    P = {...P, ...k, max_km: k.max_km || P.max_km || 8};
    say(thread2, "a", r.reply);
    if (changed){
      await search();
      say(thread2, "sys", results.length ? `Updated: ${results.length} places, best match ${results[0].match}.` : "Nothing fits now. Try loosening something.");
    }
    save();
  } catch {
    t.remove(); say(thread2, "sys", "Couldn't reach the server. Try again in a moment.");
    refine.messages.pop();
  }
  busy2 = false; $("sendBtn2").disabled = false; $("msg2").focus();
});

/* ================= header search: instant suggestions while typing ================= */
const hs = $("hsInput"), panel = $("hsPanel"), hsClear = $("hsClear");
let hsItems = [], hsActive = -1, hsSeq = 0, hsTimer = 0, PLACES = [], hsRemote = null;
const KIND_ICON = {place: ICON.pin, station: ICON.train, host: ICON.guests, recent: '<path d="M12 7v5l3 2"/><circle cx="12" cy="12" r="9"/>'};
api("/api/places-index").then(list => { PLACES = list; if (document.activeElement === hs) hsRender(); }).catch(() => {});

const foldTr = t => t.toLowerCase().replace(/ı/g, "i").replace(/ş/g, "s").replace(/ğ/g, "g").replace(/ü/g, "u").replace(/ö/g, "o").replace(/ç/g, "c").replace(/i̇/g, "i");
function mark(text, q){
  // Bold the part of the name that matches what was typed (Turkish letters fold to plain ones).
  const f = foldTr(text), i = q ? f.indexOf(foldTr(q)) : -1;
  if (i < 0) return esc(text);
  return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
}
let recent = [];
try { recent = JSON.parse(localStorage.getItem("nestify_recent") || "[]"); } catch {}
function remember(it){
  if (!it || !it.name) return;
  recent = [{kind: it.kind, name: it.name, sub: it.sub || it.neighbourhood || "", lat: it.lat, lng: it.lng, id: it.id}, ...recent.filter(r => r.name !== it.name)].slice(0, 5);
  try { localStorage.setItem("nestify_recent", JSON.stringify(recent)); } catch {}
}
function localMatches(q){
  const f = foldTr(q);
  return PLACES.map(p => {
    const i = p.key.indexOf(f);
    if (i < 0) return null;
    return {...p, score: (i === 0 ? 0 : p.key[i - 1] === " " ? 1 : 2) * 10 + p.rank};
  }).filter(Boolean).sort((a, b) => a.score - b.score || a.name.length - b.name.length);
}
function hsOpen(open){ panel.hidden = !open; hs.setAttribute("aria-expanded", String(open)); }
const iconBox = k => `<span class="hs-ic"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${KIND_ICON[k] || KIND_ICON.place}</svg></span>`;
const thumb = l => `<span class="hs-th">${l.photo ? `<img src="${esc(l.photo)}" alt="" loading="lazy" onerror="this.remove()">` : ""}</span>`;

function hsRender(){
  const q = hs.value.trim();
  hsItems = []; hsActive = -1;
  const sec = (title, list, row) => list.length ? `<div class="hs-sec"><h5>${title}</h5>${list.map(row).join("")}</div>` : "";
  const item = (obj, html) => { hsItems.push(obj); return `<button class="hs-item" type="button" role="option" data-i="${hsItems.length - 1}">${html}</button>`; };
  let html = "";
  if (!q){
    // Nothing typed yet: recent searches and popular areas.
    html = sec("Recent", recent, r => item(r, `${iconBox("recent")}<span><b>${esc(r.name)}</b><small>${esc(r.sub || "")}</small></span><em>${r.kind === "listing" ? "Open" : "Search here"}</em>`)) +
           sec("Popular areas", PLACES.filter(p => p.rank === 0), p => item(p, `${iconBox("place")}<span><b>${esc(p.name)}</b><small>${esc(p.sub)}</small></span><em>Search here</em>`));
  } else {
    const loc = localMatches(q);
    const places = loc.filter(p => p.kind === "place").slice(0, 5), stops = loc.filter(p => p.kind === "station").slice(0, 4);
    html = sec("Areas and places", places, p => item(p, `${iconBox("place")}<span><b>${mark(p.name, q)}</b><small>${esc(p.sub)}</small></span><em>Search here</em>`)) +
           sec("Metro, tram and ferry", stops, p => item(p, `${iconBox("station")}<span><b>${mark(p.name, q)}</b><small>${esc(p.sub)}</small></span><em>Search here</em>`));
    const r = hsRemote && hsRemote.q === q ? hsRemote : null;
    if (r){
      if (!places.length && !stops.length && r.places.length)
        html += sec("On the map", r.places, p => item(p, `${iconBox("place")}<span><b>${esc(p.name)}</b><small>${esc(p.sub)}</small></span><em>Search here</em>`));
      html += sec("Listings", r.listings, l => item(l, `${thumb(l)}<span><b>${mark(l.name, q)}</b><small>${esc(l.room)} in ${esc(l.neighbourhood)}${l.rating ? ` · ★ ${l.rating.toFixed(2)}` : ""}</small></span><em>${l.price ? fmt(l.price) + " / night" : ""}</em>`)) +
              sec("Hosts", r.hosts, h => item({kind: "host", name: h.host_name, ...h}, `${iconBox("host")}<span><b>${mark(h.host_name, q)}</b><small>${plural(h.listings, "listing")}${h.rating ? ` · ★ ${h.rating}` : ""}${h.superhost ? " · Superhost" : ""}</small></span><em>See places</em>`));
      if (!html) html = `<p class="hs-empty">Nothing found for “${esc(q)}”. Try an area like Kadıköy, a metro stop, or a host's name.</p>`;
    } else if (q.length >= 2){
      html += `<div class="hs-sec"><h5>Listings and hosts</h5><p class="hs-loading"><span class="dots"><i></i><i></i><i></i></span> Searching…</p></div>`;
    }
  }
  panel.innerHTML = html;
  hsOpen(!!html);
}
async function hsFetch(){
  const q = hs.value.trim();
  if (q.length < 2) return;
  const my = ++hsSeq;
  try { const r = await api(`/api/find?q=${encodeURIComponent(q)}`); if (my === hsSeq && hs.value.trim() === q){ hsRemote = r; hsRender(); } } catch {}
}
hs.addEventListener("input", () => {
  hsClear.hidden = !hs.value;
  hsRender();                                // instant: places and stops from the local list
  clearTimeout(hsTimer); hsTimer = setTimeout(hsFetch, 120);   // listings and hosts from the server
});
hs.addEventListener("focus", () => hsRender());
hsClear.onclick = () => { hs.value = ""; hsClear.hidden = true; hsRemote = null; hs.focus(); hsRender(); };
hs.addEventListener("keydown", e => {
  const btns = [...panel.querySelectorAll(".hs-item")];
  if (e.key === "ArrowDown" || e.key === "ArrowUp"){
    e.preventDefault(); if (!btns.length) return;
    hsActive = (hsActive + (e.key === "ArrowDown" ? 1 : -1) + btns.length) % btns.length;
    btns.forEach((b, i) => b.classList.toggle("on", i === hsActive)); btns[hsActive].scrollIntoView({block: "nearest"});
  } else if (e.key === "Enter"){
    e.preventDefault(); const i = hsActive >= 0 ? hsActive : 0; if (hsItems[i]) hsPick(hsItems[i]);
  } else if (e.key === "Escape"){ hsOpen(false); hs.blur(); }
});
panel.addEventListener("mousedown", e => e.preventDefault());   // keep focus in the box while clicking
panel.addEventListener("click", e => { const b = e.target.closest(".hs-item"); if (b) hsPick(hsItems[+b.dataset.i]); });
document.addEventListener("click", e => { if (!e.target.closest(".hsearch")) hsOpen(false); });

async function hsPick(it){
  if (it.kind === "host"){
    const r = await api(`/api/host?name=${encodeURIComponent(it.host_name || it.name)}`);
    hsItems = []; hsActive = -1;
    panel.innerHTML = `<div class="hs-sec"><h5>Places by ${esc(it.host_name || it.name)}</h5>${r.listings.map(l => { hsItems.push(l); return `<button class="hs-item" type="button" data-i="${hsItems.length - 1}">${thumb(l)}<span><b>${esc(l.name)}</b><small>${esc(l.room)} in ${esc(l.neighbourhood)}${l.rating ? ` · ★ ${l.rating.toFixed(2)}` : ""}</small></span><em>${l.price ? fmt(l.price) + " / night" : ""}</em></button>`; }).join("")}</div>`;
    hsOpen(true);
    return;
  }
  remember(it);
  hs.value = it.name; hsClear.hidden = false;           // keep what was picked, so it can be edited
  hsOpen(false); hs.blur();
  if (it.kind === "listing" || (it.kind === "recent" && it.id)){
    if (it.id && !it.price){ const r = await api(`/api/find?q=${encodeURIComponent(it.name)}`); const hit = r.listings.find(l => l.id === it.id); if (hit) return openListing(hit); }
    return openListing(it);
  }
  if (P){
    P = {...P, lat: it.lat, lng: it.lng, place: it.name};
    if (app.dataset.view !== "results") showResults(); else search();
    if (map) map.setView([it.lat, it.lng], 15);
    save();
  } else {
    window.scrollTo({top: 0, behavior: reduceMotion ? "auto" : "smooth"});
    $("msg").value = `I'll be near ${it.name}`;
    $("composer").requestSubmit();
  }
}

/* ---------- boot ---------- */
api("/api/health").then(h => { hs.placeholder = `Search ${h.listings.toLocaleString("en-US")} stays, areas, metro stops or hosts`; }).catch(() => {});
function restoreThread(box, msgs){
  box.innerHTML = "";
  for (const m of msgs) say(box, m.role === "user" ? "u" : "a", m.content);
}
(async () => {
  // Opened from a shortlist link: go straight to the listings + map page.
  const linked = location.pathname.startsWith("/s/") ? decodeP(location.pathname.slice(3)) : null;
  if (location.pathname.startsWith("/s/") && !linked) history.replaceState(null, "", "/");
  if (linked){
    P = linked;
    greet(); $("examples").hidden = true;
    // Intermission: Nesto's animation until the listings, their photos and the map are all ready.
    const im = $("intermission");
    im.hidden = false; document.body.classList.add("im-on");
    play($("imAnim"), "search", {speed: 1.2});
    const started = Date.now();
    const timeout = ms => new Promise(r => setTimeout(r, ms));
    const tilesReady = () => new Promise(r => {
      const l = baseGroup && baseGroup.getLayers()[0];
      if (!l || !l.isLoading || !l.isLoading()) return setTimeout(r, 300);
      l.once("load", r);
    });
    const photosReady = () => Promise.all([...document.querySelectorAll("#picks img")].map(img =>
      img.complete ? null : new Promise(r => { img.addEventListener("load", r, {once: true}); img.addEventListener("error", r, {once: true}); })));
    const ready = showResults().then(() => Promise.all([tilesReady(), photosReady()]));
    Promise.race([ready, timeout(15000)]).then(async () => {
      await timeout(Math.max(0, 900 - (Date.now() - started)));
      im.classList.add("out");
      setTimeout(() => { im.hidden = true; im.classList.remove("out"); document.body.classList.remove("im-on"); }, 450);
    });
    refine.messages = [];
    say($("thread2"), "a", `Here's your shortlist near ${P.place}! Want to change anything? Try “cheaper”, “closer”, or “move me to Beşiktaş”.`);
    $("fabDot").hidden = false;
    save();
    return;
  }
  let s = null;
  try { s = await api(`/api/session/${SID}`); } catch {}
  if (s && s.P && s.P.lat != null){
    // A finished search: offer to continue it.
    Object.assign(intake, s.intake || {}); refine.messages = (s.refine && s.refine.messages) || [];
    P = s.P;
    greet();
    const row = say(thread, "a", `Welcome back! Want to continue your search near ${P.place}, or start a new one?`);
    const acts = document.createElement("div");
    acts.className = "row-acts";
    acts.innerHTML = '<button class="btn main sm" type="button">Continue my search</button><button class="btn sm" type="button">Start fresh</button>';
    row.after(acts);
    const [cont, fresh] = acts.querySelectorAll("button");
    cont.onclick = () => { acts.remove(); showResults(); restoreThread($("thread2"), refine.messages.length ? refine.messages : [{role: "assistant", content: `Here's your shortlist near ${P.place}. Want to change anything?`}]); };
    fresh.onclick = () => { acts.remove(); P = null; intake.messages = []; intake.known = {}; refine.messages = []; save(); greet(); $("msg").focus(); };
    $("examples").hidden = true;
  } else if (s && s.intake && s.intake.messages && s.intake.messages.length){
    // A conversation in progress: pick up where it stopped.
    Object.assign(intake, s.intake);
    greet(); restoreThread(thread, [{role: "assistant", content: "Hi, I'm Nesto! Where will you work or study in Istanbul, and for how long?"}, ...intake.messages]);
    renderNeed(); $("examples").hidden = true;
  } else greet();
})();
})();
