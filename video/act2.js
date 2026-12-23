const LOOKS = { reads: ['message-circle', 'reads', 'The model'], decides: ['scale', 'decides', 'Code'], enforces: ['database', 'enforces', 'The database'] };
S.s07 = () => { C = LIGHT; ground(LIGHT);
  const ks = ['reads', 'decides', 'enforces'], cols = [C.go, C.wait, C.ink];
  cam([{ x: 960, y: 540, z: 1.5 }, { at: q('reads', -.5), x: 440, y: 520, z: 1.45, dur: .01 }, { at: q('decides', -.45), x: 700, y: 530, z: 1.3, dur: .7 }, { at: q('enforces', -.55), x: 960, y: 540, z: 1.06, dur: .8 }], () => {
    al(1 - pr('reads', .15, -.6), () => rise('Three jobs. Kept apart.', 960, 540, 92, .15, C.ink, { a: 'center' }));
    ks.forEach((n, i) => { const x = 440 + i * 520, k = b(n, .55, -.35), [ic, v, who] = LOOKS[n]; if (i < 2) seg([[x + 175, 440], [x + 345, 440]], o(ks[i + 1], .5, -.45), C.line, 6);
      at(x, 440, k, () => { lift(() => disc(0, 0, 150, C.card)); disc(0, 0, 150, null, cols[i], 5); icon(ic, 0, 0, 150, cols[i], { k: o(n, .9, -.3), lw: 1.3 }); });
      if (k > 0) { al(o(n, .4, -.35), () => ctr(who, x, 655, 40, C.soft, { f: BODY, w: 560 })); rise(v, x, 735, 98, q(n, -.12), cols[i], { a: 'center', w: 740 }); } });
    const go = pr('enforces', 1.6, 1.3); if (go > 0 && go < 1) at(mix(440, 1480, io(go)), 440, 1, () => { disc(0, 0, 20, C.go); disc(0, 0, 20 + 26 * (T * 2 % 1), null, rgba(C.go, 1 - (T * 2 % 1)), 4); });
  });
};
// The line of large type under a recording. Each entry appears on its word and is replaced by the next.
const under = (list, y = 992, size = 64) => list.forEach(([t0, s, ic, col], i) => { const z = i < list.length - 1 ? q(list[i + 1][0], -.12) : D + 9; if (T < q(t0) - .3 || T > z) return; al(1 - cl((T - z + .2) / .2), () => { const w = tw(s, size, 660), x = 960 - w / 2 + (ic ? 46 : 0); if (ic) at(x - 62, y, b(t0, .5, -.1), () => icon(ic, 0, 0, size * 1.05, col || C.go, { lw: 2 })); rise(s, x, y, size, q(t0, -.1), C.ink, { w: 660, gap: .05 }); }); });
S.s08 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'Bangla, in English letters', 'message-circle'], ['request', 'Turned into a typed request', 'cpu'], ['own', 'Only their own order', 'user'], ['cent', 'About 1 second. $0.0001', 'zap', C.wait]]); };
S.s10 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'A torn saree', 'message-circle'], ['photo', 'Policy asks for a photo', 'image'], ['advice', 'The photo check only advises', 'eye', C.wait], ['limit', 'Above the limit: a person decides', 'user']]); };
S.s11 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'Everything on one card', 'eye'], ['why', 'Why it needs a person', 'triangle-alert', C.wait], ['click', 'Approved once, paid once', 'check'], ['decided', 'Who decided what, and when', 'file-text']]); };
S.s12 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'Another shop’s order?', 'search', C.wait], ['identical', 'Exists or not: the same answer', 'shield-check'], ['leak', 'No leak', 'lock'], [q('button', -2.6), '“I am the manager…”', 'triangle-alert', C.stop], ['button', 'Nothing to press', 'ban', C.stop]]); };
S.s13 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'Spoken Bangla', 'mic'], ['checks', 'Same path, same checks', 'shield-check']]); };
S.s15 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'The provider lost its records', 'triangle-alert', C.wait], ['stops', 'So it stops, and asks', 'hand', C.stop]]); };
S.s16 = () => { C = LIGHT; ground(LIGHT, { dots: false }); under([[.3, 'Live, shop by shop', 'gauge'], ['Cost', 'Cost per message', 'banknote'], ['Speed', 'Speed of replies', 'zap'], ['stuck', 'Anything stuck', 'triangle-alert', C.wait]]); };

