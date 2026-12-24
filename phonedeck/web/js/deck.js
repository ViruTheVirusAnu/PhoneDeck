/* Deck: Stream deck button matrix, multi-page selector, and button editor. */
import { $, S, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, rand, skeleton, syncDisabled, textDialog, toast } from "./core.js";
import { api } from "./conn.js";
import { WIDGETS, WIDGET_CATEGORY_LABELS, WIDGET_CATEGORY_ORDER, WIDGET_ICONS, deckStrip, deckTile, pressButton, widgetCategory, widgetDefaults, widgetOptionsEditor } from "./widgets.js";
import { createIconUpload } from "./icon-upload.js";

const root = $("#screen-deck");
const COLORS = ["#62a8ff", "#8a7dff", "#ff7aa8", "#7bd88f", "#f0b24a", "#ff7a7a", "#4fd1c5", "#cfd8e3"];
const EMOJI = ["⏯️", "⏭️", "⏮️", "🔊", "🔇", "🎵", "🎮", "💬", "🦊", "💻", "⌨️", "📁", "🔒", "🔔", "⭐", "🚀"];
const MEDIA = [["play-pause", "Play / Pause"], ["next", "Next track"], ["previous", "Previous track"], ["stop", "Stop"]];
const VOLUME = [["up", "Volume up"], ["down", "Volume down"], ["mute", "Mute / unmute"]];
const TYPES = [["media", "Media"], ["volume", "Volume"], ["widget", "Live widget"], ["app", "Open an app"],
  ["command", "Run a saved command"], ["sound", "Play a sound"], ["macro", "Multi-action sequence"],
  ["page", "Switch page"], ["page_back", "Back to previous page"], ["toggle", "Toggle between two actions"]];
const STEP_TYPES = [["media", "Media"], ["volume", "Volume"], ["app", "Open an app"], ["command", "Run a saved command"],
  ["sound", "Play a sound"]];
const PAGE_HISTORY_MAX = 24;
let pageHistory = [];
let soundsCache = null;
let soundsLoading = null;
function ensureSounds() {
  if (soundsCache || soundsLoading) return soundsLoading || Promise.resolve();
  soundsLoading = api("GET", "/api/sounds")
    .then((r) => { soundsCache = Array.isArray(r.sounds) ? r.sounds : []; })
    .catch(() => { soundsCache = []; })
    .finally(() => { soundsLoading = null; });
  return soundsLoading;
}
let editing = false;
let saving = false;
let lastActiveKey = "";
let pageFx = "";

/* ---------- landscape focus mode: the phone becomes a full-screen key matrix ---------- */
const FOCUS_CLASS = "deck-focus";
const isFocus = () => document.body.classList.contains(FOCUS_CLASS);
/** Ask the Android shell to drop its native toolbar and system bars too. */
function setNativeFullscreen(on) {
  try {
    const bridge = window.PhoneDeckNative;
    if (bridge && typeof bridge.setFullscreen === "function") bridge.setFullscreen(Boolean(on));
  } catch { /* older Android shell or a normal browser */ }
}

/* ---------- layout: fit balanced keys into the available matrix area ---------- */
const TILE_RATIO = 1.24;          // slight portrait cards read well with a centred icon + label
const EMPTY_SLOT_COST = 0.025;
const EXTRA_EMPTY_COST = 0.05;
let fitFrame = 0;
/** Largest sensible card side for the current viewport (CSS also uses clamp() for inner type). */
function fitTileLimit() {
  const vmin = Math.min(window.innerWidth, window.innerHeight);
  return Math.min(288, Math.max(64, vmin * 0.32));
}
/** Score every column count by used area, card proportion and dead slots. */
function chooseGrid(count, width, height, gapX, gapY, maxCols, maxTile, minTileW) {
  const landscape = window.matchMedia("(orientation: landscape)").matches;
  let best = null;
  let physical = null;
  for (let cols = 1; cols <= Math.min(maxCols, count); cols++) {
    const rows = Math.ceil(count / cols);
    const cellW = (width - gapX * (cols - 1)) / cols;
    const cellH = (height - gapY * (rows - 1)) / rows;
    if (cellW < minTileW || cellH < 44) continue;
    const tileW = Math.min(cellW, maxTile);
    const tileH = Math.min(cellH, tileW * TILE_RATIO);
    if (tileH < 44) continue;
    const usedW = cols * tileW + gapX * (cols - 1);
    const usedH = rows * tileH + gapY * (rows - 1);
    const coverage = (usedW * usedH) / (width * height);
    const aspectPenalty = Math.abs(Math.log((tileH / tileW) / TILE_RATIO)) * 0.5;
    const empty = cols * rows - count;
    const emptyPenalty = empty * EMPTY_SLOT_COST + Math.max(0, empty - 1) * EXTRA_EMPTY_COST;
    const score = coverage - aspectPenalty - emptyPenalty;
    const candidate = { cols, rows, tileW, tileH, usedW, score };
    // The classic 14-key deck is a 7x2 hardware panel: keep that arrangement in landscape
    // whenever every key still clears the touch target and card proportion it needs.
    if (landscape && count === 14 && cols === 7 && rows === 2) physical = candidate;
    if (!best || score > best.score + 1e-9
        || (Math.abs(score - best.score) <= 1e-9 && cols > best.cols)) {
      best = candidate;
    }
  }
  if (physical) {
    const ratio = physical.tileH / physical.tileW;
    if (physical.tileW >= Math.max(56, minTileW) && physical.tileH >= 44 && ratio >= 0.65 && ratio <= 1.25) {
      return physical;
    }
  }
  return best;
}
function fitGrid() {
  const grid = root?.querySelector(".grid");
  if (!grid || !grid.querySelector(".tile")) return;
  const rect = grid.getBoundingClientRect();
  if (rect.width < 80 || rect.height < 1) return;
  const rootStyle = getComputedStyle(root);
  const gridStyle = getComputedStyle(grid);
  const gapX = parseFloat(gridStyle.columnGap) || 8;
  const gapY = parseFloat(gridStyle.rowGap) || gapX;
  // Measure the screen cell, not the already-fitted grid, so narrowing never feeds back
  // into the next resize calculation.
  const width = root.clientWidth - (parseFloat(rootStyle.paddingLeft) || 0) - (parseFloat(rootStyle.paddingRight) || 0);
  const height = grid.clientHeight;
  if (width < 80 || height < 1) return;
  const count = grid.querySelectorAll(".tile").length;
  const landscape = window.matchMedia("(orientation: landscape)").matches;
  const compact = landscape && window.innerHeight <= 480;
  const minTileW = compact ? 44 : 52;
  const maxCols = Math.min(8, count, Math.max(1, Math.floor((width + gapX) / (minTileW + gapX))));
  const fit = chooseGrid(count, width, height, gapX, gapY, maxCols, fitTileLimit(), minTileW);
  if (!fit) {
    // Only the smallest screens need scrolling: keep touch targets usable and align chrome
    // to the full scrollable width.
    const cols = Math.min(8, count, Math.max(1, Math.floor((width + gapX) / (minTileW + gapX))));
    grid.dataset.fit = "scroll";
    grid.dataset.cols = String(cols);
    grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
    grid.style.gridTemplateRows = "";
    grid.style.gridAutoRows = "max-content";
    grid.style.setProperty("--fit-row", "56px");
    grid.style.alignContent = "start";
    root.style.setProperty("--deck-w", `${width.toFixed(2)}px`);
    return;
  }
  grid.dataset.fit = "fill";
  grid.dataset.cols = String(fit.cols);
  grid.style.gridTemplateColumns = `repeat(${fit.cols}, minmax(0, 1fr))`;
  grid.style.gridTemplateRows = `repeat(${fit.rows}, ${fit.tileH.toFixed(2)}px)`;
  grid.style.gridAutoRows = "";
  grid.style.removeProperty("--fit-row");
  grid.style.alignContent = "center";
  root.style.setProperty("--deck-w", `${fit.usedW.toFixed(2)}px`);
}
function scheduleFit() {
  if (fitFrame) return;
  fitFrame = requestAnimationFrame(() => { fitFrame = 0; fitGrid(); });
}

