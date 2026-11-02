/* PhoneDeck dashboard. Plain JavaScript, no build step, no external requests. */
(() => {
"use strict";

const TOKEN_KEY = "phonedeck.token";
const COLORS = ["#4de2ff", "#8a6bff", "#ff5c9d", "#9bff6b", "#ffb347", "#ff6161", "#35e0b0", "#e8ecff"];
const EMOJI = ["⏯️", "⏭️", "⏮️", "🔊", "🔇", "🎵", "🎮", "💬", "🦊", "💻", "⌨️", "📁", "🔒", "🔔", "⭐", "🚀"];
const MEDIA = [["play-pause", "Play / Pause"], ["next", "Next track"], ["previous", "Previous track"], ["stop", "Stop"]];
const VOLUME = [["up", "Volume up"], ["down", "Volume down"], ["mute", "Mute / unmute"]];
const TYPES = [["media", "Media"], ["volume", "Volume"], ["app", "Open an app"], ["command", "Run a saved command"]];

const S = { cfg: null, page: null, view: "deck", edit: false, ws: null, retry: 0, timer: null,
            np: null, vol: null, dragging: false, first: true };

const $ = (sel) => document.querySelector(sel);
const rand = () => Math.random().toString(36).slice(2, 9);

function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) e.append(kid instanceof Node ? kid : document.createTextNode(kid));
  return e;
}
function icon(name) {
  const NS = "http://www.w3.org/2000/svg";
  const s = document.createElementNS(NS, "svg"), u = document.createElementNS(NS, "use");
  u.setAttribute("href", "#i-" + name);
  s.append(u);
  return s;
}
const buzz = () => navigator.vibrate && navigator.vibrate(14);
function flash(el) { el.classList.add("fire"); setTimeout(() => el.classList.remove("fire"), 170); }

let toastTimer;
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("bad", bad);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 2200);
}

/* ---------- pairing ---------- */
const token = () => localStorage.getItem(TOKEN_KEY);

function showPair() {
  $("#app").hidden = true;
  $("#pair").hidden = false;
  $("#pair-code").value = "";
}
function start() {
  $("#pair").hidden = true;
  $("#app").hidden = false;
  connect();
}
function unpair() {
  localStorage.removeItem(TOKEN_KEY);
  clearTimeout(S.timer);
  if (S.ws) S.ws.close();
  S.cfg = null;
  showPair();
}
async function doPair() {
  const code = $("#pair-code").value.trim();
  $("#pair-err").textContent = "";
  try {
    const r = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" },
                                         body: JSON.stringify({ code, name: "Android phone" }) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || "Pairing failed");
    localStorage.setItem(TOKEN_KEY, d.token);
    start();
  } catch (e) {
    $("#pair-err").textContent = e.message;
  }
}

/* ---------- connection ---------- */
const STATUS_TEXT = { online: "Connected", connecting: "Connecting", offline: "Reconnecting" };
function setStatus(s) {
  const el = $("#status");
  el.dataset.s = s;
  el.querySelector("span").textContent = STATUS_TEXT[s];
}
function connect() {
  clearTimeout(S.timer);
  if (S.ws) { S.ws.onclose = null; S.ws.close(); }
  setStatus("connecting");
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  S.ws = ws;
  ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: token() }));
  ws.onmessage = (e) => onMessage(JSON.parse(e.data));
  ws.onclose = () => {
    setStatus("offline");
    if (token()) S.timer = setTimeout(connect, Math.min(5000, 700 * ++S.retry));
  };
}
function send(msg) {
  if (S.ws && S.ws.readyState === 1) { S.ws.send(JSON.stringify(msg)); return true; }
  toast("Reconnecting to your laptop…", true);
  return false;
}
function onMessage(m) {
  if (m.type === "ready") { S.retry = 0; S.cfg = m.config; setStatus("online"); renderAll(); }
  else if (m.type === "state") { S.np = m.now_playing; S.vol = m.volume; renderMusic(); }
  else if (m.type === "error") toast(m.message, true);
  else if (m.type === "auth_failed") { toast("This phone is no longer paired", true); unpair(); }
}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { "Content-Type": "application/json", Authorization: "Bearer " + token() },
                                body: body ? JSON.stringify(body) : undefined });
  if (r.status === 401) { unpair(); throw new Error("This phone is no longer paired"); }
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Request failed");
  return d;
}

