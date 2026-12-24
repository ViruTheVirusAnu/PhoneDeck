/* Tools: the desktop clipboard bridge, the per-app volume mixer and the soundboard. All three
   surfaces are backed by REST/WS endpoints on the laptop; this screen only renders what the
   laptop reports. */
import { $, S, bus, buzz, h, icon, skeleton, syncDisabled, toast } from "./core.js";
import { api, perform } from "./conn.js";

const root = $("#screen-tools");
let sounds = null;
let soundStatus = "idle";       // idle | loading | error | ready
let loading = false;
let draft = "";                 // keep typed text across re-renders

let mixer = null;               // {available, reason, streams}
let mixerStatus = "idle";       // idle | error | ready
let mixerLoading = false;
let mixerTimer = null;
let mixerSignature = "";
const mixerRows = new Map();    // stream id -> {slider, pct, mute, muted, stream}
const holdUntil = new Map();    // stream id -> timestamp: trust our own value for a moment
let draggingId = null;

let presets = [];
let presetStatus = "idle";      // idle | error | ready
let presetsRev = 0;
let savingScene = false;
let sceneName = "";

const MIXER_POLL_MS = 3000;
const MIXER_HOLD_MS = 1600;

const canManage = () => Boolean(S.you && Array.isArray(S.you.caps) && S.you.caps.includes("manage"));

async function loadSounds() {
  if (loading || S.conn !== "online") return;
  loading = true;
  soundStatus = "loading";
  render();
  try {
    const data = await api("GET", "/api/sounds");
    sounds = Array.isArray(data.sounds) ? data.sounds : [];
    soundStatus = "ready";
  } catch (e) {
    soundStatus = "error";
    toast(e.message, "error");
  } finally {
    loading = false;
    render();
  }
}

/* ---------- per-app volume mixer ---------- */

async function loadMixer(silent = false) {
  if (mixerLoading || S.conn !== "online") return;
  mixerLoading = true;
  try {
    const data = await api("GET", "/api/mixer");
    mixer = {
      available: Boolean(data.available),
      reason: data.reason || "",
      streams: Array.isArray(data.streams) ? data.streams : [],
    };
    mixerStatus = "ready";
  } catch (e) {
    if (!silent || !mixer) mixerStatus = "error";   // a single background poll must not blank a good list
    if (!silent) toast(e.message, "error");
  } finally {
    mixerLoading = false;
    applyMixer();
  }
}

async function loadPresets() {
  if (S.conn !== "online") return;
  try {
    const data = await api("GET", "/api/mixer/presets");
    presets = Array.isArray(data.presets) ? data.presets : [];
    presetStatus = "ready";
  } catch {
    presetStatus = "error";
  }
  presetsRev += 1;
  applyMixer();
}

/* Rebuild only when the shape of the screen changed; otherwise update values in place so a
   slider under the user's finger, the scene name input and the textarea are never disturbed. */
function mixerSignatureOf() {
  const ids = mixer ? mixer.streams.map((s) => s.id).join(",") : "";
  const scenes = presets.map((p) => p.id).join(",");
  return [mixerStatus, mixer ? mixer.available : "", ids, presetStatus, presetsRev, scenes,
    savingScene ? 1 : 0].join("|");
}

function applyMixer() {
  if (draggingId) return;                       // never rebuild under a finger
  const sig = mixerSignatureOf();
  if (sig !== mixerSignature) {
    mixerSignature = sig;
    render();
  } else {
    updateMixerValues();
  }
}

function localStream(id) {
  return mixer ? mixer.streams.find((s) => s.id === id) : null;
}

function paintMute(row, muted) {
  row.muted = muted;
  row.mute.className = "btn small" + (muted ? " primary" : "");
  row.mute.setAttribute("aria-pressed", String(muted));
  row.mute.replaceChildren(icon(muted ? "mute" : "vol"), muted ? "Muted" : "Mute");
}

function setLocalLevel(id, level) {
  const stream = localStream(id);
  if (stream) stream.volume = level;
  const row = mixerRows.get(id);
  if (!row) return;
  row.stream.volume = level;
  row.slider.value = String(level);
  row.pct.textContent = `${level}%`;
}

function setLocalMuted(id, muted) {
  const stream = localStream(id);
  if (stream) stream.muted = muted;
  const row = mixerRows.get(id);
  if (row) paintMute(row, muted);
}

