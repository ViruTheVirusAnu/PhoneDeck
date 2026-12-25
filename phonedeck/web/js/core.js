/* Shared building blocks: DOM helper, icons, event bus, app state, toast, dialogs, theme, time. */
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export const rand = () => Math.random().toString(36).slice(2, 9);
const HAPTICS_KEY = "phonedeck.haptics";
const HAPTICS_STRENGTH_KEY = "phonedeck.haptics.strength";
let lastTapAt = 0;
let lastSliderAt = 0;
const STRENGTHS = {
  light: { tap: 25, tick: 12, beat: 35 },
  normal: { tap: 45, tick: 20, beat: 55 },
  strong: { tap: 70, tick: 35, beat: 85 },
};
const ART_PATH_RE = /^\/api\/art\/[0-9a-f]{24}$/;
/** Only opaque, same-origin album-art URLs are allowed in CSS backgrounds. */
export function safeArtUrl(raw) {
  if (typeof raw !== "string" || !raw || raw.length > 2048) return "";
  try {
    const base = typeof location !== "undefined" ? location.origin : "http://localhost";
    const url = new URL(raw, base);
    if (url.origin !== base || !["http:", "https:"].includes(url.protocol)) return "";
    if (url.search || url.hash) return "";
    return ART_PATH_RE.test(url.pathname) ? url.pathname : "";
  } catch { return ""; }
}
export function getHaptics() { try { return localStorage.getItem(HAPTICS_KEY) !== "0"; } catch { return true; } }
export function getHapticStrength() {
  try { const value = localStorage.getItem(HAPTICS_STRENGTH_KEY); return STRENGTHS[value] ? value : "normal"; }
  catch { return "normal"; }
}
export function setHapticStrength(level) {
  if (!STRENGTHS[level]) return;
  try { localStorage.setItem(HAPTICS_STRENGTH_KEY, level); } catch { /* storage blocked: the choice just won't persist */ }
  bus.emit("haptics");
}
export function hapticsStatus() {
  const bridge = window.PhoneDeckNative;
  if (bridge) return typeof bridge.haptic === "function" ? "native" : "app-update";
  return "vibrate" in navigator ? "web" : "none";
}
function nativeHaptic(kind) {
  const bridge = window.PhoneDeckNative;
  if (!bridge || typeof bridge.haptic !== "function") return false;
  try { bridge.haptic(kind); return true; } catch { return false; }
}
/* Single crisp pulses read as professional touch feedback; patterns are reserved for success, errors
   and Aura. The strength setting scales only the short tap and slider tick. */
const PATTERNS = {
  success: [25, 35, 35],
  error: [55, 50, 55],
  aura: [15, 30, 15, 30, 50],
  test: [100, 60, 100],
};
export function buzz(kind = "tap") {
  if (!getHaptics()) return;
  if (kind === "tap" || kind === "settle") {
    const now = performance.now();
    if (now - lastTapAt < 120) return;      // the delegated click and an explicit click are one tap
    lastTapAt = now;
  }
  const strength = STRENGTHS[getHapticStrength()];
  const pattern = kind === "tap" || kind === "settle" ? strength.tap
    : kind === "tick" ? strength.tick
    : kind === "beat" ? strength.beat
    : PATTERNS[kind] || (Array.isArray(kind) ? kind : strength.tap);
  if (nativeHaptic(Array.isArray(kind) ? "aura" : kind)) return;
  if (!("vibrate" in navigator)) return;
  try { navigator.vibrate(pattern); } catch { /* ignore */ }
}
/** Every touch control gets a short tap. Deck widgets stay silent because they are display only. */
export function initHaptics() {
  if (document.documentElement.dataset.hapticsBound === "1") return;
  document.documentElement.dataset.hapticsBound = "1";
  const tap = (e) => {
    const start = e.target instanceof Element ? e.target.closest("button, .tile, input[type=range]") : null;
    if (!start || start.disabled || start.classList.contains("is-widget")) return;
    if (start.closest("[data-no-haptic]")) return;
    buzz("tap");
  };
  // Android Chrome cancels vibration requested during pointerdown/touchstart while the finger is still
  // down, and the matching click then hits buzz()'s debounce, so nothing is felt. "click" is the event
  // that reliably allows vibration, so it is the only tap trigger.
  document.addEventListener("click", tap, { capture: true, passive: true });
  // Sliders tick while the value moves, then give one settle pulse on release. The release pulse is
  // intentional: some WebViews ignore vibration during an active touch but allow it at release.
  const sliderTick = (e) => {
    if (!(e.target instanceof HTMLInputElement) || e.target.type !== "range") return;
    const now = performance.now();
    if (now - lastSliderAt < 60) return;
    lastSliderAt = now;
    buzz("tick");
  };
  const sliderSettle = (e) => {
    if (!(e.target instanceof HTMLInputElement) || e.target.type !== "range") return;
    buzz("settle");
  };
  document.addEventListener("input", sliderTick, { capture: true, passive: true });
  document.addEventListener("change", sliderSettle, { capture: true, passive: true });
}

