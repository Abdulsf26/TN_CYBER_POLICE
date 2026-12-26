'use strict';
/* Charts by Apache ECharts (web/vendor, Apache License 2.0). The library is loaded when the first chart is drawn. */
const inkNow = () => dark() ? '#f0ebe6' : '#000', groundNow = () => dark() ? '#1d1916' : '#fff', FACE = '"Anek Tamil", sans-serif';
const RISK = {Critical: '#790B13', High: '#C44A22', Medium: '#E3A53A', Low: '#3E7B57'};
let echartsReady;
const loadCharts = () => echartsReady = echartsReady || new Promise((ok, no) => { const s = h('script', {src: 'vendor/echarts.common.min.js'}); s.onload = () => ok(window.echarts); s.onerror = () => { echartsReady = null; no(new Error('The charts could not be loaded.')); }; document.head.append(s); });

function chart(option, height, label) {
  const el = h('div', {class: 'chart', role: 'img', 'aria-label': label}), me = alive;
  el.style.height = height + 'px';
  loadCharts().then(async e => {
    await document.fonts.ready;
    let c;
    const size = new ResizeObserver(() => {
      if (me !== alive) { size.disconnect(); if (c) c.dispose(); return; }
      if (!el.clientWidth) return; // on a tab that is not open yet
      if (c) return c.resize();
      c = e.init(el); c.setOption({textStyle: {fontFamily: FACE, fontWeight: 600, color: inkNow()}, animationDuration: matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 500, ...option});
    });
    size.observe(el);
  }).catch(x => { el.textContent = x.message; });
  return el;
}
const say4 = l => l.map(([k, v]) => `${k} ${v}`).join(', ');
const text = size => ({fontFamily: FACE, fontWeight: 600, fontSize: size, color: inkNow()});
/* lying bars: long names stay readable, the figure stands at the end of the bar */
function barChart(list, what, colour = '#790B13') {
  if (dark()) colour = {'#790B13': '#D0555E', '#0B5A3C': '#4C9A78'}[colour] || colour;
  const l = [...list].reverse(), narrow = innerWidth < 700;
  return chart({grid: {left: 4, right: 44, top: 4, bottom: 4, containLabel: true}, tooltip: {renderMode: 'richText', confine: true, backgroundColor: groundNow(), textStyle: text(15)},
    xAxis: {type: 'value', show: false}, yAxis: {type: 'category', data: l.map(x => String(x[0]).toUpperCase()), axisLine: {show: false}, axisTick: {show: false}, axisLabel: {...text(15), width: narrow ? 130 : 230, overflow: 'break', lineHeight: 18}},
    series: [{name: what, type: 'bar', data: l.map(x => x[1]), barMaxWidth: 20, itemStyle: {color: colour, borderRadius: [0, 6, 6, 0]}, label: {show: true, position: 'right', ...text(16)}}]}, Math.max(110, l.length * 46), `${what}: ${say4(list)}`);
}
function riskChart(levels) {
  const all = levels.reduce((n, x) => n + x[1], 0), l = [...levels].reverse();
  return chart({title: {text: String(all), subtext: 'WEBSITES', left: '34%', top: '36%', textAlign: 'center', itemGap: 0, textStyle: {...text(34), fontWeight: 700}, subtextStyle: text(15)}, tooltip: {renderMode: 'richText', confine: true, backgroundColor: groundNow(), textStyle: text(15)},
    legend: {orient: 'vertical', right: 0, top: 'middle', itemWidth: 16, itemHeight: 16, itemGap: 14, icon: 'roundRect', textStyle: text(16), formatter: k => `${k.toUpperCase()}  ${(l.find(x => x[0] === k) || [])[1]}`},
    series: [{name: 'Risk', type: 'pie', radius: ['58%', '88%'], center: ['35%', '50%'], label: {show: false}, itemStyle: {borderColor: groundNow(), borderWidth: 3, borderRadius: 6}, data: l.map(([k, v]) => ({name: k, value: v, itemStyle: {color: RISK[k] || '#790B13'}}))}]}, 240, `Websites by risk: ${say4(l)}`);
}