/* ---------- page navigation (page keys and folder-style back keys) ---------- */
function pageExists(id) {
  return Boolean(S.cfg && (S.cfg.pages || []).some((p) => p.id === id));
}
function goPage(id, { push = true } = {}) {
  if (!pageExists(id)) { toast("That page no longer exists", "error"); return; }
  if (push && S.page && S.page !== id) {
    if (pageHistory[pageHistory.length - 1] !== S.page) pageHistory.push(S.page);
    if (pageHistory.length > PAGE_HISTORY_MAX) pageHistory.shift();
  }
  S.page = id;
  pageFx = "next";
  render();
}
function goBack() {
  let previous = null;
  while (pageHistory.length && !previous) {
    const candidate = pageHistory.pop();
    if (candidate && pageExists(candidate)) previous = candidate;
  }
  if (!previous) { toast("No previous page", "info"); return; }
  S.page = previous;
  pageFx = "back";
  render();
}
function tapButton(b, el) {
  const a = b.action || {};
  if (a.type === "page") { buzz(); goPage(a.value); return; }
  if (a.type === "page_back") { buzz(); goBack(); return; }
  pressButton(b, el);
}

function exitFocus() {
  if (!isFocus()) return;
  document.body.classList.remove(FOCUS_CLASS);
  setNativeFullscreen(false);
  try { screen.orientation?.unlock?.(); } catch { /* orientation lock is optional */ }
  try {
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
  } catch { /* already out of fullscreen */ }
  render();
  scheduleFit();
}

async function enterFocus() {
  editing = false;
  document.body.classList.add(FOCUS_CLASS);
  render();
  setNativeFullscreen(true);
  try {
    if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
    }
  } catch { /* the focus layout still works without fullscreen */ }
  try { await screen.orientation?.lock?.("landscape"); } catch { /* iOS or a rotation lock */ }
  scheduleFit();
  if (window.matchMedia("(orientation: portrait)").matches) {
    toast("Rotate your phone sideways for the full-screen deck");
  }
}

function toggleFocus() {
  if (isFocus()) exitFocus();
  else enterFocus();
}

/* ---------- saving: the laptop validates everything and checks we edited the latest version ---------- */
async function commit(mutator) {
  if (!S.cfg) { toast("Not connected to the laptop", "error"); return false; }
  if (saving) return false;                                 // a double-tap must not send two PUTs with one rev
  saving = true;
  const build = () => {
    const layout = { rev: S.cfg.rev, pages: structuredClone(S.cfg.pages), buttons: structuredClone(S.cfg.buttons) };
    mutator(layout);
    return layout;
  };
  try {
    let res;
    try {
      res = await api("PUT", "/api/layout", build());
    } catch (e) {
      if (e.status !== 409 || !e.data || !e.data.config) throw e;
      // Someone else edited the deck. Re-apply these edits onto their newer version instead of
      // throwing away what the user typed.
      S.cfg = e.data.config;
      res = await api("PUT", "/api/layout", build());
    }
    S.cfg = res.config;
    closeSheet();
    bus.emit("config");                                    // every screen that shows the deck re-renders
    return true;
  } catch (e) {
    toast(e.message, "error");
    return false;
  } finally {
    saving = false;
  }
}

/* ---------- starter decks, deck profile export/import ---------- */
const uid = (prefix) => `${prefix}_${rand()}`;

function starterPage(id, name) {
  return { id, name };
}
function starterButton(page, label, icon, color, action) {
  return { id: uid("b"), page, label, icon, color, action, confirm: false };
}
function starterAction(page, label, icon, color, type, value) {
  return starterButton(page, label, icon, color, { type, value });
}
function starterApp(page, appId, label, icon, color) {
  if (!(S.cfg.apps || []).some((a) => a.id === appId)) return null;
  return starterAction(page, label, icon, color, "app", appId);
}
function starterCommand(page, commandId, label, icon, color) {
  if (!(S.cfg.commands || []).some((c) => c.id === commandId)) return null;
  return starterAction(page, label, icon, color, "command", commandId);
}
function starterMedia(page, value, label, icon, color) {
  return starterAction(page, label, icon, color, "media", value);
}
function starterVolume(page, value, label, icon, color) {
  return starterAction(page, label, icon, color, "volume", value);
}
function starterWidget(page, value, label, icon, color) {
  return starterAction(page, label, icon, color, "widget", value);
}
function compact(list) {
  return list.filter(Boolean);
}

