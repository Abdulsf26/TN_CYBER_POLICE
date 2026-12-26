'use strict';
/* Connections (linked databases, reference websites) and the Infrastructure tab of a case. */
const DBKINDS = [['mysql', 'MySQL or MariaDB'], ['postgresql', 'PostgreSQL, Supabase'], ['mongodb', 'MongoDB, Atlas'], ['mssql', 'SQL Server, Azure SQL'], ['oracle', 'Oracle'], ['sqlite', 'SQLite file']];
const DBPORT = {mysql: '3306', postgresql: '5432', mongodb: '27017', mssql: '1433', oracle: '1521'};
const TLS = [['off', 'None'], ['on', 'Encrypted, certificate not checked'], ['verify', 'Encrypted, certificate checked']];
const STRENGTH = {strong: ['Strong', 'ok'], medium: ['Medium', 'info'], weak: ['Weak', '']};
const num = n => n == null ? 'not counted' : Number(n).toLocaleString();
const trouble = e => h('div', {class: 'note bad', role: 'alert'}, h('p', {}, h('b', {}, e.error || e.what || e.message)), e.fix ? h('p', {}, h('b', {}, 'Solution: '), e.fix) : null);
const day10 = (a, b) => [a, b].filter((x, i, l) => x && l.indexOf(x) === i).join(' to ');
const say = async (el, text, fn) => { put(el, h('div', {class: 'note', role: 'status'}, text)); try { await fn(); } catch (e) { put(el, trouble(e)); } };

