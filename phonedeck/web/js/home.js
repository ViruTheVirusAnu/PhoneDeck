/* Home: the laptop, its connection, and the things used most. */
import { $, S, bus, h, icon, section, skeleton, syncDisabled } from "./core.js";
import { appTile, deckTile, mediaCard, volumeCard } from "./widgets.js";

const root = $("#screen-home");
const STATUS = { online: ["online", "Connected"], connecting: ["wait", "Connecting…"], offline: ["wait", "Reconnecting…"] };

function hero() {
  const [dot, text] = STATUS[S.conn];
  return h("div", { class: "card hero" },
    h("div", { class: "hero-top" },
      h("div", { class: "hero-ico" }, icon("laptop")),
      h("div", {}, h("div", { class: "hero-name" }, S.host || "Your laptop"),
        h("div", { class: "hero-sub" }, h("span", { class: "dot " + dot }), h("span", { "data-hero-status": "" }, text)))),
    h("div", { class: "hero-foot" }, h("span", {}, "Last sync ", h("b", { "data-sync": "" }, S.lastSync ? "just now" : "waiting…")),
      h("span", {}, `${S.cfg.apps.length} apps · ${S.cfg.buttons.length} buttons`)));
}

function render() {
  if (!S.cfg) {
    root.replaceChildren(h("div", { class: "screen-head" }, h("h1", {}, "Home")), skeleton(130), skeleton(96), skeleton(96));
    return;
  }
  const firstPage = S.cfg.pages[0].id;
  const quick = S.cfg.buttons.filter((b) => b.page === firstPage).slice(0, 4);
  const apps = S.cfg.apps.slice(0, 4);
  root.replaceChildren(
    h("div", { class: "screen-head" }, h("h1", {}, "Home")),
    hero(),
    h("div", { class: "home-cols" }, mediaCard(), volumeCard()),
    section("Quick controls",
      quick.length ? h("div", { class: "tile-row" }, quick.map((b) => deckTile(b))) : h("div", { class: "card empty" }, h("strong", {}, "No buttons yet"), "Add some on the Controls screen."),
      "All controls", "#controls"),
    section("Apps",
      apps.length ? h("div", { class: "tile-row" }, apps.map((a) => appTile(a, true))) : h("div", { class: "card empty" }, h("strong", {}, "No apps configured"), "Add apps to config.json on the laptop."),
      "All apps", "#apps"));
  syncDisabled(root);
}

function updateHero() {
  if (!S.cfg) return;
  const [dot, text] = STATUS[S.conn];
  const d = $(".hero-sub .dot", root), t = $("[data-hero-status]", root);
  if (d) d.className = "dot " + dot;
  if (t) t.textContent = text;
  const name = $(".hero-name", root);
  if (name) name.textContent = S.host || "Your laptop";
  syncDisabled(root);
}

export function initHome() {
  render();
  bus.on("ready", render);
  bus.on("config", render);
  bus.on("unpaired", render);
  bus.on("conn", updateHero);
}
