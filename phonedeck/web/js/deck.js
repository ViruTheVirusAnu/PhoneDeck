/* Deck: Stream deck button matrix, multi-page selector, and button editor. */
import { $, S, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, rand, skeleton, syncDisabled, textDialog, toast } from "./core.js";
import { api } from "./conn.js";
import { deckStrip, deckTile } from "./widgets.js";

const root = $("#screen-deck");
const COLORS = ["#62a8ff", "#8a7dff", "#ff7aa8", "#7bd88f", "#f0b24a", "#ff7a7a", "#4fd1c5", "#cfd8e3"];
const EMOJI = ["⏯️", "⏭️", "⏮️", "🔊", "🔇", "🎵", "🎮", "💬", "🦊", "💻", "⌨️", "📁", "🔒", "🔔", "⭐", "🚀"];
const MEDIA = [["play-pause", "Play / Pause"], ["next", "Next track"], ["previous", "Previous track"], ["stop", "Stop"]];
const VOLUME = [["up", "Volume up"], ["down", "Volume down"], ["mute", "Mute / unmute"]];
const TYPES = [["media", "Media"], ["volume", "Volume"], ["app", "Open an app"], ["command", "Run a saved command"],
  ["macro", "Multi-action sequence"]];
const STEP_TYPES = [["media", "Media"], ["volume", "Volume"], ["app", "Open an app"], ["command", "Run a saved command"],
  ["sound", "Play a sound"]];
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

/* ---------- landscape focus mode: the phone becomes a full-screen key matrix ---------- */
const FOCUS_CLASS = "deck-focus";
const isFocus = () => document.body.classList.contains(FOCUS_CLASS);

/* ---------- layout: choose the column count that makes the keys fill the screen ---------- */
let fitFrame = 0;
function fitGrid() {
  const grid = root?.querySelector(".grid");
  if (!grid || !grid.querySelector(".tile")) return;
  const rect = grid.getBoundingClientRect();
  if (rect.width < 80 || rect.height < 80) return;
  const gap = parseFloat(getComputedStyle(grid).columnGap) || 8;
  const count = grid.querySelectorAll(".tile").length;
  const landscape = window.matchMedia("(orientation: landscape)").matches;
  let cols;
  if (isFocus() && landscape && rect.width >= 640) {
    cols = 8;                                   // the documented landscape key matrix
  } else {
    const byWidth = Math.max(2, Math.floor((rect.width + gap) / (64 + gap)));
    const ideal = Math.round(Math.sqrt(count * rect.width / Math.max(1, rect.height)));
    cols = Math.max(2, Math.min(8, byWidth, ideal));
  }
  const rows = Math.ceil(count / cols);
  const minRow = 64;
  const maxRow = 200;
  const rowH = (rect.height - (rows - 1) * gap) / rows;
  grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
  grid.dataset.cols = String(cols);
  if (rowH < minRow) {
    grid.dataset.fit = "scroll";
    grid.style.gridTemplateRows = "";
    grid.style.gridAutoRows = `${minRow}px`;
    grid.style.alignContent = "start";
  } else if (rowH > maxRow) {
    grid.dataset.fit = "fill";
    grid.style.gridTemplateRows = `repeat(${rows}, ${maxRow}px)`;
    grid.style.gridAutoRows = "";
    grid.style.alignContent = "center";
  } else {
    grid.dataset.fit = "fill";
    grid.style.gridTemplateRows = `repeat(${rows}, minmax(0, 1fr))`;
    grid.style.gridAutoRows = "";
    grid.style.alignContent = "stretch";
  }
}
function scheduleFit() {
  if (fitFrame) return;
  fitFrame = requestAnimationFrame(() => { fitFrame = 0; fitGrid(); });
}

function exitFocus() {
  if (!isFocus()) return;
  document.body.classList.remove(FOCUS_CLASS);
  try { screen.orientation?.unlock?.(); } catch { /* orientation lock is optional */ }
  try {
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
  } catch { /* already out of fullscreen */ }
  render();
  scheduleFit();
}