/* ---------- rendering ---------- */
function renderAll() { renderDeck(); renderApps(); renderMusic(); }

function tile(b, i) {
  const t = h("button", { class: "tile", "aria-label": b.label || b.action.value, onclick: () => onTile(b, t) },
    h("span", { class: "ico" }, b.icon), h("span", { class: "lbl" }, b.label));
  t.style.setProperty("--c", b.color);
  t.style.setProperty("--i", i);
  return t;
}
function onTile(b, el) {
  if (S.edit) return openEditor(b);
  buzz();
  flash(el);
  if (b.confirm) confirmSheet(`Run “${b.label || b.action.value}”?`, () => send({ type: "press", id: b.id, confirmed: true }));
  else send({ type: "press", id: b.id });
}

function renderDeck() {
  const cfg = S.cfg;
  if (!cfg) return;
  if (!cfg.pages.some((p) => p.id === S.page)) S.page = cfg.pages[0].id;
  const chips = cfg.pages.map((p) =>
    h("button", { class: "chip" + (p.id === S.page ? " on" : ""), onclick: () => { S.page = p.id; renderDeck(); } }, p.name));
  if (S.edit) chips.push(h("button", { class: "chip add", onclick: addPage }, icon("plus"), "Page"));
  $("#chips").replaceChildren(...chips);
  $("#page-tools").hidden = !S.edit;
  $("#page-delete").hidden = cfg.pages.length < 2;

  const grid = $("#grid");
  grid.classList.toggle("editing", S.edit);
  const tiles = cfg.buttons.filter((b) => b.page === S.page).map(tile);
  if (S.edit) tiles.push(h("button", { class: "tile add", onclick: () => openEditor(null) },
    h("span", { class: "ico" }, "+"), h("span", { class: "lbl" }, "Add button")));
  if (!tiles.length) tiles.push(h("p", { class: "empty" }, "No buttons on this page yet. Tap the pencil, then Add button."));
  grid.replaceChildren(...tiles);
  if (S.first) {
    S.first = false;
    grid.classList.add("enter");
    setTimeout(() => grid.classList.remove("enter"), 900);
  }
}

function renderApps() {
  if (!S.cfg) return;
  const tiles = S.cfg.apps.map((a, i) => {
    const t = h("button", { class: "tile", onclick: () => { buzz(); flash(t); toast("Opening " + a.name); send({ type: "launch", app: a.id }); } },
      h("span", { class: "ico" }, a.icon), h("span", { class: "lbl" }, a.name));
    t.style.setProperty("--c", COLORS[i % COLORS.length]);
    t.style.setProperty("--i", i);
    return t;
  });
  if (!tiles.length) tiles.push(h("p", { class: "empty" }, "No apps yet. Add some under \"apps\" in ~/.config/phonedeck/config.json on the laptop."));
  $("#apps").replaceChildren(...tiles);
}

function safeUrl(u) { try { return new URL(u).href; } catch { return ""; } }
function paintSlider() {
  const s = $("#vol-slider");
  s.style.setProperty("--fill", s.value + "%");
  $("#vol-num").textContent = s.value;
}
function renderMusic() {
  const np = S.np || { status: "Stopped" };
  const has = Boolean(np.title);
  $("#np-title").textContent = has ? np.title : "Nothing playing";
  $("#np-artist").textContent = has ? (np.artist || np.player) : "Start Spotify or any media player on your laptop.";
  const art = np.art ? safeUrl(np.art) : "";
  $("#np-art").style.backgroundImage = art ? `url("${art}")` : "";
  $("#np-play use").setAttribute("href", np.status === "Playing" ? "#i-pause" : "#i-play");
  if (S.vol) {
    if (!S.dragging) { $("#vol-slider").value = S.vol.level; paintSlider(); }
    $("#vol-mute use").setAttribute("href", S.vol.muted || S.vol.level === 0 ? "#i-mute" : "#i-vol");
  }
}

