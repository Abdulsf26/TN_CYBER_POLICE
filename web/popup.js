'use strict';
/* Long material opens in one window in front of the page, so that the page itself stays short.
   openPanel: sections on the left, one of them on the right, slide with the arrows.
   openExplorer: files and addresses as a tree, the chosen one next to it. Layout after the user interface of VS Code (MIT). */

/* A hash is long and seldom read: one press shows it, the next hides it. */
function shaButton(v, name = 'SHA-256') {
  if (!v) return '';
  const id = 'h' + Math.random().toString(36).slice(2), out = h('span', {class: 'mono', id, hidden: true}, v);
  const b = h('button', {type: 'button', class: 'tiny second shab', 'aria-expanded': 'false', 'aria-controls': id, onclick: () => { out.hidden = !out.hidden; b.setAttribute('aria-expanded', String(!out.hidden)); put(b, icon(out.hidden ? 'eye' : 'eye-off'), out.hidden ? name : 'Hide'); }}, icon('eye'), name);
  return h('span', {class: 'shabox'}, b, out);
}

async function copyText(t) {
  try { await navigator.clipboard.writeText(t); } catch { // a page without HTTPS has no clipboard
    const i = h('textarea', {class: 'sr'}, t); ([...document.querySelectorAll('dialog[open]')].pop() || document.body).append(i); i.select(); const ok = document.execCommand('copy'); i.remove(); if (!ok) throw new Error('Copying is not possible in this browser');
  }
  toast('Copied');
}

