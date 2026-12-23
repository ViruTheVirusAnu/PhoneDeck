/* Settings: appearance, connection details, and full device management. */
import { $, S, ago, bus, buzz, closeSheet, confirmDialog, getAura, getDeckMode, getHapticStrength, getHaptics, getTheme, h, hapticsStatus, icon, openSheet, setAura, setDeckMode, setHapticStrength, setHaptics, setTheme, syncDisabled, textDialog, toast } from "./core.js";
import { api, unpairThisPhone } from "./conn.js";

const root = $("#screen-settings");
const THEMES = [["dark", "Dark"], ["light", "Light"], ["system", "System"], ["aura", "Aura"], ["techno", "Techno"]];
const STATUS = { online: "Connected", connecting: "Connecting…", offline: "Reconnecting…" };

let loadingDevices = false;
const row = (k, v) => h("div", { class: "row" }, h("span", { class: "k" }, k), h("span", { class: "v" }, v));
const when = (seconds) => (seconds ? new Date(seconds * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "unknown");

/* ---------- device loading & management ---------- */
async function loadDevices() {
  if (loadingDevices || S.conn !== "online") return;
  loadingDevices = true;
  try {
    const data = await api("GET", "/api/devices");
    S.devices = data.devices;
    S.canManage = data.can_manage;
    S.meId = data.you;
    const self = (data.devices || []).find((d) => d.id === S.meId);
    if (self) S.you = { ...(S.you || {}), ...self };
    render();
    bus.emit("devices_loaded");
  } catch (e) {
    // If request fails, keep existing state
  } finally {
    loadingDevices = false;
  }
}

function statusLine(d) {
  return h("div", { class: "dev-meta" },
    h("span", { class: "dot " + (d.online ? "online" : "") }),
    d.online ? "Online now" : h("span", {}, "Last seen ", h("span", { "data-seen": d.last_seen || "" }, d.last_seen ? ago(d.last_seen * 1000) : "a while ago")),
    d.last_ip ? h("span", {}, "· " + d.last_ip) : null);
}

function deviceCard(d) {
  const mine = d.id === S.meId;
  return h("button", { class: "dev", onclick: () => openDevice(d), "aria-label": `${d.name}${mine ? ", this phone" : ""}` },
    h("div", { class: "avatar" }, icon("devices")),
    h("div", { class: "dev-main" },
      h("div", { class: "dev-name" }, h("span", {}, d.name), mine ? h("span", { class: "badge" }, "This phone") : null),
      statusLine(d)),
    icon("chevron", "chev"));
}

function openDevice(d) {
  const mine = d.id === S.meId;
  const input = h("input", { type: "text", maxlength: 40, value: d.name, id: "dev-name" });
  const rename = async () => {
    const name = input.value.trim();
    if (!name || name === d.name) { closeSheet(); return; }
    try {
      await api("PATCH", `/api/devices/${encodeURIComponent(d.id)}`, { name });
      closeSheet();
      toast("Renamed", "success");
      loadDevices();
    } catch (e) { toast(e.message, "error"); }
  };
  const revoke = async () => {
    const yes = await confirmDialog({
      title: mine ? "Unpair this phone?" : `Revoke “${d.name}”?`,
      body: mine ? "This phone will stop working until you pair it again with a new code from the laptop."
                 : "It is disconnected right away and needs a new pairing code to connect again.",
      confirmLabel: mine ? "Unpair" : "Revoke", danger: true });
    if (!yes) return;
    if (mine) { await unpairThisPhone(); return; }
    try {
      await api("DELETE", `/api/devices/${encodeURIComponent(d.id)}`);
      closeSheet();
      toast(`“${d.name}” was revoked`, "success");
      loadDevices();
    } catch (e) { toast(e.message, "error"); }
  };
  openSheet([
    h("h2", {}, d.name),
    h("div", { class: "field" }, h("label", { for: "dev-name" }, "Name"), input),
    h("div", { class: "rows", style: "margin-bottom:14px" },
      row("Status", d.online ? "Online now" : "Offline"),
      row("Last seen", d.last_seen ? ago(d.last_seen * 1000) : "unknown"),
      row("Address", d.last_ip || "unknown"),
      row("Paired", when(d.created)),
      row("Permissions", (d.caps || []).join(", "))),
    h("div", { class: "actions" },
      h("button", { class: "btn primary", onclick: rename }, "Save name"),
      h("button", { class: "btn danger", onclick: revoke }, mine ? "Unpair this phone" : "Revoke access"),
      h("button", { class: "btn", onclick: closeSheet }, "Close")),
  ], { label: `Device ${d.name}` });
}

function laptopInstructions() {
  openSheet([
    h("h2", {}, "Pair a new device"),
    h("ol", { class: "steps" },
      h("li", {}, "Connect the new phone to the ", h("b", {}, "same Wi-Fi"), " as your laptop."),
      h("li", {}, "On the laptop, open a terminal and run ", h("code", {}, "phonedeck pair"), "."),
      h("li", {}, "On the new phone open ", h("b", {}, location.origin), " in Chrome and enter the 6-digit code.")),
    h("p", {}, "To create codes from this phone instead, allow it once on the laptop: ", h("code", {}, `phonedeck allow ${S.meId || "<id>"} manage`)),
    h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: closeSheet }, "Done")),
  ], { label: "Pair a new device" });
}

