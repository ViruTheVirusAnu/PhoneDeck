/* Party mode: the phone becomes a full-screen light show driven by the laptop's real audio.
   The laptop records the monitor of its default output and streams 8 band levels over the existing
   session socket; nothing here needs a microphone permission on the phone. */
import { S, bus, buzz, h, icon, toast } from "./core.js";
import { send } from "./conn.js";

const BAND_COUNT = 8;
const BARS = 32;

let overlay = null, canvas = null, ctx = null;
let raf = 0, lastFrame = 0, hue = 210;
let targets = new Array(BAND_COUNT).fill(0);
let display = new Array(BAND_COUNT).fill(0);
let lastLevel = 0;
let mode = "bars";
let status = "waiting";
let reason = "";
let off = [];
let W = 0, H = 0, dpr = 1;

const hintEl = () => overlay && overlay.querySelector("[data-party-hint]");
const nowEl = () => overlay && overlay.querySelector("[data-party-now]");

function applyStatus() {
  if (!overlay) return;
  overlay.dataset.state = status;
  const hint = hintEl();
  if (!hint) return;
  const text = status === "live" ? ""
    : status === "unavailable" ? reason
    : status === "offline" ? "Reconnecting to the laptop…"
    : status === "waiting" ? "Waiting for the laptop's audio…"
    : "Play something on the laptop";
  hint.textContent = text;
  hint.hidden = !text;
}

function setMode(next) {
  mode = next === "glow" ? "glow" : "bars";
  for (const b of overlay.querySelectorAll("[data-mode]")) {
    b.setAttribute("aria-pressed", String(b.dataset.mode === mode));
  }
}

function onLevels(m) {
  if (!overlay) return;
  lastLevel = Date.now();
  if (m.available === false) {
    status = "unavailable";
    reason = m.reason || "Audio capture is unavailable on the laptop";
    targets = new Array(BAND_COUNT).fill(0);
  } else {
    reason = "";
    const bands = Array.isArray(m.bands) ? m.bands : [];
    for (let i = 0; i < BAND_COUNT; i++) targets[i] = Math.max(0, Math.min(1, Number(bands[i]) || 0));
    if (targets.some((v) => v > 0.04)) status = "live";
    else if (status === "live" || status === "silent") status = "silent";
  }
  applyStatus();
}

function updateNow() {
  const el = nowEl();
  if (!el) return;
  const np = S.np || {};
  el.textContent = np.title ? (np.artist ? `${np.title} — ${np.artist}` : np.title) : "";
}

function resize() {
  if (!canvas) return;
  dpr = Math.min(2, window.devicePixelRatio || 1);
  W = canvas.clientWidth || window.innerWidth;
  H = canvas.clientHeight || window.innerHeight;
  canvas.width = Math.max(1, Math.round(W * dpr));
  canvas.height = Math.max(1, Math.round(H * dpr));
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

/* ---------- drawing ---------- */

function drawBars(cx, cy, maxR, t) {
  const inner = maxR * 0.36;
  const length = maxR * 0.62;
  const perBand = (BARS / 2) / BAND_COUNT;
  ctx.save();
  ctx.lineCap = "round";
  for (let i = 0; i < BARS; i++) {
    const half = i < BARS / 2 ? i : BARS - 1 - i;
    const band = Math.min(BAND_COUNT - 1, Math.floor(half / perBand));
    const level = display[band];
    const angle = -Math.PI / 2 + (i / BARS) * Math.PI * 2;
    const wobble = Math.sin(t * 2 + i * 0.55) * 2;
    const r1 = inner + wobble;
    const r2 = inner + 7 + level * length + wobble;
    ctx.strokeStyle = `hsl(${(hue + band * 22) % 360}, 92%, ${48 + level * 22}%)`;
    ctx.lineWidth = 6 + level * 5;
    ctx.shadowBlur = 15;
    ctx.shadowColor = ctx.strokeStyle;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
    ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
    ctx.stroke();
  }
  ctx.restore();
}

function drawOrb(cx, cy, maxR, bass, rms, t) {
  const r = maxR * 0.18 + bass * maxR * 0.12 + rms * maxR * 0.05 + Math.sin(t * 1.6) * 3;
  const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r * 1.9);
  g.addColorStop(0, "rgba(255,255,255,0.96)");
  g.addColorStop(0.32, `hsla(${hue}, 100%, 66%, 0.8)`);
  g.addColorStop(1, "transparent");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(cx, cy, r * 1.9, 0, Math.PI * 2);
  ctx.fill();
  for (const [mul, alpha] of [[1.5, 0.34], [1.95, 0.16]]) {
    ctx.strokeStyle = `hsla(${(hue + 45) % 360}, 92%, 68%, ${alpha + bass * 0.28})`;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(cx, cy, r * mul, 0, Math.PI * 2);
    ctx.stroke();
  }
}

function drawGlow(cx, cy, maxR, bass, mid, high) {
  const spots = [
    [cx - maxR * 0.55, cy - maxR * 0.25, bass, hue],
    [cx + maxR * 0.55, cy + maxR * 0.15, mid, (hue + 110) % 360],
    [cx, cy + maxR * 0.6, high, (hue + 220) % 360],
  ];
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  for (const [x, y, level, h] of spots) {
    const r = maxR * (0.55 + level * 0.8);
    const g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, `hsla(${h}, 96%, 60%, ${0.14 + level * 0.5})`);
    g.addColorStop(1, "transparent");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  }
  ctx.restore();
}

