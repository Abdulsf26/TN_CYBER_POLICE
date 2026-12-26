/* Scam families: which websites belong together, what they will be called next, and which few letters reach most of them. */
async function familiesView(key) {
  const me = alive, line = h('p', {class: 'netline'}), list = h('section', {class: 'card'}), plan = h('div', {class: 'halves even'});
  put($('#app'), h('div', {class: 'row between head'}, h('h1', {}, 'Network'), line), netTabs('families'), list, plan);
  const draw = async () => {
    const d = await api('families'); if (me !== alive) return;
    const many = d.families.filter(f => f.sites.length > 1);
    put(line, `${cnt(many.reduce((n, f) => n + f.sites.length, 0), 'website')} in ${many.length === 1 ? '1 family' : many.length + ' families'}`);
    put(list, openTable(['Family', 'Websites', 'Complaints', 'Risk', 'New names found'], d.families, f => [
      h('div', {class: 'two2'}, h('a', {href: '#/families/' + f.key, onclick: e => { e.preventDefault(); e.target.closest('tr').querySelector('.plus').click(); }}, f.name), h('small', {}, f.sites.length > 1 ? 'Since ' + day(f.sites[0].created || '') : 'Single website')),
      f.sites.length, f.complaints, tag(LEVEL, f.level), h('div', {}, f.next.length ? h('span', {class: 'tag bad'}, f.next.length + ' registered') : f.watch ? h('span', {class: 'tag ok'}, 'Watched') : '')], f => inside(f), 'No dangerous websites yet. Families appear here when captured websites share an account, a server, wording or page structure'));
    list.querySelectorAll('tbody tr').forEach((tr, i) => { if (d.families[i].key === key) { key = null; tr.querySelector('.plus').click(); } });
    put(plan, letters('Take websites down', d.plan.down, d.plan.websites), letters('Stop the payments', d.plan.money, d.plan.websites));
  };
  const letters = (title, l, all) => h('section', {}, h('h2', {}, title), l.length ? [h('p', {class: 'calm'}, `Write to these first. ${cnt(all, 'dangerous website')} without a notice.`), h('ol', {class: 'reach'}, l.map(x => { const i = h('i', {}); i.style.width = x.reach + '%';
    return h('li', {}, h('div', {}, h('b', {}, x.to), h('small', {}, x.what + (x.mail ? ', ' + x.mail : '')), h('p', {}, x.sites.map((s, n) => [n ? ', ' : '', h('a', {href: `#/case/${s.case_id}/sites/${s.id}`}, s.name)]))), h('span', {}, h('b', {}, x.reach + '%'), h('small', {}, 'reached')), h('em', {}, i)); }))] : h('p', {class: 'empty'}, 'Nothing open'));
  const inside = f => {
    const next = h('div', {}), foot = h('div', {class: 'inbar'});
    const names = async run => {
      const d = run ? await api(`families/${f.key}/check`, 'POST', {}) : await api(`families/${f.key}/next`);
      const reg = d.names.filter(n => n.state === 'registered'), rest = d.names.filter(n => n.state !== 'registered');
      const any = d.names.some(n => n.listed.length), heads = ['Name', 'State', ...(any ? ['Our lists'] : []), ''], row = n => [h('div', {class: 'two2'}, h('span', {class: 'mono'}, n.domain), h('small', {}, n.how)), n.state === 'registered' ? h('div', {class: 'two2'}, h('span', {class: 'tag bad'}, 'Registered'), h('small', {}, [n.created && day(n.created), n.registrar].filter(Boolean).join(', '))) : n.state === 'free' ? 'Not registered' : n.state === 'unknown' ? 'No answer' : 'Not checked', ...(any ? [n.listed.join(', ')] : []), n.state === 'registered' && can('analyst') ? h('button', {type: 'button', class: 'tiny', onclick: act(async () => { location.hash = `#/case/${await checkSite((n.domain.endsWith('.test') ? 'http://' : 'https://') + n.domain)}/run`; })}, 'Check website') : ''];
      put(next, d.names.length ? [table(heads, [...reg, ...rest].slice(0, Math.max(8, reg.length)).map(row), ''), rest.length > 8 ? h('details', {class: 'more2'}, h('summary', {}, `All ${d.names.length} names`), table(heads, [...reg, ...rest].slice(Math.max(8, reg.length)).map(row), '')) : null] : h('p', {class: 'empty'}, 'No names can be derived'));
      if (run) toast(reg.length ? `${cnt(reg.length, 'name')} already registered` : 'None of the names is registered');
    };
    if (can('analyst')) put(foot, h('button', {type: 'button', class: 'tiny', onclick: act(() => names(true))}, 'Look up the names'), h('button', {type: 'button', class: 'tiny second', onclick: act(async () => { await api(`families/${f.key}/watch`, 'POST', {on: !f.watch}); toast(f.watch ? 'Watch ended' : 'The names are looked up every 6 hours'); await draw(); })}, f.watch ? 'Stop watching' : 'Watch the names'), h('p', {}, 'A registered name is a lead. Only a check of the website shows whether it belongs to the family.'));
    names(false).catch(e => put(next, h('p', {class: 'empty'}, e.message)));
    return h('div', {}, h('div', {class: 'fam'}, h('section', {}, h('h3', {}, 'Websites'), h('ul', {class: 'ids'}, f.sites.map(s => h('li', {}, h('a', {href: `#/case/${s.case_id}/sites/${s.id}`}, s.name), h('small', {}, [s.level, s.created && 'registered ' + day(s.created), s.complaints && cnt(s.complaints, 'complaint')].filter(Boolean).join(', '))))),
      f.why.length ? [h('h3', {class: 'gap'}, 'Why they belong together'), h('ul', {class: 'why'}, f.why.map(w => h('li', {}, h('b', {class: 'plainb'}, w.a + ' and ' + w.b), h('span', {}, [...new Set(w.by.map(x => x.why))].slice(0, 4).join(', ')), h('small', {class: 'mono'}, w.by[0].detail))))] : null),
      h('section', {}, h('h3', {}, 'Names it may use next'), next)), foot);
  };
  await draw();
}

/* Two views of the same question: what belongs together? */
const netTabs = at => h('nav', {class: 'pills subtabs', 'aria-label': 'View'}, [['network', 'Map', S.linked], ['families', 'Families of websites', S.mirrors]].map(([k, t, n]) => h('a', {href: '#/' + k, 'aria-current': k === at ? 'page' : null}, t, n ? ' ' + n : '')));