function updateMixerValues() {
  if (!mixer) return;
  for (const s of mixer.streams) {
    const row = mixerRows.get(s.id);
    if (!row) continue;
    row.stream = s;
    const held = draggingId === s.id || Date.now() < (holdUntil.get(s.id) || 0);
    if (typeof s.volume === "number" && !held) {
      const value = String(s.volume);
      if (row.slider.value !== value) row.slider.value = value;
      row.pct.textContent = `${s.volume}%`;
    }
    if (row.muted !== Boolean(s.muted)) paintMute(row, Boolean(s.muted));
  }
  updateMuteAllButton();
}

async function sendMixer(stream, body) {
  if (S.conn !== "online") return;
  buzz();
  const id = stream.id;
  holdUntil.set(id, Date.now() + MIXER_HOLD_MS);
  try {
    if (body.level != null) {
      setLocalLevel(id, body.level);
      await api("POST", `/api/mixer/${id}/volume`, { level: body.level });
    } else {
      setLocalMuted(id, Boolean(body.muted));
      await api("POST", `/api/mixer/${id}/mute`, { muted: Boolean(body.muted) });
    }
  } catch (e) {
    holdUntil.delete(id);
    toast(e.message, "error");
    buzz("error");
    loadMixer(true);
  }
  updateMuteAllButton();
}

async function soloStream(stream) {
  if (S.conn !== "online") return;
  buzz();
  const now = Date.now();
  for (const s of mixer ? mixer.streams : []) {
    holdUntil.set(s.id, now + MIXER_HOLD_MS);
    setLocalMuted(s.id, s.id === stream.id ? false : true);
  }
  try {
    await api("POST", `/api/mixer/solo/${stream.id}`);
    toast(`Solo: ${stream.name}`, "success");
  } catch (e) {
    toast(e.message, "error");
  }
  updateMuteAllButton();
  setTimeout(() => loadMixer(true), 700);
}

async function muteAll(muted) {
  if (S.conn !== "online") return;
  buzz();
  const now = Date.now();
  for (const s of mixer ? mixer.streams : []) {
    holdUntil.set(s.id, now + MIXER_HOLD_MS);
    setLocalMuted(s.id, muted);
  }
  try {
    const r = await api("POST", "/api/mixer/mute-all", { muted });
    toast(`${muted ? "Muted" : "Unmuted"} ${r.streams} app(s)`, "success");
  } catch (e) {
    toast(e.message, "error");
    buzz("error");
  }
  updateMuteAllButton();
  setTimeout(() => loadMixer(true), 700);
}

async function saveScene() {
  const name = (sceneName || "").trim();
  if (!name) { toast("Give the scene a name first", "error"); return; }
  try {
    await api("POST", "/api/mixer/presets", { name });
    toast(`Saved scene “${name}”`, "success");
    buzz("success");
    savingScene = false;
    sceneName = "";
    await loadPresets();
    bus.emit("audio_scenes");
    render();
  } catch (e) {
    toast(e.message, "error");
    buzz("error");
  }
}

async function applyScene(preset) {
  if (S.conn !== "online") return;
  buzz();
  const now = Date.now();
  for (const s of mixer ? mixer.streams : []) holdUntil.set(s.id, now + MIXER_HOLD_MS);
  try {
    const r = await api("POST", `/api/mixer/presets/${preset.id}/apply`);
    if (r.applied) toast(`Applied “${preset.name}” to ${r.applied} app(s)`, "success");
    else toast(`“${preset.name}” matches no app that is playing`, "error");
  } catch (e) {
    toast(e.message, "error");
    buzz("error");
  }
  setTimeout(() => loadMixer(true), 700);
}

async function deleteScene(preset) {
  buzz();
  try {
    await api("DELETE", `/api/mixer/presets/${preset.id}`);
    await loadPresets();
    bus.emit("audio_scenes");
  } catch (e) {
    toast(e.message, "error");
  }
}

