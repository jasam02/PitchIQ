/* PitchIQ \u00b7 the home page: every uploaded video as a match (served at /home.js; the backend is home.py and server.py's
   /api/matches, /api/home/thumb and /api/home/setup).

   The page opens on it (index.html's start asks Home.wanted(): unless the address names the studio, '#studio...'). One
   card per match: a frame of it (chosen at random once), its name, when it was uploaded, its length and size, and how
   far it was analysed:
     analyzed (a full match assembled)   SEE ANALYSIS: the studio with that full match open
     segments only                       SEE ANALYSIS (the studio, its latest Segment result) and ANALYZE FULL MATCH
     analysing                           a green ring filling up over the frame with the percentage in its middle (the
                                         studio's full-match progress), SEE PROGRESS (the studio's full-match panel)
     paused, stopped or failed           CONTINUE ANALYSIS (the studio's full-match panel: Resume or start over)
     not analysed                        ANALYZE FULL MATCH and ANALYZE IN SEGMENTS
   ANALYZE FULL MATCH asks the setup first (the footage, the age group, the playing level, the match format and the
   playing style: POST /api/home/setup), then opens the studio with the Analyze dock on Full match; ANALYZE IN SEGMENTS
   opens it on Segment. Opening a match is POST /api/open (refused while a run processes another video) and a reload at
   '#studio/match/<id>', '#studio/full' or '#studio/segment', which index.html's start hands back once the studio is up
   (Home.applyIntent); the address then keeps '#studio' so that a reload stays in the studio. */
