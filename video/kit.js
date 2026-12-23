// The drawing kit: every picture is a pure function of time t (seconds into the scene).
const W = 1920, H = 1080;
const DARK = { bg: '#0b1613', bg2: '#12211c', card: '#1a2c26', line: '#2c443b', ink: '#eff3eb', soft: '#9ab0a6', go: '#46c594', wait: '#efbb55', stop: '#f0745f', on: '#0b1613' };
const LIGHT = { bg: '#f2f0e8', bg2: '#e8e5da', card: '#fffefa', line: '#d5d1c2', ink: '#14211b', soft: '#5d6a63', go: '#0c6a4c', wait: '#9a6400', stop: '#b23526', on: '#ffffff' };
let C = LIGHT, g, T = 0, D = 10, Q = {}, ICON = {};
const DISP = '"Bricolage Grotesque Variable","Bricolage Grotesque","Kohinoor Bangla",sans-serif', BODY = '"Inter Variable",Inter,"Kohinoor Bangla",sans-serif', MONO = '"IBM Plex Mono",Menlo,"Kohinoor Bangla",monospace';
const cl = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x)), mix = (a, b, k) => a + (b - a) * k;
const io = x => { x = cl(x); return x < .5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2; }, out = x => 1 - (1 - cl(x)) ** 4;
const back = x => { x = cl(x); return x === 0 ? 0 : 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2; };
const q = (n, d = 0) => (typeof n === 'number' ? n : (Q[n] ?? 999)) + d;
const pr = (n, len = .6, d = 0) => cl((T - q(n, d)) / len);           // linear progress from a moment
const o = (n, len, d) => out(pr(n, len, d)), b = (n, len = .55, d) => back(pr(n, len, d)), e = (n, len, d) => io(pr(n, len, d));
const win = (a, z, f = .35) => cl((T - q(a)) / f) * (1 - cl((T - q(z) + f) / f)); // visible between two moments
const rnd = i => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const rgba = (h, a) => { const [r, gg, bb] = hex(h); return `rgba(${r},${gg},${bb},${a})`; };
const blend = (a, z, k) => { const x = hex(a), y = hex(z); return '#' + x.map((v, i) => Math.round(mix(v, y[i], cl(k))).toString(16).padStart(2, '0')).join(''); };
const save = f => { g.save(); f(); g.restore(); };
const al = (a, f) => { if (a > .002) save(() => { g.globalAlpha *= cl(a); f(); }); };
const at = (x, y, s, f, r = 0) => { if (s > .001) save(() => { g.translate(x, y); if (r) g.rotate(r); g.scale(s, s); f(); }); };
const rr = (x, y, w, h, r) => { g.beginPath(); g.roundRect(x, y, w, h, r); };
const box = (x, y, w, h, r, fill, stroke, lw = 2) => { rr(x, y, w, h, r); if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.stroke(); } };
const lift = (f, y = 18, bl = 40, a = .2) => save(() => { g.shadowColor = `rgba(8,20,15,${C === DARK ? a * 2.2 : a})`; g.shadowBlur = bl; g.shadowOffsetY = y; f(); });
const card = (x, y, w, h, r = 22, fill = C.card, stroke = C.line) => { lift(() => box(x, y, w, h, r, fill)); box(x, y, w, h, r, null, stroke, 1.5); };
const font = (s, w = 600, f = DISP) => { g.font = `${w} ${s}px ${f}`; g.letterSpacing = f === DISP && s > 40 ? `${-s * .022}px` : '0px'; };
const tw = (s, size, w, f) => { font(size, w, f); return g.measureText(s).width; };
const txt = (s, x, y, size, col = C.ink, { w = 600, f = DISP, a = 'left', bl = 'middle' } = {}) => { font(size, w, f); g.fillStyle = col; g.textAlign = a; g.textBaseline = bl; g.fillText(s, x, y); };
const ctr = (s, x, y, size, col, k = {}) => txt(s, x, y, size, col, { a: 'center', ...k });
const wrap = (s, max, size, w, f) => { font(size, w, f); const L = []; let l = ''; for (const x of s.split(' ')) { const n = l ? l + ' ' + x : x; if (g.measureText(n).width > max && l) { L.push(l); l = x; } else l = n; } L.push(l); return L; };
// words rise out of a mask one after another
const rise = (s, x, y, size, t0, col = C.ink, { a = 'left', gap = .07, w = 680, f = DISP, len = .6 } = {}) => {
  const ws = s.split(' '), sp = tw(' ', size, w, f) + (f === DISP ? size * .03 : 0), full = ws.reduce((n, v) => n + tw(v, size, w, f), 0) + sp * (ws.length - 1);
  let cx = a === 'center' ? x - full / 2 : a === 'right' ? x - full : x;
  ws.forEach((v, i) => { const k = o(t0, len, i * gap), vw = tw(v, size, w, f); if (k > 0) save(() => { g.beginPath(); g.rect(cx - 12, y - size * .72, vw + 26, size * 1.4); g.clip(); g.globalAlpha *= cl(k * 2); txt(v, cx, y + (1 - k) * size * 1.05, size, typeof col === 'function' ? col(v, i) : col, { w, f }); }); cx += vw + sp; });
  return full;
};
const icon = (n, x, y, s, col = C.ink, { k = 1, lw = 1.7, fill } = {}) => { if (k <= 0) return; save(() => { g.translate(x - s / 2, y - s / 2); g.scale(s / 24, s / 24); g.lineCap = g.lineJoin = 'round'; g.lineWidth = lw; g.strokeStyle = col; for (const d of ICON[n] || []) { const p = new Path2D(d); if (fill) { g.fillStyle = fill; g.fill(p); } if (k < 1) g.setLineDash([k * 70, 90]); g.stroke(p); } }); };
const disc = (x, y, r, fill, stroke, lw = 2) => { g.beginPath(); g.arc(x, y, Math.max(0, r), 0, 7); if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.stroke(); } };
const badge = (n, x, y, r, bg, fg, k = 1) => at(x, y, k, () => { disc(0, 0, r, bg); icon(n, 0, 0, r * 1.08, fg); });
const seg = (pts, k, col, lw = 4, dash) => { // a polyline drawn up to share k of its length
  if (k <= 0) return; let L = 0; const s = []; for (let i = 1; i < pts.length; i++) { const l = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); s.push(l); L += l; }
  let left = L * cl(k); g.beginPath(); g.moveTo(...pts[0]); for (let i = 0; i < s.length && left > 0; i++) { const u = Math.min(1, left / s[i]); g.lineTo(mix(pts[i][0], pts[i + 1][0], u), mix(pts[i][1], pts[i + 1][1], u)); left -= s[i]; }
  save(() => { g.strokeStyle = col; g.lineWidth = lw; g.lineCap = g.lineJoin = 'round'; if (dash) { g.setLineDash(dash); g.lineDashOffset = -T * 40; } g.stroke(); });
};
const pill = (s, x, y, size, bg, fg, { ic, a = 'center', f = BODY, w = 620, k = 1, stroke } = {}) => { const pad = size * .75, iw = ic ? size * 1.45 : 0, ww = tw(s, size, w, f) + pad * 2 + iw, hh = size * 1.95; const L = a === 'center' ? x : a === 'left' ? x + ww / 2 : x - ww / 2; at(L, y, k, () => { box(-ww / 2, -hh / 2, ww, hh, hh / 2, bg, stroke, 2.5); if (ic) icon(ic, -ww / 2 + pad + size * .5, 0, size * 1.1, fg, { lw: 2 }); txt(s, -ww / 2 + pad + iw, size * .04, size, fg, { w, f }); }); return ww; };
// a speech bubble; k reveals its words one by one
const bubble = (s, x, y, size, max, { mine = true, k = 1, bg, fg, w = 520, f = BODY } = {}) => {
  const L = wrap(s, max, size, w, f), lh = size * 1.38, ww = Math.max(...L.map(l => tw(l, size, w, f))) + size * 1.7, hh = L.length * lh + size * 1.05, r = Math.min(size * 1.05, hh / 2);
  lift(() => { g.beginPath(); g.roundRect(x - ww / 2, y - hh / 2, ww, hh, mine ? [r, r, r * .25, r] : [r, r, r, r * .25]); g.fillStyle = bg || (mine ? '#0c6a4c' : C.card); g.fill(); }, 14, 34, .22);
  const n = s.split(' ').length; let i = 0; L.forEach((l, j) => { let cx = x - ww / 2 + size * .85; for (const v of l.split(' ')) { const u = out(cl(k * n - i)); al(u, () => txt(v, cx, y - hh / 2 + size * .55 + lh * (j + .5) + (1 - u) * size * .4, size, fg || (mine ? '#fff' : C.ink), { w, f })); cx += tw(v + ' ', size, w, f); i++; } }); return [ww, hh];
};
const note = (x, y, s, amt = '6,800', r = 0, col = C.go) => at(x, y, s, () => { lift(() => box(-105, -56, 210, 112, 12, blend(col, C === DARK ? '#0b1613' : '#ffffff', C === DARK ? .55 : .82))); box(-105, -56, 210, 112, 12, null, col, 3); box(-92, -43, 184, 86, 8, null, rgba(col, .45), 1.5); ctr(amt, 0, 3, 42, C.ink, { w: 720 }); if (amt.length < 6) { disc(-76, 0, 6, col); disc(76, 0, 6, col); } }, r);
// ground: flat colour, a soft pool of light, fine printed dots
const ground = (c = C, { x = .5, y = .45, dots = true } = {}) => { g.fillStyle = c.bg; g.fillRect(0, 0, W, H); const r = g.createRadialGradient(W * x, H * y, 60, W * x, H * y, 1150); r.addColorStop(0, rgba(c === DARK ? '#1d3a30' : '#fffdf6', .95)); r.addColorStop(1, rgba(c.bg, 0)); g.fillStyle = r; g.fillRect(0, 0, W, H); if (dots) { g.fillStyle = rgba(c.ink, c === DARK ? .055 : .07); const s = 40, d = (T * 3) % s; for (let i = -1; i < W / s + 1; i++) for (let j = -1; j < H / s + 1; j++) g.fillRect(i * s + d, j * s + d * .5, 2.4, 2.4); } };
// camera: keys [{at, x, y, z, dur}] look at (x,y) with zoom z; dur 0 is a cut. A slow creep keeps every frame alive.
const cam = (keys, f, creep = .006) => { let c = { ...keys[0] }; for (const k of keys.slice(1)) { const u = k.dur === 0 ? (T >= q(k.at) ? 1 : 0) : io(pr(k.at, k.dur || 1.1)); c = { x: mix(c.x, k.x, u), y: mix(c.y, k.y, u), z: Math.exp(mix(Math.log(c.z), Math.log(k.z), u)) }; } const z = c.z * (1 + creep * T); save(() => { g.translate(W / 2, H / 2); g.scale(z, z); g.translate(-c.x, -c.y); f(c); }); };
const wipe = (t0, col, dir = 1, len = .8) => { const k = io(pr(t0, len)); if (k > 0) { g.fillStyle = col; const w = (W + 300) * k; g.beginPath(); if (dir > 0) { g.moveTo(-10, -10); g.lineTo(w, -10); g.lineTo(w - 300, H + 10); g.lineTo(-10, H + 10); } else { g.moveTo(W + 10, -10); g.lineTo(W - w + 300, -10); g.lineTo(W - w, H + 10); g.lineTo(W + 10, H + 10); } g.fill(); } };
// isometric block, used for the infrastructure shots
const iso = (x, y, z = 0) => [(x - y) * .866, (x + y) * .5 - z];
const quad = (p, fill, st) => { g.beginPath(); p.forEach((v, i) => i ? g.lineTo(...v) : g.moveTo(...v)); g.closePath(); g.fillStyle = fill; g.fill(); if (st) { g.strokeStyle = st; g.lineWidth = 1.5; g.lineJoin = 'round'; g.stroke(); } };
const block = (x, y, z, w, d, h, col, st) => { const P = (a, c, v) => iso(x + a, y + c, z + v); quad([P(0, d, 0), P(w, d, 0), P(w, d, h), P(0, d, h)], blend(col, '#0b1613', .3), st); quad([P(w, 0, 0), P(w, d, 0), P(w, d, h), P(w, 0, h)], blend(col, '#0b1613', .16), st); quad([P(0, 0, h), P(w, 0, h), P(w, d, h), P(0, d, h)], col, st); return P(w / 2, d / 2, h); };
const onTop = (x, y, z, f) => { const p = iso(x, y, z); save(() => { g.transform(.866, .5, -.866, .5, p[0], p[1]); f(); }); };
