/* Backward-compatibility shim for home.js -> dashboard.js */
import { initDashboard } from "./dashboard.js";
export { initDashboard as initHome };
