/* Audio Control Center: master volume, output device, per-app mixer and saved scenes
   in one dashboard card. Everything is backed by the existing REST endpoints; this
   module only renders what the laptop reports and never talks to audio tools directly. */
import { S, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, skeleton, syncDisabled, textDialog, toast } from "./core.js";
import { api, perform, send } from "./conn.js";

const live = new Set();
function register(el, update) { live.add({ el, update }); update(); }
function refreshAll() {
  for (const w of [...live]) { if (!w.el.isConnected) live.delete(w); else w.update(); }
}
bus.on("state", refreshAll);
bus.on("conn", refreshAll);
bus.on("devices_loaded", refreshAll);
bus.on("audio_scenes", () => cardRefreshScenes());

const online = () => S.conn === "online";
const canManage = () => Boolean(S.you && Array.isArray(S.you.caps) && S.you.caps.includes("manage"));

let cardRefreshScenes = () => {};

function paintVolume(slider, out, mute, setLevel = true) {
  if (S.vol && setLevel) {
    slider.value = S.vol.level;
    slider.style.setProperty("--fill", slider.value + "%");
    out.textContent = slider.value;
  }
  const silent = Boolean(S.vol && (S.vol.muted || S.vol.level === 0));
  mute.querySelector("use").setAttribute("href", silent ? "#i-mute" : "#i-vol");
  mute.setAttribute("aria-pressed", String(Boolean(S.vol && S.vol.muted)));
}

function scenePill(preset, onApply) {
  return h("button", { class: "scene-pill", type: "button", "data-need": "conn",
    "aria-label": `Apply scene ${preset.name}`, onclick: onApply }, icon("bolt"), h("span", {}, preset.name));
}

async function openOutputSheet(getOutputs, reload, paintCard) {
  if (!online()) { toast("Not connected to your laptop", "error"); return; }
  const list = h("div", { class: "list output-list" });
  const note = h("p", { class: "muted" }, "Only output devices reported by the laptop are listed.");
  const refresh = h("button", { class: "btn small", type: "button", "data-need": "conn" },
    icon("refresh"), "Refresh");
  const sheet = h("div", { class: "audio-sheet" },
    h("div", { class: "sec" }, h("h2", {}, "Output device"),
      h("button", { class: "btn small", type: "button", onclick: closeSheet }, "Close")),
    list, note, h("div", { class: "actions" }, refresh));
  openSheet([sheet], { label: "Output device" });

  const paint = () => {
    const data = getOutputs();
    if (!data) {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "Reading outputs"),
        "Asking the laptop for its output devices."));
      return;
    }
    if (!data.available) {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "Output switching unavailable"),
        data.reason || "Output switching is unavailable on the laptop."));
      return;
    }
    if (!Array.isArray(data.outputs) || !data.outputs.length) {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "No output devices"),
        "The laptop did not report any output devices."));
      return;
    }
    list.replaceChildren(...data.outputs.map((o) => {
      const row = h("button", { class: "output-row" + (o.default ? " is-default" : ""), type: "button",
        "data-need": "conn", "aria-label": o.default ? `${o.name} (current output)` : `Switch to ${o.name}` },
      h("span", { class: "ico-chip" }, icon("sound")),
      h("span", { class: "output-main" },
        h("span", { class: "output-name" }, o.name),
        h("span", { class: "output-meta" }, o.default ? "Current output" : "Switch to this output")),
      o.default ? h("span", { class: "badge" }, "Default") : null,
      icon(o.default ? "check" : "chevron"));
      row.addEventListener("click", async () => {
        if (o.default) { closeSheet(); return; }
        buzz();
        row.classList.add("pending");
        try {
          await api("POST", "/api/outputs/default", { id: o.id });
          const data = getOutputs();
          if (data && Array.isArray(data.outputs)) {
            for (const item of data.outputs) item.default = item.id === o.id;
            if (data.outputs.some((item) => item.id === o.id)) data.default = o.id;
          }
          toast(`Output: ${o.name}`, "success");
          paintCard();
          paint();
          closeSheet();
        } catch (e) {
          toast(e.message, "error");
        } finally {
          row.classList.remove("pending");
        }
      });
      return row;
    }));
  };

  const refreshNow = async () => {
    refresh.classList.add("pending");
    await reload(true);
    paintCard();
    paint();
    refresh.classList.remove("pending");
  };
  refresh.addEventListener("click", refreshNow);
  paint();
  await refreshNow();
}