/* ---- linked databases ---- */
const grid = (a, b, c) => { const t = table(a, b, c); t.classList.add('mapping'); return t; };
function dbForm(d, old, done) {
  const c = old ? old.cfg : {kind: 'mysql', place: 'local', host: '127.0.0.1', tls: 'off'};
  const inp = (name, more = {}) => h('input', {name, value: c[name] || '', autocomplete: 'off', spellcheck: 'false', ...more});
  const kind = select('kind', DBKINDS, c.kind), place = select('place', [['local', 'This computer or office network'], ['cloud', 'Cloud']], c.place), tls = select('tls', TLS, c.tls);
  const port = inp('port', {inputmode: 'numeric'}), host = inp('host'), base = field('Database', inp('database')), ca = field('CA certificate file on this computer', inp('ca'), '(optional)');
  const pw = h('input', {name: 'password', type: 'password', autocomplete: 'new-password', placeholder: old && old.password_kept ? 'SAVED' : ''});
  const whole = h('input', {name: 'whole', autocomplete: 'off', spellcheck: 'false', placeholder: 'POSTGRESQL://ABC:ABC@ABC.COM:5432/ABC'});
  const net = h('div', {}, field('Paste the connection address', whole, '(optional)'), h('div', {class: 'row gap'}, field('Host', host), field('Port', port), base), h('div', {class: 'row gap'}, field('User', inp('user')), field('Password', pw), field('Encryption', tls)), h('div', {class: 'gap'}, ca),
    h('label', {class: 'check'}, h('input', {type: 'checkbox', name: 'remember', checked: true}), 'Keep the password on this computer for the daily update'));
  const file = field('Full path of the SQLite file on this computer', inp('path')), out = h('div', {class: 'gap'}), map = h('div');
  const placeBox = field('Where it runs', place), tiles = h('div', {class: 'tiles', role: 'group', 'aria-label': 'Database type'}, DBKINDS.map(([k, n]) => h('button', {type: 'button', 'data-k': k, onclick: () => { if (kind.value !== k) { kind.value = k; kind.dispatchEvent(new Event('change')); } }}, icon('database'), n)), h('div', {hidden: true}, kind));
  let chosen = old ? old.tbl : '';
  const show = () => { const lite = kind.value === 'sqlite'; file.hidden = !lite; net.hidden = lite; placeBox.hidden = lite; tiles.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.k === kind.value))); port.placeholder = DBPORT[kind.value] || ''; base.firstChild.textContent = kind.value === 'oracle' ? 'Service name' : 'Database'; ca.hidden = tls.value !== 'verify'; };
  kind.addEventListener('change', () => { port.value = ''; put(out); put(map); show(); }); tls.addEventListener('change', show);
  place.addEventListener('change', () => { tls.value = place.value === 'cloud' ? 'verify' : 'off'; if (place.value === 'cloud' && host.value === '127.0.0.1') host.value = ''; show(); });
  whole.addEventListener('change', () => {
    const t = whole.value.trim(), m = t.match(/^([\w+]+):\/\/(?:([^:@/]*)(?::(.*))?@)?([^/?,]+)(?:,[^/?]*)?(?:\/([^?]*))?(?:\?(.*))?$/);
    if (!m) { if (t) toast('This is not a connection address. It looks like type://user:password@host:port/database', true); return; }
    const type = {postgres: 'postgresql', postgresql: 'postgresql', mysql: 'mysql', mariadb: 'mysql', mongodb: 'mongodb', 'mongodb+srv': 'mongodb', mssql: 'mssql', sqlserver: 'mssql', oracle: 'oracle'}[m[1].toLowerCase()];
    if (!type) { toast('The type ' + m[1] + ' is not known here.', true); return; }
    const plain = x => { try { return decodeURIComponent(x || ''); } catch { return x; } }, f = kind.form.elements, away = !/^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(m[4]);
    kind.value = type; f.user.value = plain(m[2]); if (m[3]) pw.value = plain(m[3]); const [a, b] = m[4].split(':'); host.value = a; port.value = b || ''; f.database.value = plain(m[5]);
    place.value = away ? 'cloud' : 'local'; tls.value = away ? 'verify' : /require|tls=true|ssl=true/i.test(m[6] || '') ? 'on' : 'off'; whole.value = ''; show(); toast('The fields are filled in. Press Test connection.');
  });
  const data = () => { const o = Object.fromEntries(new FormData(f)); delete o.whole; if (old) o.old = old.id; return o; };
  const choose = t => say(map, 'Reading the columns of ' + t, async () => {
    const r = await api('dblinks/columns', 'POST', {...data(), table: t}); chosen = t;
    put(map, h('h3', {}, 'What the columns of ' + t + ' hold'),
      grid(['Column', 'Use as', 'Examples'], r.columns.map(x => { const s = select('col:' + x.name, r.uses, old && old.tbl === t && old.cols[x.name] || x.use); s.setAttribute('aria-label', 'Use of ' + x.name); return [mono(x.name), s, h('span', {class: 'soft'}, x.examples.join(' | ') || 'empty')]; }), ''),
      h('div', {class: 'row gap'}, field('Name of this link', h('input', {name: 'name', required: true, value: old ? old.name : t, maxlength: 80})), h('button', {}, 'Save and link')));
  });
  const f = form(async o => {
    if (!chosen || !map.querySelector('select')) throw new Error('Press Test connection first and choose a table.');
    const cols = {}; for (const [k, v] of Object.entries(o)) if (k.startsWith('col:')) cols[k.slice(4)] = v;
    try { await api('dblinks', 'POST', {...o, id: old && old.id, table: chosen, cols, remember: !!o.remember, password: o.password || ''}); } catch (e) { map.append(trouble(e)); return; }
    toast('Linked. The records are being read.'); done();
  }, tiles, h('div', {class: 'gap'}, placeBox), h('div', {class: 'gap'}, net, file),
    h('div', {class: 'row gap'}, h('button', {type: 'button', onclick: act(() => say(out, 'Connecting', async () => {
      const r = await api('dblinks/test', 'POST', data());
      if (!r.ok) { put(map); put(out, trouble(r)); return; }
      put(out, h('div', {class: 'note ok', role: 'status'}, h('p', {}, h('b', {}, `Connected to ${r.version}. `), `${cnt(r.tables.length + r.more, 'table')}, ${num(r.total)} rows in total. ${r.ms} ms${r.encrypted ? ', encrypted' : ''}.`)), r.warning ? h('div', {class: 'note warn'}, r.warning) : null,
        r.tables.length ? grid(['Table', 'Rows', ''], r.tables.map(t => [mono(t.name), t.error ? h('span', {class: 'soft'}, t.error) : (t.exact ? '' : 'about ') + num(t.rows), h('button', {type: 'button', class: 'tiny second', disabled: !t.rows, onclick: act(() => choose(t.name))}, 'Choose')]), '') : h('div', {class: 'note bad', role: 'alert'}, h('p', {}, h('b', {}, 'Connected, but this user can see no table.')), h('p', {}, h('b', {}, 'Solution: '), 'Check the database name, or ask the administrator to give this user read access (SELECT) to the table.')));
    }))}, 'Test connection'), old ? h('button', {type: 'button', class: 'second', onclick: done}, 'Close') : null), out, map);
  show();
  if (old) choose(old.tbl);
  return f;
}

