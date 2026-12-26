'use strict';
const $ = s => document.querySelector(s);
const TYPE = {url: 'Web address', domain: 'Domain', email: 'Email', upi: 'UPI ID', upi_handle: 'UPI handle', phone: 'Phone', ip: 'IP address', mac: 'MAC address', imei: 'IMEI', bank_account: 'Bank account', ifsc: 'IFSC', utr: 'UTR / reference', card: 'Card', aadhaar: 'Aadhaar', pan: 'PAN', gstin: 'GSTIN', cin: 'Company number', passport: 'Passport', voter_id: 'Voter ID', vehicle: 'Vehicle', crypto_wallet: 'Crypto wallet', file_hash: 'File hash', social: 'Social account', apk: 'Android app', person_name: 'Name', pincode: 'PIN code', organisation: 'Organisation', address: 'Address', location: 'Place', impersonated_authority: 'Claimed authority', other_identifier: 'Other'};
const OUT = {ok: ['Captured', 'ok'], partial: ['Partly captured', 'warn'], dns_failure: ['DNS failure', 'bad'], timeout: ['Timeout', 'bad'], login_required: ['Login required', 'warn'], captcha: ['CAPTCHA', 'warn'], geo_blocked: ['Geo-blocked', 'warn'], access_denied: ['Access denied', 'warn'], account_suspended: ['Account suspended', 'warn'], private_profile: ['Private profile', 'warn'], domain_expired: ['Domain expired', 'bad'], page_unavailable: ['Page unavailable', 'bad'], blocked_unsafe: ['Blocked for safety', 'bad'], download_blocked: ['Download blocked', 'warn'], hash_mismatch: ['Quarantined', 'bad'], route_failed: ['Exit route failed', 'bad'], stopped: ['Stopped', ''], interrupted: ['Interrupted', 'bad'], error: ['Error', 'bad']};
const SRC = {processed: ['Processed', 'ok'], processing: ['Working', 'info'], invalid: ['Data does not match', 'bad'], quarantined: ['Quarantined', 'bad'], failed: ['Failed', 'bad']};
const JOB = {awaiting: ['Needs approval', 'warn'], queued: ['Queued', 'info'], running: ['Capturing', 'info'], rejected: ['Rejected', '']};
const STEP = {waiting: ['Waiting', ''], running: ['Working', 'info'], ok: ['Done', 'ok'], warn: ['Done, with a warning', 'warn'], error: ['Stopped', 'bad'], skipped: ['Skipped', '']};
const TOKEN = {get: () => { try { return sessionStorage.getItem('t') || TOKEN.v || ''; } catch { return TOKEN.v || ''; } }, set: v => { TOKEN.v = v; try { sessionStorage.setItem('t', v); } catch { /* storage is blocked in some frames */ } }};
let S = null, timer = null, alive = 0;

function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list' && typeof v !== 'string') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat(9).filter(k => k != null && k !== false).map(k => k instanceof Node ? k : String(k)));
  return e;
}
const put = (el, ...k) => el.replaceChildren(...k.flat(9).filter(x => x != null && x !== false));
const tag = (m, k) => { const [t, c] = m[k] || [k, '']; return h('span', {class: 'tag ' + c}, t); };
const day = t => t ? new Date(t).toLocaleDateString('en-GB', {day: 'numeric', month: 'short', year: 'numeric'}) : '';
const when = t => t ? new Date(t).toLocaleString('en-GB', {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}) : '';
const size = n => n > 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n > 1024 ? Math.round(n / 1024) + ' KB' : n + ' bytes';
const cnt = (n, w) => n + ' ' + w + (n === 1 ? '' : 's');
const table = (head, rows, empty) => {
  if (!rows.length) return h('p', {class: 'empty'}, empty);
  // a column that holds only plain numbers is lined up on the right
  const plain = c => typeof c === 'number' || typeof c === 'string' && /^([+−-]?[\d,.]+%?|n\/a)$/.test(c), n = head.map((_, i) => { const l = rows.map(r => r[i]).filter(c => c != null && c !== ''); return l.length && l.every(plain) ? {class: 'n'} : {}; });
  return h('div', {class: 'wrap'}, h('table', {}, h('thead', {}, h('tr', {}, head.map((x, i) => h('th', {scope: 'col', ...n[i]}, x)))), h('tbody', {}, rows.map(r => h('tr', {}, r.map((c, i) => h('td', typeof c === 'string' && /^\d{1,2} \w+ \d{4}(, \d\d:\d\d)?$/.test(c) ? {class: 'date'} : {...n[i]}, c)))))));
};
const field = (label, el, hint) => h('label', {}, label, hint ? h('span', {class: 'soft'}, ' ' + hint) : null, el);
const select = (name, opts, val) => { const s = h('select', {name}, opts.map(([v, t]) => h('option', {value: v}, t))); if (val) s.value = val; return s; };