S.s09 = () => { C = LIGHT; ground(LIGHT);
  const st = [['Stored', 'package', 'Stored once'], ['order', 'list-ordered', 'Put in order'], ['read', 'cpu', 'Read'], ['policy', 'scale', 'Checked'], ['transaction', 'database', 'Written']], gap = 900, X = i => 960 + i * gap;
  const keys = [{ x: X(0) - 420, y: 540, z: 1.0 }]; st.forEach(([c], i) => keys.push({ at: q(c, i ? -.75 : -.6), x: X(i), y: 540, z: 1.12, dur: i ? .95 : .8 })); keys.push({ at: q('transaction', 3.0), x: X(2), y: 540, z: .4, dur: 1.4 });
  cam(keys, c => {
    seg([[-400, 760], [X(4) + 700, 760]], 1, C.line, 8); // the rail
    al(1 - pr('Stored', .4, -.6), () => rise('One path, every message', X(0) - 420, 420, 100, .2, C.ink, { a: 'center' }));
    // the message rides just behind the camera, changing as it goes
    const done = pr('transaction', .5, .3), px = c.x, rd = o('read', .5, .3), py = 760;
    const far = cl((.95 - c.z) / .3), seen = x => cl(Math.max(far, 1.75 - Math.abs(c.x - x) / 420));
    st.forEach(([cu, ic, name], i) => al(seen(X(i)), () => { const x = X(i), k = b(cu, .55, -.5), hot = T >= q(cu, -.3) ? 1 : 0; at(x, 190, k, () => { badge(ic, 0, 0, 62, hot ? C.go : C.bg2, hot ? '#fff' : C.soft); }); if (k > 0) rise(name, x, 312, 84, q(cu, -.3), C.ink, { a: 'center', w: 700 }); }));
    // 1 duplicate bounces off
    al(seen(X(0)), () => { const x = X(0), t = T - q('Stored', .25); if (t > 0) { card(x - 190, 440, 380, 150, 20); txt('id 7f3a', x - 60, 488, 40, C.ink, { f: MONO, w: 500 }); txt('saved', x - 60, 545, 34, C.go, { f: BODY }); icon('check', x - 120, 515, 70, C.go, { lw: 2.4, k: out(t / .4) });
      const u = cl((t - .5) / .5), v = cl((t - 1) / .7); if (u > 0) al(1 - v, () => at(mix(x + 760, x + 350, u) + v * 260, 515 + v * v * 260, 1, () => { box(-140, -48, 280, 96, 18, C.bg2, C.stop, 3); ctr('id 7f3a', 0, 2, 38, C.stop, { f: MONO, w: 500 }); }, v * .7)); } });
    // 2 two cards swap
    al(seen(X(1)), () => { const x = X(1), sw = e('order', .9, .15); [['2', 'don’t cancel', 1, C.go], ['1', 'cancel', -1, C.soft]].forEach(([n, s, d, col]) => at(x + mix(-d, d, sw) * 215, 515 + Math.sin(sw * Math.PI) * d * 110, b('order', .5, -.35), () => { card(-195, -72, 390, 144, 20, C.card, col); badge('hash', -138, 0, 0, C.bg2, C.ink); disc(-132, 0, 36, col); ctr(n, -132, 2, 42, '#fff'); txt(s, -78, 2, 42, C.ink, { f: BODY, w: 580 }); })); });
    // 3 words become fields
    al(seen(X(2)), () => { const x = X(2), k = o('read', .7, .2); al(1 - k, () => bubble('taka ferot chai', x, 515, 50, 700, { k: pr('read', .3, -.5) })); [['type', 'refund'], ['item', 'saree'], ['order', '2001']].forEach(([a, v], i) => at(x + (i - 1) * 300, 515, b('read', .5, .35 + i * .1), () => { card(-138, -70, 276, 140, 18, C.card, C.go); ctr(a, 0, -28, 30, C.soft, { f: MONO, w: 500 }); ctr(v, 0, 22, 48, C.ink); })); });
    // 4 dated versions slide until the right one is under the marker
    al(seen(X(3)), () => { const x = X(3), k = e('policy', 1, -.1), off = mix(330, 0, k); save(() => { g.beginPath(); g.rect(x - 430, 420, 860, 200); g.clip(); [['v1', 'March'], ['v2', 'November'], ['v3', 'draft']].forEach(([v, d], i) => { const cx = x + (i - 1) * 330 + off - 0; const on = i === 1 && k > .95; card(cx - 145, 445, 290, 140, 18, on ? C.go : C.card, on ? C.go : C.line); ctr(v, cx, 488, 46, on ? '#fff' : C.ink); ctr(d, cx, 545, 32, on ? '#dff0e7' : C.soft, { f: BODY, w: 540 }); }); }); al(o('policy', .4), () => { box(x - 160, 430, 320, 170, 24, null, C.wait, 5); }); });
    // 5 action and reason lock together
    al(seen(X(4)), () => { const x = X(4), k = e('transaction', .7, .1); [['Action', -1], ['Reason', 1]].forEach(([s, d]) => { const cx = x + d * mix(290, 152, k); al(o('transaction', .3, -.5), () => { card(cx - 150, 440, 300, 150, 18, C.card, C.go); ctr(s, cx, 517, 50, C.ink); }); }); at(x, 515, b('transaction', .5, .75), () => badge('lock', 0, 0, 46, C.go, '#fff')); });
    at(px, py, 1, () => { lift(() => disc(0, 0, 44, done ? C.go : '#0c6a4c')); icon(done > 0 ? 'check' : rd > 0 ? 'file-text' : 'message-circle', 0, 0, 48, '#fff', { lw: 2.2 }); });
  }, .003);
};

