/* Aura mode: a phone-side live interface skin.
   The canvas draws a slow aurora that reacts to CPU load and playback. It is presentation only:
   switching it on sends nothing to the laptop, and the server has no Aura endpoint or capability. */
import { $, S, bus, buzz, getAura, setAura, toast } from "./core.js";

const canvas = $("#aura-sky");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

let ctx = null;
let raf = 0;
let lastFrame = 0;
let clock = 0;
let running = false;
let W = 0, H = 0, dpr = 1;

const STARS = Array.from({ length: 64 }, (_, i) => ({
  x: (i * 0.61803398875 + 0.11) % 1,
  y: (i * 0.41421356237 + 0.07) % 1,
  size: 0.7 + (i % 5) * 0.18,
  phase: i * 0.73,
  speed: 0.45 + (i % 7) * 0.12,
}));

const BLOBS = [
  { hue: 190, x: 0.22, y: 0.24, ax: 0.24, ay: 0.18, r: 0.62, speed: 0.19, phase: 0.2 },
  { hue: 214, x: 0.78, y: 0.32, ax: 0.18, ay: 0.22, r: 0.54, speed: 0.15, phase: 1.7 },
  { hue: 268, x: 0.32, y: 0.72, ax: 0.20, ay: 0.16, r: 0.50, speed: 0.23, phase: 3.1 },
  { hue: 312, x: 0.82, y: 0.78, ax: 0.16, ay: 0.20, r: 0.45, speed: 0.17, phase: 4.4 },
  { hue: 165, x: 0.55, y: 0.48, ax: 0.22, ay: 0.14, r: 0.36, speed: 0.27, phase: 5.3 },
];

const clamp = (n) => Math.max(0, Math.min(1, n));

function mood() {
  const cpu = S.sys ? Number(S.sys.cpu) : NaN;
  const load = Number.isFinite(cpu) ? clamp(cpu / 100) : 0.08;
  const playing = Boolean(S.np && S.np.status === "Playing");
  return { load, playing, level: clamp(load * 0.8 + (playing ? 0.35 : 0)) };
}

