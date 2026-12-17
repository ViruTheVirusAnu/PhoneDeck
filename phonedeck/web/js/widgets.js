/* Components used on more than one screen: media player, volume, deck tiles, app tiles. */
import { S, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, safeArtUrl, syncDisabled, toast } from "./core.js";
import { api, perform, send } from "./conn.js";

/* Widget keys: display-only tiles that paint live values from the same hub state as the cards. */
export const WIDGETS = [
  ["clock", "Clock"], ["date", "Date"], ["cpu", "CPU"], ["volume", "Volume"], ["now_playing", "Now playing"],
];
export const WIDGET_ICONS = { clock: "🕒", date: "📅", cpu: "📊", volume: "🔊", now_playing: "🎵" };
const WIDGET_NAMES = new Map(WIDGETS);
const widgetLabel = (value) => WIDGET_NAMES.get(value) || "Widget";

/* Time-based tiles tick once a second while any of them is still on screen. */
const tickers = new Set();
let tickTimer = 0;
function registerTick(el, update) {
  tickers.add({ el, update });
  if (tickTimer) return;
  tickTimer = setInterval(() => {
    for (const item of tickers) {
      if (!item.el.isConnected) tickers.delete(item);
      else item.update();
    }
    if (!tickers.size) { clearInterval(tickTimer); tickTimer = 0; }
  }, 1000);
}

/* Live widgets refresh themselves whenever state or connection changes. Ones that left the page drop out. */
const live = new Set();
function register(el, update) { live.add({ el, update }); update(); }
function refreshAll() {
  for (const w of [...live]) { if (!w.el.isConnected) live.delete(w); else w.update(); }
}
bus.on("state", refreshAll);
bus.on("conn", refreshAll);
bus.on("devices_loaded", refreshAll);   // a capability can be granted while this screen is open

export function mediaCard(full = false) {
  const art = h("div", { class: "art" }, icon("music"));
  const title = h("div", { class: "np-title" });
  const sub = h("div", { class: "np-sub" });
  const control = (value, label, name, main) => h("button", {
    class: "round" + (main ? " main" : ""), "aria-label": label, "data-need": "player",
    onclick: (e) => { buzz(); perform({ type: "media", value }, e.currentTarget); },
  }, icon(name));
  const prev = control("previous", "Previous track", "prev");
  const play = control("play-pause", "Play", "play", true);
  const next = control("next", "Next track", "next");
  const el = h("div", { class: "card media" + (full ? " full" : "") }, art,
    h("div", { class: "media-body" }, title, sub, h("div", { class: "transport" }, prev, play, next)));
  register(el, () => {
    const np = S.np || {};
    const playing = np.status === "Playing";
    title.textContent = np.title || (np.player ? "Nothing playing" : "No media player");
    sub.textContent = np.title ? (np.artist || np.player) : np.player ? `${np.player} is open` : "Start Spotify or any media player on your laptop";
    const url = np.art ? safeArtUrl(np.art) : "";
    art.style.backgroundImage = url ? `url(${JSON.stringify(url)})` : "";
    art.replaceChildren(...(url ? [] : [icon("music")]));
    play.querySelector("use").setAttribute("href", playing ? "#i-pause" : "#i-play");
    play.setAttribute("aria-label", playing ? "Pause" : "Play");
    syncDisabled(el);
  });
  return el;
}