async function enterFocus() {
  document.body.classList.add(FOCUS_CLASS);
  render();
  try {
    if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
    }
  } catch { /* the focus layout still works without fullscreen */ }
  try { await screen.orientation?.lock?.("landscape"); } catch { /* iOS or a rotation lock */ }
  scheduleFit();
  if (window.matchMedia("(orientation: portrait)").matches) {
    toast("Rotate your phone sideways for the full 8-column deck");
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
  const yes = await confirmDialog({ title: `Delete “${page.name}”?`, body: "The page and every button on it will be removed.", confirmLabel: "Delete page", danger: true });
  if (yes) commit((l) => { l.pages = l.pages.filter((p) => p.id !== page.id); l.buttons = l.buttons.filter((b) => b.page !== page.id); });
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
  if (hit && hit.id !== S.page) { S.page = hit.id; render(); }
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
function openEditor(existing) {
  const d = existing ? structuredClone(existing)
    : { id: "b_" + rand(), page: S.page, label: "New button", icon: "⭐", color: COLORS[0], confirm: false, action: { type: "media", value: "play-pause" } };
  let color = d.color;

  const label = h("input", { type: "text", maxlength: 24, value: d.label, id: "ed-label" });
  const ico = h("input", { type: "text", maxlength: 8, value: d.icon, id: "ed-icon" });
  const emojiRow = h("div", { class: "row-wrap" }, EMOJI.map((e) => h("button", { class: "emoji", "aria-label": `Use ${e}`, onclick: () => { ico.value = e; } }, e)));
  const iconRef = h("input", { type: "text", maxlength: 512, value: d.icon_ref || "", id: "ed-icon-ref", placeholder: "e.g. firefox or /path/to/icon.png" });
  const swatches = COLORS.map((c) => {
    const s = h("button", { class: "swatch", "aria-label": `Colour ${c}`, "aria-pressed": c === color,
      onclick: () => { color = c; swatches.forEach((x) => x.setAttribute("aria-pressed", String(x === s))); } });
    s.style.background = c;
    return s;
  });
  const typeSel = h("select", { id: "ed-type" }, TYPES.map(([v, t]) => h("option", { value: v, selected: d.action.type === v }, t)));
  const valSel = h("select", { "aria-label": "Which one" });
  const macroBox = h("div", { class: "macro-builder", hidden: true });
  let steps = d.action.type === "macro" && Array.isArray(d.action.steps)
    ? d.action.steps.map((s) => ({
        action: { type: (s.action || s).type, value: (s.action || s).value },
        delay: Math.max(0, Math.min(5000, Number(s.delay) || 0)),
      }))
    : [];

  const optionsFor = (type) => {
    if (type === "media") return MEDIA;
    if (type === "volume") return VOLUME;
    if (type === "app") return (S.cfg.apps || []).map((a) => [a.id, a.name]);
    if (type === "command") return (S.cfg.commands || []).map((c) => [c.id, c.name]);
    if (type === "sound") {
      if (!soundsCache) return [["", soundsLoading ? "Loading sounds…" : "No sounds found"]];
      if (!soundsCache.length) return [["", "No sounds found"]];
      return soundsCache.map((s) => [s.id, s.name]);
    }
    return [];
  };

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
    const isMacro = t === "macro";
    valSel.hidden = isMacro;
    macroBox.hidden = !isMacro;
    if (isMacro) {
      if (!steps.length) steps.push({ action: { type: "media", value: "play-pause" }, delay: 0 });
      renderSteps();
      return;
    }
    const opts = optionsFor(t);
    valSel.replaceChildren(...opts.map(([v, n]) => h("option", { value: v }, n)));
    valSel.value = t === d.action.type && opts.some((o) => o[0] === d.action.value) ? d.action.value : (opts[0] ? opts[0][0] : "");
  };
  typeSel.onchange = () => { d.action = { type: typeSel.value, value: "" }; fill(); };
  fill();
  const conf = h("input", { type: "checkbox", checked: d.confirm });

  const save = () => {
    const nd = { ...d, label: label.value.trim(), icon: ico.value.trim() || "⭐", color, confirm: conf.checked };
    if (typeSel.value === "macro") {
      if (!steps.length) { toast("Add at least one step", "error"); return; }
      if (steps.some((s) => !s.action || !s.action.value)) { toast("Pick an action for every step", "error"); return; }
      nd.action = { type: "macro", steps: steps.map((s) => ({
        action: { type: s.action.type, value: s.action.value },
        delay: Math.max(0, Math.min(5000, Number(s.delay) || 0)),
      })) };
    } else {
      if (!valSel.value) { toast("Pick what this button does", "error"); return; }
      nd.action = { type: typeSel.value, value: valSel.value };
    }
    delete nd.icon_url;
    if (iconRef.value.trim()) nd.icon_ref = iconRef.value.trim();
    else delete nd.icon_ref;
    commit((l) => { const i = l.buttons.findIndex((b) => b.id === nd.id); if (i >= 0) l.buttons[i] = nd; else l.buttons.push(nd); });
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
      h("p", { class: "helper-text" }, "Theme icon name or absolute image path. Leave blank to use the app's system icon automatically.")),
    h("div", { class: "field" }, h("span", { class: "lab" }, "Colour"), h("div", { class: "row-wrap" }, swatches)),
    h("div", { class: "field" }, h("label", { for: "ed-type" }, "What it does"), typeSel, valSel, macroBox),
    h("div", { class: "field" }, h("label", { class: "check" }, conf, "Ask before running")),
    h("div", { class: "actions" },
      h("button", { class: "btn primary", onclick: save }, "Save"),
      existing ? [h("button", { class: "btn", onclick: () => move(-1) }, "Move earlier"), h("button", { class: "btn", onclick: () => move(1) }, "Move later"),
                  h("button", { class: "btn danger", onclick: remove }, "Delete")] : [],
      h("button", { class: "btn", onclick: closeSheet }, "Cancel")),
  ], { label: existing ? "Edit button" : "New button" });
}

