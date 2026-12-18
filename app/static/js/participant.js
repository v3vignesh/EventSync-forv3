// Participant dashboard: registered sessions, live check-in status and short-lived tokens.
import { api, h, toast, confirmDialog, fmtTime, fmtDateTime, emptyState } from "./core.js";
import { connectLive, bindStatus } from "./live.js";

const $ = (s) => document.querySelector(s);
const status = bindStatus($("#conn"), $("#last-updated"));
let sessions = [], timers = new Map(), seenChecked = null;

function clearTimers() { timers.forEach((id) => clearInterval(id)); timers.clear(); }

function tokenBlock(s) {
  const t = s.token;
  const left = h("span", { class: "countdown" });
  const tick = () => {
    const sec = Math.max(0, Math.round((new Date(t.expires_at) - Date.now()) / 1000));
    left.textContent = sec > 0 ? `expires in ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}` : "expired";
    if (sec <= 0) { clearInterval(timers.get(s.session_id)); timers.delete(s.session_id); setTimeout(load, 400); }
  };
  tick(); timers.set(s.session_id, setInterval(tick, 1000));
  return h("div", { class: "stack" }, h("div", { class: "tokenbox", "aria-label": "Check-in token" }, t.value),
    h("div", { class: "row spread" }, left, h("button", { class: "btn sm danger", type: "button", onclick: () => revoke(t.id) }, "Revoke")),
    h("p", { class: "muted", style: { "font-size": ".82rem", margin: 0 } }, "Show this code to a volunteer. It works once and expires automatically."));
}

async function issue(sid, btn) {
  btn.classList.add("loading");
  const res = await api("/api/tokens", { method: "POST", body: { session_id: sid } });
  toast(res.data.message || "Could not issue token.", res.ok ? "success" : "error");
  await load();
}
async function revoke(id) {
  if (!(await confirmDialog("Revoke this check-in token? A volunteer will no longer be able to use it.", "Revoke token", true))) return;
  const res = await api(`/api/tokens/${id}/revoke`, { method: "POST" });
  toast(res.data.message, res.ok ? "success" : "error");
  await load();
}

function render() {
  clearTimers();
  const box = $("#my-sessions");
  if (!sessions.length) { box.replaceChildren(emptyState("No registrations yet", "Pick a workshop session below to get started.")); return; }
  box.replaceChildren(...sessions.map((s, i) => h("article", { class: "glass card session-card reveal", style: { "--i": i } },
    h("div", { class: "row spread" }, h("h3", {}, s.title),
      s.checked_in ? h("span", { class: "badge gold" }, "✓ Checked in") : h("span", { class: "badge" }, s.is_active ? "Not checked in" : "Session closed")),
    h("div", { class: "meta" }, `${s.event} · ${s.starts_at}${s.room ? " · " + s.room : ""}${s.speaker ? " · " + s.speaker : ""}`),
    s.checked_in ? h("p", { class: "muted" }, `Attendance confirmed at ${fmtDateTime(s.checked_in_at)}.`)
      : s.token ? tokenBlock(s)
      : h("div", { class: "row" },
          h("button", { class: "btn primary", type: "button", disabled: !s.is_active, onclick: (e) => issue(s.session_id, e.currentTarget) }, "Get check-in token"),
          h("form", { method: "post", action: `/me/cancel/${s.registration_id}`, "data-confirm": "Cancel your registration for this session?", "data-confirm-text": "Cancel registration", "data-danger": "" },
            h("input", { type: "hidden", name: "csrf_token", value: document.querySelector('meta[name="csrf-token"]').content }),
            h("button", { class: "btn sm ghost", type: "submit" }, "Cancel registration"))))));
}

async function load() {
  const res = await api("/api/me/status");
  if (!res.ok) return;
  const now = new Set(res.data.sessions.filter((s) => s.checked_in).map((s) => s.session_id));
  if (seenChecked) for (const id of now) if (!seenChecked.has(id)) toast("You're checked in — enjoy the workshop! 🎉", "success");
  seenChecked = now; sessions = res.data.sessions; render(); status.stamp(res.data.server_time);
}
connectLive({ onUpdate: load, onState: status.state });
load();
