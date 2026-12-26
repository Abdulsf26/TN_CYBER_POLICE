/* Public complaint page. Knows nothing about cases: it only sends a complaint and shows how far it is. */
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const T = {
  en: {brand: 'Cyber Crime Wing', dept: 'Tamil Nadu', demo: 'Practice page. To report to the police, call 1930 or go to cybercrime.gov.in',
    title: 'Report a fraudulent website', lead: '',
    how: 'Write or speak', type: 'Write', speak: 'Speak', spoken: 'Language', voicehint: 'Up to 5 minutes',
    agree: 'I agree to the use of these details to examine my complaint.', policy: 'Privacy policy', tick: 'Tick the consent first', wish: 'Your data', kind: 'Request', detail: 'Details (optional)', sendwish: 'Send request', kinds: {correct: 'Correct my details', delete: 'Delete my details', withdraw: 'Withdraw my consent', copy: 'Copy of my details', grievance: 'Grievance'}, open: 'Open',
    rec: 'Start recording', stop: 'Stop', or: 'or', upload: 'Choose a sound file', what: 'What happened?', checktext: 'Check the text', whathint: '',
    checkhint: 'Check names, numbers and addresses', site: 'Website address', sitehint: '',
    amount: 'Amount lost, ₹ (optional)', name: 'Your name (optional)', mobile: 'Mobile (optional)', never: 'Never enter a PIN, OTP or password', send: 'Submit complaint', sending: 'Registering…',
    done: 'Complaint registered', keep: 'Your ticket number', copy: 'Copy', copied: 'Copied', next: 'Progress', again: 'New complaint', track: 'Track a complaint', ticket: 'Ticket number', show: 'Track',
    state: ['Done', 'Now', 'Later'], s: ['Received', 'Website examined', 'Officer check', 'Completed'],
    working: n => `Writing down… ${n} s`, ready: 'Ready. Check the text', checksite: s => `Heard: ${s}. Check each letter`, unsure: 'Recording unclear. Check the text', nosite: 'No address heard. Type it below',
    nomic: 'The microphone is not available here. Allow it in the browser, open this page in its own tab, or choose a sound file.', off: 'The complaint page is switched off.', nospeech: 'Voice complaints are not available on this computer yet. Please write your complaint.', short: 'Please describe what happened in at least 20 characters.', first: 'Please record or choose a sound file first.', wait: 'Please wait until the recording has been written down.', bad: 'Something went wrong. Please try again.', net: 'There is no connection. Your text is still here. Please try again.'},
  ta: {brand: 'சைபர் குற்றப் பிரிவு', dept: 'தமிழ்நாடு', demo: 'பயிற்சிப் பக்கம். காவல்துறையிடம் புகார் செய்ய 1930 அல்லது cybercrime.gov.in',
    title: 'மோசடி இணையதளம் பற்றி புகார் செய்யுங்கள்', lead: '',
    how: 'எழுதவும் அல்லது பேசவும்', type: 'எழுத', speak: 'பேச', spoken: 'மொழி', voicehint: '5 நிமிடம் வரை',
    agree: 'என் புகாரை ஆய்வு செய்ய இந்த விவரங்களைப் பயன்படுத்த ஒப்புக்கொள்கிறேன்.', policy: 'தனியுரிமைக் கொள்கை', tick: 'முதலில் ஒப்புதலைக் குறிக்கவும்', wish: 'உங்கள் விவரங்கள்', kind: 'கோரிக்கை', detail: 'விவரம் (விருப்பம்)', sendwish: 'கோரிக்கையை அனுப்பு', kinds: {correct: 'விவரங்களைத் திருத்து', delete: 'விவரங்களை நீக்கு', withdraw: 'ஒப்புதலைத் திரும்பப் பெறு', copy: 'விவரங்களின் நகல்', grievance: 'குறை'}, open: 'நிலுவையில்',
    rec: 'பதிவைத் தொடங்கு', stop: 'நிறுத்து', or: 'அல்லது', upload: 'ஒலிக் கோப்பைத் தேர்ந்தெடு', what: 'என்ன நடந்தது?', checktext: 'உரையைச் சரிபார்க்கவும்', whathint: '',
    checkhint: 'பெயர்கள், எண்கள், முகவரிகளைச் சரிபார்க்கவும்', site: 'இணையதள முகவரி', sitehint: '',
    amount: 'இழந்த தொகை, ₹ (விருப்பம்)', name: 'உங்கள் பெயர் (விருப்பம்)', mobile: 'மொபைல் (விருப்பம்)', never: 'PIN, OTP, கடவுச்சொல் எழுத வேண்டாம்', send: 'புகாரைப் பதிவு செய்', sending: 'பதிவாகிறது…',
    done: 'உங்கள் புகார் பதிவு செய்யப்பட்டது', keep: 'உங்கள் புகார் எண்', copy: 'நகலெடு', copied: 'நகலெடுக்கப்பட்டது', next: 'நிலை', again: 'புதிய புகார்', track: 'புகாரின் நிலை', ticket: 'புகார் எண்', show: 'காட்டு',
    state: ['முடிந்தது', 'இப்போது', 'பிறகு'], s: ['பெறப்பட்டது', 'இணையதள ஆய்வு', 'அதிகாரி சரிபார்ப்பு', 'முடிந்தது'],
    working: n => `எழுத்தாக மாறுகிறது… ${n} வி`, ready: 'தயார். உரையைச் சரிபார்க்கவும்', checksite: s => `கேட்ட முகவரி: ${s}. ஒவ்வொரு எழுத்தையும் சரிபார்க்கவும்`, unsure: 'பதிவின் சில பகுதிகள் தெளிவாக இல்லை. கீழே உள்ள உரையைக் கவனமாகப் படிக்கவும்.', nosite: 'இணையதள முகவரி கண்டறியப்படவில்லை. தெரிந்தால் கீழே எழுதவும்.',
    nomic: 'இங்கு மைக்ரோஃபோன் கிடைக்கவில்லை. உலாவியில் அனுமதி கொடுக்கவும், இந்தப் பக்கத்தைத் தனி தாவலில் திறக்கவும், அல்லது ஒலிக் கோப்பைத் தேர்ந்தெடுக்கவும்.', off: 'புகார் பக்கம் நிறுத்தப்பட்டுள்ளது.', nospeech: 'குரல் புகார் இந்தக் கணினியில் இன்னும் இல்லை. புகாரை எழுதவும்.', short: 'நடந்ததை குறைந்தது 20 எழுத்துகளில் விவரிக்கவும்.', first: 'முதலில் பதிவு செய்யவும் அல்லது ஒலிக் கோப்பைத் தேர்ந்தெடுக்கவும்.', wait: 'பதிவு எழுத்தாக மாறும் வரை காத்திருக்கவும்.', bad: 'ஏதோ தவறு நடந்தது. மீண்டும் முயற்சிக்கவும்.', net: 'இணைப்பு இல்லை. உங்கள் உரை இங்கேயே உள்ளது. மீண்டும் முயற்சிக்கவும்.'}};
