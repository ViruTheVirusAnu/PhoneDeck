/* Shared ref-count for the session's real audio-level stream.
   Party mode and an Audio Spectrum deck widget can both be open on the same phone; the laptop
   should see one "levels on" when the first listener appears and one "levels off" when the last
   one goes away. This module only forwards the existing protocol message. */
import { S, bus } from "./core.js";
import { send } from "./conn.js";

const owners = new Set();

function request(on) {
  if (S.conn === "online") send({ type: "levels", on });
}

export function acquireLevels(owner) {
  if (owners.has(owner)) return;
  owners.add(owner);
  if (owners.size === 1) request(true);
}

export function releaseLevels(owner) {
  if (!owners.delete(owner)) return;
  if (!owners.size) request(false);
}

export function levelsActive() {
  return owners.size > 0;
}

/* A reconnect creates a new server session, which starts with levels off. Re-arm listeners. */
bus.on("conn", () => {
  if (S.conn === "online" && owners.size) request(true);
});
bus.on("unpaired", () => {
  owners.clear();
});
