// Live check-in console for volunteers/organizers.
import { api, h, toast, fmtTime, emptyState } from "./core.js";
import { connectLive, bindStatus } from "./live.js";

const $ = (s) => document.querySelector(s);
const form = $("#checkin-form"), tokenIn = $("#token"), sessionSel = $("#session"), out = $("#result");
const status = bindStatus($("#conn"), $("#last-updated"));
let sessions = JSON.parse($("#session-data").textContent);

function seatInfo() {
  const s = sessions.find((x) => String(x.id) === sessionSel.value); const box = $("#seat-info");
  if (!s) { box.textContent = ""; return; }
  box.textContent = `${s.checked_in} / ${s.capacity} checked in · ${s.remaining} seats left · ${s.registered} registered`;
}
function show(kind, title, text) {
  out.className = `result glass ${kind}`;
  out.replaceChildren(h("div", {}, h("div", { class: "big" }, (kind === "ok" ? "✓ " : "✕ ") + title), h("p", { class: "muted" }, text)));
}
tokenIn.addEventListener("input", () => {
  let v = tokenIn.value.replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 8);
  tokenIn.value = v.length > 4 ? `${v.slice(0, 4)}-${v.slice(4)}` : v;
});

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = form.querySelector("button[type=submit]");
  if (btn.disabled) return;           // prevents duplicate submits from this browser
  btn.disabled = true; btn.classList.add("loading");
  const res = await api("/api/checkin", { method: "POST", body: { token: tokenIn.value, session_id: sessionSel.value } });
  const d = res.data || {};
  if (d.ok) { show("ok", "Checked in", `${d.participant} · ${d.session} (${d.attendance}/${d.capacity})`); toast(d.message, "success"); }
  else { show("bad", "Refused", d.message || "Check-in failed."); toast(d.message || "Check-in failed.", "error"); }
  tokenIn.value = ""; btn.disabled = false; btn.classList.remove("loading"); tokenIn.focus();
  refresh();
});
sessionSel.addEventListener("change", () => { seatInfo(); refresh(); });

async function refresh() {
  const res = await api("/api/stats");
  if (!res.ok) return;
  sessions = res.data.sessions; seatInfo(); status.stamp(res.data.server_time);
  const rec = res.data.recent.filter((r) => !sessionSel.value || sessions.find((s) => String(s.id) === sessionSel.value)?.title === r.session);
  const box = $("#recent");
  box.replaceChildren(rec.length ? h("ul", { class: "feed" }, rec.map((r) => h("li", {}, h("div", {}, h("strong", {}, r.participant), h("div", { class: "muted" }, r.session)), h("span", { class: "muted mono" }, fmtTime(r.at)))))
    : emptyState("Nothing yet", "Confirmed check-ins will appear here."));
}

// participant lookup
let t = 0;
$("#lookup")?.addEventListener("input", (e) => {
  clearTimeout(t); const v = e.target.value.trim(); const box = $("#lookup-results");
  if (v.length < 2) { box.replaceChildren(); return; }
  t = setTimeout(async () => {
    const res = await api(`/api/participants/search?q=${encodeURIComponent(v)}`);
    const rows = res.data.results || [];
    box.replaceChildren(rows.length ? h("ul", { class: "feed" }, rows.map((p) => h("li", {},
      h("div", {}, h("strong", {}, p.name), h("div", { class: "muted", style: { "font-size": ".82rem" } }, `${p.email} · ${p.codes.join(", ") || "no code yet"}`)),
      h("div", { class: "row" }, p.sessions.map((s) => h("span", { class: `badge ${s.checked_in ? "gold" : ""}` }, `${s.title}${s.checked_in ? " ✓" : ""}`))))))
      : h("p", { class: "muted" }, "No participant found."));
  }, 250);
});

connectLive({ onUpdate: refresh, onState: status.state });
seatInfo(); refresh(); tokenIn.focus();
