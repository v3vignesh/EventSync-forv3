// Real-time connection manager (Server-Sent Events) with stale / offline / reconnect handling.
import { fmtTime } from "./core.js";

const LABELS = { live: "Live", connecting: "Connecting…", stale: "Stale — no recent updates", offline: "Offline — reconnecting" };

export function connectLive({ onUpdate, onState, staleAfter = 25000, pollFallback = 5000 }) {
  let es = null, lastMsg = 0, state = "connecting", timer = 0, poll = 0, closed = false;
  const set = (s) => { if (s !== state) { state = s; onState?.(s); } };
  onState?.(state);

  const fresh = () => { lastMsg = Date.now(); set("live"); };
  const open = () => {
    if (closed) return;
    es?.close();
    es = new EventSource("/api/stream");
    es.addEventListener("open", () => { lastMsg = Date.now(); set("live"); });
    es.addEventListener("update", () => { fresh(); onUpdate?.(); });
    es.addEventListener("ping", fresh);
    es.addEventListener("error", () => {
      set(es.readyState === EventSource.CLOSED ? "offline" : "connecting");
      if (es.readyState === EventSource.CLOSED) setTimeout(open, 3000); // browser gave up: manual reconnect
      if (!navigator.onLine) set("offline");
    });
  };
  if ("EventSource" in window) {
    open();
    timer = setInterval(() => { if (state === "live" && Date.now() - lastMsg > staleAfter) set("stale"); }, 4000);
  } else {
    poll = setInterval(() => { onUpdate?.(); fresh(); }, pollFallback);
  }
  const goOnline = () => { open(); onUpdate?.(); };
  window.addEventListener("online", goOnline);
  window.addEventListener("offline", () => set("offline"));
  const close = () => { closed = true; es?.close(); clearInterval(timer); clearInterval(poll); window.removeEventListener("online", goOnline); };
  window.addEventListener("pagehide", close, { once: true });   // no leaked connections
  return { close, get state() { return state; } };
}

export function bindStatus(connEl, lastEl) {
  return {
    state(s) { if (connEl) { connEl.dataset.state = s; connEl.querySelector("[data-label]").textContent = LABELS[s]; } },
    stamp(iso) { if (lastEl) lastEl.textContent = fmtTime(iso || new Date().toISOString()); },
  };
}