export function volumeCard(full = false) {
  let dragging = false;                     // per-card: a removed slider must never freeze future cards
  const mute = h("button", { class: "round", "aria-label": "Mute or unmute", "aria-pressed": false, "data-need": "mixer",
    onclick: (e) => { buzz(); perform({ type: "volume", value: "mute" }, e.currentTarget); } }, icon("vol"));
  const slider = h("input", { type: "range", min: 0, max: 100, value: 0, "aria-label": "Master volume", "data-need": "mixer" });
  const out = h("output", {}, "0");
  const step = (value, label, name, short) => h("button", { class: "btn", "data-need": "mixer", "aria-label": label,
    onclick: (e) => { buzz(); perform({ type: "volume", value }, e.currentTarget); } }, icon(name), short);
  const card = h("div", { class: "card" },
    h("div", { class: "vol" }, mute, slider, out),
    full ? h("div", { class: "actions steps" }, step("down", "Volume down", "voldown", "Down"), step("up", "Volume up", "volup", "Up")) : null);

  const paint = () => { slider.style.setProperty("--fill", slider.value + "%"); out.textContent = slider.value; };
  let lastSent = 0;
  slider.addEventListener("input", () => {
    dragging = true;
    paint();
    const now = Date.now();
    if (now - lastSent > 70) { lastSent = now; send({ type: "volume", level: Number(slider.value) }); }   // live feedback while dragging
  });
  const endDrag = () => { dragging = false; };
  slider.addEventListener("pointerup", endDrag);
  slider.addEventListener("pointercancel", endDrag);
  slider.addEventListener("blur", endDrag);
  slider.addEventListener("change", () => {
    perform({ type: "volume", level: Number(slider.value) }, card);                                     // the final value is acknowledged
    setTimeout(endDrag, 400);
  });
  register(card, () => {
    if (S.vol && !dragging) { slider.value = S.vol.level; paint(); }
    const silent = Boolean(S.vol && (S.vol.muted || S.vol.level === 0));
    mute.querySelector("use").setAttribute("href", silent ? "#i-mute" : "#i-vol");
    mute.setAttribute("aria-pressed", String(Boolean(S.vol && S.vol.muted)));
    syncDisabled(card);
  });
  return card;
}

const HISTORY_MAX = 60;
const history = { cpu: [], ram: [], gpu: [], temp: [], netDown: [], netUp: [], diskRead: [], diskWrite: [] };
let lastSample = 0;

const rateText = (v) => (Number(v) >= 10 ? String(Math.round(v)) : Number(v || 0).toFixed(1));

function durationText(mins) {
  if (!Number.isFinite(mins) || mins <= 0) return "";
  const h = Math.floor(mins / 60), m = Math.round(mins % 60);
  return h ? `${h}h ${m}m` : `${m}m`;
}

function pushSample(s) {
  if (!s) return;
  const now = Date.now();
  if (now - lastSample < 700) return;
  lastSample = now;
  const add = (key, value) => {
    const n = Number(value);
    if (value == null || !Number.isFinite(n)) return;
    const arr = history[key];
    arr.push(n);
    if (arr.length > HISTORY_MAX) arr.shift();
  };
  add("cpu", s.cpu);
  add("ram", s.ram && s.ram.pct);
  add("gpu", s.gpu && s.gpu.pct);
  add("temp", s.cpu_temp != null ? s.cpu_temp : s.gpu_temp);
  add("netDown", s.net && s.net.down);
  add("netUp", s.net && s.net.up);
  add("diskRead", s.disk_io && s.disk_io.read);
  add("diskWrite", s.disk_io && s.disk_io.write);
}

function sampleIfFresh() {
  const s = S.sys;
  if (s && S.conn === "online" && Date.now() - S.lastSync < 15000) pushSample(s);
}

function drawSpark(canvas, series, top) {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(1, canvas.clientWidth || 260);
  const h = Math.max(1, canvas.clientHeight || 64);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  ctx.strokeStyle = "rgba(255,255,255,.06)";
  ctx.lineWidth = 1;
  for (let i = 1; i < 3; i++) {
    const y = Math.round((h / 3) * i) + 0.5;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
    ctx.stroke();
  }
  const all = series.flatMap((s) => s.values);
  if (!all.length) return;
  const max = Math.max(top, ...all, 0.001);
  for (const s of series) {
    const vals = s.values;
    if (!vals.length) continue;
    const step = vals.length > 1 ? w / (vals.length - 1) : 0;
    const points = vals.map((v, i) => [
      vals.length > 1 ? i * step : w,
      h - 2 - (Math.max(0, Math.min(max, v)) / max) * (h - 6),
    ]);
    if (points.length > 1) {
      ctx.beginPath();
      ctx.moveTo(points[0][0], h);
      for (const [x, y] of points) ctx.lineTo(x, y);
      ctx.lineTo(points[points.length - 1][0], h);
      ctx.closePath();
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, s.color + "55");
      grad.addColorStop(1, s.color + "00");
      ctx.fillStyle = grad;
      ctx.fill();
    }
    ctx.beginPath();
    points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.stroke();
    if (points.length === 1) {
      ctx.beginPath();
      ctx.arc(points[0][0], points[0][1], 2.5, 0, Math.PI * 2);
      ctx.fillStyle = s.color;
      ctx.fill();
    }
  }
}