async function openMixerSheet() {
  if (!online()) { toast("Not connected to your laptop", "error"); return; }
  let data = null;
  let status = "loading";
  let loading = false;
  let signature = "";
  let scenes = [];
  let scenesReady = false;
  let draggingId = null;
  const rows = new Map();
  const hold = new Map();

  const list = h("div", { class: "list mixer-list" });
  const sceneBar = h("div", { class: "mixer-scenes", "aria-label": "Saved scenes" });
  const note = h("p", { class: "muted audio-note" }, "");
  const muteAll = h("button", { class: "btn small", type: "button", "data-need": "conn" },
    icon("mute"), "Mute all");
  const save = h("button", { class: "btn small", type: "button", "data-need": "conn" },
    icon("plus"), "Save scene");
  const refresh = h("button", { class: "btn small", type: "button", "data-need": "conn" },
    icon("refresh"), "Refresh");

  function paintMute(row, muted) {
    row.muted = muted;
    row.mute.className = "btn small" + (muted ? " primary" : "");
    row.mute.setAttribute("aria-pressed", String(muted));
    row.mute.replaceChildren(icon(muted ? "mute" : "vol"), muted ? "Muted" : "Mute");
  }

  function setLocalLevel(id, level) {
    const stream = data && data.streams.find((s) => s.id === id);
    if (stream) stream.volume = level;
    const row = rows.get(id);
    if (!row) return;
    row.stream.volume = level;
    row.slider.value = String(level);
    row.pct.textContent = `${level}%`;
  }

  function setLocalMuted(id, muted) {
    const stream = data && data.streams.find((s) => s.id === id);
    if (stream) stream.muted = muted;
    const row = rows.get(id);
    if (row) paintMute(row, muted);
  }

  function updateMuteAll() {
    const streams = data ? data.streams : [];
    const allMuted = streams.length > 0 && streams.every((s) => s.muted);
    muteAll.replaceChildren(icon(allMuted ? "vol" : "mute"), allMuted ? "Unmute all" : "Mute all");
    muteAll.disabled = !streams.length;
    muteAll.dataset.muted = allMuted ? "1" : "";
  }

  function updateValues() {
    if (!data) return;
    for (const s of data.streams) {
      const row = rows.get(s.id);
      if (!row) continue;
      row.stream = s;
      const held = draggingId === s.id || Date.now() < (hold.get(s.id) || 0);
      if (typeof s.volume === "number" && !held) {
        const value = String(s.volume);
        if (row.slider.value !== value) row.slider.value = value;
        row.pct.textContent = `${s.volume}%`;
      }
      if (row.muted !== Boolean(s.muted)) paintMute(row, Boolean(s.muted));
    }
    updateMuteAll();
  }

  function rowFor(s) {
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
      const row = rows.get(s.id);
      sendMixer(row ? row.stream : s, { level: Number(slider.value) });
    });

    const mute = h("button", {
      class: "btn small" + (s.muted ? " primary" : ""),
      "aria-pressed": String(Boolean(s.muted)),
      "data-need": "conn",
      title: s.muted ? "Unmute this app" : "Mute this app",
      onclick: () => {
        const row = rows.get(s.id);
        const current = row ? row.stream : s;
        sendMixer(current, { muted: !current.muted });
      },
    }, icon(s.muted ? "mute" : "vol"), s.muted ? "Muted" : "Mute");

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
        h("div", { class: "mixer-buttons" }, mute)));
    rows.set(s.id, { slider, pct, mute, muted: Boolean(s.muted), stream: s });
    return row;
  }

  function paintScenes() {
    const chips = scenes.map((p) => h("div", { class: "scene-chip" },
      h("button", { class: "scene-apply", "data-need": "conn", "aria-label": `Apply scene ${p.name}`,
        onclick: () => applyScene(p) }, icon("bolt"), h("span", {}, p.name)),
      canManage()
        ? h("button", { class: "scene-del", "data-need": "conn", title: `Delete scene ${p.name}`,
          "aria-label": `Delete scene ${p.name}`, onclick: () => deleteScene(p) }, "×")
        : null));
    if (!chips.length) {
      sceneBar.replaceChildren(h("span", { class: "muted", style: "font-size:12px" },
        scenesReady ? "No saved scenes yet." : "Reading scenes…"));
    } else {
      sceneBar.replaceChildren(...chips);
    }
    save.hidden = !canManage() || !data || !data.streams || !data.streams.length;
  }

  function rebuild() {
    const ids = data && Array.isArray(data.streams) ? data.streams.map((s) => s.id).join(",") : "";
    signature = `${status}|${data ? data.available : ""}|${ids}`;
    if (status === "loading" && !data) {
      list.replaceChildren(skeleton(64), skeleton(64));
      note.textContent = "Reading app audio from the laptop…";
    } else if (status === "error") {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "Could not read app volumes"),
        "Check the connection and try again."));
      note.textContent = "";
    } else if (!data || !data.available) {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "Mixer unavailable"),
        data && data.reason ? `The laptop cannot control app audio: ${data.reason}.`
          : "The app volume mixer is unavailable on this laptop."));
      note.textContent = "";
    } else if (!data.streams.length) {
      list.replaceChildren(h("div", { class: "empty" }, h("strong", {}, "Nothing is playing"),
        "Start audio in an app and its volume appears here."));
      note.textContent = "The mixer only shows apps that are playing audio right now.";
    } else {
      rows.clear();
      list.replaceChildren(...data.streams.map(rowFor));
      note.textContent = "Volume changes apply immediately. Scenes match apps by name, not by stream id.";
    }
    updateMuteAll();
    paintScenes();
    syncDisabled(sheet);
  }

  async function load(silent = false) {
    if (loading || !online()) return;
    loading = true;
    try {
      const next = await api("GET", "/api/mixer");
      data = {
        available: Boolean(next.available),
        reason: next.reason || "",
        streams: Array.isArray(next.streams) ? next.streams : [],
      };
      status = "ready";
    } catch (e) {
      if (!silent || !data) status = "error";
      if (!silent) toast(e.message, "error");
    } finally {
      loading = false;
      const ids = data && Array.isArray(data.streams) ? data.streams.map((s) => s.id).join(",") : "";
      const nextSignature = `${status}|${data ? data.available : ""}|${ids}`;
      if (nextSignature !== signature) rebuild(); else updateValues();
    }
  }

  async function loadScenes() {
    try {
      const next = await api("GET", "/api/mixer/presets");
      scenes = Array.isArray(next.presets) ? next.presets : [];
      scenesReady = true;
    } catch {
      scenes = [];
      scenesReady = false;
    }
    paintScenes();
  }

  async function sendMixer(stream, body) {
    if (!online()) return;
    buzz();
    const id = stream.id;
    hold.set(id, Date.now() + 1600);
    try {
      if (body.level != null) {
        setLocalLevel(id, body.level);
        await api("POST", `/api/mixer/${id}/volume`, { level: body.level });
      } else {
        setLocalMuted(id, Boolean(body.muted));
        await api("POST", `/api/mixer/${id}/mute`, { muted: Boolean(body.muted) });
      }
    } catch (e) {
      hold.delete(id);
      toast(e.message, "error");
      buzz("error");
      load(true);
    }
    updateMuteAll();
  }

  async function muteAllNow() {
    if (!online() || !data) return;
    const muted = muteAll.dataset.muted !== "1";
    buzz();
    const now = Date.now();
    for (const s of data.streams) {
      hold.set(s.id, now + 1600);
      setLocalMuted(s.id, muted);
    }
    try {
      const r = await api("POST", "/api/mixer/mute-all", { muted });
      toast(`${muted ? "Muted" : "Unmuted"} ${r.streams} app(s)`, "success");
    } catch (e) {
      toast(e.message, "error");
      buzz("error");
    }
    updateMuteAll();
    setTimeout(() => load(true), 700);
  }

  async function applyScene(preset) {
    if (!online()) return;
    buzz();
    try {
      const r = await api("POST", `/api/mixer/presets/${preset.id}/apply`);
      if (r.applied) toast(`Applied “${preset.name}” to ${r.applied} app(s)`, "success");
      else toast(`“${preset.name}” matches no app that is playing`, "error");
    } catch (e) {
      toast(e.message, "error");
      buzz("error");
    }
    setTimeout(() => load(true), 700);
  }

  async function saveScene() {
    const name = await textDialog({ title: "Save scene", label: "Scene name", confirmLabel: "Save" });
    if (!name) return;
    try {
      await api("POST", "/api/mixer/presets", { name });
      toast(`Saved scene “${name}”`, "success");
      buzz("success");
      await loadScenes();
      await cardRefreshScenes();
    } catch (e) {
      toast(e.message, "error");
      buzz("error");
    }
  }

  async function deleteScene(preset) {
    const yes = await confirmDialog({ title: `Delete “${preset.name}”?`, body: "This removes the saved mix from the laptop.",
      confirmLabel: "Delete", danger: true });
    if (!yes) return;
    try {
      await api("DELETE", `/api/mixer/presets/${preset.id}`);
      toast(`Deleted “${preset.name}”`, "success");
      await loadScenes();
      await cardRefreshScenes();
    } catch (e) {
      toast(e.message, "error");
    }
  }

  muteAll.addEventListener("click", muteAllNow);
  save.addEventListener("click", saveScene);
  refresh.addEventListener("click", () => { load(); loadScenes(); });

  const sheet = h("div", { class: "audio-sheet" },
    h("div", { class: "sec" }, h("h2", {}, "App mixer"),
      h("button", { class: "btn small", type: "button", onclick: closeSheet }, "Close")),
    sceneBar,
    h("div", { class: "mixer-tools" }, muteAll, refresh, save),
    list, note);
  let timer = null;
  openSheet([sheet], { label: "App mixer", onClose: () => clearInterval(timer) });
  timer = setInterval(() => load(true), 3500);
  rebuild();
  await Promise.all([load(), loadScenes()]);
}

