// Shared helpers: DOM builder, API client, toasts, confirm dialog, command menu, counters.
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
export const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content || "";

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k === "style" && typeof v === "object") for (const [p, val] of Object.entries(v)) el.style.setProperty(p, val);
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}

export async function api(url, { method = "GET", body } = {}) {
  const opts = { method, headers: { Accept: "application/json", "X-CSRFToken": csrfToken() }, credentials: "same-origin" };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  try {
    const res = await fetch(url, opts);
    let data = {};
    try { data = await res.json(); } catch { /* non-JSON */ }
    if (res.status === 401) { location.href = "/login"; }
    return { status: res.status, ok: res.ok, data };
  } catch {
    return { status: 0, ok: false, data: { ok: false, code: "network", message: "Network error — check your connection." } };
  }
}

export const fmtTime = (iso, withSec = true) => iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", ...(withSec ? { second: "2-digit" } : {}) }) : "—";
export const fmtDateTime = (iso) => iso ? new Date(iso).toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";

// ---------- toasts ----------
export function toast(message, type = "success", ms = 4600) {
  const box = document.getElementById("toasts");
  if (!box) return;
  const t = h("div", { class: `toast glass ${type}`, role: type === "error" ? "alert" : "status" },
    h("span", { "aria-hidden": "true" }, type === "success" ? "✓" : type === "error" ? "!" : "i"), h("span", {}, message));
  box.append(t);
  const close = () => { t.classList.add("out"); setTimeout(() => t.remove(), 360); };
  t.addEventListener("click", close);
  setTimeout(close, ms);
  while (box.children.length > 4) box.firstChild.remove();
}

// ---------- confirm dialog ----------
export function confirmDialog(message, confirmText = "Confirm", danger = false) {
  const dlg = document.getElementById("confirm-dialog");
  if (!dlg || !dlg.showModal) return Promise.resolve(window.confirm(message));
  dlg.querySelector("[data-msg]").textContent = message;
  const ok = dlg.querySelector("[data-ok]");
  ok.textContent = confirmText;
  ok.classList.toggle("danger", danger); ok.classList.toggle("primary", !danger);
  return new Promise((resolve) => {
    const done = (v) => { dlg.close(); cleanup(); resolve(v); };
    const onOk = () => done(true), onCancel = () => done(false);
    const onClose = () => { cleanup(); resolve(false); };
    const cleanup = () => { ok.removeEventListener("click", onOk); no.removeEventListener("click", onCancel); dlg.removeEventListener("cancel", onClose); };
    const no = dlg.querySelector("[data-cancel]");
    ok.addEventListener("click", onOk); no.addEventListener("click", onCancel); dlg.addEventListener("cancel", onClose, { once: true });
    dlg.showModal(); no.focus();
  });
}

// ---------- animated counters ----------
const counters = new WeakMap();
export function animateCount(el, to, decimals = 0) {
  if (!el) return;
  const from = counters.get(el) ?? 0;
  if (from === to && el.textContent !== "") return;
  counters.set(el, to);
  const fmt = (v) => decimals ? v.toFixed(decimals) : Math.round(v).toLocaleString();
  if (reduceMotion || from === to) { el.textContent = fmt(to); return; }
  const start = performance.now(), dur = 900;
  const tick = (now) => {
    const p = Math.min((now - start) / dur, 1), e = 1 - Math.pow(1 - p, 4);
    el.textContent = fmt(from + (to - from) * e);
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

// ---------- empty state ----------
export function emptyState(title, text) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 64 64"); svg.setAttribute("fill", "none");
  svg.innerHTML = '<circle cx="32" cy="32" r="26" stroke="#c9d3e1" stroke-opacity=".5" stroke-width="2" stroke-dasharray="4 5"/><path d="M21 33l8 8 15-17" stroke="#ffc94d" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>';
  return h("div", { class: "empty" }, svg, h("h3", {}, title), h("p", {}, text));
}

// ---------- init ----------
function localiseTimes(root = document) {
  root.querySelectorAll("time.ts").forEach((t) => {
    const d = new Date(t.getAttribute("datetime"));
    if (isNaN(d)) return;
    t.textContent = t.dataset.fmt === "time" ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
      : d.toLocaleString([], { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  });
}

function initCommandMenu() {
  const dlg = document.getElementById("cmd-dialog");
  if (!dlg || !dlg.showModal) return;
  const items = JSON.parse(document.getElementById("cmd-items")?.textContent || "[]");
  const input = dlg.querySelector("input"), list = dlg.querySelector("ul");
  let active = 0, shown = [];
  const render = () => {
    const q = input.value.trim().toLowerCase();
    shown = items.filter((i) => i.label.toLowerCase().includes(q));
    active = Math.min(active, Math.max(shown.length - 1, 0));
    list.replaceChildren(...shown.map((i, n) => h("li", {}, h("a", { href: i.href, class: n === active ? "active" : "" }, h("span", {}, i.label), h("small", {}, i.hint || "")))));
    if (!shown.length) list.append(h("li", { class: "muted", style: { padding: "12px 14px" } }, "No matching commands"));
  };
  const open = () => { input.value = ""; active = 0; render(); dlg.showModal(); input.focus(); };
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); dlg.open ? dlg.close() : open(); }
  });
  document.querySelectorAll("[data-open-cmd]").forEach((b) => b.addEventListener("click", open));
  input.addEventListener("input", () => { active = 0; render(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(active + 1, shown.length - 1); render(); }
    if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(active - 1, 0); render(); }
    if (e.key === "Enter" && shown[active]) { location.href = shown[active].href; }
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
}

function initParallax() {
  if (reduceMotion || !window.matchMedia("(pointer:fine)").matches) return;
  let raf = 0, x = 0, y = 0;
  window.addEventListener("pointermove", (e) => {
    x = e.clientX / innerWidth - .5; y = e.clientY / innerHeight - .5;
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; const s = document.documentElement.style; s.setProperty("--mx", x.toFixed(3)); s.setProperty("--my", y.toFixed(3)); });
  }, { passive: true });
}

function initForms() {
  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || form.dataset.confirmed === "1") return;
    const msg = form.dataset.confirm;
    if (msg) {
      e.preventDefault();
      const ok = await confirmDialog(msg, form.dataset.confirmText || "Confirm", form.dataset.danger !== undefined);
      if (ok) { form.dataset.confirmed = "1"; form.requestSubmit(e.submitter || undefined); }
      return;
    }
    const btn = e.submitter || form.querySelector("button[type=submit]");
    if (btn && !form.hasAttribute("data-live-form")) { btn.classList.add("loading"); setTimeout(() => btn.classList.remove("loading"), 8000); }
  });
  document.querySelectorAll("[data-autosubmit]").forEach((el) => el.addEventListener("change", () => el.form.requestSubmit()));
}

export function init() {
  localiseTimes();
  initCommandMenu(); initParallax(); initForms();
  document.querySelectorAll("#flash [data-msg]").forEach((n, i) => setTimeout(() => toast(n.dataset.msg, n.dataset.type), i * 160));
  document.querySelectorAll("[data-count]").forEach((el) => animateCount(el, Number(el.dataset.count), Number(el.dataset.decimals || 0)));
  document.querySelectorAll("[data-bar]").forEach((el) => requestAnimationFrame(() => el.style.setProperty("--w", el.dataset.bar)));
}
export { localiseTimes };
