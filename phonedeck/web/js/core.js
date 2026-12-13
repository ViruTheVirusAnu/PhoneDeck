/* Shared building blocks: DOM helper, icons, event bus, app state, toast, dialogs, theme, time. */
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export const rand = () => Math.random().toString(36).slice(2, 9);
export function buzz(kind = "tap") {
  if (!("vibrate" in navigator)) return;
  try {
    if (kind === "tap") navigator.vibrate(12);
    else if (kind === "success") navigator.vibrate([15, 30, 20]);
    else if (kind === "error") navigator.vibrate([40, 50, 40]);
    else if (Array.isArray(kind)) navigator.vibrate(kind);
    else navigator.vibrate(12);
  } catch { /* ignore */ }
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
  el.textContent = message;
  el.className = "show " + kind;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), kind === "error" ? 3600 : 2200);
}

/* ---------- state-driven disabling ----------
   data-need="conn"   needs a live connection
   data-need="player" also needs a media player on the laptop
   data-need="mixer"  also needs a working volume mixer */
export function syncDisabled(root = document) {
  const online = S.conn === "online";
  const ok = { conn: online, player: online && Boolean(S.np && S.np.player), mixer: online && Boolean(S.vol) };
  for (const el of $$("[data-need]", root)) el.disabled = !ok[el.dataset.need];
}

/* ---------- bottom sheet + dialogs (dual modal stacking architecture) ---------- */
let lastFocus = null, closeCallback = null;
let dialogLastFocus = null, dialogCloseCallback = null;
const focusable = (root) => $$('button:not([disabled]), input:not([disabled]), select:not([disabled]), [href], [tabindex]:not([tabindex="-1"])', root);

export function openSheet(nodes, { label = "Sheet", onClose } = {}) {
  const sheet = $("#sheet");
  if (!sheet.hidden) closeSheet();          // run the previous sheet's cleanup (timers, subscriptions)
  else lastFocus = document.activeElement;
  closeCallback = onClose || null;
  sheet.setAttribute("aria-label", label);
  sheet.replaceChildren(...[nodes].flat(Infinity));
  sheet.hidden = false;
  $("#scrim").hidden = false;
  const first = $("[autofocus]", sheet) || focusable(sheet)[0];
  if (first) first.focus();
}

export function closeSheet() {
  const sheet = $("#sheet");
  if (!sheet || sheet.hidden) return;
  sheet.hidden = true;
  $("#scrim").hidden = true;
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
  const first = $("[autofocus]", dlg) || focusable(dlg)[0];
  if (first) first.focus();
}

export function closeDialog() {
  const dlg = $("#dialog");
  if (!dlg || dlg.hidden) return;
  dlg.hidden = true;
  const scrim = $("#dialog-scrim");
  if (scrim) scrim.hidden = true;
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

/* ---------- theme: dark (default), light, or follow the phone ---------- */
const THEME_KEY = "phonedeck.theme";
export function getTheme() { try { return localStorage.getItem(THEME_KEY) || "dark"; } catch { return "dark"; } }
export function applyTheme() {
  const mode = getTheme();
  const effective = mode === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : mode;
  document.documentElement.dataset.theme = effective;
  const meta = $('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", effective === "light" ? "#f3f5f8" : "#0d1117");
}
export function setTheme(mode) {
  try { localStorage.setItem(THEME_KEY, mode); } catch { /* storage blocked: the choice just won't persist */ }
  applyTheme();
  bus.emit("theme");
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
