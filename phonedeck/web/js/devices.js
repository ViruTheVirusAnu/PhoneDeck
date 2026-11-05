/* Devices: which phones can control this laptop, and who may change that.
   Least privilege: every phone can see and manage itself. Seeing or revoking OTHER phones, and creating pairing codes,
   needs the "manage" permission, which can only be granted from the laptop. Tokens and secrets never reach this screen. */
import { $, S, ago as agoMs, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, skeleton, toast } from "./core.js";
import { api, unpairThisPhone } from "./conn.js";

const root = $("#screen-devices");
let loading = false, stale = true, failed = "";

const isActive = () => S.screen === "devices";
const when = (seconds) => (seconds ? new Date(seconds * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "unknown");

async function load() {
  if (loading || S.conn !== "online") return;
  loading = true;
  stale = false;
  try {
    const data = await api("GET", "/api/devices");
    S.devices = data.devices;
    S.canManage = data.can_manage;
    S.meId = data.you;
    failed = "";
    render();
    bus.emit("devices_loaded");
  } catch (e) {
    failed = e.message;
    render();
  } finally {
    loading = false;
    if (stale && isActive()) load();                 // something changed while we were loading
  }
}

function statusLine(d) {
  return h("div", { class: "dev-meta" },
    h("span", { class: "dot " + (d.online ? "online" : "") }),
    d.online ? "Online now" : h("span", {}, "Last seen ", h("span", { "data-seen": d.last_seen || "" }, d.last_seen ? ago(d.last_seen) : "a while ago")),
    d.last_ip ? h("span", {}, "· " + d.last_ip) : null);
}
const ago = (seconds) => agoMs(seconds * 1000);

function deviceCard(d) {
  const mine = d.id === S.meId;
  return h("button", { class: "dev", onclick: () => openDevice(d), "aria-label": `${d.name}${mine ? ", this phone" : ""}` },
    h("div", { class: "avatar" }, icon("devices")),
    h("div", { class: "dev-main" },
      h("div", { class: "dev-name" }, h("span", {}, d.name), mine ? h("span", { class: "badge" }, "This phone") : null),
      statusLine(d)),
    icon("chevron", "chev"));
}

function render() {
  const head = h("div", { class: "screen-head" }, h("h1", {}, "Devices"), h("p", {}, `Phones that can control ${S.host || "your laptop"}.`));
  if (failed && !S.devices) {
    root.replaceChildren(head, h("div", { class: "card empty" }, h("strong", {}, "Couldn't load devices"), failed,
      h("div", { class: "actions", style: "justify-content:center" }, h("button", { class: "btn", onclick: load }, icon("refresh"), "Try again"))));
    return;
  }
  if (!S.devices) { root.replaceChildren(head, skeleton(72), skeleton(72)); return; }

  const me = S.devices.find((d) => d.id === S.meId);
  const others = S.devices.filter((d) => d.id !== S.meId);
  const parts = [head, h("div", { class: "list" }, me ? deviceCard(me) : null)];
  if (S.canManage) {
    parts.push(h("section", {}, h("div", { class: "sec" }, h("h2", {}, "Other devices")),
      others.length ? h("div", { class: "list" }, others.map(deviceCard))
        : h("div", { class: "card empty" }, h("strong", {}, "No other phones"), "Pair another phone to control this laptop from it too.")));
  } else {
    parts.push(h("div", { class: "card info" }, icon("devices"),
      h("div", {}, h("p", {}, h("b", {}, "Managing other phones")),
        h("p", { class: "muted" }, "Other paired phones aren't shown here. To list and revoke them from this phone, allow it once on your laptop:"),
        h("p", {}, h("code", {}, `phonedeck allow ${S.meId || "<id>"} manage`)))));
  }
  parts.push(h("button", { class: "btn primary block", onclick: pairNew }, icon("plus"), "Pair a new device"));
  root.replaceChildren(...parts);
}

/* ---------- one device ---------- */
function openDevice(d) {
  const mine = d.id === S.meId;
  const input = h("input", { type: "text", maxlength: 40, value: d.name, id: "dev-name" });
  const row = (k, v) => h("div", { class: "row" }, h("span", { class: "k" }, k), h("span", { class: "v" }, v));
  const rename = async () => {
    const name = input.value.trim();
    if (!name || name === d.name) { closeSheet(); return; }
    try {
      await api("PATCH", `/api/devices/${encodeURIComponent(d.id)}`, { name });
      closeSheet();
      toast("Renamed", "success");
      load();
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
      toast(`“${d.name}” was revoked`, "success");
      load();
    } catch (e) { toast(e.message, "error"); }
  };
  openSheet([
    h("h2", {}, d.name),
    h("div", { class: "field" }, h("label", { for: "dev-name" }, "Name"), input),
    h("div", { class: "rows", style: "margin-bottom:14px" },
      row("Status", d.online ? "Online now" : "Offline"),
      row("Last seen", d.last_seen ? ago(d.last_seen) : "unknown"),
      row("Address", d.last_ip || "unknown"),
      row("Paired", when(d.created)),
      row("Can", d.caps.join(", "))),
    h("div", { class: "actions" },
      h("button", { class: "btn primary", onclick: rename }, "Save name"),
      h("button", { class: "btn danger", onclick: revoke }, mine ? "Unpair this phone" : "Revoke access"),
      h("button", { class: "btn", onclick: closeSheet }, "Close")),
  ], { label: `Device ${d.name}` });
}

/* ---------- pairing a new phone ---------- */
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
    if (S.devices.length > before) { closeSheet(); toast("New phone paired", "success"); }
  });
  openSheet([
    h("h2", {}, "Pair a new device"),
    h("div", { class: "code-box", "aria-label": `Pairing code ${info.code.split("").join(" ")}` }, `${info.code.slice(0, 3)} ${info.code.slice(3)}`),
    timerText,
    h("ol", { class: "steps" },
      h("li", {}, "Connect the new phone to the ", h("b", {}, "same Wi-Fi"), "."),
      h("li", {}, "Open ", h("b", {}, location.origin), " in Chrome."),
      h("li", {}, "Enter the code above.")),
    h("div", { class: "actions" }, again, h("button", { class: "btn primary", onclick: closeSheet }, "Done")),
  ], { label: "Pairing code", onClose: () => { clearInterval(interval); stopListening(); } });
}

export function initDevices() {
  render();
  bus.on("ready", () => { stale = true; if (isActive()) load(); });
  bus.on("devices_changed", () => { stale = true; if (isActive()) load(); });
  bus.on("screen", (name) => { if (name === "devices" && (stale || !S.devices)) load(); });
  bus.on("unpaired", () => { S.devices = null; failed = ""; stale = true; render(); });
  bus.on("conn", () => { if (S.conn === "online" && isActive() && stale) load(); });
}