let L = 'en', audio = null, busy = false, recorder = null, longest = 300, notice = '', asked = null, note = null, heardSite = '', ticket = '', stage = 0, tracked = null, run = 0;
const t = k => T[L][k], speaking = () => $('[name=how]:checked').value === 'speak';

async function call(path, method = 'GET', body, raw) {
  let r;
  try { r = await fetch('/api/public/' + path, {method, headers: {'X-App': 'patrol', ...(body && !raw ? {'Content-Type': 'application/json'} : {})}, body: raw ? body : body && JSON.stringify(body)}); } catch (e) { throw new Error(t('net')); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || t('bad'));
  return d;
}
function steps(el, n) { el.replaceChildren(...t('s').map((x, i) => { const li = document.createElement('li'), w = document.createElement('span'), k = i < n || n === 3 ? 0 : i === n ? 1 : 2; w.textContent = t('state')[k]; li.append(x, w); li.className = ['ok', 'now', ''][k]; if (i === n) li.setAttribute('aria-current', 'step'); return li; })); }
function wishes() {
  const k = $('#kind').value; $('#r').hidden = !asked;
  $('#kind').replaceChildren(...Object.entries(t('kinds')).map(([v, x]) => new Option(x, v))); if (k) $('#kind').value = k;
  $('#rlist').replaceChildren(...(asked || []).map(a => { const li = document.createElement('li'), b = document.createElement('span'); b.textContent = a.done ? a.answer : t('open'); li.append(t('kinds')[a.kind], b); return li; }));
}
function draw() {
  document.documentElement.lang = L; document.title = t('title'); $('#policy').href = 'legal.html' + (L === 'ta' ? '?lang=ta' : '') + '#privacy';
  $$('[data-t]').forEach(e => e.textContent = t(e.dataset.t));
  $$('[data-lang]').forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === L));
  if (!recorder) $('#rec').textContent = t('rec');
  if (speaking()) { $('#words label').textContent = t('checktext'); $('#th').textContent = t('checkhint'); } else $('#th').textContent = '';
  $('#voice').hidden = !speaking(); $('#words').hidden = speaking() && !audio;
  if (note) say(...note);
  if (ticket) steps($('#steps'), stage);
  if (tracked != null) steps($('#tsteps'), tracked);
  wishes();
}
function say(k, warn, arg) { note = k ? [k, warn, arg] : null; const e = $('#vs'), v = k && t(k); e.textContent = !k ? '' : typeof v === 'function' ? v(arg) : v || k; e.className = 'state' + (warn ? ' warn' : ''); }
function fail(el, m) { el.textContent = m || ''; el.hidden = !m; }

