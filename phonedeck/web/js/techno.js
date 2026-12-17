/* Techno mode: a wireframe command-grid drawn on the phone only.
   The canvas reacts to CPU load and playback, but it is presentation only and sends nothing to the laptop. */
import { $, S, bus } from "./core.js";

const canvas = $("#techno-grid");
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

let ctx = null;
let raf = 0;
let lastFrame = 0;
let clock = 0;
let running = false;
let W = 0, H = 0, dpr = 1;

const STREAMS = Array.from({ length: 26 }, (_, i) => ({
  x: (i * 0.61803398875 + 0.09) % 1,
  speed: 0.035 + (i % 7) * 0.009,
  offset: (i * 0.371) % 1,
  len: 0.045 + (i % 5) * 0.022,
  lime: i % 6 === 0,
}));

const clamp = (n) => Math.max(0, Math.min(1, n));

function mood() {
  const cpu = S.sys ? Number(S.sys.cpu) : NaN;
  const load = Number.isFinite(cpu) ? clamp(cpu / 100) : 0.08;
  const playing = Boolean(S.np && S.np.status === "Playing");
  return { load, playing, speed: 0.6 + load * 1.7 + (playing ? 0.32 : 0) };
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

function dotMatrix(alpha) {
  ctx.fillStyle = `rgba(34, 211, 238, ${alpha})`;
  for (let y = 16; y < H; y += 30) {
    for (let x = 12; x < W; x += 30) ctx.fillRect(x, y, 1, 1);
  }
}

function floorGrid(t, speed, load) {
  const horizon = H * 0.44;
  const glow = ctx.createLinearGradient(0, horizon - 56, 0, horizon + 2);
  glow.addColorStop(0, "transparent");
  glow.addColorStop(1, `rgba(34, 211, 238, ${0.1 + load * 0.08})`);
  ctx.fillStyle = glow;
  ctx.fillRect(0, horizon - 56, W, 58);

  ctx.save();
  ctx.strokeStyle = `rgba(34, 211, 238, ${0.1 + load * 0.05})`;
  ctx.lineWidth = 1;
  for (let i = 0; i < 14; i++) {
    const p = (t * speed * 0.1 + i / 14) % 1;
    const y = horizon + (H - horizon) * p * p;
    ctx.globalAlpha = 0.18 + p * 0.82;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(W, y);
    ctx.stroke();
  }
  for (let k = -8; k <= 8; k++) {
    ctx.globalAlpha = 0.2;
    const bottom = W / 2 + k * (W / 5.5);
    ctx.beginPath();
    ctx.moveTo(W / 2, horizon);
    ctx.lineTo(bottom, H);
    ctx.stroke();
  }
  ctx.restore();
}

function streams(t, speed, load) {
  ctx.save();
  ctx.globalCompositeOperation = "lighter";
  for (const stream of STREAMS) {
    const x = stream.x * W;
    const head = ((t * stream.speed * speed + stream.offset) % 1) * (H + 140) - 70;
    const length = stream.len * H;
    const rgb = stream.lime ? "163, 230, 53" : "34, 211, 238";
    const trail = ctx.createLinearGradient(0, head - length, 0, head);
    trail.addColorStop(0, `rgba(${rgb}, 0)`);
    trail.addColorStop(1, `rgba(${rgb}, ${0.14 + load * 0.16})`);
    ctx.fillStyle = trail;
    ctx.fillRect(x, head - length, 1.5, length);
    ctx.fillStyle = `rgba(${rgb}, ${0.45 + load * 0.35})`;
    ctx.fillRect(x - 1, head - 4, 3.5, 4);
  }

  const scan = (((t * 0.045 * speed) % 1) * (H + 90)) - 45;
  const band = ctx.createLinearGradient(0, scan - 26, 0, scan + 26);
  band.addColorStop(0, "transparent");
  band.addColorStop(0.5, `rgba(34, 211, 238, ${0.05 + load * 0.055})`);
  band.addColorStop(1, "transparent");
  ctx.fillStyle = band;
  ctx.fillRect(0, scan - 26, W, 52);
  ctx.restore();
}

function draw(t) {
  if (!ctx || !W || !H) return;
  const { load, speed } = mood();
  ctx.clearRect(0, 0, W, H);

  const base = ctx.createLinearGradient(0, 0, 0, H);
  base.addColorStop(0, "#020507");
  base.addColorStop(0.52, "#031016");
  base.addColorStop(1, "#010304");
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, W, H);

  dotMatrix(0.07 + load * 0.05);
  floorGrid(t, speed, load);
  streams(t, speed, load);

  const vignette = ctx.createLinearGradient(0, 0, 0, H);
  vignette.addColorStop(0, "rgba(2, 5, 7, .58)");
  vignette.addColorStop(0.28, "transparent");
  vignette.addColorStop(0.72, "transparent");
  vignette.addColorStop(1, "rgba(1, 3, 4, .72)");
  ctx.fillStyle = vignette;
  ctx.fillRect(0, 0, W, H);
}

function frame(ts) {
  if (!running) return;
  raf = requestAnimationFrame(frame);
  if (ts - lastFrame < 40) return;               // 25 fps is enough for a slow grid
  const dt = Math.min(0.12, (ts - (lastFrame || ts)) / 1000);
  lastFrame = ts;
  clock += dt * (0.55 + mood().load * 1.1);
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

function sync() {
  const on = document.documentElement.dataset.theme === "techno";
  if (!ctx) return;
  canvas.hidden = !on;
  if (!on) { stop(); return; }
  resize();
  if (document.hidden) { stop(); return; }
  if (reduceMotion.matches) {
    stop();
    draw(0);                                     // a still wireframe for reduced-motion users
  } else {
    start();
  }
}

export function initTechno() {
  if (!canvas) return;
  ctx = canvas.getContext("2d");
  if (!ctx) return;
  const meta = $(".tb-meta");
  if (meta) meta.textContent = `LINK ${location.host.toUpperCase()} · LOCAL ONLY`;
  bus.on("theme", sync);
  window.addEventListener("resize", sync, { passive: true });
  window.visualViewport?.addEventListener("resize", sync, { passive: true });
  window.addEventListener("orientationchange", sync, { passive: true });
  document.addEventListener("visibilitychange", sync);
  reduceMotion.addEventListener("change", sync);
  sync();
}
