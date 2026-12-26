'use strict';
/* Website runner: a website is opened in the locked browser of this computer, never in the browser of the officer. */
const RUNSTATE = {awaiting: ['Waiting', 'warn'], queued: ['In line', 'info'], running: ['Running', 'info'], done: ['Finished', 'ok']};
const bare = u => u.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '');

/* The saved website itself on the whole screen, with one X. It runs none of its scripts and reaches nothing outside: app/fullsite.py. */
async function openLocal(job, name) {
  const old = $('dialog.whole'); if (old) old.close();
  const frame = h('iframe', {title: 'Saved website ' + (name || ''), sandbox: 'allow-scripts', referrerpolicy: 'no-referrer'}), x = h('button', {type: 'button', class: 'wholex', 'aria-label': 'Close the website', title: 'Close'}, icon('x'));
  const stage = h('div', {}, frame, x), d = h('dialog', {class: 'whole', 'aria-label': 'Saved website'}, stage); let token = '', full = false, gone = false;
  const key = e => { if (e.source === frame.contentWindow && e.data === 'close-site') d.close(); }, screen = () => { if (document.fullscreenElement === stage) full = true; else if (full) d.close(); };
  const leave = () => d.close();
  x.addEventListener('click', leave);
  d.addEventListener('close', () => { gone = true; removeEventListener('message', key); removeEventListener('hashchange', leave); document.removeEventListener('fullscreenchange', screen); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); d.remove(); if (token) api(`sites-open/${token}/close`, 'POST', {}).catch(() => {}); });
  addEventListener('message', key); addEventListener('hashchange', leave); document.addEventListener('fullscreenchange', screen);
  document.body.append(d); d.showModal();
  if (stage.requestFullscreen) stage.requestFullscreen().catch(() => {}); // where the browser refuses, the website still fills the window
  try { const r = await api(`captures/${job}/site`, 'POST', {}); token = r.token; if (gone) { api(`sites-open/${token}/close`, 'POST', {}).catch(() => {}); return; } frame.src = r.address; } catch (e) { d.close(); throw e; }
}
const localButton = (job, name, cls = 'second') => h('button', {type: 'button', class: cls, onclick: act(() => openLocal(job, name))}, icon('monitor'), 'Open website locally');

function runnerLive(job, done) {
  const log = h('ol', {class: 'livelog', tabindex: '0', role: 'log', 'aria-label': 'Steps'}), pics = h('div', {class: 'livepics'}), big = h('div', {class: 'livebig'}, h('p', {class: 'empty'}, 'Waiting for the first picture'));
  const el = h('div', {class: 'live'}, h('div', {}, big, pics), h('div', {}, log)); let after = 0, pinned = false; const seen = new Set();
  const show = e => { put(big, picture(`captures/${job}/live/${e.sha256}`, {class: 'shot', alt: 'SCREENSHOT ' + e.text}), h('p', {class: 'small'}, e.text, e.url ? h('span', {class: 'mono'}, ' ' + e.url) : null)); pics.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.sha === e.sha256)); };
  const look = async () => {
    const d = await api(`captures/${job}/live?after=${after}`), low = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    for (const e of d.events) {
      after = Math.max(after, e.n); log.querySelectorAll('.busy').forEach(x => x.classList.replace('busy', 'past'));
      log.append(h('li', {class: e.state}, h('time', {}, new Date(e.time).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false})), h('span', {}, e.text)));
      if (e.pic && e.sha256 && !seen.has(e.sha256)) { seen.add(e.sha256); pics.append(h('button', {type: 'button', 'data-sha': e.sha256, title: e.text, 'aria-label': e.text, onclick: () => { pinned = true; show(e); }}, picture(`captures/${job}/live/${e.sha256}`, {alt: ''}))); if (!pinned) show(e); }
    }
    if (d.events.length && low) log.scrollTop = log.scrollHeight;
    if (['queued', 'running'].includes(d.status)) return true;
    done(); return false;
  };
  return {el, look};
}