function graphCard(title, series, { unit = "", fixedMax = 0, current, note } = {}) {
  const value = h("strong", { class: "graph-val" }, "—");
  const sub = h("span", { class: "graph-sub" }, "waiting for samples");
  const canvas = h("canvas", { class: "spark", "aria-hidden": "true" });
  const card = h("div", { class: "graph-card" },
    h("div", { class: "graph-head" }, h("span", {}, title), value), canvas, sub);
  const draw = () => {
    const s = S.sys || {};
    const rows = series.map((x) => ({ ...x, values: history[x.key] || [] }));
    const all = rows.flatMap((x) => x.values);
    drawSpark(canvas, rows, fixedMax || Math.max(0.1, ...all) * 1.25);
    value.textContent = current ? current(s) : all.length ? `${Math.round(all[all.length - 1])}${unit}` : "—";
    if (note) sub.textContent = note(s);
    else if (all.length) {
      const avg = all.reduce((a, b) => a + b, 0) / all.length;
      sub.textContent = `min ${Math.round(Math.min(...all))}${unit} · avg ${Math.round(avg)}${unit} · max ${Math.round(Math.max(...all))}${unit}`;
    } else sub.textContent = "waiting for samples";
  };
  return { card, draw };
}

function openGraphs() {
  lastSample = 0;
  sampleIfFresh();
  const s = S.sys || {};
  const cards = [];
  const add = (title, series, opts) => cards.push(graphCard(title, series, opts));
  add("CPU", [{ key: "cpu", color: "#62a8ff" }],
    { unit: "%", fixedMax: 100, current: (x) => `${x.cpu ?? 0}%` });
  add("Memory", [{ key: "ram", color: "#7bd88f" }],
    { unit: "%", fixedMax: 100, current: (x) => x.ram ? `${x.ram.pct}%` : "—" });
  if (s.gpu) add("GPU", [{ key: "gpu", color: "#8a7dff" }],
    { unit: "%", fixedMax: 100, current: (x) => x.gpu ? `${x.gpu.pct}%` : "—",
      note: (x) => x.gpu ? `${x.gpu.name} · ${x.gpu.vram_used} / ${x.gpu.vram_total} GB` : "" });
  if (s.cpu_temp != null || s.gpu_temp != null) add("Temperature", [{ key: "temp", color: "#f0b24a" }],
    { unit: "°C", fixedMax: 100,
      current: (x) => x.cpu_temp != null ? `${x.cpu_temp}°C` : x.gpu_temp != null ? `${x.gpu_temp}°C` : "—",
      note: (x) => x.temps && x.temps.length ? x.temps[0].label : "" });
  add("Network", [{ key: "netDown", color: "#62a8ff" }, { key: "netUp", color: "#7bd88f" }],
    { current: (x) => x.net ? `↓ ${rateText(x.net.down)} / ↑ ${rateText(x.net.up)} MB/s` : "—",
      note: (x) => x.net ? `total ↓ ${x.net.total_down} GB · ↑ ${x.net.total_up} GB` : "" });
  add("Disk I/O", [{ key: "diskRead", color: "#4fd1c5" }, { key: "diskWrite", color: "#f0b24a" }],
    { current: (x) => x.disk_io ? `R ${rateText(x.disk_io.read)} / W ${rateText(x.disk_io.write)} MB/s` : "—",
      note: (x) => x.disk ? `${x.disk.used} / ${x.disk.total} GB used` : "" });

  const sheet = h("div", { class: "graph-sheet" },
    h("div", { class: "sec", style: "margin-bottom:0" },
      h("h2", {}, "System graphs"),
      h("button", { class: "btn small", onclick: closeSheet }, "Close")),
    h("div", { class: "graph-grid" }, cards.map((c) => c.card)),
    h("p", { class: "muted graph-hint" },
      `${s.cpu_name || "Laptop"}${s.cores ? ` · ${s.cores} threads` : ""} · history builds while the Dashboard is open.`));
  openSheet([sheet], { label: "System graphs" });
  register(sheet, () => {
    sampleIfFresh();
    for (const c of cards) c.draw();
  });
}

