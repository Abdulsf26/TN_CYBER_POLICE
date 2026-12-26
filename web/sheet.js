'use strict';
/* Lists show the few columns needed to choose. A row opens as a card at the right edge. Arrangement after the shadcn/ui sheet (MIT). */
function openSheet(load, from) {
  const old = $('dialog.sheetbox'); if (old) old.remove();
  const box = h('div', {class: 'sheetin'}, h('p', {class: 'empty'}, 'Loading')), shut = h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close', onclick: () => d.close()}, icon('x'));
  const title = h('div', {class: 'sheettitle'}), foot = h('div', {class: 'sheetfoot'}), d = h('dialog', {class: 'sheetbox', 'aria-label': 'Details'}, h('header', {}, title, shut), box, foot);
  d.addEventListener('click', e => { if (e.target === d) d.close(); if (e.target.closest('a[href^="#"]')) d.close(); });
  d.addEventListener('close', () => { d.remove(); if (from && from.isConnected) from.focus({preventScroll: true}); });
  document.body.append(d); d.showModal();
  Promise.resolve().then(load).then(x => { put(title, h('h2', {}, x.title), x.sub ? h('p', {}, x.sub) : null); put(box, x.body); put(foot, x.acts); foot.hidden = ![x.acts].flat(3).filter(Boolean).length; }).catch(e => put(box, h('div', {class: 'note bad'}, e.message)));
  return d;
}
addEventListener('hashchange', () => { const d = $('dialog.sheetbox'); if (d) d.close(); });

function cardTable(head, list, cells, inside, empty) {
  if (!list.length) return h('p', {class: 'empty'}, empty);
  const t = table([...head, ''], list.map(x => [...cells(x), '']), empty);
  t.classList.add('grid2');
  [...t.querySelectorAll('tbody tr')].forEach((tr, i) => {
    const b = h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Open the card', 'aria-haspopup': 'dialog'}, icon('chevron-right')), go = () => openSheet(() => inside(list[i]), b);
    [...tr.cells].forEach((c, k) => { if (k && head[k]) c.dataset.l = head[k]; if (!c.textContent.trim()) c.classList.add('none'); });
    b.addEventListener('click', go); put(tr.lastChild, b); tr.lastChild.classList.remove('none');
    tr.addEventListener('click', e => { if (!e.target.closest('a,button,input,select,label') && !String(getSelection())) go(); });
  });
  return t;
}
/* a value that is nothing is a thin dash, so the figures that matter stand out */
const some = n => n ? n : h('span', {class: 'dash', 'aria-label': 'None'}, '–');
/* one switch: coloured when on, white when off */
const flipButton = (on, text, fn, title) => h('button', {type: 'button', class: 'flip', 'aria-pressed': String(!!on), title: title || null, onclick: act(fn)}, h('i', {}), text);
const riskLine = by => { const l = ['Critical', 'High', 'Medium', 'Low'].filter(k => by && by[k]); return l.length ? h('span', {class: 'riskline', role: 'img', 'aria-label': l.map(k => `${k} ${by[k]}`).join(', ')}, l.map(k => { const i = h('i', {title: `${k} ${by[k]}`}, by[k]); i.style.background = RISK[k]; i.style.color = k === 'Medium' ? '#000' : '#fff'; return i; })) : some(0); };
const part = (t, ...k) => h('section', {class: 'part'}, h('h3', {}, t), k);