/* a switch that shows its state by colour */
function swap(on, name, fn) {
  const b = h('button', {type: 'button', class: 'switch', role: 'switch', 'aria-checked': String(!!on), 'aria-label': name}, h('i', {}));
  b.addEventListener('click', async e => { e.stopPropagation(); const now = b.getAttribute('aria-checked') !== 'true'; b.setAttribute('aria-checked', String(now)); try { await fn(now); } catch (x) { b.setAttribute('aria-checked', String(!now)); toast(x.message, true); } });
  return b;
}
const siteState = s => s.error ? h('span', {class: 'tag warn'}, 'Problem') : s.key === 'needed' && !s.has_key ? h('span', {class: 'tag'}, 'Key missing') : s.last_ok ? h('span', {class: 'tag ok'}, 'Works') : h('span', {class: 'tag'}, 'Not asked yet');
async function connectView() {
  const edit = can('admin'), me = alive, dbs = h('div', {class: 'dbs'}), web = h('div'), bar = h('div', {class: 'pills', role: 'group', 'aria-label': 'Show'}), s0 = connectView.s = connectView.s || {q: '', k: 'all'};
  let last = '', d = null;
  const windowOf = (title, inside) => { const box = h('dialog', {class: 'ask wide3'}, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, title), h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close', onclick: () => box.close()}, icon('x')))); box.append(inside(() => { box.close(); last = ''; draw(); })); box.addEventListener('close', () => box.remove()); $('#app').append(box); box.showModal(); };
  const place = l => l.cfg.path ? l.cfg.path.split(/[\\/]/).pop() : l.cfg.host + (l.cfg.port ? ':' + l.cfg.port : '');
  const dbCard = l => {
    const res = h('div');
    return h('article', {class: 'db'}, h('header', {}, icon('database'), h('div', {}, h('h3', {}, l.name), h('p', {}, l.type)), edit ? swap(l.enabled, 'Use ' + l.name, async on => { await api(`dblinks/${l.id}/${on ? 'on' : 'off'}`, 'POST', {}); last = ''; draw(); }) : null),
      h('dl', {}, [['Place', h('span', {class: 'mono', title: l.cfg.path || l.cfg.host}, place(l))], ['Table', h('span', {class: 'mono'}, l.tbl)], ['Records', `${num(l.records)} of ${num(l.rows)}`], ['Values', num(l.idents)], ['Read', l.synced ? when(l.synced) : 'Not yet']].map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v)))),
      l.state === 'error' ? h('div', {class: 'note bad'}, h('b', {}, l.error), ' ', l.fix) : l.state === 'reading' ? h('div', {class: 'note'}, 'Reading') : l.truncated ? h('div', {class: 'note warn'}, 'Only the first 200,000 rows were read') : null, res,
      edit ? h('footer', {}, h('button', {class: 'tiny second', onclick: act(async () => { await api(`dblinks/${l.id}/read`, 'POST', {}); toast('Reading again'); last = ''; draw(); })}, 'Read again'), h('button', {class: 'tiny second', onclick: act(async () => { const r = await api('dblinks/test', 'POST', {id: l.id}); put(res, r.ok ? h('div', {class: 'note ok'}, `Connected to ${r.version}, ${cnt(r.tables.length, 'table')}`) : trouble(r)); })}, 'Test'), h('button', {class: 'tiny second', onclick: () => windowOf('Change ' + l.name, done => dbForm(null, l, done))}, 'Change'),
        h('button', {class: 'tiny second', onclick: act(async () => { if (confirm(`Remove the link ${l.name}? The database itself is not touched.`)) { await api(`dblinks/${l.id}/remove`, 'POST', {}); last = ''; draw(); } })}, 'Remove')) : null);
  };
  const again = () => { last = ''; draw(); };
  const siteInfo = s => {
    const res = h('div');
    const key = s.key && edit ? (() => { const i = h('input', {type: 'password', autocomplete: 'off', 'aria-label': 'Key of ' + s.name, placeholder: s.has_key ? 'SAVED' : 'ABC123'});
      return part('Key', h('div', {class: 'ask1 low'}, i, h('button', {type: 'button', onclick: act(async () => { if (!i.value && !s.has_key) throw new Error('Paste the key first.'); await api(`refs/${s.id}/key`, 'POST', {key: i.value}); toast(i.value ? 'Key saved' : 'Key removed'); again(); })}, 'Save')), s.get ? h('p', {class: 'small'}, h('a', {href: s.get, target: '_blank', rel: 'noopener noreferrer'}, 'Get a key')) : null); })() : null;
    return {title: s.name, sub: s.gives, body: [facts([['Asks about', s.asks.join(', ')], ['Key', !s.key ? 'Not needed' : s.has_key ? 'Saved' : s.key === 'needed' ? 'Missing' : 'Optional'], ['Limit', s.limit], ['Questions today', `${s.used} of ${num(s.day)}`], ['Last answer', s.last_ok ? when(s.last_ok) : 'None yet'], ['Website', s.site ? h('a', {href: s.site, target: '_blank', rel: 'noopener noreferrer'}, bare(s.site)) : 'This computer']]), s.error ? trouble({error: s.error, fix: s.fix}) : null, key, res],
      acts: edit ? [h('button', {onclick: act(async () => { put(res, h('p', {}, 'Asking')); const r = await api(`refs/${s.id}/test`, 'POST', {}); put(res, r.ok ? h('div', {class: 'note ok'}, h('b', {}, 'Works'), `. ${cnt(r.found, 'result')} about ${r.asked} in ${r.ms} ms`, (r.sample || []).length ? h('ul', {}, r.sample.map(x => h('li', {}, x))) : null) : trouble(r)); again(); })}, 'Test'), s.own ? h('button', {class: 'second', onclick: act(async () => { if (confirm('Remove ' + s.name + '?')) { await api(`refs/${s.id}/remove`, 'POST', {}); $('dialog.sheetbox').close(); again(); } })}, 'Remove') : null] : null};
  };
  const KINDS = [['all', 'All', () => true], ['on', 'On', s => s.enabled], ['off', 'Off', s => !s.enabled], ['key', 'Key missing', s => s.key === 'needed' && !s.has_key], ['bad', 'Problem', s => s.error]];
  const sites = () => {
    const w = s0.q.trim().toLowerCase(), l = d.sites.filter(s => !w || `${s.name} ${s.gives}`.toLowerCase().includes(w));
    put(bar, KINDS.map(([k, t, f]) => h('button', {type: 'button', 'aria-pressed': String(s0.k === k), onclick: () => { s0.k = k; sites(); }}, t, h('b', {}, l.filter(f).length))));
    put(web, cardTable(['Website', 'What it gives', 'State', 'Use'], l.filter(KINDS.find(x => x[0] === s0.k)[2]), s => [h('b', {}, s.name), h('span', {class: 'plainb'}, s.gives), siteState(s), edit ? swap(s.enabled, 'Use ' + s.name, async on => { await api(`refs/${s.id}/${on ? 'on' : 'off'}`, 'POST', {}); again(); }) : s.enabled ? 'On' : 'Off'], siteInfo, 'No website fits'));
  };
  const draw = async () => {
    const n = await api('connect'), key = JSON.stringify(n); if (me !== alive) return false; if (key === last) return true;
    last = key; d = n;
    put(dbs, d.links.map(dbCard), edit ? h('button', {type: 'button', class: 'db new', onclick: () => windowOf('Link a database', done => dbForm(null, null, done))}, icon('plus'), 'Link a database') : d.links.length ? null : h('p', {class: 'empty'}, 'No database is linked yet'));
    sites(); return true;
  };
  const addForm = done => { const extra = h('div', {class: 'gap'}); return h('div', {}, form(async o => say(extra, 'Looking for the way to ask this website. This can take up to a minute.', async () => {
    const r = await api('refs/detect', 'POST', o);
    const tried = r.tries.length ? h('details', {}, h('summary', {}, 'Attempts'), table(['Address', 'Result'], r.tries.map(t => [mono(t.address), t.result]), '')) : null;
    if (!r.ok) { put(extra, trouble(r), tried); return; }
    const title = h('input', {value: r.name, 'aria-label': 'Name', maxlength: 60});
    put(extra, h('div', {class: 'note ok'}, h('p', {}, h('b', {}, 'Found'))), Object.entries(r.asks).map(([k, a]) => h('div', {}, h('h3', {}, 'Question about a' + (k === 'ip' ? 'n IP address' : ' domain')), h('p', {}, mono(a.url.replace('{q}', '\u2026')), h('span', {class: 'soft'}, `, from ${a.how}. Tried with ${a.example}: ${cnt(a.found, 'result')}.`)), h('ul', {}, a.sample.map(x => h('li', {}, x))))), tried,
      h('div', {class: 'row gap'}, field('Name', title), h('button', {type: 'button', onclick: act(async () => { await api('refs', 'POST', {...o, name: title.value}); toast('Added and switched on'); done(); })}, 'Add to the list')));
  }), h('div', {class: 'stackform'}, field('Address', h('input', {name: 'address', required: true, placeholder: 'HTTPS://ABC.COM', spellcheck: 'false'})), field('Key', h('input', {name: 'key', type: 'password', autocomplete: 'off'}), '(optional)'), field('A domain or IP address it knows', h('input', {name: 'example', spellcheck: 'false'}), '(optional)'), h('div', {}, h('button', {}, 'Detect')))), extra); };
  const q = h('input', {type: 'search', value: s0.q, placeholder: 'NAME OR WHAT IT GIVES', 'aria-label': 'Search reference websites', oninput: e => { s0.q = e.target.value; if (d) sites(); }});
  put($('#app'), h('h1', {}, 'Connections'), h('section', {class: 'band'}, h('h2', {}, 'Linked databases'), dbs),
    h('section', {class: 'band'}, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, 'Reference websites'), edit ? h('div', {class: 'row'}, h('button', {class: 'second', onclick: act(async () => { const r = await api('refs/free', 'POST', {}); toast(r.on ? cnt(r.on, 'website') + ' switched on' : 'They are on already'); again(); })}, 'Switch on all free'), h('button', {onclick: () => windowOf('Add a reference website', addForm)}, icon('plus'), 'Add website')) : null),
      h('div', {class: 'tools'}, h('div', {class: 'find2'}, icon('search'), q), bar), web));
  await poll(draw, 4000);
}