export function systemMonitorCard() {
  const cpuVal = h("div", { class: "stat-val" }, "—");
  const ramVal = h("div", { class: "stat-val" }, "—");
  const diskVal = h("div", { class: "stat-val" }, "—");
  const batVal = h("div", { class: "stat-val" }, "—");
  const gpuVal = h("div", { class: "stat-val" }, "—");
  const tempVal = h("div", { class: "stat-val" }, "—");
  const netVal = h("div", { class: "stat-val" }, "—");
  const fanVal = h("div", { class: "stat-val" }, "—");
  const uptimeVal = h("div", { class: "stat-val" }, "—");

  const cpuSub = h("div", { class: "stat-sub" }, "Load");
  const ramSub = h("div", { class: "stat-sub" }, "Memory");
  const diskSub = h("div", { class: "stat-sub" }, "Disk");
  const batSub = h("div", { class: "stat-sub" }, "Battery");
  const gpuSub = h("div", { class: "stat-sub" }, "GPU");
  const tempSub = h("div", { class: "stat-sub" }, "Temperature");
  const netSub = h("div", { class: "stat-sub" }, "Network");
  const fanSub = h("div", { class: "stat-sub" }, "Fans");
  const uptimeSub = h("div", { class: "stat-sub" }, "Uptime");

  const statItem = (iconName, val, sub, stat) => h("div", { class: "stat-item", "data-stat": stat },
    h("div", { class: "stat-ico" }, icon(iconName)),
    h("div", { class: "stat-body" }, val, sub));

  const gpuItem = statItem("chip", gpuVal, gpuSub, "gpu");
  const tempItem = statItem("temp", tempVal, tempSub, "temp");
  const fanItem = statItem("fan", fanVal, fanSub, "fan");
  const batItem = statItem("bat", batVal, batSub, "battery");

  const badgeDot = h("span", { class: "dot wait" });
  const badgeText = h("span", {}, "Waiting");
  const el = h("div", { class: "card sys-monitor" },
    h("div", { class: "sec", style: "margin-bottom:8px" },
      h("h2", {}, "System telemetry"),
      h("div", { class: "sys-actions" },
        h("span", { class: "stat-live" }, badgeDot, badgeText),
        h("button", { class: "btn small", onclick: openGraphs }, icon("chart"), "Graphs"))),
    h("div", { class: "stats-grid" },
      statItem("bolt", cpuVal, cpuSub, "cpu"),
      gpuItem,
      statItem("chip", ramVal, ramSub, "ram"),
      tempItem,
      statItem("disk", diskVal, diskSub, "disk"),
      statItem("net", netVal, netSub, "net"),
      fanItem,
      batItem,
      statItem("clock", uptimeVal, uptimeSub, "uptime")));

  register(el, () => {
    const s = S.sys;
    const fresh = S.conn === "online" && s && Date.now() - S.lastSync < 15000;
    badgeDot.className = "dot " + (fresh ? "online" : "wait");
    badgeText.textContent = fresh ? "Live" : S.conn === "online" ? "Stale" : "Offline";
    el.classList.toggle("stale", !fresh);
    if (!s) {
      for (const v of [cpuVal, ramVal, diskVal, batVal, gpuVal, tempVal, netVal, fanVal, uptimeVal]) v.textContent = "—";
      gpuItem.hidden = tempItem.hidden = fanItem.hidden = batItem.hidden = true;
      return;
    }
    if (fresh) sampleIfFresh();

    cpuVal.textContent = `${s.cpu ?? 0}%`;
    const load = Array.isArray(s.load) && s.load.length ? s.load[0].toFixed(2) : "";
    cpuSub.textContent = s.cores ? `${s.cores} threads${load ? ` · load ${load}` : ""}` : "CPU load";

    if (s.ram) {
      ramVal.textContent = `${s.ram.pct}%`;
      ramSub.textContent = `${s.ram.used} / ${s.ram.total} GB`;
    }
    if (s.disk) {
      diskVal.textContent = `${s.disk.pct}%`;
      diskSub.textContent = `${s.disk.used} / ${s.disk.total} GB`;
    }

    gpuItem.hidden = !s.gpu;
    if (s.gpu) {
      gpuVal.textContent = `${s.gpu.pct}%`;
      gpuSub.textContent = `${s.gpu.vram_used} / ${s.gpu.vram_total} GB${s.gpu.temp != null ? ` · ${s.gpu.temp}°C` : ""}`;
    }

    const temp = s.cpu_temp ?? s.gpu_temp;
    tempItem.hidden = temp == null;
    if (temp != null) {
      tempVal.textContent = `${temp}°C`;
      tempSub.textContent = s.cpu_temp != null ? "CPU" : "GPU";
    }

    if (s.net) {
      netVal.textContent = `↓ ${rateText(s.net.down)} MB/s`;
      netSub.textContent = `↑ ${rateText(s.net.up)} MB/s`;
    }

    const fans = Array.isArray(s.fans) ? s.fans : [];
    fanItem.hidden = !fans.length;
    if (fans.length) {
      const top = fans.reduce((a, b) => (a.rpm >= b.rpm ? a : b));
      fanVal.textContent = top.rpm >= 1000 ? `${(top.rpm / 1000).toFixed(1)}k RPM` : `${top.rpm} RPM`;
      fanSub.textContent = `${top.label}${fans.length > 1 ? ` +${fans.length - 1}` : ""}`;
    }

    batItem.hidden = !s.battery;
    if (s.battery) {
      batVal.textContent = `${s.battery.pct}%`;
      batSub.textContent = s.battery.charging ? "Charging ⚡"
        : s.battery.time_left ? `${durationText(s.battery.time_left)} left`
        : (s.battery.status || "Battery");
    }

    if (s.uptime) {
      const hrs = Math.floor(s.uptime / 3600);
      const mins = Math.floor((s.uptime % 3600) / 60);
      uptimeVal.textContent = `${hrs}h ${mins}m`;
      uptimeSub.textContent = "Uptime";
    }
  });

  return el;
}