function resize() {
  if (!ctx) return;
  dpr = Math.min(1.5, window.devicePixelRatio || 1);
  W = Math.max(1, canvas.clientWidth || window.innerWidth);
  H = Math.max(1, canvas.clientHeight || window.innerHeight);
  canvas.width = Math.round(W * dpr);
  canvas.height = Math.round(H * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

function ribbon(t, hue, yBase, amp, freq, speed, width, alpha) {
  const grad = ctx.createLinearGradient(0, 0, W, 0);
  grad.addColorStop(0, `hsla(${hue}, 95%, 62%, 0)`);
  grad.addColorStop(0.18, `hsla(${(hue + 18) % 360}, 95%, 64%, ${alpha})`);
  grad.addColorStop(0.5, `hsla(${(hue + 70) % 360}, 95%, 62%, ${alpha * 0.9})`);
  grad.addColorStop(0.82, `hsla(${(hue + 130) % 360}, 95%, 60%, ${alpha * 0.55})`);
  grad.addColorStop(1, `hsla(${(hue + 170) % 360}, 95%, 60%, 0)`);
  ctx.strokeStyle = grad;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.beginPath();
  for (let x = -width; x <= W + width; x += 20) {
    const y = yBase
      + Math.sin((x / W) * Math.PI * 2 * freq + t * speed + hue * 0.03) * amp
      + Math.sin((x / W) * Math.PI * 5 + t * speed * 0.6) * amp * 0.25;
    if (x === -width) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();
}

function draw(t) {
  if (!ctx || !W || !H) return;
  const { load, playing, level } = mood();
  ctx.clearRect(0, 0, W, H);

  const base = ctx.createLinearGradient(0, 0, 0, H);
  base.addColorStop(0, "#071022");
  base.addColorStop(0.55, "#04070f");
  base.addColorStop(1, "#03040a");
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, W, H);

  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  for (const blob of BLOBS) {
    const speed = 0.35 + load * 0.75 + (playing ? 0.18 : 0);
    const x = (blob.x + blob.ax * Math.sin(t * speed * blob.speed + blob.phase)) * W;
    const y = (blob.y + blob.ay * Math.cos(t * speed * blob.speed * 0.83 + blob.phase * 1.7)) * H;
    const radius = Math.min(W, H) * blob.r * (1 + level * 0.16);
    const hue = (blob.hue + t * (playing ? 16 : 5) + level * 34) % 360;
    const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
    g.addColorStop(0, `hsla(${hue}, 95%, ${58 + level * 8}%, ${0.17 + level * 0.14})`);
    g.addColorStop(0.55, `hsla(${(hue + 28) % 360}, 92%, 55%, ${0.06 + level * 0.06})`);
    g.addColorStop(1, "transparent");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);
  }
  const drift = playing ? 1.35 : 1;
  ribbon(t, 190 + t * 3, H * 0.26, H * 0.09, 1.2, 0.13 * drift, Math.min(W, H) * 0.30, 0.05 + level * 0.035);
  ribbon(t, 266 + t * 2, H * 0.56, H * 0.12, 0.9, 0.10 * drift, Math.min(W, H) * 0.24, 0.04 + level * 0.03);
  ribbon(t, 164 + t * 4, H * 0.80, H * 0.07, 1.5, 0.16 * drift, Math.min(W, H) * 0.20, 0.035 + level * 0.025);
  ctx.restore();

  ctx.save();
  for (const star of STARS) {
    const alpha = 0.12 + 0.22 * (0.5 + 0.5 * Math.sin(t * star.speed + star.phase));
    ctx.globalAlpha = alpha;
    ctx.fillStyle = "#dff7ff";
    ctx.fillRect(star.x * W, star.y * H, star.size, star.size);
  }
  ctx.restore();

  /* Keep the dock and the bottom of the key matrix readable over bright blobs. */
  const bottom = ctx.createLinearGradient(0, H * 0.62, 0, H);
  bottom.addColorStop(0, "transparent");
  bottom.addColorStop(1, "rgba(2, 4, 9, .78)");
  ctx.fillStyle = bottom;
  ctx.fillRect(0, H * 0.62, W, H * 0.38);
}

function frame(ts) {
  if (!running) return;
  raf = requestAnimationFrame(frame);
  if (ts - lastFrame < 33) return;                 // 30 fps is plenty for a slow aurora
  const dt = Math.min(0.1, (ts - (lastFrame || ts)) / 1000);
  lastFrame = ts;
  const { load, playing } = mood();
  clock += dt * (0.55 + load * 0.85 + (playing ? 0.3 : 0));
  draw(clock);
}

function stop() {
  running = false;
  if (raf) cancelAnimationFrame(raf);
  raf = 0;
}

function start() {
  if (!ctx || running || reduceMotion.matches) return;
  running = true;
  lastFrame = 0;
  raf = requestAnimationFrame(frame);
}

function syncButtons() {
  const on = getAura();
  for (const el of document.querySelectorAll(".aura-toggle")) {
    el.setAttribute("aria-pressed", String(on));
    el.setAttribute("title", on ? "Turn off Aura mode" : "Turn on Aura mode");
  }
}

function sync() {
  const on = document.documentElement.dataset.theme === "aura";
  syncButtons();
  if (!ctx) return;
  canvas.hidden = !on;
  if (!on) { stop(); return; }
  resize();
  if (document.hidden) { stop(); return; }
  if (reduceMotion.matches) {
    stop();
    draw(8);                                       // a still aurora for reduced-motion users
  } else {
    start();
  }
}

function toggle() {
  const on = !getAura();
  setAura(on);
  buzz(on ? "aura" : "tap");
  toast(on ? "Aura mode on" : "Aura mode off", on ? "success" : "info");
}

export function initAura() {
  for (const el of document.querySelectorAll(".aura-toggle")) el.addEventListener("click", toggle);
  syncButtons();
  if (!canvas) return;
  ctx = canvas.getContext("2d");
  if (!ctx) return;
  bus.on("theme", sync);
  bus.on("state", () => {
    if (reduceMotion.matches && document.documentElement.dataset.theme === "aura") draw(8);
  });
  window.addEventListener("resize", sync, { passive: true });
  window.visualViewport?.addEventListener("resize", sync, { passive: true });
  window.addEventListener("orientationchange", sync, { passive: true });
  document.addEventListener("visibilitychange", sync);
  reduceMotion.addEventListener("change", sync);
  sync();
}