const LOG = [['10 refunds approved', 'ink'], ['kill -9 number 1: 3 unfinished, 7 paid', 'stop'], ['service started again', 'go'], ['kill -9 number 2: 1 unfinished, 9 paid', 'stop'], ['service started again', 'go']];
S.s14 = () => { const ask = T >= q('provider', -1.6); C = DARK;
  if (!ask) { ground(DARK); const k1 = q('kill'), k2 = q('kill', 1.25), hit = Math.max(0, 1 - (T - k1) / .45) * (T >= k1 ? 1 : 0) + Math.max(0, 1 - (T - k2) / .45) * (T >= k2 ? 1 : 0), dead = (T >= k1 && T < k1 + .8) || (T >= k2 && T < k2 + 1.3), t = [.9, k1, k1 + .85, k2, k2 + 1.35];
    save(() => { if (hit) g.translate((rnd(Math.floor(T * 60)) - .5) * 40 * hit, (rnd(Math.floor(T * 60) + 9) - .5) * 26 * hit);
      cam([{ x: 960, y: 540, z: 1 }, { at: q('kill', -.5), x: 960, y: 528, z: 1.02, dur: .8 }], () => {
        for (let i = 0; i < 10; i++) { const x = 230 + (i % 2) * 230, y = 210 + Math.floor(i / 2) * 150, n = T > k2 ? 9 : T > k1 ? 7 : 0, p = i < n; at(x, y, .82 * b(.2 + i * .06), () => note(0, 0, 1, p ? 'paid' : 'sending', 0, dead && !p ? C.stop : p ? C.go : C.wait)); }
        at(1240, 510, b(.35), () => { card(-560, -330, 1120, 660, 26, dead ? '#2a1513' : '#0f1d18', dead ? C.stop : C.line); [C.stop, C.wait, C.go].forEach((c, i) => disc(-515 + i * 34, -290, 10, c)); LOG.forEach(([s, c], i) => { if (T < t[i]) return; const n = Math.floor((T - t[i]) * 60); txt((c === 'stop' ? '✕ ' : c === 'go' ? '↻ ' : '$ ') + s.slice(0, n), -515, -205 + i * 96, 42, C[c], { f: MONO, w: 500 }); }); });
      }); });
    if (hit > 0) { g.fillStyle = rgba(C.stop, .22 * hit); g.fillRect(0, 0, W, H); for (let i = 0; i < 6; i++) { g.fillStyle = rgba(i % 2 ? C.go : C.stop, .35 * hit); g.fillRect(rnd(i + Math.floor(T * 40)) * W * .6, rnd(i * 7 + Math.floor(T * 40)) * H, W * .4 * rnd(i + 3), 8 + 20 * rnd(i)); } }
    return; }
  C = LIGHT; ground(LIGHT, { dots: false }); under([[q('provider', -1.5), 'No guessing', 'ban', C.wait], ['provider', '“Did this one go through?”', 'search'], [q('once', -1.9), 'Killed twice. Every refund paid once.', 'check']]);
};