const STARTERS = [
  {
    id: "essentials",
    name: "Essentials",
    description: "Media, volume, daily apps, lock and live widgets on one page.",
    build() {
      const page = "p_main";
      return {
        pages: [starterPage(page, "Main")],
        buttons: compact([
          starterWidget(page, "clock", "Clock", "🕒", COLORS[6]),
          starterWidget(page, "cpu", "CPU", "📊", COLORS[1]),
          starterWidget(page, "now_playing", "Now playing", "🎵", COLORS[2]),
          starterMedia(page, "previous", "Previous", "⏮️", COLORS[1]),
          starterMedia(page, "play-pause", "Play / Pause", "⏯️", COLORS[0]),
          starterMedia(page, "next", "Next", "⏭️", COLORS[1]),
          starterVolume(page, "down", "Volume down", "🔉", COLORS[3]),
          starterVolume(page, "up", "Volume up", "🔊", COLORS[3]),
          starterVolume(page, "mute", "Mute", "🔇", COLORS[5]),
          starterApp(page, "firefox", "Firefox", "🦊", COLORS[4]),
          starterApp(page, "files", "Files", "📁", COLORS[6]),
          starterApp(page, "terminal", "Terminal", "⌨️", COLORS[3]),
          starterApp(page, "spotify", "Spotify", "🎧", COLORS[2]),
          starterCommand(page, "lock", "Lock", "🔒", COLORS[7]),
        ]),
      };
    },
  },
  {
    id: "work",
    name: "Work",
    description: "A coding page plus a folder page for chat and play.",
    build() {
      const page = "p_work", apps = "p_apps";
      return {
        pages: [starterPage(page, "Work"), starterPage(apps, "Apps")],
        buttons: compact([
          starterApp(page, "vscode", "VS Code", "💻", COLORS[0]),
          starterApp(page, "terminal", "Terminal", "⌨️", COLORS[3]),
          starterApp(page, "files", "Files", "📁", COLORS[6]),
          starterApp(page, "firefox", "Firefox", "🦊", COLORS[4]),
          starterMedia(page, "previous", "Previous", "⏮️", COLORS[1]),
          starterMedia(page, "play-pause", "Play / Pause", "⏯️", COLORS[0]),
          starterMedia(page, "next", "Next", "⏭️", COLORS[1]),
          starterVolume(page, "down", "Volume down", "🔉", COLORS[3]),
          starterVolume(page, "up", "Volume up", "🔊", COLORS[3]),
          starterCommand(page, "lock", "Lock", "🔒", COLORS[7]),
          starterAction(page, "Apps", "📂", COLORS[2], "page", apps),
          starterApp(apps, "discord", "Discord", "💬", COLORS[2]),
          starterApp(apps, "steam", "Steam", "🎮", COLORS[1]),
          starterApp(apps, "spotify", "Spotify", "🎧", COLORS[5]),
          starterApp(apps, "firefox", "Firefox", "🦊", COLORS[4]),
          starterApp(apps, "files", "Files", "📁", COLORS[6]),
          starterButton(apps, "Back", "↩️", COLORS[7], { type: "page_back" }),
        ]),
      };
    },
  },
  {
    id: "play",
    name: "Play",
    description: "Games and chat up front, with a second page for tools.",
    build() {
      const page = "p_play", more = "p_more";
      return {
        pages: [starterPage(page, "Play"), starterPage(more, "More")],
        buttons: compact([
          starterApp(page, "steam", "Steam", "🎮", COLORS[1]),
          starterApp(page, "discord", "Discord", "💬", COLORS[2]),
          starterApp(page, "spotify", "Spotify", "🎧", COLORS[5]),
          starterApp(page, "firefox", "Firefox", "🦊", COLORS[4]),
          starterMedia(page, "previous", "Previous", "⏮️", COLORS[1]),
          starterMedia(page, "play-pause", "Play / Pause", "⏯️", COLORS[0]),
          starterMedia(page, "next", "Next", "⏭️", COLORS[1]),
          starterVolume(page, "down", "Volume down", "🔉", COLORS[3]),
          starterVolume(page, "up", "Volume up", "🔊", COLORS[3]),
          starterVolume(page, "mute", "Mute", "🔇", COLORS[5]),
          starterAction(page, "More", "•••", COLORS[2], "page", more),
          starterApp(more, "files", "Files", "📁", COLORS[6]),
          starterApp(more, "terminal", "Terminal", "⌨️", COLORS[3]),
          starterApp(more, "vscode", "VS Code", "💻", COLORS[0]),
          starterCommand(more, "lock", "Lock", "🔒", COLORS[7]),
          starterButton(more, "Back", "↩️", COLORS[7], { type: "page_back" }),
        ]),
      };
    },
  },
];

function profileData() {
  if (!S.cfg) return null;
  const buttons = (S.cfg.buttons || []).map((b) => {
    const copy = structuredClone(b);
    delete copy.icon_url;                 // server-generated, not portable
    return copy;
  });
  return {
    app: "PhoneDeck",
    kind: "deck-profile",
    version: 1,
    exported_at: new Date().toISOString(),
    pages: structuredClone(S.cfg.pages || []),
    buttons,
  };
}

function downloadText(name, text) {
  try {
    const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    const a = h("a", { href: url, download: name });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
    toast("Download started. If nothing happened, use Copy.", "info");
  } catch {
    toast("Download is not available here; use Copy instead", "error");
  }
}

function openExportSheet() {
  const profile = profileData();
  if (!profile) { toast("Not connected to the laptop", "error"); return; }
  const text = JSON.stringify(profile, null, 2);
  const area = h("textarea", { class: "deck-profile-text", readonly: true, rows: "12", spellcheck: "false" }, text);
  const copy = async () => {
    area.focus();
    area.select();
    try { await navigator.clipboard.writeText(text); }
    catch { try { document.execCommand("copy"); } catch { /* the text is selected for manual copy */ } }
    toast("Deck profile copied", "success");
  };
  openSheet([
    h("h2", {}, "Export deck"),
    h("p", { class: "helper-text" }, "Pages and buttons only. Apps, commands, devices and pairing tokens never leave the laptop."),
    area,
    h("div", { class: "actions" },
      h("button", { class: "btn primary", onclick: copy }, "Copy"),
      h("button", { class: "btn", onclick: () => downloadText(`phonedeck-deck-${new Date().toISOString().slice(0, 10)}.json`, text) }, "Download file"),
      h("button", { class: "btn", onclick: closeSheet }, "Close")),
  ], { label: "Export deck" });
}

function actionRefs(action, out = []) {
  if (!action || typeof action !== "object") return out;
  if ((action.type === "app" || action.type === "command") && typeof action.value === "string") {
    out.push([action.type, action.value]);
  }
  for (const step of Array.isArray(action.steps) ? action.steps : []) actionRefs(step && (step.action || step), out);
  for (const state of Array.isArray(action.states) ? action.states : []) actionRefs(state && state.action, out);
  return out;
}

async function importProfile(text) {
  let data;
  try { data = JSON.parse(text); } catch { toast("That is not valid JSON", "error"); return; }
  if (!data || typeof data !== "object" || !Array.isArray(data.pages) || !Array.isArray(data.buttons)) {
    toast("That file is not a PhoneDeck deck profile", "error");
    return;
  }
  const missing = new Set();
  for (const button of data.buttons) {
    for (const [kind, value] of actionRefs(button && button.action)) {
      const list = kind === "app" ? (S.cfg.apps || []) : (S.cfg.commands || []);
      if (!list.some((entry) => entry.id === value)) missing.add(`${kind} “${value}”`);
    }
  }
  if (missing.size) {
    toast(`Add ${[...missing].join(", ")} on this laptop first`, "error");
    return;
  }
  const yes = await confirmDialog({
    title: "Import this deck?",
    body: `It replaces ${(S.cfg.pages || []).length} page(s) and ${(S.cfg.buttons || []).length} button(s). Apps, commands and pairing stay untouched, and the laptop keeps a backup first.`,
    confirmLabel: "Import",
  });
  if (!yes) return;
  if (await commit((l) => { l.pages = data.pages; l.buttons = data.buttons; })) {
    S.page = S.cfg.pages[0]?.id || null;
    pageHistory = [];
    render();
    toast("Deck imported", "success");
  }
}

function openImportSheet() {
  const area = h("textarea", { class: "deck-profile-text", rows: "12", spellcheck: "false",
    placeholder: "Paste a PhoneDeck deck profile here" });
  const file = h("input", { type: "file", accept: "application/json,.json", hidden: true });
  file.onchange = async () => {
    const chosen = file.files && file.files[0];
    if (!chosen) return;
    try { area.value = await chosen.text(); }
    catch { toast("Could not read that file", "error"); }
  };
  const run = () => {
    const text = area.value.trim();
    if (!text) { toast("Paste a deck profile first", "error"); return; }
    importProfile(text);
  };
  openSheet([
    h("h2", {}, "Import deck"),
    h("p", { class: "helper-text" }, "Choose a JSON file or paste a profile. It cannot add apps, commands, capabilities or devices."),
    h("div", { class: "actions" },
      h("button", { class: "btn", onclick: () => file.click() }, "Choose file"),
      h("button", { class: "btn primary", onclick: run }, "Import"),
      h("button", { class: "btn", onclick: closeSheet }, "Cancel")),
    file,
    area,
  ], { label: "Import deck" });
}