function toast(t, bad) {
  const e = $('#toast');
  e.textContent = t; e.className = 'show' + (bad ? ' bad' : '');
  if (e.showPopover) { if (e.matches(':popover-open')) e.hidePopover(); if ($('dialog[open]')) e.showPopover(); } // above a window that is open
  clearTimeout(toast.t); toast.t = setTimeout(() => e.className = '', bad ? 8000 : 3500);
}
async function api(path, method = 'GET', body) {
  const file = body instanceof File;
  let r;
  try {
    r = await fetch('api/' + path, {method, headers: {'X-App': 'patrol', 'X-Token': TOKEN.get()}, body: file ? body : body ? JSON.stringify(body) : undefined});
  } catch { lost(true); throw Object.assign(new Error('The app is not answering. Check that it is still running.'), {lost: true}); }
  lost(false);
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== 'status') { render(); throw new Error('Your session has ended. Sign in again.'); }
  if (r.status === 401) throw Object.assign(new Error(d.error), {login: true});
  if (!r.ok) throw Object.assign(new Error((d.error || 'The request failed.') + (d.fix ? ' Solution: ' + d.fix : '')), {what: d.error, fix: d.fix});
  return d;
}
function act(fn) {
  return async ev => {
    ev.preventDefault();
    const b = ev.submitter || ev.currentTarget;
    if (b.disabled) return;
    b.disabled = true; b.setAttribute('aria-busy', 'true');
    try { await fn(ev); } catch (e) { toast(e.message, true); } finally { b.disabled = false; b.removeAttribute('aria-busy'); }
  };
}
const form = (fn, ...kids) => { const f = h('form', {}, kids); f.addEventListener('submit', act(() => fn(Object.fromEntries(new FormData(f)), f))); return f; };
function poll(fn, ms) {
  const me = alive;
  const go = async () => {
    if (me !== alive) return;
    let again = true;
    try { again = await fn(); } catch (e) { if (me === alive && !e.lost) toast(e.message, true); }
    if (me === alive && again !== false) timer = setTimeout(go, ms);
  };
  return go();
}

