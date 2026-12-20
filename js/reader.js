// Reader page: aligned cuneiform / translation grid with a sign inspector.

const params = new URLSearchParams(location.search);
const slug = params.get('text') || 'dumuzids-dream';

const $ = (sel) => document.querySelector(sel);
const grid = $('#text');
const inspector = $('#inspector');

const state = {
  data: null,
  chunkOfLine: new Map(),
  rowOfLine: new Map(),
  lineById: new Map(),
  pinned: null,       // pinned .sg element
  allSigns: [],       // document-order list of .sg elements (for keyboard navigation)
};

function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function signText(s) {
  if (s.u) return s.u;
  if (s.k === 'gap') return '…';
  if (s.k === 'x') return '';
  return s.v;
}

function readingLabel(s) {
  let v = s.v;
  if (s.k === 'x') v = 'x';
  if (s.det) v = '{' + v + '}';
  if (s.q) v += s.q;
  return v;
}

function signEl(s, lineId, wi, si) {
  const e = h('span', 'sg');
  e.dataset.line = lineId;
  e.dataset.w = wi;
  e.dataset.s = si;
  if (s.det) e.classList.add('det');
  if (s.dmg === 'r') e.classList.add('dmg-r');
  if (s.dmg === 'd') e.classList.add('dmg-d');
  if (s.k) e.classList.add('k-' + s.k);
  if (s.ins) e.classList.add('ins');
  if (s.extra) e.classList.add('extra');
  const rd = h('span', 'rd', readingLabel(s));
  const gl = h('span', 'gl', signText(s));
  if (!s.u && !s.k) gl.classList.add('nogl');
  e.append(rd, gl);
  return e;
}

function render(data) {
  data.chunks.forEach((c, ci) => c.lines.forEach((id) => state.chunkOfLine.set(id, ci)));
  data.lines.forEach((ln, i) => { state.rowOfLine.set(ln.id, i + 1); state.lineById.set(ln.id, ln); });

  const frag = document.createDocumentFragment();
  data.lines.forEach((ln, i) => {
    const row = i + 1;
    const ci = state.chunkOfLine.get(ln.id);

    const num = h('div', 'ln', ln.label);
    num.style.gridRow = row;
    num.dataset.line = ln.id;
    num.dataset.chunk = ci;
    num.id = 'L' + ln.id;
    num.title = 'Line ' + ln.label + ' (click to link here)';

    const cu = h('div', 'cu');
    cu.style.gridRow = row;
    cu.dataset.line = ln.id;
    cu.dataset.chunk = ci;
    if (ln.indent) cu.classList.add('indent');

    ln.words.forEach((w, wi) => {
      const ws = h('span', 'w');
      ws.dataset.w = wi;
      if (w.proper) ws.classList.add('proper');
      w.signs.forEach((s, si) => ws.appendChild(signEl(s, ln.id, wi, si)));
      cu.appendChild(ws);
      cu.appendChild(document.createTextNode(' '));
    });
    if (ln.variants || ln.notes) {
      const m = h('span', 'mark', ln.variants ? 'var.' : 'note');
      m.title = (ln.variants || []).map((v) => v.note + ' ' + v.t).concat(ln.notes || []).join('\n');
      cu.appendChild(m);
    }
    cu.appendChild(h('div', 'tl', ln.words.map((w) => w.t).join(' ')));

    frag.append(num, cu);
  });

  data.chunks.forEach((c, ci) => {
    const rows = c.lines.map((id) => state.rowOfLine.get(id)).filter((r) => r != null);
    const start = Math.min(...rows);
    const end = Math.max(...rows);
    const en = h('div', 'en');
    en.style.gridRow = start + ' / ' + (end + 1);
    en.dataset.chunk = ci;
    en.dataset.start = start;
    en.dataset.end = end;
    if (c.fallback) en.classList.add('fallback');
    const first = state.lineById.get(c.lines[0]).label;
    const last = state.lineById.get(c.lines[c.lines.length - 1]).label;
    en.appendChild(h('span', 'en-lines', c.lines.length > 1 ? first + '–' + last : first));
    en.appendChild(h('p', null, c.text));
    frag.appendChild(en);
  });

  grid.innerHTML = '';
  grid.appendChild(frag);
  state.allSigns = Array.from(grid.querySelectorAll('.sg'));
}