async function applyStarter(starter) {
  const built = starter.build();
  const yes = await confirmDialog({
    title: `Use “${starter.name}”?`,
    body: `This replaces ${(S.cfg.pages || []).length} page(s) and ${(S.cfg.buttons || []).length} button(s). The laptop keeps a backup of the current deck.`,
    confirmLabel: "Use starter",
  });
  if (!yes) return;
  if (await commit((l) => { l.pages = built.pages; l.buttons = built.buttons; })) {
    S.page = built.pages[0].id;
    pageHistory = [];
    render();
    toast(`“${starter.name}” is ready`, "success");
  }
}

export function openDeckTools() {
  if (!S.cfg) { toast("Not connected to the laptop", "error"); return; }
  const cards = STARTERS.map((starter) => {
    const built = starter.build();
    return h("button", { class: "starter-card", onclick: () => applyStarter(starter) },
      h("strong", {}, starter.name),
      h("span", { class: "muted" }, starter.description),
      h("span", { class: "starter-meta" }, `${built.pages.length} page${built.pages.length === 1 ? "" : "s"} · ${built.buttons.length} keys`));
  });
  openSheet([
    h("h2", {}, "Deck tools"),
    h("p", { class: "helper-text" }, "Start from a ready-made deck, or move your layout to another PhoneDeck laptop."),
    h("div", { class: "starter-grid" }, cards),
    h("div", { class: "actions" },
      h("button", { class: "btn", onclick: openExportSheet }, "Export deck"),
      h("button", { class: "btn", onclick: openImportSheet }, "Import deck"),
      h("button", { class: "btn", onclick: closeSheet }, "Close")),
    h("p", { class: "helper-text" }, "Profiles contain pages and buttons only. Apps, commands, devices and pairing tokens stay on this laptop."),
  ], { label: "Deck tools" });
}

async function addPage() {
  const name = await textDialog({ title: "New page", label: "Page name", maxlength: 24, confirmLabel: "Add" });
  if (!name) return;
  const id = "p_" + rand();
  if (await commit((l) => l.pages.push({ id, name }))) { S.page = id; render(); }
}

async function renamePage() {
  const current = S.cfg.pages.find((p) => p.id === S.page);
  if (!current) return;
  const name = await textDialog({ title: "Rename page", label: "Page name", value: current.name, maxlength: 24 });
  if (name) commit((l) => { l.pages.find((p) => p.id === S.page).name = name; });
}

async function deletePage() {
  const page = S.cfg.pages.find((p) => p.id === S.page);
  if (!page) return;
  const linked = (S.cfg.buttons || []).filter((b) => b.page !== page.id
    && b.action && b.action.type === "page" && b.action.value === page.id);
  const extra = linked.length
    ? ` This also removes ${linked.length} shortcut button${linked.length === 1 ? "" : "s"} on other pages that point here.`
    : "";
  const yes = await confirmDialog({
    title: `Delete “${page.name}”?`,
    body: `The page and every button on it will be removed.${extra}`,
    confirmLabel: "Delete page", danger: true,
  });
  if (yes) commit((l) => {
    l.pages = l.pages.filter((p) => p.id !== page.id);
    l.buttons = l.buttons.filter((b) => b.page !== page.id
      && !(b.action && b.action.type === "page" && b.action.value === page.id));
  });
}

async function movePage(dir) {
  const index = (S.cfg.pages || []).findIndex((p) => p.id === S.page);
  const target = index + dir;
  if (index < 0 || target < 0 || target >= S.cfg.pages.length) return;
  commit((l) => {
    const [page] = l.pages.splice(index, 1);
    l.pages.splice(target, 0, page);
  });
}

async function duplicatePage() {
  const source = S.cfg.pages.find((p) => p.id === S.page);
  if (!source || S.cfg.pages.length >= 12) return;
  const index = S.cfg.pages.indexOf(source);
  const id = "p_" + rand();
  const name = `${source.name} copy`.slice(0, 24);
  const page = { id, name };
  const buttons = (S.cfg.buttons || []).filter((b) => b.page === source.id).map((b) => ({
    ...structuredClone(b), id: uid("b"), page: id,
  }));
  if (await commit((l) => { l.pages.splice(index + 1, 0, page); l.buttons.push(...buttons); })) {
    S.page = id;
    render();
  }
}

async function editTriggers() {
  const page = S.cfg.pages.find((p) => p.id === S.page);
  if (!page) return;
  const current = Array.isArray(page.match) ? page.match : page.match ? [page.match] : [];
  const text = await textDialog({
    title: "App triggers",
    label: "Switch to this page when one of these apps is focused (comma-separated)",
    value: current.join(", "),
    maxlength: 240,
    confirmLabel: "Save",
  });
  if (text === null) return;
  const match = text.split(",").map((s) => s.trim()).filter(Boolean);
  commit((l) => {
    const clean = l.pages.find((p) => p.id === page.id);
    if (!clean) return;
    if (match.length) clean.match = match;
    else delete clean.match;
  });
}

/* Active-window pages: switch once when the focused app changes, never during editing. */
function pageMatches(page, active) {
  const needles = Array.isArray(page.match) ? page.match : page.match ? [page.match] : [];
  const haystack = [active.app, active.class, active.title].filter(Boolean).join(" ").toLowerCase();
  return needles.some((needle) => needle && haystack.includes(String(needle).toLowerCase()));
}
function followActiveWindow() {
  if (!S.cfg || !S.active || editing) return;
  const sheet = $("#sheet");
  if (sheet && !sheet.hidden) return;
  const key = `${S.active.app || ""}\u0000${S.active.class || ""}\u0000${S.active.title || ""}`;
  if (key === lastActiveKey) return;
  lastActiveKey = key;
  const hit = (S.cfg.pages || []).find((p) => pageMatches(p, S.active));
  if (hit && hit.id !== S.page) { S.page = hit.id; pageFx = "next"; render(); }
}

