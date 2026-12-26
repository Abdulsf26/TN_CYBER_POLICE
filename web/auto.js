'use strict';
const RUN = {queued: ['Queued', 'info'], running: ['Working', 'info'], done: ['Finished', 'ok'], warnings: ['Finished with warnings', 'warn'], failed: ['Failed', 'bad'], cancelled: ['Cancelled', '']};
const LEVEL = {Low: ['Low', 'ok'], Medium: ['Medium', 'warn'], High: ['High', 'bad'], Critical: ['Critical', 'crit']};
const HUMAN = {Pending: ['Pending', 'warn'], Confirmed: ['Confirmed', 'ok'], Rejected: ['Rejected', '']};
const KNOWN = {New: ['NEW', 'new'], 'Previously Reported': ['PREVIOUSLY REPORTED', 'rep'], Blacklisted: ['BLACKLISTED', 'blk'], 'Under Monitoring': ['UNDER MONITORING', 'mon'], 'Previously Actioned': ['PREVIOUSLY ACTIONED', 'act'], 'Whitelisted or Benign': ['WHITELISTED OR BENIGN', 'wht']};
const standing = k => k ? h('span', {class: 'st ' + (KNOWN[k] || ['', 'none'])[1]}, h('i', {'aria-hidden': 'true'}), (KNOWN[k] || [k])[0]) : null;
const LIST = {blacklisted: 'Blacklisted', reported: 'Previously Reported', suspected: 'Previously Reported', monitoring: 'Under Monitoring', actioned: 'Previously Actioned', whitelisted: 'Whitelisted or Benign'};
const entryStatus = k => k === 'suspected' ? h('span', {}, standing('Previously Reported'), ' (SUSPECTED)') : standing(LIST[k] || k);
const standings = l => { const n = Object.keys(KNOWN).map(k => [k, l.filter(s => { const p = s.profile || s, it = p.intel || {}; return (it.status || s.status) === k; }).length]); return h('ul', {class: 'standings'}, n.map(([k, c]) => h('li', {class: `${(KNOWN[k] || [])[1] || ''} ${c ? '' : 'zero'}`}, h('b', {}, c), h('span', {}, (KNOWN[k] || [k])[0])))); };
const can = r => ['viewer', 'analyst', 'admin'].indexOf(S.user.role) >= ['viewer', 'analyst', 'admin'].indexOf(r);
const mono = t => h('span', {class: 'mono'}, t);
const rows = (list) => h('dl', {}, list.filter(([, v]) => v != null && v !== '').map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));

/* ---- choosing what is needed ---- */

/* ---- files behind sign-in ---- */
async function blob(path) {
  const r = await fetch('api/' + path, {headers: {'X-App': 'patrol', 'X-Token': TOKEN.get()}});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || 'The file could not be read.');
  return r.blob();
}
const save = (path, name, text, cls = 'tiny second') => h('button', {class: cls, type: 'button', onclick: act(async () => {
  const u = URL.createObjectURL(await blob(path)), a = h('a', {href: u, download: name}); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 60000);
})}, text);
const picture = (path, props) => { const i = h('img', props); blob(path).then(b => { i.src = URL.createObjectURL(b); i.onload = () => URL.revokeObjectURL(i.src); }).catch(() => i.replaceWith(h('p', {class: 'empty'}, 'The image could not be read.'))); return i; };

/* ---- runs ---- */
const SHORT = {outputs: 'Files', extract: 'Find', capture: 'Capture', domain: 'Domain', refs: 'References', intel: 'Lists', infra: 'Links', payment: 'Payment', risk: 'Risk', classify: 'Type', notice: 'Flag', monitor: 'Watch', zip: 'ZIP', pdf: 'PDF', txt: 'TXT', xlsx: 'Excel', csv: 'CSV'};
/* The way of a run from left to right. Only the piece in work moves; it keeps its place when the line is drawn again. */
function track(steps, now, done, all) {
  const l = steps.filter(s => s.state !== 'skipped'), at = now ? l.indexOf(now) : -1;
  const line = h('ol', {class: 'track', 'aria-hidden': 'true'}, l.map((s, i) => { const li = h('li', {class: s.state === 'ok' ? 'done' : s.state === 'error' ? 'bad' : i === at ? 'now' : ''}, h('i'), h('span', {}, SHORT[s.key] || s.key)); if (i === at) li.style.setProperty('--at', `-${Date.now() % 1400}ms`); return li; }));
  return [h('div', {class: 'say', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': String(all), 'aria-valuenow': String(done), 'aria-label': now ? now.label : 'Waiting'}, h('b', {}, now ? now.label : 'Waiting'), h('span', {}, now ? now.detail : ''), h('b', {class: 'of'}, `${done} / ${all}`)), line];
}
/* One run watched step by step. The panel is kept while the card round it is drawn again. */
const watched = new Map();
function livePanel(r) {
  const busy = r.status === 'queued' || r.status === 'running', had = watched.get(r.id);
  if (had && had.me === alive) { if (!busy) had.last(); return had.el; }
  const log = h('ol', {class: 'livelog', tabindex: '0', role: 'log', 'aria-label': 'Steps of this run'}), pics = h('div', {class: 'livepics'}), big = h('div', {class: 'livebig'}, h('p', {class: 'empty'}, busy ? 'Pictures appear here as soon as they are taken' : 'No picture')), seen = new Set(), me = alive;
  const el = h('div', {class: 'live'}, h('div', {}, log), h('div', {}, big, pics));
  let after = 0, pinned = false, end = !busy;
  const show = e => { put(big, h('p', {class: 'small'}, `${e.of ? e.of + ': ' : ''}${e.text}`), picture(`runs/${r.id}/live/${e.sha256}`, {class: 'shot', alt: `SCREENSHOT ${e.of || ''}`}), h('p', {class: 'small mono'}, 'SHA-256 ' + e.sha256)); pics.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.sha === e.sha256)); };
  const load = async () => {
    const d = await api(`runs/${r.id}/live?after=${after}`), low = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    for (const e of d.events) {
      after = Math.max(after, e.n);
      log.querySelectorAll('.busy').forEach(x => { if (x.dataset.of === (e.of || '')) x.classList.replace('busy', 'past'); });
      log.append(h('li', {class: e.state + (e.stage === 'step' ? ' step' : ''), 'data-of': e.of || ''}, h('time', {}, new Date(e.time).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false})), h('span', {}, e.of ? h('b', {}, e.of + ' ') : null, e.text)));
      if (e.pic && e.sha256 && !seen.has(e.sha256)) {
        seen.add(e.sha256);
        pics.append(h('button', {type: 'button', 'data-sha': e.sha256, title: e.text, 'aria-label': `${e.of || ''} ${e.text}`, onclick: () => { pinned = true; show(e); }}, picture(`runs/${r.id}/live/${e.sha256}`, {alt: ''})));
        if (!pinned) show(e);
      }
    }
    if (d.events.length && low) log.scrollTop = log.scrollHeight;
    if (!log.children.length && end) el.hidden = true;
  };
  const go = async () => { if (me !== alive) return watched.delete(r.id); try { await load(); } catch { /* the next look comes soon */ } if (!end) setTimeout(go, 900); };
  watched.set(r.id, {el, me, last: () => { if (!end) { end = true; setTimeout(() => load().catch(() => {}), 300); } }});
  go();
  return el;
}
function runCard(r, open, newest) {
  const busy = r.status === 'queued' || r.status === 'running', check = h('div'), now = r.steps.find(s => s.state === 'running');
  const done = r.steps.filter(s => ['ok', 'error'].includes(s.state)).length, all = r.steps.filter(s => s.state !== 'skipped').length;
  const files = r.outputs || [], pack = files.find(f => f.name.endsWith('.zip')), get = f => save(`runs/${r.id}/file?name=` + encodeURIComponent(f.name), f.name, 'Download');
  const number = r.ticket || r.ref, head = [r.title, number ? ', complaint ' + number : ''];
  if (!busy && !open) return h('details', {class: 'fold run'}, h('summary', {}, h('span', {class: 'runline'}, h('b', {}, head), h('span', {class: 'soft'}, when(r.created)), tag(RUN, r.status))), runCard(r, true, false));
  return h('div', {class: 'card run'}, h('div', {class: 'row between'}, h('h2', {}, h('a', {href: '#/case/' + r.case_id + '/run'}, r.title), number ? ', complaint ' + number : ''), h('div', {class: 'row'}, tag(RUN, r.status), busy && can('analyst') ? h('button', {class: 'tiny second', onclick: act(async () => { await api(`runs/${r.id}/cancel`, 'POST', {}); toast('Cancelling'); })}, 'Cancel') : null)),
    h('p', {class: 'small soft'}, `Started by ${r.who}, ${when(r.created)}`),
    busy ? track(r.steps, now, done, all) : null,
    r.options && r.options.live && (busy || newest) ? h('details', {open: true, class: 'livebox'}, h('summary', {}, busy ? 'What is happening now' : 'What was done'), livePanel(r)) : null,
    files.length ? [h('h3', {}, 'Result files'), pack ? h('div', {class: 'pack'}, h('div', {}, h('b', {}, pack.name), h('span', {class: 'small'}, `${size(pack.size)}, everything of this run in one file`)), save(`runs/${r.id}/file?name=` + encodeURIComponent(pack.name), pack.name, 'Download ZIP', '')) : null,
      h('details', {open: !pack}, h('summary', {}, pack ? 'Single files and hashes' : 'Files and hashes'), table(['File', 'Size', 'SHA-256', ''], files.map(f => [f.name, size(f.size), shaButton(f.sha256), get(f)]), '')),
      h('div', {class: 'row'}, h('button', {class: 'tiny second', onclick: act(async () => {
        const v = await api(`runs/${r.id}/verify`, 'POST', {}), good = v.signature && v.files.every(f => f.ok);
        put(check, h('div', {class: 'note ' + (good ? 'ok' : 'bad')}, good ? `${v.files.length} files unchanged, signature valid` : `${v.signature ? 'The signature is valid.' : 'The signature is NOT valid.'} ${v.files.filter(f => !f.ok).map(f => f.name + ': ' + f.state).join('. ')}`));
      })}, 'Verify hashes and signature'), save(`runs/${r.id}/file?name=SHA256SUMS.txt`, 'SHA256SUMS.txt', 'Hash list'), save(`runs/${r.id}/file?name=SHA256SUMS.txt.sig`, 'SHA256SUMS.txt.sig', 'Signature')), check] : null,
    !busy && r.status !== 'failed' && r.status !== 'cancelled' && r.steps.some(s => s.key !== 'monitor' && s.state === 'ok') ? newest ? resultBoxes(r) : null : null,
    h('details', {open: busy || r.status === 'warnings' || r.status === 'failed'}, h('summary', {}, 'Steps'), h('ol', {class: 'steps'}, r.steps.map(s => h('li', {}, tag(STEP, s.state), h('b', {}, s.label), h('span', {class: 'd'}, s.detail))))));
}
async function runList(el, query, empty, limit = 20, keep = () => true, ended = null) {
  let last = '';
  await poll(async () => {
    const l = (await api('runs?' + query)).filter(keep).slice(0, limit), key = JSON.stringify(l), done = new Set();
    if (key !== last) { last = key; const seen = new Map([...el.querySelectorAll('[data-run]')].map(d => [d.dataset.run, d])); put(el, l.length ? l.map((r, i) => { const old = seen.get(String(r.id)), who = r.case_id + '/' + r.complaint_id, ended = !['queued', 'running'].includes(r.status), newest = ended && !done.has(who); if (ended) done.add(who); const sig = JSON.stringify(r) + newest; if (old && old.sig === sig) return old; const w = h('div', {'data-run': String(r.id)}, runCard(r, i === 0, newest)); w.sig = sig; return w; }) : h('p', {class: 'empty'}, empty)); if (ended && l.length && !['queued', 'running'].includes(l[0].status)) ended(); }
    return true;
  }, 1500);
}

