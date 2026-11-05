/* PhoneDeck dashboard: navigation, connection chrome, and start-up. */
import { $, $$, S, ago, applyTheme, bus, h, icon, initSheets, syncDisabled, toast } from "./core.js";
import * as conn from "./conn.js";
import { initHome } from "./home.js";
import { initControls } from "./controls.js";
import { initApps } from "./apps.js";
import { initDevices } from "./devices.js";
import { initSettings } from "./settings.js";

const SCREENS = ["home", "controls", "apps", "devices", "settings"];
const CHIP = { online: "Connected", connecting: "Connecting…", offline: "Reconnecting…" };

/* ---------- navigation: the URL hash is the screen, so Android's back button works ---------- */
const fromHash = () => { const n = location.hash.slice(1); return SCREENS.includes(n) ? n : "home"; };
function show(name) {
  S.screen = name;
  for (const s of SCREENS) $("#screen-" + s).hidden = s !== name;
  for (const b of $$("#nav button")) {
    if (b.dataset.screen === name) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  }
  $("#screens").scrollTop = 0;
  bus.emit("screen", name);
}
window.addEventListener("hashchange", () => show(fromHash()));
for (const b of $$("#nav button")) b.addEventListener("click", () => { if (location.hash.slice(1) === b.dataset.screen) show(b.dataset.screen); else location.hash = b.dataset.screen; });

/* ---------- connection chrome: status chip, banner, disabled controls ---------- */
function bannerText() {
  if (S.conn === "connecting") return S.connMsg || "Connecting to your laptop…";
  const secs = Math.max(0, Math.ceil((S.retryAt - Date.now()) / 1000));
  return `${S.connMsg} ${secs ? `Retrying in ${secs} s…` : "Retrying…"}`;
}
function updateChrome() {
  $("#app").dataset.conn = S.conn;
  const chip = $("#chip");
  chip.dataset.state = S.conn;
  chip.querySelector("span").textContent = CHIP[S.conn];
  const banner = $("#banner");
  if (S.conn === "online") { banner.hidden = true; }
  else {
    banner.hidden = false;
    banner.replaceChildren(icon("alert"), h("span", { id: "banner-text" }, bannerText()),
      h("button", { class: "btn small", onclick: () => conn.retryNow() }, "Retry now"));
  }
  syncDisabled();
}
bus.on("conn", updateChrome);

/* once a second: relative times and the retry countdown. No network involved. */
setInterval(() => {
  for (const el of $$("[data-sync]")) el.textContent = S.lastSync ? ago(S.lastSync) : "waiting…";
  for (const el of $$("[data-seen]")) el.textContent = el.dataset.seen ? ago(Number(el.dataset.seen) * 1000) : "a while ago";
  const text = $("#banner-text");
  if (text && S.conn !== "online") text.textContent = bannerText();
}, 1000);

/* ---------- pairing + start-up ---------- */
function showPair(message) {
  $("#app").hidden = true;
  $("#pair").hidden = false;
  $("#pair-code").value = "";
  $("#pair-err").textContent = "";
  if (message) toast(message, "error");
}
function startApp() {
  $("#pair").hidden = true;
  $("#app").hidden = false;
  show(fromHash());
  conn.connect();
}
bus.on("unpaired", showPair);

async function doPair() {
  const code = $("#pair-code").value.trim();
  $("#pair-err").textContent = "";
  const error = await conn.doPair(code);
  if (error) $("#pair-err").textContent = error; else startApp();
}
$("#pair-go").addEventListener("click", doPair);
$("#pair-code").addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, ""); });
$("#pair-code").addEventListener("keydown", (e) => { if (e.key === "Enter") doPair(); });

document.addEventListener("visibilitychange", () => { if (!document.hidden) conn.ensureConnected(); });
window.addEventListener("online", () => conn.ensureConnected());

applyTheme();
initSheets();
for (const init of [initHome, initControls, initApps, initDevices, initSettings]) init();
updateChrome();
if (conn.token()) startApp(); else showPair();
