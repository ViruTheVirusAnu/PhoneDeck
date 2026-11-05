/* Components used on more than one screen: media player, volume, deck tiles, app tiles. */
import { S, bus, buzz, confirmDialog, h, icon, syncDisabled, toast } from "./core.js";
import { perform, send } from "./conn.js";

/* Live widgets refresh themselves whenever state or connection changes. Ones that left the page drop out. */
const live = new Set();
function register(el, update) { live.add({ el, update }); update(); }
function refreshAll() {
  for (const w of [...live]) { if (!w.el.isConnected) live.delete(w); else w.update(); }
}
bus.on("state", refreshAll);
bus.on("conn", refreshAll);

const safeUrl = (u) => { try { return new URL(u).href; } catch { return ""; } };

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
    const url = np.art ? safeUrl(np.art) : "";
    art.style.backgroundImage = url ? `url("${url}")` : "";
    art.replaceChildren(...(url ? [] : [icon("music")]));
    play.querySelector("use").setAttribute("href", playing ? "#i-pause" : "#i-play");
    play.setAttribute("aria-label", playing ? "Pause" : "Play");
    syncDisabled(el);
  });
  return el;
}

let dragging = false;                       // while a slider is being dragged, incoming volume updates must not move it
export function volumeCard(full = false) {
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
  slider.addEventListener("change", async () => {
    await perform({ type: "volume", level: Number(slider.value) }, card);                               // the final value is acknowledged
    setTimeout(() => { dragging = false; }, 400);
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

export async function pressButton(b, el) {
  buzz();
  if (b.confirm) {
    const yes = await confirmDialog({ title: `Run “${b.label || b.action.value}”?`, body: "This button asks for confirmation before it runs.", confirmLabel: "Run" });
    if (!yes) return;
  }
  perform({ type: "press", id: b.id, ...(b.confirm ? { confirmed: true } : {}) }, el);
}
export function deckTile(b, onTap) {
  const t = h("button", { class: "tile", "data-need": "conn", "aria-label": b.label || b.action.value, onclick: () => (onTap || pressButton)(b, t) },
    h("span", { class: "ico-chip" }, b.icon), h("span", { class: "lbl" }, b.label || b.action.value));
  t.style.setProperty("--c", b.color);
  return t;
}
export function appTile(a, compact = false) {
  const open = async () => {
    buzz();
    if (await perform({ type: "launch", app: a.id }, t)) toast(`Opened ${a.name}`, "success");   // only after the laptop confirms
  };
  const t = compact
    ? h("button", { class: "tile", "data-need": "conn", "aria-label": `Open ${a.name}`, onclick: open }, h("span", { class: "ico-chip" }, a.icon), h("span", { class: "lbl" }, a.name))
    : h("button", { class: "tile app-card", "data-need": "conn", "aria-label": `Open ${a.name}`, onclick: open },
        h("span", { class: "ico-chip" }, a.icon), h("span", { class: "lbl" }, a.name), h("span", { class: "muted" }, "Open"));
  return t;
}