// ---------------------------------------------------------------------------
// Highlighting
// ---------------------------------------------------------------------------

function clearHighlights() {
  grid.querySelectorAll('.is-line, .in-chunk, .is-chunk, .sg.hover, .w.hover').forEach((e) => {
    e.classList.remove('is-line', 'in-chunk', 'is-chunk', 'hover');
  });
}

function highlightChunk(ci) {
  if (ci == null) return;
  grid.querySelectorAll('.en[data-chunk="' + ci + '"]').forEach((e) => e.classList.add('is-chunk'));
  grid.querySelectorAll('.ln[data-chunk="' + ci + '"], .cu[data-chunk="' + ci + '"]').forEach((e) => e.classList.add('in-chunk'));
}

function highlightLine(lineId) {
  grid.querySelectorAll('.ln[data-line="' + CSS.escape(lineId) + '"], .cu[data-line="' + CSS.escape(lineId) + '"]')
    .forEach((e) => e.classList.add('is-line'));
  highlightChunk(state.chunkOfLine.get(lineId));
}

function focusSign(sg) {
  clearHighlights();
  sg.classList.add('hover');
  const w = sg.closest('.w');
  if (w) w.classList.add('hover');
  highlightLine(sg.dataset.line);
  showSign(sg);
}

function focusLine(lineId) {
  clearHighlights();
  highlightLine(lineId);
  showLine(lineId);
}

function focusChunk(ci) {
  clearHighlights();
  highlightChunk(ci);
  showChunk(ci);
}

function restoreFocus() {
  if (state.pinned) focusSign(state.pinned);
  else { clearHighlights(); showIdle(); }
}

// ---------------------------------------------------------------------------
// Inspector
// ---------------------------------------------------------------------------

function kv(pairs) {
  const dl = h('dl', 'kv');
  for (const [k, v] of pairs) {
    if (v == null || v === '') continue;
    dl.appendChild(h('dt', null, k));
    const dd = h('dd');
    if (v instanceof Node) dd.appendChild(v); else dd.textContent = v;
    dl.appendChild(dd);
  }
  return dl;
}

function signFlags(s) {
  const flags = [];
  if (s.det) flags.push('determinative (unpronounced classifier)');
  if (s.dmg === 'r') flags.push(state.data.source.etcsl
    ? 'restored — broken on every manuscript, supplied by the editors'
    : 'broken away on the tablet, restored by the editors');
  if (s.dmg === 'd') flags.push('partly damaged on the tablet');
  if (s.ins) flags.push('omitted by the scribe, added by the editors');
  if (s.extra) flags.push('superfluous sign written by the scribe');
  if (s.q === '?') flags.push('reading uncertain');
  if (s.q === '!') flags.push('sign emended by the editors');
  if (s.k === 'x') flags.push('illegible sign');
  if (s.k === 'gap') flags.push('gap of unknown length');
  if (s.k === 'num') flags.push('numeral');
  if (s.grp) flags.push('part of the compound read ' + s.grp);
  return flags;
}

function wordSection(w) {
  const box = h('div');
  box.appendChild(h('h3', null, 'Word'));
  const wd = h('div', 'insp-word');
  wd.appendChild(h('span', 'lemma', w.t));
  box.appendChild(wd);
  if (w.norm) box.appendChild(h('div', 'insp-sub', w.norm));
  if (w.lemma || w.gloss) {
    const g = h('div', 'insp-gloss');
    g.appendChild(h('span', 'lemma', w.lemma));
    if (w.pos) g.appendChild(h('span', 'pos', ' (' + w.pos + ') '));
    g.appendChild(document.createTextNode((w.pos ? '' : ' ') + w.gloss));
    box.appendChild(g);
  }
  if (w.q) box.appendChild(h('p', 'insp-note', 'Translation of this word is uncertain (?).'));
  return box;
}

