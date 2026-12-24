/* Components used on more than one screen: media player, volume, deck tiles, app tiles. */
import { S, ago, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, safeArtUrl, syncDisabled, toast } from "./core.js";
import { api, perform, send } from "./conn.js";
import { acquireLevels, releaseLevels } from "./levels.js";

/* Widget keys: display-only tiles that paint live values from the same hub state as the cards.
   The first five keys are the original catalog and keep their exact tile structure. */
export const WIDGETS = [
  ["clock", "Clock"], ["date", "Date"], ["cpu", "CPU"], ["volume", "Volume"], ["now_playing", "Now playing"],
  ["cpu_gauge", "CPU gauge"], ["cpu_activity", "CPU activity"], ["ram_monitor", "RAM monitor"],
  ["gpu_monitor", "GPU monitor"], ["temperature_monitor", "Temperature monitor"],
  ["network_monitor", "Network monitor"], ["disk_monitor", "Disk monitor"], ["system_overview", "System overview"],
  ["digital_clock", "Digital clock"], ["analog_clock", "Analog clock"], ["world_clock", "World clock"],
  ["date_calendar", "Date calendar"], ["pomodoro_timer", "Pomodoro timer"], ["stopwatch", "Stopwatch"],
  ["countdown_timer", "Countdown timer"],
  ["album_art", "Album art"], ["audio_spectrum", "Audio spectrum"], ["volume_gauge", "Volume gauge"],
  ["media_status", "Media status"], ["audio_output", "Audio output"],
  ["network_speed", "Network speed"], ["wifi_status", "Wi-Fi status"],
  ["connection_quality", "Connection quality"], ["network_traffic", "Network traffic"],
  ["text_display", "Text display"], ["image_display", "Image display"], ["progress_bar", "Progress bar"],
  ["counter", "Counter"], ["status_indicator", "Status indicator"], ["shortcut_info", "Shortcut information"],
];
export const WIDGET_ICONS = {
  clock: "🕒", date: "📅", cpu: "📊", volume: "🔊", now_playing: "🎵",
  cpu_gauge: "🎛️", cpu_activity: "📈", ram_monitor: "🧠", gpu_monitor: "🎮", temperature_monitor: "🌡️",
  network_monitor: "🌐", disk_monitor: "💾", system_overview: "🖥️",
  digital_clock: "🕒", analog_clock: "🕰️", world_clock: "🌍", date_calendar: "📅",
  pomodoro_timer: "🍅", stopwatch: "⏱️", countdown_timer: "⏳",
  album_art: "🖼️", audio_spectrum: "🎚️", volume_gauge: "🔊", media_status: "▶️", audio_output: "🔈",
  network_speed: "⚡", wifi_status: "📶", connection_quality: "📡", network_traffic: "📊",
  text_display: "🔤", image_display: "🖼️", progress_bar: "📊", counter: "🔢",
  status_indicator: "🚦", shortcut_info: "ℹ️",
};
export const WIDGET_CATEGORIES = {
  clock: "time", date: "time", digital_clock: "time", analog_clock: "time", world_clock: "time",
  date_calendar: "time", pomodoro_timer: "time", stopwatch: "time", countdown_timer: "time",
  cpu: "system", cpu_gauge: "system", cpu_activity: "system", ram_monitor: "system", gpu_monitor: "system",
  temperature_monitor: "system", network_monitor: "network", disk_monitor: "system", system_overview: "system",
  now_playing: "media", album_art: "media", audio_spectrum: "media", volume: "media", volume_gauge: "media",
  media_status: "media", audio_output: "media",
  network_speed: "network", wifi_status: "network", connection_quality: "network", network_traffic: "network",
  text_display: "custom", image_display: "custom", progress_bar: "custom", counter: "custom",
  status_indicator: "custom", shortcut_info: "custom",
};
export const WIDGET_CATEGORY_LABELS = {
  system: "System", time: "Time", media: "Media", network: "Network", custom: "Custom",
};
export const WIDGET_CATEGORY_ORDER = ["system", "time", "media", "network", "custom"];
const WIDGET_NAMES = new Map(WIDGETS);
const widgetLabel = (value) => WIDGET_NAMES.get(value) || "Widget";
export const widgetCategory = (value) => WIDGET_CATEGORIES[value] || "custom";

const DEFAULT_OPTIONS = {
  style: "", metric: "auto", refresh: 2, accent: "", warn: 80, critical: 95, compact: false,
  timezone: "", duration: 0, text: "", image: "", progress: 50, counter: 0, target: 100,
  state: "ok", detail: "",
};
const WIDGET_DEFAULTS = {
  pomodoro_timer: { duration: 1500 },
  countdown_timer: { duration: 300 },
  clock: { style: "digital" },
  digital_clock: { style: "large" },
  date: { style: "minimal" },
  date_calendar: { style: "minimal" },
  cpu: { style: "linear" },
  volume: { style: "linear" },
  cpu_gauge: { style: "ring" },
  ram_monitor: { style: "ring" },
  gpu_monitor: { style: "ring" },
  temperature_monitor: { style: "ring" },
  disk_monitor: { style: "ring" },
  volume_gauge: { style: "ring" },
  audio_spectrum: { style: "bars" },
  analog_clock: { style: "analog" },
  world_clock: { style: "digital" },
  progress_bar: { style: "linear" },
};
const STYLE_CHOICES = {
  gauge: [["ring", "Ring"], ["linear", "Linear"], ["minimal", "Minimal"]],
  graph: [["line", "Line graph"], ["bars", "Bars"], ["minimal", "Minimal"]],
  clock: [["digital", "Digital"], ["large", "Large digits"], ["minimal", "Minimal"]],
  analog: [["analog", "Analog face"], ["minimal", "Minimal"]],
  spectrum: [["bars", "Bars"], ["mirror", "Mirrored bars"]],
  simple: [["minimal", "Minimal"], ["compact", "Compact"]],
};
const METRIC_CHOICES = {
  temperature_monitor: [["auto", "Auto (highest)"], ["cpu", "CPU"], ["gpu", "GPU"]],
  system_overview: [["auto", "CPU + RAM"], ["cpu", "CPU"], ["ram", "RAM"], ["gpu", "GPU"]],
  network_speed: [["auto", "Both"], ["down", "Download"], ["up", "Upload"]],
  network_traffic: [["auto", "Both"], ["total_down", "Total down"], ["total_up", "Total up"]],
};
const WIDGET_FIELDS = {
  clock: ["style", "timezone", "compact"],
  digital_clock: ["style", "timezone", "compact"],
  analog_clock: ["style", "timezone", "accent", "compact"],
  world_clock: ["timezone", "style", "compact"],
  date: ["style", "compact"],
  date_calendar: ["style", "compact"],
  pomodoro_timer: ["duration", "accent", "compact"],
  stopwatch: ["accent", "compact"],
  countdown_timer: ["duration", "accent", "compact"],
  cpu: ["accent", "warn", "critical", "compact"],
  cpu_gauge: ["style", "accent", "warn", "critical", "compact"],
  ram_monitor: ["style", "accent", "warn", "critical", "compact"],
  gpu_monitor: ["style", "accent", "warn", "critical", "compact"],
  temperature_monitor: ["style", "metric", "accent", "warn", "critical", "compact"],
  disk_monitor: ["style", "accent", "warn", "critical", "compact"],
  network_monitor: ["style", "refresh", "accent", "compact"],
  network_speed: ["metric", "refresh", "accent", "compact"],
  network_traffic: ["metric", "refresh", "accent", "compact"],
  system_overview: ["metric", "accent", "compact"],
  cpu_activity: ["style", "refresh", "accent", "compact"],
  volume: ["accent", "compact"],
  volume_gauge: ["style", "accent", "compact"],
  now_playing: ["compact"],
  album_art: ["accent", "compact"],
  audio_spectrum: ["style", "accent", "compact"],
  media_status: ["compact"],
  audio_output: ["compact"],
  wifi_status: ["compact"],
  connection_quality: ["compact"],
  text_display: ["text", "accent", "compact"],
  image_display: ["image", "text", "compact"],
  progress_bar: ["style", "progress", "accent", "compact"],
  counter: ["counter", "target", "accent", "compact"],
  status_indicator: ["state", "text", "accent", "compact"],
  shortcut_info: ["text", "detail", "compact"],
};