async function render() {
  alive++; clearTimeout(timer);
  const [p, id, tab, arg] = location.hash.replace(/^#\/?/, '').split('/');
  const me = alive;
  try { S = await api('status'); } catch (e) { if (e.login) menu(false); if (e.login) return signIn().catch(x => toast(x.message, true)); put($('#app'), h('div', {class: 'note bad'}, e.message)); if (e.lost) timer = setTimeout(render, 3000); return; }
  if (me !== alive) return;
  document.body.classList.remove('out'); paintTheme();
  const at = p === 'case' ? 'cases' : p === 'families' ? 'network' : p === 'runner' ? 'automate' : p === 'complaints' ? 'tickets' : p || '';
  if (p === 'case' && tab === 'run') { location.replace('#/automate/' + id); return; }
  if (p === 'files' || p === 'case' && tab === 'import') { const f = p === 'files' ? tab : arg; location.replace(id && id !== 'all' ? `#/case/${id}/files${f ? '/' + f : ''}` : '#/cases'); return; }
  sideMenu(at); menu(false);
  document.title = 'CYBER PATROL'; $('#sub').hidden = true;
  const view = {'': homeView, cases, network: networkView, families: familiesView, automate: automateView, monitor: monitorView, flagged: flaggedView, tickets: ticketsView, complaints: ticketsView, intel: intelView, connect: connectView, confidence: confidenceView, retries: retriesView, rules: rulesView, learning: learningView, runner: runnerView, about: aboutView, users: usersView, office: officeView, case: caseView, model: modelView, setup: setupView, credits: creditsView, password: passwordView}[p || ''] || homeView;
  const bar = $('#load'), late = setTimeout(() => bar.hidden = false, 150);
  try { await view(id, tab || '', arg); if (me === alive) lede(p); if (me === alive && S.user.temporary && p !== 'password' && keepUi('pwnote') !== S.user.name) { const n = h('div', {class: 'note warn closes'}, h('span', {}, 'This account still has the temporary password'), h('a', {href: '#/password'}, 'Change it'), h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close until the next sign-in', onclick: () => { keepUi('pwnote', S.user.name); n.remove(); }}, icon('x'))); $('#app').prepend(n); } } catch (e) { put($('#app'), h('div', {class: 'note bad'}, e.message)); } finally { clearTimeout(late); if (me === alive) bar.hidden = true; }
}
/* One line under the title says what a page is for. */
const LEDE = {automate: 'Start here: add complaints or a website, the app does the rest', complaints: 'What people reported. Each number exists once', tickets: 'What people reported. Each number exists once', cases: 'One folder for each investigation: its websites, complaints and evidence', network: 'Which complaints and websites belong together', families: 'Websites made by the same people', flagged: 'Dangerous websites that need your decision and a notice', monitor: 'Websites that are watched for changes', intel: 'Lists of addresses and numbers that are already known'};
const lede = p => { const t = $('#app h1'), x = LEDE[p]; if (!x || !t || $('#app .lede') || $('#app .crumb')) return; const at = t.closest('.head') || t; at.after(h('p', {class: 'lede'}, x)); };
/* The app itself does not answer: one quiet line, no row of messages. Work goes on by itself when it is back. */
const lost = on => { const e = $('#lost'); if (on && !e) document.body.append(h('div', {id: 'lost', role: 'status'}, 'The app does not answer. Trying again')); if (!on && e) e.remove(); };
const setupNote = () => S.ready.packages && S.ready.browser ? null : h('div', {class: 'note warn'}, h('a', {href: '#/setup'}, 'Setup is not complete'));
const caseTable = (list, by, none) => cardTable(['Case', 'Complaints', 'Websites', 'Risk', 'Officer', 'Created'], list, c => [h('span', {class: 'two2'}, h('a', {href: '#/case/' + c.id}, c.title), c.awaiting ? h('small', {class: 'due'}, c.awaiting + ' to approve') : null), some(c.complaints), some(c.sites), riskLine((by || {})[c.id]), c.analyst, day(c.created)], c => caseInside(c, (by || {})[c.id]), none || 'No cases yet');
async function caseInside(c, by) {
  const [s, l] = await Promise.all([c.sites ? api(`cases/${c.id}/sites`) : {sites: []}, c.complaints ? api('complaints?case=' + c.id) : {rows: []}]), top = [...s.sites].sort((a, b) => ((b.score || {}).percent || 0) - ((a.score || {}).percent || 0));
  return {title: c.title, sub: c.purpose, body: [facts([['Officer', c.analyst], ['Created', when(c.created)], ['Complaints', c.complaints], ['Websites', c.sites], ['Files', c.sources], ['Identifiers', c.entities]]), by ? part('Risk', riskLine(by)) : null,
    top.length ? part('Websites', h('ul', {class: 'lines'}, top.slice(0, 6).map(x => h('li', {}, h('a', {href: `#/case/${c.id}/sites/${x.id}`}, x.host || x.url), x.score ? tag(LEVEL, x.score.level) : h('small', {}, 'Not analysed')))), top.length > 6 ? h('p', {class: 'small'}, `and ${top.length - 6} more`) : null) : null,
    l.rows.length ? part('Complaints', h('ul', {class: 'lines'}, l.rows.slice(0, 5).map(x => h('li', {}, h('a', {href: `#/case/${c.id}/complaints/${x.id}`}, x.ticket || x.ref), h('small', {}, x.category)))), l.rows.length > 5 ? h('p', {class: 'small'}, `and ${l.rows.length - 5} more`) : null) : null],
    acts: [h('a', {class: 'btn', href: '#/case/' + c.id}, 'Open case'), c.awaiting ? h('a', {class: 'btn second', href: `#/case/${c.id}/web`}, 'Approve captures') : h('a', {class: 'btn second', href: `#/automate/${c.id}`}, 'Runs and results')]};
}

/* One address: a case of its own, then the complete run. */
async function checkSite(text, into) {
  let u;
  try { u = new URL(/^https?:\/\//i.test(text.trim()) ? text.trim() : 'https://' + text.trim()); if (!u.hostname.includes('.')) throw 0; } catch { throw new Error('This is not a website address. Example: ABC.COM'); }
  const c = into || (await api('cases', 'POST', {title: u.hostname, purpose: 'Website check'})).id;
  const s = await api(`cases/${c}/import?` + new URLSearchParams({name: 'website.txt', folder: 'data', template: 'any', mode: 'rules'}), 'PUT', new File([u.href + '\n'], 'website.txt', {type: 'text/plain'}));
  for (let i = 0; i < 60; i++) { if ((await api('sources/' + s.id)).status !== 'processing') break; await new Promise(r => setTimeout(r, 500)); }
  await api('automate', 'POST', {targets: [{case: c}], options: {...Object.fromEntries(S.stages.map(([k]) => [k, k !== 'monitor'])), zip: true, pdf: true, txt: true, mode: 'rules', reuse: true}});
  return c;
}

/* A new link is announced on every page */
setInterval(async () => {
  if (!S || !S.user || document.hidden || document.body.classList.contains('out')) return;
  const s = await api('graph/status').catch(() => null); if (!s || !S) return;
  const more = s.fresh - (S.linked || 0); if (!more) return;
  S.linked = s.fresh;
  document.querySelectorAll('a[href="#/network"]').forEach(a => { if (!a.closest('#nav')) return; let b = a.querySelector('b'); if (!s.fresh) { if (b) b.remove(); return; } if (!b) a.append(b = h('b')); b.textContent = s.fresh; });
  if (more > 0) toast(`${cnt(more, 'new complaint')} linked with earlier ones. See Network`);
}, 6000);

async function homeView() {
  const [list, st, all, last] = await Promise.all([api('cases'), api('stats'), api('complaints'), api('latest')]);
  const n = st.levels.reduce((a, x) => a + x[1], 0);
  put($('#app'), h('section', {class: 'front'}, can('analyst') ? h('div', {class: 'starts'}, h('h1', {}, 'Start a check'), h('div', {class: 'start3'}, Object.entries(WAYS).map(([k, [t, i]], x) => h('a', {class: x ? 'btn second' : 'btn', href: '#/automate/' + k}, icon(i), t)))) : h('h1', {}, 'Cyber Patrol'),
      h('img', {src: 'central.webp', alt: 'CHENNAI_CENTRAL_STATION', width: 1500, height: 807})), setupNote(),
    last.length ? h('section', {class: 'band'}, h('div', {class: 'row between'}, h('h2', {}, 'Latest websites checked'), more('cases', 'All cases')), h('ul', {class: 'wall'}, last.map(siteTile))) : null,
    n ? null : h('section', {class: 'band'}, h('h2', {}, 'How it works'), h('ol', {class: 'how'}, [['Add', 'A complaint file, one complaint or one website'], ['Automate', 'The app opens every website safely and scores the risk'], ['Decide', 'You confirm or reject. Only then a notice is written']].map(([t, x], i) => h('li', {}, h('i', {}, i + 1), h('b', {}, t), h('span', {}, x))))),
    !n ? null : h('section', {class: 'band'}, h('h2', {}, n ? `Risk of ${cnt(n, 'website')}` : 'Risk'), n ? [h('div', {class: 'riskbar', role: 'img', 'aria-label': st.levels.map(([k, v]) => `${k} ${v}`).join(', ')}, [...st.levels].reverse().filter(x => x[1]).map(([k, v]) => { const i = h('i', {title: `${k} ${v}`}); i.style.flexGrow = v; i.style.background = RISK[k]; return i; })), h('ul', {class: 'legend'}, [...st.levels].reverse().map(([k, v]) => { const i = h('i', {}); i.style.background = RISK[k]; return h('li', {}, i, h('span', {}, k), h('b', {}, v)); }))] : h('p', {class: 'empty'}, 'No websites checked yet')),
    h('div', {class: 'halves even'}, st.types.length ? h('section', {class: 'card'}, h('h2', {}, 'Websites by type'), barChart(st.types.slice(0, 7).map(shortType), 'Websites')) : null, st.categories.length ? h('section', {class: 'card'}, h('h2', {}, 'Complaints by category'), barChart(st.categories.slice(0, 7).map(shortType), 'Complaints', '#0B5A3C')) : null),
    all.rows.length ? h('section', {class: 'band'}, h('div', {class: 'row between'}, h('h2', {}, 'Latest complaints'), more('tickets', 'All complaints')), complaintTable(all.rows.slice(0, 6))) : null,
    list.length ? h('section', {class: 'band'}, h('div', {class: 'row between'}, h('h2', {}, 'Recent cases'), more('cases', 'All cases')), caseTable(list.slice(0, 6), st.cases)) : null);
}
/* One checked website: its page as it was seen, its name, and what it is held for. */
const siteTile = x => h('li', {}, h('a', {href: `#/case/${x.case_id}/sites/${x.id}`}, h('span', {class: 'pic'}, x.job ? picture(`captures/${x.job}/file?name=screenshot.png`, {alt: '', loading: 'lazy'}) : h('span', {class: 'nopic'}, icon('globe'), 'No picture')), h('span', {class: 'cap'}, h('b', {title: x.host}, x.host), h('span', {}, tag(LEVEL, x.level), h('small', {}, shortType([x.type || 'Type open', 0])[0])))));
const more = (to, text) => h('a', {class: 'btn second more1', href: '#/' + to}, text, icon('arrow-right'));
/* the part that tells the categories apart, without the words they all share */
const shortType = ([t, n]) => [t.replace(/^Online Financial Fraud \/ |^Other Cyber Crime \/ |^Online Gambling \/ /, '').replace(/ website$/, '').replace('Suspicious website – category undetermined', 'Suspicious, type open'), n];

async function cases() {
  const [list, st, comp] = await Promise.all([api('cases'), api('stats'), api('complaints')]), s = cases.s = cases.s || {q: '', kind: 'all'};
  const q = h('input', {type: 'search', value: s.q, placeholder: 'CASE, WEBSITE, OFFICER, COMPLAINT NUMBER', 'aria-label': 'Search cases and complaints'}), box = h('div', {}), bar = h('div', {class: 'pills', role: 'group', 'aria-label': 'Show'});
  const add = h('dialog', {class: 'ask'}, h('h2', {}, 'New case'), form(async d => { location.hash = `#/case/${(await api('cases', 'POST', d)).id}/files`; },
    field('Title', h('input', {name: 'title', required: true, maxlength: 200})), field('Purpose', h('input', {name: 'purpose', required: true, maxlength: 300})), h('div', {class: 'row'}, h('button', {}, 'Create'), h('button', {type: 'button', class: 'second', onclick: () => add.close()}, 'Cancel'))));
  const kinds = [['all', 'All', () => true], ['comp', 'With complaints', c => c.complaints], ['web', 'Websites only', c => c.sites && !c.complaints], ['risk', 'High risk', c => { const r = st.cases[c.id] || {}; return r.Critical || r.High; }], ['wait', 'To approve', c => c.awaiting]];
  const show = () => {
    const w = s.q.trim().toLowerCase(), l = list.filter(c => !w || `${c.title} ${c.analyst} ${c.id} ${c.purpose}`.toLowerCase().includes(w)), hit = w ? comp.rows.filter(x => [x.ticket, x.ref, x.category, x.narrative].join(' ').toLowerCase().includes(w)) : [];
    put(bar, kinds.map(([k, t, f]) => h('button', {type: 'button', 'aria-pressed': String(s.kind === k), onclick: () => { s.kind = k; show(); }}, t, h('b', {}, l.filter(f).length))));
    put(box, caseTable(l.filter(kinds.find(x => x[0] === s.kind)[2]), st.cases, w ? 'No case fits' : 'No cases yet'), hit.length ? [h('h2', {class: 'gap'}, cnt(hit.length, 'complaint')), complaintTable(hit.slice(0, 40))] : null);
  };
  q.addEventListener('input', () => { s.q = q.value; show(); }); show();
  put($('#app'), h('div', {class: 'row between head'}, h('h1', {}, 'Cases'), h('div', {class: 'row'}, can('analyst') ? h('button', {type: 'button', onclick: () => add.showModal()}, icon('plus'), 'New case') : null)), setupNote(), add,
    h('div', {class: 'tools'}, h('div', {class: 'find2'}, icon('search'), q), bar), box);
}

/* A case has four parts. Evidence and links have views of their own. */
const CASETABS = [['Websites', [['sites', 'Websites']]], ['Complaints', [['complaints', 'Complaints']]], ['Links', [['found', 'Identifiers'], ['links', 'In several sources'], ['infra', 'Servers and domains']]], ['Evidence', [['web', 'Captures'], ['files', 'Files'], ['check', 'Integrity']]]];
async function caseView(id, tab, arg) {
  const c = await api('cases/' + id);
  const body = h('div');
  const all = (await api('cases')).find(x => x.id === id) || {}, seen = {sites: all.sites, complaints: all.complaints, files: 0}, nf = seen.files = c.sources.filter(s => s.kind !== 'capture').length;
  tab = tab || (all.complaints && !all.sites ? 'complaints' : 'sites');
  const inner = arg && {sites: 'Websites', complaints: 'Complaints', web: 'Captures', files: 'Files', infra: 'Links'}[tab]; // one website, complaint or capture has its own heading, so the tabs of the case are left out
  if (inner) put($('#app'), h('p', {class: 'crumb path'}, h('a', {href: '#/cases'}, 'Cases'), ' / ', h('a', {href: '#/case/' + id}, c.title), ' / ', h('a', {href: `#/case/${id}/${tab}`}, inner)), h('div', {class: 'inner'}, body));
  else put($('#app'), h('p', {class: 'crumb'}, h('a', {href: '#/cases'}, 'Cases')), h('div', {class: 'row between head'}, h('h1', {}, c.title), h('a', {class: 'btn second', href: '#/automate/' + id}, icon('zap'), 'Runs and results')),
    h('div', {class: 'tabs'}, CASETABS.map(([t, l]) => { const on = l.some(([k]) => k === tab), n = l.length === 1 && seen[l[0][0]]; return h('a', {href: `#/case/${id}/${l[0][0]}`, class: on ? 'on' : '', 'aria-current': on ? 'page' : null}, t, n ? h('small', {}, n) : null); })),
    CASETABS.filter(([, l]) => l.length > 1 && l.some(([k]) => k === tab)).map(([t, l]) => h('nav', {class: 'pills subtabs', 'aria-label': t}, l.map(([k, x]) => h('a', {href: `#/case/${id}/${k}`, 'aria-current': k === tab ? 'page' : null}, x, seen[k] ? ' ' + seen[k] : ''))) ), body);
  await ({complaints: complaintsTab, sites: sitesTab, found: foundTab, links: linksTab, infra: infraTab, web: webTab, files: filesTab, check: checkTab}[tab] || sitesTab)(c, body, arg);
}

const LAYOUT = () => Object.entries(S.templates).map(([k, t]) => [k, t.label]);
function options(extra) {
  const cols = field('Expected columns', h('input', {name: 'columns', placeholder: 'NAME, PHONE, AMOUNT'}), '(with commas)');
  const hint = h('p', {class: 'small soft'});
  const lay = select('template', LAYOUT());
  const upd = () => { cols.hidden = lay.value !== 'custom'; const x = S.templates[lay.value].columns; hint.textContent = x.length ? 'Needs: ' + x.join(', ') + '' : lay.value === 'any' ? '' : ''; };
  lay.addEventListener('change', upd); upd();
  const mode = select('mode', [['rules', 'Rules only'], ['local', `Local model (${S.model.local.model || 'not set'})`], ['cloud', `Cloud model (${S.model.cloud.model || 'not set'})`]]);
  const warn = h('p', {class: 'small soft'});
  const w = () => { warn.textContent = {rules: '', local: '', cloud: 'Data is sent to the cloud provider'}[mode.value]; };
  mode.addEventListener('change', w); w();
  return [h('div', {class: 'row'}, extra, field('Expected layout', lay), field('Model', mode)), cols, hint, warn];
}

async function foundTab(c, body) {
  let off = 0, seq = 0;
  const out = h('div');
  const q = h('input', {name: 'q', type: 'search'}), t = select('type', [['', 'All types'], ...c.types.map(x => [x.type, `${TYPE[x.type] || x.type} (${x.u})`])]);
  const load = async () => {
    const n = ++seq, d = await api(`cases/${c.id}/entities?` + new URLSearchParams({q: q.value, type: t.value, offset: off}));
    if (n !== seq) return;
    put(out, h('p', {class: 'soft'}, cnt(d.total, 'different identifier')), table(['Type', 'Value', 'Times', 'Sources', 'Found in', 'Found by', 'Note'], d.rows.map(e => [TYPE[e.type] || e.type, h('span', {class: 'mono'}, e.value), e.n, e.sources, e.names, e.origin === 'rule' ? 'Rule' : 'Model', e.note]), 'No identifier matches this search.'),
      h('div', {class: 'row'}, off ? h('button', {class: 'second', onclick: () => { off -= 200; load(); }}, 'Previous') : null, off + 200 < d.total ? h('button', {class: 'second', onclick: () => { off += 200; load(); }}, 'Next') : null));
  };
  const again = () => { off = 0; load().catch(e => toast(e.message, true)); };
  q.addEventListener('input', again); t.addEventListener('change', again);
  const dl = k => act(async () => {
    const r = {ok: true}, b = await blob(`cases/${c.id}/export.${k}`);
    if (!r.ok) throw new Error('The export failed.');
    const a = h('a', {href: URL.createObjectURL(b), download: `${c.id}.${k}`}); document.body.append(a); a.click(); a.remove();
  });
  const rem = h('div', {class: 'card'});
  put(body, h('div', {class: 'card'}, h('div', {class: 'row'}, field('Search', q), field('Type', t), h('button', {class: 'second', onclick: dl('json')}, 'Export JSON'), h('button', {class: 'second', onclick: dl('csv')}, 'Export CSV')), out), rem);
  const r = await api(`cases/${c.id}/remarks`);
  put(rem, h('h2', {}, 'Remarks'), table(['Source', 'Where', 'Text', 'Remark'], r.map(x => [x.source, `row ${x.row}, ${x.col}`, x.text, x.remark]), 'None.'));
  await load();
}

function graph(d) {
  const sh = d.shared.filter(s => !s.set_aside && s.sources.length > 1).slice(0, 14), src = [...new Set(sh.flatMap(s => s.sources))];
  if (!sh.length) return null;
  const NS = 'http://www.w3.org/2000/svg', el = (n, a, t) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (t) e.textContent = t; return e; };
  const step = 34, H = Math.max(sh.length, src.length) * step + 20, y = (i, n) => 24 + (H - 20 - n * step) / 2 + i * step;
  const g = el('svg', {viewBox: `0 0 900 ${H}`, width: '100%', role: 'img', 'aria-label': 'Sources on the left joined to the identifiers they share on the right'});
  sh.forEach((s, i) => s.sources.forEach(x => { const a = y(src.indexOf(x), src.length), b = y(i, sh.length); g.append(el('path', {d: `M330 ${a} C440 ${a} 440 ${b} 540 ${b}`, fill: 'none', stroke: s.strength === 'strong' ? '#0b6b5e' : '#9fb0bf', 'stroke-width': 1.6})); }));
  const cut = (t, n) => t.length > n ? t.slice(0, n - 1) + '…' : t;
  src.forEach((x, i) => { g.append(el('circle', {cx: 330, cy: y(i, src.length), r: 5, fill: '#1d4f91'}), el('text', {x: 318, y: y(i, src.length) + 5, 'text-anchor': 'end'}, cut(d.sources[x], 40))); });
  sh.forEach((s, i) => { g.append(el('circle', {cx: 540, cy: y(i, sh.length), r: 5, fill: '#0b6b5e'}), el('text', {x: 552, y: y(i, sh.length) + 5}, `${cut(s.value, 26)} (${TYPE[s.type] || s.type})`)); });
  return h('div', {class: 'card'}, h('h2', {}, 'Connections'), h('div', {class: 'wrap'}, g));
}
async function linksTab(c, body) {
  const d = await api(`cases/${c.id}/links`), nm = i => d.sources[i];
  put(body, graph(d),
    h('div', {class: 'card'}, h('h2', {}, 'Shared identifiers'), table(['Type', 'Value', 'Confidence', 'Sources', 'Other cases', 'Places'], d.shared.map(s => [TYPE[s.type] || s.type, h('span', {class: 'mono'}, s.value), s.set_aside ? h('span', {class: 'tag'}, 'Set aside: ' + s.set_aside) : [sure(s.confidence), h('div', {}, tag(STRENGTH, s.strength))], s.sources.map(nm).join(', '), s.other_cases.join(', '), s.places.slice(0, 4).map(p => h('div', {class: 'small'}, `${p.source}, row ${p.row}, ${p.column}`))]), 'None')),
    h('div', {class: 'card'}, h('h2', {}, 'Connected groups'), d.groups.length ? d.groups.map((g, i) => h('div', {}, h('h3', {}, `Group ${i + 1}: ${g.size} identifiers across ${g.sources.length} sources`), h('p', {class: 'mono'}, g.members.slice(0, 20).map(m => m.value).join('   '), g.size > 20 ? '   and more' : ''))) : h('p', {class: 'empty'}, 'No groups yet.')));
}

const solve = (id, then) => h('button', {class: 'tiny', onclick: act(async () => { await api(`captures/${id}/window`, 'POST', {}); toast('Answer the check in the window that opens'); then(); })}, 'Open window');
async function webTab(c, body, open) {
  if (open) return captureView(c, body, open);
  const list = h('div', {class: 'card'}), found = h('div'), err = h('div');
  const f = form(async (d, el) => {
    const r = await api(`cases/${c.id}/captures`, 'POST', d);
    put(err, r.errors.length ? h('div', {class: 'note bad'}, r.errors.map(e => h('p', {}, e))) : null);
    if (r.requested.length) { el.elements.urls.value = ''; toast(cnt(r.requested.length, 'request') + ' waiting for approval'); }
    draw(true);
  }, field('Addresses', h('textarea', {name: 'urls', required: true, spellcheck: 'false'}), '(one per line)'), found, h('div', {class: 'row'}, field('Approved scope', h('input', {name: 'scope', placeholder: 'ABC.COM'}), '(domains)'), field('Purpose', h('input', {name: 'purpose', value: c.purpose}))), h('br'), h('button', {}, 'Request capture'));
  const ok = (id, yes) => act(async () => { await api(`captures/${id}/${yes ? 'approve' : 'reject'}`, 'POST', {}); draw(true); });
  const wait = h('div', {class: 'card'}), waitList = h('div');
  put(wait, h('h2', {}, 'Waiting for approval'), waitList);
  put(body, setupNote(), h('div', {class: 'card'}, h('h2', {}, 'Request a capture'), err, f), wait, list);
  api(`cases/${c.id}/found-urls`).then(u => u.length && put(found, h('p', {class: 'small'}, 'Found in this case: ', u.slice(0, 12).map(x => [h('button', {type: 'button', class: 'link', onclick: () => { const t = f.elements.urls; t.value = (t.value.trim() + '\n' + x.url).trim(); }}, x.url), '  '])))).catch(() => {});
  let last = '';
  const draw = async force => {
    const x = await api('cases/' + c.id), key = JSON.stringify(x.jobs);
    if (key === last && !force) return;
    last = key;
    const aw = x.jobs.filter(j => j.status === 'awaiting');
    wait.hidden = !aw.length;
    put(waitList, table(['Address', 'Scope', 'Requested by', ''], aw.map(j => [h('span', {class: 'mono'}, j.url), j.scope.join(', '), j.requested_by, h('div', {class: 'row'}, h('button', {class: 'tiny', onclick: ok(j.id, true)}, 'Approve'), h('button', {class: 'tiny second', onclick: ok(j.id, false)}, 'Reject'))]), ''));
    put(list, h('h2', {}, 'Captures'), table(['Address', 'Result', 'Detail', 'Approved by', 'Finished'], x.jobs.filter(j => j.status !== 'awaiting').map(j => [j.folder ? h('a', {class: 'mono', href: `#/case/${c.id}/web/${j.id}`}, j.url) : h('span', {class: 'mono'}, j.url), j.status === 'done' ? tag(OUT, j.outcome) : tag(JOB, j.status), j.status === 'done' && j.outcome === 'captcha' && can('analyst') ? h('div', {}, j.detail, h('div', {}, solve(j.id, () => draw(true)))) : j.detail || '', j.approved_by || '', when(j.finished)]), 'No captures yet.'));
  };
  await poll(async () => { await draw(); return true; }, 2000);
}

async function checkTab(c, body) {
  const res = h('div'), log = h('div', {class: 'card'});
  const M = {ok: ['Intact', 'ok'], repaired: ['Altered, repaired', 'bad'], bad_signature: ['Hash list altered', 'bad'], vault_damaged: ['Vault damaged', 'bad'], not_sealed: ['Not encrypted', 'warn'], quarantined: ['Quarantined', ''], error: ['Could not check', 'bad']};
  const draw = async () => { const a = await api(`cases/${c.id}/audit`); put(log, h('h2', {}, 'Activity log'), a.broken_at ? h('div', {class: 'note bad'}, `Entry ${a.broken_at} was changed after it was written.`) : h('p', {class: 'soft'}, `${cnt(a.total, 'entry').replace('entrys', 'entries')}, chain intact`), table(['No.', 'Time', 'Who', 'Action', 'Detail'], a.entries.map(e => [e.n, when(e.time), e.who, e.action.replaceAll('_', ' '), h('span', {class: 'mono small logdetail'}, JSON.stringify(e.detail))]), '')); };
  put(body, h('div', {class: 'card'}, h('h2', {}, 'Check the evidence'), h('button', {onclick: act(async () => {
    const r = await api(`cases/${c.id}/verify`, 'POST', {});
    put(res, h('br'), table(['Source', 'Result', 'Detail'], r.sources.map(s => [s.name, tag(M, s.state), s.problems && s.problems.length ? s.problems.map(p => h('div', {}, `${p.name}: working copy ${p.working}${p.vault ? '' : ', vault copy damaged'}. ${p.action}`)) : s.detail || (s.files ? cnt(s.files, 'file') + ' match' : '')]), 'Nothing to check yet'));
    await draw();
  })}, 'Verify all sources'), res), log);
  await draw();
}

const gb = n => n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : Math.round(n / 1e6) + ' MB';
async function modelView() {
  const m = S.model, admin = can('admin'), auto = h('section', {class: 'card'}), me = alive;
  const one = (k, title, key) => h('div', {class: 'card'}, h('h2', {}, title), form(async d => { if (key && !d.key) delete d.key; await api('model', 'POST', {mode: k, ...d}); toast('Saved'); render(); }, h('div', {class: 'stackform'},
    field('API address', h('input', {name: 'url', value: m[k].url, required: true})), field('Model name', h('input', {name: 'model', value: m[k].model, required: true})), key ? field('API key', h('input', {name: 'key', type: 'password', autocomplete: 'off', placeholder: m.cloud.key_set ? 'SAVED' : ''}), '(this session only)') : null,
    h('div', {class: 'row'}, h('button', {}, 'Save'), h('button', {type: 'button', class: 'second', onclick: act(async () => { const r = await api('model/test', 'POST', {mode: k}); toast(`${r.model} answered in ${r.seconds} s. Found in the test sentence: ${r.found.map(x => x.value).join(', ') || 'nothing'}`); })}, 'Test')))));
  const box = h('div'), seek = h('button', {type: 'button', class: 'second', onclick: act(async () => {
    const l = await api('model/find');
    put(box, l.length ? l.map(p => h('div', {class: 'row found'}, h('span', {class: 'st wht'}, h('i'), p.name), p.models.length ? p.models.map(n => h('button', {type: 'button', class: 'tiny second', onclick: act(async () => { await api('model', 'POST', {mode: 'local', url: p.url, model: n}); toast(n + ' is now used'); render(); })}, n)) : h('span', {}, 'Running, but no model is loaded'))) : h('p', {class: 'empty'}, 'No model server is running on this computer'));
  })}, 'Search this computer');
  put($('#app'), h('h1', {}, 'AI model'), admin ? auto : null, h('div', {class: 'two'}, one('local', 'Local model'), one('cloud', 'Cloud model (sends data out)', true)), admin ? h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, 'Other model servers'), seek), box) : null);
  if (!admin) return;
  let want = '';
  const draw = d => {
    const w = d.hardware, st = d.state, pick = want ? d.models.find(x => x.name === want) : {name: d.choice, bytes: d.bytes}, pc = st.total ? Math.min(100, Math.round(100 * st.done / st.total)) : 0;
    const s = select('m', d.models.map(x => [x.name, `${x.name}, ${gb(x.bytes)}${x.name === d.choice ? ', fits best' : x.fits ? '' : ', too large'}`]), pick.name); s.addEventListener('change', () => { want = s.value === d.choice ? '' : s.value; });
    put(auto, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, 'AI on this computer'), d.installed ? h('span', {class: 'tag ' + (d.alive ? 'ok' : 'warn')}, d.alive ? 'Running' : 'Not running') : null),
      h('dl', {class: 'strip thin'}, [['Processor', `${w.cores} cores`], ['Memory', gb(w.ram)], ['Graphics card', w.card ? `${w.card}, ${gb(w.vram)}` : 'None for AI'], ['Free space', gb(w.disk)], ['Model in use', d.installed || m.local.model || 'None']].map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, h('b', {}, v))))),
      st.running ? null : h('div', {class: 'row'}, field('Model', s), h('button', {disabled: !d.possible, onclick: act(async () => { draw(await api('model/auto', 'POST', want ? {model: want} : {})); poll(look, 1000); })}, d.installed ? 'Set up again' : 'Set up AI'), d.installed ? h('button', {class: 'second', onclick: act(async () => { if (confirm('Remove the model and its files from this computer?')) { await api('model/auto/remove', 'POST', {}); render(); } })}, 'Remove') : null),
      st.running && st.total && st.done < st.total ? h('div', {class: 'load2'}, h('progress', {max: 100, value: pc, 'aria-label': 'Download'}), h('b', {}, pc + '%'), h('span', {}, `${gb(st.done)} of ${gb(st.total)}`)) : null,
      st.steps.length ? h('ol', {class: 'steps gap'}, st.steps.map(x => h('li', {}, tag(STEP, x.state), h('b', {}, x.label), h('span', {class: 'd'}, x.detail)))) : null,
      st.running ? h('button', {class: 'second gap', onclick: act(async () => { await api('model/auto/stop', 'POST', {}); })}, 'Stop') : null, st.ok === false ? h('div', {class: 'note bad gap'}, h('b', {}, st.error), ' ', st.fix) : st.ok ? h('div', {class: 'note ok gap'}, 'AI is ready and linked') : null);
  };
  const look = async () => { const d = await api('model/auto'); if (me !== alive) return false; if (auto.contains(document.activeElement) && document.activeElement.tagName === 'SELECT' && !d.state.running) return false; draw(d); return d.state.running; };
  await poll(look, 1000);
}