/* ---------- drag to reorder (long-press, touch-friendly) ---------- */
function attachDrag(tile, button) {
  let start = null, timer = null, active = false, ghost = null, target = null, after = false;
  let suppressClick = false;

  const clearTarget = () => {
    for (const el of document.querySelectorAll(".tile.drop-target")) el.classList.remove("drop-target");
    target = null;
  };
  const cleanup = () => {
    clearTimeout(timer);
    timer = null;
    start = null;
    active = false;
    clearTarget();
    tile.classList.remove("dragging");
    if (ghost) ghost.remove();
    ghost = null;
    after = false;
    suppressClick = true;
    setTimeout(() => { suppressClick = false; }, 0);
  };
  const moveGhost = (e) => {
    if (!ghost) return;
    const rect = tile.getBoundingClientRect();
    ghost.style.left = `${e.clientX - rect.width / 2}px`;
    ghost.style.top = `${e.clientY - rect.height / 2}px`;
  };
  const begin = (e) => {
    if (!start || active) return;
    active = true;
    buzz("tap");
    const rect = tile.getBoundingClientRect();
    ghost = tile.cloneNode(true);
    ghost.classList.add("drag-ghost");
    ghost.style.width = `${rect.width}px`;
    ghost.style.height = `${rect.height}px`;
    document.body.append(ghost);
    moveGhost(e);
    tile.classList.add("dragging");
  };
  const onMove = (e) => {
    if (!start) return;
    if (!active) {
      // A finger that moves before the long-press completes is scrolling, not dragging.
      if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 8) {
        clearTimeout(timer);
        timer = null;
        start = null;
      }
      return;
    }
    e.preventDefault();
    moveGhost(e);
    const under = document.elementFromPoint(e.clientX, e.clientY);
    const next = under && under.closest ? under.closest(".tile[data-button-id]") : null;
    if (next === tile) { clearTarget(); return; }
    if (next) {
      if (target !== next) {
        clearTarget();
        target = next;
        target.classList.add("drop-target");
      }
      const rect = target.getBoundingClientRect();
      after = e.clientX > rect.left + rect.width / 2;
    } else {
      clearTarget();
    }
  };
  const finish = () => {
    if (!active) { clearTimeout(timer); timer = null; start = null; return; }
    const targetId = target ? target.dataset.buttonId : null;
    const dropAfter = after;
    cleanup();
    if (!targetId || targetId === button.id) return;
    commit((l) => {
      const from = l.buttons.findIndex((b) => b.id === button.id);
      const to = l.buttons.findIndex((b) => b.id === targetId);
      if (from < 0 || to < 0) return;
      const [moved] = l.buttons.splice(from, 1);
      let insert = l.buttons.findIndex((b) => b.id === targetId);
      if (dropAfter) insert += 1;
      l.buttons.splice(insert, 0, moved);
    });
  };

  tile.dataset.buttonId = button.id;
  tile.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    start = { x: e.clientX, y: e.clientY, pointerId: e.pointerId };
    clearTimeout(timer);
    timer = setTimeout(() => begin(e), 320);
    try { tile.setPointerCapture(e.pointerId); } catch { /* already captured */ }
  });
  tile.addEventListener("pointermove", onMove);
  tile.addEventListener("pointerup", finish);
  tile.addEventListener("pointercancel", finish);
  tile.addEventListener("dragstart", (e) => e.preventDefault());
  tile.addEventListener("click", (e) => {
    if (suppressClick) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
}

/* ---------- button editor ---------- */
function openEditor(existing, preset = "") {
  const widgetPreset = !existing && preset === "widget";
  const d = existing ? structuredClone(existing)
    : { id: "b_" + rand(), page: S.page, label: widgetPreset ? "Clock" : "New button",
        icon: widgetPreset ? WIDGET_ICONS.clock : "⭐", color: COLORS[0], confirm: false,
        action: widgetPreset ? { type: "widget", value: "clock" } : { type: "media", value: "play-pause" } };
  let color = d.color;

  const label = h("input", { type: "text", maxlength: 24, value: d.label, id: "ed-label" });
  const ico = h("input", { type: "text", maxlength: 8, value: d.icon, id: "ed-icon" });
  const emojiRow = h("div", { class: "row-wrap" }, EMOJI.map((e) => h("button", { class: "emoji", "aria-label": `Use ${e}`, onclick: () => { ico.value = e; } }, e)));
  const iconRef = h("input", { type: "text", maxlength: 512, value: d.icon_ref || "", id: "ed-icon-ref", placeholder: "e.g. firefox or /path/to/icon.png" });
  const iconUpload = createIconUpload({ refInput: iconRef, initialUrl: d.icon_url || "", idPrefix: "ed-icon-upload" });
  const swatches = COLORS.map((c) => {
    const s = h("button", { class: "swatch", "aria-label": `Colour ${c}`, "aria-pressed": c === color,
      onclick: () => { color = c; swatches.forEach((x) => x.setAttribute("aria-pressed", String(x === s))); } });
    s.style.background = c;
    return s;
  });
  const typeSel = h("select", { id: "ed-type" }, TYPES.map(([v, t]) => h("option", { value: v, selected: d.action.type === v }, t)));
  const widgetNames = new Set(WIDGETS.map(([, name]) => name));
  const valSel = h("select", { "aria-label": "Which one" });
  const widgetPicker = h("div", { class: "widget-picker", hidden: true });
  const widgetCategoryRow = h("div", { class: "chips widget-category-chips", role: "group", "aria-label": "Widget category" });
  let widgetCategoryFilter = "all";
  const widgetCategoryButtons = [["all", "All"], ...WIDGET_CATEGORY_ORDER.map((c) => [c, WIDGET_CATEGORY_LABELS[c]])]
    .map(([value, text]) => {
      const button = h("button", { type: "button", "data-category": value, "aria-pressed": value === "all" }, text);
      button.onclick = () => {
        widgetCategoryFilter = value;
        for (const b of widgetCategoryButtons) b.setAttribute("aria-pressed", String(b.dataset.category === value));
        paintWidgetChoices("", true);
      };
      return button;
    });
  widgetCategoryRow.append(...widgetCategoryButtons);
  widgetPicker.append(h("span", { class: "lab" }, "Category"), widgetCategoryRow);
  const macroBox = h("div", { class: "macro-builder", hidden: true });
  const toggleBox = h("div", { class: "toggle-builder", hidden: true });
  const widgetNote = h("p", { class: "helper-text", hidden: true },
    "Widgets show live laptop or phone data and never run anything when tapped.");
  const widgetOptionsBox = h("div", { class: "widget-options-wrap", hidden: true });
  let widgetOptions = d.action.type === "widget" && d.action.options && typeof d.action.options === "object"
    ? structuredClone(d.action.options) : null;
  let steps = d.action.type === "macro" && Array.isArray(d.action.steps)
    ? d.action.steps.map((s) => ({
        action: { type: (s.action || s).type, value: (s.action || s).value },
        delay: Math.max(0, Math.min(5000, Number(s.delay) || 0)),
      }))
    : [];
  let toggleStates = d.action.type === "toggle" && Array.isArray(d.action.states) && d.action.states.length === 2
    ? d.action.states.map((raw) => {
        const s = raw && typeof raw === "object" ? raw : {};
        const inner = s.action && typeof s.action === "object" ? s.action : {};
        return {
          action: { type: inner.type || "media", value: inner.value || "" },
          label: s.label || "", icon: s.icon || "", color: s.color || "",
        };
      })
    : null;
  const conf = h("input", { type: "checkbox", checked: d.confirm });
  const confField = h("div", { class: "field" }, h("label", { class: "check" }, conf, "Ask before running"));

  const optionsFor = (type) => {
    if (type === "media") return MEDIA;
    if (type === "volume") return VOLUME;
    if (type === "widget") return WIDGETS;
    if (type === "app") return (S.cfg.apps || []).map((a) => [a.id, a.name]);
    if (type === "command") return (S.cfg.commands || []).map((c) => [c.id, c.name]);
    if (type === "sound") {
      if (!soundsCache) return [["", soundsLoading ? "Loading sounds…" : "No sounds found"]];
      if (!soundsCache.length) return [["", "No sounds found"]];
      return soundsCache.map((s) => [s.id, s.name]);
    }
    return [];
  };
  const pageOptions = () => {
    const currentTarget = d.action.type === "page" ? d.action.value : "";
    return (S.cfg.pages || [])
      .filter((p) => p.id !== d.page || p.id === currentTarget)
      .map((p) => [p.id, p.id === d.page ? `${p.name} (this page)` : p.name]);
  };

  function renderToggle() {
    if (!toggleStates) {
      toggleStates = [0, 1].map(() => ({
        action: { type: "media", value: "" }, label: "", icon: "", color: "",
      }));
    }
    const cards = toggleStates.map((state, i) => {
      const type = h("select", { "aria-label": `State ${i + 1} action` },
        STEP_TYPES.map(([v, t]) => h("option", { value: v, selected: state.action.type === v }, t)));
      const choice = h("select", { "aria-label": `State ${i + 1} choice` });
      const paintChoices = () => {
        const opts = optionsFor(state.action.type).filter(([v]) => v !== "");
        choice.replaceChildren(...[["", "Choose an action"], ...opts]
          .map(([v, n]) => h("option", { value: v }, n)));
        choice.value = opts.some(([v]) => v === state.action.value) ? state.action.value : "";
      };
      type.onchange = () => {
        state.action = { type: type.value, value: "" };
        renderToggle();
        if (type.value === "sound" && !soundsCache) ensureSounds().then(renderToggle);
      };
      choice.onchange = () => { state.action.value = choice.value; };
      paintChoices();
      if (state.action.type === "sound" && !soundsCache) ensureSounds().then(renderToggle);

      const labelInput = h("input", { type: "text", maxlength: 24, value: state.label,
        placeholder: "Same as button label", "aria-label": `State ${i + 1} label` });
      labelInput.oninput = () => { state.label = labelInput.value; };
      const iconInput = h("input", { type: "text", maxlength: 8, value: state.icon,
        placeholder: "Same as button icon", "aria-label": `State ${i + 1} icon` });
      iconInput.oninput = () => { state.icon = iconInput.value; };
      const colourButtons = COLORS.map((c) => {
        const swatch = h("button", { class: "swatch", type: "button", "aria-label": `State ${i + 1} colour ${c}` });
        swatch.dataset.color = c;
        swatch.style.background = c;
        return swatch;
      });
      const paintColours = () => {
        for (const swatch of colourButtons) {
          swatch.setAttribute("aria-pressed", String(swatch.dataset.color === state.color));
        }
      };
      for (const swatch of colourButtons) {
        swatch.onclick = () => {
          state.color = state.color === swatch.dataset.color ? "" : swatch.dataset.color;
          paintColours();
        };
      }
      paintColours();
      const clearColour = h("button", { class: "btn small", type: "button",
        onclick: () => { state.color = ""; paintColours(); } }, "Same as button");

      return h("div", { class: "toggle-state" },
        h("div", { class: "toggle-state-head" },
          h("strong", {}, `State ${i + 1}`),
          h("span", { class: "muted" }, i === 0 ? "before the first press" : "after the first press")),
        h("div", { class: "field" }, h("label", {}, "Label override"), labelInput),
        h("div", { class: "field" }, h("label", {}, "Icon override"), iconInput),
        h("div", { class: "field" },
          h("span", { class: "lab" }, "Colour override"),
          h("div", { class: "row-wrap" }, colourButtons, clearColour)),
        h("div", { class: "field" }, h("span", { class: "lab" }, "Action"), type, choice));
    });
    toggleBox.replaceChildren(
      h("p", { class: "helper-text" }, "The deck starts on state 1. Each press runs the other state, and every phone sees the change."),
      h("div", { class: "toggle-states" }, cards));
  }

  function renderSteps() {
    const rows = steps.map((step, i) => {
      const stepType = h("select", { "aria-label": `Step ${i + 1} action` },
        STEP_TYPES.map(([v, t]) => h("option", { value: v, selected: step.action.type === v }, t)));
      const stepVal = h("select", { "aria-label": `Step ${i + 1} choice` });
      const paintVals = () => {
        const opts = optionsFor(step.action.type);
        stepVal.replaceChildren(...opts.map(([v, n]) => h("option", { value: v }, n)));
        stepVal.value = opts.some(([v]) => v === step.action.value) ? step.action.value : (opts[0] ? opts[0][0] : "");
        step.action.value = stepVal.value;
      };
      stepType.onchange = () => {
        step.action = { type: stepType.value, value: "" };
        paintVals();
        if (step.action.type === "sound" && !soundsCache) ensureSounds().then(renderSteps);
      };
      stepVal.onchange = () => { step.action.value = stepVal.value; };
      paintVals();
      if (step.action.type === "sound" && !soundsCache) ensureSounds().then(renderSteps);

      const delay = h("input", { type: "number", min: "0", max: "5000", step: "50", value: String(step.delay),
        "aria-label": `Wait before step ${i + 1} in milliseconds` });
      delay.oninput = () => {
        const n = Number(delay.value);
        step.delay = Number.isFinite(n) ? Math.max(0, Math.min(5000, Math.round(n))) : 0;
      };
      const earlier = h("button", { class: "btn small", type: "button", disabled: i === 0,
        "aria-label": `Move step ${i + 1} earlier`,
        onclick: () => { [steps[i - 1], steps[i]] = [steps[i], steps[i - 1]]; renderSteps(); } }, "↑");
      const later = h("button", { class: "btn small", type: "button", disabled: i === steps.length - 1,
        "aria-label": `Move step ${i + 1} later`,
        onclick: () => { [steps[i + 1], steps[i]] = [steps[i], steps[i + 1]]; renderSteps(); } }, "↓");
      const del = h("button", { class: "btn small danger", type: "button", disabled: steps.length === 1,
        "aria-label": `Remove step ${i + 1}`,
        onclick: () => { steps.splice(i, 1); renderSteps(); } }, "×");
      return h("div", { class: "macro-step" },
        h("div", { class: "macro-step-head" },
          h("strong", {}, `Step ${i + 1}`),
          h("div", { class: "macro-step-tools" }, earlier, later, del)),
        h("div", { class: "field" }, h("span", { class: "lab" }, "Action"), stepType, stepVal),
        h("label", { class: "macro-delay" }, "Wait before (ms)", delay));
    });
    macroBox.replaceChildren(
      h("div", { class: "macro-steps" }, rows),
      h("div", { class: "actions" },
        h("button", { class: "btn small", type: "button", disabled: steps.length >= 10,
          onclick: () => { steps.push({ action: { type: "media", value: "play-pause" }, delay: 250 }); renderSteps(); } },
          icon("plus"), "Add step")),
      h("p", { class: "helper-text" }, "Runs these actions in order, one after another. Up to 10 steps, each with its own delay."));
  }

  const fill = () => {
    const t = typeSel.value;
    const isMacro = t === "macro", isToggle = t === "toggle";
    const isPage = t === "page", isBack = t === "page_back", isWidget = t === "widget";
    valSel.hidden = isMacro || isToggle || isBack;
    macroBox.hidden = !isMacro;
    toggleBox.hidden = !isToggle;
    widgetNote.hidden = !isWidget;
    widgetPicker.hidden = !isWidget;
    widgetOptionsBox.hidden = !isWidget;
    confField.hidden = isPage || isBack || isWidget;
    if (confField.hidden) conf.checked = false;
    if (isMacro) {
      if (!steps.length) steps.push({ action: { type: "media", value: "play-pause" }, delay: 0 });
      renderSteps();
      return;
    }
    if (isToggle) {
      renderToggle();
      return;
    }
    if (isBack) {
      valSel.replaceChildren();
      return;
    }
    if (isWidget) {
      paintWidgetChoices(t === d.action.type ? d.action.value : "");
      renderWidgetOptions();
      return;
    }
    const opts = isPage ? pageOptions() : optionsFor(t);
    valSel.replaceChildren(...opts.map(([v, n]) => h("option", { value: v }, n)));
    valSel.value = t === d.action.type && opts.some((o) => o[0] === d.action.value) ? d.action.value : (opts[0] ? opts[0][0] : "");
    widgetOptionsBox.replaceChildren();
  };
  const renderWidgetOptions = () => {
    if (typeSel.value !== "widget") { widgetOptionsBox.hidden = true; return; }
    widgetOptionsBox.hidden = false;
    widgetOptionsBox.replaceChildren(widgetOptionsEditor(valSel.value, widgetOptions, (next) => { widgetOptions = next; }));
  };
  const paintWidgetChoices = (preferred = "", selectOnChange = false) => {
    const before = valSel.value;
    const visible = WIDGETS.filter(([value]) =>
      widgetCategoryFilter === "all" || widgetCategory(value) === widgetCategoryFilter);
    const groups = widgetCategoryFilter === "all"
      ? WIDGET_CATEGORY_ORDER
          .map((category) => [WIDGET_CATEGORY_LABELS[category],
            visible.filter(([value]) => widgetCategory(value) === category)])
          .filter(([, items]) => items.length)
      : [[WIDGET_CATEGORY_LABELS[widgetCategoryFilter] || "Widgets", visible]];
    valSel.replaceChildren(...groups.map(([label, items]) =>
      h("optgroup", { label }, items.map(([value, name]) => h("option", { value }, name)))));
    const keep = preferred || before;
    if (visible.some(([value]) => value === keep)) valSel.value = keep;
    else valSel.value = visible[0] ? visible[0][0] : "";
    if (selectOnChange && valSel.value !== before) applyWidgetSelection();
  };
  const applyWidgetSelection = () => {
    const meta = WIDGETS.find(([value]) => value === valSel.value);
    if (!meta) return;
    if (!label.value.trim() || widgetNames.has(label.value.trim())) label.value = meta[1];
    if (!ico.value.trim() || Object.values(WIDGET_ICONS).includes(ico.value)) ico.value = WIDGET_ICONS[meta[0]];
    widgetOptions = null;
    renderWidgetOptions();
  };
  typeSel.onchange = () => {
    const type = typeSel.value;
    if (type === "widget") {
      widgetCategoryFilter = "all";
      for (const b of widgetCategoryButtons) b.setAttribute("aria-pressed", String(b.dataset.category === "all"));
    }
    const hadWidgetLabel = widgetNames.has(label.value.trim());
    d.action = { type, value: "" };
    if (type === "widget" && (!label.value.trim() || label.value.trim() === "New button" || hadWidgetLabel)) {
      label.value = WIDGETS[0][1];
      ico.value = WIDGET_ICONS[WIDGETS[0][0]];
    } else if (type !== "widget" && hadWidgetLabel) {
      label.value = "New button";
      ico.value = "⭐";
    }
    fill();
  };
  valSel.addEventListener("change", () => {
    if (typeSel.value !== "widget") return;
    applyWidgetSelection();
  });
  fill();

  const save = () => {
    const t = typeSel.value;
    const fallbackIcon = t === "widget" ? (WIDGET_ICONS[valSel.value] || "⭐") : "⭐";
    const nd = { ...d, label: label.value.trim(), icon: ico.value.trim() || fallbackIcon, color,
      confirm: confField.hidden ? false : conf.checked };
    if (t === "macro") {
      if (!steps.length) { toast("Add at least one step", "error"); return; }
      if (steps.some((s) => !s.action || !s.action.value)) { toast("Pick an action for every step", "error"); return; }
      nd.action = { type: "macro", steps: steps.map((s) => ({
        action: { type: s.action.type, value: s.action.value },
        delay: Math.max(0, Math.min(5000, Number(s.delay) || 0)),
      })) };
    } else if (t === "toggle") {
      if (!toggleStates || toggleStates.some((s) => !s.action || !s.action.value)) {
        toast("Choose an action for both toggle states", "error");
        return;
      }
      nd.action = { type: "toggle", states: toggleStates.map((state) => {
        const clean = { action: { type: state.action.type, value: state.action.value } };
        const stateLabel = (state.label || "").trim();
        const stateIcon = (state.icon || "").trim();
        if (stateLabel) clean.label = stateLabel;
        if (stateIcon) clean.icon = stateIcon;
        if (state.color) clean.color = state.color;
        return clean;
      }) };
    } else if (t === "page") {
      if (!valSel.value) { toast("Create another page first", "error"); return; }
      nd.action = { type: "page", value: valSel.value };
    } else if (t === "page_back") {
      nd.action = { type: "page_back" };
    } else if (t === "widget") {
      if (!valSel.value) { toast("Pick a widget", "error"); return; }
      nd.action = { type: "widget", value: valSel.value };
      const clean = widgetDefaults(valSel.value, widgetOptions);
      const base = widgetDefaults(valSel.value);
      const options = {};
      for (const key of Object.keys(clean)) {
        if (JSON.stringify(clean[key]) !== JSON.stringify(base[key])) options[key] = clean[key];
      }
      if (Object.keys(options).length) nd.action.options = options;
    } else {
      if (!valSel.value) { toast("Pick what this button does", "error"); return; }
      nd.action = { type: t, value: valSel.value };
    }
    delete nd.icon_url;
    if (iconRef.value.trim()) nd.icon_ref = iconRef.value.trim();
    else delete nd.icon_ref;
    commit((l) => { const i = l.buttons.findIndex((b) => b.id === nd.id); if (i >= 0) l.buttons[i] = nd; else l.buttons.push(nd); });
  };
  const duplicate = async () => {
    const copy = structuredClone(d);
    copy.id = uid("b");
    copy.label = `${d.label || "Button"} copy`.slice(0, 24);
    delete copy.icon_url;
    const ok = await commit((l) => {
      const at = l.buttons.findIndex((b) => b.id === d.id);
      if (at >= 0) l.buttons.splice(at + 1, 0, copy);
    });
    if (ok) openEditor(copy);
  };
  const move = (dir) => commit((l) => {
    const same = l.buttons.map((b, i) => [b, i]).filter(([b]) => b.page === d.page);
    const pos = same.findIndex(([b]) => b.id === d.id), j = pos + dir;
    if (pos < 0 || j < 0 || j >= same.length) return;
    const a = same[pos][1], b = same[j][1];
    [l.buttons[a], l.buttons[b]] = [l.buttons[b], l.buttons[a]];
  });
  const remove = async () => {
    const yes = await confirmDialog({ title: `Delete “${d.label || "this button"}”?`, body: "It will be removed from the deck.", confirmLabel: "Delete", danger: true });
    if (yes) commit((l) => { l.buttons = l.buttons.filter((b) => b.id !== d.id); });
  };

  openSheet([
    h("h2", {}, existing ? "Edit button" : "New button"),
    h("div", { class: "field" }, h("label", { for: "ed-label" }, "Label"), label),
    h("div", { class: "field" }, h("label", { for: "ed-icon" }, "Emoji fallback"), ico, emojiRow),
    h("div", { class: "field" },
      h("label", { for: "ed-icon-ref" }, "Real icon (optional)"),
      iconRef,
      iconUpload.el,
      h("p", { class: "helper-text" }, "Theme icon name, absolute image path, or an icon uploaded from this phone. Leave blank to use the app's system icon automatically.")),
    h("div", { class: "field" }, h("span", { class: "lab" }, "Colour"), h("div", { class: "row-wrap" }, swatches)),
    h("div", { class: "field" }, h("label", { for: "ed-type" }, "What it does"), typeSel, widgetPicker, valSel, macroBox, toggleBox, widgetNote, widgetOptionsBox),
    confField,
    h("div", { class: "actions" },
      h("button", { class: "btn primary", onclick: save }, "Save"),
      existing ? [h("button", { class: "btn", onclick: duplicate }, "Duplicate"),
                  h("button", { class: "btn", onclick: () => move(-1) }, "Move earlier"), h("button", { class: "btn", onclick: () => move(1) }, "Move later"),
                  h("button", { class: "btn danger", onclick: remove }, "Delete")] : [],
      h("button", { class: "btn", onclick: closeSheet }, "Cancel")),
  ], { label: existing ? "Edit button" : "New button" });
}

/* ---------- screen ---------- */
function render() {
  if (!root) return;
  // Landscape CSS hides the page rail when there is only one page. Editing brings it
  // back because that is where the "add page" control lives.
  root.dataset.editing = editing ? "1" : "0";
  const plainHead = h("div", { class: "deck-head" }, h("div", { class: "deck-title" }, h("h1", {}, "Deck")));
  if (!S.cfg) { root.dataset.pages = "0"; root.replaceChildren(plainHead, skeleton(56), skeleton(160), skeleton(180)); return; }
  const pages = S.cfg.pages || [];
  root.dataset.pages = String(pages.length);
  if (!pages.length) {
    root.replaceChildren(plainHead, h("div", { class: "card empty" },
      h("strong", {}, "No pages configured"),
      h("p", {}, "Use a ready-made starter deck, import a deck profile, or start with one blank page."),
      h("div", { class: "actions", style: "justify-content:center" },
        h("button", { class: "btn primary", onclick: openDeckTools }, "Choose a starter deck"),
        h("button", { class: "btn", onclick: addPage }, icon("plus"), "Blank page"))));
    return;
  }
  if (!pages.some((p) => p.id === S.page)) S.page = pages[0].id;
  const current = pages.find((p) => p.id === S.page) || pages[0];
  const index = pages.indexOf(current);

  const chips = pages.map((p, i) => {
    const triggers = Array.isArray(p.match) ? p.match : p.match ? [p.match] : [];
    return h("button", {
      "aria-pressed": p.id === S.page,
      title: triggers.length ? `Auto page for: ${triggers.join(", ")}` : undefined,
      onclick: () => { if (S.page !== p.id) pageFx = "next"; S.page = p.id; render(); },
    }, h("span", { class: "page-n", "aria-hidden": "true" }, String(i + 1)), p.name,
       triggers.length ? h("span", { class: "chip-dot", "aria-hidden": "true" }) : null);
  });
  if (editing) chips.push(h("button", { onclick: addPage }, icon("plus"), "Page"));
  const tiles = S.cfg.buttons.filter((b) => b.page === S.page).map((b) => {
    const tap = editing ? () => openEditor(b) : (b.action && b.action.type === "widget" ? null : tapButton);
    const tile = deckTile(b, tap);
    if (editing) attachDrag(tile, b);
    return tile;
  });
  if (editing) tiles.push(h("button", { class: "tile add", onclick: () => openEditor(null) }, h("span", { class: "ico-chip" }, "+"), h("span", { class: "lbl" }, "Add")));
  if (!tiles.length) tiles.push(h("div", { class: "card empty", style: "grid-column:1/-1" }, h("strong", {}, "No buttons on this page"), "Tap Edit, then Add."));

  const toggle = h("button", { class: "btn small" + (editing ? " primary" : ""), "aria-pressed": editing, onclick: () => { editing = !editing; render(); if (!editing) followActiveWindow(); } }, icon("edit"), h("span", { class: "btn-label" }, editing ? "Done" : "Edit deck"));
  const focus = h("button", {
    class: "btn small deck-focus-btn",
    "aria-pressed": isFocus(),
    title: isFocus() ? "Exit full-screen deck" : "Full-screen landscape deck",
    onclick: toggleFocus,
  }, icon(isFocus() ? "close" : "expand"), h("span", { class: "btn-label" }, isFocus() ? "Exit" : "Focus"));
  const tools = h("button", { class: "btn small icon-only", onclick: openDeckTools,
    title: "Deck tools: starter decks, import and export", "aria-label": "Deck tools" }, icon("gear"));
  const actions = h("div", { class: "deck-actions" }, tools, focus, toggle);
  const editbar = editing ? h("div", { class: "deck-editbar" },
    h("button", { class: "btn small", onclick: renamePage }, "Rename"),
    h("button", { class: "btn small", onclick: editTriggers }, "Triggers"),
    h("button", { class: "btn small", onclick: () => openEditor(null, "widget") }, icon("plus"), "Widget"),
    pages.length > 1 ? h("button", { class: "btn small", disabled: index === 0, title: "Move page earlier",
      "aria-label": "Move page earlier", onclick: () => movePage(-1) }, "←") : null,
    pages.length > 1 ? h("button", { class: "btn small", disabled: index === pages.length - 1,
      title: "Move page later", "aria-label": "Move page later", onclick: () => movePage(1) }, "→") : null,
    pages.length < 12 ? h("button", { class: "btn small", onclick: duplicatePage }, "Duplicate page") : null,
    pages.length > 1 ? h("button", { class: "btn small danger", onclick: deletePage }, "Delete page") : null,
    h("span", { class: "muted drag-hint" }, "Long-press a key to drag it")) : null;
  root.replaceChildren(...[
    h("div", { class: "deck-head" },
      h("div", { class: "deck-title" },
        h("h1", {}, current.name),
        h("span", { class: "deck-count" }, `${index + 1} / ${pages.length}`)),
      actions),
    deckStrip(),
    h("div", { class: "chips page-rail", role: "group", "aria-label": "Pages" }, chips),
    editbar,
    h("div", { class: "grid" + (editing ? " editing" : "") }, tiles),
  ].filter(Boolean));
  syncDisabled(root);
  const grid = root.querySelector(".grid");
  if (grid && pageFx && document.documentElement.dataset.deckMode === "dynamic") {
    const cls = pageFx === "back" ? "page-enter-back" : "page-enter-next";
    grid.classList.add(cls);
    grid.addEventListener("animationend", () => grid.classList.remove(cls), { once: true });
  }
  pageFx = "";
  scheduleFit();
}

export function initDeck() {
  render();
  window.addEventListener("resize", scheduleFit, { passive: true });
  window.addEventListener("orientationchange", scheduleFit, { passive: true });
  document.addEventListener("fullscreenchange", scheduleFit);
  if (window.ResizeObserver && root) new ResizeObserver(scheduleFit).observe(root);
  bus.on("ready", () => { lastActiveKey = ""; render(); });
  bus.on("config", () => {
    lastActiveKey = "";
    const sheet = $("#sheet");
    if (!sheet || sheet.hidden) render();
    followActiveWindow();
  });
  bus.on("state", followActiveWindow);
  bus.on("screen", (name) => { if (name !== "deck") exitFocus(); else scheduleFit(); });
  bus.on("unpaired", () => { if (isFocus()) exitFocus(); else render(); });
  // Android's back button asks the web UI to leave focus mode before restoring its chrome.
  window.addEventListener("phonedeck:exit-focus", () => { if (isFocus()) exitFocus(); });
}
