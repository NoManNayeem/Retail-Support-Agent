// Keeps #live current without a reload, counts numbers up, and stops double submits.
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const live = document.getElementById("live");
if (live) {
  const strip = h => h.replace(/name="token" value="[^"]*"/g, "");
  let last = strip(live.innerHTML);
  setInterval(async () => {
    const typing = live.contains(document.activeElement) && document.activeElement.matches("input,textarea");
    if (document.hidden || typing || live.querySelector("details[open]") || live.querySelector("[data-busy]")) return;
    try {
      const r = await fetch(location.pathname + location.search, { headers: { accept: "text/html" } });
      if (!r.ok || r.redirected) return;
      const next = new DOMParser().parseFromString(await r.text(), "text/html").getElementById("live");
      if (!next || strip(next.innerHTML) === last) return;
      last = strip(next.innerHTML);
      const swap = () => live.replaceChildren(...next.childNodes);
      document.startViewTransition && !calm ? document.startViewTransition(swap) : swap();
    } catch { /* next tick */ }
  }, +live.dataset.every);
}
document.addEventListener("submit", e => {
  if (e.target.id === "f" || e.defaultPrevented) return;
  e.target.dataset.busy = "1";
  setTimeout(() => e.target.querySelectorAll("button").forEach(b => { b.disabled = true; }));
});
addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
if (!calm) for (const el of document.querySelectorAll("[data-count]")) {
  const to = +el.dataset.count, d = +(el.dataset.digits || 0), unit = el.dataset.unit || "", t0 = performance.now();
  const fmt = v => v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) + unit;
  const step = t => { const p = Math.min((t - t0) / 900, 1); el.textContent = fmt(to * (1 - (1 - p) ** 4)); if (p < 1) requestAnimationFrame(step); };
  requestAnimationFrame(step);
}
