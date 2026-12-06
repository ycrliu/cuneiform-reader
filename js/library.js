// Library page: a table of every text in data/library.json.

const grid = document.getElementById('library');

function h(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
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
  }
  grid.appendChild(table);
}

main();
