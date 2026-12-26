'use strict';
const NOTICE = {waiting: ['Waiting for your decision', 'warn'], approved: ['Notice generated', 'ok'], declined: ['No notice', '']};
const noticeFiles = (id, l) => table(['File', 'SHA-256', ''], l.map(n => [n.name, shaButton(n.sha256), save(`sites/${id}/notice?name=` + encodeURIComponent(n.name), n.name, 'Download')]), '');

/* The approval form. Red flags start unticked: the person ticks what was really checked. */
function noticeForm(s, done) {
  const cl = s.profile.classification, prev = s.verified.current && s.verified.review ? s.verified.review : null, was = prev ? prev.flags : {}, o = S.notice.officer; // last used details
  const flags = s.profile.flags.filter(f => f.state === 'hit').map(f => h('label', {class: 'check flagtick'}, h('input', {type: 'checkbox', name: 'flag', value: f.id, checked: was[f.id] === 'confirmed'}), h('span', {}, h('b', {}, f.label), h('span', {class: 'small soft'}, ' ' + f.reason))));
  const types = [['other', "Other — officer's independent finding"], ...s.types.filter(([id]) => id !== 'other')];
  const priorType = prev && prev.website_type !== 'benign' ? prev.website_type : null;
  const typeInput = select('website_type', types, priorType || (cl.type === 'benign' ? 'other' : cl.type));
  const finding = h('textarea', {name: 'finding', placeholder: 'Describe your own finding. Separate what you observed from what was reported.'});
  const findingStatus = h('p', {class: 'small soft'});
  const format = h('button', {type: 'button', class: 'second'}, 'Format with local AI');
  format.addEventListener('click', act(async () => {
    const r = await api(`sites/${s.id}/notice/format`, 'POST', {finding: finding.value});
    finding.value = r.finding;
    findingStatus.textContent = r.local_ai ? 'Formatted by the local AI. Review and edit the wording before generating.' : 'The local AI was unavailable. Your wording is kept as entered.';
  }));
  const findingBox = h('div', {class: 'notice gap'}, h('h3', {}, "Officer's independent finding"),
    field('Finding for the notice', finding, 'Required for Other'), h('div', {class: 'row gap'}, format), findingStatus);
  const showFinding = () => { findingBox.hidden = typeInput.value !== 'other'; finding.required = typeInput.value === 'other'; };
  typeInput.addEventListener('change', showFinding);
  showFinding();
  const to = h('textarea', {name: 'to', required: true}); to.value = s.to.join('\n');
  const agreed = h('input', {type: 'checkbox', name: 'approved'}), go = h('button', {disabled: true}, 'Approve and generate notice');
  agreed.addEventListener('change', () => go.disabled = !agreed.checked);
  const ticked = (f, n) => [...f.querySelectorAll(`[name=${n}]:checked`)].map(x => x.value);
  const f = form(async d => {
    go.textContent = 'Generating';
    try {
      await api(`sites/${s.id}/notice`, 'POST', {approved: agreed.checked, fingerprint: s.fingerprint, website_type: d.website_type, fraud_type: d.fraud_type, finding: d.finding, flags: ticked(f, 'flag'), formats: ticked(f, 'format'), to: d.to, reference: d.reference, remarks: d.remarks, officer: Object.fromEntries(S.notice.fields.map(([k]) => [k, d['o_' + k]]))});
    } finally { go.textContent = 'Approve and generate notice'; }
    toast('Notice generated'); await done();
  },
  s.profile.capture && !s.profile.capture.screenshot_sha256 ? h('div', {class: 'note warn'}, 'Page could not be viewed') : null,
  h('div', {class: 'row between'}, h('h3', {}, 'Red flags you have checked'), h('button', {type: 'button', class: 'tiny second', onclick: () => f.querySelectorAll('[name=flag]').forEach(x => x.checked = true)}, 'Tick all')), flags,
  h('h3', {}, 'Classification'), h('div', {class: 'pair'}, field('Website type', typeInput), field('Fraud type', select('fraud_type', s.frauds, (prev && prev.fraud_type) || cl.fraud || 'other'))), findingBox, field('Remarks', h('textarea', {name: 'remarks'}), '(printed in the notice)'),
  h('h3', {}, 'Notice details'), h('div', {class: 'pair'}, S.notice.fields.map(([k, t]) => field(t, h('input', {name: 'o_' + k, required: true, value: o[k] || '', placeholder: k === 'rank' ? 'DIG' : ''}))), field('Reference number', h('input', {name: 'reference'}))), field('Recipient', to, '(one per line)'),
  h('h3', {}, 'Files'), h('div', {class: 'checks'}, S.notice.formats.map(([k, t]) => h('label', {class: 'check'}, h('input', {type: 'checkbox', name: 'format', value: k, checked: true}), t))),
  h('div', {class: 'ask'}, h('label', {class: 'check'}, agreed, 'I checked the website and evidence, chose the legal basis and recipient, and approve this notice'), h('div', {class: 'row gap'}, go)));
  return h('div', {class: 'notice'}, f);
}
const declineBox = (id, done) => { const why = h('input', {placeholder: 'ABC', 'aria-label': 'Reason for no notice'}); return h('div', {class: 'declinebox'}, why, h('button', {type: 'button', class: 'second', onclick: act(async () => { await api(`sites/${id}/decline`, 'POST', {reason: why.value}); toast('No notice'); await done(); })}, 'Do not generate')); };
const again = (id, done) => h('button', {class: 'tiny second', onclick: act(async () => { await api(`sites/${id}/reconsider`, 'POST', {}); await done(); })}, 'Decide again');