function lineSection(ln) {
  const box = h('div');
  box.appendChild(h('h3', null, 'Line ' + ln.label));
  const ci = state.chunkOfLine.get(ln.id);
  const chunk = state.data.chunks[ci];
  if (chunk) {
    const t = h('p', 'insp-line-text', chunk.text);
    box.appendChild(t);
    if (chunk.lines.length > 1) {
      const a = state.lineById.get(chunk.lines[0]).label;
      const b = state.lineById.get(chunk.lines[chunk.lines.length - 1]).label;
      box.appendChild(h('p', 'insp-note', 'Translation covers lines ' + a + '–' + b + '.'));
    }
  }
  if (ln.norm) box.appendChild(h('p', 'insp-sub', ln.norm));
  (ln.notes || []).forEach((n) => box.appendChild(h('p', 'insp-note', n)));
  (ln.variants || []).forEach((v) => {
    const d = h('div', 'insp-var');
    const label = v.note + (v.replaces ? ' (for “' + v.replaces + '”)' : '');
    d.appendChild(h('div', 'vnote', label));
    d.appendChild(h('span', 'cu-text', v.words.map((w) => w.signs.map(signText).join('')).join(' ')));
    d.appendChild(h('div', 'insp-sub', v.t));
    (v.notes || []).forEach((n) => d.appendChild(h('div', 'insp-note', n)));
    box.appendChild(d);
  });
  const src = state.data.source;
  const link = h('a', null, src.etcsl ? 'ETCSL line ' + ln.label + ' ↗' : 'Source edition ↗');
  link.href = src.etcsl
    ? src.transliteration + '&lineid=c' + src.etcsl.replace(/\./g, '') + '.' + ln.id
    : src.url;
  link.target = '_blank';
  link.rel = 'noopener';
  const p = h('p', 'insp-note');
  p.appendChild(link);
  box.appendChild(p);
  return box;
}

function showSign(sg) {
  const ln = state.lineById.get(sg.dataset.line);
  const w = ln.words[+sg.dataset.w];
  const s = w.signs[+sg.dataset.s];
  const info = s.n ? state.data.signs[s.n] : null;

  inspector.innerHTML = '';
  inspector.appendChild(h('h3', null, 'Sign'));
  const g = h('div', 'insp-glyph', signText(s) || '▯');
  if (s.det) g.classList.add('det');
  inspector.appendChild(g);
  inspector.appendChild(h('div', 'insp-reading', readingLabel(s)));

  const pairs = [];
  if (s.n) pairs.push(['Sign name', s.n]);
  if (info && info.uname) pairs.push(['Unicode', info.uname + (s.u ? ' (' + Array.from(s.u).map((c) => 'U+' + c.codePointAt(0).toString(16).toUpperCase()).join(' ') + ')' : '')]);
  if (!s.n && !s.k) pairs.push(['Sign name', 'not found in the sign list']);
  inspector.appendChild(kv(pairs));

  if (info && info.values && info.values.length > 1) {
    inspector.appendChild(h('h3', null, 'Other readings of this sign'));
    const chips = h('div', 'chips');
    info.values.filter((v) => v !== s.v && v !== s.v.replace(/ĝ/g, 'ŋ').replace(/ḫ/g, 'h')).slice(0, 12)
      .forEach((v) => chips.appendChild(h('span', 'chip', v)));
    inspector.appendChild(chips);
  }
  const flags = signFlags(s);
  if (flags.length) {
    const chips = h('div', 'chips');
    flags.forEach((f) => chips.appendChild(h('span', 'chip flag', f)));
    inspector.appendChild(chips);
  }

  inspector.appendChild(wordSection(w));
  inspector.appendChild(lineSection(ln));
  if (state.pinned === sg) {
    inspector.appendChild(keysHelp());
  }
}

