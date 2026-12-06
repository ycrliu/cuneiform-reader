// Library page: a table of every text in data/library.json.

const grid = document.getElementById('library');

function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

// ---------------------------------------------------------------------------
// Search: every word typed must match some word of the title (or the section name).
// A word matches by prefix, by substring, or fuzzily: a Damerau-Levenshtein distance
// against the best prefix of the title word, so it tolerates typos while still typing.
// ---------------------------------------------------------------------------

function fold(str) {
  return str.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[ʾʿ’'`]/g, '').toLowerCase();
}

function words(str) {
  return fold(str).split(/[^a-z0-9]+/).filter(Boolean);
}

// Smallest edit distance (insert, delete, substitute, swap neighbours) between q and any prefix of w.
function prefixDistance(q, w) {
  const m = q.length, n = w.length;
  let prev2 = null;
  let prev = Array.from({ length: n + 1 }, (_, j) => j);
  let best = m;
  for (let i = 1; i <= m; i++) {
    const cur = [i];
    for (let j = 1; j <= n; j++) {
      const cost = q[i - 1] === w[j - 1] ? 0 : 1;
      let d = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
      if (prev2 && i > 1 && j > 1 && q[i - 1] === w[j - 2] && q[i - 2] === w[j - 1]) {
        d = Math.min(d, prev2[j - 2] + 1);
      }
      cur.push(d);
    }
    prev2 = prev;
    prev = cur;
  }
  for (let j = 0; j <= n; j++) best = Math.min(best, prev[j]);
  return best;
}

// 0 = no match; higher is better.
function wordScore(q, w) {
  if (w === q) return 100;
  if (w.startsWith(q)) return 80;
  if (q.length >= 2 && w.includes(q)) return 60;
  if (/^\d+$/.test(q)) return 0;                      // numbers (EA 286) must match exactly
  const allowed = q.length <= 2 ? 0 : q.length <= 5 ? 1 : 2;
  if (!allowed || w[0] !== q[0] && q.length <= 3) return 0;
  const d = prefixDistance(q, w);
  return d <= allowed ? 40 - 10 * d : 0;
}

function matchScore(queryWords, entry) {
  let total = 0;
  for (const q of queryWords) {
    let best = 0;
    for (const w of entry.title) best = Math.max(best, wordScore(q, w));
    for (const w of entry.extra) best = Math.max(best, wordScore(q, w) * 0.6);
    if (!best) return 0;
    total += best;
  }
  return total;
}

function setupSearch(input, rows, table) {
  const empty = document.getElementById('no-results');
  const apply = () => {
    const q = words(input.value);
    let shown = 0;
    let groupRow = null, groupShown = 0;
    const closeGroup = () => { if (groupRow) groupRow.hidden = !groupShown; };
    for (const r of rows) {
      if (r.group) { closeGroup(); groupRow = r.tr; groupShown = 0; continue; }
      if (!r.grouped && groupRow) { closeGroup(); groupRow = null; }
      const ok = !q.length || matchScore(q, r) > 0;
      r.tr.hidden = !ok;
      if (ok) { shown++; groupShown++; }
    }
    closeGroup();
    table.hidden = !shown;
    empty.hidden = !!shown;
  };
  input.addEventListener('input', apply);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { input.value = ''; apply(); }
    if (e.key === 'Enter') {
      const first = rows.find((r) => !r.group && !r.tr.hidden);
      if (first) location.href = first.href;
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === '/' && document.activeElement !== input) { e.preventDefault(); input.focus(); }
  });
  apply();
}

async function main() {
  let lib;
  try {
    const res = await fetch('data/library.json');
    if (!res.ok) throw new Error(res.status + ' ' + res.statusText);
    lib = await res.json();
  } catch (err) {
    grid.innerHTML = '';
    const e = h('p', 'error', 'Could not load data/library.json (' + err.message + '). '
      + 'Serve the folder over HTTP, e.g. scripts/serve.sh, rather than opening the file directly.');
    grid.appendChild(e);
    return;
  }
  grid.innerHTML = '';
  const table = h('table', 'lib');
  const head = h('tr');
  ['Text', 'Opening line', 'Language', 'Date', 'Lines'].forEach((t, i) => {
    const th = h('th', i === 4 ? 'num' : null, t);
    th.scope = 'col';
    head.appendChild(th);
  });
  table.appendChild(h('thead')).appendChild(head);
  const body = table.appendChild(h('tbody'));
  const rows = [];
  let group = null;
  for (const t of lib.texts) {
    if ((t.group || null) !== group) {
      group = t.group || null;
      if (group) {
        const gr = h('tr', 'group');
        const th = h('th', null, group);
        th.colSpan = 5;
        th.scope = 'colgroup';
        gr.appendChild(th);
        body.appendChild(gr);
        rows.push({ group: true, tr: gr });
      }
    }
    const href = 'read.html?text=' + encodeURIComponent(t.slug);
    const tr = h('tr', 'text');
    const title = h('td', 'lib-title');
    const a = h('a', null, t.title);
    a.href = href;
    title.appendChild(a);
    const inc = h('td', 'lib-cu');
    inc.appendChild(h('span', null, t.incipit || ''));
    if (t.incipit_translit) inc.title = t.incipit_translit;
    tr.append(title, inc, h('td', 'lib-meta', t.language || ''), h('td', 'lib-meta', t.period || ''),
      h('td', 'lib-meta num', t.lines != null ? String(t.lines) : ''));
    tr.addEventListener('click', (e) => { if (!e.target.closest('a')) location.href = href; });
    body.appendChild(tr);
    rows.push({ tr, href, grouped: !!t.group, title: words(t.title),
      extra: words([t.group, t.language, t.keywords].filter(Boolean).join(' ')) });
  }
  grid.appendChild(table);
  const none = h('p', 'no-results', 'No texts match.');
  none.id = 'no-results';
  none.hidden = true;
  grid.appendChild(none);
  const input = document.getElementById('search');
  if (input) setupSearch(input, rows, table);
}

main();