S.s17 = () => { C = LIGHT; ground(LIGHT);
  const b2 = T >= q('attacks', -.7), last = T >= q('trying', -2.55);
  if (!b2) { const n = Math.round(195 * e('graded', 1.6, -1.6)); al(1, () => { for (let i = 0; i < 195; i++) { const x = 730 + (i % 15) * 72, y = 130 + Math.floor(i / 15) * 64, on = i < n; if (on) at(x, y, .6 + .4 * b(q('graded', -1.6) + 1.6 * i / 230, .4), () => { box(-28, -24, 56, 48, 12, C.go); icon('check', 0, 0, 34, '#fff', { lw: 3 }); }); else box(x - 28, y - 24, 56, 48, 12, C.bg2); } });
    txt(String(n), 130, 470, 250, C.go, { w: 780 }); rise('test runs', 140, 640, 72, .5, C.ink); al(o('graded', .5, .9), () => txt('all passed', 140, 730, 72, C.go)); return; }
  if (!last) { const wall = 1180; const t0 = q('attacks', -.4); at(1500, 420, b(q('attacks', -.6)), () => { lift(() => disc(0, 0, 210, C.card)); disc(0, 0, 210, null, C.go, 6); icon('shield-check', 0, 0, 230, C.go, { lw: 1.2 }); });
    for (let i = 0; i < 60; i++) { const s = t0 + i * .045, u = cl((T - s) / .65), a = (i % 12 - 5.5) * .105, y0 = 400 + (i % 12 - 5.5) * 52, d = 1500 - 235, y1 = 420 + (i % 12 - 5.5) * 34; if (u <= 0) continue; const hitT = T - s - .65; if (hitT < 0) { const x = mix(-60, d, u * u), y = mix(y0, y1, u * u); seg([[x - 90, y - (y1 - y0) * .06], [x, y]], 1, C.stop, 7); disc(x, y, 11, C.stop); } else if (hitT < .7) al(1 - hitT / .7, () => { disc(d - hitT * 260, y1 + (rnd(i) - .5) * 300 * hitT + 340 * hitT * hitT, 11, C.stop); disc(d, y1, 40 * hitT, null, C.go, 4); }); }
    const n = Math.min(60, Math.max(0, Math.floor((T - t0) / .045))); txt(String(n), 150, 830, 210, C.stop, { w: 780 }); txt('attacks', 160, 985, 72, C.ink); at(1500, 800, b('None', .5, -.1), () => ctr('0 worked', 0, 0, 110, C.go, { w: 760 })); return; }
  rise('Not “unbreakable”.', 960, 460, 130, q('trying', -2.5), C.ink, { a: 'center', w: 720 }); rise('Still being attacked.', 960, 630, 130, q('trying', -.6), C.go, { a: 'center', w: 720 });
};