async function pairNew() {
  buzz();
  if (!S.canManage) { laptopInstructions(); return; }
  let info;
  try { info = await api("POST", "/api/devices/pairing-code"); } catch (e) { toast(e.message, "error"); return; }
  showCode(info);
}

function showCode(info) {
  const expiresAt = Date.now() + info.expires_in * 1000;
  const before = (S.devices || []).length;
  const timerText = h("p", { class: "muted", style: "text-align:center" });
  const again = h("button", { class: "btn", hidden: true, onclick: pairNew }, icon("refresh"), "New code");
  const tick = () => {
    const left = Math.max(0, Math.round((expiresAt - Date.now()) / 1000));
    timerText.textContent = left ? `Expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "This code has expired.";
    again.hidden = left > 0;
  };
  const interval = setInterval(tick, 1000);
  tick();
  const stopListening = bus.on("devices_loaded", () => {
    if ((S.devices || []).length > before) { closeSheet(); toast("New phone paired", "success"); }
  });
  openSheet([
    h("h2", {}, "Pair a new device"),
    h("div", { class: "code-box", role: "group", "aria-label": `Pairing code ${info.code.split("").join(" ")}`,
      "aria-live": "polite" }, `${info.code.slice(0, 3)} ${info.code.slice(3)}`),
    timerText,
    h("p", { class: "muted", style: "text-align:center; font-size:14px" }, "On the new phone, open PhoneDeck and enter this code."),
    h("div", { class: "actions" }, again, h("button", { class: "btn", onclick: closeSheet }, "Done")),
  ], { label: "Pair a new device", onClose: () => { clearInterval(interval); stopListening(); } });
}

async function renameSelf() {
  const myDevice = (S.devices || []).find((d) => d.id === S.meId) || S.you;
  const currentName = myDevice ? myDevice.name : "";
  const name = await textDialog({
    title: "Rename this phone",
    label: "Phone name",
    value: currentName,
    maxlength: 40,
    confirmLabel: "Save",
  });
  if (!name || name === currentName) return;
  try {
    await api("PATCH", `/api/devices/${encodeURIComponent(S.meId)}`, { name });
    if (S.you) S.you.name = name;
    toast("Renamed", "success");
    loadDevices();
  } catch (e) {
    toast(e.message, "error");
  }
}

async function toggleFullscreen() {
  try {
    if (document.fullscreenElement) {
      if (document.exitFullscreen) await document.exitFullscreen();
    } else if (document.documentElement.requestFullscreen) {
      await document.documentElement.requestFullscreen();
    } else {
      toast("Full screen is not available in this browser", "error");
    }
  } catch {
    toast("Full screen was blocked by the browser", "error");
  }
}

async function unpair() {
  const yes = await confirmDialog({
    title: "Unpair this phone?",
    body: "This phone will stop working until you pair it again with a new code from the laptop.",
    confirmLabel: "Unpair",
    danger: true,
  });
  if (yes) unpairThisPhone();
}

/* ---------- screen rendering ---------- */
function auraCard() {
  const aura = getAura();
  const toggle = () => {
    const on = !getAura();
    setAura(on);
    buzz(on ? "aura" : "tap");
    toast(on ? "Aura mode on" : "Aura mode off", on ? "success" : "info");
  };
  return h("div", { class: "card aura-card" + (aura ? " is-on" : "") },
    h("span", { class: "aura-orb", "aria-hidden": "true" }, icon("spark")),
    h("div", { class: "aura-copy" },
      h("strong", {}, "Aura mode"),
      h("span", { class: "muted" }, "A live aurora interface that reacts to laptop load and playback. It runs only on this phone.")),
    h("button", { class: "aura-switch", type: "button", role: "switch", "aria-checked": String(aura),
      "aria-label": "Aura mode", onclick: toggle },
      h("span", { class: "aura-knob", "aria-hidden": "true" })));
}

function previewHaptics() {
  const support = hapticsStatus();
  if (!getHaptics()) { toast("Turn haptics on first", "info"); return; }
  if (support === "app-update") { toast("The installed Android app needs the next build for vibration", "error"); return; }
  if (support === "none") { toast("This browser cannot vibrate", "error"); return; }
  buzz("tap");
  toast("Haptic preview sent", "info");
}

function render() {
  if (!root) return;
  const theme = getTheme();
  const themeValue = getAura() ? "aura" : theme;
  const deckMode = getDeckMode();
  const haptics = getHaptics();
  const strength = getHapticStrength();
  const support = hapticsStatus();
  const hapticsReady = document.documentElement.dataset.hapticsBound === "1";
  const hapticsNote = !hapticsReady ? "Tap feedback did not start. Reload the page once."
    : support === "native" ? "Using the Android app's native haptics."
    : support === "app-update" ? "This installed Android app needs the next build before vibration works."
    : support === "web" ? "Using this browser's vibration API. If nothing happens, check the phone's vibration settings."
    : "This browser does not expose a vibration API.";
  const myDevice = (S.devices || []).find((d) => d.id === S.meId) || S.you;
  const myName = myDevice ? myDevice.name : (S.you ? S.you.name : "—");
  const myCaps = myDevice && myDevice.caps ? myDevice.caps.join(", ") : (S.you && S.you.caps ? S.you.caps.join(", ") : "deck");

  // Paired devices section
  let pairedDevicesContent;
  if (S.canManage) {
    const others = (S.devices || []).filter((d) => d.id !== S.meId);
    pairedDevicesContent = [
      others.length
        ? h("div", { class: "list" }, others.map(deviceCard))
        : h("div", { class: "card empty" }, h("strong", {}, "No other phones"), "Pair another phone to control this laptop from it too."),
      h("button", { class: "btn primary block", style: "margin-top:12px", onclick: pairNew, "data-need": "conn" }, icon("plus"), "Pair a new device"),
    ];
  } else {
    pairedDevicesContent = [
      h("div", { class: "card info" },
        h("div", { style: "display:flex; gap:12px; align-items:flex-start" },
          icon("devices"),
          h("div", {},
            h("p", { style: "font-weight:600; margin:0 0 6px" }, "Managing other phones"),
            h("p", { class: "muted", style: "margin:0 0 8px; font-size:13px" }, "Other paired phones aren't shown here. To list and revoke them from this phone, allow it once on your laptop:"),
            h("p", { style: "margin:0" }, h("code", {}, `phonedeck allow ${S.meId || "<id>"} manage`))))),
      h("button", { class: "btn primary block", style: "margin-top:12px", onclick: pairNew }, icon("plus"), "Pair a new device"),
    ];
  }

  root.replaceChildren(
    h("div", { class: "screen-head" }, h("h1", {}, "Settings")),

    // Card 1: This phone
    h("section", { class: "settings-section settings-phone" },
      h("div", { class: "sec" }, h("h2", {}, "This phone")),
      h("div", { class: "card rows" },
        row("Name", myName),
        row("Device ID", S.meId ? h("code", {}, S.meId) : "—"),
        row("Permissions", myCaps)),
      h("div", { class: "actions", style: "margin-top:12px" },
        h("button", { class: "btn small", onclick: renameSelf, "data-need": "conn" }, icon("edit"), "Rename"),
        h("button", { class: "btn small", onclick: toggleFullscreen }, "Full screen"),
        h("button", { class: "btn small danger", onclick: unpair }, "Unpair"))),

    // Card 2: Paired devices
    h("section", { class: "settings-section settings-devices" },
      h("div", { class: "sec" }, h("h2", {}, "Paired devices")),
      ...pairedDevicesContent),

    // Card 3: Appearance
    h("section", { class: "settings-section settings-appearance" },
      h("div", { class: "sec" }, h("h2", {}, "Appearance")),
      h("div", { class: "card row theme-row" },
        h("span", { class: "row-label" }, "Theme"),
        h("div", { class: "seg", role: "group", "aria-label": "Theme" },
          THEMES.map(([v, t]) => h("button", {
            "aria-pressed": v === themeValue,
            onclick: () => (v === "aura" ? setAura(true) : setTheme(v)),
          }, t)))),
      h("div", { class: "card deck-mode-card" },
        h("div", { class: "row" },
          h("span", { class: "row-label" }, "Deck style"),
          h("div", { class: "seg", role: "group", "aria-label": "Deck style" },
            [["classic", "Classic"], ["dynamic", "Dynamic"]].map(([v, label]) => h("button", {
              "aria-pressed": deckMode === v,
              onclick: () => setDeckMode(v),
            }, label)))),
        h("span", { class: "muted deck-mode-note" },
          deckMode === "dynamic"
            ? "Tactile hardware keys, spring release and live category feedback. Theme colours stay as selected."
            : "Flat, calm keys with the current theme. Dynamic adds depth and tactile motion.")),
      h("div", { class: "card haptics-card" },
        h("div", { class: "row" },
          h("span", { class: "row-label" }, "Haptics"),
          h("div", { class: "row-wrap" },
            h("button", { class: "btn small", "data-no-haptic": true, onclick: previewHaptics }, "Preview"),
            h("div", { class: "seg", role: "group", "aria-label": "Haptics" },
              h("button", { "aria-pressed": haptics, onclick: () => { setHaptics(true); buzz("tap"); } }, "On"),
              h("button", { "aria-pressed": !haptics, onclick: () => setHaptics(false) }, "Off")))),
        h("div", { class: "row" },
          h("span", { class: "row-label" }, "Strength"),
          h("div", { class: "seg", role: "group", "aria-label": "Haptic strength" },
            [["light", "Light"], ["normal", "Normal"], ["strong", "Strong"]].map(([value, label]) =>
              h("button", { "aria-pressed": strength === value, onclick: () => { setHapticStrength(value); buzz("tap"); } }, label)))),
        h("span", { class: "muted haptics-note" }, hapticsNote)),
      auraCard()),

    // Card 4: Connection & System
    h("section", { class: "settings-section settings-system" },
      h("div", { class: "sec" }, h("h2", {}, "Connection & System")),
      h("div", { class: "card rows" },
        row("Laptop", S.host || "—"),
        row("Status", h("div", { style: "display:inline-flex; align-items:center; gap:6px" }, h("span", { class: "dot " + (S.conn === "online" ? "online" : "") }), STATUS[S.conn] || S.conn)),
        row("Last sync", h("span", { "data-sync": "" }, S.lastSync ? "just now" : "waiting…")),
        row("Address", location.host),
        row("Protocol", S.protocol ? `v${S.protocol}` : "—"),
        row("PhoneDeck", S.version || "—"))));

  syncDisabled(root);
}

export function initSettings() {
  render();
  loadDevices();
  bus.on("ready", () => { render(); loadDevices(); });
  bus.on("conn", () => { render(); if (S.conn === "online") loadDevices(); });
  bus.on("theme", render);
  bus.on("deckmode", render);
  bus.on("haptics", render);
  bus.on("unpaired", () => { S.devices = null; render(); });
  bus.on("devices_loaded", render);
  bus.on("screen", (screen) => { if (screen === "settings") loadDevices(); });
}