function showLine(lineId) {
  const ln = state.lineById.get(lineId);
  inspector.innerHTML = '';
  inspector.appendChild(lineSection(ln));
  inspector.appendChild(h('p', 'insp-note', 'Hover a sign for its reading and meaning.'));
}

function showChunk(ci) {
  const chunk = state.data.chunks[ci];
  inspector.innerHTML = '';
  const a = state.lineById.get(chunk.lines[0]).label;
  const b = state.lineById.get(chunk.lines[chunk.lines.length - 1]).label;
  inspector.appendChild(h('h3', null, chunk.lines.length > 1 ? 'Lines ' + a + '–' + b : 'Line ' + a));
  inspector.appendChild(h('p', 'insp-line-text', chunk.text));
  const tl = h('p', 'insp-note');
  tl.textContent = chunk.lines.map((id) => state.lineById.get(id).words.map((w) => w.t).join(' ')).join(' / ');
  inspector.appendChild(tl);
}

function keysHelp() {
  const p = h('p', 'insp-note');
  p.innerHTML = 'Pinned. <span class="kbd">←</span> <span class="kbd">→</span> next sign, '
    + '<span class="kbd">↑</span> <span class="kbd">↓</span> next line, <span class="kbd">Esc</span> unpin.';
  return p;
}

function showIdle() {
  inspector.innerHTML = '';
}

function renderSources(d) {
  const f = $('#sources');
  f.innerHTML = '';
  const p1 = h('p');
  if (d.source.credit) {
    d.source.credit.forEach((c) => {
      if (typeof c === 'string') { p1.append(c); return; }
      const a = h('a', null, c.text);
      a.href = c.href; a.target = '_blank'; a.rel = 'noopener';
      p1.append(a);
    });
  } else {
  p1.append('Sumerian text and translation: ');
  const a1 = h('a', null, 'ETCSL c.' + d.source.etcsl);
  a1.href = d.source.transliteration; a1.target = '_blank'; a1.rel = 'noopener';
  const a2 = h('a', null, 't.' + d.source.etcsl);
  a2.href = d.source.translation; a2.target = '_blank'; a2.rel = 'noopener';
  p1.append(a1, ' and ', a2, ', The Electronic Text Corpus of Sumerian Literature, University of Oxford (© ETCSL project, non-commercial use). ');
  p1.append(d.source.alignment === 'per-line'
    ? 'The paragraph translation was divided line by line without changing its wording. '
    : 'The translation is shown by ETCSL paragraph. ');
  p1.append('The Sumerian is ETCSL\'s composite text, reconstructed from many Old Babylonian manuscripts.');
  }
  const p2 = h('p');
  p2.append('Sign readings and Unicode mapping: ');
  const a3 = h('a', null, 'ORACC Global Sign List');
  a3.href = 'https://oracc.museum.upenn.edu/osl/'; a3.target = '_blank'; a3.rel = 'noopener';
  p2.append(a3, ' (CC BY-SA). Glyphs: Noto Sans Cuneiform. ', d.stats.lines + ' lines, ' + d.stats.signs + ' signs, ' + d.stats.distinct_signs + ' distinct signs.');
  f.append(p1, p2);
}

// ---------------------------------------------------------------------------
// Interaction
// ---------------------------------------------------------------------------

function pin(sg) {
  if (state.pinned) state.pinned.classList.remove('pinned');
  state.pinned = sg;
  sg.classList.add('pinned');
  focusSign(sg);
}

function unpin() {
  if (!state.pinned) return;
  state.pinned.classList.remove('pinned');
  state.pinned = null;
  restoreFocus();
}

function moveSign(delta) {
  if (!state.pinned) return;
  const i = state.allSigns.indexOf(state.pinned);
  const j = Math.min(state.allSigns.length - 1, Math.max(0, i + delta));
  const next = state.allSigns[j];
  pin(next);
  next.scrollIntoView({ block: 'nearest' });
}