function drawVignette() {
  const g = ctx.createRadialGradient(W / 2, H * 0.44, Math.min(W, H) * 0.24,
                                     W / 2, H * 0.44, Math.max(W, H) * 0.78);
  g.addColorStop(0, "transparent");
  g.addColorStop(1, "rgba(0,0,0,0.58)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);
}

function draw(t) {
  const cx = W / 2, cy = H * 0.44;
  const maxR = Math.min(W, H) * 0.40;
  const bass = (display[0] + display[1] + display[2]) / 3;
  const mid = (display[3] + display[4] + display[5]) / 3;
  const high = (display[6] + display[7]) / 2;
  const rms = display.reduce((a, b) => a + b, 0) / BAND_COUNT;

  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#05060a";
  ctx.fillRect(0, 0, W, H);

  const glowR = maxR * (1.2 + bass * 0.55);
  const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, glowR);
  g.addColorStop(0, `hsla(${hue}, 90%, 55%, ${0.10 + rms * 0.26})`);
  g.addColorStop(0.55, `hsla(${(hue + 70) % 360}, 90%, 50%, ${0.05 + mid * 0.12})`);
  g.addColorStop(1, "transparent");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);

  if (mode === "bars") drawBars(cx, cy, maxR, t);
  drawOrb(cx, cy, maxR, bass, rms, t);
  if (mode === "glow") drawGlow(cx, cy, maxR, bass, mid, high);
  drawVignette();
}

function frame(ts) {
  raf = requestAnimationFrame(frame);
  if (!ctx) return;
  if (ts - lastFrame < 30) return;                     // 20 Hz data does not need 60 fps of canvas work
  const dt = Math.min(0.05, Math.max(0.001, (ts - (lastFrame || ts)) / 1000));
  lastFrame = ts;
  if (Date.now() - lastLevel > 450) {                    // no frames arriving: let the show fade out
    for (let i = 0; i < BAND_COUNT; i++) targets[i] *= 0.92;
    if (status === "live") { status = "silent"; applyStatus(); }
  }
  for (let i = 0; i < BAND_COUNT; i++) {
    display[i] += (targets[i] - display[i]) * (targets[i] > display[i] ? 0.45 : 0.12);
  }
  const rms = display.reduce((a, b) => a + b, 0) / BAND_COUNT;
  hue = (hue + dt * (14 + display[7] * 50)) % 360;
  draw(ts / 1000 + rms);
}

/* ---------- open / close ---------- */

function onConn() {
  if (!overlay) return;
  if (S.conn === "online") {
    send({ type: "levels", on: true });
    if (status === "offline") { status = "waiting"; applyStatus(); }
  } else {
    status = "offline";
    applyStatus();
  }
}

export function openParty() {
  if (overlay) return;
  if (S.conn !== "online") { toast("Connect to your laptop first", "error"); return; }
  buzz();

  const closeBtn = h("button", { class: "party-close", "aria-label": "Exit party mode",
    onclick: (e) => { e.stopPropagation(); closeParty(); } }, "×");
  const barsBtn = h("button", { class: "party-mode", "data-mode": "bars", "aria-pressed": "true",
    onclick: (e) => { e.stopPropagation(); setMode("bars"); } }, "Bars");
  const glowBtn = h("button", { class: "party-mode", "data-mode": "glow", "aria-pressed": "false",
    onclick: (e) => { e.stopPropagation(); setMode("glow"); } }, "Glow");

  canvas = h("canvas", { class: "party-canvas", "aria-hidden": "true" });
  overlay = h("div", { class: "party", id: "party", role: "dialog", "aria-label": "Party mode",
    "data-state": "waiting", onclick: () => closeParty() },
    canvas,
    h("div", { class: "party-top", onclick: (e) => e.stopPropagation() },
      h("div", { class: "party-title" }, icon("party"), h("span", {}, "Party mode")),
      closeBtn),
    h("div", { class: "party-now", "data-party-now": "", onclick: (e) => e.stopPropagation() }),
    h("div", { class: "party-hint", "data-party-hint": "" }, "Waiting for the laptop's audio…"),
    h("div", { class: "party-modes", onclick: (e) => e.stopPropagation() }, barsBtn, glowBtn));

  document.body.append(overlay);
  document.body.classList.add("party-open");
  ctx = canvas.getContext("2d");
  resize();
  status = "waiting";
  reason = "";
  targets = new Array(BAND_COUNT).fill(0);
  display = new Array(BAND_COUNT).fill(0);
  lastLevel = 0;
  setMode("bars");
  updateNow();
  applyStatus();

  off.push(bus.on("levels", onLevels));
  off.push(bus.on("state", updateNow));
  off.push(bus.on("conn", onConn));
  window.addEventListener("resize", resize);
  off.push(() => window.removeEventListener("resize", resize));
  off.push(bus.on("unpaired", closeParty));

  send({ type: "levels", on: true });
  lastFrame = 0;
  raf = requestAnimationFrame(frame);
  closeBtn.focus({ preventScroll: true });
}

export function closeParty() {
  if (!overlay) return;
  buzz();
  send({ type: "levels", on: false });
  cancelAnimationFrame(raf);
  raf = 0;
  for (const fn of off) { try { fn(); } catch { /* already gone */ } }
  off = [];
  overlay.remove();
  overlay = null;
  canvas = null;
  ctx = null;
  document.body.classList.remove("party-open");
  S.levels = null;
}

/* Escape closes it; the key listener is installed once, not per open. */
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && overlay) closeParty();
});
