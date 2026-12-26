/* The network: every complaint, website, number and account as a point, joined where they meet. Drawn with force-graph (MIT). */
const NODE = {complaint: ['Complaint', '#790b13'], record: ['Record', '#a8646a'], file: ['File', '#8a7f78'], domain: ['Website', '#1d6fe0'], url: ['Web address', '#5b9bf0'], phone: ['Phone', '#16924f'], upi: ['UPI ID', '#f08a00'], bank_account: ['Bank account', '#b55400'], email: ['Email', '#0d8f97'],
  social: ['Social account', '#c2318f'], crypto_wallet: ['Crypto wallet', '#7a35c9'], apk: ['Android app', '#4b5d00'], ip: ['IP address', '#5c6b7a'], ns: ['Nameserver', '#97a3ae'], cert: ['Certificate', '#97a3ae'], track: ['Analytics account', '#97a3ae'], person_name: ['Person named', '#c9a227'], organisation: ['Organisation', '#c9a227'], other: ['Other', '#555']};
const nodeOf = k => NODE[k] || [TYPE[k] || k, NODE.other[1]];
let graphReady;
const loadGraph = () => graphReady = graphReady || new Promise((ok, no) => { const s = h('script', {src: 'vendor/force-graph.min.js'}); s.onload = () => ok(window.ForceGraph); s.onerror = () => { graphReady = null; no(new Error('The network drawing could not be loaded.')); }; document.head.append(s); });
const dot = k => { const i = h('i', {class: 'nd', 'aria-hidden': 'true'}); i.style.background = k === 'complaint' && dark() ? '#d0555e' : nodeOf(k)[1]; return i; };
const short = (t, n = 26) => t.length > n ? t.slice(0, n - 1) + '…' : t;

