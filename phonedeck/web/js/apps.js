/* Apps: the launcher. Launching goes through the laptop's allowlist; the phone only names an app id. */
import { $, S, bus, h, skeleton, syncDisabled } from "./core.js";
import { appTile } from "./widgets.js";

const root = $("#screen-apps");

function render() {
  const head = h("div", { class: "screen-head" }, h("h1", {}, "Apps"), h("p", {}, "Open an app on your laptop."));
  if (!S.cfg) { root.replaceChildren(head, skeleton(72), skeleton(72), skeleton(72)); return; }
  root.replaceChildren(head, S.cfg.apps.length
    ? h("div", { class: "apps-grid" }, S.cfg.apps.map((a) => appTile(a)))
    : h("div", { class: "card empty" }, h("strong", {}, "No apps yet"),
        "Add them under ", h("code", {}, "apps"), " in ", h("code", {}, "~/.config/phonedeck/config.json"), " on the laptop, then restart PhoneDeck."));
  syncDisabled(root);
}

export function initApps() {
  render();
  bus.on("ready", render);
  bus.on("config", render);
  bus.on("unpaired", render);
}