function mixerRow(s) {
  const hasLevel = typeof s.volume === "number";
  const slider = h("input", {
    type: "range", min: "0", max: "100", step: "1", class: "mixer-slider",
    value: String(hasLevel ? s.volume : 0), disabled: !hasLevel,
    "aria-label": `${s.name} volume`,
  });
  const pct = h("span", { class: "mixer-pct" }, hasLevel ? `${s.volume}%` : "—");
  slider.addEventListener("input", () => { pct.textContent = `${slider.value}%`; });
  slider.addEventListener("pointerdown", () => { draggingId = s.id; });
  const release = () => {
    if (draggingId !== s.id) return;
    setTimeout(() => { if (draggingId === s.id) draggingId = null; }, 250);
  };
  slider.addEventListener("pointerup", release);
  slider.addEventListener("pointercancel", release);
  slider.addEventListener("blur", release);
  slider.addEventListener("change", () => {
    const row = mixerRows.get(s.id);
    sendMixer(row ? row.stream : s, { level: Number(slider.value) });
  });

  const mute = h("button", {
    class: "btn small" + (s.muted ? " primary" : ""),
    "aria-pressed": String(Boolean(s.muted)),
    "data-need": "conn",
    title: s.muted ? "Unmute this app" : "Mute this app",
    onclick: () => {
      const row = mixerRows.get(s.id);
      const current = row ? row.stream : s;
      sendMixer(current, { muted: !current.muted });
    },
  }, icon(s.muted ? "mute" : "vol"), s.muted ? "Muted" : "Mute");

  const solo = h("button", {
    class: "btn small", "data-need": "conn", title: `Solo ${s.name} (mute the others)`,
    "aria-label": `Solo ${s.name}`, onclick: () => soloStream(mixerRows.get(s.id)?.stream || s),
  }, icon("bolt"), "Solo");

  const chip = s.icon_url
    ? h("img", { class: "ico-img", src: s.icon_url, alt: "", loading: "lazy" })
    : icon("sound");

  const row = h("div", { class: "app-list-item mixer-row", "data-stream-id": s.id },
    h("div", { class: "ico-chip" }, chip),
    h("div", { class: "app-list-info" },
      h("div", { class: "app-list-name" }, s.name),
      h("div", { class: "app-list-meta" }, [s.app, s.media].filter(Boolean).join(" · ") || "Audio")),
    h("div", { class: "mixer-controls" },
      h("div", { class: "mixer-level" }, slider, pct),
      h("div", { class: "mixer-buttons" }, mute, solo)));

  mixerRows.set(s.id, { slider, pct, mute, muted: Boolean(s.muted), stream: s });
  return row;
}

let muteAllRef = null;

function updateMuteAllButton() {
  if (!muteAllRef) return;
  const streams = mixer ? mixer.streams : [];
  const allMuted = streams.length > 0 && streams.every((s) => s.muted);
  muteAllRef.replaceChildren(icon(allMuted ? "vol" : "mute"), allMuted ? "Unmute all" : "Mute all");
  muteAllRef.dataset.muted = allMuted ? "1" : "";
}

function sceneBar() {
  if (presetStatus === "error") {
    return h("div", { class: "mixer-scenes" },
      h("span", { class: "muted", style: "font-size:12px" }, "Scenes are unavailable."));
  }
  const chips = presets.map((p) => h("div", { class: "scene-chip" },
    h("button", { class: "scene-apply", "data-need": "conn", "aria-label": `Apply scene ${p.name}`,
      onclick: () => applyScene(p) },
      icon("bolt"), h("span", {}, p.name)),
    canManage()
      ? h("button", { class: "scene-del", "data-need": "conn", title: `Delete scene ${p.name}`,
        "aria-label": `Delete scene ${p.name}`, onclick: () => deleteScene(p) }, "×")
      : null));

  if (savingScene) {
    const input = h("input", {
      class: "scene-input", maxlength: "40", value: sceneName,
      placeholder: "Scene name (e.g. Gaming)", "aria-label": "Scene name",
    });
    input.addEventListener("input", () => { sceneName = input.value; });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); saveScene(); }
      if (e.key === "Escape") { savingScene = false; sceneName = ""; render(); }
    });
    chips.push(h("div", { class: "scene-editor" }, input,
      h("button", { class: "btn small primary", "data-need": "conn", onclick: () => saveScene() }, "Save"),
      h("button", { class: "btn small", onclick: () => { savingScene = false; sceneName = ""; render(); } }, "Cancel")));
  } else if (canManage() && mixer && mixer.streams.length) {
    chips.push(h("button", { class: "btn small", "data-need": "conn",
      onclick: () => { savingScene = true; sceneName = ""; render(); } },
    icon("plus"), "Save scene"));
  }

  if (!chips.length) return null;
  return h("div", { class: "mixer-scenes", "aria-label": "Saved scenes" }, chips);
}