/** h("button", {class: "btn", onclick: fn}, "Label", child...) builds a DOM node. Text is always inserted as text. */
export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k.startsWith("aria-") && typeof v === "boolean") { el.setAttribute(k, String(v)); continue; }
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
export function icon(name, cls = "") {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg"), use = document.createElementNS(NS, "use");
  svg.setAttribute("class", ("ic " + cls).trim());
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

/* ---------- tiny event bus: connection and screens talk through it, never through each other ---------- */
const handlers = {};
export const bus = {
  on(event, fn) { (handlers[event] ||= []).push(fn); return () => { handlers[event] = (handlers[event] || []).filter((f) => f !== fn); }; },
  emit(event, data) {
    for (const fn of (handlers[event] || []).slice()) {
      try { fn(data); } catch (err) { console.error(`bus handler for ${event} failed`, err); }
    }
  },
};

/* ---------- shared state (written by conn.js, read by screens) ---------- */
export const S = {
  conn: "connecting", connMsg: "", retryAt: 0, lastSync: 0,
  cfg: null, host: "", version: "", protocol: 0, you: null,
  np: null, vol: null, sys: null, active: null, toggles: {},
  devices: null, canManage: false, canThermal: false, meId: null,
  levels: null,
  screen: "dashboard", page: null,
};

/* ---------- toast ---------- */
let toastTimer;
export function toast(message, kind = "info") {
  const el = $("#toast");
  // Errors interrupt; ordinary confirmations wait their turn.
  el.setAttribute("role", kind === "error" ? "alert" : "status");
  el.setAttribute("aria-live", kind === "error" ? "assertive" : "polite");
  el.textContent = message;
  el.className = "show " + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), kind === "error" ? 3600 : 2200);
}

/* ---------- state-driven disabling ----------
   data-need="conn"   needs a live connection
   data-need="player" also needs a media player or system media keys on the laptop
   data-need="mixer"  also needs a working master volume control */
export function syncDisabled(root = document) {
  const online = S.conn === "online";
  const player = Boolean(S.np && (S.np.player || S.np.controllable));
  const ok = { conn: online, player: online && player, mixer: online && Boolean(S.vol) };
  for (const el of $$("[data-need]", root)) el.disabled = !ok[el.dataset.need];
}

/* ---------- bottom sheet + dialogs (dual modal stacking architecture) ---------- */
let lastFocus = null, closeCallback = null;
let dialogLastFocus = null, dialogCloseCallback = null;
const focusable = (root) => $$('button:not([disabled]), input:not([disabled]), select:not([disabled]), [href], [tabindex]:not([tabindex="-1"])', root);

