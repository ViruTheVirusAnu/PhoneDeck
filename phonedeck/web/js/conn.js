/* The connection to the laptop: WebSocket, heartbeat, reconnection, requests with acknowledgements, pairing. */
import { S, bus, toast } from "./core.js";

const TOKEN_KEY = "phonedeck.token";   // browser fallback; the Android shell uses the native store
/* The Android shell exposes a Keystore-backed store. A normal browser has no bridge and keeps localStorage. */
const NATIVE = (() => { try { return window.PhoneDeckNative || null; } catch { return null; } })();
/* Presentation-only toolbar summary for the Android shell; older shells do not expose it. */
function syncNativeConnection(state = S.conn, host = S.host) {
  if (!NATIVE || typeof NATIVE.setConnection !== "function") return;
  try { NATIVE.setConnection(state, host || ""); } catch { /* older shell: the web UI still works */ }
}
export const token = () => {
  try {
    if (NATIVE) {
      const stored = NATIVE.getToken();
      if (stored) return stored;
      // One-time migration from an earlier WebView build that used localStorage.
      const legacy = localStorage.getItem(TOKEN_KEY);
      if (legacy) { NATIVE.setToken(legacy); localStorage.removeItem(TOKEN_KEY); return legacy; }
      return null;
    }
    return localStorage.getItem(TOKEN_KEY);
  } catch { return null; }
};
const setToken = (t) => {
  try {
    if (NATIVE) { if (t) NATIVE.setToken(t); else NATIVE.clearToken(); }
    else if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch { /* ignore */ }
};

let ws = null, timer = null, connectTimer = null, hb = null, retry = 0, seq = 0, lastRx = 0;
let hbInterval = 10000, hbTimeout = 25000;
const CONNECT_TIMEOUT = 8000;
const pending = new Map();

function setConn(state, message = "") {
  S.conn = state;
  S.connMsg = message;
  syncNativeConnection(state);
  bus.emit("conn");
}
function stopHeartbeat() { clearInterval(hb); hb = null; }
function stopConnectTimer() { clearTimeout(connectTimer); connectTimer = null; }
function failPending(reason) {
  for (const p of pending.values()) { clearTimeout(p.timer); p.reject(new Error(reason)); }
  pending.clear();
}

/** Forget this phone's token and go back to the pairing screen. */
export function forgetLocally(message) {
  setToken(null);
  clearTimeout(timer);
  stopConnectTimer();
  stopHeartbeat();
  failPending("This phone is no longer paired");
  if (ws) { ws.onmessage = ws.onclose = null; try { ws.close(); } catch { /* already closed */ } ws = null; }
  Object.assign(S, { cfg: null, you: null, devices: null, canManage: false, canThermal: false, meId: null,
                     np: null, vol: null, sys: null, active: null, host: "", version: "", protocol: 0,
                     connMsg: "", retryAt: 0, lastSync: 0, levels: null });
  S.conn = "connecting";
  retry = 0;
  syncNativeConnection("connecting", "");
  bus.emit("unpaired", message);
}

/** The connection is gone (closed, or silent for too long): clean up and try again shortly. */
function lost(socket, code, why) {
  if (socket !== ws) return;                         // an old socket reporting late
  socket.onmessage = socket.onclose = null;
  try { socket.close(); } catch { /* already closed */ }
  stopConnectTimer();
  stopHeartbeat();
  failPending("Connection to the laptop was lost");
  if (code === 4001 && token()) { forgetLocally("This phone was unpaired from the laptop"); return; }
  const message = !socket._opened
    ? "Can't reach your laptop. Check that it is on, on the same Wi-Fi, and PhoneDeck is running."
    : why === "silent" ? "The laptop stopped responding." : "Connection lost.";
  const delay = Math.min(5000, 700 * ++retry);
  S.retryAt = Date.now() + delay;
  setConn("offline", message);
  if (token()) timer = setTimeout(connect, delay);
}

/** Ping regularly. If nothing at all comes back for hbTimeout the link is dead, even if the browser says "open". */
function startHeartbeat() {
  stopHeartbeat();
  hb = setInterval(() => {
    if (Date.now() - lastRx > hbTimeout) { lost(ws, undefined, "silent"); return; }
    if (ws && ws.readyState === 1) ws.send(JSON.stringify({ type: "ping", rid: ++seq }));
  }, hbInterval);
}

export function connect() {
  clearTimeout(timer);
  stopConnectTimer();
  if (ws) { ws.onmessage = ws.onclose = null; try { ws.close(); } catch { /* ignore */ } }   // never two sockets at once
  stopHeartbeat();
  setConn("connecting", retry ? S.connMsg : "");
  const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws = socket;
  lastRx = Date.now();
  // A mobile network can leave a socket stuck in CONNECTING forever. Never wait indefinitely.
  connectTimer = setTimeout(() => {
    if (socket === ws && socket.readyState !== WebSocket.OPEN) lost(socket, undefined, "timeout");
  }, CONNECT_TIMEOUT);
  socket.onopen = () => {
    stopConnectTimer();
    socket._opened = true;
    socket.send(JSON.stringify({ type: "auth", token: token() }));
  };
  socket.onmessage = (e) => {
    let msg;
    try { msg = JSON.parse(e.data); } catch { return; }   // do not mark a bad frame as a healthy heartbeat
    lastRx = Date.now();
    S.lastSync = lastRx;
    onMessage(msg);
  };
  socket.onclose = (e) => lost(socket, e.code);
}
export function retryNow() { retry = 0; connect(); }
/** For "the phone woke up" and "the network came back": reconnect only if there is not already a live attempt. */
export function ensureConnected() {
  if (!token()) return;
  if (ws && ws.readyState <= 1) { if (Date.now() - lastRx > hbTimeout) lost(ws, undefined, "silent"); return; }
  connect();
}

/** Fire and forget (used for the volume slider, which sends many updates). */
export function send(msg) {
  if (ws && ws.readyState === 1) { ws.send(JSON.stringify(msg)); return true; }
  return false;
}
/** Send and wait for the laptop's acknowledgement. Rejects with a readable message on any failure. */
export function request(msg, timeoutMs = 4000) {
  return new Promise((resolve, reject) => {
    if (!ws || ws.readyState !== 1 || S.conn !== "online") return reject(new Error("Not connected to your laptop"));
    const rid = ++seq;
    const t = setTimeout(() => { pending.delete(rid); reject(new Error("No response from the laptop")); }, timeoutMs);
    pending.set(rid, { resolve, reject, timer: t });
    ws.send(JSON.stringify({ ...msg, rid }));
  });
}
function flash(el, cls, ms) {
  if (!el) return;
  el.classList.remove("pending", "ok", "err");
  el.removeAttribute("aria-busy");
  el.classList.add(cls);
  setTimeout(() => el.classList.remove(cls), ms);
}
/** request() with visible feedback on `el`: working, then confirmed or failed. "Confirmed" only ever follows a real ack. */
export async function perform(msg, el) {
  if (S.conn !== "online") { toast("Not connected to your laptop", "error"); return false; }
  if (el) { el.classList.remove("ok", "err"); el.classList.add("pending"); el.setAttribute("aria-busy", "true"); }
  try {
    await request(msg);
    flash(el, "ok", 900);
    return true;
  } catch (e) {
    flash(el, "err", 1400);
    toast(e.message, "error");
    return false;
  }
}
function settle(m) {
  const p = pending.get(m.rid);
  if (!p) return;
  clearTimeout(p.timer);
  pending.delete(m.rid);
  if (m.ok) p.resolve(m);
  else p.reject(Object.assign(new Error((m.error && m.error.message) || "The laptop could not do that"), { code: m.error && m.error.code }));
}

function onMessage(m) {
  if (m.type === "ready") {
    retry = 0;
    S.cfg = m.config;
    S.active = null;                                  // the hub sends a fresh value right after ready
    S.toggles = {};
    S.host = m.host || "";
    S.version = m.version || "";
    S.protocol = m.protocol || 0;
    S.you = m.you || null;
    S.meId = S.you ? S.you.id : null;
    S.canManage = Boolean(S.you && S.you.caps.includes("manage"));
    S.canThermal = Boolean(S.you && S.you.caps.includes("thermal"));
    if (m.heartbeat) {
      const interval = Number(m.heartbeat.interval) * 1000;
      const timeout = Number(m.heartbeat.timeout) * 1000;
      if (Number.isFinite(interval) && interval >= 1000) hbInterval = interval;
      if (Number.isFinite(timeout) && timeout >= 3000) hbTimeout = timeout;
    }
    startHeartbeat();
    setConn("online");
    bus.emit("ready");
  } else if (m.type === "state") {                   // partial updates: only the topics that changed are present
    if ("now_playing" in m) S.np = m.now_playing;
    if ("volume" in m) S.vol = m.volume;
    if ("system_stats" in m) S.sys = m.system_stats;
    if ("active_window" in m) S.active = m.active_window;
    if ("toggles" in m) S.toggles = m.toggles || {};
    bus.emit("state");
  } else if (m.type === "config") { S.cfg = m.config; bus.emit("config"); }          // another phone edited the deck
  else if (m.type === "levels") { S.levels = m; bus.emit("levels", m); }               // Party mode audio bands
  else if (m.type === "devices_changed") { bus.emit("devices_changed"); refreshIdentity(); }
  else if (m.type === "ack") settle(m);
  else if (m.type === "error") toast(m.message, "error");
  else if (m.type === "revoked") { if (token()) forgetLocally("This phone was unpaired from the laptop"); }
  else if (m.type === "auth_failed") forgetLocally("This phone is no longer paired");
}

/* Capabilities can change while the socket stays open (for example `phonedeck allow <id> manage`).
   Re-read our own device so screens update without reconnecting. */
let refreshingIdentity = false, identityDirty = false;
async function refreshIdentity() {
  if (S.conn !== "online") return;
  if (refreshingIdentity) { identityDirty = true; return; }
  refreshingIdentity = true;
  try {
    do {
      identityDirty = false;
      const data = await api("GET", "/api/devices");
      if (data && typeof data.you === "string") S.meId = data.you;
      const self = Array.isArray(data.devices) ? data.devices.find((d) => d.id === S.meId) : null;
      if (self) S.you = { ...(S.you || {}), ...self };
      if (typeof data.can_manage === "boolean") S.canManage = data.can_manage;
      S.canThermal = Boolean(S.you && Array.isArray(S.you.caps) && S.you.caps.includes("thermal"));
      if (Array.isArray(data.devices)) S.devices = data.devices;
      bus.emit("devices_loaded");
    } while (identityDirty);
  } catch {
    // The next devices_changed / reconnect will try again.
  } finally {
    refreshingIdentity = false;
  }
}

/* ---------- REST ---------- */
export async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { "Content-Type": "application/json", Authorization: "Bearer " + token() },
                                body: body ? JSON.stringify(body) : undefined });
  if (r.status === 401) { forgetLocally("This phone is no longer paired"); throw new Error("This phone is no longer paired"); }
  let data = {};
  try { data = await r.json(); } catch { /* empty body */ }
  if (!r.ok) throw Object.assign(new Error(data.error || data.detail || "Request failed"), { status: r.status, data });
  return data;
}

