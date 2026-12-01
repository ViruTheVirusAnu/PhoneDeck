/* Backward-compatibility shim for devices.js -> settings.js */
import { initSettings } from "./settings.js";
export { initSettings as initDevices };
