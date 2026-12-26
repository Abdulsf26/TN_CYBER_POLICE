'use strict';
const WATCH = {Started: ['Started', 'ok'], Stopped: ['Stopped', ''], Stopping: ['Stopping', 'warn'], 'Not running': ['Not running', 'bad']};
const openCards = new Set(), answered = new Set();

/* ---- what to monitor ---- */
function watchItems(ticked = S.watch.defaults) {
  const el = h('details', {class: 'fold'}, h('summary', {}, 'What to monitor'), h('div', {class: 'checks'}, S.watch.items.map(([k, t]) => h('label', {class: 'check'}, h('input', {type: 'checkbox', value: k, checked: ticked.includes(k)}), t))));
  return {el, get: () => [...el.querySelectorAll('input:checked')].map(c => c.value)};
}
const hoursField = v => h('input', {name: 'hours', value: v || 24, inputmode: 'numeric'});

/* The server reads the real state back after Start and Stop. Only that answer is shown. */
async function switchWatch(ids, on) {
  const r = await api('monitor/' + (on ? 'start' : 'stop'), 'POST', {ids});
  if (r.failed.length) throw new Error(`Could not confirm that monitoring ${on ? 'started' : 'stopped'}: ${r.failed.join(', ')}`);
  toast(on ? 'Started' : 'Stopped');
}
async function addWatch(sites, items, hours) {
  const r = await api('monitor', 'POST', {sites, items, hours});
  if (r.failed.length) throw new Error('Added, but the start could not be confirmed: ' + r.failed.join(', '));
  toast(r.added.length ? 'Started' : 'Already on the monitoring list');
}
const switchButton = (w, then) => h('button', {class: 'tiny' + (w.state === 'Stopped' ? '' : ' second'), 'aria-label': (w.state === 'Stopped' ? 'Monitor ' : 'Stop ') + w.url, onclick: act(async () => { try { await switchWatch([w.id], w.state === 'Stopped'); } finally { await then(); } })}, w.state === 'Stopped' ? 'Monitor' : 'Stop');
const lastLook = w => w.last_check ? when(w.last_check) : w.state === 'Started' ? 'Checking' : 'Never';