function popup(cls, title, sub, ...body) {
  const from = document.activeElement, d = h('dialog', {class: 'pop1 ' + cls, 'aria-label': title}, h('header', {}, h('div', {}, h('h2', {}, title), sub ? h('p', {class: 'mono'}, sub) : null), h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close', onclick: () => d.close()}, icon('x'))), body);
  const off = () => d.close(); addEventListener('hashchange', off);
  d.addEventListener('click', e => { if (e.target === d) d.close(); });
  d.addEventListener('close', () => { removeEventListener('hashchange', off); d.remove(); if (from && from.isConnected) from.focus({preventScroll: true}); });
  document.body.append(d); d.showModal(); return d;
}

/* list: {icon, name, count, body: () => nodes} */
function openPanel(title, sub, list, start = 0) {
  let now = -1; const main = h('div', {class: 'panelin', tabindex: '0'}), rail = h('div', {class: 'rail', role: 'group', 'aria-label': 'Sections'}), place = h('span', {});
  const back = h('button', {type: 'button', class: 'second', onclick: () => go(now - 1)}, icon('chevron-left'), 'Previous'), next = h('button', {type: 'button', class: 'second', onclick: () => go(now + 1)}, 'Next', icon('chevron-right'));
  const go = n => {
    if (n < 0 || n >= list.length || n === now) return;
    const x = list[n], page = h('div', {class: n > now ? 'fromright' : 'fromleft'}, h('h3', {}, icon(x.icon), x.name, x.count != null ? h('small', {}, x.count) : null), x.body()); now = n;
    put(main, page); main.scrollTop = 0; put(place, `${n + 1} / ${list.length}`); back.disabled = !n; next.disabled = n === list.length - 1;
    [...rail.children].forEach((b, i) => { b.classList.toggle('on', i === n); i === n ? b.setAttribute('aria-current', 'true') : b.removeAttribute('aria-current'); });
    const b = rail.children[n]; if (b) { rail.scrollTop = b.offsetTop - rail.clientHeight / 2; rail.scrollLeft = b.offsetLeft - rail.clientWidth / 2 + b.clientWidth / 2; }
  };
  put(rail, list.map((x, i) => h('button', {type: 'button', onclick: () => go(i)}, icon(x.icon), h('span', {}, x.name), x.count != null ? h('small', {}, x.count) : null)));
  const d = popup('panel', title, sub, h('div', {class: 'panelbody'}, rail, main), h('footer', {}, back, place, next));
  d.addEventListener('keydown', e => { if (e.target.closest('input,textarea,select,pre,.wrap') || e.altKey || e.ctrlKey || e.metaKey) return; if (e.key === 'ArrowRight') go(now + 1); if (e.key === 'ArrowLeft') go(now - 1); });
  go(start); return d;
}
/* One pressable square for each section of a panel */
const tiles = (title, sub, list) => h('div', {class: 'tiles'}, list.map((x, i) => h('button', {type: 'button', 'aria-haspopup': 'dialog', onclick: () => openPanel(title, sub, list, i)}, icon(x.icon), h('span', {}, x.name), x.count != null ? h('b', {}, x.count) : null)));

/* views: {id, icon, name, none, list: [{seg: ['folder', 'file'], size, icon}], open: async item => ({info, acts, text | body, state})} */
const MOST_TEXT = 120000;
function openExplorer(title, sub, views, start) {
  let view = views.find(v => v.id === start) || views[0], now = null; const tabs = [], word = h('input', {type: 'search', placeholder: 'SEARCH', 'aria-label': 'Search'});
  const bar = h('div', {class: 'xbar', role: 'group', 'aria-label': 'Views'}), side = h('div', {class: 'xtree'}), head = h('b', {}), tabbar = h('div', {class: 'xtabs'}), page = h('div', {class: 'xpage'}), state = h('div', {class: 'xstate', role: 'status'}), key = (v, f) => v.id + '\n' + f.seg.join('\n');
  const grow = l => { const root = {}; l.forEach(f => { let at = root; f.seg.slice(0, -1).forEach(s => at = at['/' + s] = at['/' + s] || {}); at[f.seg[f.seg.length - 1]] = f; }); return root; };
  const count = n => Object.entries(n).reduce((a, [k, v]) => a + (k[0] === '/' && !v.seg ? count(v) : 1), 0);
  const file = (f, name) => h('li', {}, h('button', {type: 'button', title: f.seg.join('/'), 'data-k': key(view, f), class: now && key(...now) === key(view, f) ? 'on' : '', onclick: act(() => open(view, f))}, icon(f.icon), h('span', {}, name), f.size != null ? h('small', {}, size(f.size)) : null));
  const draw = (n, first) => { const l = Object.entries(n).sort(([a, x], [b, y]) => !!x.seg - !!y.seg || a.localeCompare(b, undefined, {numeric: true}));
    return l.map(([k, v]) => { if (v.seg) return file(v, k);
      const ul = h('ul'), fill = () => { if (!ul.children.length) put(ul, draw(v, l.length === 1 && first)); }, open = first && l.length === 1; if (open) fill();
      return h('li', {}, h('details', {open, ontoggle: fill}, h('summary', {}, icon('chevron-right'), icon('folder'), h('span', {title: k.slice(1)}, k.slice(1)), h('small', {}, count(v))), ul)); }); };
  const list = () => {
    put(head, view.name); const w = word.value.trim().toLowerCase(), hit = w ? view.list.filter(f => f.seg.join('/').toLowerCase().includes(w)) : null;
    put(side, hit ? hit.length ? h('ul', {class: 'tree'}, hit.slice(0, 200).map(f => file(f, f.seg.join('/')))) : h('p', {class: 'empty'}, 'Nothing found') : h('ul', {class: 'tree'}, draw(grow(view.list), true)), hit && hit.length > 200 ? h('p', {class: 'small'}, `First 200 of ${hit.length}`) : null);
    put(bar, views.map(v => h('button', {type: 'button', class: v === view ? 'on' : '', 'aria-pressed': String(v === view), onclick: () => { view = v; word.value = ''; d.classList.remove('reads'); list(); }}, icon(v.icon), h('span', {}, v.name), h('small', {}, v.list.length))));
  };
  const drawTabs = () => put(tabbar, tabs.map(t => h('div', {class: now && key(...now) === key(...t) ? 'on' : ''}, h('button', {type: 'button', title: t[1].seg.join('/'), onclick: act(() => open(...t))}, icon(t[1].icon), h('span', {}, t[1].seg[t[1].seg.length - 1])), h('button', {type: 'button', class: 'iconbtn', 'aria-label': 'Close ' + t[1].seg[t[1].seg.length - 1], onclick: act(() => shut(t))}, icon('x')))));
  const blank = () => { now = null; put(page, h('div', {class: 'xnone'}, icon('files'), h('p', {}, 'Choose a file'))); put(state, ''); drawTabs(); };
  const shut = async t => { const i = tabs.indexOf(t), here = now && key(...now) === key(...t); tabs.splice(i, 1); if (!here) return drawTabs(); const n = tabs[i] || tabs[i - 1]; if (n) await open(...n); else { blank(); side.querySelectorAll('.on').forEach(x => x.classList.remove('on')); d.classList.remove('reads'); } };
  const open = async (v, f) => {
    now = [v, f]; const k = key(v, f); if (!tabs.some(t => key(...t) === k)) { tabs.push(now); if (tabs.length > 8) tabs.shift(); }
    drawTabs(); const on = tabbar.querySelector('.on'); if (on) tabbar.scrollLeft = on.offsetLeft - 40; d.classList.add('reads'); side.querySelectorAll('[data-k]').forEach(b => b.classList.toggle('on', b.dataset.k === k));
    put(page, h('p', {class: 'empty'}, 'Loading')); put(state, '');
    let r; try { r = await v.open(f); } catch (e) { r = {body: h('p', {class: 'note bad'}, e.message)}; }
    if (!now || key(...now) !== k) return; // another one was chosen meanwhile
    const path = f.seg.join('/'), t = r.text == null ? null : r.text.slice(0, MOST_TEXT), lines = t == null ? 0 : t.split('\n').length;
    put(page, h('div', {class: 'xpath'}, h('span', {class: 'mono'}, r.copy ? f.seg[f.seg.length - 1] : path), h('div', {class: 'row'}, r.acts, h('button', {type: 'button', class: 'tiny second', onclick: act(() => copyText(r.copy || path))}, icon('copy'), r.copy ? 'Copy address' : 'Copy path'))), r.info || null,
      t == null ? h('div', {class: 'xbody', tabindex: '0'}, r.body) : h('div', {class: 'xcode', tabindex: '0'}, h('pre', {'aria-hidden': 'true'}, Array.from({length: lines}, (_, i) => i + 1).join('\n')), h('pre', {}, t)));
    put(state, [v.name, f.size != null ? size(f.size) : null, t == null ? null : cnt(lines, 'line'), t != null && r.text.length > MOST_TEXT ? `First ${MOST_TEXT} characters shown` : null].filter(Boolean).map(x => h('span', {}, x)));
  };
  word.addEventListener('input', list);
  const d = popup('explorer', title, sub, h('div', {class: 'xgrid'}, bar, h('div', {class: 'xside'}, h('div', {class: 'xhead'}, head, h('button', {type: 'button', class: 'iconbtn', title: 'Close all folders', 'aria-label': 'Close all folders', onclick: () => { word.value = ''; list(); side.querySelectorAll('details[open]').forEach(x => x.open = false); }}, icon('chevrons-down-up'))), word, side), h('div', {class: 'xmain'}, h('div', {class: 'xtop'}, h('button', {type: 'button', class: 'iconbtn xback', 'aria-label': 'Back to the files', onclick: () => d.classList.remove('reads')}, icon('chevron-left')), tabbar), page)), state);
  // the tree is walked with the arrow keys as in any file window
  side.addEventListener('keydown', e => { const at = e.target.closest('summary,[data-k]'); if (!at || !/^(Arrow|Home$|End$)/.test(e.key)) return; const l = [...side.querySelectorAll('summary,[data-k]')].filter(x => x.offsetParent), i = l.indexOf(at), box = at.tagName === 'SUMMARY' && at.parentNode; let to = null;
    if (e.key === 'ArrowDown') to = l[i + 1]; if (e.key === 'ArrowUp') to = l[i - 1]; if (e.key === 'Home') to = l[0]; if (e.key === 'End') to = l[l.length - 1];
    if (e.key === 'ArrowRight' && box) { if (box.open) to = l[i + 1]; else box.open = true; }
    if (e.key === 'ArrowLeft') { if (box && box.open) box.open = false; else { const p = at.closest('ul').closest('details'); to = p && p.firstChild; } }
    e.preventDefault(); if (to) to.focus(); });
  list(); blank(); return d;
}
/* text of a saved file, or null when it is a picture, a font or another file that cannot be read as text */
async function readText(path) {
  const b = await blob(path), start = new Uint8Array(await b.slice(0, 3000).arrayBuffer());
  return start.includes(0) || /^(ÿØÿ|GIF8|.PNG|wOF)/.test(String.fromCharCode(...start.slice(0, 4))) ? null : b.slice(0, 600000).text();
}
