/* Complaints from the public page, as the officers see them. */
const STAGE = [['Received', 'warn'], ['Being examined', 'warn'], ['Waits for an officer', 'bad'], ['Checked', 'ok']];
const WISH = {correct: 'Correct', delete: 'Delete', withdraw: 'Withdraw consent', copy: 'Copy of the data', grievance: 'Grievance'};
const WAY = [['Received', 'warn'], ['Being examined', 'info'], ['Waits for an officer', 'bad'], ['Checked', 'ok']];
/* What a complaint says, what was found in it and its websites, side by side. */
async function complaintInside(x) {
  const d = await api('complaints/' + x.id), people = d.entities.filter(e => !['date', 'time'].includes(e.type));
  const ticket = d.ticket || x.ticket;
  return {title: ticket || x.ref, sub: x.category || 'Category not given', body: [facts([...(ticket ? [['Number given to complainant', mono(ticket)]] : []), ['Date', x.date && /^\d{4}-/.test(x.date) ? day(x.date) : x.date || day(x.created)], ['Source', ticket ? 'Public page' : x.file], ['Progress', tag(WAY, x.progress)], ['Case', h('a', {href: '#/case/' + x.case_id}, x.case_title)]]),
    part('What was reported', h('p', {class: 'story'}, d.narrative || 'No text')),
    d.sites.length ? part('Websites', h('ul', {class: 'lines'}, d.sites.slice(0, 8).map(s => h('li', {}, h('a', {href: `#/case/${x.case_id}/sites/${s.id}`}, s.host), s.score ? tag(LEVEL, s.score.level) : h('small', {}, 'Not checked'))))) : null,
    people.length ? part('Identifiers', h('ul', {class: 'lines'}, people.slice(0, 10).map(e => h('li', {}, h('span', {class: 'mono'}, e.value), h('small', {}, TYPE[e.type] || e.type)))), people.length > 10 ? h('p', {class: 'small'}, `and ${people.length - 10} more`) : null) : null],
    acts: h('a', {class: 'btn', href: `#/case/${x.case_id}/complaints/${x.id}`}, 'Open complaint')};
}
const complaintTable = l => cardTable(['Complaint / ticket number', 'Date', 'Category', 'What was reported', 'Websites', 'Progress'], l, x => [h('a', {class: 'nb', href: `#/case/${x.case_id}/complaints/${x.id}`}, x.ticket || x.ref), h('span', {class: 'nb'}, (x.date && /^\d{4}-/.test(x.date) ? day(x.date) : x.date || day(x.created)).replace(/ \d\d:\d\d$/, '')), shortType([x.category || 'Not given', 0])[0], h('div', {class: 'clip one'}, x.narrative), some(x.sites), tag(WAY, x.progress)], complaintInside, 'No complaints yet. They come from Automate or from the public page');

async function ticketsView() {
  const me = alive, [d, req, all] = await Promise.all([api('tickets'), api('requests'), api('complaints')]);
  if (me !== alive) return;
  const st = ticketsView.s = ticketsView.s || {way: -1, from: '', q: '', n: 50}, out = h('div'), bar = h('div', {class: 'pills', role: 'group', 'aria-label': 'Progress'});
  const q = h('input', {type: 'search', value: st.q, placeholder: 'NUMBER, CATEGORY, WORD', 'aria-label': 'Search'}), from = select('from', [['', 'All sources'], ['public', 'Public page'], ['file', 'Files']], st.from);
  const draw = () => {
    const w = st.q.trim().toLowerCase(), l = all.rows.filter(x => (!st.from || (st.from === 'public') === !!x.ticket) && (!w || [x.ticket, x.ref, x.category, x.narrative, x.case_title].join(' ').toLowerCase().includes(w)));
    put(bar, [['All', -1], ...WAY.map(([t], i) => [t, i])].map(([t, i]) => h('button', {type: 'button', 'aria-pressed': String(st.way === i), onclick: () => { st.way = i; st.n = 50; draw(); }}, t, h('b', {}, l.filter(x => i < 0 || x.progress === i).length))));
    const r = l.filter(x => st.way < 0 || x.progress === st.way);
    put(out, complaintTable(r.slice(0, st.n)), r.length > st.n ? h('button', {class: 'second gap', onclick: () => { st.n += 100; draw(); }}, `Show more (${r.length - st.n})`) : null);
  };
  q.addEventListener('input', () => { st.q = q.value; st.n = 50; draw(); }); from.addEventListener('change', () => { st.from = from.value; draw(); });
  const stuck = d.tickets.filter(t => t.state === 'problem' || !t.complaint_id);
  put($('#app'), h('div', {class: 'row between head'}, h('h1', {}, 'Complaints'), h('div', {class: 'row'}, d.on ? h('a', {class: 'plainlink', href: 'portal.html', target: '_blank', rel: 'noopener'}, 'Visit', icon('external-link')) : null, can('admin') ? flipButton(d.on, 'Public page', async () => { await api('tickets/' + (d.on ? 'off' : 'on'), 'POST', {}); toast(d.on ? 'Public page is off' : 'Public page is on'); render(); }, d.on ? 'On. Press to switch off' : 'Off. Press to switch on') : null, can('analyst') ? [save('complaints/backup.xlsx', `COMPLAINTS_${new Date().toISOString().slice(0, 10)}.xlsx`, [icon('download'), 'Back up'], 'second')] : null)),
    stuck.length ? h('section', {class: 'card'}, h('h2', {}, 'New tickets'), table(['Ticket', 'Registered', 'Given as', 'Progress', ''], stuck.map(t => [mono(t.ticket), when(t.created), `${t.spoken ? 'Voice' : 'Text'}, ${t.language === 'ta' ? 'Tamil' : 'English'}`, t.state === 'problem' ? h('span', {}, tag({p: ['Problem', 'bad']}, 'p'), h('div', {class: 'small'}, t.error)) : tag(STAGE, t.progress), h('a', {href: `#/case/${t.case_id}/files`}, 'Open')]), '')) : null,
    h('div', {class: 'tools'}, h('div', {class: 'find2'}, icon('search'), q), from, bar), out,
    req.length ? h('section', {class: 'card'}, h('h2', {}, 'Requests about personal data'), table(['Ticket', 'Request', 'Text', 'Received', 'Answer'], req.map(r => [mono(r.ticket), WISH[r.kind], r.text, when(r.created), r.done ? h('span', {}, r.answer, h('div', {class: 'small'}, `${r.done_by}, ${when(r.done)}`)) : can('analyst') ? form(async x => { await api(`requests/${r.id}/done`, 'POST', x); toast('Answered'); render(); }, h('div', {class: 'row tight'}, h('input', {name: 'answer', class: 'slim', required: true, 'aria-label': 'Answer to ' + r.ticket}), h('button', {class: 'tiny'}, 'Answer'))) : 'Open']), '')) : null);
  draw();
  if (d.tickets.some(t => t.state === 'received' || t.progress === 1)) timer = setTimeout(() => me === alive && !document.activeElement.closest('main input') && !document.querySelector('dialog[open]') && ticketsView(), 5000);
}