function moveLine(delta) {
  if (!state.pinned) return;
  const ids = state.data.lines.map((l) => l.id);
  const i = ids.indexOf(state.pinned.dataset.line);
  const j = Math.min(ids.length - 1, Math.max(0, i + delta));
  if (j === i) return;
  const first = grid.querySelector('.cu[data-line="' + CSS.escape(ids[j]) + '"] .sg');
  if (first) { pin(first); first.scrollIntoView({ block: 'nearest' }); }
}

function wire() {
  grid.addEventListener('mouseover', (e) => {
    const sg = e.target.closest('.sg');
    if (sg) { focusSign(sg); return; }
    const en = e.target.closest('.en');
    if (en) { focusChunk(+en.dataset.chunk); return; }
    const cell = e.target.closest('[data-line]');
    if (cell) { focusLine(cell.dataset.line); return; }
  });
  grid.addEventListener('mouseleave', restoreFocus);

  grid.addEventListener('click', (e) => {
    const sg = e.target.closest('.sg');
    if (sg) { if (state.pinned === sg) unpin(); else pin(sg); return; }
    const ln = e.target.closest('.ln');
    if (ln) { history.replaceState(null, '', '#L' + ln.dataset.line); return; }
    unpin();
  });

  document.addEventListener('keydown', (e) => {
    if (e.target && e.target.matches && e.target.matches('input, textarea')) return;
    if (e.key === 'Escape') { unpin(); return; }
    if (!state.pinned) return;
    if (e.key === 'ArrowRight') { e.preventDefault(); moveSign(1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); moveSign(-1); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); moveLine(1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); moveLine(-1); }
  });

  // Preferences
  const prefs = loadPrefs();
  const readings = $('#opt-readings');
  const translit = $('#opt-translit');
  const size = $('#opt-size');
  readings.checked = !!prefs.readings;
  translit.checked = !!prefs.translit;
  size.value = prefs.size || 24;
  applyPrefs();
  readings.addEventListener('change', applyPrefs);
  translit.addEventListener('change', applyPrefs);
  size.addEventListener('input', applyPrefs);

  function applyPrefs() {
    document.body.classList.toggle('readings', readings.checked);
    document.body.classList.toggle('translit', translit.checked);
    document.documentElement.style.setProperty('--cu-size', size.value + 'px');
    savePrefs({ readings: readings.checked, translit: translit.checked, size: +size.value });
  }

  // Narrow screens: English can't share grid rows with the cuneiform, so place each
  // chunk after its last line instead of spanning.
  const mq = window.matchMedia('(max-width: 980px)');
  const relayout = () => {
    document.body.classList.toggle('stacked', mq.matches);
    grid.querySelectorAll('.en').forEach((en) => {
      en.style.gridRow = mq.matches ? '' : en.dataset.start + ' / ' + (+en.dataset.end + 1);
    });
    if (mq.matches) stackRows(); else unstackRows();
  };
  mq.addEventListener('change', relayout);
  relayout();
}

// On narrow screens we rely on DOM order: move each .en right after the .cu of its last line.
function stackRows() {
  grid.querySelectorAll('.en').forEach((en) => {
    const lastRow = +en.dataset.end;
    const cu = grid.querySelector('.cu[style*="grid-row: ' + lastRow + ';"]') || grid.querySelectorAll('.cu')[lastRow - 1];
    if (cu && cu.nextSibling !== en) cu.after(en);
    en.style.gridRow = '';
  });
  grid.querySelectorAll('.ln, .cu').forEach((e) => { e.style.gridRow = ''; });
}

function unstackRows() {
  const ens = Array.from(grid.querySelectorAll('.en'));
  ens.forEach((en) => grid.appendChild(en));
  grid.querySelectorAll('.ln, .cu').forEach((e) => {
    e.style.gridRow = state.rowOfLine.get(e.dataset.line);
  });
}

function loadPrefs() {
  try { return JSON.parse(localStorage.getItem('cuneiform-reader-prefs') || '{}'); } catch (e) { return {}; }
}

