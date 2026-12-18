import { init } from "./core.js";

init();
const pages = {
  dashboard: () => import("./dashboard.js"),
  checkin: () => import("./checkin.js"),
  participant: () => import("./participant.js"),
  analytics: () => import("./analytics.js"),
};
const loader = pages[document.body.dataset.page];
if (loader) loader().catch((err) => console.error("Failed to load page module", err));
