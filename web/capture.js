'use strict';
// One captured website: what was saved, and what it shows.

const fold = (title, count, ...body) => h('details', {class: 'fold'}, h('summary', {}, title, count !== '' && count != null ? h('span', {class: 'soft'}, ` (${count})`) : null), h('div', {}, body));
const code = t => h('span', {class: 'mono'}, t);
const items = (l, f, none) => l.length ? h('ul', {class: 'plain'}, l.map(x => h('li', {}, f(x)))) : h('p', {class: 'empty'}, none);

const at = q => q.page ? h('span', {class: 'soft small'}, ` (${q.page})`) : null;

/* What the app did when the page could not be seen, an older public copy, and what a person can do */
function failCard(id, j) {
  const copy = (j.copies || []).find(x => x.folder), none = (j.copies || []).find(x => !x.folder), tries = j.attempts || [];
  if (!(j.advice || []).length && !copy) return null;
  return h('div', {class: 'two'}, h('div', {class: 'card'}, h('h2', {}, 'What was tried'), table(['Attempt', 'Result'], tries.map(a => [[h('b', {}, a.n + '. '), a.why || 'First try', a.url ? h('div', {class: 'small mono'}, a.url) : null, a.route && a.route !== 'direct' ? h('div', {class: 'small'}, 'Exit route ' + a.route) : null], [tag(OUT, a.outcome), h('div', {class: 'small'}, a.detail || '')]]).concat(copy || none ? [[h('b', {}, 'Internet Archive'), copy ? 'Older copy found' : none.state]] : []), 'Nothing was tried'),
    (j.advice || []).length ? [h('h3', {}, 'What you can do'), h('ul', {class: 'plain'}, j.advice.map(t => h('li', {}, t)))] : null),
  copy ? h('div', {class: 'card'}, h('h2', {}, 'Older public copy'), h('div', {class: 'note warn'}, `Archived on ${copy.time}. This is not the page of today, and it does not count for the risk score.`), copy.front ? h('p', {}, 'The archive has no copy of this page. This is the front page of the website.') : null, copy.sha256 ? h('div', {class: 'shotbox', tabindex: '0'}, picture(`captures/${id}/older`, {class: 'shot', alt: 'ARCHIVED_COPY ' + copy.address})) : null,
    h('p', {class: 'small mono'}, copy.open), copy.sha256 ? shaButton(copy.sha256) : null) : null);
}