/* Import, extract, automate, results: one file from left to right. Every step and every result file, nothing to choose. */
const FLOW = ['Import', 'Extract', 'Automate', 'Results'];
const flow = at => h('ol', {class: 'flow', 'aria-label': 'Progress'}, FLOW.map((t, i) => h('li', {class: i < at ? 'done' : i === at ? 'now' : '', 'aria-current': i === at ? 'step' : null}, h('i', {'aria-hidden': 'true'}, i < at ? icon('check') : i + 1), t)));
const everything = () => ({...Object.fromEntries([...S.stages, ...S.outputs].map(([k]) => [k, true])), mode: 'rules', reuse: true});
/* the run that counts: a cancelled repeat does not hide the result before it */
const shown = l => l.find(r => r.status !== 'cancelled') || l[0];
const WAYS = {file: ['Complaint file', 'table-2'], complaint: ['One complaint', 'square-pen'], website: ['One website', 'globe']};
const automateView = id => !id || WAYS[id] ? automateStart(id || 'file') : automateFile(id);
async function automateStart(way) {
  const me = alive, [runs, list, opened] = await Promise.all([api('runs'), api('cases'), api('runner')]);
  if (me !== alive) return;
  const of = Object.fromEntries(list.map(c => [c.id, c])), files = runs.filter(r => !r.complaint_id), last = [...new Set(files.map(r => r.case_id))].map(k => shown(files.filter(r => r.case_id === k)));
  const waiting = runs.filter(r => r.status === 'queued');
  const box = dropFile('Choose the complaint file', 'or drop it here. Excel or CSV', async f => {
    box.busy('Importing', f.name);
    try {
      const r = await api('complaints/file?name=' + encodeURIComponent(f.name), 'PUT', f);
      if (me !== alive) return;
      if (!r.new) toast(`All ${r.total} complaints were already there. This is their case`); else if (r.total > r.new) toast(`${r.total - r.new} complaints were already there and are left out`);
      location.hash = '#/automate/' + r.case;
    } catch (e) { box.wrong(e.message); }
  });
  /* everything that was started, each case once, the newest first */
  const work = [...last.map(r => ({time: r.created, name: r.title, kind: (of[r.case_id] || {}).complaints ? 'Complaints' : 'Website', n: (of[r.case_id] || {}).sites, state: tag(RUN, r.status), open: () => location.hash = '#/automate/' + r.case_id})),
    ...runs.filter(r => r.complaint_id).map(r => ({time: r.created, name: r.ticket || r.ref || r.title, kind: 'One complaint', n: 0, state: tag(RUN, r.status), open: () => location.hash = `#/case/${r.case_id}/complaints/${r.complaint_id}`})),
    ...opened.map(x => ({time: x.created, name: bare(x.url), kind: 'Saved only', n: 1, state: x.status === 'done' ? tag(OUT, x.outcome) : tag(RUNSTATE, x.status), open: b => x.status === 'done' ? openSheet(() => runnerCard(x), b) : location.hash = '#/runner/' + x.id}))].sort((a, b) => b.time.localeCompare(a.time));
  let n = 12; const past = h('div'), draw = () => {
    const l = work.slice(0, n), t = l.length ? table(['Name', 'Kind', 'Websites', 'State', 'Started', ''], l.map(x => [h('b', {}, x.name), x.kind, some(x.n), x.state, when(x.time), h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Open ' + x.name}, icon('chevron-right'))]), '') : h('p', {class: 'empty'}, 'Nothing was started yet');
    if (l.length) { t.classList.add('grid2'); [...t.querySelectorAll('tbody tr')].forEach((tr, i) => { ['', 'Kind', 'Websites', 'State', 'Started'].forEach((x, k) => { if (x) tr.cells[k].dataset.l = x; }); tr.addEventListener('click', () => l[i].open(tr.querySelector('button'))); }); }
    put(past, t, work.length > n ? h('button', {class: 'second gap', onclick: () => { n += 40; draw(); }}, `Show more (${work.length - n})`) : null);
  }; draw();
  const inside = {file: () => [box.el, S.demo ? h('p', {class: 'center'}, h('button', {class: 'link', type: 'button', onclick: act(async () => { const c = await api('demo', 'POST', {kind: 'ncrp'}); location.hash = '#/automate/' + c.id; })}, 'Use the practice file')) : null, fileColumns()], complaint: byHand, website: () => byWebsite(list)};
  put($('#app'), h('h1', {}, 'Automate'), setupNote(), can('analyst') ? h('div', {class: 'card intake'}, h('nav', {class: 'ways', 'aria-label': 'What to start with'}, Object.entries(WAYS).map(([k, [t, i]]) => h('a', {href: '#/automate/' + k, 'aria-current': k === way ? 'page' : null}, icon(i), t))), inside[way]()) : h('div', {class: 'note'}, 'View only'),
    h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Started before'), waiting.length > 1 && can('analyst') ? h('button', {class: 'second', onclick: act(async () => { for (const r of waiting) await api(`runs/${r.id}/cancel`, 'POST', {}).catch(() => 0); toast('Waiting runs cancelled'); render(); })}, `Cancel ${waiting.length} waiting`) : null), past));
}
async function automateFile(id) {
  const me = alive, top = h('div'), out = h('div'), below = h('div'), c = await api('cases/' + id);
  if (me !== alive) return;
  put($('#app'), h('p', {class: 'crumb'}, h('a', {href: '#/automate'}, 'Automate')), h('div', {class: 'row between head'}, h('h1', {}, c.title), h('a', {class: 'btn second', href: '#/automate'}, 'Start another')), setupNote(), h('div', {class: 'card'}, top, out), below);
  /* 1: the file is read */
  const src = async () => (await api('cases/' + id)).sources.filter(s => s.kind !== 'capture');
  let l = c.sources.filter(s => s.kind !== 'capture');
  while (l.some(s => s.status === 'processing')) {
    const s = l.find(x => x.status === 'processing'), now = s.steps.find(x => x.state === 'running') || s.steps.find(x => x.state === 'waiting');
    put(top, flow(1)); put(out, h('div', {class: 'reading', role: 'status'}, h('b', {}, now ? now.label || now.name : 'Reading'), h('span', {}, s.name)));
    await new Promise(z => setTimeout(z, 600)); if (me !== alive) return;
    l = await src(); if (me !== alive) return;
  }
  const bad = l.find(s => ['invalid', 'quarantined', 'failed'].includes(s.status));
  if (bad && !l.some(s => s.status === 'processed')) { put(top, flow(1)); return put(out, h('div', {class: 'note bad'}, `${bad.name} was not accepted. ${(bad.steps.find(x => x.state === 'error') || {}).detail || ''}`), h('a', {class: 'btn', href: '#/automate'}, 'Choose another file')); }
  /* 2: what the file holds */
  const runs = async () => (await api('runs?case=' + id)).filter(r => !r.complaint_id);
  const [f, all, hosts] = [can('analyst') ? await api(`cases/${id}/found`, 'POST', {}) : null, (await api('complaints?case=' + id)).rows.reverse(), Object.fromEntries((await api(`cases/${id}/complaints`)).map(x => [x.id, x.sites]))];
  if (me !== alive) return;
  const n = f ? f.types : Object.fromEntries(c.types.map(x => [x.type, x.u])), sites = f ? f.sites : (await api(`cases/${id}/sites`)).sites.length;
  const figures = h('dl', {class: 'found'}, [['Complaints', all.length], ['Websites', sites], ['Phone numbers', n.phone], ['UPI IDs', n.upi], ['Bank accounts', n.bank_account], ['Social accounts', n.social], ['Emails', n.email], ['Crypto wallets', n.crypto_wallet]].filter(([, v]) => v).map(([t, v]) => h('div', {}, h('dt', {}, t), h('dd', {}, v))));
  const list = all.length ? cardTable(['Complaint / ticket number', 'Date', 'Category', 'Websites found'], all, x => [h('a', {class: 'nb', href: `#/case/${x.case_id}/complaints/${x.id}`}, x.ticket || x.ref), h('span', {class: 'nb'}, x.date && /^\d{4}-/.test(x.date) ? day(x.date) : x.date || some(0)), shortType([x.category || 'Not given', 0])[0], hosts[x.id] ? h('span', {class: 'hosts'}, [...new Set(hosts[x.id].split(', '))].map(mono)) : some(0)], complaintInside, '') : null;
  /* 3 and 4: one button, then the run and its results */
  const name = h('input', {name: 'title', maxlength: 200, placeholder: c.title.toUpperCase(), autocomplete: 'off'});
  const start = () => act(async () => { const t = name.value.trim(); if (t && t !== c.title) { await api(`cases/${id}/title`, 'POST', {title: t}); c.title = t; $('#app h1').textContent = t; } await api('automate', 'POST', {targets: [{case: id}], options: everything()}); await show(); });
  const show = async () => {
    const r = shown(await runs()); if (me !== alive) return;
    const over = r && !['queued', 'running'].includes(r.status), again = r && ['failed', 'cancelled'].includes(r.status), el = h('div');
    put(top, flow(!r ? 2 : over && !again ? 4 : 2));
    if (!r) {
      put(out, figures, !can('analyst') ? null : sites ? h('div', {class: 'golast'}, field('Case name', name, '(optional)'), h('button', {class: 'big', onclick: start()}, icon('zap'), 'Automate all')) : h('div', {class: 'note warn'}, 'No website was found in this file'));
      return put(below, list ? h('div', {class: 'card'}, h('h2', {}, 'Extracted complaints'), list) : null);
    }
    put(out, figures, over && can('analyst') ? h('div', {class: 'golast'}, h('button', {class: again ? 'big' : 'second', onclick: start()}, icon('rotate-ccw'), again ? 'Continue' : 'Run again'), h('a', {class: 'btn second', href: '#/case/' + id}, 'Open case')) : null);
    const before = r.status === 'queued' ? (await api('runs')).filter(x => x.id < r.id && ['queued', 'running'].includes(x.status)).length : 0; if (me !== alive) return;
    put(below, before ? h('div', {class: 'note'}, `${cnt(before, 'run')} before this one. `, h('a', {href: '#/automate'}, 'Show')) : null, el, list ? h('details', {class: 'card fold2'}, h('summary', {}, 'Extracted complaints'), list) : null);
    await runList(el, 'case=' + id, '', 1, x => x.id === r.id, over ? null : render);  // finished or cancelled: the page shows its next button
  };
  await show();
}

/* the next button of one complaint: start, go on after a stop, or once more */
function nextStep(target, r, judged) {
  if (!can('analyst') || r && ['queued', 'running'].includes(r.status)) return null;
  const again = r && ['failed', 'cancelled'].includes(r.status);
  return h('button', {class: (r || judged) && !again ? 'second' : 'big', onclick: act(async () => { await api('automate', 'POST', {targets: [target], options: everything()}); render(); })}, icon(r || judged ? 'rotate-ccw' : 'zap'), again ? 'Continue' : r || judged ? 'Run again' : 'Automate');
}
/* ---- complaints ---- */
async function complaintsTab(c, body, id) {
  if (id) return complaintView(c, body, id);
  const l = (await api('complaints?case=' + c.id)).rows;
  put(body, h('h2', {}, cnt(l.length, 'complaint')), complaintTable(l));
}
const flagPc = s => s.flag_percent != null ? s.flag_percent : s.applicable ? Math.round(100 * s.flags / s.applicable) : 0;
/* the score of one website: two figures that answer two questions, then where the points come from */
const scoreParts = (s, groups) => s.groups ? table(['Part', 'Red flags', 'Share', 'Points'], Object.entries(s.groups).map(([g, x]) => [groups[g] || g, `${x.flags} of ${x.applicable}`, x.flag_percent + '%', x.points]), '') : null;
/* one website as a card: picture, reasons, facts */
async function siteInside(cid, x) {
  const s = await api('sites/' + x.id), p = s.profile || {}, cap = p.capture, info = p.domain_info || {}, reg = info.registration || {}, hits = (p.flags || []).filter(f => f.state === 'hit').sort((a, b) => b.weight - a.weight), name = x.host || x.url;
  if (!s.analysed) return {title: name, sub: 'Not analysed yet', body: h('p', {class: 'empty'}, 'Run the case first'), acts: h('a', {class: 'btn', href: `#/automate/${cid}`}, 'Run')};
  return {title: name, sub: x.type, body: [cap && cap.screenshot_sha256 ? h('div', {class: 'sheetpic'}, picture(`captures/${cap.job}/file?name=screenshot.png`, {alt: 'WEBSITE_SCREENSHOT ' + s.url})) : h('div', {class: 'note'}, cap ? cap.detail : 'Not captured yet'),
    facts([['Risk', x.score ? h('span', {class: 'risk ' + x.score.level.toLowerCase()}, h('b', {}, x.score.percent), h('span', {}, x.score.level)) : ''], ['Red flags', x.score ? `${x.score.flags} of ${x.score.applicable}` : ''], ['Status', standing(x.status) || 'Not listed'], ['Officer', (HUMAN[x.verification] || [x.verification])[0]], ['Registered', reg.created ? day(reg.created) : 'Unknown'], ['Registrar', reg.registrar], ['Server', (info.ips || []).map(i => [i.ip, i.owner || i.org, i.country].filter(Boolean).join(', ')).slice(0, 2).join('; ')], ['Payment', p.payment && p.payment.present ? p.payment.modes.join(', ') : 'None seen'], ['Complaints', (x.complaints || []).slice(0, 4).join(', ')]]),
    hits.length ? part('Main red flags', h('ul', {class: 'why'}, hits.slice(0, 4).map(f => h('li', {}, h('b', {}, f.label), h('span', {}, f.reason))))) : null],
    acts: [h('a', {class: 'btn', href: `#/case/${cid}/sites/${x.id}`}, 'Website details'), cap && s.copy ? localButton(cap.job, name) : null]};
}
const siteTable = (cid, l, empty) => cardTable(['Website', 'Risk', 'Type', 'Status', 'Action'], [...l].sort((a, b) => ((b.score || {}).percent || 0) - ((a.score || {}).percent || 0)), s => [h('a', {href: `#/case/${cid}/sites/${s.id}`}, bare(s.url)), s.score ? h('span', {class: 'risk ' + s.score.level.toLowerCase()}, h('b', {}, s.score.percent), h('span', {}, s.score.level)) : some(0), (s.type || 'Not analysed').replace(/ website$/, ''), standing(s.status) || some(0), s.action || some(0)], x => siteInside(cid, x), empty);
async function complaintView(c, body, id) {
  const me = alive, [x, linked, runs] = await Promise.all([api('complaints/' + id), linkedCard(id), api('runs?complaint=' + id)]), el = h('div'), r = runs[0], busy = r && ['queued', 'running'].includes(r.status);
  if (me !== alive) return;
  const number = x.ticket || x.ref;
  put(body, h('p', {class: 'crumb'}, h('a', {href: `#/case/${c.id}/complaints`}, 'Complaints')), h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Complaint ' + number), x.sites.length ? nextStep({case: c.id, complaint: +id}, r, x.sites.every(s => s.score)) : null), rows([['Number given to complainant', x.ticket ? mono(x.ticket) : null], ['Internal record number', x.ticket && x.ticket !== x.ref ? mono(x.ref) : null], ['Date', /^\d{4}-/.test(x.date) ? day(x.date) : x.date], ['Category', x.category], ['Reported', x.narrative]])),
    r ? el : null,
    h('div', {class: 'card'}, h('h2', {}, 'Websites'), siteTable(c.id, x.sites, 'No website is named in this complaint.')),
    h('div', {class: 'card'}, h('h2', {}, 'Identifiers'), table(['Type', 'Value', 'Column', 'Found by', 'Belongs to'], x.entities.map(e => [TYPE[e.type] || e.type, mono(e.value), e.col, e.origin === 'rule' ? 'Rule' : 'Model', {complainant: 'Complainant', suspect: 'Suspect'}[e.role] || 'Not stated']), 'No match was found.')), linked);
  if (r) await runList(el, 'complaint=' + id, '', 20, () => true, busy ? render : null);
}

/* ---- websites and verification ---- */
async function sitesTab(c, body, id) {
  if (id) return siteView(c, body, id);
  const d = await api(`cases/${c.id}/sites`);
  put(body, h('div', {class: 'bare'}, h('div', {class: 'row between'}, h('h2', {}, cnt(d.sites.length, 'website')), d.sites.length ? h('div', {class: 'row'}, save(`cases/${c.id}/sites.csv`, c.id + '_websites.csv', 'Export CSV'), save(`cases/${c.id}/sites.xlsx`, c.id + '_websites.xlsx', 'Export Excel')) : null), d.sites.length ? standings(d.sites) : null, siteTable(c.id, d.sites, 'No websites yet.')),
    d.clusters.length ? h('p', {}, h('a', {href: `#/case/${c.id}/infra`}, cnt(d.clusters.length, 'group') + ' of connected websites. Open Infrastructure')) : null);
}
const DECIDE = [['accept', 'Accept AI classification', ''], ['modify', 'Modify classification', ''], ['reject', 'Reject AI classification', ''], ['further', 'Requires Further Examination', ''], ['benign', 'Benign/False Positive', '']];
function decide(s, marks, reload) {
  const p = s.profile, cl = p.classification, cap = p.capture, info = p.domain_info, pay = p.payment, it = p.intel;
  const cats = h('div', {class: 'row gap', hidden: true}, field('Website type', select('website_type', s.types, cl.type)), field('Fraud type', select('fraud_type', s.frauds, cl.fraud || 'other')));
  const hint = h('span', {class: 'soft'}, ''), need = h('textarea', {name: 'remarks'});
  const pick = DECIDE.map(([k, t, d]) => h('label', {class: 'choice'}, h('input', {type: 'radio', name: 'decision', value: k, required: true, onchange: () => { cats.hidden = k !== 'modify'; need.required = k !== 'accept'; hint.textContent = k === 'accept' ? ' (optional)' : ' (required)'; }}), h('span', {}, t)));
  const proofs = [cap && cap.screenshot_sha256 && ['Screenshot', `Screenshot of ${cap.accessed || ''}, SHA-256 ${cap.screenshot_sha256}`], info && info.registration && info.registration.created && ['Registration date', `Domain registered ${info.registration.created.slice(0, 10)}`], pay && pay.ids && pay.ids.length && ['Payment identifiers', 'Shown on the page: ' + pay.ids.slice(0, 6).map(i => i.value).join(', ')], it && it.blacklist_hits && it.blacklist_hits.length && ['Blacklist entry', it.blacklist_hits.slice(0, 3).map(b => `${b.source} ${b.date || ''}`.trim()).join(', ')], it && it.earlier_complaints && it.earlier_complaints.length && ['Earlier complaints', it.earlier_complaints.slice(0, 6).map(e => e.ref).join(', ')]].filter(Boolean);
  return form(async (d, f) => {
    const lines = [...f.querySelectorAll('[data-proof]:checked')].map(x => x.dataset.proof);
    const r = await api(`sites/${s.id}/review`, 'POST', {said: cl.type, decision: d.decision, website_type: d.website_type, fraud_type: d.fraud_type, remarks: d.remarks, evidence: [...lines, d.evidence].filter(Boolean).join('\n'), flags: marks, fingerprint: s.fingerprint}); await reload(); taughtNote(r.learned);
  }, h('fieldset', {class: 'choices'}, h('legend', {}, 'Decision'), pick), cats,
    h('label', {class: 'gap'}, 'Remarks', hint, need),
    h('fieldset', {class: 'gap'}, h('legend', {}, 'Supporting evidence'), h('div', {class: 'row'}, proofs.map(([t, x]) => h('label', {class: 'check'}, h('input', {type: 'checkbox', 'data-proof': x}), t))), h('textarea', {name: 'evidence', placeholder: 'ABC', 'aria-label': 'Other supporting evidence'})),
    h('div', {class: 'row gap'}, h('button', {}, 'Save decision')));
}
/* Registration, DNS, server and certificate, then what the reference websites answered */
function domainPanel(c, s) {
  const d = s.profile.domain_info || {}, r = d.registration || {}, dns = d.dns || {}, t = d.tls || {}, box = h('div'), list = v => [].concat(v || []).map(x => h('div', {class: 'mono'}, typeof x === 'object' ? Object.values(x).join(' ') : x));
  const part = (name, l, none) => h('section', {}, h('h3', {}, name), l.some(([, v]) => v != null && v !== '' && !(Array.isArray(v) && !v.length)) ? facts(l.filter(([, v]) => !(Array.isArray(v) && !v.length)), 'one') : h('p', {class: 'empty'}, none || 'No answer'));
  const KIND = {ip: 'IP addresses', cert: 'Certificates', sub: 'Host names', nsh: 'Earlier nameservers', ns: 'Same nameserver', redirect: 'Redirects', link: 'Mentions', seen: 'Named together', reg: 'Same registrant', verdict: 'Verdicts', fact: 'Facts'};
  const one = x => { const g = {}; x.found.forEach(f => (g[f.kind] = g[f.kind] || []).push(f));
    return h('details', {class: 'src ' + x.state, open: x.total > 0 && x.total < 9}, h('summary', {}, h('b', {}, x.name), h('span', {class: 'gives'}, x.state === 'ok' ? x.gives : x.state === 'asking' ? 'Asking' : x.state === 'never' ? 'Not asked yet' : x.note), h('span', {class: 'n'}, x.state === 'ok' ? x.total || 'Nothing' : x.state === 'error' ? 'No answer' : ''), icon('chevron-right')),
      h('div', {class: 'srcin'}, Object.entries(g).map(([k, l]) => h('section', {}, h('h4', {}, `${KIND[k] || k} (${l.length})`), h('div', {class: 'short'}, k === 'cert' ? table(['Names', 'Issued by', 'From', 'Until'], l.map(f => [h('span', {class: 'mono'}, (f.names || []).join(', ')), f.issuer || '', f.first ? day(f.first) : '', f.last ? day(f.last) : '']), '') : h('ul', {class: 'plain'}, l.map(f => h('li', {class: f.bad ? 'badline' : ''}, f.text)))))), x.time ? h('p', {class: 'small'}, `Asked ${when(x.time)}`) : null, x.site ? h('a', {href: x.site, target: '_blank', rel: 'noopener noreferrer'}, x.site.replace(/^https:\/\//, '')) : null)); };
  const load = async () => { const a = await api(`sites/${s.id}/refs`), on = new Set([...box.querySelectorAll('details[open] b')].map(b => b.textContent));
    put(box, h('div', {class: 'row between'}, h('h2', {}, 'Reference websites'), h('div', {class: 'row'}, h('a', {href: '#/connect'}, 'Connections'), can('analyst') && a.possible ? h('button', {class: 'second', onclick: act(async () => { const q = await api(`cases/${c.id}/infra/ask`, 'POST', {site: s.id, again: true}); toast(cnt(q.asked, 'question') + ' sent'); clearTimeout(timer); poll(load, 2500); })}, 'Ask now') : null)),
      !a.possible ? h('p', {class: 'empty'}, 'Practice and private addresses are never asked outside') : a.sources.length ? [...a.sources].sort((x, y) => (y.total > 0) - (x.total > 0)).map(one) : h('p', {class: 'empty'}, 'No reference website is switched on'));
    box.querySelectorAll('details').forEach(e => { if (on.has(e.querySelector('b').textContent)) e.open = true; });
    return a.sources.some(x => x.state === 'asking'); };
  poll(load, 2500);
  return [h('div', {class: 'card'}, h('div', {class: 'cols four4'},
    part('Registration', [['Domain', d.domain], ['Registered', r.created && day(r.created)], ['Expires', r.expires && day(r.expires)], ['Registrar', r.registrar], ['Registrant', (r.registrant || []).join(', ') || (r.registrant_hidden ? 'Hidden by a privacy service' : '')], ['Abuse contact', r.abuse_email || r.registrar_abuse], ['State', [].concat(r.status || []).slice(0, 4).join(', ')]], r.error),
    part('Server', (d.ips || []).flatMap(i => [['IP address', h('span', {class: 'mono'}, i.ip)], ['Network', [i.asn && 'AS' + String(i.asn).replace(/^AS/i, ''), i.organisation || i.as_name].filter(Boolean).join(' ')], ['Country', i.country], ['Abuse contact', i.abuse_email]]), 'No public address'),
    part('DNS records', ['A', 'AAAA', 'NS', 'MX', 'TXT', 'SOA', 'CNAME'].map(k => [k, dns[k] && dns[k].length ? list(dns[k]) : '']), (d.dns_errors || []).length ? String(d.dns_errors[0]) : ''),
    part('Certificate', [['Issued to', t.subject], ['Issued by', t.issuer], ['From', t.valid_from && day(t.valid_from)], ['Until', t.valid_to && day(t.valid_to)], ['Names', (t.names || []).length ? list(t.names.slice(0, 12)) : ''], ['Fingerprint', t.sha256 && h('span', {class: 'mono'}, t.sha256)]], t.error))),
    h('div', {class: 'card'}, box)];
}

async function siteView(c, body, id) {
  const s = await api('sites/' + id), p = s.profile, v = s.verified, cl = p.classification, cap = p.capture, info = p.domain_info, pay = p.payment, it = p.intel, rel = p.infrastructure, reload = () => siteView(c, body, id);
  const back = h('p', {}, h('a', {href: `#/case/${c.id}/sites`}, 'Back to all websites'));
  if (!s.analysed) return put(body, back, h('div', {class: 'card'}, h('h2', {}, s.url), h('p', {class: 'empty'}, 'Not analysed yet')));
  const hits = (p.flags || []).filter(f => f.state === 'hit').sort((a, b) => ((v.score || {}).adds || {})[b.id] - ((v.score || {}).adds || {})[a.id] || b.weight - a.weight), marks = {...(v.current && v.review ? v.review.flags : {})}, sc = v.score;
  const flagRow = f => { const sel = select('f_' + f.id, [['', 'Not checked'], ['confirmed', 'Confirm'], ['rejected', 'Reject']], marks[f.id] || ''); sel.setAttribute('aria-label', 'Your decision on: ' + f.label); sel.className = 'slim'; sel.disabled = !can('analyst'); sel.addEventListener('change', () => { sel.value ? marks[f.id] = sel.value : delete marks[f.id]; count(); }); return [h('div', {class: 'flag'}, h('b', {}, f.label), h('span', {}, f.reason)), s.groups[f.group], sc && sc.adds ? sc.adds[f.id] || 0 : f.weight, sure(f.confidence), sel]; };
  const left = h('p', {class: 'small soft'}), count = () => { const n = hits.filter(f => !marks[f.id]).length; left.textContent = hits.length ? `${hits.length - n} of ${hits.length} checked` : ''; };
  const reviewForm = cl && can('analyst') ? decide(s, marks, reload) : null;
  count();
  const shot = cap && cap.screenshot_sha256 ? h('div', {class: 'shotbox', tabindex: '0'}, picture(`captures/${cap.job}/file?name=screenshot.png`, {class: 'shot', alt: 'WEBSITE_SCREENSHOT ' + s.url})) : h('p', {class: 'empty'}, cap ? cap.detail : 'Not captured yet');
  const fact = (name, value) => h('div', {}, h('dt', {}, name), h('dd', {}, value));
  const panels = [
    ['sum', 'Summary', () => h('div', {class: 'two'}, h('div', {class: 'card'}, h('h2', {}, 'Main red flags'), hits.length ? h('ol', {class: 'reasons'}, hits.slice(0, 6).map(f => h('li', {class: 'flag'}, h('b', {}, f.label), h('span', {}, f.reason)))) : h('p', {class: 'empty'}, 'None'), hits.length > 6 ? h('button', {class: 'link', onclick: () => go('flags')}, `All ${hits.length} red flags`) : null),
      h('div', {class: 'card'}, h('h2', {}, 'Screenshot'), shot, cap ? h('p', {class: 'gap'}, h('a', {href: `#/case/${c.id}/web/${cap.job}`}, 'Full capture')) : null))],
    ['flags', 'Red flags', () => h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Red flags'), left), table(['Red flag', 'Group', 'Points', 'Confidence', 'Your decision'], hits.map(flagRow), 'None'), sc ? [h('h3', {}, 'Score by part'), sc.groups ? barChart(Object.entries(sc.groups).map(([g, x]) => [s.groups[g] || g, x.points]), 'Points') : null, scoreParts(sc, s.groups)] : null, h('details', {}, h('summary', {}, 'Other checks'), table(['Check', 'Result', 'Reason'], (p.flags || []).filter(f => f.state !== 'hit').map(f => [f.label, f.state === 'na' ? 'Not possible' : 'Clear', f.reason]), ''))), hits.length],
    ['type', 'Type', () => [typeCard(cl), cl && cl.inputs ? inputsCard(cl) : null]],
    ['dom', 'Domain and server', () => domainPanel(c, s)],
    ['hosts', 'Hosts and ports', () => scanCard(s)],
    cap && s.copy ? ['copy', 'Website copy', () => copyCard(cap.job)] : null,
    ['pay', 'Payment', () => [pay ? h('div', {class: 'card'}, h('h2', {}, 'Payment'), pay.present ? [rows([['Modes', pay.proof ? table(['Mode', 'Where it was seen'], pay.modes.map(m => [m, pay.proof[m] || 'On the page']), '') : pay.modes.join(', ')], ['Gateways', pay.gateways.map(g => g.name + (g.domain ? ` (${g.domain})` : ' (named on the page only)') + (g.since ? `, authorised by the RBI since ${g.since}` : g.known ? ', not found in the RBI list' : '')).join('; ') || 'Not identified'], ['Beneficiary', pay.beneficiaries.join(', ') || 'Not visible'], ['Identifiers', pay.ids.map(i => h('div', {}, mono(i.value), i.kind && i.kind !== 'not clear' ? h('span', {class: 'small soft'}, ' ' + {merchant: 'merchant ID', 'mobile number': 'mobile number of a person', 'personal app': 'made in a personal app', 'SEBI-validated': 'SEBI-validated ID'}[i.kind]) : ''))], ['Unauthorised gateway', pay.unauthorised], ['Payment red flags', `${pay.score.flags} of ${pay.score.applicable} applicable criteria (${flagPc(pay.score)}%)`], ['Payment risk score', `${pay.score.percent} of 100`]]), pay.qr.map(q => h('div', {class: 'qr'}, picture(`sites/${id}/qr?name=${q.image}`, {alt: 'WEBSITE_QR_CODE'}), h('div', {}, h('div', {class: 'mono'}, q.payload), h('div', {class: 'small soft'}, shaButton(q.sha256)))))] : h('p', {class: 'empty'}, 'No payment information')) : null]],
    ['net', 'Connections', () => [rel ? h('div', {class: 'card'}, h('h2', {}, 'Related domains'), table(['Domain', 'Connection', 'Confidence'], rel.related.map(o => [o.site_id ? h('a', {href: `#/case/${o.case_id}/sites/${o.site_id}`}, o.domain) : o.domain, o.links.map(l => h('div', {}, `${l.relation}: ${l.detail}`)), sure(o.confidence)]), 'No match was found.'), h('p', {class: 'gap'}, h('a', {href: `#/case/${c.id}/infra/${id}`}, 'Open in Infrastructure'))) : null, it ? h('div', {class: 'card'}, h('h2', {}, 'Local intelligence'), table(['Entry', 'Status', 'Source', 'Date', 'Reason', 'Reference'], it.previous.map(x => [mono(x.value), entryStatus(x.status), x.source, x.date, x.reason || x.category, x.ref]), 'No earlier entry'), it.lookalikes.length ? table(['Resembles', 'How'], it.lookalikes.map(a => [a.of, a.how]), '') : null, it.repeated.length ? table(['Identifier seen elsewhere', 'Where'], it.repeated.map(r => [mono(r.value), [...r.elsewhere, ...r.intel.map(i => i.source)].join(', ')]), '') : null) : null]],
    ['rec', 'Record', () => h('div', {class: 'card'}, h('h2', {}, 'Record'), rows(s.record))],
    ['decide', 'Decision', () => [h('div', {class: 'card'}, h('h2', {}, 'Your decision'), reviewForm || h('p', {class: 'empty'}, cl ? 'View only' : 'Not classified yet'), s.reviews.length ? [h('h3', {}, 'Earlier decisions'), table(['Time', 'Who', 'Decision', 'Category', 'Remarks', 'Supporting evidence', 'Red flags'], s.reviews.map(r => [when(r.time), r.who, DECIDE.find(x => x[0] === r.decision)[1], r.decision === 'further' ? 'Left open' : r.type_label + (r.fraud_label ? ', ' + r.fraud_label : ''), r.remarks, h('div', {class: 'pre'}, r.evidence), r.flags_text ? h('details', {}, h('summary', {}, cnt(r.flags_text.split('; ').length, 'decision')), r.flags_text.split('; ').map(x => h('div', {class: 'small'}, x))) : '']), '')] : null), cl ? noticeCard(s, reload) : null, watchCard(s, reload)]]].filter(Boolean);
  const bar = h('div', {class: 'tabs in', role: 'tablist'}), box = h('div', {class: 'panels'});
  const go = k => { siteView.at = k; bar.querySelectorAll('button').forEach(b => { const on = b.dataset.k === k; b.setAttribute('aria-selected', on); b.className = on ? 'on' : ''; }); [...box.children].forEach(x => x.hidden = x.dataset.k !== k); };
  panels.forEach(([k, t, f, n]) => { bar.append(h('button', {type: 'button', role: 'tab', 'data-k': k, onclick: () => go(k)}, t, n ? h('small', {}, n) : '')); box.append(h('div', {role: 'tabpanel', 'data-k': k, 'aria-label': t}, [f()].flat(3).filter(Boolean))); });
  put(body, h('p', {class: 'crumb'}, h('a', {href: `#/case/${c.id}/sites`}, 'Websites')), h('div', {class: 'row between head'}, h('h1', {class: 'big'}, s.url), h('div', {class: 'row'}, cap && s.copy ? localButton(cap.job, s.host || s.url) : null, can('analyst') && cl ? h('button', {onclick: () => { go('decide'); bar.scrollIntoView(); }}, v.current ? 'Change decision' : 'Decide') : null)),
    h('dl', {class: 'strip'}, sc ? [h('div', {class: 'lead ' + sc.level.toLowerCase()}, h('dt', {}, sc.level), h('dd', {}, h('b', {}, sc.percent), h('small', {}, ' of 100'))), fact('Red flags', h('b', {}, `${sc.flags} of ${sc.applicable}`))] : null, it ? fact('Status', standing(it.status)) : null, cl ? fact('Type', h('b', {}, cl.type_label)) : null, p.action ? fact('Suggested action', h('b', {}, p.action)) : null, fact('Officer', h('b', {}, (HUMAN[v.state] || [v.state])[0]))),
    v.review && !v.current ? h('div', {class: 'note warn'}, 'Analysis changed, decide again') : null, sc && sc.officer ? h('div', {class: 'note'}, sc.officer) : null, sc && sc.raised_by && sc.raised_by.length ? h('p', {class: 'small'}, 'Level raised by: ' + sc.raised_by.join(', ')) : null, bar, box);
  go(siteView.for === id && panels.some(x => x[0] === siteView.at) ? siteView.at : 'sum'); siteView.for = id;
}

/* ---- blacklists ---- */
async function intelView(q) {
  const word = decodeURIComponent(q || ''), d = await api('intel?q=' + encodeURIComponent(word));
  const load = s => { const i = h('input', {type: 'file', hidden: true, accept: '.csv,.txt,.json'}); i.addEventListener('change', async () => { try { const r = await api(`intel/sources/${s.id}/load`, 'PUT', i.files[0]); toast('Loaded: ' + Object.entries(r).map(([k, v]) => `${k} ${v}`).join(', ')); intelView(q); } catch (e) { toast(e.message, true); } }); return [i, h('button', {class: 'tiny second', onclick: () => i.click()}, 'Load file')]; };
  put($('#app'), h('h1', {}, 'Blacklists'),
    h('div', {class: 'card'}, h('h2', {}, 'Sources'), table(['Source', 'A match means', 'Reliability', 'Entries', 'Updated', 'Use', ''], d.sources.map(s => [s.name, {confirmed: 'Confirmed blacklisted', reported: 'Reported', suspected: 'Suspected'}[s.meaning] || s.meaning, Math.round(s.reliability * 100) + '%', s.entries, when(s.updated), [s.error ? h('div', {class: 'small'}, 'Error: ' + s.error) : null, can('admin') ? swap(s.enabled, 'Use ' + s.name, async on => { await api(`intel/sources/${s.id}/${on ? 'enable' : 'disable'}`, 'POST', {}); intelView(q); }) : s.enabled ? 'On' : 'Off'], can('admin') ? h('div', {class: 'row tight'}, s.url ? h('button', {class: 'tiny second', onclick: act(async () => { await api(`intel/sources/${s.id}/refresh`, 'POST', {}); toast('Updated'); intelView(q); })}, 'Update now') : load(s)) : '']), ''),
      can('admin') ? h('details', {}, h('summary', {}, 'Add a source'), form(async x => { await api('intel/sources', 'POST', x); toast('Source added'); intelView(q); }, h('div', {class: 'row'}, field('Name', h('input', {name: 'name', required: true})), field('Address', h('input', {name: 'url', placeholder: 'HTTPS://ABC.COM'}), '(empty for file loading)'), field('A match means', select('meaning', [['reported', 'Reported'], ['confirmed', 'Confirmed blacklisted'], ['suspected', 'Suspected']])), field('Reliability', h('input', {name: 'reliability', value: '0.8'}), '(0 to 1)'), h('button', {}, 'Add')))) : null),
    can('analyst') ? h('div', {class: 'card'}, h('h2', {}, 'Add an entry'), form(async x => { await api('intel', 'POST', x); toast('Added'); intelView(q); }, h('div', {class: 'row'}, field('Type', select('type', d.types.map(t => [t, TYPE[t] || t[0].toUpperCase() + t.slice(1)]), 'domain')), field('Value', h('input', {name: 'value', required: true})), field('Status', select('status', [['blacklisted', 'Blacklisted'], ['reported', 'Previously reported'], ['suspected', 'Suspected'], ['monitoring', 'Under monitoring'], ['actioned', 'Previously actioned'], ['whitelisted', 'Whitelisted or benign']])), field('Reason', h('input', {name: 'reason', required: true})), field('Action taken', h('input', {name: 'action'}), '(optional)'), field('Reference', h('input', {name: 'ref'}), '(optional)'), h('button', {}, 'Add')))) : null,
    h('div', {class: 'card'}, h('h2', {}, `Entries (${d.total})`), form(async x => { location.hash = '#/intel/' + encodeURIComponent(x.q); }, h('div', {class: 'row'}, field('Search', h('input', {name: 'q', value: word})), h('button', {class: 'second'}, 'Search'))), h('br'), table(['Type', 'Value', 'Status', 'Reason', 'Source', 'Date', ''], d.entries.map(e => [TYPE[e.type] || e.type, mono(e.value), entryStatus(e.status), e.reason || e.category, e.source, e.date, can('admin') ? h('button', {class: 'tiny second', 'aria-label': 'Remove ' + e.value, onclick: act(async () => { await api(`intel/${e.id}/remove`, 'POST', {}); intelView(q); })}, 'Remove') : '']), 'The list has no entries.')));
}

/* ---- rules ---- */
async function rulesView() {
  const d = await api('rules'), k = d.rules, edit = can('admin');
  const num = (v, set, label) => { const i = h('input', {value: v, inputmode: 'numeric', class: 'slim', 'aria-label': label, disabled: !edit}); i.addEventListener('change', () => set(i.value.trim() === '' ? NaN : +i.value)); return i; };
  const send = async x => { const c = {...x}; delete c.id; await api('rules', 'POST', c); toast('Rules saved'); render(); };
  const raw = h('textarea', {class: 'code', spellcheck: 'false', 'aria-label': 'All rules as JSON'}); raw.value = JSON.stringify({...k, id: undefined}, null, 1);
  const methodCard = () => {
    const m = select('method', Object.entries(d.methods), k.scoring.method), res = h('div', {class: 'gap', 'aria-live': 'polite'}); m.disabled = !edit; m.addEventListener('change', () => k.scoring.method = m.value);
    const go = async () => { const c = {...k}; delete c.id; const r = await api('rules/try', 'POST', c);
      put(res, h('h3', {}, `Effect on ${cnt(r.sites, 'analysed website')}`), table(['Level', 'Now', 'With these rules'], r.levels.map(l => [tag(LEVEL, l.level), l.old, l.new]), ''),
        r.decided ? h('p', {class: 'gap'}, `Agrees with officers: ${r.right_old} now, ${r.right_new} new, of ${r.decided}`) : null,
        r.changed.length ? h('details', {}, h('summary', {}, `${cnt(r.changed.length, 'website')} with another level`), table(['Website', 'Now', 'With these rules'], r.changed.map(x => [h('a', {href: `#/case/${x.case_id}/sites/${x.site_id}`}, x.url), `${x.old} (${x.old_score})`, `${x.new} (${x.new_score})`]), '')) : h('p', {class: 'empty'}, 'No level changes')); };
    return h('div', {class: 'card'}, h('h2', {}, 'Scoring'), h('div', {class: 'four'}, field('Method', m), field('Points for a high score', num(k.scoring.scale, v => k.scoring.scale = v, 'Points for a high score'), '(gives 63 of 100)'), field('Repeated fact counts', num(k.scoring.repeat, v => k.scoring.repeat = v, 'Further flags, percent'), '(%)')),
      can('analyst') ? h('div', {class: 'row gap'}, h('button', {class: 'second', onclick: act(go)}, 'Try without saving'), edit ? h('button', {onclick: act(() => send(k))}, 'Save the method') : null) : null, res);
  };
  put($('#app'), h('h1', {}, 'Rules and scoring'), h('p', {class: 'soft'}, `Version ${k.version}`), edit ? null : h('div', {class: 'note'}, 'View only'),
    methodCard(),
    h('div', {class: 'card'}, h('h2', {}, 'Risk levels'), h('div', {class: 'four'}, k.levels.map(l => field(l.name + ' from (score)', num(l.from, v => l.from = v, l.name + ' from'))), k.levels.map(l => { const s = select('a', ['Monitor', 'Verify', 'Notice', 'Block', 'Other'].map(a => [a, a]), k.actions[l.name]); s.disabled = !edit; s.addEventListener('change', () => k.actions[l.name] = s.value); return field('Action for ' + l.name, s); })), edit ? h('div', {class: 'gap'}, h('button', {onclick: act(() => send(k))}, 'Save levels and weights')) : null),
    h('div', {class: 'card'}, h('h2', {}, `Red flags (${k.flags.length})`), table(['On', 'Red flag', 'Group', 'Lowest level', 'Weight'], k.flags.map(f => { const ml = select('ml', [['', 'None'], ...k.levels.slice(1).map(l => [l.name, l.name])], f.min_level || ''); ml.disabled = !edit; ml.setAttribute('aria-label', 'Lowest level: ' + f.label); ml.addEventListener('change', () => { if (ml.value) f.min_level = ml.value; else delete f.min_level; }); const b = h('input', {type: 'checkbox', checked: f.enabled, disabled: !edit, 'aria-label': 'Use: ' + f.label}); b.addEventListener('change', () => f.enabled = b.checked); return [b, f.label, d.groups[f.group], ml, num(f.weight, v => f.weight = v, 'Weight of ' + f.label)]; }), ''), edit ? h('div', {class: 'gap'}, h('button', {onclick: act(() => send(k))}, 'Save levels and weights')) : null),
    h('div', {class: 'card'}, h('details', {}, h('summary', {}, 'All rules as JSON'), raw, edit ? h('div', {class: 'row gap'}, h('button', {onclick: act(() => { let x; try { x = JSON.parse(raw.value); } catch (e) { throw new Error('Not valid JSON: ' + e.message); } return send(x); })}, 'Save all'), h('button', {class: 'second', onclick: act(async () => { await api('rules/reset', 'POST', {}); toast('Default rules restored'); render(); })}, 'Restore the defaults')) : null)));
}

/* ---- users and sign-in ---- */
const ROLE = {admin: 'Administrator', analyst: 'Analyst', viewer: 'Viewer'};
async function usersView() {
  const l = await api('users'), role = select('pick', [['analyst', 'Analyst'], ['viewer', 'Viewer'], ['admin', 'Administrator'], ['other', 'Other']]);
  const title = field('Name of the role', h('input', {name: 'title', maxlength: 60, placeholder: 'INSPECTOR'})), may = field('May do', select('role', [['viewer', 'Read only'], ['analyst', 'Work on cases'], ['admin', 'Everything, also settings']]));
  const flip = () => { const o = role.value === 'other'; title.hidden = may.hidden = !o; title.querySelector('input').required = o; }; role.addEventListener('change', flip); flip();
  const add = h('dialog', {class: 'ask wide3'}, h('h2', {}, 'Add a user'), form(async d => { const o = d.pick === 'other'; await api('users', 'POST', {name: d.name, email: d.email, password: d.password, informed: !!d.informed, role: o ? d.role : d.pick, title: o ? d.title : ''}); add.close(); toast('User added'); usersView(); },
    h('div', {class: 'pair'}, field('Username', h('input', {name: 'name', required: true, autocomplete: 'off'})), field('Email', h('input', {name: 'email', type: 'email', autocomplete: 'off'}), '(optional)'), field('Password', h('input', {name: 'password', type: 'password', required: true, minlength: '9', autocomplete: 'new-password'}), '(9 characters or more)'), field('Role', role), title, may),
    h('label', {class: 'check'}, h('input', {type: 'checkbox', name: 'informed', required: true}), h('span', {}, 'The user knows that every action is recorded')), h('div', {class: 'row'}, h('button', {}, 'Add user'), h('button', {type: 'button', class: 'second', onclick: () => add.close()}, 'Cancel'))));
  put($('#app'), h('div', {class: 'row between head'}, h('h1', {}, 'Users'), h('button', {onclick: () => add.showModal()}, icon('plus'), 'Add user')), add,
    h('div', {class: 'gridwrap'}, table(['Username', 'Email', 'Role', 'Access', 'Created', 'State', ''], l.map(u => [h('b', {}, u.name), u.email || some(0), u.title || ROLE[u.role] || u.role, {admin: 'Everything', analyst: 'Cases', viewer: 'Read only'}[u.role], day(u.created), h('span', {class: 'tag ' + (u.active ? 'ok' : 'bad')}, u.active ? 'Active' : 'Blocked'), u.name === S.user.name ? 'You' : h('button', {class: 'tiny second', onclick: act(async () => { await api(`users/${u.id}/${u.active ? 'disable' : 'enable'}`, 'POST', {}); usersView(); })}, u.active ? 'Block' : 'Unblock')]), '')));
}
async function signIn() {
  put($('#nav')); put($('#me')); put($('#low')); document.body.classList.add('out'); paintTheme();
  const d = await api('hello');
  const enter = async x => { const r = await api(d.first_run ? 'first-admin' : 'login', 'POST', x); TOKEN.set(r.token); keepUi('pwnote', ''); render(); };
  const eye = h('button', {type: 'button', class: 'eye', 'aria-pressed': 'false', onclick: () => { const on = pass.type === 'password'; pass.type = on ? 'text' : 'password'; eye.textContent = on ? 'Hide' : 'Show'; eye.setAttribute('aria-pressed', String(on)); }}, 'Show');
  const pass = h('input', {id: 'lp', name: 'password', type: 'password', required: true, placeholder: ' ', autocomplete: d.first_run ? 'new-password' : 'current-password'});
  const line = (id, text, input, ...more) => h('div', {class: 'line'}, input, h('label', {for: id}, text), more);
  put($('#app'), h('div', {class: 'login'}, h('img', {class: 'scene', src: 'court.jpg', alt: 'MADRAS_HIGH_COURT'}),
    h('div', {class: 'gate'}, h('img', {class: 'seal', src: 'tn-emblem.png', alt: 'TAMIL_NADU_EMBLEM', width: 84, height: 92}), h('h1', {}, d.first_run ? 'Create administrator' : 'CYBER PATROL'),
      form(enter, line('ln', d.first_run ? 'Username' : 'Email or username', h('input', {id: 'ln', name: 'name', required: true, placeholder: ' ', autocomplete: 'username', autocapitalize: 'off', spellcheck: 'false'})), d.first_run ? line('le', 'Email', h('input', {id: 'le', name: 'email', type: 'email', placeholder: ' ', autocomplete: 'email'})) : null,
        line('lp', d.first_run ? 'Password, 9 characters or more' : 'Password', pass, eye), h('button', {class: 'enter'}, d.first_run ? 'Create' : 'Sign in')),
      d.practice.length ? h('div', {class: 'practice', role: 'group', 'aria-labelledby': 'pa'}, h('h2', {id: 'pa'}, 'Practice accounts'), h('div', {}, d.practice.map(p => h('button', {type: 'button', class: 'second', onclick: act(() => enter({name: p.name, password: p.password}))}, p.role[0].toUpperCase() + p.role.slice(1))))) : null),
    h('p', {class: 'credit'}, 'Photo: Yoga Balaji, ', h('a', {href: 'https://creativecommons.org/licenses/by/3.0/', target: '_blank', rel: 'noopener noreferrer'}, 'CC BY 3.0'))));
}
render();
