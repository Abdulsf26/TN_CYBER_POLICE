'use strict';
/* The three ways work comes in, all on the page Automate: a complaint file, one complaint, one website. */
const COMPLAINT_COLUMNS = ['Number', 'Date', 'Category', 'What was reported'];

/* One complaint entered by hand. Its websites are checked at once. */
function byHand() {
  const cats = h('datalist', {id: 'cats'}), today = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4).toISOString().slice(0, 10), wrong = h('p', {class: 'wrong', role: 'alert', hidden: true});
  api('stats').then(s => put(cats, s.categories.map(([c]) => h('option', {value: c})))).catch(() => 0);
  const f = form(async x => {
    wrong.hidden = true;
    let r; try { r = await api('complaints/new', 'POST', x); } catch (e) { wrong.textContent = e.message; wrong.hidden = false; f.elements[/already|number/i.test(e.message) ? 'number' : /date/i.test(e.message) ? 'date' : 'text'].focus(); return; }
    toast(r.sites ? `Stored. ${cnt(r.sites, 'website')} being checked` : 'Stored. No website in the text'); location.hash = `#/case/${r.case}/complaints/${r.id}`;
  }, h('div', {class: 'two'}, field('Number', h('input', {name: 'number', maxlength: 60, autocomplete: 'off', placeholder: 'AUTOMATIC'}), '(optional)'), field('Date', h('input', {name: 'date', type: 'date', value: today, max: today, required: true}))),
    field('Category', h('input', {name: 'category', maxlength: 200, 'list': 'cats', autocomplete: 'off'}), '(optional)'), cats, field('What was reported', h('textarea', {name: 'text', rows: 6, required: true, minlength: 5, maxlength: 20000})), wrong, h('div', {class: 'row end'}, h('button', {}, 'Save and check')));
  return f;
}

/* One website: checked with a risk score, or only opened and saved. */
function byWebsite(cases) {
  const word = keepUi('typed') || ''; keepUi('typed', '');
  const what = select('what', [['check', 'Check the risk'], ['save', 'Only open and save']]), pages = field('Pages', select('pages', [['10', '10'], ['20', '20'], ['40', '40'], ['80', '80']], '20')), speed = S.ready.obscura ? field('Capture', select('speed', [['full', 'Full'], ['quick', 'Quick']], 'full')) : null, extra = h('div', {class: 'two', hidden: true}, pages, speed);
  what.addEventListener('change', () => extra.hidden = what.value !== 'save');
  return form(async d => {
    if (d.what === 'save') { const r = await api('runner', 'POST', {...d, pages: +d.pages}); location.hash = '#/runner/' + r.job; return; }
    location.hash = '#/automate/' + await checkSite(d.url, d.case);
  }, h('div', {class: 'webform'}, field('Website', h('input', {name: 'url', value: word, required: true, inputmode: 'url', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', maxlength: 500, placeholder: 'ABC.COM'})),
    h('div', {class: 'two'}, field('What to do', what), field('Case', select('case', [['', 'New case'], ...cases.map(c => [c.id, c.title])]))), extra, h('div', {class: 'row end'}, h('button', {}, icon('zap'), 'Start'))));
}

/* The columns a complaint file needs, with an empty table to fill in. */
const fileColumns = () => h('div', {class: 'cols4'}, h('h3', {}, 'Columns of the file'), h('div', {class: 'colrow'}, COMPLAINT_COLUMNS.map(c => h('span', {}, c))), h('div', {class: 'row'}, save('complaints/template.xlsx', 'COMPLAINTS_TEMPLATE.xlsx', [icon('download'), 'Empty Excel table']), save('complaints/template.csv', 'COMPLAINTS_TEMPLATE.csv', [icon('download'), 'Empty CSV table'])));

/* The place where a complaint file is chosen or dropped. */
function dropFile(title, hint, take) {
  const file = h('input', {type: 'file', accept: '.xlsx,.xls,.xlsm,.ods,.csv,.tsv', class: 'sr', 'aria-label': title}), box = h('label', {class: 'dropbox'}), wrong = h('p', {class: 'wrong', role: 'alert', hidden: true}), el = h('div', {}, box, wrong);
  const rest = () => { box.classList.remove('busy'); file.disabled = false; file.value = ''; put(box, file, icon('upload'), h('b', {}, title), h('span', {}, hint)); }; rest();
  const api2 = {el, busy: (a, b) => { box.classList.add('busy'); file.disabled = true; wrong.hidden = true; put(box, file, icon('upload'), h('b', {}, a), h('span', {}, b)); }, wrong: t => { rest(); wrong.textContent = t; wrong.hidden = false; }};
  const got = f => { if (!f || box.classList.contains('busy')) return; if (!/\.(xlsx|xls|xlsm|ods|csv|tsv)$/i.test(f.name)) return api2.wrong('This is not an Excel or CSV file.'); take(f); };
  file.addEventListener('change', () => got(file.files[0]));
  ['dragenter', 'dragover'].forEach(k => box.addEventListener(k, e => { e.preventDefault(); box.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(k => box.addEventListener(k, e => { e.preventDefault(); box.classList.remove('over'); }));
  box.addEventListener('drop', e => got(e.dataTransfer.files[0]));
  return api2;
}
