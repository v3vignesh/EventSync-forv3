import { api, h, animateCount, fmtTime, emptyState } from "./core.js";
import { connectLive, bindStatus } from "./live.js";
import { lineChart } from "./chart.js";

const $ = (s) => document.querySelector(s);
const status = bindStatus($("#conn"), $("#last-updated"));
const REASONS = { duplicate: "Duplicate check-in", expired: "Expired token", revoked: "Revoked token", invalid_token: "Unknown token",
  wrong_session: "Wrong session", capacity_full: "Capacity full", not_registered: "Not registered", token_used: "Token already used",
  session_inactive: "Session inactive", invalid_session: "Invalid session", bad_credentials: "Bad credentials" };

function hbar(label, value, max, cls = "") {
  return h("div", { class: "hbar" }, h("span", {}, label), h("div", { class: `bar ${cls}` }, h("i", { style: { "--w": max ? Math.min(value / max, 1) : 0 } })), h("strong", {}, value));
}
async function load() {
  const ev = $("#event-filter")?.value; const res = await api(`/api/analytics${ev ? `?event_id=${ev}` : ""}`);
  if (!res.ok) return; const d = res.data;
  for (const [k, dec] of [["registered_participants", 0], ["checked_in_participants", 0], ["total_checkins", 0], ["attendance_pct", 1]]) animateCount($(`[data-stat="${k}"]`), d.summary[k], dec);
  const s = $("#by-session");
  s.replaceChildren(...(d.sessions.length ? d.sessions.map((r) => h("div", {}, hbar(r.title, r.checked_in, r.capacity, r.state === "full" ? "full" : ""),
    h("div", { class: "muted", style: { "font-size": ".78rem", "margin-top": "-6px" } }, `${r.fill_pct}% of ${r.capacity} seats · ${r.registered} registered · ${r.attendance_pct}% showed up`))) : [emptyState("No sessions", "Create sessions to see analytics.")]));
  const v = $("#by-volunteer"), vmax = Math.max(1, ...d.by_volunteer.map((x) => x.count));
  v.replaceChildren(...(d.by_volunteer.length ? d.by_volunteer.map((x) => hbar(x.name, x.count, vmax)) : [emptyState("No check-ins yet", "Volunteer throughput shows here.")]));
  const f = $("#failures"), fmax = Math.max(1, ...d.failures.map((x) => x.count));
  f.replaceChildren(...(d.failures.length ? d.failures.map((x) => hbar(REASONS[x.reason] || x.reason, x.count, fmax)) : [emptyState("No refused attempts", "Rejected check-ins are tallied here.")]));
  lineChart($("#chart-hourly"), d.hourly, (t) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
  lineChart($("#chart-recent"), d.series, (t) => fmtTime(t, false));
  status.stamp(); requestAnimationFrame(() => document.querySelectorAll("[data-bar]").forEach((e) => e.style.setProperty("--w", e.dataset.bar)));
}
$("#event-filter")?.addEventListener("change", load);
connectLive({ onUpdate: load, onState: status.state });
load();
