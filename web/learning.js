'use strict';
// Website type: the recommendation, what each of the twelve inputs said, and what officers taught the engine.

function typeCard(cl) {
  return h('div', {class: 'card'}, h('h2', {}, 'Recommended website type'), !cl ? h('p', {class: 'empty'}, 'Not classified') : [
    cl.unsure ? h('div', {class: 'note warn'}, cl.type === 'undetermined' ? 'No certain type' : 'Low confidence') : null,
    rows([['Website type', h('span', {}, h('b', {}, cl.type_label), ' ', sure(Math.round(cl.confidence * 100)))],
      ...(cl.harm != null && cl.confidence !== .9 ? [['Harmful at all', sure(cl.harm)]] : []),
      ['Fraud type', h('span', {}, cl.fraud_label, ' ', cl.fraud_confidence != null && cl.fraud ? sure(Math.round(cl.fraud_confidence * 100)) : null)],
      ...(cl.alternatives.length ? [[cl.type === 'undetermined' ? 'Closest types' : 'Also fits', cl.alternatives.map(a => h('div', {}, a.label + (a.share != null ? `, ${a.share}%` : '')))]] : []),
      ...(cl.basis && cl.basis.length > 1 ? cl.basis.map(x => [x.by, x.said + (x.confidence != null ? `, ${x.confidence}% on its own` : x.effect == null ? `, counts ${x.counts}%` : `, changes the confidence by ${x.effect > 0 ? '+' : ''}${x.effect} points`)]) : [])]),
    h('p', {class: 'small'}, 'Because: ' + cl.why.join('; ')),
    cl.model ? h('p', {class: 'small'}, `Model ${cl.model.model}: ` + (cl.model.error || `${cl.model.type_label}. ${cl.model.reason}`)) : null,
    cl.learned ? h('p', {class: 'small soft'}, `Learned from ${cnt(cl.learned, 'decision')}`) : null]);
}

const signed = n => (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n).toFixed(1);
// a bar to the right speaks for, a bar to the left against. The number stands next to it, so colour is never needed.
const bar = (v, most, what) => { const w = Math.min(50, 50 * Math.abs(v) / most); const b = h('span', {class: 'bar', role: 'img', 'aria-label': `${what} ${signed(v)}`}, h('i', {class: v < 0 ? 'less' : 'more'})); b.firstChild.style.width = w + '%'; b.firstChild.style[v < 0 ? 'right' : 'left'] = '50%'; return h('span', {class: 'barbox'}, b, h('span', {class: 'num'}, signed(v))); };

function inputsCard(cl) {
  const has = cl.inputs.filter(i => i.signs.length), none = cl.inputs.filter(i => !i.signs.length);
  const line = i => h('details', {class: 'input'}, h('summary', {}, h('span', {class: 'iname'}, i.name), bar(i.type, 3.5, 'For the type'), bar(i.harm, 3.5, 'For harmful')),
    h('div', {class: 'wrap'}, table(['Sign', 'For this type', 'For harmful', ''], i.signs.map(s => [s.say, signed(s.type), signed(s.h), h('span', {class: 'small soft'}, [s.other ? 'Rather: ' + s.other : '', s.learned ? 'Changed by learning' : ''].filter(Boolean).join('. '))]), '')),
    i.speaks_for && i.speaks_for !== cl.about ? h('p', {class: 'small'}, `Speaks for: ${i.speaks_for}`) : null, i.trust !== 100 || i.trust_harm !== 100 ? h('p', {class: 'small soft'}, `Counts ${i.trust}% for the type, ${i.trust_harm}% for harmful`) : null);
  return h('div', {class: 'card'}, h('h2', {}, 'How the type was found'),
    h('div', {class: 'inputs'}, h('div', {class: 'input ihead', 'aria-hidden': 'true'}, h('span', {class: 'iname'}, 'Input'), h('span', {}, 'This type'), h('span', {}, 'Harmful')), has.map(line)),
    none.length ? h('details', {class: 'gap'}, h('summary', {}, `${cnt(none.length, 'input')} without a sign`), rows(none.map(i => [i.name, i.note]))) : null);
}

function taughtNote(l) {
  if (!l) return toast('Decision saved');
  if (!l.used) return toast('Decision saved');
  toast(l.changed.length ? `Decision saved, ${cnt(l.changed.length, 'sign')} changed` : 'Decision saved');
  if (l.changed.length) $('#app').prepend(h('div', {class: 'note', role: 'status'}, h('b', {}, 'Learned from your decision'), table(['Sign', 'Input', 'Points for', 'Change'], l.changed.map(c => [c.sign, c.input, c.for, signed(c.change)]), '')));
}

const LESSON = {on: ['Counts', 'ok'], off: ['Switched off', 'warn'], replaced: ['Replaced by a later decision', '']};
async function learningView() {
  const d = await api('learning'), edit = can('admin'), g = d.settings;
  put($('#app'), h('h1', {}, 'Learning'),
    h('div', {class: 'card'},
      form(async o => { await api('learning', 'POST', {on: !!o.on, speed: o.speed, most: o.most}); toast('Saved'); learningView(); },
        h('label', {class: 'check'}, h('input', {type: 'checkbox', name: 'on', checked: g.on, disabled: !edit}), 'Use what was learned'),
        h('div', {class: 'tune'}, h('div', {class: 'tuneline'}, h('span', {}, d.names.speed), nums('speed', g.speed, 100, 200, edit, d.names.speed)), h('div', {class: 'tuneline'}, h('span', {}, d.names.most), nums('most', g.most, 70, 90, edit, d.names.most))),
        edit ? h('div', {class: 'row gap'}, h('button', {}, 'Save')) : null)),
    h('div', {class: 'card'}, h('h2', {}, `Lessons (${d.lessons.length})`), table(['Time', 'Officer', 'Website', 'Engine said', 'Officer decided', 'State', ''], d.lessons.map(l => [when(l.time), l.who, l.case_id ? h('a', {href: `#/case/${l.case_id}/sites/${l.site_id}`}, l.url) : l.url, l.said, l.agreed ? 'The same' : h('b', {}, l.right), tag(LESSON, l.state),
      edit && l.state !== 'replaced' ? h('button', {class: 'tiny second', 'aria-label': (l.state === 'on' ? 'Switch off the lesson from ' : 'Use the lesson from ') + l.url, onclick: act(async () => { await api(`learning/${l.id}/${l.state === 'on' ? 'off' : 'on'}`, 'POST', {}); learningView(); })}, l.state === 'on' ? 'Switch off' : 'Use again') : '']), 'No lessons yet')));
}