async function setupView() {
  const box = h('div', {class: 'card'}), btn = h('button', {onclick: act(async () => { await api('setup', 'POST', {}); go(); })}, 'Install everything');
  const mark = (ok, t) => h('li', {}, h('span', {class: 'tag ' + (ok ? 'ok' : 'warn')}, ok ? 'Installed' : 'Missing'), ' ', t);
  const top = h('ul', {class: 'plain'});
  put($('#app'), h('h1', {}, 'Setup'), h('div', {class: 'card'}, top, h('br'), btn), box);
  const draw = async () => {
    const s = await api('status'), st = s.setup;
    put(top, mark(s.ready.packages, 'Excel, PDF, databases and encryption'), mark(s.ready.browser, 'Capture browser'), mark(s.ready.obscura, 'Quick browser Obscura (optional)'), mark(s.ready.ocr, 'Text in screenshots (optional)'));
    btn.disabled = st.running; btn.textContent = st.running ? 'Installing' : s.ready.packages ? 'Check and repair' : 'Install everything';
    box.hidden = !st.steps.length;
    put(box, st.ok === true ? h('div', {class: 'note ok'}, 'Setup has finished') : st.ok === false ? h('div', {class: 'note bad'}, 'Setup stopped at the step marked below') : null,
      h('ol', {class: 'steps'}, st.steps.map(x => h('li', {}, tag(STEP, x.state), h('b', {}, x.label), h('span', {class: 'd'}, x.detail + (x.seconds > 1 ? ` (${Math.round(x.seconds)} s)` : ''))))));
    return st.running;
  };
  const go = () => { clearTimeout(timer); return poll(draw, 1000); };
  await go();
}