function mixerSection() {
  const header = h("div", { class: "sec" }, h("h2", {}, "App volumes"),
    h("button", { class: "btn small", "data-need": "conn", "aria-label": "Refresh app volumes",
      onclick: () => { buzz(); loadMixer(); loadPresets(); } }, icon("refresh"), "Refresh"));

  let content;
  if (mixerStatus === "idle") {
    content = S.conn === "online" ? h("div", {}, skeleton(64), skeleton(64))
      : h("div", { class: "card empty" }, h("strong", {}, "Connect to the laptop"),
        "App volumes appear once the connection is back.");
  } else if (mixerStatus === "error") {
    content = h("div", { class: "card empty" }, h("strong", {}, "Could not read app volumes"),
      "Check the connection and try again.");
  } else if (!mixer || !mixer.available) {
    content = h("div", { class: "card empty" }, h("strong", {}, "Mixer unavailable"),
      mixer && mixer.reason
        ? `The laptop cannot control app audio: ${mixer.reason}.`
        : "The app volume mixer is unavailable on this laptop.");
  } else if (!mixer.streams.length) {
    content = h("div", { class: "card empty" }, h("strong", {}, "Nothing is playing"),
      "Start audio in an app and its volume appears here.");
  } else {
    mixerRows.clear();
    content = h("div", { class: "list mixer-list" }, mixer.streams.map(mixerRow));
  }

  const toolbar = mixerStatus === "ready" && mixer && mixer.available && mixer.streams.length
    ? h("div", { class: "mixer-tools" },
      (muteAllRef = h("button", { class: "btn small", "data-need": "conn",
        onclick: () => muteAll(muteAllRef.dataset.muted !== "1") },
      icon("mute"), "Mute all")))
    : null;

  return h("section", { class: "tools-section tools-mixer" }, header, toolbar, mixerStatus === "ready" ? sceneBar() : null, content);
}

/* ---------- clipboard ---------- */