/* Cooling is deliberately a separate card from telemetry: the RPM values are
   read-only, while Auto/Max is the only fan control this HP driver exposes. */
export function fanCard() {
  const mode = h("span", { class: "fan-mode", "data-mode": "" }, "—");
  const rpm = h("div", { class: "fan-rpm" }, "—");
  const note = h("p", { class: "fan-note" }, "");
  const setMode = async (value, button) => {
    if (S.conn !== "online") { toast("Not connected to your laptop", "error"); return; }
    if (!S.canThermal) { toast("Fan control is disabled for this phone", "error"); return; }
    buzz();
    button.classList.add("pending");
    try {
      const data = await api("POST", "/api/fans/mode", { mode: value });
      if (data.fan_control && S.sys) S.sys = { ...S.sys, fan_control: data.fan_control };
      toast(value === "max" ? "Fans set to Max" : "Fans back to Auto", "success");
      bus.emit("state");
    } catch (e) {
      toast(e.message, "error");
    } finally {
      button.classList.remove("pending");
    }
  };
  const auto = h("button", { class: "btn small", type: "button", "aria-pressed": false,
    onclick: () => setMode("auto", auto) }, "Auto");
  const max = h("button", { class: "btn small", type: "button", "aria-pressed": false,
    onclick: () => setMode("max", max) }, "Max");
  const el = h("div", { class: "card fan-card" },
    h("div", { class: "sec", style: "margin-bottom:8px" },
      h("h2", { class: "fan-title" }, icon("fan"), h("span", {}, "Cooling")),
      mode),
    rpm,
    h("div", { class: "fan-modes" }, auto, max),
    note);

  register(el, () => {
    const fan = S.sys && S.sys.fan_control;
    const supported = Boolean(fan && fan.supported);
    el.hidden = !supported;
    if (!supported) return;
    const fans = Array.isArray(fan.fans) ? fan.fans : [];
    rpm.textContent = fans.length
      ? fans.map((f) => `${f.label} ${f.rpm >= 1000 ? `${(f.rpm / 1000).toFixed(1)}k` : f.rpm} RPM`).join(" · ")
      : "No fan readings";
    mode.textContent = fan.mode === "max" ? "Max" : fan.mode === "auto" ? "Auto" : fan.mode === "manual" ? "Manual" : "—";
    mode.dataset.mode = fan.mode || "";
    const can = S.conn === "online" && Boolean(S.canThermal) && Boolean(fan.control) && Boolean(fan.ready);
    auto.disabled = max.disabled = !can;
    auto.setAttribute("aria-pressed", String(fan.mode === "auto"));
    max.setAttribute("aria-pressed", String(fan.mode === "max"));
    if (!S.canThermal) {
      note.textContent = `Fan control is disabled for this phone. On the laptop: phonedeck allow ${S.meId || "<id>"} thermal`;
    } else if (!fan.control) {
      note.textContent = "This laptop does not expose a writable fan mode.";
    } else if (!fan.helper) {
      note.textContent = "Fan helper not installed. Re-run install.sh on the laptop.";
    } else if (!fan.ready) {
      note.textContent = "Fan helper is not ready. Check that sudo is installed, then re-run install.sh.";
    } else if (fan.manual) {
      note.textContent = "This driver also exposes manual PWM; Auto and Max are the safe choices here.";
    } else {
      note.textContent = "HP driver: Auto or Max only. Max is loud; fan direction cannot be reversed.";
    }
  });
  return el;
}

