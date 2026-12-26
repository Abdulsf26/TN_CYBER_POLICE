'use strict';
// Settings: confidence weights and retries. Also the small confidence bar used on every page.
const SETTINGS = () => [['connect', 'Connections'], ['model', 'AI model'], ['setup', 'Setup'], ...(S.user.role === 'admin' ? [['users', 'Users'], ['office', 'Office']] : [])];
const DEVELOPER = () => [['rules', 'Rules'], ['confidence', 'Confidence'], ['retries', 'Retries'], ['learning', 'Learning']];
const sure = (pc, label = 'Confidence') => pc == null ? h('span', {class: 'soft'}, 'Not rated') : h('span', {class: 'sure'}, h('meter', {min: 0, max: 100, low: 40, high: 75, optimum: 100, value: pc, 'aria-label': `${label} ${pc} percent`}), h('b', {}, pc + '%'));

const nums = (name, value, usual, max, edit, label) => h('span', {class: 'numbox'}, h('input', {type: 'number', name, value: String(value), min: '0', max: String(max), required: true, disabled: !edit, 'aria-label': label}), h('span', {class: 'small soft'}, value === usual ? '' : 'usual ' + usual));

async function confidenceView() {
  const d = await api('tuning'), edit = can('admin'), g = d.groups, box = h('div', {class: 'note'});
  const block = (key, title) => h('div', {class: 'card'}, h('h2', {}, title), h('div', {class: 'tune'}, g[key].map(x => h('div', {class: 'tuneline'}, h('span', {}, x.name), nums(`${key}.${x.id}`, x.value, x.usual, 99, edit, x.name + ', percent')))));
  const f = form(async o => {
    const b = {};
    for (const [k, v] of Object.entries(o)) { const [a, i] = k.split('.'); (b[a] = b[a] || {})[i] = v; }
    await api('tuning', 'POST', b); toast('Saved'); confidenceView();
  }, block('links', 'Connections'),
    block('sources', 'Sources'),
    block('proof', 'Red flags'),
    block('limits', 'Limits'),
    edit ? h('div', {class: 'row savebar'}, h('button', {}, 'Save'), h('button', {type: 'button', class: 'second', onclick: act(async () => { if (confirm('Put all weights and limits back to the usual values?')) { await api('tuning/reset', 'POST', {part: 'weights'}); confidenceView(); } })}, 'Usual values')) : null);
  const val = n => Math.min(99, Math.max(0, Number(f.elements[n].value) || 0)) / 100;
  const show = () => {
    const app = val('sources.app'), join = (...ks) => Math.round(100 * Math.min(.99, 1 - ks.reduce((a, k) => a * (1 - val('links.' + k) * app), 1)));
    const name = pc => pc >= 100 * val('limits.strong') ? 'strong' : pc >= 100 * val('limits.medium') ? 'medium' : 'weak';
    put(box, h('p', {}, h('b', {}, 'Result')), [['The same nameserver only', join('ns')], ['The same IP address only', join('ip')], ['The same IP address and nameserver', join('ip', 'ns')], ['The same UPI ID', join('pay')], ['The same IP address, and registered together', join('ip', 'born')]].map(([t, pc]) => h('div', {class: 'tuneline'}, h('span', {}, t), h('span', {class: 'row tight'}, sure(pc, t), tag(STRENGTH, name(pc))))));
  };
  f.addEventListener('input', show);
  put($('#app'), h('h1', {}, 'Confidence'), box, f);
  show();
}

async function retriesView() {
  const [d, f] = await Promise.all([api('tuning'), api('fallbacks')]), edit = can('admin');
  put($('#app'), h('h1', {}, 'Retries'),
    form(async o => {
      const b = {retry: {}};
      for (const [k, v] of Object.entries(o)) { const [i, w] = k.split('.'); (b.retry[i] = b.retry[i] || {})[w] = v; }
      await api('tuning', 'POST', b); toast('Saved'); retriesView();
    }, h('div', {class: 'card'}, table(['Step', 'Retries (0 to 10)', 'First wait in seconds'], d.retry.map(r => [h('b', {}, r.name), nums(r.id + '.times', r.times, r.usual, 10, edit, r.name + ', retries'), nums(r.id + '.wait', r.wait, r.usual_wait, 300, edit, r.name + ', seconds')]), '')),
    edit ? h('div', {class: 'row savebar'}, h('button', {}, 'Save'), h('button', {type: 'button', class: 'second', onclick: act(async () => { if (confirm('Put all retries back to the usual values?')) { await api('tuning/reset', 'POST', {part: 'retry'}); retriesView(); } })}, 'Usual values')) : null),
    form(async o => { await api('fallbacks', 'POST', Object.fromEntries(f.switches.map(x => [x.id, !!o[x.id]]))); toast('Saved'); }, h('div', {class: 'card'}, h('h2', {}, 'When a page cannot be opened'), f.switches.map(x => h('label', {class: 'check'}, h('input', {type: 'checkbox', name: x.id, checked: x.on, disabled: !edit}), h('span', {}, x.name))), edit ? h('div', {class: 'gap'}, h('button', {}, 'Save')) : null)),
    edit ? form(async d => { await api('routes', 'POST', d); toast('Saved'); }, h('div', {class: 'card'}, h('h2', {}, 'Exit routes'), field('Routes', h('textarea', {name: 'routes', spellcheck: 'false'}, S.routes.join('\n')), '(one per line)'), h('div', {class: 'gap'}, h('button', {}, 'Save')))) : null);
}

async function officeView() {
  const o = await api('public/office'), f = (k, t, type = 'text') => field(t, h('input', {name: k, value: o[k] || '', type, maxlength: 300}));
  put($('#app'), h('h1', {}, 'Office'), form(async d => { await api('office', 'POST', d); document.dispatchEvent(new Event('office-changed')); toast('Saved'); },
    h('div', {class: 'card'}, h('h2', {}, 'Name and address'), h('div', {class: 'pair'}, f('office', 'Office'), f('address', 'Address'), f('phone', 'Phone'), f('email', 'Email', 'email'))),
    h('div', {class: 'card'}, h('h2', {}, 'Grievance officer'), h('div', {class: 'pair'}, f('officer', 'Name'), f('officer_post', 'Designation'), f('officer_phone', 'Phone'), f('officer_email', 'Email', 'email'))), h('button', {}, 'Save')));
}
