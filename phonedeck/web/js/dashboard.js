/* Dashboard: the laptop, glanceable status, media, volume, and quick shortcuts. */
import { $, S, bus, h, icon, section, skeleton, syncDisabled } from "./core.js";
import { appTile, deckTile, fanCard, mediaCard, systemMonitorCard } from "./widgets.js";
import { audioCard } from "./audio.js";
import { openParty } from "./party.js";

const root = $("#screen-dashboard");
const STATUS = { online: ["online", "Connected"], connecting: ["wait", "Connecting…"], offline: ["wait", "Reconnecting…"] };

function hero() {
  const [dot, text] = STATUS[S.conn] || ["wait", "Connecting…"];
  return h("div", { class: "card hero" },
    h("div", { class: "hero-top" },
      h("div", { class: "hero-ico" }, icon("laptop")),
      h("div", {}, h("div", { class: "hero-name" }, S.host || "Your laptop"),
        h("div", { class: "hero-sub" }, h("span", { class: "dot " + dot }), h("span", { "data-hero-status": "" }, text)))),
    h("div", { class: "hero-foot" }, h("span", {}, "Last sync ", h("b", { "data-sync": "" }, S.lastSync ? "just now" : "waiting…")),
      h("span", {}, `${(S.cfg.apps || []).length} apps · ${(S.cfg.buttons || []).length} buttons`)));
}

function partyCard() {
  return h("button", { class: "party-card", type: "button", "data-need": "conn",
    onclick: () => openParty() },
    h("span", { class: "party-orb" }, icon("party")),
    h("span", { class: "party-copy" },
      h("strong", {}, "Party mode"),
      h("span", {}, "Turn this phone into a light show that reacts to the laptop's audio.")),
    h("span", { class: "party-go" }, "Start"));
}

function render() {
  if (!root) return;
  if (!S.cfg) {
    root.replaceChildren(h("div", { class: "screen-head" }, h("h1", {}, "Dashboard")), skeleton(130), skeleton(96), skeleton(96));
    return;
  }
  const firstPage = (S.cfg.pages && S.cfg.pages[0]) ? S.cfg.pages[0].id : null;
  const quick = firstPage ? (S.cfg.buttons || []).filter((b) => b.page === firstPage).slice(0, 4) : [];
  const apps = (S.cfg.apps || []).slice(0, 4);
  root.replaceChildren(
    h("div", { class: "screen-head" }, h("h1", {}, "Dashboard")),
    hero(),
    partyCard(),
    systemMonitorCard(),
    fanCard(),
    h("div", { class: "home-cols" }, mediaCard(), audioCard()),
    section("Quick deck",
      quick.length ? h("div", { class: "tile-row" }, quick.map((b) => deckTile(b))) : h("div", { class: "card empty" }, h("strong", {}, "No buttons yet"), "Add some on the Deck screen."),
      "Open deck", "#deck"),
    section("Quick apps",
      apps.length ? h("div", { class: "tile-row" }, apps.map((a) => appTile(a, true))) : h("div", { class: "card empty" }, h("strong", {}, "No apps configured"), "Add apps on the Apps screen."),
      "All apps", "#apps"));
  syncDisabled(root);
}

function updateHero() {
  if (!root || !S.cfg) return;
  const [dot, text] = STATUS[S.conn] || ["wait", "Connecting…"];
  const d = $(".hero-sub .dot", root), t = $("[data-hero-status]", root);
  if (d) d.className = "dot " + dot;
  if (t) t.textContent = text;
  const name = $(".hero-name", root);
  if (name) name.textContent = S.host || "Your laptop";
  syncDisabled(root);
}

export function initDashboard() {
  render();
  bus.on("ready", render);
  bus.on("config", render);
  bus.on("unpaired", render);
  bus.on("conn", updateHero);
}