export function audioCard(full = false) {
  let dragging = false;
  let outputs = null;
  let outputsStatus = "idle";
  let outputsLoading = false;
  let outputsAt = 0;
  let outputsPromise = null;
  let presets = [];
  let presetsStatus = "idle";
  let presetsLoading = false;
  let presetsAt = 0;
  let presetsPromise = null;

  const outputName = h("span", { class: "audio-out-name" }, "Output device");
  const outputBtn = h("button", { class: "audio-out", type: "button", "data-need": "conn",
    "aria-label": "Choose audio output", onclick: () => openOutputSheet(() => outputs, loadOutputs, paintOutput) },
  icon("sound"), outputName, icon("chevron"));

  const mute = h("button", { class: "round", "aria-label": "Mute or unmute", "aria-pressed": false, "data-need": "mixer",
    onclick: (e) => { buzz(); perform({ type: "volume", value: "mute" }, e.currentTarget); } }, icon("vol"));
  const slider = h("input", { type: "range", min: 0, max: 100, value: 0,
    "aria-label": "Master volume", "data-need": "mixer" });
  const out = h("output", {}, "0");
  const step = (value, label, name, short) => h("button", { class: "btn small", "data-need": "mixer",
    "aria-label": label, onclick: (e) => { buzz(); perform({ type: "volume", value }, e.currentTarget); } },
  icon(name), short);
  const mixerBtn = h("button", { class: "btn small", type: "button", "data-need": "conn",
    "aria-label": "Open the app mixer and scenes", onclick: () => openMixerSheet() },
  icon("sound"), "Mixer");
  const scenes = h("div", { class: "audio-scenes", "aria-label": "Saved scenes" });
  const note = h("p", { class: "audio-note" }, "");

  const card = h("div", { class: "card audio-card" },
    h("div", { class: "sec audio-head" }, h("h2", { class: "audio-title" }, icon("vol"), h("span", {}, "Audio")), outputBtn),
    h("div", { class: "vol" }, mute, slider, out),
    h("div", { class: "audio-actions" },
      step("down", "Volume down", "voldown", "Down"),
      step("up", "Volume up", "volup", "Up"),
      mixerBtn),
    h("div", { class: "audio-scenes-wrap" },
      h("span", { class: "audio-label" }, "Scenes"), scenes),
    note);

  const paintSlider = () => { slider.style.setProperty("--fill", slider.value + "%"); out.textContent = slider.value; };
  let lastSent = 0;
  slider.addEventListener("input", () => {
    dragging = true;
    paintSlider();
    const now = Date.now();
    if (now - lastSent > 70) { lastSent = now; send({ type: "volume", level: Number(slider.value) }); }
  });
  const endDrag = () => { dragging = false; };
  slider.addEventListener("pointerup", endDrag);
  slider.addEventListener("pointercancel", endDrag);
  slider.addEventListener("blur", endDrag);
  slider.addEventListener("change", () => {
    perform({ type: "volume", level: Number(slider.value) }, card);
    setTimeout(endDrag, 400);
  });

  function paintOutput() {
    const current = outputs && Array.isArray(outputs.outputs)
      ? outputs.outputs.find((o) => o.default) : null;
    outputName.textContent = current ? current.name : "Output device";
    outputBtn.title = current ? `Audio output: ${current.name}` : "Choose audio output";
    if (!online()) note.textContent = "Connect to change audio.";
    else if (outputsStatus === "error") note.textContent = "Could not read the laptop's output devices.";
    else if (outputs && !outputs.available) note.textContent = outputs.reason || "Output switching is unavailable.";
    else if (current) note.textContent = `Playing through ${current.name}.`;
    else note.textContent = "The laptop did not report an output device.";
  }

  function paintScenes() {
    const chips = presets.slice(0, 8).map((p) => scenePill(p, async (e) => {
      if (!online()) return;
      const button = e.currentTarget;
      buzz();
      button.classList.add("pending");
      try {
        const r = await api("POST", `/api/mixer/presets/${p.id}/apply`);
        if (r.applied) toast(`Applied “${p.name}” to ${r.applied} app(s)`, "success");
        else toast(`“${p.name}” matches no app that is playing`, "error");
      } catch (err) {
        toast(err.message, "error");
      } finally {
        button.classList.remove("pending");
      }
    }));
    if (chips.length) scenes.replaceChildren(...chips);
    else if (presetsStatus === "error") scenes.replaceChildren(h("span", { class: "audio-empty" }, "Scenes unavailable"));
    else if (presetsStatus === "ready") scenes.replaceChildren(h("span", { class: "audio-empty" }, "No saved scenes"));
    else scenes.replaceChildren(h("span", { class: "audio-empty" }, "Reading scenes…"));
  }

  async function loadOutputs(force = false) {
    if (!online()) { paintOutput(); return; }
    if (outputsPromise) return outputsPromise;
    if (!force && Date.now() - outputsAt < 15000) return;
    outputsPromise = (async () => {
      outputsLoading = true;
      outputsStatus = "loading";
      try {
        outputs = await api("GET", "/api/outputs");
        outputsStatus = "ready";
      } catch (e) {
        outputsStatus = "error";
        if (force) toast(e.message, "error");
      } finally {
        outputsLoading = false;
        outputsAt = Date.now();
        paintOutput();
      }
    })();
    try { await outputsPromise; } finally { outputsPromise = null; }
  }

  async function loadPresets(force = false) {
    if (!online()) { paintScenes(); return; }
    if (presetsPromise) return presetsPromise;
    if (!force && Date.now() - presetsAt < 15000) return;
    presetsPromise = (async () => {
      presetsLoading = true;
      try {
        const data = await api("GET", "/api/mixer/presets");
        presets = Array.isArray(data.presets) ? data.presets : [];
        presetsStatus = "ready";
      } catch (e) {
        presetsStatus = "error";
        if (force) toast(e.message, "error");
      } finally {
        presetsLoading = false;
        presetsAt = Date.now();
        paintScenes();
      }
    })();
    try { await presetsPromise; } finally { presetsPromise = null; }
  }

  cardRefreshScenes = () => loadPresets(true);

  register(card, () => {
    paintVolume(slider, out, mute, !dragging);
    if (!dragging) paintSlider();
    if (online()) {
      loadOutputs();
      loadPresets();
    } else {
      paintOutput();
      paintScenes();
    }
    syncDisabled(card);
  });

  return card;
}
