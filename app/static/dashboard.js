// Two small line charts, one per measure, sharing brand colours. No library.
const data = JSON.parse(document.getElementById("series").textContent);
const NS = "http://www.w3.org/2000/svg";
const el = (n, a, t) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (t) e.textContent = t; return e; };
const nice = v => { const p = 10 ** Math.floor(Math.log10(v)); return [1, 2, 5, 10].map(m => m * p).find(x => x >= v); };
for (const box of document.querySelectorAll("[data-chart]")) {
  const key = box.dataset.chart, scale = +box.dataset.scale, limit = +box.dataset.limit * scale, unit = box.dataset.unit;
  const times = [...new Set(data.rows.map(r => r.at))].sort();
  if (!times.length) { box.textContent = "No messages in this period."; continue; }
  const W = 480, H = 220, L = 52, R = 14, T = 14, B = 28;
  const top = nice(Math.max(limit * 1.1, ...data.rows.map(r => r[key] * scale)));
  const t0 = +new Date(times[0]), t1 = +new Date(times.at(-1));
  const x = t => t1 === t0 ? (L + W - R) / 2 : L + (W - L - R) * (new Date(t) - t0) / (t1 - t0);
  const y = v => T + (H - T - B) * (1 - v / top);
  const fmt = v => (+v.toPrecision(3)) + unit;
  const label = t => new Date(t).toLocaleString("en-GB", { timeZone: "Asia/Dhaka", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": box.parentElement.querySelector("figcaption").textContent + ". Figures are in the table above." });
  for (const f of [0, .5, 1]) { svg.append(el("line", { x1: L, x2: W - R, y1: y(top * f), y2: y(top * f), class: "grid" }), el("text", { x: L - 6, y: y(top * f) + 4, "text-anchor": "end" }, fmt(top * f))); }
  svg.append(el("line", { x1: L, x2: W - R, y1: y(limit), y2: y(limit), class: "limit" }), el("text", { x: W - R, y: y(limit) - 5, "text-anchor": "end" }, `Limit ${fmt(limit)}`));
  svg.append(el("text", { x: L, y: H - 8 }, label(times[0]))); if (t1 > t0) svg.append(el("text", { x: W - R, y: H - 8, "text-anchor": "end" }, label(times.at(-1))));
  data.brands.forEach((b, i) => {
    const pts = data.rows.filter(r => r.brand === b);
    if (pts.length > 1) svg.append(el("polyline", { points: pts.map(r => `${x(r.at)},${y(r[key] * scale)}`).join(" "), class: `line s${i + 1}`, pathLength: 1 }));
    if (pts.length) { const r = pts.at(-1); svg.append(el("circle", { cx: x(r.at), cy: y(r[key] * scale), r: 4.5, class: `end s${i + 1}` })); }
  });
  const cross = el("line", { y1: T, y2: H - B, class: "cross", visibility: "hidden" }), tip = document.createElement("div");
  tip.className = "tip"; tip.hidden = true; svg.append(cross); box.append(svg, tip);
  svg.addEventListener("pointermove", e => {
    const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) * W / r.width;
    const t = times.reduce((a, b) => Math.abs(x(b) - px) < Math.abs(x(a) - px) ? b : a);
    cross.setAttribute("x1", x(t)); cross.setAttribute("x2", x(t)); cross.setAttribute("visibility", "visible");
    tip.textContent = [label(t), ...data.rows.filter(q => q.at === t).map(q => `${data.names[q.brand]}: ${fmt(q[key] * scale)} (${q.n} messages)`)].join("\n");
    tip.hidden = false; tip.style.left = Math.min(x(t) / W * 100, 60) + "%";
  });
  svg.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
}
