'use strict';
/* The original files behind a case: a tab of the case. #/case/CASE/files, #/case/CASE/files/FILE */
async function filesTab(c, body, open) {
  if (open) return sourceView(c, body, open);
  const out = h('div'), box = h('dialog', {class: 'ask mid', 'aria-labelledby': 'addh'}), me = alive;
  const add = () => { put(box, h('div', {class: 'asktop'}, h('h2', {id: 'addh'}, 'Add files'), closeButton(box)), importer(c, () => { box.close(); look(); })); box.showModal(); };
  const draw = l => put(out, table(['File', 'Layout', 'State', 'Found', 'Size', 'Added'], l.map(s => { const at = s.steps.find(z => z.state === 'running') || s.steps.find(z => z.state === 'error'); return [h('a', {href: `#/case/${c.id}/files/${s.id}`}, s.name), (S.templates[s.template] || {label: s.template}).label, tag(SRC, s.status), s.status === 'processed' ? cnt((s.stats.rule_entities || 0) + (s.stats.model_entities || 0), 'identifier') : at ? h('div', {class: 'clip', title: at.detail}, at.label + ': ' + at.detail) : '', h('span', {class: 'nb'}, size(s.size || 0)), h('span', {class: 'nb'}, day(s.created))]; }), 'No files yet'));
  const look = () => poll(async () => { const l = (await api('cases/' + c.id)).sources.filter(s => s.kind !== 'capture'); if (me === alive) draw(l); return l.some(s => s.status === 'processing'); }, 1500);
  put(body, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, 'Files of this case'), can('analyst') ? h('button', {type: 'button', onclick: add}, icon('plus'), 'Add files') : null), out, box);
  await look();
}
const closeButton = d => h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close', onclick: () => d.close()}, icon('x'));

function importer(c, done) {
  const target = () => c.id, after = () => { toast('Import started'); done(); };
  const folders = c.folders.map(f => [f, f]);
  const file = form(async (d, f) => {
    const files = [...f.elements.file.files];
    if (!files.length) throw new Error('Choose a file first.');
    const errs = [], to = target();
    for (const x of files) {
      try { await api(`cases/${to}/import?` + new URLSearchParams({name: x.name, folder: d.folder, template: d.template, mode: d.mode, columns: d.columns}), 'PUT', x); } catch (e) { errs.push(x.name + ': ' + e.message); }
    }
    f.elements.file.value = '';
    if (errs.length) throw new Error(errs.join(' '));
    after(to);
  }, h('div', {class: 'row'}, field('Files', h('input', {type: 'file', name: 'file', multiple: true, required: true, accept: '.xlsx,.xls,.xlsm,.ods,.csv,.tsv,.txt,.json,.pdf,.png,.jpg,.jpeg,.webp'}), '(Excel, CSV, PDF, text, pictures)'), field('Folder in the case', select('folder', folders))), h('div', {class: 'gap'}, options()), h('button', {}, 'Import'));

  const kind = select('kind', DBKINDS), enc = select('tls', TLS);
  const net = h('div', {class: 'row'}, field('Host', h('input', {name: 'host', value: '127.0.0.1'})), field('Port', h('input', {name: 'port', inputmode: 'numeric', placeholder: '3306'})), field('Database', h('input', {name: 'database'})), field('User', h('input', {name: 'user', autocomplete: 'off'})), field('Password', h('input', {name: 'password', type: 'password', autocomplete: 'off'}), '(not saved)'), field('Encryption', enc));
  const path = field('Path of the SQLite file on this computer', h('input', {name: 'path'}));
  const tables = select('table', [['', 'List the tables first']]);
  const sw = () => { path.hidden = kind.value !== 'sqlite'; net.hidden = !path.hidden; tables.replaceChildren(h('option', {value: ''}, 'List the tables first')); };
  kind.addEventListener('change', sw); sw();
  const dbf = form(async d => { const to = target(); await api(`cases/${to}/db/import`, 'POST', d); after(to); }, h('div', {class: 'row'}, field('Database type', kind)), net, path,
    h('div', {class: 'row'}, h('button', {type: 'button', class: 'second', onclick: act(async () => {
      const t = (await api(`cases/${c.id}/db/tables`, 'POST', Object.fromEntries(new FormData(dbf)))).tables;
      tables.replaceChildren(...(t.length ? t.map(x => h('option', {value: x}, x)) : [h('option', {value: ''}, 'No tables found')]));
      toast(cnt(t.length, 'table') + ' found');
    })}, 'List tables'), field('Table or collection', tables), field('Row limit', h('input', {name: 'limit', value: '50000', inputmode: 'numeric'}))), options(), h('button', {}, 'Import table'));
  const tabs = h('div', {class: 'chips', role: 'group', 'aria-label': 'Source'}), parts = [['Files', file], ['Database', dbf]];
  const go = n => { put(tabs, parts.map(([t], i) => h('button', {type: 'button', class: 'chip' + (i === n ? ' on' : ''), 'aria-pressed': String(i === n), onclick: () => go(i)}, t))); parts.forEach(([, x], i) => x.hidden = i !== n); };
  go(0);
  return [tabs, file, dbf];
}

async function sourceView(c, body, id) {
  await poll(async () => {
    const s = await api('sources/' + id), v = s.validation;
    put(body, h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, s.name), tag(SRC, s.status)),
      h('ol', {class: 'steps'}, s.steps.map(x => h('li', {}, tag(STEP, x.state), h('b', {}, x.label), h('span', {class: 'd'}, x.detail))))),
      v.errors && v.errors.length ? h('div', {class: 'note bad'}, h('p', {}, h('b', {}, 'The import was stopped.')), v.errors.map(e => h('p', {}, h('code', {}, e.code), ' ', e.message))) : null,
      v.warnings && v.warnings.length ? h('div', {class: 'note warn'}, v.warnings.map(e => h('p', {}, h('code', {}, e.code), ' ', e.message))) : null,
      h('div', {class: 'card'}, h('h2', {}, 'File checks'), table(['Check', 'Result', 'Detail'], s.checks.map(k => [k.check, h('span', {class: 'tag ' + {pass: 'ok', fail: 'bad', warn: 'warn', info: ''}[k.result]}, {pass: 'Pass', fail: 'Fail', warn: 'Warning', info: 'Note'}[k.result]), h('span', {class: 'mono'}, k.detail)]), 'Not run yet.')),
      s.status === 'processed' ? [h('div', {class: 'card'}, h('h2', {}, 'Identifiers found'), table(['Type', 'Value', 'Where', 'Found by', 'Confidence', 'Note'], s.entities.map(e => [TYPE[e.type] || e.type, h('span', {class: 'mono'}, e.value), `${e.tbl}, row ${e.row}, ${e.col}`, e.origin === 'rule' ? 'Rule' : 'Model', sure(Math.round(e.confidence * 100)), e.note]), 'None.'), null),
        h('div', {class: 'card'}, h('h2', {}, 'Remarks: nothing recognised'), table(['Where', 'Text', 'Remark'], s.remarks.map(r => [`${r.tbl}, row ${r.row}, ${r.col}`, r.text, r.remark]), 'Every cell was explained.'))] : null);
    return s.status === 'processing';
  }, 1000);
}