/* On a website's own page. */
function noticeCard(s, reload) {
  const st = s.flag && s.flag.state, body = h('div'), open = () => put(body, noticeForm(s, reload), h('div', {class: 'gap'}, declineBox(s.id, reload)));
  return h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Section 79(3)(b) notice'), st ? tag(NOTICE, st) : null), s.flag && s.flag.changed ? h('div', {class: 'note warn'}, 'Analysis changed, decide again') : null,
    !st ? h('p', {class: 'small soft'}, 'You can make an independent officer finding even when the automated result is benign or low risk. Choose Other to enter it.') : null,
    s.notices.length ? noticeFiles(s.id, s.notices) : null,
    can('analyst') ? st && st !== 'waiting' ? again(s.id, reload) : h('button', {class: 'second', onclick: ev => { ev.currentTarget.remove(); open(); }}, st ? 'Review and decide' : 'Prepare a notice') : null, body);
}

async function flaggedView() {
  const l = await api('flagged'), pick = k => l.filter(x => x.flag.state === k), reload = async () => { await render(); };
  const head = s => h('div', {class: 'flagrow'}, h('div', {class: 'thumb'}, s.shot ? picture(`captures/${s.shot}/file?name=screenshot.png`, {alt: 'WEBSITE_SCREENSHOT ' + s.url}) : h('span', {class: 'small soft'}, 'No screenshot')),
    h('div', {}, h('h3', {}, h('a', {href: `#/case/${s.case_id}/sites/${s.id}`}, s.url)), h('div', {class: 'row tight'}, s.score ? tag(LEVEL, s.score.level) : null, s.score ? h('span', {class: 'small'}, `score ${s.score.percent}`) : null, standing(s.status)), h('p', {class: 'small'}, s.type || 'Not classified', h('br'), h('span', {class: 'soft'}, s.complaints.length ? 'Complaint ' + s.complaints.join(', ') : s.case))));
  const card = s => {
    const body = h('div'), b = h('button', {onclick: act(async () => { if (body.firstChild) return put(body); put(body, noticeForm(await api('sites/' + s.id), reload)); })}, 'Review');
    return h('div', {class: 'card'}, head(s), s.flag.changed ? h('div', {class: 'note warn gap'}, 'Analysis changed, decide again') : null, can('analyst') ? h('div', {class: 'row between gap'}, b, declineBox(s.id, reload)) : null, body);
  };
  const w = pick('waiting'), a = pick('approved'), n = pick('declined');
  const kinds = [['waiting', 'To decide', w, card], ['approved', 'Notice generated', a, s => h('div', {class: 'card'}, head(s), h('div', {class: 'under'}, h('p', {class: 'small soft'}, `${s.flag.reference}, ${s.flag.who}, ${when(s.flag.time)}`), noticeFiles(s.id, s.notices), can('analyst') ? again(s.id, reload) : null))], ['declined', 'No notice', n, s => h('div', {class: 'card'}, head(s), h('div', {class: 'under'}, h('p', {class: 'small soft'}, `${s.flag.who}, ${when(s.flag.time)}${s.flag.reason ? ': ' + s.flag.reason : ''}`), can('analyst') ? again(s.id, reload) : null))]];
  const bar = h('div', {class: 'tabs', role: 'tablist'}), list = h('div', {class: 'flaglist'});
  const show = k => { flaggedView.at = k; put(bar, kinds.map(([x, t, y]) => h('button', {type: 'button', role: 'tab', 'aria-selected': String(x === k), class: x === k ? 'on' : '', onclick: () => show(x)}, t, h('small', {}, y.length)))); const [, , y, f] = kinds.find(x => x[0] === k); put(list, y.length ? y.map(f) : h('p', {class: 'empty'}, 'None')); };
  put($('#app'), h('h1', {}, 'Flagged'), bar, list); show(flaggedView.at || 'waiting');
}
