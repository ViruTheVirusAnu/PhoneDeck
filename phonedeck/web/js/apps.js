/* Apps & Commands: launch discovered applications, manage custom applications and commands.
   Authorized users with the "manage" capability can add, edit, and delete applications and commands. */
import { $, S, bus, buzz, closeSheet, confirmDialog, h, icon, openSheet, skeleton, syncDisabled, toast } from "./core.js";
import { api, perform } from "./conn.js";
import { iconChip } from "./widgets.js";
import { createIconUpload } from "./icon-upload.js";

const root = $("#screen-apps");
const EMOJIS = ["🦊", "💻", "⌨️", "📁", "🎮", "💬", "🎧", "🚀", "🌐", "📝", "🎬", "🎨", "⚙️", "🔒", "🔔", "⭐", "📸", "🎙️", "💤", "🔢"];

let appsData = null;
let commandsData = null;
let discoveredApps = null;
let commandTemplates = null;
let activeTab = "installed"; // "installed" | "custom" | "commands"
let searchQuery = "";
let showHidden = false;
let loading = false;
let loadError = "";

function formatArgv(argv) {
  if (!Array.isArray(argv)) return "";
  return argv.map((a) => (/[ \t\n\r"']/.test(a) ? JSON.stringify(a) : a)).join(" ");
}

function parseArgv(str) {
  const s = str.trim();
  if (!s) return [];
  const tokens = [];
  const re = /"([^"\\]*(?:\\.[^"\\]*)*)"|'([^'\\]*(?:\\.[^'\\]*)*)'|(\S+)/g;
  let match;
  while ((match = re.exec(s)) !== null) {
    if (match[1] !== undefined) {
      tokens.push(match[1].replace(/\\(["\\])/g, "$1"));
    } else if (match[2] !== undefined) {
      tokens.push(match[2].replace(/\\(['\\])/g, "$1"));
    } else if (match[3] !== undefined) {
      tokens.push(match[3]);
    }
  }
  return tokens;
}

function slugify(text) {
  return (text || "")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 40);
}

let lastError = "";

function isAdded(a) {
  return (S.cfg && Array.isArray(S.cfg.apps) ? S.cfg.apps : []).some((x) => x.id === a.id);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch { /* clipboard API needs a secure context; fall through */ }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    const ok = document.execCommand("copy");
    area.remove();
    return ok;
  } catch {
    return false;
  }
}

async function load(refresh = false) {
  if (loading || S.conn !== "online") return;
  loading = true;
  const managerAtStart = S.canManage;
  try {
    const note = (e) => { lastError = (e && e.message) || "Could not reach the laptop"; return null; };
    const promises = [
      api("GET", `/api/apps/discovered${refresh ? "?refresh=1" : ""}`).catch(note),
      api("GET", "/api/commands/templates").catch(note),
    ];
    if (S.canManage) {
      promises.push(
        api("GET", "/api/apps").catch(note),
        api("GET", "/api/commands").catch(note)
      );
    }
    const results = await Promise.all(promises);
    if (results[0] && results[0].apps) discoveredApps = results[0].apps;
    if (results[1] && results[1].templates) commandTemplates = results[1].templates;
    if (S.canManage) {
      if (results[2] && results[2].apps) appsData = results[2].apps;
      if (results[3] && results[3].commands) commandsData = results[3].commands;
    }
    loadError = lastError;
    lastError = "";
  } finally {
    loading = false;
    render();
    // A capability can be granted or revoked while a load is in flight. Reload so
    // manager-only lists (with argv) are fetched for the new state.
    if (managerAtStart !== S.canManage && S.conn === "online") load();
  }
}

function errorCard() {
  return h("div", { class: "card empty" },
    h("strong", {}, "Could not load apps"),
    h("p", { class: "muted", style: "margin:6px 0 10px;font-size:13px" }, loadError || "The laptop did not answer."),
    h("button", { class: "btn small", "data-need": "conn", onclick: () => { buzz(); load(); } }, icon("refresh"), "Retry"));
}

/* ---------- Cards ---------- */
async function addDiscovered(a, btn) {
  buzz();
  if (btn) { btn.disabled = true; btn.setAttribute("aria-busy", "true"); }
  try {
    const res = await api("POST", "/api/apps", {
      id: a.id,
      name: (a.name || a.id).slice(0, 40),
      icon: a.icon,
      icon_ref: a.icon_ref || a.icon_raw || "",
      argv: a.argv,
    });
    if (res.config) S.cfg = res.config;
    toast(`Added “${a.name}” to Custom apps`, "success");
    render();                 // show the Added state immediately
    await load();             // refresh the full manager lists
  } catch (e) {
    toast(e.message, "error");
  } finally {
    if (btn && btn.isConnected) { btn.disabled = false; btn.removeAttribute("aria-busy"); }
  }
}

function discoveredAppCard(a) {
  const chip = iconChip(a, a.icon || "🚀");
  const metaText = a.comment || (a.categories && a.categories.join(", ")) || a.argv[0];
  const added = isAdded(a);

  const badges = [];
  if (!a.available) badges.push(h("span", { class: "mini-badge warn", title: "The program was not found on the laptop. You can still add it." }, "not found"));
  if (a.hidden) badges.push(h("span", { class: "mini-badge" }, "hidden"));
  if (added) badges.push(h("span", { class: "mini-badge ok" }, "added"));

  const info = h("div", { class: "app-list-info" },
    h("div", { class: "app-list-name" }, a.name),
    h("div", { class: "app-list-meta", title: metaText }, metaText),
    badges.length ? h("div", { class: "app-badges" }, ...badges) : null);

  const openBtn = h("button", {
    class: "btn small", "aria-label": `Open ${a.name}`,
    ...(a.available ? { "data-need": "conn" } : { disabled: true }),
    title: a.available ? null : "Executable not found on the laptop",
    onclick: async (e) => {
      buzz();
      if (await perform({ type: "launch", app: a.id }, e.currentTarget)) {
        toast(`Opened ${a.name}`, "success");
      }
    },
  }, "Open");

  let actions;
  if (!S.canManage) {
    actions = [h("button", {
      class: "btn small",
      onclick: async () => {
        buzz();
        const command = `phonedeck allow ${S.meId || "<id>"} manage`;
        if (await copyText(command)) toast(`Copied: ${command}`, "success");
        else toast(`On the laptop run: ${command}`, "info");
      },
    }, "Allow")];
  } else if (added) {
    const existing = (appsData || []).find((x) => x.id === a.id);
    actions = [openBtn];
    if (existing) {
      actions.push(h("button", {
        class: "btn small icon-only", "aria-label": `Edit ${a.name}`,
        onclick: () => { buzz(); openAppEditor(existing); },
      }, icon("edit")));
    }
  } else {
    actions = [
      h("button", {
        class: "btn small primary", "aria-label": `Add ${a.name} to custom applications`,
        onclick: (e) => addDiscovered(a, e.currentTarget),
      }, icon("plus"), "Add"),
      openBtn,
    ];
  }

  return h("div", { class: "app-list-item" }, chip, info, h("div", { class: "app-list-actions" }, ...actions));
}

function appCard(a) {
  const chip = iconChip(a, a.icon || "🚀");
  const info = h("div", { class: "app-list-info" },
    h("div", { class: "app-list-name" }, a.name),
    h("div", { class: "app-list-meta" }, a.argv ? formatArgv(a.argv) : a.id));

  const openBtn = h("button", {
    class: "btn small", "data-need": "conn", "aria-label": `Open ${a.name}`,
    onclick: async (e) => {
      buzz();
      if (await perform({ type: "launch", app: a.id }, e.currentTarget)) {
        toast(`Opened ${a.name}`, "success");
      }
    },
  }, "Open");

  const actions = [openBtn];
  if (S.canManage) {
    actions.push(h("button", {
      class: "btn small icon-only", "aria-label": `Edit ${a.name}`,
      onclick: () => { buzz(); openAppEditor(a); },
    }, icon("edit")));
  }

  return h("div", { class: "app-list-item" }, chip, info, h("div", { class: "app-list-actions" }, ...actions));
}

function commandCard(c) {
  const chip = h("div", { class: "ico-chip" }, icon("bolt"));
  const info = h("div", { class: "app-list-info" },
    h("div", { class: "app-list-name" }, c.name),
    h("div", { class: "app-list-meta" }, c.argv ? formatArgv(c.argv) : c.id));

  const runBtn = h("button", {
    class: "btn small", "data-need": "conn", "aria-label": `Run ${c.name}`,
    onclick: async (e) => {
      buzz();
      if (await perform({ type: "launch", command: c.id }, e.currentTarget)) {
        toast(`Executed ${c.name}`, "success");
      }
    },
  }, "Run");

  const actions = [runBtn];
  if (S.canManage) {
    actions.push(h("button", {
      class: "btn small icon-only", "aria-label": `Edit ${c.name}`,
      onclick: () => { buzz(); openCommandEditor(c); },
    }, icon("edit")));
  }

  return h("div", { class: "app-list-item" }, chip, info, h("div", { class: "app-list-actions" }, ...actions));
}

/* ---------- Screen Rendering ---------- */
function render() {
  if (!root) return;
  const head = h("div", { class: "screen-head" },
    h("h1", {}, "Apps & Commands"),
    h("p", {}, `Launch discovered apps and manage actions on ${S.host || "your laptop"}.`));

  if (!S.cfg) {
    root.replaceChildren(head, skeleton(72), skeleton(72), skeleton(72));
    return;
  }

  const customApps = (S.canManage && appsData) ? appsData : (S.cfg.apps || []);
  const commands = (S.canManage && commandsData) ? commandsData : (S.cfg.commands || []);
  const discApps = discoveredApps || [];

  // 3-tab segmented navigation
  const tabs = [
    ["installed", `Installed (${discApps.length})`],
    ["custom", `Custom (${customApps.length})`],
    ["commands", `Commands (${commands.length})`],
  ];

  const segBar = h("div", { class: "seg-tabs", role: "group", "aria-label": "Apps navigation" },
    tabs.map(([id, label]) => h("button", {
      type: "button",
      "aria-pressed": activeTab === id,
      onclick: () => { activeTab = id; render(); },
    }, label)));

  const contentParts = [];

  if (activeTab === "installed") {
    const hiddenCount = discApps.filter((a) => a.hidden).length;

    const installedActions = [
      h("button", {
        class: "btn small icon-only", "data-need": "conn",
        "aria-label": "Rescan installed applications",
        title: "Rescan installed applications",
        onclick: () => { buzz(); load(true); },
      }, icon("refresh")),
    ];
    if (S.canManage) {
      installedActions.push(h("button", {
        class: "btn small icon-only", "aria-label": "Add an application manually",
        title: "Add an application manually",
        onclick: () => { buzz(); openAppEditor(); },
      }, icon("plus")));
    }
    const installedHeader = h("div", { class: "sec" },
      h("h2", {}, "Installed apps"), ...installedActions);

    // Search input
    const searchInput = h("input", {
      type: "search",
      class: "search-input",
      placeholder: "Search installed applications…",
      value: searchQuery,
      "aria-label": "Search applications",
    });
    searchInput.addEventListener("input", (e) => {
      searchQuery = e.target.value.toLowerCase().trim();
      renderAppListOnly();
    });

    const filterParts = [];
    if (hiddenCount || showHidden) {
      filterParts.push(h("button", {
        class: "btn small filter-toggle", type: "button", "aria-pressed": showHidden,
        onclick: () => { buzz(); showHidden = !showHidden; render(); },
      }, showHidden ? "Hide hidden apps" : `Show hidden apps (${hiddenCount})`));
    }

    const searchBar = h("div", { class: "search-bar" }, searchInput);
    const filters = filterParts.length ? h("div", { class: "app-filters" }, ...filterParts) : null;

    const listContainer = h("div", { id: "disc-apps-list", class: "list" });
    const renderAppListOnly = () => {
      const q = searchQuery;
      const filtered = discApps.filter((a) => {
        if (a.hidden && !showHidden) return false;
        if (!q) return true;
        return a.name.toLowerCase().includes(q) ||
               (a.comment && a.comment.toLowerCase().includes(q)) ||
               a.id.toLowerCase().includes(q) ||
               (a.argv && a.argv[0].toLowerCase().includes(q));
      });

      if (loadError && !discApps.length) {
        listContainer.replaceChildren(errorCard());
      } else if (!filtered.length) {
        const empty = h("div", { class: "card empty" });
        if (q) {
          empty.append(h("strong", {}, "No matching applications"), "Try searching for another program name.");
        } else if (discApps.length && !showHidden) {
          empty.append(
            h("strong", {}, "All discovered applications are hidden"),
            "They are marked NoDisplay or Hidden by the desktop environment.",
            h("div", { class: "row-wrap", style: "justify-content:center;margin-top:12px" },
              h("button", { class: "btn small", onclick: () => { showHidden = true; render(); } }, "Show hidden apps")));
        } else {
          empty.append(
            h("strong", {}, "No applications discovered"),
            "PhoneDeck scans installed applications. Install an app, then rescan, or add one manually.");
          if (S.canManage) {
            empty.append(h("div", { class: "row-wrap", style: "justify-content:center;margin-top:12px" },
              h("button", { class: "btn small", onclick: () => load(true) }, icon("refresh"), "Rescan"),
              h("button", { class: "btn small primary", onclick: () => openAppEditor() }, icon("plus"), "Add manually")));
          }
        }
        listContainer.replaceChildren(empty);
      } else {
        listContainer.replaceChildren(...filtered.map(discoveredAppCard));
      }
      syncDisabled(listContainer);
    };

    renderAppListOnly();
    contentParts.push(installedHeader, searchBar);
    if (filters) contentParts.push(filters);
    contentParts.push(listContainer);
  } else if (activeTab === "custom") {
    const appsHeaderActions = [];
    if (S.canManage) {
      appsHeaderActions.push(h("button", {
        class: "btn small primary", onclick: () => { buzz(); openAppEditor(); },
      }, icon("plus"), "Add custom app"));
    }

    const appsSection = h("section", {},
      h("div", { class: "sec" }, h("h2", {}, "Custom applications"), ...appsHeaderActions),
      S.canManage && loadError && !appsData
        ? errorCard()
        : customApps.length
        ? h("div", { class: "list" }, customApps.map(appCard))
        : h("div", { class: "card empty" },
            h("strong", {}, "No custom applications configured"),
            S.canManage ? "Click \"Add custom app\" or add one from the Installed tab."
                        : "Allow management from your laptop to add custom apps."));
    contentParts.push(appsSection);
  } else if (activeTab === "commands") {
    const cmdHeaderActions = [];
    if (S.canManage) {
      cmdHeaderActions.push(h("button", {
        class: "btn small primary", onclick: () => { buzz(); openCommandEditor(); },
      }, icon("plus"), "Add command"));
    }

    // Command templates strip
    const templateElements = [];
    if (S.canManage && commandTemplates && commandTemplates.length) {
      templateElements.push(
        h("div", { class: "sec", style: "margin-top:4px" }, h("h2", {}, "Supported templates")),
        h("div", { class: "template-chips", role: "group", "aria-label": "Command templates" },
          commandTemplates.map((t) => h("button", {
            type: "button",
            onclick: () => {
              if (S.canManage) {
                openCommandEditor(null, t);
              } else {
                perform({ type: "launch", command: t.id }).then((ok) => {
                  if (ok) toast(`Executed ${t.name}`, "success");
                });
              }
            },
          }, `${t.icon || "⚡"} ${t.name}`))));
    }

    const commandsSection = h("section", {},
      h("div", { class: "sec" }, h("h2", {}, "Custom commands"), ...cmdHeaderActions),
      ...templateElements,
      S.canManage && loadError && !commandsData
        ? errorCard()
        : commands.length
        ? h("div", { class: "list" }, commands.map(commandCard))
        : h("div", { class: "card empty" },
            h("strong", {}, "No custom commands configured"),
            S.canManage ? "Click \"Add command\" or select a template above."
                        : "Allow management from your laptop to add commands."));
    contentParts.push(commandsSection);
  }

  const parts = [head, segBar, ...contentParts];

  if (!S.canManage) {
    const command = `phonedeck allow ${S.meId || "<id>"} manage`;
    const copyBtn = h("button", {
      class: "btn small", style: "margin-top:8px",
      onclick: async () => {
        buzz();
        if (await copyText(command)) toast("Copied the enable command", "success");
        else toast("Could not copy — select the command manually", "error");
      },
    }, icon("check"), "Copy command");
    parts.push(h("div", { class: "card info", style: "margin-top:16px" },
      h("div", { style: "display:flex; gap:12px; align-items:flex-start" },
        icon("apps"),
        h("div", { style: "min-width:0" },
          h("p", { style: "font-weight:600; margin:0 0 6px" }, "Managing apps & commands"),
          h("p", { class: "muted", style: "margin:0 0 8px; font-size:13px" },
            "Adding, editing and deleting apps or commands needs the manage capability. Allow this phone once on the laptop:"),
          h("p", { style: "margin:0" }, h("code", {}, command)),
          h("p", { class: "muted", style: "margin:8px 0 0; font-size:12px" },
            "No reconnect needed — this screen unlocks as soon as the laptop applies it."),
          copyBtn))));
  }

  root.replaceChildren(...parts);
  syncDisabled(root);
}

/* ---------- Application Editor ---------- */
function openAppEditor(existing, prefill) {
  const isEdit = Boolean(existing);
  const base = existing || prefill || null;

  let idTouched = isEdit || (prefill && prefill.id);

  const nameInput = h("input", {
    type: "text", maxlength: 40, id: "app-name",
    value: base ? base.name : "", placeholder: "e.g. Firefox", autofocus: true,
  });

  const idInput = h("input", {
    type: "text", maxlength: 40, id: "app-id",
    value: base ? base.id : "", placeholder: "e.g. firefox",
  });

  // Auto-slug ID from name if user hasn't manually entered one
  nameInput.addEventListener("input", () => {
    if (!idTouched) {
      idInput.value = slugify(nameInput.value);
    }
  });
  idInput.addEventListener("input", () => {
    idTouched = Boolean(idInput.value.trim());
  });

  const iconInput = h("input", {
    type: "text", maxlength: 8, id: "app-icon",
    value: base ? (base.icon || "🚀") : "🚀",
  });
  const emojiRow = h("div", { class: "row-wrap", style: "margin-top:6px" },
    EMOJIS.map((e) => h("button", {
      class: "emoji", type: "button", "aria-label": `Use ${e}`,
      onclick: () => { iconInput.value = e; },
    }, e)));

  const iconRefInput = h("input", {
    type: "text", maxlength: 512, id: "app-icon-ref",
    value: base ? (base.icon_ref || "") : "",
    placeholder: "e.g. firefox or /path/to/icon.png",
  });
  const iconUpload = createIconUpload({
    refInput: iconRefInput, initialUrl: base ? (base.icon_url || "") : "", idPrefix: "app-icon-upload",
  });

  const argvInput = h("input", {
    type: "text", id: "app-argv",
    value: base ? (Array.isArray(base.argv) ? formatArgv(base.argv) : base.argv) : "",
    placeholder: "e.g. firefox or code /path/to/project",
  });

  const save = async () => {
    const rawId = idInput.value.trim() || slugify(nameInput.value);
    const idVal = rawId;
    const nameVal = nameInput.value.trim() || idVal;
    const iconVal = iconInput.value.trim() || "🚀";
    const argvStr = argvInput.value.trim();

    if (!idVal || !/^[A-Za-z0-9_-]{1,40}$/.test(idVal)) {
      toast("App ID must be 1 to 40 characters (letters, digits, - or _)", "error");
      idInput.focus();
      return;
    }
    if (!argvStr) {
      toast("Executable command arguments are required", "error");
      argvInput.focus();
      return;
    }
    const argv = parseArgv(argvStr);
    if (!argv.length) {
      toast("Executable command arguments are required", "error");
      argvInput.focus();
      return;
    }

    const payload = { id: idVal, name: nameVal, icon: iconVal, argv };
    const iconRefVal = iconRefInput.value.trim();
    if (iconRefVal) payload.icon_ref = iconRefVal;
    try {
      if (isEdit) {
        await api("PUT", `/api/apps/${encodeURIComponent(existing.id)}`, payload);
        toast(`Updated “${nameVal}”`, "success");
      } else {
        await api("POST", "/api/apps", payload);
        toast(`Added “${nameVal}”`, "success");
      }
      closeSheet();
      await load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const remove = async () => {
    const yes = await confirmDialog({
      title: `Delete “${existing.name}”?`,
      body: "This application will be removed from PhoneDeck and any deck buttons using it.",
      confirmLabel: "Delete", danger: true,
    });
    if (!yes) return;
    try {
      await api("DELETE", `/api/apps/${encodeURIComponent(existing.id)}`);
      toast(`“${existing.name}” was deleted`, "success");
      closeSheet();
      await load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const actionButtons = [
    h("button", { class: "btn primary", onclick: save }, isEdit ? "Save changes" : "Add application"),
  ];
  if (isEdit) {
    actionButtons.push(h("button", { class: "btn danger", onclick: remove }, "Delete application"));
  }
  actionButtons.push(h("button", { class: "btn", onclick: closeSheet }, "Cancel"));

  openSheet([
    h("h2", {}, isEdit ? `Edit “${existing.name}”` : (prefill ? `Add “${prefill.name}”` : "Add application")),
    h("div", { class: "field" }, h("label", { for: "app-name" }, "Display name"), nameInput),
    h("div", { class: "field" }, h("label", { for: "app-id" }, "ID (letters, digits, - or _)"), idInput),
    h("div", { class: "field" }, h("label", { for: "app-icon" }, "Emoji fallback"), iconInput, emojiRow),
    h("div", { class: "field" },
      h("label", { for: "app-icon-ref" }, "Real icon (optional)"),
      iconRefInput,
      iconUpload.el,
      h("p", { class: "helper-text" }, "Theme icon name (e.g. firefox), an absolute image path, or an icon uploaded from this phone. Leave blank to use the app ID's system icon when available.")),
    h("div", { class: "field" },
      h("label", { for: "app-argv" }, "Executable arguments"),
      argvInput,
      h("p", { class: "helper-text" }, "First argument is the executable name. Quotes supported for paths with spaces.")),
    h("div", { class: "actions" }, ...actionButtons),
  ], { label: isEdit ? "Edit application" : "Add application" });
}

/* ---------- Command Editor ---------- */
function openCommandEditor(existing, prefill) {
  const isEdit = Boolean(existing);
  const base = existing || prefill || null;

  let idTouched = isEdit || (prefill && prefill.id);

  const nameInput = h("input", {
    type: "text", maxlength: 40, id: "cmd-name",
    value: base ? base.name : "", placeholder: "e.g. Lock screen", autofocus: true,
  });
  const idInput = h("input", {
    type: "text", maxlength: 40, id: "cmd-id",
    value: base ? base.id : "", placeholder: "e.g. lock",
  });
  const argvInput = h("input", {
    type: "text", id: "cmd-argv",
    value: base ? (Array.isArray(base.argv) ? formatArgv(base.argv) : base.argv) : "",
    placeholder: "e.g. lock screen command",
  });

  // Auto-slug ID from name if user hasn't typed an ID
  nameInput.addEventListener("input", () => {
    if (!idTouched) {
      idInput.value = slugify(nameInput.value);
    }
  });
  idInput.addEventListener("input", () => {
    idTouched = Boolean(idInput.value.trim());
  });

  // Templates picker in editor
  const templateSection = [];
  if (!isEdit && commandTemplates && commandTemplates.length) {
    templateSection.push(
      h("div", { class: "field" },
        h("span", { class: "lab" }, "Quick template"),
        h("div", { class: "row-wrap" },
          commandTemplates.map((t) => h("button", {
            type: "button",
            class: "btn small",
            onclick: () => {
              nameInput.value = t.name;
              idInput.value = t.id;
              idTouched = true;
              argvInput.value = formatArgv(t.argv);
            },
          }, `${t.icon || "⚡"} ${t.name}`)))));
  }

  const save = async () => {
    const rawId = idInput.value.trim() || slugify(nameInput.value);
    const idVal = rawId;
    const nameVal = nameInput.value.trim() || idVal;
    const argvStr = argvInput.value.trim();

    if (!idVal || !/^[A-Za-z0-9_-]{1,40}$/.test(idVal)) {
      toast("Command ID must be 1 to 40 characters (letters, digits, - or _)", "error");
      idInput.focus();
      return;
    }
    if (!argvStr) {
      toast("Command arguments are required", "error");
      argvInput.focus();
      return;
    }
    const argv = parseArgv(argvStr);
    if (!argv.length) {
      toast("Command arguments are required", "error");
      argvInput.focus();
      return;
    }

    const payload = { id: idVal, name: nameVal, argv };
    try {
      if (isEdit) {
        await api("PUT", `/api/commands/${encodeURIComponent(existing.id)}`, payload);
        toast(`Updated “${nameVal}”`, "success");
      } else {
        await api("POST", "/api/commands", payload);
        toast(`Added “${nameVal}”`, "success");
      }
      closeSheet();
      await load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const remove = async () => {
    const yes = await confirmDialog({
      title: `Delete “${existing.name}”?`,
      body: "This command will be removed from PhoneDeck and any deck buttons using it.",
      confirmLabel: "Delete", danger: true,
    });
    if (!yes) return;
    try {
      await api("DELETE", `/api/commands/${encodeURIComponent(existing.id)}`);
      toast(`“${existing.name}” was deleted`, "success");
      closeSheet();
      await load();
    } catch (e) {
      toast(e.message, "error");
    }
  };

  const actionButtons = [
    h("button", { class: "btn primary", onclick: save }, isEdit ? "Save changes" : "Add command"),
  ];
  if (isEdit) {
    actionButtons.push(h("button", { class: "btn danger", onclick: remove }, "Delete command"));
  }
  actionButtons.push(h("button", { class: "btn", onclick: closeSheet }, "Cancel"));

  openSheet([
    h("h2", {}, isEdit ? `Edit “${existing.name}”` : (prefill ? `Add “${prefill.name}”` : "Add command")),
    ...templateSection,
    h("div", { class: "field" }, h("label", { for: "cmd-name" }, "Command name"), nameInput),
    h("div", { class: "field" }, h("label", { for: "cmd-id" }, "ID (letters, digits, - or _)"), idInput),
    h("div", { class: "field" },
      h("label", { for: "cmd-argv" }, "Command & arguments"),
      argvInput,
      h("p", { class: "helper-text" }, "First argument is the executable; following arguments are passed as-is. The templates adapt to this laptop's OS.")),
    h("div", { class: "actions" }, ...actionButtons),
  ], { label: isEdit ? "Edit command" : "Add command" });
}

export function initApps() {
  render();
  load();
  bus.on("ready", () => { if (S.screen === "apps") { render(); load(); } });
  bus.on("config", () => { if (S.screen === "apps") { render(); load(); } });
  bus.on("devices_loaded", () => { if (S.screen === "apps") { render(); load(); } });
  bus.on("screen", (screen) => { if (screen === "apps") { render(); load(); } });
  bus.on("unpaired", () => {
    appsData = null; commandsData = null; discoveredApps = null; commandTemplates = null;
    loadError = ""; showHidden = false; render();
  });
}