export async function pressButton(b, el) {
  buzz();
  if (b.confirm) {
    const yes = await confirmDialog({ title: `Run “${b.label || actionText(b.action)}”?`, body: "This button asks for confirmation before it runs.", confirmLabel: "Run" });
    if (!yes) return;
  }
  perform({ type: "press", id: b.id, ...(b.confirm ? { confirmed: true } : {}) }, el);
}
function paintChip(chip, item, fallback = "🚀") {
  chip.replaceChildren();
  if (item && item.icon_url) {
    const img = h("img", { class: "ico-img", src: item.icon_url, alt: "", loading: "lazy", decoding: "async", draggable: "false" });
    img.addEventListener("error", () => {
      img.remove();
      chip.textContent = (item && item.icon) || fallback;
    });
    chip.append(img);
  } else {
    chip.textContent = (item && item.icon) || fallback;
  }
}
/** A tile/app icon chip: real image when the laptop resolved one, emoji otherwise. */
export function iconChip(item, fallback = "🚀") {
  const chip = h("span", { class: "ico-chip" });
  paintChip(chip, item, fallback);
  return chip;
}
function actionText(action) {
  const a = action || {};
  if (a.type === "macro") {
    const n = Array.isArray(a.steps) ? a.steps.length : 0;
    return n ? `Multi-action (${n} step${n === 1 ? "" : "s"})` : "Multi-action";
  }
  if (a.type === "toggle") {
    const labels = (Array.isArray(a.states) ? a.states : []).map((s) => s && s.label).filter(Boolean);
    return labels.length === 2 ? `${labels[0]} / ${labels[1]}` : "Toggle";
  }
  if (a.type === "page") return "Switch page";
  if (a.type === "page_back") return "Back";
  if (a.type === "widget") return widgetLabel(a.value);
  return a.value || a.type || "Button";
}

const clockFmt = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
const clockDateFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
const dateFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric" });
const monthFmt = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" });