async function runnerView(job) {
  const now = job && (await api('runner')).find(x => String(x.id) === job);
  if (!now) return location.replace('#/automate/website');
  if (!['queued', 'running'].includes(now.status)) { put($('#app'), h('p', {class: 'crumb'}, h('a', {href: '#/automate/website'}, 'Automate')), h('h1', {class: 'plain'}, bare(now.url)), h('div', {class: 'note'}, tag(OUT, now.outcome), ' ', h('a', {href: `#/case/${now.case_id}/web`}, 'Open its case'))); openSheet(() => runnerCard(now)); return; }
  const l = runnerLive(now.id, () => { toast('Finished'); location.replace(`#/case/${now.case_id}/web/${now.id}`); });
  put($('#app'), h('p', {class: 'crumb'}, h('a', {href: '#/automate/website'}, 'Automate')), h('section', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {class: 'plain'}, bare(now.url)), h('div', {class: 'row'}, tag(RUNSTATE, now.status), can('analyst') ? h('button', {class: 'second', onclick: act(async () => { await api(`captures/${now.id}/stop`, 'POST', {}); toast('Stopped'); location.hash = '#/automate/website'; })}, icon('circle-stop'), 'Stop') : null)), l.el));
  await poll(l.look, 1000);
}
async function runnerCard(x) {
  const c = await api('captures/' + x.id), r = c.record || {}, l = r.linked_pages || [], good = l.filter(p => p.shot);
  return {title: bare(x.url), sub: when(x.created), body: [
    r.screenshot || (c.files || []).some(f => f.name === 'screenshot.png') ? h('div', {class: 'sheetpic'}, picture(`captures/${x.id}/file?name=screenshot.png`, {alt: 'SCREENSHOT ' + x.url})) : h('p', {class: 'empty'}, c.detail || 'No picture'),
    facts([['Result', x.status === 'done' ? tag(OUT, x.outcome) : tag(RUNSTATE, x.status)], ['Pages saved', good.length + (r.title ? 1 : 0)], ['Links seen', (r.link_trail || (r.page || {}).links || []).length], ['Files', (c.files || []).length], ['Server', (r.server_ips || []).join(', ')]]),
    good.length ? part('Pages', h('div', {class: 'gallery small3'}, good.slice(0, 9).map(p => h('a', {href: `#/case/${x.case_id}/web/${x.id}`}, picture(`captures/${x.id}/file?name=${encodeURIComponent(p.shot)}`, {alt: ''}), h('small', {}, p.label))))) : null],
    acts: [c.clone ? localButton(x.id, bare(x.url), '') : null, x.status === 'done' && can('analyst') ? h('button', {type: 'button', class: 'second', onclick: act(async () => { location.hash = '#/automate/' + await checkSite(x.url, x.case_id); })}, 'Check the risk') : null, x.folder ? h('a', {class: 'btn second', href: `#/case/${x.case_id}/web/${x.id}`}, 'Everything saved') : null]};
}

/* Which page leads where: the pages that were opened, and under each the addresses standing on it. */
function trailCard(r) {
  const t = r.link_trail || []; if (!t.length) return null;
  const by = new Map(), opened = new Set([r.final_url, ...(r.linked_pages || []).filter(p => !p.error).map(p => p.url)].map(u => (u || '').split('#')[0]));
  t.forEach(l => { if (!by.has(l.from)) by.set(l.from, []); by.get(l.from).push(l); });
  return {icon: 'route', name: 'Links followed', count: t.length, body: () => [...by].map(([from, l]) => h('details', {class: 'trail'}, h('summary', {}, icon('chevron-right'), code(bare(from)), h('b', {}, l.length)), h('ul', {class: 'trails'}, l.slice(0, 120).map(x => h('li', {}, opened.has(x.to.split('#')[0]) ? h('span', {class: 'tag ok'}, 'Saved') : null, code(bare(x.to)), x.text ? h('small', {}, x.text) : null)), l.length > 120 ? h('li', {}, `and ${l.length - 120} more`) : null)))};
}

