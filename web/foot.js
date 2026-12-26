'use strict';
/* Footer of the public complaint page. */
(() => {
  const L = {en: {privacy: 'Privacy', grievance: 'Grievance officer', access: 'Accessibility', credits: 'Copyright', none: 'Grievance officer: not yet named', practice: 'Practice site, not an official police service'},
    ta: {privacy: 'தனியுரிமை', grievance: 'குறைதீர் அதிகாரி', access: 'அணுகல்தன்மை', credits: 'பதிப்புரிமை', none: 'குறைதீர் அதிகாரி: இன்னும் நியமிக்கப்படவில்லை', practice: 'பயிற்சித் தளம், அதிகாரப்பூர்வ காவல் சேவை அல்ல'}};
  const el = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter(x => x != null)); return e; };
  const foot = document.getElementById('foot'), t = k => (L[document.documentElement.lang] || L.en)[k];
  let office = null;
  const draw = () => {
    const o = office || {}, on = o.officer;
    foot.replaceChildren(el('div', {className: 'in'},
      el('nav', {ariaLabel: 'Legal'}, ...['privacy', 'grievance', 'access', 'credits'].map(k => el('a', {href: 'legal.html' + (document.documentElement.lang === 'ta' ? '?lang=ta' : '') + '#' + k}, t(k)))),
      el('address', {}, el('b', {}, o.office || ''), el('span', {}, o.address || ''), o.phone || o.email ? el('span', {}, [o.phone, o.email].filter(Boolean).join(', ')) : null,
        el('span', {}, on ? `${t('grievance')}: ${[o.officer, o.officer_post, o.officer_phone, o.officer_email].filter(Boolean).join(', ')}` : t('none')), o.demo ? el('span', {}, t('practice')) : null)));
  };
  const load = () => fetch('/api/public/office', {headers: {'X-App': 'patrol'}}).then(r => r.json()).then(o => { office = o; draw(); document.dispatchEvent(new CustomEvent('office', {detail: o})); }).catch(() => {});
  draw(); load(); document.addEventListener('office-changed', load);
  new MutationObserver(() => { draw(); }).observe(document.documentElement, {attributes: true, attributeFilter: ['lang']});
})();