/* ---- the list ---- */
async function monitorView(id) {
  if (id) return watchView(id);
  const list = h('div', {class: 'stack'}), recent = h('div', {class: 'wide'}), bar = h('div', {class: 'row'});
  const full = h('input', {type: 'checkbox', checked: S.watch.full, disabled: !can('analyst')});
  full.addEventListener('change', async () => { try { await api('monitor/options', 'POST', {full: full.checked}); toast('Saved'); } catch (e) { full.checked = !full.checked; toast(e.message, true); } });
  put($('#app'), h('h1', {}, 'Monitoring'),
    h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Websites'), bar), list),
    h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Latest changes'), h('div', {class: 'row'}, S.demo && can('analyst') ? h('button', {class: 'tiny second', onclick: act(async () => { const r = await api('demo/change', 'POST', {}); toast(r.changed ? 'Practice websites changed' : 'Practice websites back to normal'); })}, 'Change the practice websites') : null, can('analyst') ? h('button', {class: 'tiny second', onclick: act(async () => { await api('alerts/seen', 'POST', {}); render(); })}, 'Mark all as seen') : null)), recent),
    h('div', {class: 'card'}, h('h2', {}, 'Export settings'), h('label', {class: 'check'}, full, 'All details in CSV and Excel')));
  let last = '';
  const draw = async () => {
    const d = await api('monitor'), key = JSON.stringify(d);
    if (key === last) return;
    last = key;
    const on = d.list.some(w => w.state !== 'Stopped'), off = d.list.some(w => w.state === 'Stopped');
    put(bar, d.list.length ? [can('analyst') && off ? h('button', {class: 'tiny', onclick: act(async () => { try { await switchWatch(null, true); } finally { await draw(); } })}, 'Monitor all') : null, can('analyst') && on ? h('button', {class: 'tiny second', onclick: act(async () => { try { await switchWatch(null, false); } finally { await draw(); } })}, 'Stop all') : null, save('monitor/export.csv', 'monitoring.csv', 'Export CSV'), save('monitor/export.xlsx', 'monitoring.xlsx', 'Export Excel')] : null);
    put(list, table(['Website', 'URL', 'State', 'Last check', 'Changes', ''], d.list.map(w => [w.name, mono(w.url), h('div', {}, tag(WATCH, w.state), w.problem ? h('div', {class: 'small'}, w.problem) : null), lastLook(w), w.new ? h('span', {class: 'tag bad'}, `${w.changes} (${w.new} new)`) : w.changes,
      h('div', {class: 'row tight'}, can('analyst') ? switchButton(w, draw) : null, save(`monitor/export.csv?id=${w.id}`, w.url.replace(/^https?:\/\//, '').replace(/[^\w.-]+/g, '_') + '.csv', 'Export'), h('a', {class: 'btn tiny second', href: '#/monitor/' + w.id, 'aria-label': 'View ' + w.url}, 'View'))]), 'No websites yet'));
    put(recent, alertTable(d.alerts, true));
  };
  await poll(async () => { await draw(); return true; }, 3000);
}

/* ---- one website ---- */
async function watchView(id) {
  const top = h('div'), now = h('div'), log = h('div'), w0 = await api('monitor/' + id), it = watchItems(w0.items), hours = hoursField(w0.hours);
  put($('#app'), h('p', {class: 'crumb'}, h('a', {href: '#/monitor'}, 'Monitoring')), h('h1', {}, w0.name), h('p', {class: 'mono soft'}, w0.url), top,
    can('analyst') ? h('div', {class: 'card'}, h('h2', {}, 'Settings for this website'), it.el, h('div', {class: 'row'}, field('Check every', hours, '(hours)'), h('button', {onclick: act(async () => { await api(`monitor/${id}/settings`, 'POST', {items: it.get(), hours: hours.value}); toast('Saved'); last = ''; await draw(); })}, 'Save settings'))) : null, now, log);
  let last = '';
  const draw = async () => {
    const w = await api('monitor/' + id), key = JSON.stringify(w), n = w.now || {}, f = w.first || {}, val = v => Array.isArray(v) ? v.join(', ') : v == null ? '' : String(v);
    if (key === last) return;
    last = key;
    put(top, h('div', {class: 'card'}, h('div', {class: 'row between'}, h('div', {class: 'row'}, tag(WATCH, w.state), h('span', {class: 'small'}, 'Last check: ' + lastLook(w)), w.next_check && w.last_check ? h('span', {class: 'small soft'}, 'Next: ' + when(w.next_check)) : null),
      h('div', {class: 'row'}, can('analyst') ? [switchButton(w, draw), w.state === 'Started' ? h('button', {class: 'tiny second', onclick: act(async () => {
        const before = (await api('monitor/' + id)).last_check; await api(`monitor/${id}/check`, 'POST', {}); toast('Checking');
        for (let i = 0; i < 200 && location.hash === '#/monitor/' + id; i++) { await new Promise(z => setTimeout(z, 1500)); const x = await api('monitor/' + id); if (x.last_check !== before) { toast('Checked'); break; } if (x.problem || x.state !== 'Started') break; }
        await draw();
      })}, 'Check now') : null] : null, save(`monitor/export.csv?id=${id}`, 'monitoring.csv', 'Export CSV'), save(`monitor/export.xlsx?id=${id}`, 'monitoring.xlsx', 'Export Excel'), h('a', {class: 'btn tiny second', href: `#/case/${w.case_id}/sites/${w.site_id}`}, 'Open the analysis'),
        can('analyst') ? h('button', {class: 'tiny second', onclick: act(async () => { if (!confirm('Take this website off the monitoring list? Its recorded changes are kept with the case.')) return; await api(`monitor/${id}/remove`, 'POST', {}); toast('Removed'); location.hash = '#/monitor'; })}, 'Remove from the list') : null)), w.problem ? h('div', {class: 'note warn gap'}, w.problem) : null));
    const keys = w.details.filter(([, k]) => k && (val(n[k]) || val(f[k])) && !['text_added', 'text_removed', 'capture', 'screenshot_sha256'].includes(k));
    put(now, h('div', {class: 'card'}, h('h2', {}, 'Then and now'), h('div', {class: 'wide'}, table(['', `First check${f.time ? ', ' + when(f.time) : ''}`, `Latest check${n.time ? ', ' + when(n.time) : ''}`], keys.map(([t, k]) => [h('b', {}, t), val(f[k]), val(n[k]) !== val(f[k]) ? h('mark', {}, val(n[k]) || 'None') : val(n[k])]), 'Not checked yet'))));
    put(log, h('div', {class: 'card'}, h('h2', {}, 'Changes'), w.alerts.length ? w.alerts.map(a => h('div', {class: 'change'}, h('div', {class: 'row between'}, h('b', {}, a.kind), h('span', {class: 'row'}, tag(LEVEL, a.level), h('span', {class: 'small soft'}, when(a.time)))), rows([['Before', a.old], ['After', a.new], ['Text added', a.detail.text_added], ['Text removed', a.detail.text_removed], ['IP at that time', val(a.detail.ips)], ['Seen by', a.seen]]), a.detail.capture ? h('a', {class: 'small', href: `#/case/${a.case_id}/web/${a.detail.capture}`}, 'Open the saved page and screenshot') : null)) : h('p', {class: 'empty'}, 'No changes')));
  };
  await poll(async () => { await draw(); return true; }, 3000);
}
const alertTable = (l, full) => table([...(full ? ['Website'] : []), 'Time', 'Change', 'Level', 'Before', 'After', 'Seen'], l.map(a => [...(full ? [h('a', {href: a.watch ? '#/monitor/' + a.watch : `#/case/${a.case_id}/sites/${a.site_id}`}, a.url)] : []), when(a.time), a.kind, tag(LEVEL, a.level), a.old, a.new, a.seen || (full && can('analyst') ? h('button', {class: 'tiny second', onclick: act(async () => { await api('alerts/seen', 'POST', {id: a.id}); render(); })}, 'Mark as seen') : 'No')]), 'No changes');

/* The monitoring card on a website's analysis page. */
function watchCard(s, reload) {
  if (s.watch) return h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Monitoring'), h('div', {class: 'row'}, tag(WATCH, s.watch.state), can('analyst') ? switchButton(s.watch, reload) : null, h('a', {class: 'btn tiny second', href: '#/monitor/' + s.watch.id}, 'View'))), alertTable(s.alerts, false));
  const it = watchItems(), hours = hoursField();
  return h('div', {class: 'card'}, h('h2', {}, 'Monitoring'), can('analyst') ? [h('p', {class: 'soft'}, 'Not monitored'), it.el, h('div', {class: 'row'}, field('Check every', hours, '(hours)'), h('button', {onclick: act(async () => { await addWatch([s.id], it.get(), hours.value); await reload(); })}, 'Add to monitoring'))] : h('p', {class: 'empty'}, 'Not on the monitoring list.'));
}

/* ---- results as boxes ---- */
function resultBoxes(r) {
  const el = h('div', {class: 'gap'});
  const load = async () => {
    const d = await api(`runs/${r.id}/results`), c = d.sites, fig = (n, t, cls = '') => h('div', {class: 'fig ' + cls}, h('b', {}, n), t);
    if (!c.length) return put(el, h('p', {class: 'empty'}, 'No website was analysed in this run.'));
    const at = l => c.filter(s => s.score && s.score.level === l).length;
    put(el, h('h3', {}, 'Results'), h('div', {class: 'figs'}, fig(c.length, c.length === 1 ? 'website' : 'websites'), fig(at('Critical') + at('High'), 'critical or high risk', 'bad'), fig(at('Medium'), 'medium risk', 'warn'), fig(at('Low'), 'low risk', 'ok'), fig(c.filter(s => s.verification === 'Pending').length, 'to be verified by a person')),
      h('div', {class: 'boxes'}, c.map(s => {
        const g = Object.fromEntries(s.record), d2 = h('details', {open: openCards.has(s.id)}, h('summary', {}, 'All details'), rows(s.record));
        d2.addEventListener('toggle', () => d2.open ? openCards.add(s.id) : openCards.delete(s.id));
        return h('article', {class: 'box ' + (s.score ? s.score.level.toLowerCase() : '')}, h('div', {class: 'pic'}, s.shot ? picture(`captures/${s.shot}/file?name=screenshot.png`, {alt: 'WEBSITE_SCREENSHOT ' + s.url}) : h('span', {class: 'soft small'}, s.reason || 'No screenshot')),
          h('h4', {}, h('a', {href: `#/case/${s.case_id}/sites/${s.id}`}, s.url)), h('div', {class: 'row tight'}, s.score ? tag(LEVEL, s.score.level) : null, s.score ? h('span', {class: 'small'}, `score ${s.score.percent}`) : null, standing(s.status)),
          rows([['Type', s.type || 'Not classified'], ['IP and hosting', s.ip], ['Payment', s.payment], ['Red flags', s.flags.length ? s.flags.slice(0, 3).join('; ') + (s.flags.length > 3 ? ` and ${s.flags.length - 3} more` : '') : 'None'], ['Action', s.action], ['Verification', tag(HUMAN, s.verification)]]), d2);
      })), c.some(s => s.flag && s.flag.state === 'waiting') ? h('div', {class: 'ask danger'}, h('div', {class: 'row between'}, h('h3', {}, `${cnt(c.filter(s => s.flag && s.flag.state === 'waiting').length, 'dangerous website')} moved to the flagged list. Generate notices?`), h('a', {class: 'btn', href: '#/flagged'}, 'Decide now'))) : null, r.complaint_id ? askWatch(r, c, load) : null);
  };
  load().catch(e => put(el, h('div', {class: 'note bad'}, e.message)));
  return el;
}

/* After a single complaint the person decides about monitoring. */
function askWatch(r, sites, reload) {
  const left = sites.filter(s => !s.watch);
  if (!can('analyst') || answered.has(r.id)) return null;
  if (!left.length) return h('div', {class: 'note ok gap'}, 'Monitored. ', h('a', {href: '#/monitor'}, 'Open'));
  const picks = left.map(s => h('label', {class: 'check'}, h('input', {type: 'checkbox', value: s.id, checked: !s.benign}), s.url)), it = watchItems(), hours = hoursField();
  const el = h('div', {class: 'ask'}, h('h3', {}, 'Add to monitoring?'), picks, it.el, h('div', {class: 'row'}, field('Check every', hours, '(hours)'), h('button', {onclick: act(async () => {
    const ids = picks.map(p => p.querySelector('input')).filter(x => x.checked).map(x => +x.value);
    if (!ids.length) throw new Error('Tick at least one website.');
    await addWatch(ids, it.get(), hours.value); await reload();
  })}, 'Add to monitoring'), h('button', {class: 'second', onclick: () => { answered.add(r.id); el.remove(); }}, 'No')));
  return el;
}