function optionNumber(raw, fallback, low, high) {
  const n = Number(raw);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(low, Math.min(high, Math.round(n)));
}
export function widgetDefaults(value, raw) {
  const base = { ...DEFAULT_OPTIONS, ...(WIDGET_DEFAULTS[value] || {}) };
  if (raw && typeof raw === "object") {
    for (const key of ["style", "metric", "state", "timezone", "text", "detail", "accent", "image"]) {
      if (typeof raw[key] === "string") base[key] = raw[key];
    }
    if (typeof raw.compact === "boolean") base.compact = raw.compact;
    if (raw.refresh != null) base.refresh = optionNumber(raw.refresh, base.refresh, 1, 60);
    if (raw.warn != null) base.warn = optionNumber(raw.warn, base.warn, 0, 100);
    if (raw.critical != null) base.critical = optionNumber(raw.critical, base.critical, 0, 100);
    if (raw.duration != null) base.duration = Number(raw.duration) === 0 ? 0 : optionNumber(raw.duration, base.duration, 1, 86400);
    if (raw.progress != null) base.progress = optionNumber(raw.progress, base.progress, 0, 100);
    if (raw.counter != null) base.counter = optionNumber(raw.counter, base.counter, -1000000000, 1000000000);
    if (raw.target != null) base.target = optionNumber(raw.target, base.target, 1, 1000000000);
  }
  if (!/^#[0-9a-fA-F]{6}$/.test(base.accent)) base.accent = "";
  return base;
}

/* Build only the option controls relevant to the selected widget type. */
export function widgetOptionsEditor(value, current, onChange) {
  const opts = widgetDefaults(value, current);
  const box = h("div", { class: "widget-options" });
  const fields = WIDGET_FIELDS[value] || ["compact"];
  const publish = () => onChange({ ...opts });
  for (const key of fields) {
    const id = `ed-widget-${key}`;
    if (key === "compact") {
      const input = h("input", { type: "checkbox", id, checked: opts.compact });
      input.onchange = () => { opts.compact = input.checked; publish(); };
      box.append(h("div", { class: "field" }, h("label", { class: "check", for: id }, input, "Compact presentation")));
      continue;
    }
    let input;
    if (key === "style") {
      const group = STYLE_CHOICES[value === "audio_spectrum" ? "spectrum"
        : ["analog_clock"].includes(value) ? "analog"
        : ["clock", "digital_clock", "world_clock"].includes(value) ? "clock"
        : ["cpu_activity", "network_monitor", "network_speed", "network_traffic"].includes(value) ? "graph"
        : ["cpu_gauge", "ram_monitor", "gpu_monitor", "temperature_monitor", "disk_monitor", "volume_gauge", "progress_bar"].includes(value) ? "gauge"
        : "simple"];
      input = h("select", { id }, group.map(([v, label]) => h("option", { value: v, selected: opts.style === v }, label)));
      input.onchange = () => { opts.style = input.value; publish(); };
    } else if (key === "metric") {
      const choices = METRIC_CHOICES[value] || [["auto", "Auto"]];
      input = h("select", { id }, choices.map(([v, label]) => h("option", { value: v, selected: opts.metric === v }, label)));
      input.onchange = () => { opts.metric = input.value; publish(); };
    } else if (key === "state") {
      input = h("select", { id }, [["ok", "OK"], ["warn", "Warning"], ["danger", "Critical"], ["off", "Off"]]
        .map(([v, label]) => h("option", { value: v, selected: opts.state === v }, label)));
      input.onchange = () => { opts.state = input.value; publish(); };
    } else if (key === "accent") {
      input = h("input", { type: "text", id, maxlength: 7, value: opts.accent, placeholder: "Theme accent",
        autocomplete: "off", spellcheck: "false" });
      input.oninput = () => { opts.accent = input.value.trim(); publish(); };
    } else if (["refresh", "warn", "critical", "duration", "progress", "counter", "target"].includes(key)) {
      const bounds = {
        refresh: [1, 60, 1], warn: [0, 100, 1], critical: [0, 100, 1], duration: [1, 86400, 1],
        progress: [0, 100, 1], counter: [-1000000000, 1000000000, 1], target: [1, 1000000000, 1],
      }[key];
      input = h("input", { type: "number", id, value: String(opts[key]), min: String(bounds[0]), max: String(bounds[1]),
        step: String(bounds[2]), inputmode: "numeric" });
      input.oninput = () => {
        const n = Number(input.value);
        if (Number.isFinite(n)) { opts[key] = Math.max(bounds[0], Math.min(bounds[1], Math.round(n))); publish(); }
      };
    } else if (key === "timezone") {
      input = h("input", { type: "text", id, maxlength: 64, value: opts.timezone, placeholder: "Europe/Berlin",
        autocomplete: "off", spellcheck: "false" });
      input.oninput = () => { opts.timezone = input.value.trim(); publish(); };
    } else if (key === "image") {
      input = h("input", { type: "text", id, maxlength: 256, value: opts.image, placeholder: "/api/icons/…",
        autocomplete: "off", spellcheck: "false" });
      input.oninput = () => { opts.image = input.value.trim(); publish(); };
    } else {
      input = h("input", { type: "text", id, maxlength: 80, value: opts[key] || "", autocomplete: "off" });
      input.oninput = () => { opts[key] = input.value; publish(); };
    }
    const labels = {
      style: "Visual style", metric: "Metric", accent: "Accent colour", refresh: "Refresh (seconds)",
      warn: "Warning at", critical: "Critical at", timezone: "Timezone", duration: "Duration (seconds)",
      text: "Display text", detail: "Detail line", image: "Image path", progress: "Progress (%)",
      counter: "Counter value", target: "Target value",
    };
    const helper = key === "accent" ? h("p", { class: "helper-text" }, "Leave blank to use the key colour.")
      : key === "timezone" ? h("p", { class: "helper-text" },
        value === "world_clock" ? "IANA name, for example Asia/Tokyo. Blank shows UTC."
          : "IANA name, for example Asia/Tokyo. Blank uses this phone's timezone.")
      : key === "image" ? h("p", { class: "helper-text" }, "Use an uploaded icon path on this laptop, or leave blank to use the key icon.")
      : key === "duration" ? h("p", { class: "helper-text" },
        "Seconds. Tap the timer key to start or pause; use the buttons to lap, skip or reset.")
      : null;
    box.append(h("div", { class: "field" }, h("label", { for: id }, labels[key] || key), input, helper));
  }
  return box;
}

/* Time-based tiles tick once a second while any of them is still on screen. */
const tickers = new Set();
let tickTimer = 0;
function registerTick(el, update) {
  tickers.add({ el, update });
  if (tickTimer) return;
  tickTimer = setInterval(() => {
    for (const item of [...tickers]) {
      if (!item.el.isConnected) tickers.delete(item);
      else if (!inHiddenAncestor(item.el)) item.update();
    }
    if (!tickers.size) { clearInterval(tickTimer); tickTimer = 0; }
  }, 1000);
}

/* Live widgets refresh themselves whenever state or connection changes. Ones that left the page,
   or live on a hidden screen, drop out so removed/hidden widgets do no work. */
const live = new Set();
const spectrums = new Set();
function inHiddenAncestor(el) { const parent = el.parentElement; return Boolean(parent && parent.closest("[hidden]")); }
/* An element that hides itself (for example an unavailable card) must still receive updates so it
   can show up again; only removed nodes and nodes inside a hidden screen or container are skipped. */
function isHidden(el) { return !el.isConnected || inHiddenAncestor(el); }
function register(el, update, cleanup) { const entry = { el, update, cleanup }; live.add(entry); update(); return entry; }
function pruneLive() {
  for (const w of [...live]) {
    if (!w.el.isConnected) { live.delete(w); try { w.cleanup?.(); } catch { /* already gone */ } }
  }
  for (const s of [...spectrums]) {
    if (!s.el.isConnected) {
      spectrums.delete(s);
      if (s.acquired) { releaseLevels(s); s.acquired = false; }
      if (s.off) { const off = s.off; s.off = null; try { off(); } catch { /* already gone */ } }
    }
  }
}
function refreshAll() {
  pruneLive();
  for (const w of [...live]) { if (!isHidden(w.el)) w.update(); }
}
function syncSpectrums() {
  pruneLive();
  for (const s of [...spectrums]) {
    const visible = !isHidden(s.el);
    if (visible && !s.acquired) { acquireLevels(s); s.acquired = true; }
    else if (!visible && s.acquired) { releaseLevels(s); s.acquired = false; }
  }
}
bus.on("state", refreshAll);
bus.on("conn", refreshAll);
bus.on("devices_loaded", refreshAll);   // a capability can be granted while this screen is open
bus.on("screen", () => { refreshAll(); syncSpectrums(); });
bus.on("config", () => { pruneLive(); syncSpectrums(); });
window.addEventListener("resize", () => { if (S.screen === "deck") refreshAll(); }, { passive: true });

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
    const controllable = Boolean(np.player || np.controllable);
    title.textContent = np.title || (controllable ? "Nothing playing" : "No media player");
    sub.textContent = np.title ? (np.artist || np.player) : np.player ? `${np.player} is open`
      : np.controllable ? "System media keys control the active app"
      : "Start Spotify or any media player on your laptop";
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

function drawSpark(canvas, series, top, mode = "line") {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.max(1, canvas.clientWidth || 260);
  const h = Math.max(1, canvas.clientHeight || 64);
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (mode !== "minimal") {
    ctx.strokeStyle = "rgba(255,255,255,.06)";
    ctx.lineWidth = 1;
    for (let i = 1; i < 3; i++) {
      const y = Math.round((h / 3) * i) + 0.5;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(w, y);
      ctx.stroke();
    }
  }
  const all = series.flatMap((s) => s.values);
  if (!all.length) return;
  const max = Math.max(top, ...all, 0.001);
  if (mode === "bars") {
    const count = Math.max(...series.map((s) => s.values.length), 0);
    if (!count) return;
    const groupW = w / count;
    const barW = Math.max(1, groupW * 0.72 / Math.max(1, series.length));
    series.forEach((s, si) => {
      const vals = s.values;
      ctx.fillStyle = s.color;
      vals.forEach((v, i) => {
        const bh = Math.max(1, (Math.max(0, Math.min(max, v)) / max) * (h - 4));
        const x = i * groupW + (groupW - barW * series.length) / 2 + si * barW;
        ctx.fillRect(x, h - bh, Math.max(1, barW - 0.5), bh);
      });
    });
    return;
  }
  for (const s of series) {
    const vals = s.values;
    if (!vals.length) continue;
    const step = vals.length > 1 ? w / (vals.length - 1) : 0;
    const points = vals.map((v, i) => [
      vals.length > 1 ? i * step : w,
      h - 2 - (Math.max(0, Math.min(max, v)) / max) * (h - 6),
    ]);
    if (points.length > 1 && mode !== "minimal") {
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
    ctx.lineWidth = mode === "minimal" ? 1.5 : 2;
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
const calendarFmt = new Intl.DateTimeFormat(undefined, { weekday: "short", month: "short" });
const timeFmtCache = new Map();
const dateFmtCache = new Map();

function timeFmtFor(tz, withSeconds = true) {
  if (!tz) return withSeconds ? clockFmt : new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", hour12: false });
  const key = `${tz}|${withSeconds ? "s" : "m"}`;
  if (timeFmtCache.has(key)) return timeFmtCache.get(key);
  try {
    const fmt = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit",
      ...(withSeconds ? { second: "2-digit" } : {}), hour12: false, timeZone: tz });
    timeFmtCache.set(key, fmt);
    return fmt;
  } catch {
    timeFmtCache.set(key, null);
    return null;
  }
}
function dateFmtFor(tz) {
  if (!tz) return clockDateFmt;
  if (dateFmtCache.has(tz)) return dateFmtCache.get(tz);
  try {
    const fmt = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short", timeZone: tz });
    dateFmtCache.set(tz, fmt);
    return fmt;
  } catch {
    dateFmtCache.set(tz, null);
    return null;
  }
}
function timerText(seconds) {
  const s = Math.max(0, Math.ceil(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}
function safeWidgetImage(raw) {
  if (typeof raw !== "string" || !raw || raw.length > 256) return "";
  return /^\/api\/(?:icons|art)\/[0-9a-f]{24}$/.test(raw) ? raw : "";
}

/* Tiny shared cache for the Audio Output widget. It only reads /api/outputs, at most once
   every 15 seconds, and only while an Audio Output widget is mounted and visible. */
const outputsCache = { data: null, at: 0, loading: null, error: false };
function outputsCacheFresh() {
  return Boolean(outputsCache.at) && Date.now() - outputsCache.at < 15000;
}
function loadOutputsCache() {
  if (S.conn !== "online") return Promise.resolve();
  if (outputsCache.loading) return outputsCache.loading;
  if (outputsCacheFresh()) return Promise.resolve();
  outputsCache.loading = api("GET", "/api/outputs")
    .then((data) => { outputsCache.data = data; outputsCache.at = Date.now(); outputsCache.error = false; })
    .catch(() => { outputsCache.error = true; outputsCache.at = Date.now(); })
    .finally(() => { outputsCache.loading = null; });
  return outputsCache.loading;
}

function percentText(value) {
  if (value == null || value === "") return "—";
  const n = Number(value);
  return Number.isFinite(n) ? `${Math.round(n)}%` : "—";
}
function percentLevel(value) {
  if (value == null || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? Math.max(0, Math.min(100, Math.round(n))) : null;
}
function appName(value) {
  const name = String(value || "").trim();
  return name ? name.charAt(0).toUpperCase() + name.slice(1) : "";
}
function pickTemp(s, metric) {
  if (metric === "cpu") return s.cpu_temp != null ? { c: s.cpu_temp, label: "CPU" } : null;
  if (metric === "gpu") return s.gpu_temp != null ? { c: s.gpu_temp, label: "GPU" } : null;
  const rows = [];
  if (s.cpu_temp != null) rows.push({ c: s.cpu_temp, label: "CPU" });
  if (s.gpu_temp != null) rows.push({ c: s.gpu_temp, label: "GPU" });
  if (!rows.length) return null;
  return rows.reduce((a, b) => (b.c > a.c ? b : a));
}
function netMetric(net, metric) {
  if (metric === "down") return `↓ ${rateText(net.down)} MB/s`;
  if (metric === "up") return `↑ ${rateText(net.up)} MB/s`;
  return `↓ ${rateText(net.down)} · ↑ ${rateText(net.up)} MB/s`;
}

function widgetView(value, opts = DEFAULT_OPTIONS, label = "") {
  const now = new Date();
  const s = S.sys || {};
  const np = S.np || {};
  const app = appName(np.player);
  const controllable = Boolean(np.player || np.controllable);
  if (value === "clock" || value === "digital_clock" || value === "world_clock") {
    const tz = opts.timezone || (value === "world_clock" ? "UTC" : "");
    const fmt = timeFmtFor(tz, true);
    if (!fmt) return { primary: "Invalid timezone", secondary: tz || "Check timezone", unavailable: true };
    const dfmt = dateFmtFor(tz);
    return { primary: fmt.format(now), secondary: value === "world_clock" ? (tz || "UTC") : (dfmt ? dfmt.format(now) : clockDateFmt.format(now)) };
  }
  if (value === "analog_clock") {
    const tz = opts.timezone || "";
    const fmt = timeFmtFor(tz, false);
    if (!fmt) return { primary: "Invalid timezone", secondary: tz || "Check timezone", unavailable: true };
    return { primary: fmt.format(now), secondary: tz || "Local time" };
  }
  if (value === "date") {
    return { primary: dateFmt.format(now), secondary: monthFmt.format(now) };
  }
  if (value === "date_calendar") {
    return { primary: String(now.getDate()), secondary: calendarFmt.format(now) };
  }
  if (value === "cpu" || value === "cpu_gauge") {
    const cpu = S.sys && S.sys.cpu;
    const level = percentLevel(cpu);
    return { primary: percentText(cpu), secondary: cpu == null ? "Waiting for laptop" : "CPU load", level };
  }
  if (value === "cpu_activity") {
    const cpu = s.cpu;
    const level = percentLevel(cpu);
    const vals = history.cpu || [];
    const note = vals.length
      ? `min ${Math.round(Math.min(...vals))}% · max ${Math.round(Math.max(...vals))}%`
      : "Waiting for samples";
    return { primary: percentText(cpu), secondary: note, level };
  }
  if (value === "ram_monitor") {
    if (!s.ram) return { primary: "—", secondary: S.sys ? "Unavailable" : "Waiting for laptop", unavailable: true };
    return { primary: percentText(s.ram.pct), secondary: `${s.ram.used} / ${s.ram.total} GB`, level: percentLevel(s.ram.pct) };
  }
  if (value === "gpu_monitor") {
    if (!s.gpu) return { primary: "—", secondary: S.sys ? "GPU unavailable" : "Waiting for laptop", unavailable: true };
    return { primary: percentText(s.gpu.pct),
      secondary: `${s.gpu.name}${s.gpu.temp != null ? ` · ${s.gpu.temp}°C` : ""}`, level: percentLevel(s.gpu.pct) };
  }
  if (value === "temperature_monitor") {
    if (!S.sys) return { primary: "—", secondary: "Waiting for laptop", unavailable: true };
    const temp = pickTemp(s, opts.metric);
    if (!temp) return { primary: "—", secondary: "No temperature sensor", unavailable: true };
    return { primary: `${temp.c}°C`, secondary: temp.label, level: Math.max(0, Math.min(100, Number(temp.c) || 0)) };
  }
  if (value === "network_monitor" || value === "network_speed") {
    if (!s.net) return { primary: "—", secondary: S.sys ? "Network unavailable" : "Waiting for laptop", unavailable: true };
    if (value === "network_speed") {
      const primary = opts.metric === "down" ? `↓ ${rateText(s.net.down)} MB/s`
        : opts.metric === "up" ? `↑ ${rateText(s.net.up)} MB/s` : netMetric(s.net, "auto");
      return { primary, secondary: "Network speed", level: null };
    }
    return { primary: `↓ ${rateText(s.net.down)} MB/s`, secondary: `↑ ${rateText(s.net.up)} MB/s`, level: null };
  }
  if (value === "network_traffic") {
    if (!s.net) return { primary: "—", secondary: S.sys ? "Traffic unavailable" : "Waiting for laptop", unavailable: true };
    const primary = opts.metric === "total_down" ? `↓ ${s.net.total_down} GB`
      : opts.metric === "total_up" ? `↑ ${s.net.total_up} GB`
      : `↓ ${s.net.total_down} · ↑ ${s.net.total_up} GB`;
    return { primary, secondary: "Session traffic", level: null };
  }
  if (value === "wifi_status") {
    if (!S.sys) return { primary: "—", secondary: "Waiting for laptop", unavailable: true };
    const wifi = s.wifi;
    if (!wifi) return { primary: "Unavailable", secondary: "Laptop does not report Wi-Fi", unavailable: true };
    if (!wifi.connected) {
      return { primary: "Disconnected", secondary: wifi.interface || "Wi-Fi adapter", unavailable: true, level: null };
    }
    const quality = wifi.quality != null && Number.isFinite(Number(wifi.quality))
      ? Math.max(0, Math.min(100, Math.round(Number(wifi.quality)))) : null;
    const detail = [wifi.interface, wifi.signal_dbm != null ? `${wifi.signal_dbm} dBm` : null]
      .filter(Boolean).join(" · ");
    return { primary: quality == null ? "Connected" : `${quality}%`,
      secondary: detail || "Wi-Fi connected", level: quality };
  }
  if (value === "connection_quality") {
    if (S.conn !== "online") {
      return { primary: S.conn === "connecting" ? "Connecting…" : "Offline",
        secondary: S.conn === "connecting" ? "Phone to laptop" : "Trying to reconnect", unavailable: true, level: null };
    }
    const age = S.lastSync ? Date.now() - S.lastSync : 0;
    const grade = age < 5000 ? "Good" : age < 15000 ? "Lagging" : "Stale";
    const wifi = s.wifi;
    const wifiNote = wifi && wifi.connected && wifi.quality != null
      ? ` · Wi-Fi ${Math.max(0, Math.min(100, Math.round(Number(wifi.quality))))}%` : "";
    return { primary: grade, secondary: `Synced ${S.lastSync ? ago(S.lastSync) : "just now"}${wifiNote}`,
      level: grade === "Good" ? 92 : grade === "Lagging" ? 55 : 20 };
  }
  if (value === "disk_monitor") {
    if (!s.disk) return { primary: "—", secondary: S.sys ? "Disk unavailable" : "Waiting for laptop", unavailable: true };
    return { primary: percentText(s.disk.pct), secondary: `${s.disk.used} / ${s.disk.total} GB`, level: percentLevel(s.disk.pct) };
  }
  if (value === "system_overview") {
    if (!S.sys) return { primary: "—", secondary: "Waiting for laptop", unavailable: true };
    const ram = s.ram ? percentText(s.ram.pct) : "—";
    const temp = pickTemp(s, "auto");
    if (opts.metric === "ram") return { primary: ram, secondary: s.ram ? `${s.ram.used} / ${s.ram.total} GB` : "Unavailable", level: percentLevel(s.ram && s.ram.pct) };
    if (opts.metric === "gpu") return { primary: s.gpu ? percentText(s.gpu.pct) : "—", secondary: s.gpu ? s.gpu.name : "GPU unavailable", level: percentLevel(s.gpu && s.gpu.pct), unavailable: !s.gpu };
    const cpu = percentText(s.cpu);
    return { primary: cpu, secondary: `RAM ${ram}${temp ? ` · ${temp.c}°C` : ""}`, level: percentLevel(s.cpu) };
  }
  if (value === "volume" || value === "volume_gauge") {
    const level = S.vol && S.vol.level != null && Number.isFinite(Number(S.vol.level))
      ? Math.max(0, Math.min(100, Math.round(Number(S.vol.level)))) : null;
    const muted = Boolean(S.vol && S.vol.muted);
    if (muted) return { primary: "Muted", secondary: level == null ? "Master volume" : `${level}% · master`, level, muted: true };
    return { primary: level == null ? "—" : `${level}%`, secondary: "Master volume", level, muted: false };
  }
  if (value === "now_playing" || value === "album_art") {
    if (np.title) {
      return { primary: np.title, secondary: [np.artist, app].filter(Boolean).join(" · ") || "Now playing",
               playing: np.status === "Playing" };
    }
    return { primary: controllable ? "Nothing playing" : "No player",
             secondary: app || (np.controllable ? "System media keys" : "Open a player"), playing: false };
  }
  if (value === "media_status") {
    if (np.title) {
      return { primary: np.title, secondary: `${np.status || "Open"}${app ? ` · ${app}` : ""}`, playing: np.status === "Playing" };
    }
    return { primary: controllable ? "Nothing playing" : "No player",
             secondary: app || (np.controllable ? "System media keys" : "Open a player"), playing: false };
  }
  if (value === "audio_output") {
    if (S.conn !== "online") return { primary: "—", secondary: "Offline", unavailable: true };
    if (outputsCache.error) return { primary: "Unavailable", secondary: "Could not read outputs", unavailable: true };
    const data = outputsCache.data;
    if (!data) return { primary: "Reading…", secondary: "Output device", level: null };
    if (!data.available) return { primary: "Unavailable", secondary: data.reason || "Output switching unavailable", unavailable: true };
    const current = Array.isArray(data.outputs) ? data.outputs.find((o) => o.default) : null;
    if (!current) return { primary: "No output", secondary: "No default device", unavailable: true };
    return { primary: current.name || "Default output", secondary: "Audio output", level: null };
  }
  if (value === "audio_spectrum") {
    const m = S.levels;
    if (!m) return { primary: "—", secondary: S.conn === "online" ? "Waiting for audio" : "Offline", unavailable: true };
    if (m.available === false) return { primary: "Unavailable", secondary: m.reason || "Audio capture unavailable", unavailable: true };
    const rms = Number.isFinite(Number(m.rms)) ? Math.round(Number(m.rms) * 100) : 0;
    return { primary: m.silent ? "Silent" : "Live", secondary: `${rms}% · real audio`, playing: !m.silent, level: null };
  }
  if (value === "text_display") {
    return { primary: opts.text || label || "Text", secondary: "Custom text" };
  }
  if (value === "image_display") {
    return { primary: opts.text || label || "Image", secondary: "Custom image", image: opts.image || "" };
  }
  if (value === "progress_bar") {
    const level = Math.max(0, Math.min(100, Number(opts.progress) || 0));
    return { primary: `${level}%`, secondary: opts.text || "Progress", level };
  }
  if (value === "counter") {
    const target = Math.max(1, Number(opts.target) || 1);
    const count = Number(opts.counter) || 0;
    return { primary: String(count), secondary: opts.text || `of ${target}`,
      level: Math.max(0, Math.min(100, Math.round((count / target) * 100))) };
  }
  if (value === "status_indicator") {
    const state = opts.state || "ok";
    const labels = { ok: "OK", warn: "Warning", danger: "Critical", off: "Off" };
    return { primary: opts.text || label || labels[state] || "Status", secondary: labels[state] || "Status", state };
  }
  if (value === "shortcut_info") {
    return { primary: opts.text || label || "Shortcut", secondary: opts.detail || "Shortcut information" };
  }
  return { primary: "—", secondary: "Widget" };
}

function makeTimer(kind, opts) {
  const totalSeconds = kind === "stopwatch" ? 0
    : Math.max(1, Number(opts.duration) || (kind === "pomodoro_timer" ? 1500 : 300));
  const breakSeconds = kind === "pomodoro_timer" ? Math.max(1, Math.round(totalSeconds / 5)) : 0;
  let running = false;
  let phase = "focus";
  let notice = "";
  const phaseMs = () => (kind === "pomodoro_timer" && phase === "break" ? breakSeconds : totalSeconds) * 1000;
  let totalMs = phaseMs();
  let endAt = Date.now() + totalMs;
  let remaining = totalMs;
  let elapsed = 0;
  let lastStart = Date.now();
  let lapStart = 0;
  const laps = [];
  const stopwatchElapsed = (now) => elapsed + (running ? Math.max(0, now - lastStart) : 0);
  const view = () => {
    const now = Date.now();
    if (kind === "stopwatch") {
      if (running) { elapsed += now - lastStart; lastStart = now; }
      const lastLap = laps.length ? laps[laps.length - 1] : null;
      return { primary: timerText(Math.floor(elapsed / 1000)), phase: "focus",
        secondary: lastLap != null ? `Lap ${laps.length} · ${timerText(Math.floor(lastLap / 1000))}`
          : running ? "Tap to pause" : "Tap to start",
        level: null, running, canLap: running && elapsed > lapStart, canReset: elapsed > 0 || laps.length > 0 };
    }
    if (running) {
      remaining = Math.max(0, endAt - now);
      if (remaining <= 0) {
        running = false;
        if (kind === "pomodoro_timer") {
          const finished = phase === "focus" ? "Focus" : "Break";
          phase = phase === "focus" ? "break" : "focus";
          totalMs = phaseMs();
          remaining = totalMs;
          notice = `${finished} done · ${phase === "focus" ? "Focus" : "Break"} ready`;
        }
      }
    }
    const done = remaining <= 0;
    const level = Math.max(0, Math.min(100, Math.round(((totalMs - remaining) / totalMs) * 100)));
    if (kind === "pomodoro_timer") {
      const label = phase === "break" ? "Break" : "Focus";
      return { primary: timerText(remaining / 1000), phase,
        secondary: notice || (running ? `${label} · tap to pause` : `${label} · tap to start`),
        level, running, done: Boolean(notice) || done, canReset: remaining < totalMs || running || Boolean(notice) };
    }
    return { primary: timerText(remaining / 1000), phase: "focus",
      secondary: done ? "Done · tap to reset" : running ? "Countdown · tap to pause" : "Paused · tap to start",
      level, running, done, canReset: remaining < totalMs || running || done };
  };
  const reset = () => {
    const now = Date.now();
    if (kind === "stopwatch") {
      elapsed = 0; lastStart = now; lapStart = 0; laps.length = 0; running = false;
      return;
    }
    totalMs = phaseMs(); remaining = totalMs; endAt = now + totalMs; notice = ""; running = false;
  };
  const toggle = () => {
    const now = Date.now();
    if (kind === "stopwatch") {
      if (running) { elapsed += now - lastStart; running = false; }
      else { lastStart = now; running = true; }
      return;
    }
    if (running) {
      remaining = Math.max(0, endAt - now);
      running = false;
    } else if (remaining <= 0) {
      remaining = totalMs;
      endAt = now + totalMs;
      running = true;
    } else {
      endAt = now + remaining;
      running = true;
      notice = "";
    }
  };
  const lap = () => {
    if (kind !== "stopwatch") return;
    const current = stopwatchElapsed(Date.now());
    if (current <= lapStart) return;
    laps.push(current - lapStart);
    lapStart = current;
  };
  const skip = () => {
    if (kind !== "pomodoro_timer") return;
    phase = phase === "focus" ? "break" : "focus";
    totalMs = phaseMs();
    remaining = totalMs;
    endAt = Date.now() + totalMs;
    notice = "";
    running = false;
  };
  return { view, toggle, reset, lap, skip };
}

function makeAnalogClock(opts) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "widget-clockface");
  svg.setAttribute("viewBox", "0 0 100 100");
  const add = (tag, attrs) => {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    svg.append(el);
    return el;
  };
  add("circle", { class: "wc-face", cx: "50", cy: "50", r: "44" });
  for (let i = 0; i < 12; i++) {
    const a = (i * 30 * Math.PI) / 180;
    const r1 = i % 3 === 0 ? 34 : 37, r2 = 40;
    add("line", { class: "wc-tick" + (i % 3 === 0 ? " major" : ""),
      x1: (50 + Math.sin(a) * r1).toFixed(2), y1: (50 - Math.cos(a) * r1).toFixed(2),
      x2: (50 + Math.sin(a) * r2).toFixed(2), y2: (50 - Math.cos(a) * r2).toFixed(2) });
  }
  const hour = add("line", { class: "wc-hour", x1: "50", y1: "50", x2: "50", y2: "28" });
  const minute = add("line", { class: "wc-minute", x1: "50", y1: "50", x2: "50", y2: "17" });
  const second = add("line", { class: "wc-second", x1: "50", y1: "54", x2: "50", y2: "13" });
  add("circle", { class: "wc-pin", cx: "50", cy: "50", r: "2.6" });
  const paint = (now) => {
    let h = now.getHours(), m = now.getMinutes();
    let sec = now.getSeconds() + now.getMilliseconds() / 1000;
    if (opts.timezone) {
      try {
        const parts = new Intl.DateTimeFormat("en-GB", { timeZone: opts.timezone, hour: "2-digit",
          minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(now);
        const part = (type) => Number((parts.find((p) => p.type === type) || {}).value);
        h = part("hour") % 24; m = part("minute"); sec = part("second") + now.getMilliseconds() / 1000;
      } catch { /* invalid timezone is flagged in the value text; keep the face at local time */ }
    }
    const min = m + sec / 60;
    const hr = (h % 12) + min / 60;
    hour.setAttribute("transform", `rotate(${hr * 30} 50 50)`);
    minute.setAttribute("transform", `rotate(${min * 6} 50 50)`);
    second.setAttribute("transform", `rotate(${sec * 6} 50 50)`);
  };
  return { svg, paint };
}

function widgetTile(b, onTap) {
  const a = b.action || {};
  const valueKey = a.value || "";
  const opts = widgetDefaults(valueKey, a.options);
  const label = b.label || widgetLabel(valueKey);
  const value = h("span", { class: "widget-value" });
  const sub = h("span", { class: "widget-sub" });
  const head = h("span", { class: "widget-head" });
  const nowPlayingLike = valueKey === "now_playing" || valueKey === "album_art";
  const art = valueKey === "now_playing"
    ? h("span", { class: "widget-art", "aria-hidden": "true" }, icon("music"))
    : null;
  head.append(...[art || iconChip(b, b.icon), h("span", { class: "widget-name" }, label),
    valueKey === "cpu" ? h("span", { class: "widget-live", "aria-hidden": "true" }) : null].filter(Boolean));

  const timer = ["pomodoro_timer", "stopwatch", "countdown_timer"].includes(valueKey) ? makeTimer(valueKey, opts) : null;
  const timerAction = (text, ariaLabel, handler) => {
    const button = h("button", { class: "timer-action", type: "button", "aria-label": ariaLabel }, text);
    button.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      handler();
      update(true);
    });
    button.addEventListener("keydown", (e) => e.stopPropagation());
    return button;
  };
  const timerActions = timer && !onTap ? h("div", { class: "timer-actions" }) : null;
  let timerLap = null, timerReset = null, timerSkip = null;
  if (timerActions) {
    if (valueKey === "stopwatch") {
      timerLap = timerAction("Lap", "Record stopwatch lap", () => { buzz(); timer.lap(); });
      timerReset = timerAction("Reset", "Reset stopwatch", () => { buzz(); timer.reset(); });
      timerActions.append(timerLap, timerReset);
    } else if (valueKey === "pomodoro_timer") {
      timerSkip = timerAction("Skip", "Switch Pomodoro phase", () => { buzz(); timer.skip(); });
      timerReset = timerAction("Reset", "Reset Pomodoro timer", () => { buzz(); timer.reset(); });
      timerActions.append(timerSkip, timerReset);
    } else {
      timerReset = timerAction("Reset", "Reset countdown timer", () => { buzz(); timer.reset(); });
      timerActions.append(timerReset);
    }
  }

  const ringGauge = ["cpu_gauge", "ram_monitor", "gpu_monitor", "temperature_monitor", "disk_monitor", "volume_gauge",
    "progress_bar"].includes(valueKey) && opts.style !== "linear" && opts.style !== "minimal";
  const hasMeter = ["cpu", "volume", "cpu_gauge", "ram_monitor", "gpu_monitor", "temperature_monitor",
    "disk_monitor", "volume_gauge", "progress_bar", "counter"].includes(valueKey);
  const meter = hasMeter ? h("span", { class: "tile-meter widget-meter", "aria-hidden": "true" }, h("i")) : null;

  const visual = h("span", { class: "widget-visual", "aria-hidden": "true" });
  let canvas = null, analog = null, artBig = null, spectrum = null, statusDot = null, imageEl = null, imageFallback = null;
  if (valueKey === "cpu_activity" || (valueKey === "network_monitor" && opts.style !== "minimal")) {
    canvas = h("canvas", { class: "widget-spark" });
    visual.append(canvas);
  } else if (valueKey === "analog_clock" && opts.style !== "minimal") {
    analog = makeAnalogClock(opts);
    visual.append(analog.svg);
  } else if (valueKey === "audio_spectrum") {
    spectrum = h("span", { class: "widget-spectrum" + (opts.style === "mirror" ? " mirror" : "") });
    for (let i = 0; i < 8; i++) spectrum.append(h("i"));
    visual.append(spectrum);
  } else if (valueKey === "album_art") {
    artBig = h("span", { class: "widget-art album-art-lg", "aria-hidden": "true" }, icon("music"));
    visual.append(artBig);
  } else if (valueKey === "image_display") {
    imageFallback = h("span", { class: "widget-image-fallback" }, icon("image"));
    const src = safeWidgetImage(opts.image) || safeWidgetImage(b.icon_url || "");
    imageEl = src ? h("img", { class: "widget-image", src, alt: "", loading: "lazy", decoding: "async", draggable: "false" }) : null;
    if (imageEl) {
      imageEl.addEventListener("error", () => { imageEl.hidden = true; imageFallback.hidden = false; });
      imageFallback.hidden = true;
      visual.append(imageEl);
    }
    visual.append(imageFallback);
  } else if (valueKey === "status_indicator") {
    statusDot = h("span", { class: "widget-status-dot" });
    visual.append(statusDot);
  }
  const hasVisual = Boolean(visual.childNodes.length);
  if (ringGauge) {
    visual.classList.add("has-ring");
    visual.append(h("span", { class: "widget-ring" }, value));
  }

  const children = [head];
  if (hasVisual && !ringGauge) children.push(visual);
  if (ringGauge) children.push(visual); else children.push(value);
  children.push(sub);
  if (hasVisual && (valueKey === "cpu_activity" || valueKey === "analog_clock" || valueKey === "album_art" || valueKey === "audio_spectrum")) {
    // The visual already sits above the value; keep the order readable for assistive tech.
  }
  if (meter) children.push(meter);
  if (timerActions) children.push(timerActions);
  children.push(h("span", { class: "tile-state", "aria-hidden": "true" }));
  const t = h("div", { class: "tile is-widget", "data-widget": valueKey,
    "data-category": widgetCategory(valueKey), "data-style": opts.style || "" }, children);
  t.style.setProperty("--c", b.color);
  if (opts.accent) t.style.setProperty("--wa", opts.accent);
  if (opts.compact) t.classList.add("is-compact");

  let paintedArt = null;
  const paintArt = (art, url) => {
    if (!art) return;
    art.style.backgroundImage = url ? `url(${JSON.stringify(url)})` : "";
    art.classList.toggle("has-art", Boolean(url));
    art.replaceChildren(...(url ? [] : [icon("music")]));
  };
  const spectrumEl = spectrum;
  let alive = true;

  const paintSpectrum = () => {
    if (!spectrumEl) return;
    const m = S.levels;
    const bands = m && m.available !== false && Array.isArray(m.bands) ? m.bands : [];
    for (let i = 0; i < 8; i++) {
      const level = Math.max(0, Math.min(1, Number(bands[i]) || 0));
      const bar = spectrumEl.children[i];
      if (bar) bar.style.setProperty("--band", level.toFixed(3));
    }
  };
  const onLevels = () => paintSpectrum();
  let offLevels = null;
  if (valueKey === "audio_spectrum") {
    offLevels = bus.on("levels", onLevels);
    spectrums.add({ el: t, acquired: false, off: offLevels });
  }

  const refreshEvery = ["cpu_activity", "network_monitor", "network_speed", "network_traffic"].includes(valueKey);
  const refreshMs = refreshEvery ? Math.max(1, Number(opts.refresh) || 2) * 1000 : 0;
  let lastPaint = 0;
  const update = (force = false) => {
    if (!alive) return;
    if (refreshMs && lastPaint && !force && Date.now() - lastPaint < refreshMs) return;
    if (valueKey === "cpu_activity" || valueKey === "network_monitor") sampleIfFresh();
    if (valueKey === "audio_output" && S.conn === "online" && !outputsCacheFresh() && !outputsCache.loading) {
      loadOutputsCache().then(() => { if (alive && !isHidden(t)) update(true); });
    }
    lastPaint = Date.now();
    const view = timer ? timer.view() : widgetView(valueKey, opts, label);
    value.textContent = view.primary;
    sub.textContent = view.secondary;
    if (nowPlayingLike) value.title = view.primary;
    if (meter) t.style.setProperty("--level", `${view.level == null ? 0 : view.level}%`);
    if (ringGauge) t.style.setProperty("--level", `${view.level == null ? 0 : view.level}%`);
    if (view.level != null && view.unavailable !== true) {
      const warn = Number(opts.warn), critical = Number(opts.critical);
      t.classList.toggle("is-warn", view.level >= warn && view.level < critical);
      t.classList.toggle("is-critical", view.level >= critical);
    } else {
      t.classList.remove("is-warn", "is-critical");
    }
    t.classList.toggle("is-unavailable", Boolean(view.unavailable));
    t.classList.toggle("is-active", Boolean(view.playing || (timer && view.running)));
    t.classList.toggle("is-running", Boolean(timer && view.running));
    t.classList.toggle("is-done", Boolean(timer && view.done));
    t.classList.toggle("is-break", Boolean(valueKey === "pomodoro_timer" && view.phase === "break"));
    t.dataset.phase = view.phase || "";
    if (timerActions) {
      if (timerLap) timerLap.disabled = !view.canLap;
      if (timerReset) timerReset.disabled = !view.canReset;
      if (timerSkip) timerSkip.setAttribute("aria-label",
        `Switch to ${view.phase === "break" ? "focus" : "break"}`);
    }
    t.classList.toggle("is-muted", Boolean(view.muted));
    t.classList.toggle("has-status", Boolean(view.state));
    t.dataset.state = view.state || "";
    if (nowPlayingLike || artBig) {
      const np = S.np || {};
      const url = np.art ? safeArtUrl(np.art) : "";
      if (paintedArt !== url) {
        paintedArt = url;
        paintArt(art, url);
        paintArt(artBig, url);
      }
    }
    if (canvas) {
      const accent = /^#[0-9a-fA-F]{6}$/.test(opts.accent) ? opts.accent : (b.color || "#62a8ff");
      const mode = opts.style === "bars" ? "bars" : opts.style === "minimal" ? "minimal" : "line";
      if (valueKey === "network_monitor") {
        drawSpark(canvas, [
          { key: "netDown", color: accent, values: history.netDown || [] },
          { key: "netUp", color: "#7bd88f", values: history.netUp || [] },
        ], 0, mode);
      } else {
        drawSpark(canvas, [{ key: "cpu", color: accent, values: history.cpu || [] }], 100, mode);
      }
    }
    if (analog) analog.paint(new Date());
    if (statusDot) statusDot.dataset.state = view.state || "";
    if (spectrumEl) paintSpectrum();
    t.setAttribute("aria-label", `${label}: ${view.primary}. ${view.secondary}`);
  };
  const cleanup = () => {
    alive = false;
    if (offLevels) { offLevels(); offLevels = null; }
    for (const s of [...spectrums]) {
      if (s.el !== t) continue;
      spectrums.delete(s);
      s.off = null;
      if (s.acquired) { releaseLevels(s); s.acquired = false; }
    }
  };
  register(t, update, cleanup);
  if (["clock", "date", "digital_clock", "analog_clock", "world_clock", "date_calendar",
       "pomodoro_timer", "stopwatch", "countdown_timer"].includes(valueKey) || refreshEvery) registerTick(t, update);
  if (valueKey === "audio_spectrum") requestAnimationFrame(() => { syncSpectrums(); paintSpectrum(); });
  else if (canvas || analog) requestAnimationFrame(() => { if (alive) update(); });
  if (timer && !onTap) {
    const toggleTimer = () => { buzz(); timer.toggle(); update(true); };
    t.classList.add("is-timer-widget");
    t.setAttribute("role", "button");
    t.setAttribute("tabindex", "0");
    t.addEventListener("click", toggleTimer);
    t.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleTimer(); }
    });
  } else if (onTap) {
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

function deckKind(a, text) {
  if (a.type === "media") return "media";
  if (a.type === "volume") return "volume";
  if (a.type === "app") return "app";
  if (a.type === "command") return a.value === "lock" || /\block\b/i.test(text) ? "lock" : "command";
  if (a.type === "macro") return "macro";
  if (a.type === "toggle") return "toggle";
  if (a.type === "page") return "page";
  if (a.type === "page_back") return "back";
  return "key";
}

export function deckTile(b, onTap) {
  const a = b.action || {};
  if (a.type === "widget") return widgetTile(b, onTap);
  const text = b.label || actionText(a);
  const macroCount = a.type === "macro" && Array.isArray(a.steps) ? a.steps.length : 0;
  const t = h("button", { class: "tile", "data-kind": deckKind(a, text), "data-need": "conn", "aria-label": text,
    onclick: () => (onTap || pressButton)(b, t) },
    iconChip(b, b.icon), h("span", { class: "lbl" }, text), h("span", { class: "tile-state", "aria-hidden": "true" }),
    macroCount ? h("span", { class: "tile-tag", "aria-hidden": "true" }, `${macroCount}×`) : null,
    macroCount ? h("span", { class: "tile-progress", "aria-hidden": "true" }, h("i")) : null);
  const toggle = (a.type === "media" && a.value === "play-pause") || (a.type === "volume" && a.value === "mute");
  if (toggle || a.type === "toggle") t.setAttribute("aria-pressed", "false");
  if (toggle || a.type === "toggle") t.classList.add("is-toggle");
  if (a.type === "toggle") t.classList.add("is-switch");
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
    const controllable = Boolean(np.player || np.controllable);
    title.textContent = np.title || (controllable ? "Nothing playing" : "No player");
    sub.textContent = np.title ? (np.artist || np.player || "")
      : np.player ? np.player : np.controllable ? "System media keys" : "Open a player";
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
