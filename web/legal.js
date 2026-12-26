'use strict';
/* The notes for people who complain, English and Tamil. A line starting with "- " is a list item, "# " a heading, "a | b" a pair.
   Change NOTICE in app/portal.py and DATE here together when the privacy policy changes. {x} is filled from Settings, Office. */
const DATE = '2026-12-23';
const UI = {en: {brand: 'Cyber Crime Wing', dept: 'Tamil Nadu', date: 'Last updated: 23 December 2026', none: 'Not yet named', nophone: 'Not yet given'},
  ta: {brand: 'சைபர் குற்றப் பிரிவு', dept: 'தமிழ்நாடு', date: 'கடைசியாகப் புதுப்பித்தது: 23 டிசம்பர் 2026', none: 'இன்னும் நியமிக்கப்படவில்லை', nophone: 'இன்னும் தரப்படவில்லை'}};
const DOCS = {
  privacy: {en: ['Privacy policy', `# Who is responsible
{office}
{address}
# What we collect
Your complaint and the website address | To examine the reported website
Amount lost (optional) | To judge how serious the case is
Name and mobile number (optional) | To contact you
Voice recording, if you choose to speak | To write down your complaint. The recording is kept with the case
Time, language and your consent | To prove what was registered and when
Officers: username, email, role, activity | To control access and keep a record of who did what
Do not send card numbers, passwords, PINs, OTPs or Aadhaar numbers.
# Legal ground
Your consent, and the duty of the police to prevent, detect and investigate offences. The Digital Personal Data Protection Act, 2023 has special rules for this work in section 17.
# Who receives it
- Officers with an account for this system
- Courts and other authorities, where the law allows it
- Website addresses and domain names found in a complaint can be looked up with outside services such as domain registers and warning lists. Your name and mobile number are not part of these lookups
Your data is not sold and not used for advertising. Speech is turned into text on our own computer.
# How long it is kept
As long as the case and the law require. Nothing is deleted automatically.
# Your rights
You can ask for a copy, a correction or deletion, withdraw your consent, or send a grievance. Open "Track a complaint" with your ticket number. Withdrawing does not undo work already done. Data needed for an investigation or as evidence may have to be kept.
You can also complain to the Data Protection Board of India once it accepts complaints.
# Children
A person under 18 should complain together with a parent or guardian.
# Data breach
If your data is exposed, we will inform you and the Data Protection Board as the law requires.`],
    ta: ['தனியுரிமைக் கொள்கை', `# யார் பொறுப்பு
{office}
{address}
# நாங்கள் சேகரிப்பவை
உங்கள் புகார், இணையதள முகவரி | புகாரளித்த இணையதளத்தை ஆய்வு செய்ய
இழந்த தொகை (விருப்பம்) | வழக்கின் தீவிரத்தை மதிப்பிட
பெயர், கைபேசி எண் (விருப்பம்) | உங்களைத் தொடர்புகொள்ள
குரல் பதிவு, நீங்கள் பேசத் தேர்ந்தெடுத்தால் | புகாரை எழுத்தாக்க. பதிவு வழக்குடன் வைக்கப்படும்
நேரம், மொழி, உங்கள் ஒப்புதல் | எது எப்போது பதிவானது என்பதை நிரூபிக்க
அதிகாரிகள்: பயனர்பெயர், மின்னஞ்சல், பொறுப்பு, செயல்பாடு | அணுகலைக் கட்டுப்படுத்த, யார் என்ன செய்தார் எனப் பதிவு செய்ய
அட்டை எண், கடவுச்சொல், PIN, OTP, ஆதார் எண் ஆகியவற்றை அனுப்ப வேண்டாம்.
# சட்ட அடிப்படை
உங்கள் ஒப்புதல்; குற்றங்களைத் தடுக்கவும் கண்டறியவும் விசாரிக்கவும் காவல்துறைக்கு உள்ள கடமை. இப்பணிக்கு டிஜிட்டல் தனிநபர் தரவுப் பாதுகாப்புச் சட்டம், 2023 பிரிவு 17 சிறப்பு விதிகளைக் கொண்டுள்ளது.
# யார் பெறுகிறார்கள்
- இந்த அமைப்பில் கணக்கு உள்ள அதிகாரிகள்
- சட்டம் அனுமதிக்கும் இடத்தில் நீதிமன்றங்கள், பிற அதிகார அமைப்புகள்
- புகாரில் உள்ள இணையதள முகவரிகள் வெளிச் சேவைகளில் (டொமைன் பதிவேடு, எச்சரிக்கைப் பட்டியல்) தேடப்படலாம். உங்கள் பெயரும் கைபேசி எண்ணும் அத்தேடலில் சேர்க்கப்படாது
உங்கள் தரவு விற்கப்படாது, விளம்பரத்துக்குப் பயன்படுத்தப்படாது. பேச்சு எங்கள் கணினியிலேயே எழுத்தாக மாற்றப்படுகிறது.
# எவ்வளவு காலம்
வழக்கும் சட்டமும் கோரும் வரை. எதுவும் தானாக நீக்கப்படாது.
# உங்கள் உரிமைகள்
நகல், திருத்தம், நீக்கம் கேட்கலாம்; ஒப்புதலைத் திரும்பப் பெறலாம்; குறை தெரிவிக்கலாம். புகார்ப் பக்கத்தில் "புகாரின் நிலை" என்ற இடத்தில் உங்கள் புகார் எண்ணை உள்ளிடவும். ஏற்கனவே செய்த பணி மாறாது. விசாரணைக்கு அல்லது சாட்சியமாகத் தேவைப்படும் தரவை வைத்திருக்க வேண்டியிருக்கலாம்.
இந்தியத் தரவுப் பாதுகாப்பு வாரியம் புகார்களை ஏற்கத் தொடங்கியதும் அங்கும் புகார் செய்யலாம்.
# குழந்தைகள்
18 வயதுக்குட்பட்டவர் பெற்றோர் அல்லது பாதுகாவலருடன் சேர்ந்து புகார் செய்ய வேண்டும்.
# தரவு மீறல்
உங்கள் தரவு வெளியானால், சட்டப்படி உங்களுக்கும் வாரியத்துக்கும் தெரிவிப்போம்.`]},
  grievance: {en: ['Grievance officer', `Name | {officer}
Designation | {officer_post}
Phone | {officer_phone}
Email | {officer_email}
Office | {office}
Address | {address}
# How to send a grievance
Open "Track a complaint", enter your ticket number and choose "Grievance". The answer appears at the same place.
# Emergency
Money lost to online fraud: call 1930. Immediate danger: call 112.`],
    ta: ['குறைதீர் அதிகாரி', `பெயர் | {officer}
பதவி | {officer_post}
தொலைபேசி | {officer_phone}
மின்னஞ்சல் | {officer_email}
அலுவலகம் | {office}
முகவரி | {address}
# குறை தெரிவிக்க
புகார்ப் பக்கத்தில் "புகாரின் நிலை" என்ற இடத்தில் புகார் எண்ணை உள்ளிட்டு "குறை" என்பதைத் தேர்ந்தெடுக்கவும். பதில் அதே இடத்தில் தோன்றும்.
# அவசரம்
இணைய மோசடியில் பணம் இழந்தால் 1930 ஐ அழைக்கவும். உடனடி ஆபத்து: 112.`]},
  access: {en: ['Accessibility', `We aim for level AA of the Web Content Accessibility Guidelines 2.1. An independent test has not been done yet.
- Every page works with the keyboard
- Pictures and charts have a text description
- Text can be enlarged in the browser
- The complaint page is in English and Tamil, typed or spoken
If something does not work for you, tell the grievance officer.`],
    ta: ['அணுகல்தன்மை', `இணைய உள்ளடக்க அணுகல்தன்மை வழிகாட்டுதல்கள் 2.1 இன் AA நிலையை இலக்காகக் கொண்டுள்ளோம். சுயாதீனச் சோதனை இன்னும் நடக்கவில்லை.
- ஒவ்வொரு பக்கமும் விசைப்பலகையால் இயங்கும்
- படங்களுக்கும் வரைபடங்களுக்கும் உரை விளக்கம் உண்டு
- உலாவியில் எழுத்தைப் பெரிதாக்கலாம்
- புகார்ப் பக்கம் ஆங்கிலத்திலும் தமிழிலும் உள்ளது; எழுதலாம் அல்லது பேசலாம்
ஏதேனும் இயங்காவிட்டால் குறைதீர் அதிகாரியிடம் தெரிவிக்கவும்.`]},
  credits: {en: ['Copyright and credits', `Text on this website may be quoted accurately and with the source named. The emblem may not be reused.
# Material by others
Madras High Court photo | Yoga Balaji, Wikimedia Commons, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), [source](https://commons.wikimedia.org/wiki/File:Chennai_High_Court.jpg). Made smaller and cropped
Emblem of Tamil Nadu | Government of Tamil Nadu. File from Wikimedia Commons
Anek Tamil typeface | Ek Type, [SIL Open Font License 1.1](fonts/OFL.txt)
Network drawing | force-graph, [MIT](vendor/force-graph-LICENSE.txt)
Charts | Apache ECharts, [Apache License 2.0](vendor/echarts-LICENSE.txt), [notice](vendor/echarts-NOTICE.txt)
Sign-in layout | After "animated login form" by Bedimcode, [MIT licence](vendor/design-LICENSES.txt)
Card style | After Kokonut UI, [MIT licence](vendor/design-LICENSES.txt)
# Links
Links to other websites are for information. We are not responsible for their content.`],
    ta: ['பதிப்புரிமை', `இந்த இணையதளத்தின் உரையை மூலத்தைக் குறிப்பிட்டுத் துல்லியமாக மேற்கோள் காட்டலாம். சின்னத்தை மறுபயன்பாடு செய்யக்கூடாது.
# பிறர் உருவாக்கியவை
சென்னை உயர்நீதிமன்றப் படம் | Yoga Balaji, Wikimedia Commons, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), [மூலம்](https://commons.wikimedia.org/wiki/File:Chennai_High_Court.jpg). அளவு குறைத்து வெட்டப்பட்டது
தமிழ்நாடு சின்னம் | தமிழ்நாடு அரசு. கோப்பு: Wikimedia Commons
Anek Tamil எழுத்துரு | Ek Type, [SIL Open Font License 1.1](fonts/OFL.txt)
Network | force-graph, [MIT](vendor/force-graph-LICENSE.txt)
வரைபடங்கள் | Apache ECharts, [Apache License 2.0](vendor/echarts-LICENSE.txt), [அறிவிப்பு](vendor/echarts-NOTICE.txt)
உள்நுழைவு வடிவம் | Bedimcode "animated login form", [MIT](vendor/design-LICENSES.txt)
அட்டை வடிவம் | Kokonut UI, [MIT](vendor/design-LICENSES.txt)
# இணைப்புகள்
பிற இணையதளங்களுக்கான இணைப்புகள் தகவலுக்கு மட்டுமே. அவற்றின் உள்ளடக்கத்துக்கு நாங்கள் பொறுப்பல்ல.`]}};
let lang = new URLSearchParams(location.search).get('lang') === 'ta' ? 'ta' : 'en', office = {};
const $ = s => document.querySelector(s), node = (tag, ...kids) => { const e = document.createElement(tag); e.append(...kids); return e; };
const rich = s => s.split(/(\[[^\]]+\]\([^)]+\))/).filter(Boolean).map(x => { const m = x.match(/^\[([^\]]+)\]\(([^)]+)\)$/); if (!m) return x; const a = node('a', m[1]); a.href = m[2]; return a; });
const fill = s => s.replace(/\{(\w+)\}/g, (_, k) => office[k] || (k === 'officer' ? UI[lang].none : UI[lang].nophone));
function draw(moved) {
  const key = DOCS[location.hash.slice(1)] ? location.hash.slice(1) : 'privacy', [title, body] = DOCS[key][lang], out = [];
  document.documentElement.lang = lang; document.title = title; $('#brand').textContent = UI[lang].brand; $('#dept').textContent = UI[lang].dept;
  document.querySelectorAll('[data-lang]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === lang)));
  $('#toc').replaceChildren(...Object.entries(DOCS).map(([k, d]) => { const a = node('a', d[lang][0]); a.href = '#' + k; if (k === key) a.setAttribute('aria-current', 'page'); return a; }));
  let box = null;
  for (const raw of body.split('\n')) {
    const s = fill(raw), pair = s.split(' | '), want = s.startsWith('- ') ? 'UL' : pair.length === 2 ? 'DL' : '';
    if (!want) { box = null; out.push(s.startsWith('# ') ? node('h2', s.slice(2)) : node('p', ...rich(s))); continue; }
    if (!box || box.tagName !== want) out.push(box = node(want));
    if (want === 'UL') box.append(node('li', ...rich(s.slice(2)))); else box.append(node('dt', pair[0]), node('dd', ...rich(pair[1])));
  }
  const d = node('p', UI[lang].date); d.className = 'date';
  $('#doc').replaceChildren(node('h1', title), d, ...out);
  if (moved) { scrollTo(0, 0); $('#doc').focus({preventScroll: true}); }
}
document.querySelectorAll('[data-lang]').forEach(b => b.onclick = () => { lang = b.dataset.lang; draw(); });
addEventListener('hashchange', () => draw(true));
document.addEventListener('office', e => { office = e.detail; draw(); });
draw();