addEventListener('hashchange', () => { window.scrollTo(0, 0); render(); });

async function creditsView() {
  const a = (t, u) => h('a', {href: u, target: '_blank', rel: 'noopener noreferrer'}, t);
  put($('#app'), h('h1', {}, 'Credits'), h('div', {class: 'card'}, table(['Material', 'Author', 'Licence'], [
    ['Chennai Central photo, sky removed', a('Arian Zwegers, MrPanyGoff', 'https://commons.wikimedia.org/wiki/File:Chennai_train_station.jpg'), a('CC BY 2.0', 'https://creativecommons.org/licenses/by/2.0/')],
    ['Madras High Court photo, cropped', a('Yoga Balaji', 'https://commons.wikimedia.org/wiki/File:Chennai_High_Court.jpg'), a('CC BY 3.0', 'https://creativecommons.org/licenses/by/3.0/')],
    ['Emblem of Tamil Nadu', 'Government of Tamil Nadu', 'Official use only'],
    ['Icons', 'Lucide', a('ISC', 'https://lucide.dev/license')],
    ['Anek Tamil typeface', 'Ek Type', a('SIL OFL 1.1', 'fonts/OFL.txt')],
    ['Network drawing', 'force-graph', a('MIT', 'vendor/force-graph-LICENSE.txt')],
    ['Quick browser Obscura', a('h4ckf0r0day', 'https://github.com/h4ckf0r0day/obscura'), 'Apache 2.0'],
    ['Charts', 'Apache ECharts', a('Apache 2.0', 'vendor/echarts-LICENSE.txt')],
    ['Sign-in and card style', 'Bedimcode, Kokonut UI', a('MIT', 'vendor/design-LICENSES.txt')]], '')));
}