function savePrefs(p) {
  try { localStorage.setItem('cuneiform-reader-prefs', JSON.stringify(p)); } catch (e) { /* ignore */ }
}

function scrollToHash() {
  const m = /^#L(.+)$/.exec(location.hash);
  if (!m) return;
  const id = decodeURIComponent(m[1]);
  const cells = grid.querySelectorAll('[data-line="' + CSS.escape(id) + '"]');
  if (!cells.length) return;
  cells[0].scrollIntoView({ block: 'center' });
  cells.forEach((c) => c.classList.add('flash'));
}

// ---------------------------------------------------------------------------
// Minimap: the whole text drawn to scale down the right edge. Each line is a row of
// dashes (one per word, paler where the tablet is broken); the shaded box is the part
// on screen. Click or drag to move through the text.
// ---------------------------------------------------------------------------

function setupMinimap(data) {
  const W = 76, LABEL_W = 30, PAD = 8;
  const nav = h('nav', 'minimap');
  nav.setAttribute('aria-hidden', 'true');
  const canvas = h('canvas');
  const view = h('div', 'mm-view');
  const tip = h('div', 'mm-tip');
  nav.append(canvas, view);
  document.body.append(nav, tip);
  const ctx = canvas.getContext('2d');
  const bar = $('.bar');
  const narrow = window.matchMedia('(max-width: 980px)');

  // per line: word lengths in signs, and whether each word is wholly broken away
  const shapes = data.lines.map((ln) => ln.words.map((w) => ({
    n: Math.max(1, w.signs.length),
    lost: w.signs.every((sg) => sg.dmg === 'r' || sg.k === 'gap' || sg.k === 'x'),
  })));
  const units = shapes.map((ws) => ws.reduce((a, w) => a + w.n + 0.7, -0.7));
  const sorted = units.slice().sort((a, b) => a - b);
  const maxUnits = Math.max(4, sorted[Math.floor(sorted.length * 0.95)] || 4);

  let H = 0, docH = 1, tops = [], heights = [], on = false;

  function measure() {
    const top = bar.offsetHeight;
    nav.style.top = top + 'px';
    H = window.innerHeight - top;
    docH = document.documentElement.scrollHeight;
    on = !narrow.matches && docH > window.innerHeight * 1.3;
    nav.hidden = !on;
    document.body.classList.toggle('has-minimap', on);
    if (!on) { tip.hidden = true; return; }
    docH = document.documentElement.scrollHeight;   // the class above can change the layout
    const y0 = window.scrollY;
    const cells = grid.querySelectorAll('.cu');
    tops = []; heights = [];
    cells.forEach((c) => { const r = c.getBoundingClientRect(); tops.push(r.top + y0); heights.push(r.height); });
    draw();
    place();
  }

  function draw() {
    const dpr = window.devicePixelRatio || 1;
    canvas.width = W * dpr; canvas.height = H * dpr;
    canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const k = H / docH;
    const x0 = LABEL_W + 6, room = W - x0 - PAD;
    const n = tops.length;
    const avg = n ? (tops[n - 1] + heights[n - 1] - tops[0]) * k / n : 0;
    const step = [1, 2, 5, 10, 20, 25, 50, 100, 200].find((st) => st * avg >= 34) || 500;
    ctx.font = '9px "Times New Roman", Times, serif';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (let i = 0; i < n; i++) {
      const rowH = heights[i] * k;
      const t = Math.max(1, Math.min(3, rowH * 0.45));
      const y = Math.round((tops[i] * k + rowH * 0.55 - t / 2) * dpr) / dpr;
      let x = x0;
      const scale = room / Math.max(maxUnits, units[i]);
      for (const w of shapes[i]) {
        ctx.fillStyle = w.lost ? '#e6e6e6' : '#c2c2c2';
        ctx.fillRect(x, y, Math.max(1, w.n * scale), t);
        x += (w.n + 0.7) * scale;
      }
      if ((i + 1) % step === 0) {
        ctx.fillStyle = '#a0a0a0';
        ctx.fillText(data.lines[i].label, LABEL_W, y + t / 2);
      }
    }
  }

  function place() {
    if (!on) return;
    const k = H / docH;
    const vh = Math.max(14, window.innerHeight * k);
    const max = Math.max(1, docH - window.innerHeight);
    view.style.height = vh + 'px';
    view.style.transform = 'translateY(' + (window.scrollY / max) * (H - vh) + 'px)';
  }

  // pointer y (inside the minimap) -> index of the line drawn there
  function lineAt(y) {
    const docY = y / H * docH;
    let lo = 0, hi = tops.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (tops[mid] <= docY) lo = mid; else hi = mid - 1;
    }
    return lo;
  }

  function showTip(y) {
    if (!tops.length) return;
    const ln = data.lines[lineAt(y)];
    const chunk = data.chunks[state.chunkOfLine.get(ln.id)];
    tip.textContent = '';
    tip.append(h('b', null, ln.label), document.createTextNode(chunk ? chunk.text : ''));
    tip.hidden = false;
    const top = bar.offsetHeight + y;
    tip.style.top = Math.max(bar.offsetHeight + 4, Math.min(window.innerHeight - 34, top - 14)) + 'px';
  }

  let grab = null;   // offset of the pointer inside the box while dragging
  function scrollToPointer(y) {
    const vh = view.offsetHeight;
    const max = Math.max(1, docH - window.innerHeight);
    const top = Math.max(0, Math.min(H - vh, y - grab));
    window.scrollTo({ top: top / Math.max(1, H - vh) * max, behavior: 'instant' });
  }
  const localY = (e) => e.clientY - nav.getBoundingClientRect().top;

  nav.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const y = localY(e);
    const boxTop = view.getBoundingClientRect().top - nav.getBoundingClientRect().top;
    const vh = view.offsetHeight;
    grab = y >= boxTop && y <= boxTop + vh ? y - boxTop : vh / 2;
    nav.setPointerCapture(e.pointerId);
    nav.classList.add('dragging');
    scrollToPointer(y);
  });
  nav.addEventListener('pointermove', (e) => {
    const y = Math.max(0, Math.min(H - 1, localY(e)));
    if (grab != null) scrollToPointer(y);
    showTip(y);
  });
  const release = () => { grab = null; nav.classList.remove('dragging'); };
  nav.addEventListener('pointerup', release);
  nav.addEventListener('pointercancel', release);
  nav.addEventListener('pointerleave', () => { if (grab == null) tip.hidden = true; });
  nav.addEventListener('pointerup', (e) => { if (!nav.matches(':hover')) tip.hidden = true; });
  nav.addEventListener('wheel', (e) => { window.scrollBy(0, e.deltaY); e.preventDefault(); }, { passive: false });

  let queued = false;
  const remeasure = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; measure(); });
  };
  window.addEventListener('scroll', place, { passive: true });
  window.addEventListener('resize', remeasure);
  new ResizeObserver(remeasure).observe(document.querySelector('.text-wrap'));
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(remeasure);
  tip.hidden = true;
  measure();
}

// ---------------------------------------------------------------------------

async function main() {
  let data;
  try {
    const res = await fetch('data/texts/' + encodeURIComponent(slug) + '.json');
    if (!res.ok) throw new Error(res.status + ' ' + res.statusText);
    data = await res.json();
  } catch (err) {
    grid.innerHTML = '';
    grid.appendChild(h('p', 'error', 'Could not load text “' + slug + '” (' + err.message + '). '
      + 'Serve the folder over HTTP (scripts/serve.sh) rather than opening the file directly.'));
    return;
  }
  state.data = data;
  document.title = data.title + ' · Texts';
  $('#title').textContent = data.title;
  $('#meta').textContent = (data.source.label || 'ETCSL ' + data.source.etcsl) + ' · ' + data.stats.lines + ' lines';
  render(data);
  renderSources(data);
  wire();
  showIdle();
  setupMinimap(data);
  if (location.hash) scrollToHash();
}

main();