/* ---------- screen ---------- */
function render() {
  if (!root) return;
  const plainHead = h("div", { class: "deck-head" }, h("div", { class: "deck-title" }, h("h1", {}, "Deck")));
  if (!S.cfg) { root.replaceChildren(plainHead, skeleton(56), skeleton(160), skeleton(180)); return; }
  const pages = S.cfg.pages || [];
  if (!pages.length) {
    root.replaceChildren(plainHead, h("div", { class: "card empty" }, h("strong", {}, "No pages configured"), "Add a page to start building your deck."));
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
      onclick: () => { S.page = p.id; render(); },
    }, h("span", { class: "page-n", "aria-hidden": "true" }, String(i + 1)), p.name,
       triggers.length ? h("span", { class: "chip-dot", "aria-hidden": "true" }) : null);
  });
  if (editing) chips.push(h("button", { onclick: addPage }, icon("plus"), "Page"));
  const tiles = S.cfg.buttons.filter((b) => b.page === S.page).map((b) => {
    const tile = deckTile(b, editing ? () => openEditor(b) : undefined);
    if (editing) attachDrag(tile, b);
    return tile;
  });
  if (editing) tiles.push(h("button", { class: "tile add", onclick: () => openEditor(null) }, h("span", { class: "ico-chip" }, "+"), h("span", { class: "lbl" }, "Add")));
  if (!tiles.length) tiles.push(h("div", { class: "card empty", style: "grid-column:1/-1" }, h("strong", {}, "No buttons on this page"), "Tap Edit, then Add."));

  const toggle = h("button", { class: "btn small" + (editing ? " primary" : ""), "aria-pressed": editing, onclick: () => { editing = !editing; render(); if (!editing) followActiveWindow(); } }, icon("edit"), editing ? "Done" : "Edit deck");
  const focus = h("button", {
    class: "btn small",
    "aria-pressed": isFocus(),
    title: isFocus() ? "Exit full-screen deck" : "Full-screen landscape deck",
    onclick: toggleFocus,
  }, icon(isFocus() ? "close" : "expand"), isFocus() ? "Exit" : "Focus");
  const actions = h("div", { class: "deck-actions" }, focus, toggle);
  const editbar = editing ? h("div", { class: "deck-editbar" },
    h("button", { class: "btn small", onclick: renamePage }, "Rename"),
    h("button", { class: "btn small", onclick: editTriggers }, "Triggers"),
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
}