async function captureView(c, body, id) {
  const j = await api('captures/' + id), r = j.record;
  if (!r) return put(body, h('p', {}, j.detail || 'Not finished yet.'), failCard(id, j));
  const img = n => `captures/${id}/file?name=${encodeURIComponent(n)}`, has = n => j.files.some(f => f.name === n), a = r.analysis, x = r.inside || {}, reg = r.registration, sha = (j.files.find(f => f.name === 'screenshot.png') || {}).sha256;
  const dl = (k, v) => v || v === 0 ? [h('dt', {}, k), h('dd', {}, v)] : [];
  const linked = r.linked_pages || [], phone = r.phone_view, icon = (r.site_files || []).find(f => f.name === 'icon'), prints = x.fingerprints || {}, others = (x.servers || []).filter(s => !s.own);
  const warn = [
    r.left_approved_scope ? 'The final page is outside the approved scope: ' + r.approved_scope.join(', ') : null,
    r.name_found_by ? `The name service of this connection does not know the website, ${r.name_found_by} does. The internet provider may block it.` : null,
    r.no_https ? 'No encrypted service. Opened over HTTP.' : null,
    r.tls_error ? 'The security certificate is not valid: ' + r.tls_error : null,
    phone && phone.different ? `Phones get a different page (${Math.round(phone.same_text * 100)}% of the words are the same). Compare both pictures.` : null,
    (x.app_files || []).length ? `Offers ${cnt(x.app_files.length, 'file')} to install or download. Not downloaded.` : null,
  ].filter(Boolean);
  const shots = [...(has('screenshot.png') ? [{icon: 'monitor', name: 'Main page', url: r.final_url || r.requested_url, file: 'screenshot.png'}] : []), ...(phone ? [{icon: 'smartphone', name: 'On a phone', url: r.final_url || r.requested_url, file: phone.shot}] : []), ...linked.filter(p => p.shot).map(p => ({icon: 'file-code', name: p.label, url: p.url, file: p.shot}))];
  const formOf = f => [f.other_site ? h('div', {}, h('span', {class: 'tag bad'}, 'Sends to another site')) : null, h('b', {}, f.kind[0].toUpperCase() + f.kind.slice(1)), at(f), h('div', {class: 'small'}, 'Asks for: ' + f.fields.join(', ')), h('div', {class: 'small'}, 'Sends to ', code(f.sends_to))];
  const claimOf = q => [h('b', {}, q.claim), at(q), q.quotes.map(t => h('div', {class: 'small'}, '“' + t + '”'))], contactOf = q => [h('b', {}, TYPE[q.type] || q.type), at(q), h('div', {}, code(q.value))];
  const cells = f => l => h('div', {class: 'strip2'}, l.slice(0, 12).map(q => h('div', {class: 'cell'}, f(q)))), whole = (l, f, none) => l.length ? h('div', {class: 'cells'}, l.map(q => h('div', {class: 'cell'}, f(q)))) : h('p', {class: 'empty'}, none);
  const seen = [['images', 'Pictures', shots, l => strip(id, l), 'No screenshot'], ['clipboard-list', 'Forms', a.forms, cells(formOf), 'None', formOf], ['triangle-alert', 'Suspicious claims', a.claims, cells(claimOf), 'None', claimOf], ['contact', 'Contact details', a.contacts, cells(contactOf), 'None', contactOf]];
  const found = seen.map(([ic, name, l, , none, f]) => ({icon: ic, name, count: l.length, body: () => f ? whole(l, f, none) : l.length ? h('div', {class: 'gallery'}, l.map((p, i) => h('button', {type: 'button', onclick: () => openPanel('Pictures', '', l.map(q => pageShot(id, q)), i)}, picture(img(p.file), {alt: ''}), h('b', {}, p.name), h('small', {}, p.url.replace(/^https?:\/\//, ''))))) : h('p', {class: 'empty'}, none)}));
  const sect = (ic, name, count, ...inside) => ({icon: ic, name, count: count === '' ? null : count, body: () => inside});
  const tech = [
      sect('arrow-right', 'Path to the page', r.navigation.length, table(['Time (UTC)', 'Kind', 'Status', 'Address'], [...r.navigation.map(n => [n.time.slice(11, 23), n.type === 'HTTP redirect' ? 'HTTP redirect' : 'Page', n.status, code(n.url)]), ...r.browser_url_changes.map(n => [n.time.slice(11, 23), 'Changed by script', '', code(n.url)])], 'The page never answered.'), j.attempts.length > 1 ? [h('h3', {}, 'Attempts'), table(['No.', 'Route', 'Result', 'Detail'], j.attempts.map(q => [q.n, code(q.route), tag(OUT, q.outcome), q.detail]), '')] : null),
      trailCard(r), linkCard(c, r),
      linked.length ? sect('files', 'Linked pages', linked.length, table(['Page', 'Address', 'Result'], linked.map(p => [p.label, code(p.url), p.error || `Saved, status ${p.status}`]), '')) : null,
      ...(r.inside ? [
        sect('cpu', 'Accounts and software', x.trackers.length + x.software.length, x.trackers.length ? [null, table(['Service', 'Account'], x.trackers.map(t => [t.service, code(t.id)]), '')] : null, table(['Software', 'Seen in'], x.software.map(t => [t.name, t.seen_in]), 'No software recognised.')),
        sect('server', 'Other servers contacted', others.length, table(['Server', 'IP address', 'Requests', 'Loaded'], others.map(s => [code(s.host), code(s.ip), s.requests, s.types.join(', ')]), 'None')),
        sect('eye-off', 'Hidden content', x.hidden.length + x.comments.length + x.hidden_fields.length, table(['Hidden text', 'How'], x.hidden.map(t => [t.text, t.why]), 'No hidden text.'), x.hidden_fields.length ? table(['Hidden form field', 'Value'], x.hidden_fields.map(t => [code(t[0]), code(t[1])]), '') : null, x.comments.length ? [h('h3', {}, 'Comments in the source'), h('ul', {class: 'plain'}, x.comments.map(t => h('li', {}, code(t))))] : null),
        sect('terminal', 'Script behaviour and app files', x.script_signs.length + x.app_files.length, items(x.script_signs, t => t[0].toUpperCase() + t.slice(1), 'No unusual script behaviour recognised.'), x.app_files.length ? table(['File (not downloaded)', 'Link text'], x.app_files.map(f => [code(f.url), f.text]), '') : null)] : []),
      sect('shield-check', 'Certificate, headers and cookies', '', h('dl', {}, r.tls && r.tls.subjectName ? dl('Certificate', `${r.tls.subjectName}, issued by ${r.tls.issuer}, valid until ${new Date(r.tls.validTo * 1000).toLocaleDateString()}`) : dl('Certificate', 'None, the page is not encrypted'), (x.missing_protection || []).length ? dl('Protections not set', x.missing_protection.join(', ')) : [], dl('Cookies', (r.cookies || []).map(q => q.name).join(', ') || 'None'), dl('Stored in the browser', [...(x.local_storage || []), ...(x.session_storage || [])].join(', '))), h('h3', {}, 'Answer headers'), h('pre', {tabindex: '0'}, Object.entries(r.response_headers || {}).map(([k, v]) => `${k}: ${v}`).join('\n') || 'None')),
      r.inside ? sect('fingerprint', 'Fingerprints', '', h('dl', {}, dl('Page source', prints.page_source_sha256 && code(prints.page_source_sha256)), dl('Visible text', prints.visible_text_sha256 && code(prints.visible_text_sha256)), dl('Page structure', prints.structure_sha256 && code(prints.structure_sha256)), icon ? [dl('Icon', code(icon.sha256)), dl('Icon search number', code(String(icon.icon_hash)))] : [])) : null,
      (r.site_files || []).some(f => f.text) ? sect('folder-open', 'Files published by the website', r.site_files.filter(f => f.text).length, r.site_files.filter(f => f.text).map(f => [h('h3', {}, f.name), h('pre', {tabindex: '0'}, f.text)])) : null,
      r.blocked_requests.length ? sect('ban', 'Refused during capture', r.blocked_requests.length, table(['Reason', 'Address'], r.blocked_requests.slice(0, 50).map(b => [b.reason, code(b.url)]), '')) : null,
      sect('text', 'Visible text', '', h('pre', {tabindex: '0'}, j.text || 'None')),
  ].filter(Boolean);

  put(body, h('p', {class: 'crumb'}, h('a', {href: `#/case/${c.id}/web`}, 'Captures')),
    h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, r.title || r.requested_url), h('div', {class: 'row'}, tag(OUT, r.outcome), r.outcome === 'captcha' && can('analyst') ? solve(id, () => location.hash = `#/case/${c.id}/web`) : null, )), r.outcome === 'ok' ? null : h('p', {}, r.detail),
      warn.map(w => h('div', {class: 'note warn'}, w)),
      h('dl', {}, dl('Address', code(r.requested_url)), r.final_url && r.final_url.replace(/\/$/, '') !== r.requested_url.replace(/\/$/, '') ? dl('Ends at', code(r.final_url)) : [], dl('Captured', `${when(r.accessed_utc)} (UTC ${r.accessed_utc.slice(0, 19).replace('T', ' ')})`), dl('Answer', `${r.scheme} ${r.http_status || 'no answer'}, server ${r.server_ips.join(', ') || 'unknown'}`),
        reg ? dl('Domain', reg.error ? (/urlopen|SSL|timed out|Errno/i.test(reg.error) ? 'The registry did not answer' : reg.error) : `Registered ${(reg.registered || '?').slice(0, 10)}, expires ${(reg.expires || '?').slice(0, 10)}, ${reg.registrar || 'registrar not given'}`) : [], dl('Captured with', `${r.browser}, exit route ${r.exit_route}, sandbox ${r.browser_sandbox ? 'on' : 'off'}.${/^Obscura/.test(r.browser) ? ' The pictures can differ from Chrome.' : ''}`), dl('Screenshot', sha ? shaButton(sha) : ''))),
    failCard(id, j),
    h('div', {class: 'card seenlist'}, seen.map(([ic, name, l, f, none], i) => line(ic, name, l, f, none, () => openPanel('What the page shows', r.final_url || r.requested_url, found, i)))),
    copyCard(id, j),
    h('div', {class: 'card'}, h('h2', {}, 'Technical details'),
      r.inside ? null : h('p', {class: 'soft'}, 'Older capture, some details missing'),
      tiles('Technical details', r.final_url || r.requested_url, tech)));
}

// ---- the saved website: its files and the links that were not opened, in one window ----
const FILEICON = {page: 'file-code', style: 'braces', picture: 'image', font: 'type', screenshot: 'image', script: 'terminal'};
const linkSeg = u => { try { const x = new URL(u), p = x.pathname.split('/').filter(Boolean); return x.search ? [x.host, ...(p.length ? p : ['/']), x.search] : [x.host, ...(p.length ? p : ['/'])]; } catch { return [u]; } };
const notText = f => ({body: h('div', {class: 'xnone'}, icon(f.icon), h('p', {}, `${size(f.size)}, not text`))});
/* What the file window shows of one capture: saved website, evidence files, links not opened. */
const fileViews = (id, d, saved) => [
  d && {id: 'web', icon: 'globe', name: 'Website', list: d.files.map(f => ({...f, seg: f.path.split('/'), icon: FILEICON[f.kind] || 'file'})), open: async f => {
    const shot = f.kind === 'screenshot' && d.pages.find(p => p.shot === f.path), info = h('p', {class: 'xinfo mono'}, f.url);
    if (shot) return {info, body: picture(`captures/${id}/file?name=${encodeURIComponent(shot.picture)}`, {class: 'shot', alt: 'SCREENSHOT ' + f.url})};
    return f.kind === 'font' || f.kind === 'picture' ? {info, ...notText(f)} : {info, text: await (await blob(`captures/${id}/tree?path=` + encodeURIComponent(f.path))).text()};
  }},
  saved && {id: 'saved', icon: 'archive', name: 'Saved files', list: saved.map(f => ({...f, seg: f.name.split('/'), icon: /\.(png|jpe?g|gif|webp|svg|ico)(\.saved)?$/i.test(f.name) ? 'image' : /woff|ttf|otf/i.test(f.name) ? 'type' : /css/i.test(f.name) ? 'braces' : /html/i.test(f.name) ? 'file-code' : 'file-text'})), open: async f => {
    const path = `captures/${id}/file?name=${encodeURIComponent(f.name)}`, acts = save(path + '&download=1', f.name.split('/').pop(), 'Download'), info = h('div', {class: 'xinfo'}, shaButton(f.sha256));
    if (/\.png$/i.test(f.name)) return {acts, info, body: picture(path, {class: 'shot', alt: f.name})};
    const t = await readText(path); return t == null ? {acts, info, ...notText(f)} : {acts, info, text: t};
  }},
  d && d.links.length && {id: 'left', icon: 'link-2-off', name: 'Not opened', list: d.links.map(l => ({...l, seg: linkSeg(l.url), icon: 'link'})), open: l => ({copy: l.url, acts: takeButton(d.case_id, l.url, l.from), body: h('dl', {class: 'xlink'}, h('dt', {}, 'Address'), h('dd', {}, code(l.url)), l.from ? [h('dt', {}, 'Found on'), h('dd', {}, code(l.from))] : null, l.text ? [h('dt', {}, 'Link text'), h('dd', {}, l.text)] : null)})},
].filter(Boolean);
/* own: the capture page shows the pictures itself and adds the evidence files */
function copyCard(id, own) {
  const box = h('section', {class: 'card'}, h('h2', {}, 'Website copy'), h('p', {class: 'empty'}, 'Loading'));
  (async () => {
    const d = own && !own.clone ? null : await api(`captures/${id}/tree`), views = fileViews(id, d, own && own.files), NAMES = {web: 'Website files', saved: 'Saved files', left: 'Links not opened'};
    const pages = d && !own ? d.pages.filter(p => p.picture).map(p => ({icon: p.view === 'phone' ? 'smartphone' : 'file-code', name: p.label, url: p.url, file: p.picture})) : [];
    put(box, h('div', {class: 'row between'}, h('h2', {}, d ? 'Website copy and files' : 'Files'), d ? h('div', {class: 'row'}, localButton(id, ''), save(`captures/${id}/website.zip`, `WEBSITE_${id}.zip`, 'Download website', 'second')) : null),
      pages.length ? strip(id, pages) : null,
      h('div', {class: 'tiles big3'}, views.map(v => h('button', {type: 'button', 'aria-haspopup': 'dialog', onclick: () => openExplorer('Files', d && d.pages[0] ? d.pages[0].url : '', views, v.id)}, icon(v.icon), h('span', {}, NAMES[v.id]), h('b', {}, v.id === 'left' && d.left > v.list.length ? d.left : v.list.length)))));
  })().catch(e => put(box, h('h2', {}, 'Website copy'), h('p', {class: 'empty'}, e.message)));
  return box;
}
/* Saved pages side by side. One press opens the picture in full, and the next ones follow by sliding. */
const pageShot = (id, p) => ({icon: p.icon, name: p.name, body: () => [p.url ? h('p', {class: 'mono small'}, p.url) : null, picture(`captures/${id}/file?name=${encodeURIComponent(p.file)}`, {class: 'shot' + (p.icon === 'smartphone' ? ' narrow' : ''), alt: `WEBSITE_SCREENSHOT, ${p.name}: ${p.url || ''}`})]});
const strip = (id, pages) => h('div', {class: 'strip2 pics'}, pages.map((p, i) => h('button', {type: 'button', 'aria-haspopup': 'dialog', onclick: () => openPanel('Pictures', '', pages.map(q => pageShot(id, q)), i)}, picture(`captures/${id}/file?name=${encodeURIComponent(p.file)}`, {alt: ''}), h('b', {}, p.name), h('small', {}, (p.url || '').replace(/^https?:\/\//, '')))));
/* One line of the page: its name on the left, what was found beside it from left to right. */
const line = (ic, name, l, f, none, all) => h('section', {class: 'line1'}, h('h3', {}, icon(ic), name, h('small', {}, l.length)), l.length ? f(l) : h('p', {class: 'empty'}, none), l.length ? h('button', {type: 'button', class: 'second', 'aria-haspopup': 'dialog', 'aria-label': 'Open ' + name, onclick: all}, 'Open', icon('chevron-right')) : null);

/* Where the page leads. Another website is taken only when a person asks for it. */
const takeButton = (cid, url, from) => can('analyst') ? h('button', {type: 'button', class: 'tiny second', onclick: act(async () => { const q = await api(`cases/${cid}/captures`, 'POST', {urls: url, purpose: 'Linked from ' + from, scope: ''}); if (q.errors.length && !q.requested.length) throw new Error(q.errors[0]); toast('Capture requested. See Captures'); })}, 'Capture') : null;
function linkCard(c, r) {
  const own = (() => { try { return new URL(r.final_url).hostname.replace(/^www\./, ''); } catch { return ''; } })(), seen = new Map();
  ((r.page || {}).links || []).forEach(l => { try { const u = new URL(l.href); if (!/^https?:$/.test(u.protocol)) return; u.hash = ''; if (!seen.has(u.href)) seen.set(u.href, [u, l.text]); } catch { /* not an address */ } });
  const out = [...seen.values()].filter(([u]) => u.hostname.replace(/^www\./, '') !== own);
  return out.length ? {icon: 'external-link', name: 'Links to other websites', count: out.length, body: () => table(['Address', 'Text', ''], out.slice(0, 200).map(([u, t]) => [code(u.href), t, takeButton(c.id, u.href, r.final_url)]), '')} : null;
}
