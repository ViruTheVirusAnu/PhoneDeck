/* Lively layer: ambient light, tactile ripples and live-value pulses.
   Presentation only: it reads the shared state and never talks to the laptop, changes config,
   or moves layout. Reduced-motion users get a calm, still interface. */
import { S, bus } from "./core.js";

const root = document.documentElement;
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const LIVE_SELECTOR = ".widget-value, .stat-val, .graph-val, .fan-rpm, .fan-mode, .np-title, .np-sub, .strip-title, .strip-sub";

const clamp = (n) => Math.max(0, Math.min(1, n));

function mountAmbient() {
  if (document.getElementById("lively-ambient")) return;
  const layer = document.createElement("div");
  layer.id = "lively-ambient";
  layer.setAttribute("aria-hidden", "true");
  for (const cls of ["lively-orb orb-a", "lively-orb orb-b", "lively-orb orb-c"]) {
    const orb = document.createElement("span");
    orb.className = cls;
    layer.append(orb);
  }
  for (let i = 1; i <= 7; i++) {
    const mote = document.createElement("span");
    mote.className = `lively-mote m${i}`;
    layer.append(mote);
  }
  document.body.insertBefore(layer, document.body.firstChild);
}

/** Translate media/CPU/volume state into one theme-aware energy level and a playing flag. */
function updateEnergy() {
  const cpu = Number(S.sys && S.sys.cpu);
  const load = Number.isFinite(cpu) ? clamp(cpu / 100) : 0;
  const playing = Boolean(S.np && S.np.status === "Playing");
  const vol = Number(S.vol && S.vol.level);
  const volume = Number.isFinite(vol) ? clamp(vol / 100) : 0;
  const energy = clamp(0.12 + load * 0.5 + (playing ? 0.26 : 0) + volume * 0.12);
  root.style.setProperty("--lively-energy", energy.toFixed(3));
  root.dataset.playing = playing ? "1" : "0";
}

/** A short radial ripple from the exact touch point on interactive controls. */
function initRipple() {
  const TARGETS = "button, .tile, a.link, .app-list-item, .dev, .output-row, .starter-card, .scene-pill";
  document.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || reduceMotion.matches) return;
    const target = e.target instanceof Element ? e.target.closest(TARGETS) : null;
    if (!target || target.disabled || target.closest("[hidden], [inert]")) return;
    if (target.matches(".is-widget:not([role='button'])")) return;
    const rect = target.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const x = e.clientX, y = e.clientY;
    const radius = Math.max(x - rect.left, rect.right - x, y - rect.top, rect.bottom - y);
    const size = Math.min(320, Math.max(36, radius * 2));
    const ripple = document.createElement("span");
    ripple.className = "lively-ripple";
    ripple.setAttribute("aria-hidden", "true");
    ripple.style.left = `${x}px`;
    ripple.style.top = `${y}px`;
    ripple.style.width = `${size}px`;
    ripple.style.height = `${size}px`;
    document.body.append(ripple);
    const drop = () => ripple.remove();
    ripple.addEventListener("animationend", drop, { once: true });
    setTimeout(drop, 700);
  }, { passive: true });
}

/** Fade a freshly changed live value once, without touching layout or the clock's every-second tick. */
function pulseValue(el) {
  if (!el || !el.matches(LIVE_SELECTOR)) return;
  if (el.closest(".tile.is-widget[data-widget='clock'], .tile.is-widget[data-widget='date']")) return;
  const text = el.textContent;
  const previous = el._livelyText;
  el._livelyText = text;
  if (previous === undefined || previous === text) return;
  if (reduceMotion.matches || !el.isConnected || !el.getClientRects().length) return;
  if (typeof el.animate !== "function") return;
  for (const anim of el.getAnimations()) if (anim.id === "lively-value") anim.cancel();
  el.animate([
    { opacity: .68, filter: "brightness(1.28)" },
    { opacity: 1, filter: "brightness(1)" },
  ], { duration: 340, easing: "cubic-bezier(.2,.9,.3,1)", id: "lively-value" });
}

function initValuePulse() {
  const app = document.getElementById("app");
  if (!app || typeof MutationObserver !== "function") return;
  const scan = (scope) => {
    if (!scope || !scope.querySelectorAll) return;
    scope.querySelectorAll(LIVE_SELECTOR).forEach((el) => {
      if (el._livelyText === undefined) el._livelyText = el.textContent;
    });
  };
  scan(document);
  const observer = new MutationObserver((mutations) => {
    const touched = new Set();
    for (const m of mutations) {
      if (m.type === "characterData") {
        const el = m.target.parentElement;
        if (el) touched.add(el);
        continue;
      }
      if (m.type !== "childList") continue;
      if (m.target instanceof Element && m.target.matches(LIVE_SELECTOR)) touched.add(m.target);
      for (const node of m.addedNodes) {
        if (node.nodeType === Node.TEXT_NODE) {
          if (node.parentElement) touched.add(node.parentElement);
        } else if (node instanceof Element) {
          if (node.matches(LIVE_SELECTOR)) touched.add(node);
          scan(node);
        }
      }
    }
    for (const el of touched) if (el.matches(LIVE_SELECTOR)) pulseValue(el);
  });
  observer.observe(app, { subtree: true, childList: true, characterData: true });
  bus.on("ready", () => scan(app));
  bus.on("config", () => scan(app));
}

export function initLively() {
  if (root.dataset.livelyBound === "1") return;
  root.dataset.livelyBound = "1";
  mountAmbient();
  updateEnergy();
  bus.on("ready", updateEnergy);
  bus.on("conn", updateEnergy);
  bus.on("state", updateEnergy);
  initRipple();
  initValuePulse();
}