/* ---------- pairing ---------- */
function deviceName() {
  const ua = navigator.userAgent;
  const browser = /SamsungBrowser/.test(ua) ? "Samsung Internet" : /Firefox/.test(ua) ? "Firefox" : /Edg/.test(ua) ? "Edge" : /Chrome/.test(ua) ? "Chrome" : "Browser";
  const os = /Android/.test(ua) ? "Android phone" : /iPhone|iPad/.test(ua) ? "iPhone" : /Linux/.test(ua) ? "Linux device" : "Phone";
  return `${os} (${browser})`;
}
/** Returns null on success, or a message to show. */
export async function doPair(code) {
  try {
    const r = await fetch("/api/pair", { method: "POST", headers: { "Content-Type": "application/json" },
                                         body: JSON.stringify({ code, name: deviceName() }) });
    const data = await r.json();
    if (!r.ok) return data.error || "Pairing failed";
    setToken(data.token);
    return null;
  } catch {
    return "Could not reach the laptop. Check that you are on the same Wi-Fi.";
  }
}
/** Unpair this phone: ask the laptop to revoke the token first, then forget it here. */
export async function unpairThisPhone() {
  let told = true;
  try {
    const r = await fetch("/api/devices/me", { method: "DELETE", headers: { Authorization: "Bearer " + token() } });
    told = r.ok || r.status === 401;                 // 401 means the laptop had already revoked it
  } catch { told = false; }
  forgetLocally();
  if (!told) toast("Unpaired on this phone, but the laptop could not be reached. On the laptop run: phonedeck devices", "error");
}
