// Organizer + volunteer live dashboard. All data comes from /api/stats (real DB rows).
import { api, h, animateCount, fmtTime, emptyState, toast } from "./core.js";
import { connectLive, bindStatus } from "./live.js";
import { lineChart } from "./chart.js";

const $ = (s) => document.querySelector(s);
const eventSel = $("#event-filter"), q = $("#q"), stateSel = $("#state-filter");
const status = bindStatus($("#conn"), $("#last-updated"));
const sig = {}; let data = null, busy = false, again = false, firstLoad = true, lastTotal = null;

const ACTION = { "checkin.create": "Check-in", "checkin.attempt": "Check-in attempt", "token.issue": "Token issued",
  "token.revoke": "Token revoked", "registration.create": "Registered", "registration.delete": "Registration cancelled",
  "event.create": "Event created", "event.update": "Event updated", "event.delete": "Event deleted",
  "session.create": "Session created", "session.update": "Session updated", "session.delete": "Session deleted",
  "auth.login": "Sign-in", "auth.logout": "Sign-out", "user.create": "Account created", "code.generate": "Code generated" };

function once(key, value, fn) { const s = JSON.stringify(value); if (sig[key] !== s) { sig[key] = s; fn(); } }

function renderSessions() {
  const box = $("#sessions"); if (!box || !data) return;
  const text = (q?.value || "").trim().toLowerCase(), state = stateSel?.value || "";
  const rows = data.sessions.filter((s) => (!state || s.state === state) &&
    (!text || `${s.title} ${s.event} ${s.speaker || ""} ${s.room || ""}`.toLowerCase().includes(text)));
  once("sessions", rows, () => {
    if (!rows.length) { box.replaceChildren(emptyState("No sessions match", "Adjust the search or filters, or create a workshop session.")); return; }
    box.replaceChildren(...rows.map((s, i) => h("article", { class: "glass session-card reveal", style: { "--i": i }, dataset: { id: s.id } },
      h("div", { class: "row spread" }, h("h3", {}, s.title),
        h("span", { class: `badge ${s.state === "full" ? "gold" : s.state === "filling" ? "ice" : ""}` }, s.state === "full" ? "Full" : s.state === "filling" ? "Filling fast" : "Open")),
      h("div", { class: "meta" }, `${s.event} · ${s.starts_at}${s.room ? " · " + s.room : ""}`),
      h("div", { class: `bar ${s.state === "full" ? "full" : ""}`, role: "progressbar", "aria-valuenow": s.checked_in, "aria-valuemax": s.capacity, "aria-label": `${s.title} attendance` },
        h("i", { style: { "--w": Math.min(s.fill_pct, 100) / 100 } })),
      h("div", { class: "nums" }, h("span", {}, `${s.checked_in} / ${s.capacity} seats`), h("span", {}, `${s.remaining} left`), h("span", {}, `${s.registered} registered`)),
      $("#checkin-links") ? h("a", { class: "btn sm primary", style: { "margin-top": "12px" }, href: `/checkin?session=${s.id}` }, "Open check-in") : null)));
  });
}

function renderRecent() {
  const box = $("#recent"); if (!box || !data) return;
  const text = (q?.value || "").trim().toLowerCase();
  const rows = data.recent.filter((r) => !text || `${r.participant} ${r.session} ${r.volunteer}`.toLowerCase().includes(text));
  once("recent", rows, () => {
    if (!rows.length) { box.replaceChildren(emptyState("No check-ins yet", "Attendance appears here the moment a volunteer confirms a token.")); return; }
    box.replaceChildren(h("ul", { class: "feed" }, rows.map((r) => h("li", {},
      h("div", {}, h("strong", {}, r.participant), h("div", { class: "muted", style: { "font-size": ".82rem" } }, `${r.session} · by ${r.volunteer}`)),
      h("span", { class: "muted mono" }, fmtTime(r.at))))));
  });
}

function renderTimeline() {
  const box = $("#timeline"); if (!box || !data) return;
  once("timeline", data.timeline, () => {
    if (!data.timeline.length) { box.replaceChildren(emptyState("Quiet so far", "Activity will stream in live.")); return; }
    box.replaceChildren(h("ul", { class: "timeline" }, data.timeline.slice(0, 10).map((t) => h("li", { class: t.result === "failure" ? "fail" : "" },
      h("div", { class: "t" }, ACTION[t.action] || t.action, t.result === "failure" ? " — refused" : ""),
      h("div", { class: "s" }, `${t.actor} · ${fmtTime(t.at)}${t.detail ? " · " + t.detail : ""}`)))));
  });
}

function render() {
  if (!data) return;
  const map = { registered_participants: 0, checked_in_participants: 0, remaining_capacity: 0, active_sessions: 0, attendance_pct: 1 };
  for (const [k, dec] of Object.entries(map)) animateCount($(`[data-stat="${k}"]`), data[k], dec);
  const sub = $("#capacity-sub"); if (sub) sub.textContent = `of ${data.total_capacity} seats in active sessions`;
  const ring = $("#pct-ring"); if (ring) ring.style.setProperty("--p", Math.min(data.attendance_pct, 100));
  renderSessions(); renderRecent(); renderTimeline();
  const chart = $("#chart");
  if (chart) once("series", data.series, () => lineChart(chart, data.series, (t) => fmtTime(t, false)));
  const empty = $("#chart-empty"); if (empty) empty.classList.toggle("hidden", data.series.some((p) => p.v > 0));
  status.stamp(data.server_time);
  if (!firstLoad && lastTotal !== null && data.total_checkins > lastTotal) toast(`New check-in recorded (${data.total_checkins} total)`, "info", 2600);
  lastTotal = data.total_checkins; firstLoad = false;
}

async function load() {
  if (busy) { again = true; return; }
  busy = true;
  const qs = eventSel?.value ? `?event_id=${encodeURIComponent(eventSel.value)}` : "";
  const res = await api(`/api/stats${qs}`);
  if (res.ok) { data = res.data; render(); } else if (res.status === 0) status.state("offline");
  busy = false;
  if (again) { again = false; load(); }
}

eventSel?.addEventListener("change", () => { Object.keys(sig).forEach((k) => delete sig[k]); load(); });
[q, stateSel].forEach((n) => n?.addEventListener("input", () => { renderSessions(); renderRecent(); }));
connectLive({ onUpdate: load, onState: status.state });
load();