/* ---------- editing the deck ---------- */
async function commit(mutator) {
  const layout = { pages: structuredClone(S.cfg.pages), buttons: structuredClone(S.cfg.buttons) };
  mutator(layout);
  try {
    S.cfg = (await api("PUT", "/api/layout", layout)).config;
    closeSheet();
    renderAll();
    return true;
  } catch (e) {
    toast(e.message, true);
    return false;
  }
}
async function addPage() {
  const name = (prompt("Page name") || "").trim().slice(0, 24);
  if (!name) return;
  const id = "p_" + rand();
  if (await commit((l) => l.pages.push({ id, name }))) { S.page = id; renderDeck(); }
}
$("#page-rename").onclick = async () => {
  const cur = S.cfg.pages.find((p) => p.id === S.page);
  const name = (prompt("Page name", cur.name) || "").trim().slice(0, 24);
  if (name) commit((l) => { l.pages.find((p) => p.id === S.page).name = name; });
};
$("#page-delete").onclick = () => {
  if (!confirm("Delete this page and all its buttons?")) return;
  const gone = S.page;
  commit((l) => { l.pages = l.pages.filter((p) => p.id !== gone); l.buttons = l.buttons.filter((b) => b.page !== gone); });
};

function openSheet(...nodes) {
  $("#sheet").replaceChildren(...nodes);
  $("#sheet").hidden = false;
  $("#scrim").hidden = false;
}
function closeSheet() { $("#sheet").hidden = true; $("#scrim").hidden = true; }
$("#scrim").addEventListener("click", closeSheet);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });

function confirmSheet(text, onYes) {
  openSheet(h("h2", {}, "Are you sure?"), h("p", {}, text),
    h("div", { class: "actions" },
      h("button", { onclick: closeSheet }, "Cancel"),
      h("button", { class: "primary", onclick: () => { closeSheet(); onYes(); } }, "Yes, do it")));
}

function openEditor(existing) {
  const d = existing ? structuredClone(existing)
    : { id: "b_" + rand(), page: S.page, label: "New button", icon: "⭐", color: COLORS[0], confirm: false,
        action: { type: "media", value: "play-pause" } };
  let color = d.color;

  const label = h("input", { type: "text", maxlength: 24, value: d.label });
  const ico = h("input", { type: "text", maxlength: 8, value: d.icon });
  const emojiRow = h("div", { class: "row" }, EMOJI.map((e) => h("button", { class: "emoji", onclick: () => { ico.value = e; } }, e)));
  const swatches = COLORS.map((c) => {
    const s = h("button", { class: "swatch" + (c === color ? " on" : ""), "aria-label": "Color " + c,
      onclick: () => { color = c; swatches.forEach((x) => x.classList.toggle("on", x === s)); } });
    s.style.background = c;
    return s;
  });
  const typeSel = h("select", {}, TYPES.map(([v, t]) => h("option", { value: v, selected: d.action.type === v }, t)));
  const valSel = h("select");
  const fill = () => {
    const t = typeSel.value;
    const opts = t === "media" ? MEDIA : t === "volume" ? VOLUME
      : t === "app" ? S.cfg.apps.map((a) => [a.id, a.name]) : S.cfg.commands.map((c) => [c.id, c.name]);
    valSel.replaceChildren(...opts.map(([v, n]) => h("option", { value: v }, n)));
    valSel.value = t === d.action.type && opts.some((o) => o[0] === d.action.value) ? d.action.value : (opts[0] ? opts[0][0] : "");
  };
  typeSel.onchange = () => { d.action = { type: typeSel.value, value: "" }; fill(); };
  fill();
  const conf = h("input", { type: "checkbox", checked: d.confirm });

  const save = () => {
    if (!valSel.value) return toast("Pick what this button does", true);
    const nd = { ...d, label: label.value.trim(), icon: ico.value.trim() || "⭐", color, confirm: conf.checked,
                 action: { type: typeSel.value, value: valSel.value } };
    commit((l) => {
      const i = l.buttons.findIndex((b) => b.id === nd.id);
      if (i >= 0) l.buttons[i] = nd; else l.buttons.push(nd);
    });
  };
  const move = (dir) => commit((l) => {
    const same = l.buttons.map((b, i) => [b, i]).filter(([b]) => b.page === d.page);
    const pos = same.findIndex(([b]) => b.id === d.id), j = pos + dir;
    if (pos < 0 || j < 0 || j >= same.length) return;
    const a = same[pos][1], b = same[j][1];
    [l.buttons[a], l.buttons[b]] = [l.buttons[b], l.buttons[a]];
  });
  const remove = () => { if (confirm("Delete this button?")) commit((l) => { l.buttons = l.buttons.filter((b) => b.id !== d.id); }); };

  openSheet(
    h("h2", {}, existing ? "Edit button" : "New button"),
    h("div", { class: "field" }, h("label", {}, "Label"), label),
    h("div", { class: "field" }, h("label", {}, "Icon (any emoji)"), ico, emojiRow),
    h("div", { class: "field" }, h("span", { class: "lab" }, "Color"), h("div", { class: "row" }, swatches)),
    h("div", { class: "field" }, h("label", {}, "What it does"), typeSel, valSel),
    h("div", { class: "field" }, h("label", { class: "check" }, conf, "Ask before running")),
    h("div", { class: "actions" },
      h("button", { class: "primary", onclick: save }, "Save"),
      existing ? [h("button", { onclick: () => move(-1) }, "Move earlier"), h("button", { onclick: () => move(1) }, "Move later"),
                  h("button", { class: "danger", onclick: remove }, "Delete")] : [],
      h("button", { onclick: closeSheet }, "Cancel")));
}