/* One drawing. pick(node) is called on a click. */
async function netBoard(el, pick) {
  const FG = await loadGraph(), calm = matchMedia('(prefers-reduced-motion: reduce)').matches, off = new Set(), nodes = new Map();
  let edges = new Map(), chosen = null, near = new Set(), way = new Set(), born = new Map(), total = 0, fit = true;
  const stage = h('div', {class: 'stage', role: 'img', 'aria-label': 'Network of complaints and identifiers. The same content is in the lists.'}), key = h('div', {class: 'netkey'}), more = h('p', {class: 'small netmore'});
  put(el, key, stage, more);
  const id = x => typeof x === 'object' ? x.id : x;
  const g = new FG(stage).nodeId('id').linkSource('a').linkTarget('b').backgroundColor('rgba(0,0,0,0)').autoPauseRedraw(true).nodeLabel(() => '').linkLabel(() => '').warmupTicks(calm ? 120 : 20).cooldownTime(calm ? 1 : 4500).d3VelocityDecay(.32)
    .nodeVal(n => 1 + Math.min(14, n.degree || 1)).nodeRelSize(3)
    .linkWidth(e => way.has(id(e.a)) && way.has(id(e.b)) ? 4 : e.joins ? 1 + 1.6 * e.weight : .8).linkLineDash(e => e.joins ? null : [3, 3])
    .linkColor(e => way.has(id(e.a)) && way.has(id(e.b)) ? '#d01622' : chosen && (id(e.a) === chosen || id(e.b) === chosen || e.joins && near.has(id(e.a)) && near.has(id(e.b)) && (nodes.get(id(e.a)) || {}).kind === 'complaint') ? (dark() ? '#d0555e' : '#790b13') : chosen || way.size ? 'rgba(120,110,105,.18)' : e.joins ? (dark() ? 'rgba(190,178,170,.5)' : 'rgba(90,80,75,.55)') : 'rgba(120,110,105,.4)')
    .nodeCanvasObject((n, c, z) => {
      const r = 3.2 + Math.sqrt(Math.min(40, n.degree || 1)) * 1.7, lit = !(chosen || way.size) || n.id === chosen || near.has(n.id) || way.has(n.id);
      c.globalAlpha = lit ? 1 : .22; n.r = r;
      const age = Date.now() - (born.get(n.id) || 0);
      if (age < 2600 && !calm) { c.beginPath(); c.arc(n.x, n.y, r + 14 * (age / 2600), 0, 7); c.strokeStyle = `rgba(208,22,34,${1 - age / 2600})`; c.lineWidth = 1.6; c.stroke(); }
      c.beginPath();
      if (n.kind === 'complaint') c.roundRect(n.x - r, n.y - r, 2 * r, 2 * r, 1.6); else c.arc(n.x, n.y, r, 0, 7);
      c.fillStyle = n.aside ? groundNow() : n.kind === 'complaint' && dark() ? '#d0555e' : nodeOf(n.kind)[1]; c.fill();
      c.lineWidth = n.status === 'Blacklisted' ? 2 : 1; c.strokeStyle = n.aside ? '#97a3ae' : n.status === 'Blacklisted' ? inkNow() : groundNow(); c.stroke();
      if (n.fresh) { c.beginPath(); c.arc(n.x, n.y, r + 4.5, 0, 7); c.strokeStyle = '#d01622'; c.lineWidth = 2.2; c.stroke(); }
      if (n.id === chosen || way.has(n.id)) { c.beginPath(); c.arc(n.x, n.y, r + 2.6, 0, 7); c.strokeStyle = inkNow(); c.lineWidth = 1.4; c.stroke(); }
      if (z > 1.7 || n.fresh || n.id === chosen || lit && (chosen || way.size) || (n.degree || 0) >= 5 && z > .7) {
        c.save(); c.translate(n.x, n.y + r + 1.5); c.scale(1 / z, 1 / z); c.font = '600 12.5px "Anek Tamil", sans-serif'; c.textAlign = 'center'; c.textBaseline = 'top';
        const t = short(n.label); c.lineWidth = 3; c.lineJoin = 'round'; c.strokeStyle = groundNow(); c.strokeText(t, 0, 0); c.fillStyle = inkNow(); c.fillText(t, 0, 0); c.restore();
      }
      c.globalAlpha = 1;
    })
    .nodePointerAreaPaint((n, col, c) => { c.fillStyle = col; c.beginPath(); c.arc(n.x, n.y, (n.r || 5) + 3, 0, 7); c.fill(); })
    .onNodeClick(n => pick(n)).onBackgroundClick(() => { api_.choose(null); pick(null); }).onNodeDragEnd(n => { n.fx = n.x; n.fy = n.y; })
    .onEngineStop(() => { if (fit) { fit = false; fitNow(); } });
  g.d3Force('charge').strength(-95).distanceMax(420); g.d3Force('link').distance(e => e.joins ? 34 : 60);
  function fitNow() { const b = g.getGraphBbox(); if (!b || !b.x) return; const z = Math.min(3, (stage.clientWidth - 110) / (b.x[1] - b.x[0] || 1), (stage.clientHeight - 90) / (b.y[1] - b.y[0] || 1)), t = calm ? 0 : 350; g.centerAt((b.x[0] + b.x[1]) / 2, (b.y[0] + b.y[1]) / 2, t); g.zoom(z, t); }
  const size = () => { const w = stage.clientWidth, t = stage.clientHeight; if (w && t) g.width(w).height(t); };
  const ro = new ResizeObserver(() => stage.isConnected ? size() : (ro.disconnect(), g._destructor && g._destructor())); ro.observe(stage);
  const draw = () => {
    const l = [...nodes.values()].filter(n => !off.has(n.kind)), have = new Set(l.map(n => n.id));
    g.graphData({nodes: l, links: [...edges.values()].filter(e => have.has(id(e.a)) && have.has(id(e.b)))});
    const kinds = Object.keys(NODE).concat([...new Set([...nodes.values()].map(n => n.kind))].filter(k => !NODE[k])), count = k => [...nodes.values()].filter(n => n.kind === k).length;
    put(key, kinds.filter(k => count(k)).map(k => h('button', {type: 'button', class: 'key' + (off.has(k) ? ' off' : ''), 'aria-pressed': String(!off.has(k)), onclick: () => { off.has(k) ? off.delete(k) : off.add(k); draw(); }}, dot(k), nodeOf(k)[0], h('b', {}, count(k)))));
    more.textContent = total > nodes.size ? `${nodes.size} of ${total} points shown, the best connected ones` : '';
  };
  const api_ = {
    /* new points appear beside their neighbour; the others keep their place */
    set(d, keep) {
      const old = new Map(nodes), first = !old.size; if (!keep) { nodes.clear(); edges = new Map(); way = new Set(); }
      d.edges.forEach(e => edges.set(`${e.a}-${e.b}-${e.kind}`, {...e}));
      d.nodes.forEach(n => { const o = old.get(n.id); if (o) { Object.assign(o, n, {degree: Math.max(n.degree, keep ? o.degree : 0)}); nodes.set(n.id, o); } else { const e = d.edges.find(x => (x.a === n.id || x.b === n.id) && old.has(x.a === n.id ? x.b : x.a)), by = e && old.get(e.a === n.id ? e.b : e.a); if (by && by.x != null) Object.assign(n, {x: by.x + 12 * Math.random(), y: by.y + 12 * Math.random()}); nodes.set(n.id, n); if (!first) born.set(n.id, Date.now()); } });
      total = keep ? nodes.size : d.total; if (first || !keep) fit = true;
      draw();
      if (!first && born.size) { g.autoPauseRedraw(false); setTimeout(() => { born = new Map(); g.autoPauseRedraw(true); }, 2800); }
    },
    choose(i, go) { chosen = i; near = new Set(); if (i) edges.forEach(e => { if (id(e.a) === i) near.add(id(e.b)); if (id(e.b) === i) near.add(id(e.a)); }); const me = nodes.get(i); if (me && me.kind === 'complaint') { const pts = new Set(near); edges.forEach(e => { const a = id(e.a), o = nodes.get(a); if (e.joins && pts.has(id(e.b)) && o && o.kind === 'complaint') near.add(a); }); } g.linkColor(g.linkColor()); const n = nodes.get(i); if (go && n && n.x != null) { fit = false; g.centerAt(n.x, n.y, calm ? 0 : 400); g.zoom(Math.max(2, g.zoom()), calm ? 0 : 400); } },
    way(l) { way = new Set(l); g.linkColor(g.linkColor()); }, has: i => nodes.has(i), node: i => nodes.get(i), fit: fitNow, zoom: f => g.zoom(g.zoom() * f, calm ? 0 : 200), graph: g};
  size();
  return api_;
}

