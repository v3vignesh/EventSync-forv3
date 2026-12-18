// Dependency-free SVG area/line chart (only transform/opacity animation).
const NS = "http://www.w3.org/2000/svg";
const el = (n, a = {}) => { const e = document.createElementNS(NS, n); for (const [k, v] of Object.entries(a)) e.setAttribute(k, v); return e; };

export function lineChart(svg, points, fmtLabel) {
  const W = 640, H = 220, pad = { l: 34, r: 14, t: 16, b: 28 };
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.replaceChildren();
  const defs = el("defs");
  defs.innerHTML = '<linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffb020" stop-opacity=".45"/><stop offset="1" stop-color="#ffb020" stop-opacity="0"/></linearGradient>';
  svg.append(defs);
  const max = Math.max(4, ...points.map((p) => p.v));
  const top = Math.ceil(max / 4) * 4;
  const x = (i) => pad.l + (i * (W - pad.l - pad.r)) / Math.max(points.length - 1, 1);
  const y = (v) => H - pad.b - (v / top) * (H - pad.t - pad.b);
  for (let g = 0; g <= 4; g++) {
    const val = (top / 4) * g, yy = y(val);
    svg.append(el("line", { class: "grid-line", x1: pad.l, x2: W - pad.r, y1: yy, y2: yy }));
    const t = el("text", { x: pad.l - 8, y: yy + 4, "text-anchor": "end" }); t.textContent = Math.round(val); svg.append(t);
  }
  if (!points.length) return;
  const d = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
  svg.append(el("path", { class: "area", d: `${d} L${x(points.length - 1)},${H - pad.b} L${x(0)},${H - pad.b} Z` }));
  svg.append(el("path", { class: "line", d }));
  points.forEach((p, i) => {
    const c = el("circle", { class: "pt", cx: x(i), cy: y(p.v), r: 4 });
    const t = el("title"); t.textContent = `${fmtLabel(p.t)} — ${p.v}`; c.append(t); svg.append(c);
    if (i % 2 === (points.length - 1) % 2) { const tx = el("text", { x: x(i), y: H - 8, "text-anchor": "middle" }); tx.textContent = fmtLabel(p.t); svg.append(tx); }
  });
}
