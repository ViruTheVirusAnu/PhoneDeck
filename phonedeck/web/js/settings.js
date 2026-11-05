/* Settings: appearance, connection details, and this phone. */
import { $, S, bus, confirmDialog, getTheme, h, setTheme, toast } from "./core.js";
import { unpairThisPhone } from "./conn.js";

const root = $("#screen-settings");
const THEMES = [["dark", "Dark"], ["light", "Light"], ["system", "System"]];
const STATUS = { online: "Connected", connecting: "Connecting…", offline: "Reconnecting…" };

const row = (k, v) => h("div", { class: "row" }, h("span", { class: "k" }, k), h("span", { class: "v" }, v));

function render() {
  const theme = getTheme();
  root.replaceChildren(
    h("div", { class: "screen-head" }, h("h1", {}, "Settings")),
    h("section", {}, h("div", { class: "sec" }, h("h2", {}, "Appearance")),
      h("div", { class: "card row" }, h("span", {}, "Theme"),
        h("div", { class: "seg", role: "group", "aria-label": "Theme" },
          THEMES.map(([v, t]) => h("button", { "aria-pressed": v === theme, onclick: () => setTheme(v) }, t))))),
    h("section", {}, h("div", { class: "sec" }, h("h2", {}, "Connection")),
      h("div", { class: "card rows" },
        row("Laptop", S.host || "—"),
        row("Status", STATUS[S.conn]),
        row("Last sync", h("span", { "data-sync": "" }, S.lastSync ? "just now" : "waiting…")),
        row("Address", location.host),
        row("Protocol", S.protocol ? `v${S.protocol}` : "—"),
        row("PhoneDeck", S.version || "—"))),
    h("section", {}, h("div", { class: "sec" }, h("h2", {}, "This phone")),
      h("div", { class: "card rows" },
        row("Name", S.you ? S.you.name : "—"),
        row("Device ID", S.meId ? h("code", {}, S.meId) : "—")),
      h("div", { class: "actions", style: "margin-top:12px" },
        h("button", { class: "btn", onclick: toggleFullscreen }, "Toggle full screen"),
        h("button", { class: "btn danger", onclick: unpair }, "Unpair this phone"))));
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => toast("Full screen is not available here", "error"));
}
async function unpair() {
  const yes = await confirmDialog({ title: "Unpair this phone?", body: "It will stop working until you pair it again with a new code from the laptop.", confirmLabel: "Unpair", danger: true });
  if (yes) unpairThisPhone();
}

export function initSettings() {
  render();
  for (const event of ["ready", "conn", "theme", "unpaired", "devices_loaded"]) bus.on(event, render);
}