const surety = p => h('b', {class: 'pc'}, p + '%');
const openNode = n => n.kind === 'complaint' && n.ref ? h('a', {class: 'btn tiny second', href: `#/case/${n.case_id}/complaints/${n.ref}`}, 'Open complaint') : null;

async function networkView(arg, arg2) {
  const first = arg === 'point' ? {node: +arg2} : arg === 'group' ? {grp: +arg2} : {}, me = alive;
  const board = h('div', {class: 'board'}), side = h('aside', {class: 'netside'}), lists = h('div', {class: 'two'}), line = h('p', {class: 'netline'});
  const q = h('input', {type: 'search', placeholder: 'NUMBER, WEBSITE, UPI ID, COMPLAINT', 'aria-label': 'Search the network'}), found = h('div', {class: 'nethits'});
  let view = first, from = null, b = null, seen = '';
  const btn = (t, f) => h('button', {type: 'button', class: 'tiny second', onclick: act(async () => f())}, t);
  put($('#app'), h('div', {class: 'row between head'}, h('h1', {}, 'Network'), line), netTabs('network'), h('div', {class: 'netbar'}, h('div', {class: 'netfind'}, q, found), h('div', {class: 'row tight'}, btn('All groups', () => load({})), btn('Fit', () => b.fit()), btn('+', () => b.zoom(1.5)), btn('−', () => b.zoom(1 / 1.5)))), h('div', {class: 'netwrap'}, board, side), lists);
  const load = async (v, quiet) => { view = v; const d = await api('graph/picture?' + new URLSearchParams(v)); if (me !== alive) return; if (!d.nodes.length && !quiet) { put(side, h('p', {class: 'empty'}, 'No links yet. They appear here as soon as a complaint shares something with another one or with a linked database')); } b.set(d); if (v.node) show(v.node); else if (!quiet || side.dataset.intro) intro(d); };
  const intro = d => { side.dataset.intro = 1; put(side, h('h2', {}, view.grp ? 'This group' : 'Groups of linked complaints'), h('p', {}, `${cnt(d.nodes.filter(n => n.kind === 'complaint').length, 'complaint')}, ${cnt(d.nodes.filter(n => n.kind === 'domain').length, 'website')}`), h('ul', {class: 'plain nethelp'}, h('li', {}, 'Click a point for its details'), h('li', {}, 'Full line: strong connection'), h('li', {}, 'Dashed line: weak, a lead only'), h('li', {}, 'Red ring: new complaint with a link'), h('li', {}, 'Thick ring: blacklisted'))); };
  const step = async i => { if (!b.has(i)) b.set(await api('graph/picture?node=' + i), true); b.choose(i, true); show(i); };
  async function show(i) {
    delete side.dataset.intro;
    const n = await api('graph/point/' + i); if (me !== alive) return;
    if (from && from.id !== i) {
      const w = await api(`graph/way?a=${from.id}&b=${i}`), a = from; from = null;
      if (!w.found) { toast('These two are not connected', true); } else { b.set(w, true); b.choose(null); b.way(w.nodes.map(x => x.id)); const nm = new Map(w.nodes.map(x => [x.id, x]));
        return put(side, h('h2', {}, 'Way between two points'), h('p', {}, 'All steps together ', surety(w.percent)), h('ol', {class: 'wayl'}, w.nodes.map((x, k) => h('li', {}, h('button', {type: 'button', class: 'link', onclick: () => step(x.id)}, dot(x.kind), x.label), w.edges[k] ? h('div', {class: 'small'}, w.edges[k].kind + (w.edges[k].detail ? ': ' + w.edges[k].detail : '')) : null))), btn('Close', () => { b.way([]); step(a.id); })); }
    }
    const at = b.node(i); if (at) at.fresh = false;
    b.choose(i); b.way([]);
    const by = new Map(); n.links.forEach(l => { const k = l.id; by.has(k) ? by.get(k).how.add(l.kind) : by.set(k, {...l, how: new Set([l.kind])}); });
    put(side, h('p', {class: 'small nk'}, dot(n.kind), nodeOf(n.kind)[0]), h('h2', {class: 'val'}, n.label), n.status ? h('p', {}, standing(n.status)) : null, n.aside ? h('div', {class: 'note'}, 'Not used for linking: ' + n.aside) : null,
      n.complaint ? h('p', {class: 'small story'}, n.complaint.narrative) : null, n.record ? rows(Object.entries(n.record)) : null, h('p', {}, n.same_group > 1 ? `Group of ${n.same_group} complaints and records` : 'Not linked with another complaint'),
      h('div', {class: 'row tight'}, openNode(n), btn('Show connections', async () => { b.set(await api('graph/picture?node=' + i), true); b.choose(i, true); }), n.same_group > 1 && view.grp !== n.grp ? btn('Whole group', () => load({grp: n.grp}).then(() => b.choose(i))) : null, btn('Find way to', () => { from = n; toast('Now click the second point, or search for it'); }),
        can('analyst') && !['complaint', 'record', 'file'].includes(n.kind) ? btn(n.aside ? 'Use for linking' : 'Set aside', async () => { await api(`graph/point/${i}/aside`, 'POST', {on: !n.aside}); await load(view, true); b.choose(i); show(i); }) : null),
      n.related.length ? [h('h3', {}, `${n.related.length} linked ${n.related.length === 1 ? 'complaint or record' : 'complaints and records'}`), h('ul', {class: 'plain rel'}, n.related.slice(0, 20).map(r => h('li', {}, h('button', {type: 'button', class: 'link', onclick: () => step(r.id)}, r.label), surety(r.percent), h('div', {class: 'small'}, r.via.slice(0, 3).map(v => v.label).join(', ')))))] : null,
      h('h3', {}, cnt(by.size, 'connection')), h('ul', {class: 'plain rel'}, [...by.values()].slice(0, 60).map(l => h('li', {}, h('button', {type: 'button', class: 'link', onclick: () => step(l.id)}, dot(l.nkind), l.label), surety(Math.round(100 * l.weight)), h('div', {class: 'small'}, [...l.how].join(', ') + (l.detail ? ': ' + l.detail : ''))))));
  }
  b = await netBoard(board, n => n && show(n.id).catch(e => toast(e.message, true)));
  let t, sq = 0; q.addEventListener('input', () => { clearTimeout(t); t = setTimeout(async () => { const k = ++sq, l = q.value.trim().length > 1 ? await api('graph/search?q=' + encodeURIComponent(q.value)).catch(() => []) : []; if (k !== sq) return; put(found, l.map(n => h('button', {type: 'button', onclick: act(async () => { put(found); q.value = ''; if (from) await show(n.id); else await load({node: n.id}); })}, dot(n.kind), h('span', {}, n.label), h('b', {}, n.degree))), q.value.trim().length > 1 && !l.length ? h('p', {class: 'empty'}, 'No match') : null); }, 220); });
  const draw = async () => {
    const s = await api('graph/status'); if (me !== alive) return false;
    put(line, s.busy ? `Linking, ${s.left} to go` : `${s.nodes} points, ${s.edges} connections, ${cnt(s.groups, 'group')}${s.databases ? `, ${cnt(s.databases, 'record')} from linked databases` : ''}`);
    const now = [s.nodes, s.edges, s.groups, s.fresh].join();
    if (now === seen) return true;
    const again = seen; seen = now;
    const [ms, gs] = await Promise.all([api('graph/matches'), api('graph/groups')]); if (me !== alive) return false;
    put(lists, h('div', {class: 'card'}, h('h2', {}, 'New complaints with a link'), ms.length ? h('ul', {class: 'plain rel'}, ms.slice(0, 25).map(m => h('li', {class: m.seen ? '' : 'fresh'}, h('button', {type: 'button', class: 'link', onclick: act(async () => { await load({node: m.node}); board.scrollIntoView({block: 'center'}); })}, dot('complaint'), m.label), h('span', {}, m.count ? `shares with ${m.count} earlier ${m.count === 1 ? 'complaint or record' : 'complaints or records'}` : 'connected in several steps'), h('div', {class: 'small'}, m.via.slice(0, 5).map(v => v[1]).join(m.count ? ', ' : ' → '))))) : h('p', {class: 'empty'}, 'None yet')),
      h('div', {class: 'card'}, h('h2', {}, 'Groups'), gs.length ? h('ul', {class: 'plain rel'}, gs.map(x => h('li', {}, h('b', {}, `${cnt(x.complaints, 'complaint')}, ${x.records ? cnt(x.records, 'record') + ', ' : ''}${cnt(x.websites, 'website')}, ${cnt(x.cases, 'case')}`), h('span', {class: 'pc'}, btn('Show', async () => { await load({grp: x.grp}); board.scrollIntoView({block: 'center'}); })), h('div', {class: 'small'}, x.top.map(y => h('div', {class: 'nk'}, dot(y.kind), y.label)))))) : h('p', {class: 'empty'}, 'None yet')));
    if (again) await load(view, true);
    return true;
  };
  await load(first); await poll(draw, 4000);
}

/* On the page of a complaint: what it shares with others */
async function linkedCard(id) {
  const d = await api('graph/complaint/' + id);
  if (!d.node) return h('div', {class: 'card'}, h('h2', {}, 'Linked complaints'), h('p', {class: 'empty'}, 'Not in the network yet'));
  return h('div', {class: 'card'}, h('div', {class: 'row between'}, h('h2', {}, 'Linked complaints'), h('a', {class: 'btn tiny second', href: '#/network/point/' + d.node}, 'Show in the network')),
    table(['Complaint or record', 'Surety', 'They share'], d.related.map(r => [r.kind === 'complaint' ? h('a', {href: `#/case/${r.case_id}/complaints/${r.ref}`}, r.label) : h('a', {href: '#/network/point/' + r.id}, r.label), r.percent + '%', h('div', {}, r.via.slice(0, 5).map(v => h('div', {class: 'nk'}, v.kind === 'story' ? null : dot(v.kind), v.label)))]), 'No other complaint or record shares anything with this one'));
}