(function (global) {
'use strict';

const POLL_BUSY_MS = 4000;     // while a match is analysed: its progress
const POLL_MS = 30000;         // otherwise: new runs and uploads
const SVG = 'http://www.w3.org/2000/svg';
const RING_R = 44, RING_C = 2 * Math.PI * RING_R;   // the progress ring's radius and length, in its 100 x 100 box
const byId = (id) => document.getElementById(id);
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const pad2 = (n) => String(n).padStart(2, '0');
function mk(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}
function btn(label, onclick, cls) {
  const b = mk('button', cls || null, label);
  b.type = 'button';
  if (onclick) b.addEventListener('click', onclick);
  return b;
}
async function api(path, body) {
  const options = body === undefined ? {cache: 'no-store'} :
    {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const response = await fetch(path, options);
  let out = {};
  try { out = await response.json(); } catch (e) { /* not JSON */ }
  if (!response.ok) {
    const error = new Error(out.error || `The server answered ${response.status}.`);
    error.problems = out.problems;
    throw error;
  }
  return out;
}
function lengthText(seconds) {
  if (!isNum(seconds)) return null;
  const t = Math.round(seconds), h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = t % 60;
  return h ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`;
}
function sizeText(mb) {
  if (!isNum(mb)) return null;
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
}
function dayText(iso) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return null;
  return d.toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'});
}
const titleCase = (s) => String(s || '').toLowerCase().replace(/(^|[\s/-])([a-z])/g, (m, a, b) => a + b.toUpperCase());
function svg(tag, attrs) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, String(v));
  return e;
}
const reduced = () => !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

// ---------- state ----------
const st = {data: null, timer: 0, catalogue: null, setupFor: null, acting: false, intent: null,
            rings: new Map()};   // match key -> the progress its ring showed last (each poll draws the cards again)

function wanted() {
  if (document.documentElement.dataset.demo) return false;      // the view-only demo opens its match directly
  return !String(location.hash || '').startsWith('#studio');
}
function readIntent() {
  // '#studio/match/<id>' | '#studio/full' | '#studio/segment': what the studio does once it is up; the address keeps '#studio'
  const m = String(location.hash || '').match(/^#studio\/(match|full|segment)(?:\/([\w-]+))?$/);
  if (!m) return null;
  try { history.replaceState(null, '', '#studio'); } catch (e) { /* the address keeps it: harmless */ }
  return {kind: m[1], id: m[2] || null};
}

// ---------- the page ----------
function message(text, error) {
  const el = byId('hmMsg');
  if (!el) return;
  el.textContent = text || '';
  el.hidden = !text;
  el.classList.toggle('error', !!error);
}
function statusOf(m) {
  const a = m.analysis || {}, full = a.full || {};
  const seg = a.segments ? `${a.segments} segment run${a.segments === 1 ? '' : 's'}` : '';
  if (a.state === 'full') return {cls: 'is-full', text: 'Analyzed', detail: `Full match${dayText(full.updated || full.created) ? ' \u00b7 ' + dayText(full.updated || full.created) : ''}${seg ? ' \u00b7 ' + seg : ''}`};
  if (a.state === 'running') return {cls: 'is-running', text: 'Analyzing', detail: `Full match \u00b7 ${full.done || 0} of ${full.segments || 0} parts done`};
  if (a.state === 'stopped') return {cls: 'is-stopped', text: full.state === 'failed' ? 'Analysis failed' : 'Analysis paused', detail: `Full match \u00b7 ${full.done || 0} of ${full.segments || 0} parts done${seg ? ' \u00b7 ' + seg : ''}`};
  if (a.state === 'segments') return {cls: 'is-segments', text: 'Segments analyzed', detail: `${seg} \u00b7 the full match not yet`};
  return {cls: 'is-none', text: 'Not analyzed', detail: 'Analyze the whole match, or a stretch of it in segments'};
}
function render() {
  const data = st.data, cards = byId('hmCards'), empty = byId('hmEmpty');
  if (!cards) return;
  const list = (data && data.matches) || [];
  empty.hidden = !!list.length || !data;
  byId('hmCount').textContent = data ? `${list.length} match${list.length === 1 ? '' : 'es'}` : '';
  cards.replaceChildren(...list.map(card));
}
function card(m) {
  const a = m.analysis || {}, s = statusOf(m), busyElsewhere = !!(st.data && st.data.busy) && st.data.open !== m.key;
  const el = mk('article', 'hm-card' + (st.data && st.data.open === m.key ? ' is-open' : ''));
  const thumb = mk('div', 'hm-thumb');
  const img = mk('img');
  img.loading = 'lazy'; img.alt = `A frame of ${m.name}`; img.src = m.thumb;
  img.addEventListener('error', () => img.classList.add('hm-missing'));
  thumb.append(img);
  const len = lengthText(m.video && m.video.duration);
  if (len) thumb.append(mk('span', 'hm-dur', len));
  if (a.state === 'running' || (a.state === 'stopped' && isNum(a.progress))) {
    thumb.classList.add('is-busy');
    thumb.append(ring(m, a));
  }
  const body = mk('div', 'hm-body');
  const status = mk('span', 'hm-status ' + s.cls);
  status.append(mk('i'), document.createTextNode(s.text));
  const title = mk('h2', null, String(m.name).replace(/\.[a-z0-9]{2,4}$/i, ''));
  title.title = m.name;
  const facts = [dayText(m.added) ? `Uploaded ${dayText(m.added)}` : null,
                 m.video && m.video.height ? `${m.video.height}p` : null, sizeText(m.sizeMB)].filter(Boolean);
  body.append(status, title, mk('p', 'hm-meta', facts.join(' \u00b7 ')), mk('p', 'hm-detail', s.detail));
  const buttons = mk('div', 'hm-buttons'), full = a.full || {};
  const add = (label, fn, primary) => { const b = btn(label, () => go(m, fn), primary ? 'primary' : null); b.disabled = busyElsewhere; buttons.append(b); return b; };
  if (a.state === 'full') add('See analysis', {kind: 'match', id: full.id}, true);
  else if (a.state === 'running') add('See progress', {kind: 'full'}, true);
  else if (a.state === 'stopped') add('Continue analysis', {kind: 'full'}, true);
  else if (a.state === 'segments') add('See analysis', {kind: 'studio'}, true);
  if (a.state === 'none' || a.state === 'segments') add('Analyze full match', {kind: 'setup'}, a.state === 'none');
  if (a.state === 'none') add('Analyze in segments', {kind: 'segment'});
  if (a.state === 'stopped' && a.segments) add('See analysis', {kind: 'studio'});
  body.append(buttons);
  if (busyElsewhere) body.append(mk('p', 'hm-note', 'Another video is being analysed: open it when that has finished.'));
  el.append(thumb, body);
  return el;
}

function ring(m, a) {
  // The progress of a full-match analysis over the card's frame: a green ring that fills up, the percentage in its
  // middle and a light running round while it is analysed (amber and still when paused or failed). The cards are drawn
  // again at every poll: the ring starts at the value it showed last and glides to the new one (index.html .hm-ring).
  const running = a.state === 'running', known = isNum(a.progress), p = known ? Math.max(0, Math.min(1, a.progress)) : 0;
  const was = st.rings.has(m.key) ? st.rings.get(m.key) : 0, full = a.full || {};
  const box = mk('div', 'hm-ring' + (running ? '' : ' is-stopped'));
  box.setAttribute('role', 'progressbar');
  box.setAttribute('aria-label', `${m.name}: full match analysis`);
  box.setAttribute('aria-valuemin', '0'); box.setAttribute('aria-valuemax', '100');
  box.setAttribute('aria-valuenow', String(Math.round(p * 100)));
  if (a.stage) box.title = `${a.stage}: ${Math.round(p * 100)}%`;
  const art = svg('svg', {viewBox: '0 0 100 100', 'aria-hidden': 'true', focusable: 'false'});
  const arc = svg('circle', {class: 'val', cx: 50, cy: 50, r: RING_R, 'stroke-dasharray': RING_C.toFixed(2)});
  arc.style.strokeDashoffset = String(RING_C * (1 - was));
  art.append(svg('circle', {class: 'trk', cx: 50, cy: 50, r: RING_R}), arc);
  if (running) {
    const orbit = svg('g', {class: 'orbit'});
    orbit.append(svg('circle', {cx: 50, cy: 50, r: RING_R, 'stroke-dasharray': `9 ${(RING_C - 9).toFixed(2)}`}));
    art.append(orbit);
  }
  const words = mk('div', 'hm-ring-txt'), num = mk('b'), digits = document.createTextNode(String(Math.round(was * 100)));
  num.append(digits, mk('small', null, '%'));
  words.append(num, mk('span', null, running ? (known ? 'Analyzing' : 'Starting') : full.state === 'failed' ? 'Failed' : 'Paused'));
  box.append(art, words);
  st.rings.set(m.key, p);
  if (Math.abs(p - was) < 1e-4) return box;
  const go = () => {
    arc.style.strokeDashoffset = String(RING_C * (1 - p));
    if (reduced()) { digits.textContent = String(Math.round(p * 100)); return; }
    // the percentage counts along with the ring (the same 1 s ease as its CSS transition)
    const t0 = performance.now(), ms = 1000;
    const step = (now) => {
      const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
      digits.textContent = String(Math.round((was + (p - was) * e) * 100));
      if (k < 1 && box.isConnected) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  // two frames on: the card is in the page with the old value, so the change is a transition
  requestAnimationFrame(() => requestAnimationFrame(go));
  return box;
}

async function load() {
  clearTimeout(st.timer);
  try {
    st.data = await api('/api/matches');
    if (!st.setupFor) { render(); }
    if (!st.acting) message('');
  } catch (error) {
    message(`The matches could not be read: ${error.message}`, true);
  }
  const busy = st.data && (st.data.busy || (st.data.matches || []).some((m) => (m.analysis || {}).state === 'running'));
  st.timer = setTimeout(load, busy ? POLL_BUSY_MS : POLL_MS);
}

// ---------- opening a match in the studio ----------
async function go(m, what) {
  if (st.acting) return;
  if (what.kind === 'setup') { openSetup(m); return; }
  st.acting = true;
  message(`Opening ${m.name}\u2026`);
  try {
    if (!st.data || st.data.open !== m.key) await api('/api/open', {file: m.file});
    enter(what);
  } catch (error) {
    st.acting = false;
    message(error.message, true);
  }
}
function enter(what) {
  const tail = what.kind === 'match' && what.id ? `match/${what.id}` : what.kind === 'full' || what.kind === 'segment' ? what.kind : '';
  location.hash = tail ? `#studio/${tail}` : '#studio';
  location.reload();
}

// ---------- the setup asked before a full-match analysis ----------
async function catalogue() {
  if (st.catalogue) return st.catalogue;
  st.catalogue = await api('/api/coaching/profiles');
  return st.catalogue;
}
function option(value, label, selected) {
  const o = mk('option', null, label);
  o.value = value;
  if (selected) o.selected = true;
  return o;
}
function formatDefault(cat, age) {
  const d = (cat.formatDefaults || {})[age];
  return d && (d.auto || d.US) ? (d.auto || d.US) : null;
}
async function openSetup(m) {
  st.setupFor = m;
  const panel = byId('hmSetup'), list = byId('hmList');
  list.hidden = true; panel.hidden = false;
  byId('hmSetupTitle').textContent = String(m.name).replace(/\.[a-z0-9]{2,4}$/i, '');
  const img = byId('hmSetupThumb');
  img.src = m.thumb; img.alt = `A frame of ${m.name}`;
  const len = lengthText(m.video && m.video.duration);
  byId('hmSetupMeta').textContent = [len ? `${len} of video` : null, m.video && m.video.height ? `${m.video.height}p` : null, sizeText(m.sizeMB)].filter(Boolean).join(' \u00b7 ');
  setupMessage('Reading the setup\u2026');
  window.scrollTo({top: 0, behavior: 'smooth'});
  try {
    const [cat, saved] = await Promise.all([catalogue(), api(`/api/home/setup?file=${encodeURIComponent(m.file)}`)]);
    if (st.setupFor !== m) return;
    fillSetup(cat, (saved && saved.setup) || {});
    paintSetupState();
  } catch (error) {
    setupMessage(`The setup could not be read: ${error.message}`, true);
  }
}
function closeSetup() {
  st.setupFor = null;
  byId('hmSetup').hidden = true;
  byId('hmList').hidden = false;
  render();
}
const form = {footage: null, levelTouched: false, formatTouched: false};
function fillSetup(cat, saved) {
  form.footage = saved.footage || null;
  form.levelTouched = !!saved.playingLevel; form.formatTouched = !!saved.format;
  paintFootage();
  const age = byId('hmAge'), level = byId('hmLevel'), fmt = byId('hmFormat'), style = byId('hmStyle');
  age.replaceChildren(option('', 'Choose the age group', !saved.ageGroup),
                      ...(cat.ageGroups || []).map((a) => option(a.id, a.id === 'Adult' ? 'Adult' : a.id, saved.ageGroup === a.id)));
  level.replaceChildren(...(cat.levels || []).map((l) => option(String(l.level), `${l.level} \u00b7 ${titleCase(l.name)}`, saved.playingLevel === l.level)));
  fmt.replaceChildren(...(cat.formats || []).map((f) => option(String(f.players), f.name, saved.format && saved.format.players === f.players)));
  style.replaceChildren(...(cat.styles || []).map((s) => option(s.id, s.name, (saved.style || 'unknown') === s.id)));
  if (!saved.playingLevel) level.value = '';
  if (!saved.format) fmt.value = '';
  ageChanged(cat);
  describe(cat);
}
function ageChanged(cat) {
  const age = byId('hmAge').value, a = (cat.ageGroups || []).find((x) => x.id === age);
  if (a && !form.levelTouched && isNum(a.typicalLevel)) byId('hmLevel').value = String(a.typicalLevel);
  const d = age ? formatDefault(cat, age) : null;
  if (d && !form.formatTouched) byId('hmFormat').value = String(d.players);
  paintSetupState();
}
function describe(cat) {
  const level = (cat.levels || []).find((l) => String(l.level) === byId('hmLevel').value);
  byId('hmLevelHelp').textContent = level ? level.summary : 'Read from the age group until you choose one.';
  const style = (cat.styles || []).find((s) => s.id === byId('hmStyle').value);
  byId('hmStyleHelp').textContent = style ? style.description : '';
  const f = (cat.formats || []).find((x) => String(x.players) === byId('hmFormat').value);
  byId('hmFormatHelp').textContent = f ? `${f.players} a side${f.goalkeeperDefault ? ' with goalkeepers' : ''}: PitchIQ keeps ${f.players - (f.goalkeeperDefault ? 1 : 0)} outfield places per team.` : 'Follows the age group until you choose one.';
}
function paintFootage() {
  for (const b of document.querySelectorAll('#hmFootage button[data-footage]')) b.setAttribute('aria-pressed', String(b.dataset.footage === form.footage));
  paintSetupState();
}
function ready() { return !!form.footage && !!byId('hmAge').value; }
function paintSetupState() {
  const go = byId('hmContinue');
  if (go) go.disabled = !ready() || st.acting;
  const hint = !form.footage ? 'Choose how the match was filmed.' : !byId('hmAge').value ? 'Choose the age group.' : '';
  if (!st.acting) setupMessage(hint);
}
function setupMessage(text, error) {
  const el = byId('hmSetupMsg');
  if (!el) return;
  el.textContent = text || '';
  el.classList.toggle('error', !!error);
}
async function continueSetup() {
  const m = st.setupFor;
  if (!m || st.acting || !ready()) return;
  const players = Number(byId('hmFormat').value), cat = st.catalogue || {};
  const f = (cat.formats || []).find((x) => x.players === players);
  const body = {file: m.file, footage: form.footage, ageGroup: byId('hmAge').value, federation: 'auto',
                style: byId('hmStyle').value || 'unknown'};
  if (byId('hmLevel').value) body.playingLevel = Number(byId('hmLevel').value);
  if (f) body.format = {players: f.players, goalkeeper: !!f.goalkeeperDefault};
  st.acting = true; paintSetupState();
  setupMessage('Saving the setup\u2026');
  try {
    await api('/api/home/setup', body);
    if (!st.data || st.data.open !== m.key) await api('/api/open', {file: m.file});
    setupMessage('Opening the full match analysis\u2026');
    enter({kind: 'full'});
  } catch (error) {
    st.acting = false; paintSetupState();
    const more = Array.isArray(error.problems) && error.problems.length ? ` (${error.problems.join('; ')})` : '';
    setupMessage(error.message + more, true);
  }
}

// ---------- uploading a new match ----------
function upload(file) {
  if (!file) return;
  const row = byId('hmUploadRow'), bar = byId('hmUploadBar'), text = byId('hmUploadStatus');
  const request = new XMLHttpRequest();
  row.hidden = false; bar.value = 0; text.className = '';
  text.textContent = `Uploading ${file.name}\u2026`;
  for (const id of ['hmUpload', 'hmUploadEmpty']) { const b = byId(id); if (b) b.disabled = true; }
  const done = (error) => {
    for (const id of ['hmUpload', 'hmUploadEmpty']) { const b = byId(id); if (b) b.disabled = false; }
    if (!error) { location.hash = '#home'; location.reload(); return; }
    text.className = 'error'; text.textContent = error; bar.hidden = true;
  };
  request.upload.onprogress = (e) => { if (e.lengthComputable) { bar.value = e.loaded / e.total; text.textContent = `Uploading ${file.name} \u00b7 ${Math.round(e.loaded / e.total * 100)}%`; } };
  request.upload.onload = () => { text.textContent = 'Checking the video\u2026'; };
  request.onload = () => {
    let out = {};
    try { out = JSON.parse(request.responseText); } catch (e) { /* not JSON */ }
    done(request.status === 200 ? null : out.error || `Upload failed (${request.status}).`);
  };
  request.onerror = () => done('Upload failed: the server could not be reached.');
  request.open('POST', '/api/upload');
  request.setRequestHeader('Content-Type', 'application/octet-stream');
  request.setRequestHeader('X-Filename', encodeURIComponent(file.name));
  request.send(file);
}

// ---------- start ----------
function wire() {
  const pick = byId('hmFile');
  for (const id of ['hmUpload', 'hmUploadEmpty']) { const b = byId(id); if (b) b.addEventListener('click', () => pick.click()); }
  pick.addEventListener('change', () => { upload(pick.files[0]); pick.value = ''; });
  for (const b of document.querySelectorAll('#hmFootage button[data-footage]')) b.addEventListener('click', () => { form.footage = b.dataset.footage; paintFootage(); });
  byId('hmAge').addEventListener('change', () => { ageChanged(st.catalogue || {}); describe(st.catalogue || {}); });
  byId('hmLevel').addEventListener('change', () => { form.levelTouched = true; describe(st.catalogue || {}); });
  byId('hmFormat').addEventListener('change', () => { form.formatTouched = true; describe(st.catalogue || {}); });
  byId('hmStyle').addEventListener('change', () => describe(st.catalogue || {}));
  byId('hmBack').addEventListener('click', closeSetup);
  byId('hmContinue').addEventListener('click', continueSetup);
}
function start() {
  document.body.classList.add('home-mode');
  const crumb = byId('headerMatch');
  if (crumb) crumb.textContent = 'Matches';
  try { wire(); } catch (error) { console.error('Home: wiring failed', error); }
  load();
}
function applyIntent() {
  // index.html calls this once the studio is up (the video, its result and Full Match Mode)
  const i = st.intent;
  st.intent = null;
  if (!i || !global.FullMatch) return;
  if (i.kind === 'match') { if (i.id) global.FullMatch.open(i.id); return; }
  global.FullMatch.setDockMode(i.kind === 'full' ? 'match' : 'segment');
  const dock = byId('dock'), toggle = byId('dockToggle');
  if (dock && dock.classList.contains('collapsed') && toggle) toggle.click();
  if (dock) setTimeout(() => dock.scrollIntoView({behavior: 'smooth', block: 'start'}), 120);
}

st.intent = readIntent();
global.Home = {wanted, start, applyIntent, get state() { return st; }};
})(window);