/** Keep everything behind the active modal out of the tab order and accessibility tree. */
export function syncModalInert() {
  const sheet = $("#sheet");
  const dialog = $("#dialog");
  const party = $("#party");
  const sheetOpen = Boolean(sheet && !sheet.hidden);
  const dialogOpen = Boolean(dialog && !dialog.hidden);
  const partyOpen = Boolean(party);
  const modalOpen = sheetOpen || dialogOpen || partyOpen;
  for (const sel of ["#app", "#pair"]) {
    const el = $(sel);
    if (el) el.inert = modalOpen;
  }
  if (sheet) sheet.inert = dialogOpen || partyOpen;
  document.body.classList.toggle("modal-open", modalOpen);
}

export function openSheet(nodes, { label = "Sheet", onClose } = {}) {
  const sheet = $("#sheet");
  if (!sheet.hidden) closeSheet();          // run the previous sheet's cleanup (timers, subscriptions)
  else lastFocus = document.activeElement;
  closeCallback = onClose || null;
  sheet.setAttribute("aria-label", label);
  sheet.replaceChildren(...[nodes].flat(Infinity));
  sheet.hidden = false;
  $("#scrim").hidden = false;
  syncModalInert();
  const first = $("[autofocus]", sheet) || focusable(sheet)[0];
  if (first) first.focus();
}

export function closeSheet() {
  const sheet = $("#sheet");
  if (!sheet || sheet.hidden) return;
  sheet.hidden = true;
  $("#scrim").hidden = true;
  syncModalInert();
  const cb = closeCallback;
  closeCallback = null;
  if (lastFocus && lastFocus.isConnected) lastFocus.focus();
  if (cb) cb();
}

export function openDialog(nodes, { label = "Dialog", onClose } = {}) {
  const dlg = $("#dialog");
  dialogLastFocus = document.activeElement;
  dialogCloseCallback = onClose || null;
  dlg.setAttribute("aria-label", label);
  dlg.replaceChildren(...[nodes].flat(Infinity));
  dlg.hidden = false;
  const scrim = $("#dialog-scrim");
  if (scrim) scrim.hidden = false;
  syncModalInert();
  const first = $("[autofocus]", dlg) || focusable(dlg)[0];
  if (first) first.focus();
}

export function closeDialog() {
  const dlg = $("#dialog");
  if (!dlg || dlg.hidden) return;
  dlg.hidden = true;
  const scrim = $("#dialog-scrim");
  if (scrim) scrim.hidden = true;
  syncModalInert();
  const cb = dialogCloseCallback;
  dialogCloseCallback = null;
  if (dialogLastFocus && dialogLastFocus.isConnected) dialogLastFocus.focus();
  if (cb) cb();
}

export function initSheets() {
  const scrim = $("#scrim");
  if (scrim) scrim.addEventListener("click", () => {
    const dlg = $("#dialog");
    if (dlg && !dlg.hidden) return;
    closeSheet();
  });
  const dlgScrim = $("#dialog-scrim");
  if (dlgScrim) dlgScrim.addEventListener("click", closeDialog);

  document.addEventListener("keydown", (e) => {
    const dlg = $("#dialog");
    const sheet = $("#sheet");
    const isDlgOpen = dlg && !dlg.hidden;
    const isSheetOpen = sheet && !sheet.hidden;

    if (!isDlgOpen && !isSheetOpen) return;

    if (e.key === "Escape") {
      if (isDlgOpen) { closeDialog(); return; }
      if (isSheetOpen) { closeSheet(); return; }
    }

    if (e.key !== "Tab") return;

    const activeContainer = isDlgOpen ? dlg : sheet;
    const items = focusable(activeContainer);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });
}
export const initModals = initSheets;

/** Resolves true/false. Closing the dialog any other way counts as "no". */
export function confirmDialog({ title, body, confirmLabel = "Confirm", danger = false }) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (value) => { if (done) return; done = true; closeDialog(); resolve(value); };
    openDialog([
      h("h2", {}, title), h("p", {}, body),
      h("div", { class: "actions" },
        h("button", { class: "btn", onclick: () => finish(false) }, "Cancel"),
        h("button", { class: "btn " + (danger ? "danger" : "primary"), onclick: () => finish(true) }, confirmLabel)),
    ], { label: title, onClose: () => finish(false) });
  });
}