function percentText(value) {
  if (value == null || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? `${Math.round(n)}%` : "—";
}

function widgetView(value) {
  const now = new Date();
  if (value === "clock") return { primary: clockFmt.format(now), secondary: clockDateFmt.format(now) };
  if (value === "date") return { primary: dateFmt.format(now), secondary: monthFmt.format(now) };
  if (value === "cpu") {
    const cpu = S.sys && S.sys.cpu;
    return { primary: percentText(cpu), secondary: cpu == null ? "Waiting for laptop" : "CPU load" };
  }
  if (value === "volume") {
    const level = S.vol && S.vol.level != null && Number.isFinite(Number(S.vol.level))
      ? Math.max(0, Math.min(100, Math.round(Number(S.vol.level)))) : null;
    const muted = Boolean(S.vol && S.vol.muted);
    if (muted) return { primary: "Muted", secondary: level == null ? "Master volume" : `${level}% · master` };
    return { primary: level == null ? "—" : `${level}%`, secondary: "Master volume" };
  }
  if (value === "now_playing") {
    const np = S.np || {};
    if (np.title) {
      return { primary: np.title, secondary: np.artist || np.player || "Now playing",
               playing: np.status === "Playing" };
    }
    return { primary: np.player ? "Nothing playing" : "No player",
             secondary: np.player || "Open a player", playing: false };
  }
  return { primary: "—", secondary: "Widget" };
}

function widgetTile(b, onTap) {
  const a = b.action || {};
  const label = b.label || widgetLabel(a.value);
  const value = h("span", { class: "widget-value" });
  const sub = h("span", { class: "widget-sub" });
  const t = h("div", { class: "tile is-widget", "data-widget": a.value || "" },
    h("span", { class: "widget-head" }, iconChip(b, b.icon), h("span", { class: "widget-name" }, label)),
    value, sub, h("span", { class: "tile-state", "aria-hidden": "true" }));
  t.style.setProperty("--c", b.color);
  const update = () => {
    const view = widgetView(a.value);
    value.textContent = view.primary;
    sub.textContent = view.secondary;
    t.classList.toggle("is-active", Boolean(view.playing));
    t.setAttribute("aria-label", `${label}: ${view.primary}. ${view.secondary}`);
  };
  register(t, update);
  if (a.value === "clock" || a.value === "date") registerTick(t, update);
  if (onTap) {
    t.setAttribute("role", "button");
    t.setAttribute("tabindex", "0");
    t.addEventListener("click", () => onTap(b, t));
    t.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onTap(b, t); }
    });
  } else {
    t.setAttribute("role", "group");
  }
  return t;
}

export function deckTile(b, onTap) {
  const a = b.action || {};
  if (a.type === "widget") return widgetTile(b, onTap);
  const text = b.label || actionText(a);
  const macroCount = a.type === "macro" && Array.isArray(a.steps) ? a.steps.length : 0;
  const t = h("button", { class: "tile", "data-need": "conn", "aria-label": text, onclick: () => (onTap || pressButton)(b, t) },
    iconChip(b, b.icon), h("span", { class: "lbl" }, text), h("span", { class: "tile-state", "aria-hidden": "true" }),
    macroCount ? h("span", { class: "tile-tag", "aria-hidden": "true" }, `${macroCount}×`) : null);
  const toggle = (a.type === "media" && a.value === "play-pause") || (a.type === "volume" && a.value === "mute");
  if (toggle || a.type === "toggle") t.setAttribute("aria-pressed", "false");
  if (toggle || a.type === "toggle") t.classList.add("is-toggle");
  if (a.type === "volume") {
    t.append(h("span", { class: "tile-meter", "aria-hidden": "true" }, h("i")));
  }
  t.style.setProperty("--c", b.color);
  let paintedState = -1;
  register(t, () => {
    const np = S.np || {};
    const vol = S.vol;
    if (a.type === "toggle") {
      const on = Boolean(S.toggles && S.toggles[b.id]);
      if (paintedState !== (on ? 1 : 0)) {
        paintedState = on ? 1 : 0;
        const state = Array.isArray(a.states) ? a.states[on ? 1 : 0] : null;
        const label = (state && state.label) || b.label || "Toggle";
        t.querySelector(".lbl").textContent = label;
        paintChip(t.querySelector(".ico-chip"), state && state.icon ? { icon: state.icon } : b, b.icon);
        t.style.setProperty("--c", (state && state.color) || b.color);
        t.setAttribute("aria-label", `${label} (${on ? "on" : "off"})`);
      }
      t.classList.toggle("is-active", on);
      t.setAttribute("aria-pressed", String(on));
    }
    if (a.type === "media" && a.value === "play-pause") {
      const playing = np.status === "Playing";
      t.classList.toggle("is-active", playing);
      t.setAttribute("aria-pressed", String(playing));
      t.setAttribute("aria-label", `${b.label || "Play / Pause"} (${playing ? "playing" : "paused"})`);
    }
    if (a.type === "volume") {
      const level = vol && Number.isFinite(vol.level) ? Math.max(0, Math.min(100, vol.level)) : 0;
      t.style.setProperty("--level", `${level}%`);
      t.classList.toggle("is-muted", Boolean(vol && vol.muted));
      if (a.value === "mute") {
        const muted = Boolean(vol && vol.muted);
        t.classList.toggle("is-active", muted);
        t.setAttribute("aria-pressed", String(muted));
        t.setAttribute("aria-label", `${b.label || "Mute"} (${muted ? "muted" : "sound on"})`);
      }
    }
  });
  return t;
}
/* Stream Deck+ style touch strip: now playing on the left, master volume on the right.
   It lives on the Deck screen so the most-used controls are always one thumb away. */