/* ---- infrastructure of a case ---- */
async function infraTab(c, body, only) {
  const out = h('div'), pick = h('span'), word = h('input', {type: 'search', placeholder: 'ABC.COM', 'aria-label': 'Filter'});
  let last = '', d, site = only || '', open = {related: true, clusters: true};
  const q = () => site ? '?site=' + site : '';
  const ask = h('button', {onclick: act(async () => { const r = await api(`cases/${c.id}/infra/ask`, 'POST', {site: site || null}); toast(r.asked ? cnt(r.asked, 'question') + ' sent' : r.skipped.length ? 'Nothing to ask' : 'All answers are fresh.'); last = ''; draw(); })}, 'Ask the reference websites');
  const dom = (r, k = 'other', i = 'other_id') => r[k] ? r[i] ? h('a', {href: `#/case/${r.case_id || c.id}/sites/${r[i]}`}, r[k]) : mono(r[k]) : '';
  const cols = {
    related: ['Website', 'Related domain', 'Why', 'Confidence', 'Source'], history: ['Website', 'IP address or nameserver', 'Hosting', 'Seen', 'Confidence', 'Source']
  };
  const rate = r => h('div', {}, sure(r.confidence), h('div', {}, tag(STRENGTH, r.strength)));
  const cells = (g, r) => g === 'related' ? [r.site, h('div', {}, dom(r), r.listed.length ? h('div', {}, h('span', {class: 'tag bad'}, r.listed.join(', '))) : null), h('div', {}, r.reasons.map(x => h('div', {}, x)), null), rate(r), r.sources.join(', ')]
    : g === 'history' ? [r.site, mono(r.what), r.owner || '', day10(r.first, r.last), sure(r.confidence), r.sources.join(', ')]
    : [r.site, dom(r), r.what, day10(r.first, r.last), rate(r), r.sources.join(', ')];
  const group = g => {
    const w = word.value.trim().toLowerCase(), hit = r => !w || JSON.stringify(r).toLowerCase().includes(w), rs = g.rows.filter(hit);
    if (!rs.length) return null;
    const inner = g.key === 'clusters' ? rs.map((k, i) => h('div', {class: 'gap'}, h('h3', {}, `Cluster ${i + 1}: ${cnt(k.domains.length, 'domain')}`, ' '), h('p', {class: 'small'}, 'Weakest connection needed: ', sure(k.confidence)), h('p', {}, k.domains.slice(0, 40).map((x, n) => [n ? ', ' : '', dom(x, 'domain', 'site_id')]), k.domains.length > 40 ? ` and ${k.domains.length - 40} more` : ''), h('p', {class: 'small soft'}, 'Joined by ' + (k.joined.join(', ') || 'shared elements').toLowerCase())))
      : g.key === 'related' && !w ? [table(cols.related, rs.filter(r => r.strength !== 'weak').slice(0, 150).map(r => cells(g.key, r)), 'No strong or medium connection.'), (weak => weak.length ? h('details', {class: 'gap'}, h('summary', {}, cnt(weak.length, 'weak connection')), table(cols.related, weak.slice(0, 150).map(r => cells(g.key, r)), '')) : null)(rs.filter(r => r.strength === 'weak'))]
      : table(cols[g.key] || ['Website', 'Other domain', 'What is shared', 'Seen', 'Confidence', 'Source'], rs.slice(0, 150).map(r => cells(g.key, r)), '');
    const e = h('details', {class: 'card', open: !!open[g.key] || !!w}, h('summary', {}, h('b', {}, g.title), h('span', {class: 'soft'}, ` ${rs.length}${g.total > g.rows.length ? ' of ' + g.total : ''}`)), inner, rs.length > 150 ? null : null);
    e.addEventListener('toggle', () => { if (!word.value) open[g.key] = e.open; });
    return e;
  };
  const paint = () => {
    const f = word.value.trim().toLowerCase(), recs = d.records.filter(r => !f || JSON.stringify(r).toLowerCase().includes(f)), none = d.groups.filter(g => !g.total).map(g => g.title.toLowerCase()), st = d.state, bad = d.said.filter(x => x.bad), rest = d.said.filter(x => !x.bad);
    put(out,
      d.open ? h('div', {class: 'note', role: 'status'}, `${cnt(d.open, 'question')} to the reference websites open`) : null,
      bad.length ? h('div', {class: 'card'}, h('h2', {}, 'Warnings from reference websites'), table(['Website', 'About', 'What it says', 'Source', 'Asked'], bad.map(x => [x.site, mono(x.about), x.text, x.source, when(x.time)]), '')) : null,
      d.records.length ? h('div', {class: 'card'}, h('h2', {}, 'Earlier records'), table(['Earlier record', 'What is the same', 'Websites of this case', 'Domains in the record'], recs.slice(0, 25).map(x => [h('div', {}, Object.entries(x.shown).map(([k, v]) => h('div', {}, h('span', {class: 'soft'}, k.replace(/_/g, ' ') + ': '), v)), h('div', {class: 'small soft'}, `${x.link}, row ${x.row}`)), x.same.map(m => h('div', {}, m.type + ' ', mono(m.value), m.total > 20 ? h('span', {class: 'soft'}, ` (in ${num(m.total)} records)`) : null)), x.sites.map(y => h('div', {}, y)), x.domains.map(y => h('div', {}, y))]), 'No record fits the filter.'), recs.length > 25 ? h('p', {class: 'small soft'}, `25 of ${recs.length} shown`) : null) : null,
      d.groups.map(group),
      d.crowded.length ? h('p', {class: 'soft'}, 'Shared hosting: ', d.crowded.map((x, i) => `${i ? '; ' : ''}${x.what} (${x.site}) has ${num(x.total)} domains${x.listed ? `, ${x.listed} of them with another connection are listed` : ''}`), '.') : null,
      none.length ? h('p', {class: 'soft'}, 'Nothing found for: ' + none.join(', ') + '.') : null,
      h('details', {class: 'card'}, h('summary', {}, h('b', {}, 'Sources compared')), h('div', {class: 'gap'}, table(['Source', 'Answered', 'State'], [['This app, all cases', 'complete', 'Examined websites and local lists'], ...st.databases.map(l => [l.name, l.enabled ? num(l.records) + ' records' : 'off', l.error ? h('div', {}, l.error, ' ', h('b', {}, 'Solution: '), l.fix) : l.state === 'reading' ? 'Reading' : 'Read ' + when(l.synced)]), ...st.websites.map(w => [w.name, `${w.answered} of ${w.asked} questions`, w.error ? h('div', {}, w.error, ' ', h('b', {}, 'Solution: '), w.fix) : w.waiting ? w.waiting + ' waiting' : !w.asked ? 'No question fits this website' : w.answered ? 'Last answer ' + when(w.last) : 'Not asked yet'])], ''),
        rest.length ? table(['Website', 'About', 'Answer without a warning', 'Source'], rest.map(x => [x.site, mono(x.about), x.text, x.source]), '') : null, st.skipped.length ? h('p', {class: 'soft'}, 'Not sent out: ' + st.skipped.join(', ') + '.') : null, h('p', {class: 'soft'}, st.off ? `${cnt(st.off, 'reference website')} switched off. ` : '', h('a', {href: '#/connect'}, 'Open Connections')))));
  };
  const draw = async () => { const n = await api(`cases/${c.id}/infra${q()}`), key = JSON.stringify(n); if (key !== last) { last = key; d = n; paint(); } return !!d.open; };
  const list = (await api(`cases/${c.id}/sites`)).sites, sel = select('site', [['', 'All websites of the case'], ...list.map(s => [String(s.id), s.host || s.url])], site);
  sel.addEventListener('change', () => { site = sel.value; last = ''; draw().catch(e => toast(e.message, true)); });
  let t; word.addEventListener('input', () => { clearTimeout(t); t = setTimeout(paint, 200); });
  put(body, h('div', {class: 'row between'}, h('div', {class: 'row'}, field('Website', sel), field('Filter', word)), can('analyst') ? ask : null), null, out);
  if (!list.length) { put(out, h('p', {class: 'empty'}, 'No websites yet')); return; }
  put(out, h('p', {class: 'empty'}, 'Comparing'));
  ask.addEventListener('click', () => setTimeout(() => poll(draw, 2500), 1500));
  await poll(draw, 2500);
}