/** Resolves the entered text, or null if cancelled. */
export function textDialog({ title, label, value = "", confirmLabel = "Save", maxlength = 40 }) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; closeDialog(); resolve(v); };
    const input = h("input", { type: "text", maxlength, value, autofocus: true, id: "dlg-input", autocomplete: "off" });
    const submit = () => { const text = input.value.trim(); if (text) finish(text); else input.focus(); };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    openDialog([
      h("h2", {}, title),
      h("div", { class: "field" }, h("label", { for: "dlg-input" }, label), input),
      h("div", { class: "actions" },
        h("button", { class: "btn", onclick: () => finish(null) }, "Cancel"),
        h("button", { class: "btn primary", onclick: submit }, confirmLabel)),
    ], { label: title, onClose: () => finish(null) });
  });
}

/* ---------- theme: dark (default), light, system, Techno, or Aura as a separate live mode ---------- */
const THEME_KEY = "phonedeck.theme";
const AURA_KEY = "phonedeck.aura";
const DECK_MODE_KEY = "phonedeck.deck.mode";
export function getTheme() { try { return localStorage.getItem(THEME_KEY) || "dark"; } catch { return "dark"; } }
export function getAura() { try { return localStorage.getItem(AURA_KEY) === "1"; } catch { return false; } }
export function applyTheme() {
  const mode = getTheme();
  const effective = getAura() ? "aura" : mode === "system"
    ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : mode;
  document.documentElement.dataset.theme = effective;
  const meta = $('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", effective === "light" ? "#f3f5f8"
    : effective === "aura" ? "#04060c" : effective === "techno" ? "#030608" : "#0d1117");
  try {
    const bridge = window.PhoneDeckNative;
    if (bridge && typeof bridge.setTheme === "function") bridge.setTheme(effective);
  } catch { /* older Android shell or a normal browser: the web theme still applies */ }
}
export function setTheme(mode) {
  try {
    localStorage.setItem(THEME_KEY, mode);
    localStorage.setItem(AURA_KEY, "0");      // picking a plain theme is also the way out of Aura
  } catch { /* storage blocked: the choice just won't persist */ }
  applyTheme();
  bus.emit("theme");
}
export function setAura(on) {
  try { localStorage.setItem(AURA_KEY, on ? "1" : "0"); } catch { /* storage blocked: the choice just won't persist */ }
  applyTheme();
  bus.emit("theme");
}

/* Deck style is deliberately independent of the colour theme. The theme owns tokens and the
   background; the deck mode only adds/removes tactile key styling, so Aura and Techno keep their
   skin while Dynamic Deck changes how the keys feel. */
export function getDeckMode() {
  try { return localStorage.getItem(DECK_MODE_KEY) === "dynamic" ? "dynamic" : "classic"; }
  catch { return "classic"; }
}
export function applyDeckMode() {
  document.documentElement.dataset.deckMode = getDeckMode();
}
export function setDeckMode(mode) {
  if (mode !== "classic" && mode !== "dynamic") return;
  try { localStorage.setItem(DECK_MODE_KEY, mode); } catch { /* storage blocked: the choice just won't persist */ }
  applyDeckMode();
  bus.emit("deckmode");
}
export function setHaptics(on) {
  try { localStorage.setItem(HAPTICS_KEY, on ? "1" : "0"); } catch { /* storage blocked: the choice just won't persist */ }
  bus.emit("haptics");
}
matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => { if (getTheme() === "system") applyTheme(); });

/* ---------- time ---------- */
export function ago(ms) {
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (s < 5) return "just now";
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ms).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** A titled block with an optional "see all" link. */
export function section(title, content, linkLabel, href) {
  return h("section", {},
    h("div", { class: "sec" }, h("h2", {}, title), linkLabel ? h("a", { class: "link", href }, linkLabel) : null),
    content);
}
export const skeleton = (height = 72) => h("div", { class: "skel", style: `height:${height}px`, "aria-hidden": "true" });