/* Host names, open ports and earlier pages of one website. */
function scanCard(s) {
  const box = h('section', {class: 'card'}, h('h2', {}, 'Hosts and ports'), h('p', {class: 'empty'}, 'Loading')); let word = '', all = false;
  const draw = d => {
    const st = d.scan, busy = st && st.state === 'running', up = d.hosts.filter(x => x.ips && x.ips.length && !x.any), ask = can('analyst') && d.possible ? h('button', {class: 'second', disabled: busy, onclick: act(async () => { draw(await api(`sites/${s.id}/scan`, 'POST', {})); wait(); })}, busy ? 'Checking' : st ? 'Check again' : 'Check hosts and ports') : null;
    const list = h('div'), names = () => { const l = d.hosts.filter(x => !word || x.name.includes(word)).sort((a, b) => ((b.ips || []).length ? 1 : 0) - ((a.ips || []).length ? 1 : 0)); put(list, table(['Host', 'State', 'IP address', 'Found by'], l.slice(0, all ? 500 : 15).map(x => [code(x.name), x.any ? h('span', {class: 'tag warn'}, 'Any name answers') : x.ips ? x.ips.length ? h('span', {class: 'tag ok'}, 'Answers') : h('span', {class: 'tag'}, 'Gone') : h('span', {class: 'tag'}, 'Not checked'), code((x.ips || []).join(', ')), x.by.join(', ')]), 'No host name found'), l.length > 15 && !all ? h('button', {class: 'tiny second gap', onclick: () => { all = true; names(); }}, `Show all ${l.length}`) : null); };
    names();
    put(box, h('div', {class: 'row between'}, h('h2', {}, 'Hosts and ports'), ask), !d.possible ? h('p', {class: 'empty'}, 'Practice addresses are not checked') : [
      h('dl', {class: 'strip thin'}, [['Hosts known', d.hosts.length], ['Answering now', st && st.state === 'ok' ? up.length : 'Not checked'], ['Open ports', st && st.ports && st.ports.length ? st.ports.length : st && st.cdn ? 'Not asked' : st && st.state === 'ok' ? 'None seen' : 'Not checked'], ['Earlier pages', d.urls.length], ['Checked with', st && st.tool || (d.nmap ? 'Nmap' : 'Own check')]].map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, h('b', {}, v))))),
      st && st.error ? h('div', {class: 'note bad'}, st.error) : null, st && st.notes && st.notes.length ? h('div', {class: 'note'}, st.notes.map(n => h('p', {}, n))) : null,
      st && st.ports && st.ports.length ? [h('h3', {}, 'Open ports'), table(['Port', 'Service', 'Program', 'IP address'], st.ports.map(p => [h('b', {}, p.port), p.service, p.product, code(p.ip)]), '')] : null,
      d.seen_ports.length ? [h('h3', {}, 'Ports seen by InternetDB'), table(['IP address', 'Ports'], d.seen_ports.map(p => [code(p.ip), p.ports]), '')] : null,
      h('h3', {}, 'Host names'), d.hosts.length > 15 ? h('input', {type: 'search', class: 'find3', placeholder: 'FILTER', 'aria-label': 'Filter host names', oninput: e => { word = e.target.value.trim().toLowerCase(); names(); }}) : null, list,
      d.urls.length ? fold('Earlier pages in web archives', d.urls.length, table(['Address', 'Last seen', 'Source'], d.urls.map(u => [code(u.url), u.last ? day(u.last) : '', u.by]), '')) : null]);
  };
  const me = alive, wait = () => setTimeout(async () => { if (me !== alive) return; try { const d = await api(`sites/${s.id}/scan`); draw(d); if (d.scan && d.scan.state === 'running') wait(); } catch { wait(); } }, 2500);
  api(`sites/${s.id}/scan`).then(d => { draw(d); if (d.scan && d.scan.state === 'running') wait(); }).catch(e => put(box, h('p', {class: 'empty'}, e.message)));
  return box;
}