function agreed() { fail($('#err')); if ($('#agree').checked) return true; fail($('#err'), t('tick')); $('#agree').focus(); return false; }
async function hear(blob, name) {
  if (!agreed()) return;
  const me = ++run;
  audio = null; busy = true; fail($('#err')); draw();
  $('#play').src = URL.createObjectURL(blob); $('#play').hidden = false;
  const from = Date.now(), tick = setInterval(() => me === run && say('working', false, Math.round((Date.now() - from) / 1000)), 1000);
  say('working', false, 0);
  try {
    const {id} = await call(`audio?name=${encodeURIComponent(name)}&language=${$('#lang').value}&consent=${notice}`, 'PUT', blob, true);
    let r;
    do { await new Promise(x => setTimeout(x, 1500)); r = await call('audio/' + id); } while (r.state === 'working' && me === run);
    if (me !== run) return;
    if (r.state === 'failed') throw new Error(r.error);
    audio = id; $('#text').value = r.text; heardSite = r.websites[0] || '';
    if (r.websites.length && !$('#website').value) $('#website').value = r.websites[0];
    if (heardSite) say('checksite', true, heardSite); else say(r.clear < 70 ? 'unsure' : $('#website').value ? 'ready' : 'nosite', r.clear < 70 || !$('#website').value);
    draw(); $('#text').focus();
  } catch (e) { if (me === run) say(e.message, true); } finally { clearInterval(tick); if (me === run) busy = false; }
}
$('#rec').onclick = async () => {
  if (recorder) return recorder.stop();
  if (!agreed()) return;
  let s;
  try { s = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}}); } catch (e) { return say('nomic', true); }
  const kind = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find(k => MediaRecorder.isTypeSupported(k)), parts = [], from = Date.now();
  recorder = new MediaRecorder(s, kind ? {mimeType: kind} : {});
  const b = $('#rec'), clock = () => { const n = Math.floor((Date.now() - from) / 1000); b.textContent = `${t('stop')} ${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`; if (n >= longest - 2 && recorder) recorder.stop(); }, tick = setInterval(clock, 500);
  b.classList.add('live'); clock(); say();
  recorder.ondataavailable = e => e.data.size && parts.push(e.data);
  recorder.onstop = () => { clearInterval(tick); s.getTracks().forEach(x => x.stop()); const type = recorder.mimeType || 'audio/webm'; recorder = null; b.classList.remove('live'); b.textContent = t('rec'); hear(new Blob(parts, {type}), 'recording.' + (type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm')); };
  recorder.start(1000);
};
$('#up').onchange = e => { const f = e.target.files[0]; e.target.value = ''; if (f) hear(f, f.name); };
$$('[name=how]').forEach(r => r.onchange = draw);
$$('[data-lang]').forEach(b => b.onclick = () => { L = b.dataset.lang; draw(); });
$('#f').onsubmit = async e => {
  e.preventDefault(); fail($('#err'));
  const site = $('#website').value.trim();
  if (speaking() && heardSite && site && site !== heardSite) $('#text').value = $('#text').value.replaceAll(heardSite, site); // the misheard address must not be examined
  const text = $('#text').value.trim(), why = speaking() ? recorder || busy ? 'wait' : !audio ? 'first' : text.length < 20 ? 'short' : '' : text.length < 20 ? 'short' : '';
  if (why) return fail($('#err'), t(why));
  if (!agreed()) return;
  const b = $('#send'); b.disabled = true; b.textContent = t('sending');
  try {
    const r = await call('complaint', 'POST', {consent: notice, text, website: $('#website').value, amount: $('#amount').value, name: $('#name').value, mobile: $('#mobile').value, audio: speaking() ? audio : null});
    ticket = r.ticket; stage = 0; $('#no').textContent = ticket; $('#ticket').value = ticket;
    $('#file').hidden = true; $('#done').hidden = false; steps($('#steps'), 0); $('#done h1').focus(); follow(ticket);
  } catch (x) { fail($('#err'), x.message); } finally { b.disabled = false; b.textContent = t('send'); }
};
async function follow(no) {
  while (ticket === no && stage < 2) { await new Promise(x => setTimeout(x, 3000)); try { const n = (await call('ticket/' + no)).progress; if (ticket === no) steps($('#steps'), stage = n); } catch (e) { /* tried again */ } }
}
$('#again').onclick = () => { ticket = ''; audio = null; run++; busy = false; say(); $('#f').reset(); $('#play').hidden = true; $('#done').hidden = true; $('#file').hidden = false; draw(); scrollTo(0, 0); };
$('#copy').onclick = async () => { try { await navigator.clipboard.writeText(ticket); $('#copy').textContent = t('copied'); } catch (e) { getSelection().selectAllChildren($('#no')); } };
$('#t').onsubmit = async e => { e.preventDefault(); fail($('#terr')); tracked = null; asked = null; wishes(); $('#tsteps').replaceChildren(); const v = $('#ticket').value.trim(); if (!v) return; try { const d = await call('ticket/' + encodeURIComponent(v)); tracked = d.progress; asked = d.requests; steps($('#tsteps'), tracked); wishes(); } catch (x) { fail($('#terr'), x.message); } };
$('#r').onsubmit = async e => { e.preventDefault(); fail($('#rerr')); try { await call('request', 'POST', {ticket: $('#ticket').value, kind: $('#kind').value, text: $('#rtext').value}); $('#rtext').value = ''; asked = (await call('ticket/' + encodeURIComponent($('#ticket').value.trim()))).requests; wishes(); } catch (x) { fail($('#rerr'), x.message); } };
draw();
call('portal').then(d => { notice = d.notice; $('#demo').hidden = !d.demo; longest = d.longest; if (!d.on) { $('#send').disabled = true; fail($('#err'), t('off')); } if (!d.speech) { $('[value=speak]').disabled = true; } }).catch(() => {});