function openSettings() {
  openSheet(
    h("h2", {}, "Settings"),
    h("p", {}, "Connected to " + location.host + "."),
    h("div", { class: "actions" },
      h("button", { onclick: () => { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => toast("Full screen is not available here", true)); } }, "Toggle full screen"),
      h("button", { class: "danger", onclick: () => { closeSheet(); unpair(); } }, "Unpair this phone")),
    h("p", { style: "margin-top:14px" }, "To unpair every phone at once, run phonedeck revoke-all on the laptop."),
    h("div", { class: "actions" }, h("button", { class: "primary", onclick: closeSheet }, "Done")));
}

/* ---------- navigation + controls ---------- */
function setView(v) {
  S.view = v;
  for (const name of ["deck", "music", "apps"]) $("#view-" + name).hidden = name !== v;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.view === v));
  $("#btn-edit").hidden = v !== "deck";
}
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));
$("#btn-edit").onclick = () => {
  S.edit = !S.edit;
  $("#btn-edit").setAttribute("aria-pressed", S.edit);
  renderDeck();
};
$("#btn-settings").onclick = openSettings;

document.querySelectorAll("[data-media]").forEach((b) =>
  b.addEventListener("click", () => { buzz(); send({ type: "media", value: b.dataset.media }); }));
$("#vol-mute").onclick = () => { buzz(); send({ type: "volume", value: "mute" }); };

const slider = $("#vol-slider");
let lastSent = 0;
slider.addEventListener("input", () => {
  S.dragging = true;
  paintSlider();
  const now = Date.now();
  if (now - lastSent > 70) { lastSent = now; send({ type: "volume", level: Number(slider.value) }); }
});
slider.addEventListener("change", () => {
  send({ type: "volume", level: Number(slider.value) });
  setTimeout(() => { S.dragging = false; }, 500);
});

$("#pair-go").onclick = doPair;
$("#pair-code").addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, ""); });
$("#pair-code").addEventListener("keydown", (e) => { if (e.key === "Enter") doPair(); });
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && token() && (!S.ws || S.ws.readyState > 1)) connect();
});

/* ---------- boot ---------- */
setView("deck");
if (token()) start(); else showPair();
})();