export function deckStrip() {
  let dragging = false;
  const art = h("div", { class: "strip-art" }, icon("music"));
  const title = h("strong", { class: "strip-title" }, "No player");
  const sub = h("span", { class: "strip-sub" }, "Open a player");
  const play = h("button", { class: "strip-btn", "aria-label": "Play or pause", "data-need": "player",
    onclick: (e) => { buzz(); perform({ type: "media", value: "play-pause" }, e.currentTarget); } }, icon("play"));
  const mute = h("button", { class: "strip-btn", "aria-label": "Mute or unmute", "data-need": "mixer",
    onclick: (e) => { buzz(); perform({ type: "volume", value: "mute" }, e.currentTarget); } }, icon("vol"));
  const slider = h("input", { type: "range", class: "strip-range", min: 0, max: 100, value: 0,
    "aria-label": "Master volume", "data-need": "mixer" });
  const out = h("output", { class: "strip-out" }, "0");
  const el = h("div", { class: "deck-strip" },
    h("div", { class: "strip-np" }, art, h("div", { class: "strip-text" }, title, sub), play),
    h("div", { class: "strip-vol" }, mute, slider, out));

  const paint = () => { slider.style.setProperty("--fill", slider.value + "%"); out.textContent = slider.value; };
  let lastSent = 0;
  slider.addEventListener("input", () => {
    dragging = true;
    paint();
    const now = Date.now();
    if (now - lastSent > 70) { lastSent = now; send({ type: "volume", level: Number(slider.value) }); }
  });
  const end = () => { dragging = false; };
  slider.addEventListener("pointerup", end);
  slider.addEventListener("pointercancel", end);
  slider.addEventListener("blur", end);
  slider.addEventListener("change", () => {
    perform({ type: "volume", level: Number(slider.value) }, el);
    setTimeout(end, 400);
  });

  register(el, () => {
    const np = S.np || {};
    const playing = np.status === "Playing";
    title.textContent = np.title || (np.player ? "Nothing playing" : "No player");
    sub.textContent = np.title ? (np.artist || np.player || "") : np.player ? np.player : "Open a player";
    const url = np.art ? safeArtUrl(np.art) : "";
    art.style.backgroundImage = url ? `url(${JSON.stringify(url)})` : "";
    art.replaceChildren(...(url ? [] : [icon("music")]));
    play.querySelector("use").setAttribute("href", playing ? "#i-pause" : "#i-play");
    play.setAttribute("aria-label", playing ? "Pause" : "Play");
    if (S.vol && !dragging) { slider.value = S.vol.level; paint(); }
    const silent = Boolean(S.vol && (S.vol.muted || S.vol.level === 0));
    mute.querySelector("use").setAttribute("href", silent ? "#i-mute" : "#i-vol");
    mute.setAttribute("aria-pressed", String(Boolean(S.vol && S.vol.muted)));
    syncDisabled(el);
  });
  return el;
}

export function appTile(a, compact = false) {
  const open = async () => {
    buzz();
    if (await perform({ type: "launch", app: a.id }, t)) toast(`Opened ${a.name}`, "success");   // only after the laptop confirms
  };
  const t = compact
    ? h("button", { class: "tile", "data-need": "conn", "aria-label": `Open ${a.name}`, onclick: open }, iconChip(a, a.icon), h("span", { class: "lbl" }, a.name))
    : h("button", { class: "tile app-card", "data-need": "conn", "aria-label": `Open ${a.name}`, onclick: open },
        iconChip(a, a.icon), h("span", { class: "lbl" }, a.name), h("span", { class: "muted" }, "Open"));
  return t;
}
