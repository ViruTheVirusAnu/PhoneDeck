/* PhoneDeck dashboard: navigation, connection chrome, and start-up. */
import { $, $$, S, ago, applyTheme, bus, closeDialog, closeSheet, h, icon, initSheets, syncDisabled, toast } from "./core.js";
import * as conn from "./conn.js";
import { initDashboard } from "./dashboard.js";
import { initDeck } from "./deck.js";
import { initApps } from "./apps.js";
import { initSettings } from "./settings.js";
import { initTools } from "./tools.js";

const SCREENS = ["dashboard", "deck", "apps", "tools", "settings"];
const ALIASES = { home: "dashboard", controls: "deck", devices: "settings" };
const CHIP = { online: "Connected", connecting: "Connecting…", offline: "Reconnecting…" };

/* ---------- navigation: the URL hash is the screen, so Android's back button works ---------- */
const fromHash = () => {
  const raw = location.hash.slice(1);
  const target = ALIASES[raw] || raw;
  return SCREENS.includes(target) ? target : "dashboard";
};

function show(name) {
  S.screen = name;
  for (const s of SCREENS) {
    const el = $("#screen-" + s);
    if (el) el.hidden = s !== name;
  }
  for (const b of $$("#nav button")) {
    if (b.dataset.screen === name) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  }
  const screensEl = $("#screens");
  if (screensEl) screensEl.scrollTop = 0;
  bus.emit("screen", name);
}

window.addEventListener("hashchange", () => { closeDialog(); closeSheet(); show(fromHash()); });
for (const b of $$("#nav button")) b.addEventListener("click", () => {
  if (location.hash.slice(1) === b.dataset.screen) show(b.dataset.screen);
  else location.hash = b.dataset.screen;
});

/* ---------- connection chrome: status chip, banner, disabled controls ---------- */
function bannerText() {
  if (S.conn === "connecting") return S.connMsg || "Connecting to your laptop…";
  const secs = Math.max(0, Math.ceil((S.retryAt - Date.now()) / 1000));
  return `${S.connMsg} ${secs ? `Retrying in ${secs} s…` : "Retrying…"}`;
}

function updateChrome() {
  const appEl = $("#app");
  if (appEl) appEl.dataset.conn = S.conn;
  const chip = $("#chip");
  if (chip) {
    chip.dataset.state = S.conn;
    const chipText = chip.querySelector("span");
    if (chipText) chipText.textContent = CHIP[S.conn] || S.conn;
  }
  const banner = $("#banner");
  if (banner) {
    if (S.conn === "online") {
      banner.hidden = true;
    } else {
      banner.hidden = false;
      banner.replaceChildren(
        icon("alert"),
        h("span", { id: "banner-text" }, bannerText()),
        h("button", { class: "btn small", onclick: () => conn.retryNow() }, "Retry now")
      );
    }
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
  const appEl = $("#app");
  if (appEl) appEl.hidden = true;
  const pairEl = $("#pair");
  if (pairEl) pairEl.hidden = false;
  const pairCode = $("#pair-code");
  if (pairCode) pairCode.value = "";
  const pairErr = $("#pair-err");
  if (pairErr) pairErr.textContent = "";
  if (message) toast(message, "error");
}

function startApp() {
  const pairEl = $("#pair");
  if (pairEl) pairEl.hidden = true;
  const appEl = $("#app");
  if (appEl) appEl.hidden = false;
  show(fromHash());
  conn.connect();
}
bus.on("unpaired", (message) => {
  closeDialog();
  closeSheet();
  showPair(message);
});

async function doPair() {
  const pairCode = $("#pair-code");
  const code = pairCode ? pairCode.value.trim() : "";
  const pairErr = $("#pair-err");
  if (pairErr) pairErr.textContent = "";
  const error = await conn.doPair(code);
  if (error) {
    if (pairErr) pairErr.textContent = error;
  } else {
    startApp();
  }
}

const pairGo = $("#pair-go");
if (pairGo) pairGo.addEventListener("click", doPair);
const pairCode = $("#pair-code");
if (pairCode) {
  pairCode.addEventListener("input", (e) => { e.target.value = e.target.value.replace(/\D/g, ""); });
  pairCode.addEventListener("keydown", (e) => { if (e.key === "Enter") doPair(); });
}

document.addEventListener("visibilitychange", () => { if (!document.hidden) conn.ensureConnected(); });
window.addEventListener("online", () => conn.ensureConnected());

/* The Android shell supplies its own toolbar; skip the duplicate web header there. */
if (typeof window.PhoneDeckNative !== "undefined") document.documentElement.classList.add("native-app");

applyTheme();
initSheets();
for (const init of [initDashboard, initDeck, initApps, initTools, initSettings]) init();
updateChrome();
if (conn.token()) startApp(); else showPair();