function clipboardCard() {
  const canClipboard = Boolean(S.you && Array.isArray(S.you.caps) && S.you.caps.includes("input"));
  const input = h("textarea", {
    class: "clipboard-input", rows: 5, maxlength: 20000,
    placeholder: "Type or paste text to send to your laptop…",
    "aria-label": "Text to send to the laptop clipboard",
  });
  input.value = draft;
  input.addEventListener("input", () => { draft = input.value; });

  const send = h("button", { class: "btn primary", "data-need": "conn", onclick: async (e) => {
    const button = e.currentTarget;
    buzz();
    button.disabled = true;
    try {
      const r = await api("POST", "/api/clipboard", { text: input.value });
      toast(`Copied ${r.length} characters to your laptop`, "success");
      buzz("success");
    } catch (err) {
      toast(err.message, "error");
      buzz("error");
    } finally {
      button.disabled = false;
    }
  } }, icon("bolt"), "Send to laptop");

  const get = h("button", { class: "btn", "data-need": "conn", onclick: async () => {
    buzz();
    try {
      const r = await api("GET", "/api/clipboard");
      draft = r.text || "";
      input.value = draft;
      toast(r.text ? "Clipboard copied from your laptop" : "The laptop clipboard is empty", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  } }, icon("refresh"), "Get from laptop");

  if (!canClipboard) {
    return h("section", { class: "tools-section tools-clipboard" },
      h("div", { class: "sec" }, h("h2", {}, "Clipboard bridge"), h("span", { class: "tag" }, "Input capability")),
      h("div", { class: "card info" },
        h("p", { style: "font-weight:600;margin:0 0 6px" }, "Clipboard access is off"),
        h("p", { class: "muted", style: "margin:0 0 8px;font-size:13px" },
          "Allow it once from the laptop, then reload this screen:"),
        h("p", { style: "margin:0" }, h("code", {}, `phonedeck allow ${S.meId || "<id>"} input`))));
  }

  return h("section", { class: "tools-section tools-clipboard" },
    h("div", { class: "sec" }, h("h2", {}, "Clipboard bridge")),
    h("div", { class: "card" },
      input,
      h("div", { class: "actions", style: "margin-top:10px" }, send, get),
      h("p", { class: "muted", style: "font-size:12px;margin:10px 0 0" },
        "Text goes to the laptop clipboard. Nothing is stored by PhoneDeck.")));
}

/* ---------- soundboard ---------- */

function soundSection() {
  const header = h("div", { class: "sec" }, h("h2", {}, "Soundboard"),
    h("button", { class: "btn small", onclick: () => { buzz(); loadSounds(); }, "aria-label": "Refresh sounds" }, icon("refresh"), "Refresh"));

  let content;
  if (soundStatus === "loading" || soundStatus === "idle") {
    content = h("div", {}, skeleton(64), skeleton(64));
  } else if (soundStatus === "error") {
    content = h("div", { class: "card empty" }, h("strong", {}, "Could not load sounds"),
      "Check the connection and try again.");
  } else if (!sounds || !sounds.length) {
    content = h("div", { class: "card empty" }, h("strong", {}, "No sound clips found"),
      "Put .ogg, .wav, .mp3 or .flac files in the laptop's sound folder (Linux: ~/.local/share/sounds), then tap Refresh.");
  } else {
    content = h("div", { class: "list" }, sounds.map((s) => {
      const play = h("button", { class: "btn small", "data-need": "conn", "aria-label": `Play ${s.name}`,
        onclick: async (e) => {
          buzz();
          if (await perform({ type: "sound", value: s.id }, e.currentTarget)) toast(`Playing ${s.name}`, "success");
        } }, icon("play"), "Play");
      return h("div", { class: "app-list-item" },
        h("div", { class: "ico-chip" }, icon("sound")),
        h("div", { class: "app-list-info" },
          h("div", { class: "app-list-name" }, s.name),
          h("div", { class: "app-list-meta" }, `${s.ext.toUpperCase()} · ${s.id}`)),
        h("div", { class: "app-list-actions" }, play));
    }));
  }

  return h("section", { class: "tools-section tools-sound" }, header, content);
}

function render() {
  if (!root) return;
  if (!S.cfg) {
    root.replaceChildren(h("div", { class: "screen-head" }, h("h1", {}, "Tools")), skeleton(120), skeleton(96));
    return;
  }
  muteAllRef = null;
  root.replaceChildren(
    h("div", { class: "screen-head" }, h("h1", {}, "Tools"),
      h("p", {}, "Send text to your laptop, mix each app's volume and play its soundboard.")),
    clipboardCard(),
    mixerSection(),
    soundSection());
  syncDisabled(root);
  updateMuteAllButton();
  if (savingScene) {
    const input = root.querySelector(".scene-input");
    if (input && document.activeElement !== input) input.focus();
  }
}

function startMixerPolling() {
  stopMixerPolling();
  loadMixer(true);
  loadPresets();
  mixerTimer = setInterval(() => {
    if (S.screen === "tools" && S.conn === "online" && !document.hidden) loadMixer(true);
  }, MIXER_POLL_MS);
}

function stopMixerPolling() {
  if (mixerTimer) { clearInterval(mixerTimer); mixerTimer = null; }
}

export function initTools() {
  render();
  bus.on("screen", (name) => {
    if (name === "tools") {
      if (S.conn === "online") { loadSounds(); startMixerPolling(); }
    } else {
      stopMixerPolling();
    }
  });
  bus.on("ready", () => {
    if (S.screen === "tools") { loadSounds(); startMixerPolling(); }
  });
  bus.on("conn", () => {
    render();
    if (S.conn !== "online") stopMixerPolling();
    else if (S.screen === "tools") startMixerPolling();
  });
  bus.on("unpaired", () => {
    sounds = null; soundStatus = "idle";
    mixer = null; mixerStatus = "idle"; mixerSignature = ""; mixerRows.clear();
    holdUntil.clear(); draggingId = null;
    presets = []; presetStatus = "idle"; presetsRev = 0; savingScene = false; sceneName = "";
    stopMixerPolling();
    render();
  });
  bus.on("config", () => { render(); if (S.screen === "tools") loadPresets(); });
  bus.on("devices_loaded", render);
}
