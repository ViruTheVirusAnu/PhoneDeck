/* Controls: media, volume, and your own buttons (with the deck editor). */
import { $, S, bus, closeSheet, confirmDialog, h, icon, openSheet, rand, section, skeleton, syncDisabled, textDialog, toast } from "./core.js";
import { api } from "./conn.js";
import { deckTile, mediaCard, volumeCard } from "./widgets.js";

const root = $("#screen-controls");
const COLORS = ["#62a8ff", "#8a7dff", "#ff7aa8", "#7bd88f", "#f0b24a", "#ff7a7a", "#4fd1c5", "#cfd8e3"];
const EMOJI = ["⏯️", "⏭️", "⏮️", "🔊", "🔇", "🎵", "🎮", "💬", "🦊", "💻", "⌨️", "📁", "🔒", "🔔", "⭐", "🚀"];
const MEDIA = [["play-pause", "Play / Pause"], ["next", "Next track"], ["previous", "Previous track"], ["stop", "Stop"]];
const VOLUME = [["up", "Volume up"], ["down", "Volume down"], ["mute", "Mute / unmute"]];
const TYPES = [["media", "Media"], ["volume", "Volume"], ["app", "Open an app"], ["command", "Run a saved command"]];
let editing = false;

/* ---------- saving: the laptop validates everything and checks we edited the latest version ---------- */
async function commit(mutator) {
  const layout = { rev: S.cfg.rev, pages: structuredClone(S.cfg.pages), buttons: structuredClone(S.cfg.buttons) };
  mutator(layout);
  try {
    S.cfg = (await api("PUT", "/api/layout", layout)).config;
    closeSheet();
    bus.emit("config");                                    // every screen that shows the deck re-renders
    return true;
  } catch (e) {
    if (e.status === 409 && e.data && e.data.config) {      // someone else changed the deck: show theirs, let the user retry
      S.cfg = e.data.config;
      closeSheet();
      bus.emit("config");
    }
    toast(e.message, "error");
    return false;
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
  const name = await textDialog({ title: "Rename page", label: "Page name", value: current.name, maxlength: 24 });
  if (name) commit((l) => { l.pages.find((p) => p.id === S.page).name = name; });
}
async function deletePage() {
  const page = S.cfg.pages.find((p) => p.id === S.page);
  const yes = await confirmDialog({ title: `Delete “${page.name}”?`, body: "The page and every button on it will be removed.", confirmLabel: "Delete page", danger: true });
  if (yes) commit((l) => { l.pages = l.pages.filter((p) => p.id !== page.id); l.buttons = l.buttons.filter((b) => b.page !== page.id); });
}

/* ---------- button editor ---------- */
function openEditor(existing) {
  const d = existing ? structuredClone(existing)
    : { id: "b_" + rand(), page: S.page, label: "New button", icon: "⭐", color: COLORS[0], confirm: false, action: { type: "media", value: "play-pause" } };
  let color = d.color;

  const label = h("input", { type: "text", maxlength: 24, value: d.label, id: "ed-label" });
  const ico = h("input", { type: "text", maxlength: 8, value: d.icon, id: "ed-icon" });
  const emojiRow = h("div", { class: "row-wrap" }, EMOJI.map((e) => h("button", { class: "emoji", "aria-label": `Use ${e}`, onclick: () => { ico.value = e; } }, e)));
  const swatches = COLORS.map((c) => {
    const s = h("button", { class: "swatch", "aria-label": `Colour ${c}`, "aria-pressed": c === color,
      onclick: () => { color = c; swatches.forEach((x) => x.setAttribute("aria-pressed", String(x === s))); } });
    s.style.background = c;
    return s;
  });
  const typeSel = h("select", { id: "ed-type" }, TYPES.map(([v, t]) => h("option", { value: v, selected: d.action.type === v }, t)));
  const valSel = h("select", { "aria-label": "Which one" });
  const fill = () => {
    const t = typeSel.value;
    const opts = t === "media" ? MEDIA : t === "volume" ? VOLUME : t === "app" ? S.cfg.apps.map((a) => [a.id, a.name]) : S.cfg.commands.map((c) => [c.id, c.name]);
    valSel.replaceChildren(...opts.map(([v, n]) => h("option", { value: v }, n)));
    valSel.value = t === d.action.type && opts.some((o) => o[0] === d.action.value) ? d.action.value : (opts[0] ? opts[0][0] : "");
  };
  typeSel.onchange = () => { d.action = { type: typeSel.value, value: "" }; fill(); };
  fill();
  const conf = h("input", { type: "checkbox", checked: d.confirm });

  const save = () => {
    if (!valSel.value) { toast("Pick what this button does", "error"); return; }
    const nd = { ...d, label: label.value.trim(), icon: ico.value.trim() || "⭐", color, confirm: conf.checked, action: { type: typeSel.value, value: valSel.value } };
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
    else openEditor(existing);
  };

  openSheet([
    h("h2", {}, existing ? "Edit button" : "New button"),
    h("div", { class: "field" }, h("label", { for: "ed-label" }, "Label"), label),
    h("div", { class: "field" }, h("label", { for: "ed-icon" }, "Icon (any emoji)"), ico, emojiRow),
    h("div", { class: "field" }, h("span", { class: "lab" }, "Colour"), h("div", { class: "row-wrap" }, swatches)),
    h("div", { class: "field" }, h("label", { for: "ed-type" }, "What it does"), typeSel, valSel),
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
  const head = h("div", { class: "screen-head" }, h("h1", {}, "Controls"), h("p", {}, "Media, volume and your own buttons."));
  if (!S.cfg) { root.replaceChildren(head, skeleton(160), skeleton(110), skeleton(180)); return; }
  const pages = S.cfg.pages;
  if (!pages.some((p) => p.id === S.page)) S.page = pages[0].id;

  const chips = pages.map((p) => h("button", { "aria-pressed": p.id === S.page, onclick: () => { S.page = p.id; render(); } }, p.name));
  if (editing) chips.push(h("button", { onclick: addPage }, icon("plus"), "Page"));
  const tiles = S.cfg.buttons.filter((b) => b.page === S.page).map((b) => deckTile(b, editing ? () => openEditor(b) : undefined));
  if (editing) tiles.push(h("button", { class: "tile add", onclick: () => openEditor(null) }, h("span", { class: "ico-chip" }, "+"), h("span", { class: "lbl" }, "Add button")));
  if (!tiles.length) tiles.push(h("div", { class: "card empty", style: "grid-column:1/-1" }, h("strong", {}, "No buttons on this page"), "Tap Edit, then Add button."));

  const toggle = h("button", { class: "btn small" + (editing ? " primary" : ""), "aria-pressed": editing, onclick: () => { editing = !editing; render(); } }, icon("edit"), editing ? "Done" : "Edit");
  root.replaceChildren(
    head,
    section("Media", mediaCard(true)),
    section("Volume", volumeCard(true)),
    h("section", {},
      h("div", { class: "sec" }, h("h2", {}, "Your buttons"), toggle),
      h("div", { class: "chips", role: "group", "aria-label": "Pages" }, chips),
      editing ? h("div", { class: "actions", style: "margin:0 0 10px" },
        h("button", { class: "btn small", onclick: renamePage }, "Rename page"),
        pages.length > 1 ? h("button", { class: "btn small danger", onclick: deletePage }, "Delete page") : null) : null,
      h("div", { class: "grid" + (editing ? " editing" : "") }, tiles)));
  syncDisabled(root);
}

export function initControls() {
  render();
  bus.on("ready", render);
  bus.on("config", () => { if ($("#sheet").hidden) render(); });
  bus.on("unpaired", render);
}
