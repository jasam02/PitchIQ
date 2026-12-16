/* PitchIQ prototype (static demo; tools/demo_static.py writes the site around this script).

   The page is the app's own: its stylesheet (app.css) and its markup as the running demo drew it (snapshots, in
   data/<id>/snaps.js). What plays is a stretch of each match (data/<id>/clip.mp4) with the run's own frames
   (data/<id>/clip.js):
   - Tracking draws the boxes, labels, ball and pitch outline as the app's render() draws them; a key moment plays as
     the app's moment player plays it (the lead-up, the key frame with its annotation drawn by coaching.js, the chip);
   - 2D match runs the app's tactical.js on the same frames, the possession line and strip from the record's runs;
   - Analytics and Coaching report swap the snapshots of the app's views by their own tabs and team choices.
   The time control spans the clip. clip.meta.polish is the prototype's hand-made presentation (WORK/polish.json):
   team names, the possession figures shown, which key moments the report keeps; labels lose the provisional '?'.
   Times are the match video's: clip time 0 is meta.start. Nothing is sent anywhere; nothing is analysed here. */
(function () {
'use strict';

const $ = (id) => document.getElementById(id);
const COLORS = {A: '#b98cff', B: '#f6b564', GK: '#ff5fa2', REF: '#ffe164', IGNORE: '#8a96a3', UNCERTAIN: '#a9b4c2',
                CANDIDATE: '#ffffff', REJECTED: '#ee7777', PITCH: '#7cc8ff', CALIBRATED: '#5ce1c6', BALL: '#c6ff3d'};
const STATES = ['confirmed', 'candidate', 'uncertain', 'unknown'];
const VIEW_LABELS = {tracking: 'Match replay', board: 'Tactical replay', analytics: 'Analytics', coaching: 'Coaching report'};
const PROTOTYPE_NOTE = 'Prototype for demonstration: the presentation was prepared by hand and some figures are illustrative.';
// mm:ss.cc and mm:ss, rounded to the hundredth first (59.997 s is 01:00.00, never 00:60.00)
const timestamp = (t) => { const c = Math.max(0, Math.round(t * 100)); return `${String(Math.floor(c / 6000)).padStart(2, '0')}:${((c % 6000) / 100).toFixed(2).padStart(5, '0')}`; };
const clock = (t) => timestamp(t).split('.')[0];
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
let toastTimer = 0;
function toast(text, ms = 4800) {
  const t = $('sdToast');
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}
// the data are scripts (window.PITCHIQ_STATIC[key]): a script tag loads them over http and from a folder (file://) alike
function loadScript(src) {
  return new Promise((resolve, reject) => {
    const s = document.createElement('script'), build = document.documentElement.dataset.build;
    s.src = build ? `${src}?v=${encodeURIComponent(build)}` : src;   // this build's file, not one cached from an older build
    s.onload = () => { s.remove(); resolve(); };
    s.onerror = () => { s.remove(); reject(new Error(`${src} could not be loaded`)); };
    document.head.append(s);
  });
}
async function data(key, src) {
  const store = window.PITCHIQ_STATIC || (window.PITCHIQ_STATIC = {});
  if (!(key in store)) await loadScript(src);
  if (!(key in store)) throw new Error(`${src} holds no data`);
  return store[key];
}
function fragment(html) {
  const t = document.createElement('template');
  t.innerHTML = String(html).trim();
  return t.content.firstElementChild;
}
// a snapshot's canvases carry their picture (data-snap): drawn back at the size they were taken (then `after`)
function hydrate(root, after) {
  for (const c of root.querySelectorAll('canvas[data-snap]')) {
    const src = c.getAttribute('data-snap');
    c.removeAttribute('data-snap');
    const img = new Image();
    img.onload = () => { c.width = img.naturalWidth; c.height = img.naturalHeight; c.getContext('2d').drawImage(img, 0, 0); if (after) after(c); };
    img.src = src;
  }
}
// a form control in a snapshot answers nothing: it goes back to the choice the snapshot was taken with
function revert(c) {
  if (c.tagName === 'SELECT') {
    const o = [...c.options].find((x) => x.defaultSelected) || c.options[0];
    if (o) c.value = o.value;
  } else if (c.type === 'checkbox' || c.type === 'radio') c.checked = c.defaultChecked;
  else c.value = c.defaultValue;
}

// ---------- the prototype's presentation (clip.meta.polish) ----------
function renameText(s, teams) {
  if (!teams || !s) return s;
  for (const k of ['A', 'B']) {
    const name = teams[k];
    if (!name) continue;
    s = s.replace(new RegExp(`Team ${k} \\((?:white|red|blue|black|dark|light)\\)`, 'g'), name).replace(new RegExp(`\\bTeam ${k}\\b`, 'g'), name);
    // a descriptive name ('Blue team') reads with its article inside a sentence: 'what the Blue team did best'
    if (/ team$/.test(name)) s = s.replace(new RegExp(`\\b(what|for|by|of|from|and|but|with|against|while|when|than|to|on|at|in|behind|past|before) ${name}`, 'g'), `$1 the ${name}`);
  }
  return s;
}
function tidyText(s) {
  if (!s) return s;
  return s.replace(/\b((?:[AB]-\d{1,3})|(?:GK-[AB]))\?/g, '$1')
          .replace(/ \(unconfirmed\)/g, '')
          .replace(/ ?\(estimate\)/g, '')
          .replace(/,? low confidence/gi, '')
          .replace(/ \(internal id [A-Z]-P\d+\)/g, '')
          .replace(/\bConfirmed by you\b/g, 'Confirmed by the coach');
}
function polishText(root, P) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    // a diagram's label of a person without a slot ('A-?', an internal '?s3t574') is left blank
    const v = /^\s*(?:[AB]-\?\S*|\?s\d+t\d+)\s*$/.test(n.nodeValue) ? '' : renameText(tidyText(n.nodeValue), P.teams);
    if (v !== n.nodeValue) n.nodeValue = v;
  }
  for (const e of root.querySelectorAll('[title],[aria-label]')) {
    for (const a of ['title', 'aria-label']) {
      const v = e.getAttribute(a);
      if (!v) continue;
      if (/^\s*(?:[AB]-\?\S*|\?s\d+t\d+)\s*$/.test(v)) { e.removeAttribute(a); continue; }   // a person without a slot
      const w = renameText(tidyText(v), P.teams);
      if (w !== v) e.setAttribute(a, w);
    }
  }
}
// hidden for good: the app's stylesheet gives some of these a display that the hidden attribute alone would not beat
const hideAll = (root, selector) => { for (const e of root.querySelectorAll(selector)) { e.hidden = true; e.style.setProperty('display', 'none', 'important'); } };
const removeAll = (root, selector) => { for (const e of root.querySelectorAll(selector)) e.remove(); };

// the possession figures shown (polish.possession: the prototype's, by hand) on the 2D row and the analytics dashboard
function possessionRow(root, P, colours) {
  const share = root.querySelector('#pzShare');
  if (!share) return;
  for (const s of [...share.children]) if (/^coverage\b/.test(s.textContent.trim()) || s.classList.contains('pz-tag')) s.remove();
  const p = P.possession;
  if (!p) return;
  const item = (colour, name, value) => {
    const s = el('span'), i = el('i');
    i.style.background = colour;
    s.append(i, document.createTextNode(`${name} `), el('b', null, `${value}%`));
    return s;
  };
  const name = (k) => (P.teams && P.teams[k]) || `Team ${k}`;
  share.replaceChildren(el('span', 'pz-k', 'Possession'), item(colours.A, name('A'), p.A), ...(p.contested > 0 ? [item('#5b6863', 'In contest', p.contested)] : []), item(colours.B, name('B'), p.B));
  share.title = PROTOTYPE_NOTE;
}
function possessionDash(root, P, colours) {
  const dash = root.querySelector('#psDash');
  const p = P.possession;
  if (!dash || !p) return;
  const name = (k) => (P.teams && P.teams[k]) || `Team ${k}`;
  const main = dash.querySelector('.ps-main');
  if (main) {
    const h = main.querySelector('.ps-head h3');
    if (h) h.textContent = 'Possession';
    const range = main.querySelector('.ps-range');
    if (range) range.textContent = 'This video';
    for (const k of ['A', 'B']) {
      const sideEl = main.querySelector(`.ps-side[data-team="${k}"]`);
      if (!sideEl) continue;
      const pct = sideEl.querySelector('.ps-pct'), nm = sideEl.querySelector('.ps-name span');
      if (pct) pct.textContent = `${p[k]}%`;
      if (nm) nm.textContent = name(k);
    }
    const bar = main.querySelector('.ps-bar');
    if (bar) {
      const seg = (flex, colour) => { const i = el('i'); i.style.flex = `${flex} 1 0px`; i.style.background = colour; return i; };
      bar.replaceChildren(seg(p.A, colours.A), seg(p.contested, '#5b6863'), seg(p.B, colours.B));
    }
    const sub = main.querySelector('.ps-sub');
    if (sub) {
      sub.textContent = p.contested > 0 ? `Share of the ball in play: ${name('A')} ${p.A}%, in contest ${p.contested}%, ${name('B')} ${p.B}%.`
                                        : `Share of the time a team controlled the ball in play: ${name('A')} ${p.A}%, ${name('B')} ${p.B}%.`;
      sub.title = PROTOTYPE_NOTE;
    }
  }
  // the measured breakdowns of the app (coverage, halves, timeline, tables) would contradict the figures shown
  hideAll(dash, '.ps-row, .ps-tl, .ps-break');
}

// ---------- the landing page ----------
let matches = [];
function card(m) {
  const a = el('a', 'sd-card');
  a.href = '#' + encodeURIComponent(m.id);
  const img = el('img');
  img.src = `data/${m.id}/poster.jpg`;
  img.alt = '';
  img.loading = 'lazy';
  const body = el('div', 'sd-body');
  const ul = el('ul');
  for (const d of m.details || []) ul.append(el('li', null, d));
  const length = Number.isFinite(m.length) && m.length > 0 ? clock(m.length) : '';   // as the match page shows it
  body.append(el('span', 'sd-kind', m.kind || ''), el('h2', null, m.title || m.id), el('p', null, m.subtitle || ''), ul,
              el('span', 'sd-open', length ? `Open the match \u00b7 ${length} video \u2192` : 'Open the match \u2192'));
  a.append(img, body);
  return a;
}
async function showLanding() {
  stopMatch();
  $('match').hidden = true;
  $('match').replaceChildren();
  $('landing').hidden = false;
  document.title = 'PitchIQ Prototype';
  if (!matches.length) matches = await data('matches', 'matches.js');
  if (!$('cards').children.length) $('cards').replaceChildren(...matches.map(card));
}

// ---------- the open match ----------
let current = null;
function stopMatch() {
  if (!current) return;
  cancelAnimationFrame(current.raf);
  for (const off of current.cleanup) off();
  if (current.video) { current.video.pause(); current.video.removeAttribute('src'); current.video.load(); }
  current = null;
  window.PITCHIQ_TEAM_NAMES = null;
}
async function openMatch(id) {
  stopMatch();
  $('landing').hidden = true;
  $('sdLoading').hidden = false;
  try {
    const [snaps, clip, an] = await Promise.all([data(`${id}/snaps`, `data/${id}/snaps.js`), data(`${id}/clip`, `data/${id}/clip.js`),
                                                 data(`${id}/analytics`, `data/${id}/analytics.js`)]);
    if (decodeURIComponent(location.hash.slice(1)) !== id) return;   // the visitor went elsewhere meanwhile
    build(id, snaps, clip, an);
  } catch (e) {
    console.error(e);
    toast('This match could not be opened (' + e.message + ').', 8000);
    location.hash = '';
  } finally {
    $('sdLoading').hidden = true;
  }
}

// clip.js (compact) -> the result the app's code reads: the frames, the 2D roster, the stabilized positions
function expand(clip) {
  const people = clip.people, start = clip.meta.start, n = clip.t.length;
  const pairs = (flat) => { const out = []; for (let i = 0; i + 1 < flat.length; i += 2) out.push([flat[i] / 1000, flat[i + 1] / 1000]); return out; };
  const outline = new Array(n).fill(undefined);
  for (const o of clip.pg) {
    outline[o[0]] = o.length < 4 ? null : {reliable: true, source: {m: 'model', c: 'calibration'}[o[1]] || 'other',
      level: {L: 'LOW', M: 'MEDIUM', H: 'HIGH'}[o[2]] || 'MEDIUM', polygon: pairs(o[3])};
  }
  let pitch = null;
  const frames = new Array(n);
  for (let i = 0; i < n; i++) {
    if (outline[i] !== undefined) pitch = outline[i];
    const rows = clip.p[i], ps = [];
    for (let k = 0; k + 5 < rows.length; k += 6) {
      const q = people[rows[k]];
      ps.push({id: q.id, display: q.display, team: q.team, role: q.role, box: [rows[k + 1] / 1000, rows[k + 2] / 1000, rows[k + 3] / 1000, rows[k + 4] / 1000],
               state: STATES[rows[k + 5]] || 'confirmed', identityConfidence: 1, pitchConfidence: 1});
    }
    const b = clip.b[i];
    frames[i] = {time: start + clip.t[i] / 1000, calibrated: clip.cal[i] === '1', view: clip.v[i] ? pairs(clip.v[i]) : null, outline: pitch, people: ps,
                 ball: b ? {state: b[0] === 1 ? 'TRACKED' : 'MISSING', center: [b[1] / 1000, b[2] / 1000], box: [b[1] / 1000, b[2] / 1000, b[3] / 1000, b[3] / 1000],
                            confidence: b[4] / 100, pitch: b[5] >= 0 ? [b[5] / 1000, b[6] / 1000] : null, pitchConfidence: b[7] / 100} : null};
  }
  // the stabilized positions as the app's block: per person every frame (runs expanded), the estimates' sigma
  const column = (runs) => {
    const x = new Array(n).fill(null), y = new Array(n).fill(null), kind = new Array(n).fill('U');
    for (const [i0, kinds, xs, ys] of runs) for (let j = 0; j < kinds.length; j++) { kind[i0 + j] = kinds[j]; x[i0 + j] = xs[j] / 1000; y[i0 + j] = ys[j] / 1000; }
    return {x, y, kind};
  };
  const ids = {}, anonymous = {};
  for (const [pid, c] of Object.entries(clip.stab.ids || {})) {
    const col = column(c.runs), sigma = new Array(n).fill(null);
    for (const [i, s] of c.sig || []) sigma[i] = [s, s];
    ids[pid] = {team: c.team, ...col, sigma};
  }
  for (const [key, c] of Object.entries(clip.stab.anonymous || {})) anonymous[key] = {team: c.team, ...column(c.runs)};
  const stabilized = Object.keys(ids).length ? {method: clip.stab.method, frameTimes: frames.map((f) => f.time), ids, anonymous} : null;
  return {frames, match: clip.match, stabilized, tactical: {goalEnds: clip.meta.goalEnds || {}}};
}

function build(id, snaps, clip, A) {
  const meta = clip.meta, P = meta.polish || {}, host = $('match');
  const start = meta.start, fps = meta.fps || 25;
  // the video's own time: the clip starts at 00:00 (the match times of the data are converted wherever they are shown);
  // it lasts to its last frame
  const clipEnd = meta.end;
  const end = Math.min(meta.end, start + clip.t[clip.t.length - 1] / 1000), span = end - start;
  const vt = (t) => Math.max(0, t - start);
  const vclock = (t) => clock(vt(t));
  // a match time in a text shown (89:16, 89:12.0, 88:55-98:40) as the video's time when it lies in the clip
  const clipTimes = (s) => typeof s !== 'string' ? s : s.replace(/\b(\d{1,3}):(\d{2})(?:\.(\d{1,2}))?\b/g, (all, m, sec, frac) => {
    const t = Number(m) * 60 + Number(sec) + (frac ? Number('0.' + frac) : 0);
    if (!(t >= start - 2 && t <= clipEnd + 2)) return all;
    const v = vt(t), base = clock(v);
    return frac ? `${base}.${String(Math.floor((v % 1) * 10 ** frac.length)).padStart(frac.length, '0')}` : base;
  });
  window.PITCHIQ_TEAM_NAMES = P.teams || null;
  const teamName = (k) => (P.teams && P.teams[k]) || `Team ${k}`;
  const polish = (root) => {
    polishText(root, P);
    hideAll(root, '#stageStatus, #tacticalStatus, #tacticalPositionsWrap, #mtf, .km-build, .km-prev, #anStatus');
    for (const id2 of ['debug', 'tacticalDebug']) { const c = root.querySelector('#' + id2); if (c && c.closest('label')) c.closest('label').style.setProperty('display', 'none', 'important'); }
    possessionRow(root, P, COLORS);
    possessionDash(root, P, COLORS);
    for (const o of root.querySelectorAll('#anPlayer option')) o.textContent = o.textContent.split(' \u00b7 ')[0];
    // the analytics insights: the measurement-quality rows and internal ids out, the estimate marks off
    removeAll(root, '#anInsights .who small');
    for (const kv of [...root.querySelectorAll('#anInsights .kv')]) {
      const label = (kv.querySelector('span') || {}).textContent || '', b = kv.querySelector('b');
      if (/^(Observed coverage|Samples excluded|Identity|Position samples|Players shown|Reliable time|Snapshot)/.test(label)) { kv.remove(); continue; }
      if (b) { b.classList.remove('low'); b.textContent = b.textContent.replace(/ \(est\.\)/g, ''); }
    }
  };

  // ---------- the page: the banner, the app's header and workspace ----------
  const videoLength = clock(span);
  const banner = el('div', 'sd-banner');
  const back = el('a', null, 'Choose another match');
  back.href = '#';
  banner.append(el('span', 'sd-tag', 'Prototype'), el('b', null, `${meta.kind}: ${meta.title}`),
                el('span', null, `A finished analysis, view-only: ${videoLength} of the match with its tracking, analytics and key moments.`), back);
  banner.title = PROTOTYPE_NOTE;
  const header = fragment(snaps.header), main = fragment(snaps.main);
  host.replaceChildren(banner, header, main);
  host.hidden = false;
  document.title = `${meta.title} \u00b7 PitchIQ Prototype`;
  for (const a of header.querySelectorAll('a.brand')) a.setAttribute('href', '#');
  const hm = header.querySelector('#headerMatch');
  if (hm) hm.textContent = hm.textContent.replace(/\.mp4$/i, '');
  // the hero's line: this video and the analysis of the whole match
  const status = main.querySelector('#statusWrap');
  if (status) {
    status.classList.remove('busy', 'error', 'off');
    const done = el('span', null, 'Analysis complete');
    done.id = 'heroStatus';
    const length = el('span', null, 'Video ');
    length.append(el('b', null, videoLength));
    status.replaceChildren(el('span', 'dot'), done, el('span', 'sep', '\u00b7'), length,
                           el('span', 'sep', '\u00b7'), el('b', null, `${meta.width} \u00d7 ${meta.height}`), el('span', 'sep', '\u00b7'),
                           el('b', null, `${Math.round(fps * 100) / 100} fps`));
  }
  const fresh = (id2, html) => { const old = $(id2); if (!old || !html) return null; const f = fragment(html); old.replaceWith(f); return f; };
  fresh('possession', snaps.possession);
  // the ball possession dashboard of the snapshot (its figures are the prototype's) inside the live analytics panel
  if (snaps.an_possession) {
    const dash = fragment(snaps.an_possession).querySelector('#psDash');
    const old = main.querySelector('#psDash');
    if (dash && old) { old.replaceWith(dash); dash.hidden = true; }
  }
  hydrate(main);
  polish(header);
  polish(main);

  const cleanup = [];
  const on = (target, type, fn, opts) => { target.addEventListener(type, fn, opts); cleanup.push(() => target.removeEventListener(type, fn, opts)); };
  const video = $('video');
  video.removeAttribute('src');
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.src = `data/${id}/clip.mp4`;
  const self = current = {id, video, raf: 0, cleanup};

  const result = expand(clip), frames = result.frames;
  const clipLength = () => (Number.isFinite(video.duration) && video.duration > 0 ? video.duration : span);
  const now = () => start + (video.currentTime || 0);
  const labels = new Map(Object.entries(clip.labels || {}).filter(([, v]) => v));
  for (const q of clip.people) if (q.id && q.display) labels.set(q.id, q.display);
  // a person a moment names who has no slot is drawn without a label (the painter would print the internal id)
  const unnamed = (id2) => { if (typeof id2 === 'string' && id2 && !labels.has(id2)) labels.set(id2, '\u200b'); };
  for (const m of [...(clip.moments || []), ...(clip.goals || []).flatMap((g) => g.moments || [])]) {
    for (const spec of [m.overlay, m.diagram]) for (const e of (spec && spec.elements) || []) { unnamed(e.id); unnamed(e.a); unnamed(e.b); }
    const f = m.follow || {};
    for (const x of [...(f.focus || []), ...(f.support || [])]) unnamed(x.id);
    for (const r of f.relations || []) { unnamed(r.a); unnamed(r.b); }
  }

  // ---------- the stage: its height, the four views on a loop (as the app's views) ----------
  function fitStage() {
    const root = document.documentElement, wrap = $('stageWrap'), transport = $('transport');
    if (!wrap || !transport) return;
    const full = document.fullscreenElement === wrap || wrap.classList.contains('full');
    const chipEl = $('coachChip'), cb = chipEl && !chipEl.hidden && chipEl.classList.contains('flow') && !full ? chipEl.offsetHeight + 10 : 0;
    let h;
    if (full) h = innerHeight - transport.offsetHeight - 8;
    else {
      const top = wrap.getBoundingClientRect().top + scrollY;
      const below = transport.offsetHeight + cb + [...document.querySelectorAll('.controls:not([hidden])')].reduce((a, c) => a + (c.offsetHeight > 0 ? c.offsetHeight + 14 : 0), 0) + 72 + (innerHeight >= 860 ? 64 : 0);
      h = innerHeight - top - below;
    }
    h = Math.max(260, Math.min(h, innerHeight - 60));
    root.style.setProperty('--stage-h', Math.round(h) + 'px');
  }
  const views = (() => {
    const order = ['tracking', 'board', 'analytics', 'coaching'], carousel = $('carousel');
    const panels = new Map(order.map((v) => [v, document.querySelector(`.view[data-view="${v}"]`)]));
    const tabs = [...document.querySelectorAll('.seg [role=tab]')], reduced = matchMedia('(prefers-reduced-motion: reduce)');
    let active = 'tracking', animating = null, queued = null;
    const controls = () => { for (const c of document.querySelectorAll('[data-for]')) c.hidden = !c.dataset.for.split(' ').includes(active) || c.classList.contains('cm'); fitStage(); };
    const mark = () => {
      tabs.forEach((t) => t.setAttribute('aria-selected', String(t.dataset.view === active)));
      controls();
      const wrap = $('stageWrap');
      if (wrap) for (const v of order) wrap.classList.toggle(v + '-view', v === active);
      const tab = tabs.find((t) => t.dataset.view === active), ind = $('segInd');
      if (tab && ind) { ind.style.width = tab.offsetWidth + 'px'; ind.style.transform = `translateX(${tab.offsetLeft}px)`; }
      if ($('stageLabel')) $('stageLabel').textContent = VIEW_LABELS[active] || '';
    };
    function finish() {
      if (!animating) return;
      const {out, inn} = animating;
      carousel.classList.remove('animating');
      out.classList.remove('is-active', 'is-leaving', 'to-left', 'to-right');
      inn.classList.remove('from-left', 'from-right');
      inn.classList.add('is-active');
      carousel.style.height = '';
      animating = null;
      fitStage();
      if (queued) { const q = queued; queued = null; show(q); }
    }
    function show(name, direction) {
      if (!panels.has(name) || name === active) return;
      if (animating) { queued = name; return; }
      const out = panels.get(active), inn = panels.get(name), n = order.length;
      const ahead = (order.indexOf(name) - order.indexOf(active) + n) % n, forward = direction ? direction > 0 : ahead <= n / 2;
      active = name;
      mark();
      if (reduced.matches) { out.classList.remove('is-active'); inn.classList.add('is-active'); return; }
      carousel.style.height = out.offsetHeight + 'px';
      inn.classList.add(forward ? 'from-right' : 'from-left');
      const h1 = inn.offsetHeight;
      animating = {out, inn};
      carousel.classList.add('animating');
      getComputedStyle(inn).transform; getComputedStyle(out).transform;
      out.classList.remove('is-active');
      out.classList.add('is-leaving', forward ? 'to-left' : 'to-right');
      inn.classList.remove('from-right', 'from-left');
      inn.classList.add('is-active');
      carousel.style.height = h1 + 'px';
      let done = false;
      const ended = (e) => { if (done || (e && e.target !== inn)) return; done = true; inn.removeEventListener('transitionend', ended); finish(); };
      inn.addEventListener('transitionend', ended);
      setTimeout(ended, (parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--view-ms')) || 420) + 120);
    }
    for (const [v, p] of panels) if (p) p.classList.toggle('is-active', v === active);
    tabs.forEach((t) => t.addEventListener('click', () => show(t.dataset.view)));
    if ($('viewPrev')) $('viewPrev').addEventListener('click', () => show(order[(order.indexOf(active) + order.length - 1) % order.length], -1));
    if ($('viewNext')) $('viewNext').addEventListener('click', () => show(order[(order.indexOf(active) + 1) % order.length], 1));
    mark();
    return {show, mark, get active() { return active; }};
  })();
  on(window, 'resize', () => { chipPlace(); fitStage(); views.mark(); });

  // ---------- Tracking: the run's frames drawn over the clip as the app draws them ----------
  const canvas = $('overlay'), ctx = canvas.getContext('2d');
  canvas.width = meta.width || 1920;
  canvas.height = meta.height || 1080;
  const coachCanvas = $('coachOverlay'), cctx = coachCanvas.getContext('2d');
  coachCanvas.width = canvas.width;
  coachCanvas.height = canvas.height;
  const px = (box) => box.map((v, i) => v * (i % 2 ? canvas.height : canvas.width));
  function tag(x, y, colour, lines, size = 14) {
    if (!lines.length) return;
    ctx.font = `${size}px system-ui`;
    const step = size + 2, width = Math.max(...lines.map((l) => ctx.measureText(l).width)), height = lines.length * step + 6;
    const top = Math.max(0, y - height - 2), left = Math.max(0, Math.min(x, canvas.width - width - 10));
    ctx.fillStyle = '#07131bdd';
    ctx.fillRect(left, top, width + 10, height);
    ctx.fillStyle = colour;
    lines.forEach((l, i) => ctx.fillText(l, left + 5, top + step + i * step));
  }
  function rectangle(box, colour, lines, dash = []) {
    const [x, y, w, h] = px(box);
    ctx.strokeStyle = colour; ctx.lineWidth = 2; ctx.setLineDash(dash); ctx.strokeRect(x, y, w, h); ctx.setLineDash([]);
    tag(x, y, colour, lines);
  }
  function polygon(points, colour, fill = true, dash = []) {
    if (!points || points.length < 2) return;
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x * canvas.width, y * canvas.height) : ctx.moveTo(x * canvas.width, y * canvas.height));
    ctx.closePath();
    ctx.strokeStyle = colour; ctx.lineWidth = 3; ctx.setLineDash(dash); ctx.stroke(); ctx.setLineDash([]);
    if (fill) { ctx.fillStyle = colour + '18'; ctx.fill(); }
  }
  function colourOf(p) {
    if (p.state === 'candidate') return COLORS.CANDIDATE;
    if (p.state === 'unknown') return COLORS.UNCERTAIN;
    if (p.role === 'GOALKEEPER') return COLORS.GK;
    return COLORS[p.team] || COLORS.UNCERTAIN;
  }
  function drawBall(f) {
    const b = f.ball;
    if (!b) return;
    const W = canvas.width, H = canvas.height, [x, y] = b.center, r = Math.max(8, b.box[2] * W * .8), hidden = b.state === 'MISSING';
    ctx.beginPath(); ctx.arc(x * W, y * H, r, 0, Math.PI * 2);
    ctx.strokeStyle = COLORS.BALL; ctx.lineWidth = hidden ? 2 : 3; ctx.setLineDash(hidden ? [5, 5] : []); ctx.stroke(); ctx.setLineDash([]);
  }
  function frameIndex(t) {
    let lo = 0, hi = frames.length - 1;
    while (lo < hi) { const mid = Math.ceil((lo + hi) / 2); if (frames[mid].time <= t) lo = mid; else hi = mid - 1; }
    return Math.abs(frames[lo].time - t) <= 1.6 / fps ? lo : -1;
  }
  let drawnAt = null;
  function renderOverlay(t, i) {
    const key = `${t.toFixed(4)}|${$('boxes').checked}|${$('boundary').checked}`;
    if (key === drawnAt) return;
    drawnAt = key;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (i < 0) return;
    const f = frames[i], pitch = f.outline;
    if ($('boundary').checked && pitch && pitch.reliable) {
      const low = pitch.level === 'LOW', modelled = pitch.source === 'calibration' || pitch.source === 'model';
      polygon(pitch.polygon, low ? COLORS.REJECTED : modelled ? COLORS.CALIBRATED : COLORS.PITCH, true, low ? [8, 6] : pitch.source === 'model' ? [14, 6] : []);
    }
    if ($('boxes').checked) {
      for (const p of f.people) {
        if (p.state === 'unknown') continue;
        const dash = p.state === 'candidate' ? [6, 5] : !p.id ? [2, 4] : [];
        rectangle(p.box, colourOf(p), p.state === 'candidate' || !p.display ? [] : [p.display], dash);
      }
      drawBall(f);
    }
  }

  // ---------- 2D match: the app's tactical.js on the same frames ----------
  const tactical = Tactical.create({canvas: $('tactical'), notice: $('tacticalNotice'), status: $('tacticalStatus'),
    controls: {colourA: $('teamAColour'), colourB: $('teamBColour'), labels: $('tacticalLabels'), lineup: $('tacticalLineup'),
               footprint: $('tacticalFootprint')}});
  tactical.load(result, {video: {fps}});
  tactical.setGoalEnds(() => result.tactical.goalEnds);
  const colours = () => ({A: tactical.colours.A, B: tactical.colours.B});

  // the live possession line under the board, its playhead and the strip of the clip (possession.js's rules, on the
  // record's runs around the clip)
  const pz = clip.possession, live = $('pzLive'), liveText = live && live.querySelector('span'), liveDot = live && live.querySelector('i');
  const pzNow = $('pzNow'), pzStep = 1 / ((pz && pz.fps) || fps);
  const side = (v) => v === 'A' || v === 'B' ? v : null;
  const pzColour = (key) => key === 'A' || key === 'B' ? tactical.colours[key] : key === 'dead' ? '#050807' : key === 'neutral' ? '#8d99a6' : '#4a5650';
  function runAt(t) {
    const runs = pz.runs, n = runs.length;
    if (!n || t < runs[0].t0 - pzStep * .5) return null;
    let lo = 0, hi = n - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (runs[mid].t0 - pzStep * .5 <= t) lo = mid; else hi = mid - 1; }
    return t <= runs[lo].t1 + 1.5 * pzStep ? runs[lo] : null;
  }
  const changeAt = (t) => { let found = null; for (const c of pz.changes) if (c.at - pzStep * .1 <= t) found = c; return found && t < found.at + pzStep ? found : null; };
  const spellAt = (t) => { let found = null; for (const s of pz.spells) if (s.t0 - pzStep * .5 <= t) found = s; return found && t <= found.t1 + 1.5 * pzStep ? found : null; };
  function pzLine(t) {
    const run = runAt(t), won = run && run.state === 'dead' ? null : changeAt(t);
    if (won) {
      const to = side(won.toTeam);
      return {text: (to ? `${teamName(to)} won the ball` : 'Possession changed') + (won.wonBy ? ` \u00b7 ${won.wonBy} won it` : ''), key: to || 'neutral'};
    }
    if (!run) return {text: 'Possession unknown', key: 'unknown'};
    const s = side(run.team), held = s ? `${teamName(s)} in possession` : null;
    switch (run.state) {
      case 'control': return {text: held ? held + (run.carrier ? ` \u00b7 ${run.carrier} on the ball` : '') : run.carrier ? `${run.carrier} on the ball` : 'Ball under control', key: s || 'neutral'};
      case 'flight': return {text: held ? held + ' \u00b7 ball in flight' : 'Ball in flight', key: s || 'neutral'};
      case 'loose': return {text: held ? held + ' \u00b7 loose ball' : 'Loose ball', key: s || 'neutral'};
      case 'contested': return {text: held ? held + ' \u00b7 contested ball' : 'Contested ball', key: s || 'neutral'};
      case 'dead': { const spell = spellAt(t), restart = spell ? side(spell.restartTeam) : null; return {text: 'Ball out of play' + (restart ? ` \u00b7 ${teamName(restart)} to restart` : ''), key: 'dead'}; }
      default: return {text: 'Possession unknown', key: 'unknown'};
    }
  }
  let pzShown = null;
  function tickPossession(t) {
    if (!pz) return;
    const line = pzLine(t), key = line.text + '|' + line.key;
    if (key !== pzShown && liveText) {
      pzShown = key;
      liveText.textContent = line.text;
      live.title = line.text;
      if (liveDot) liveDot.style.background = pzColour(line.key);
    }
    if (pzNow) { pzNow.hidden = false; pzNow.style.left = clamp(100 * (t - start) / span, 0, 100).toFixed(2) + '%'; }
  }
  function drawStrip() {
    const c = $('pzStrip');
    if (!c || !pz) return;
    const w = c.width = Math.max(300, Math.round((c.clientWidth || 718) * Math.min(2, devicePixelRatio || 1))), h = c.height = 16;
    const g = c.getContext('2d'), x = (t) => (clamp(t, start, end) - start) / span * w;
    g.fillStyle = '#4a5650';
    g.fillRect(0, 0, w, h);
    for (const r of pz.runs) {
      if (r.t1 < start || r.t0 > end) continue;
      const s = side(r.team);
      g.globalAlpha = 1;
      g.fillStyle = r.state === 'dead' ? '#050807' : !s ? '#4a5650' : tactical.colours[s];
      if (s && r.state !== 'control' && r.state !== 'dead') g.globalAlpha = .58;
      g.fillRect(x(r.t0), 0, Math.max(1, x(r.t1) - x(r.t0)), h);
    }
    g.globalAlpha = 1;
  }
  function clipStripMarks() {
    const marks = $('pzMarks');
    if (marks && pz) {
      const [s0, s1] = pz.span;
      for (const b of [...marks.querySelectorAll('.pz-mark')]) {
        const t = s0 + parseFloat(b.style.left) / 100 * (s1 - s0);
        if (!(t >= start && t <= end)) { b.remove(); continue; }
        b.style.left = ((t - start) / span * 100).toFixed(3) + '%';
      }
    }
    if ($('pzAxis0')) $('pzAxis0').textContent = timestamp(0);
    const foot = $('pzFoot'), last = foot && foot.lastElementChild;
    if (last && last.id !== 'pzLegend' && last.id !== 'pzAxis0') last.textContent = timestamp(span);
    const msg = document.querySelector('#possession .pz-msg');
    if (msg) msg.hidden = true;
  }
  clipStripMarks();
  drawStrip();
  on(window, 'resize', drawStrip);

  // ---------- the time control spans the clip, on the video's own time (00:00 to its length) ----------
  const timeline = $('timeline'), playBtn = $('play');
  timeline.min = '0';
  timeline.max = String(span);
  timeline.step = '0.001';
  const mt = $('mt'), D = meta.duration || end;
  if (mt) {
    // everything the match timeline places in % of the whole match (state runs, goal marks and scores, halftime band,
    // lines and handles): placed again in % of the clip, or left out when outside it
    for (const e of [...mt.querySelectorAll('[style]')]) {
      const left = e.style.left;
      if (!left || !left.endsWith('%')) continue;
      const a = parseFloat(left) / 100 * D, width = e.style.width && e.style.width.endsWith('%') ? parseFloat(e.style.width) / 100 * D : null;
      if (width === null) {
        const t = e.dataset && Number.isFinite(Number(e.dataset.t)) ? Number(e.dataset.t) : a;
        if (!(t >= start && t <= end)) { e.remove(); continue; }
        e.style.left = ((t - start) / span * 100).toFixed(3) + '%';
      } else {
        const lo = Math.max(a, start), hi = Math.min(a + width, end);
        if (!(hi > lo)) { e.remove(); continue; }
        e.style.left = ((lo - start) / span * 100).toFixed(3) + '%';
        e.style.width = ((hi - lo) / span * 100).toFixed(3) + '%';
      }
    }
  }
  const sync = () => { playBtn.classList.toggle('is-playing', !video.paused); playBtn.setAttribute('aria-label', video.paused ? 'Play' : 'Pause'); };
  on(video, 'play', sync);
  on(video, 'pause', sync);
  on(video, 'ended', sync);
  const playFrom = () => {
    if (video.ended || video.currentTime >= clipLength() - .05) video.currentTime = 0;
    video.play().catch(() => toast('The video could not play here. Try another browser.'));
  };
  const toggle = () => {
    if (moment && video.paused && (moment.phase === 'key' || moment.phase === 'end')) { if (moment.phase === 'key') momentContinue(); else { clearMoment(); playFrom(); } return; }
    if (video.paused) playFrom(); else video.pause();
  };
  const step = (n) => { video.pause(); video.currentTime = clamp(video.currentTime + n / fps, 0, clipLength()); };
  function seekMatch(t) {
    video.currentTime = clamp(t - start, 0, clipLength());
  }
  playBtn.onclick = toggle;
  $('back').onclick = () => step(-1);
  $('next').onclick = () => step(1);
  timeline.addEventListener('input', () => { clearMoment(); video.currentTime = clamp(Number(timeline.value), 0, clipLength()); });
  if ($('speed')) $('speed').onchange = () => { video.playbackRate = Number($('speed').value) || 1; };
  const fullBtn = $('fullscreen');
  if (fullBtn) {
    fullBtn.onclick = () => {
      const wrap = $('stageWrap');
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else if (wrap.requestFullscreen) wrap.requestFullscreen().catch(() => {});
    };
    on(document, 'fullscreenchange', () => {
      const full = !!document.fullscreenElement;
      const a = fullBtn.querySelector('.ic-full'), b = fullBtn.querySelector('.ic-exit');
      if (a) a.style.display = full ? 'none' : '';
      if (b) b.style.display = full ? '' : 'none';
      chipPlace();   // the moment's chip: over the picture in fullscreen, above it again after
      fitStage();
    });
  }
  const transport = $('transport');
  on(transport, 'click', (e) => {
    const ev = e.target.closest('.mt-ev');
    if (ev && Number.isFinite(Number(ev.dataset.t))) { e.preventDefault(); clearMoment(); seekMatch(Number(ev.dataset.t) - 3); playFrom(); }
  });
  on(document, 'keydown', (e) => {
    if (e.target.closest('input, select, textarea') || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === 'Escape' && moment) { clearMoment(); return; }
    if (views.active === 'coaching' || views.active === 'analytics') return;
    if (e.key === ' ') { e.preventDefault(); toggle(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
    else if (e.key === 'f' && fullBtn) fullBtn.click();
  });

  // ---------- the moment player (the app's: lead-up, key frame with its annotation, follow-up) ----------
  const kept = clip.moments || [];
  let moment = null;      // {m, list, phase: 'leadup' | 'key' | 'followup' | 'end', settling}
  const inClip = (t) => t >= start - .5 && t <= end + .5;
  const notInClip = (t) => toast(`That moment lies outside this video (${clock(t)} of the match). In the full app it opens on the match video with its annotation.`, 6500);
  // ANALYZE GOAL (coaching.js GoalReplay, as the prototype plays it): the goal's build-up from 15 or 20 s before, a
  // pause on each key moment of its review with the annotation and the explanation, the goal's summary at the end
  const goalSeqs = new Map((clip.goals || []).map((g) => [g.id, {g, items: (g.moments || []).map((m) => {
    const aw = m.window || {};
    return {id: m.id, time: m.t, seek: Number.isFinite(m.seek) ? m.seek : m.t, title: m.title, badge: m.category || 'Key moment',
            category: m.tone === 'good' ? 'positive' : 'improvement', finding: m.what,
            why: [m.why, m.better].filter(Boolean).join(' '), pointer: m.pointer, other: m.other,
            window: {t0: Number.isFinite(aw.t0) ? aw.t0 : m.t - 2, t1: Number.isFinite(aw.t1) ? aw.t1 : m.t + 1, key: m.t},
            overlay: m.overlay, diagram: m.diagram, follow: m.follow, tier: m.tier};
  })}]));
  const chipLabel = () => { const c = $('coachChip'); return c && [...c.querySelectorAll('span, b, strong, div')].find((e) => !e.children.length && /^(KEY MOMENT|ANALYZE GOAL)$/i.test(e.textContent.trim())); };
  function chip() {
    const c = $('coachChip');
    if (!c) return;
    if (!moment) { c.hidden = true; c.classList.remove('moment', 'flow', 'k-positive'); const l = chipLabel(); if (l) l.textContent = 'Key moment'; fitStage(); return; }
    const m = moment.m, k = moment.list.indexOf(m.id), set = (id2, v) => { const e = $(id2); if (e && e.textContent !== v) e.textContent = v; };
    const txt = (s) => clipTimes(renameText(tidyText(s || ''), P.teams));
    const sq = moment.seq, atEnd = sq && moment.phase === 'end';
    c.classList.add('moment');
    c.classList.toggle('k-positive', atEnd || m.category === 'positive');
    const label = chipLabel();
    if (label) label.textContent = sq ? 'Analyze goal' : 'Key moment';
    if (sq) {
      set('coachChipText', atEnd ? `Goal \u00b7 ${teamName(sq.g.team)}` : txt(m.title));
      set('coachChipBadge', atEnd ? 'Goal' : m.badge);
      set('coachChipWhen', atEnd ? vclock(sq.g.goal || sq.g.t) : [vclock(m.time), `key moment ${k + 1} of ${moment.list.length}`].join(' \u00b7 '));
      set('coachChipPhase', {leadup: `Build-up from ${timestamp(vt(sq.from))}`, key: 'Paused on the key moment', followup: 'Playing on', end: 'End of the goal analysis'}[moment.phase] || '');
      set('coachChipFinding', atEnd ? txt(sq.g.developed) : txt(m.finding));
    } else {
      set('coachChipText', txt(m.title));
      set('coachChipBadge', m.category === 'positive' ? 'Positive' : 'Review');
      set('coachChipWhen', [vclock(m.time), moment.list.length > 1 ? `${k + 1} of ${moment.list.length}` : ''].filter(Boolean).join(' \u00b7 '));
      set('coachChipPhase', {leadup: `Lead-up from ${timestamp(vt(m.window.t0))}`, key: 'Paused on the key moment', followup: 'Follow-up', end: 'End of the moment'}[moment.phase] || '');
      set('coachChipFinding', txt(m.finding));
    }
    set('coachChipNote', '');
    const more = atEnd ? '' : [m.what !== m.finding ? m.what : null, m.why, m.pointer && `Pointer: ${m.pointer}`, m.other].filter(Boolean).map(txt).join(' ');
    $('coachChipMoment').hidden = false;
    const why = $('coachChipWhy'), box = $('coachChipMore');
    if (why) why.hidden = !more;
    const forKey = atEnd ? `${m.id}:end` : m.id;   // the box is about this moment (or the goal's end): a new one starts closed
    if (box && box.dataset.for !== forKey) { box.textContent = more; box.hidden = true; box.dataset.for = forKey; if (why) why.setAttribute('aria-expanded', 'false'); }
    $('coachChipPrev').disabled = k <= 0 && !atEnd;
    $('coachChipNext').disabled = sq ? atEnd : (k < 0 || k >= moment.list.length - 1);
    $('coachChipContinue').disabled = moment.phase === 'end' || ((moment.phase === 'followup' || moment.phase === 'leadup') && !video.paused);
    $('coachChipView').textContent = views.active === 'board' ? 'Video' : '2D';
    c.hidden = false;
    chipPlace();
    fitStage();
  }
  // Where the chip sits (the app's coachChipPlace): above the video in the page; in fullscreen over the picture, in the
  // corner away from the moment's player, and at the bottom when that player is in the top half
  function focusPoint() {
    if (!moment) return null;
    const f = moment.m.follow || {}, ids = [...(f.focus || [])].map((x) => x.id).filter(Boolean);
    const i = frameIndex(now());
    if (!ids.length || i < 0) return null;
    const p = frames[i].people.find((q) => q.id && ids.includes(q.id));
    return p ? [p.box[0] + p.box[2] / 2, p.box[1] + p.box[3] / 2] : null;
  }
  function chipPlace() {
    const c = $('coachChip'), wrap = $('stageWrap');
    if (!c || !wrap) return;
    const full = document.fullscreenElement === wrap || wrap.classList.contains('full'), flow = !!moment && !full;
    c.classList.toggle('flow', flow);
    c.style.top = '';
    if (flow || !moment) { c.classList.remove('at-right'); return; }
    const pt = focusPoint();
    c.classList.toggle('at-right', !!pt && pt[0] < .5);
    if (!pt || pt[1] >= .5) return;
    const media = views.active === 'board' ? document.querySelector('#viewBoard .board.media') : $('screen');
    if (!media) return;
    const m = media.getBoundingClientRect(), w = wrap.getBoundingClientRect(), gap = innerWidth <= 720 ? 16 : 22;
    const top = m.bottom - w.top - c.offsetHeight - gap;
    if (top > gap) c.style.top = Math.round(top) + 'px';
  }
  function watchMoment(id2, list) {
    const m = kept.find((x) => x.id === id2);
    if (!m) return false;
    if (!inClip(m.time)) { notInClip(m.time); return true; }
    moment = {m, list: list && list.includes(id2) ? list : [id2], phase: 'leadup', settling: true};
    if (views.active !== 'board') views.show('tracking');
    video.pause();
    seekMatch(m.window.t0);
    video.play().catch(() => {});
    chip();
    const stage = $('stageWrap');
    if (stage && stage.getBoundingClientRect().top < 0) stage.scrollIntoView({block: 'start', behavior: 'smooth'});
    return true;
  }
  function startGoalReplay(goalId, seconds) {
    const s = goalSeqs.get(goalId);
    if (!s) return false;
    const g = s.g, goalT = Number.isFinite(g.goal) ? g.goal : g.end;
    if (!inClip(goalT)) { notInClip(goalT); return true; }
    const from = Math.max(Number.isFinite(g.windowStart) ? g.windowStart : g.start, start, goalT - seconds);
    const items = s.items.filter((m) => m.time >= from - .5 / fps);   // a moment before a 15 s replay's start is skipped
    if (!items.length) { replayFrom(from, `The goal at ${vclock(goalT)}, from ${seconds} s before it.`); return true; }
    moment = {m: items[0], list: items.map((x) => x.id), phase: 'leadup', settling: true, seq: {g, items, k: 0, from, to: Math.min(g.end, end)}};
    views.show('tracking');
    video.pause();
    seekMatch(from);
    video.play().catch(() => {});
    chip();
    const stage = $('stageWrap');
    if (stage && stage.getBoundingClientRect().top < 0) stage.scrollIntoView({block: 'start', behavior: 'smooth'});
    return true;
  }
  // a goal replay's step to key moment k (paused on its key frame, as Previous / Next do)
  function goalStep(k) {
    const sq = moment && moment.seq;
    if (!sq || k < 0 || k >= sq.items.length) return;
    sq.k = k;
    moment.m = sq.items[k];
    moment.phase = 'key';
    moment.settling = true;
    video.pause();
    seekMatch(moment.m.seek);
    tactical.invalidate();
    chip();
  }
  function momentContinue() {
    if (!moment || moment.phase === 'end') return;
    moment.phase = 'followup';
    video.play().catch(() => {});
    chip();
  }
  function momentReplay() {
    if (!moment) return;
    const sq = moment.seq, wasEnd = moment.phase === 'end';
    moment.phase = 'leadup';
    moment.settling = true;
    video.pause();
    if (sq && !wasEnd) seekMatch(Math.max(sq.from, moment.m.time - 2));   // this key moment again, from 2 s before
    else if (sq) { sq.k = 0; moment.m = sq.items[0]; seekMatch(sq.from); }  // the whole goal again
    else seekMatch(moment.m.window.t0);
    video.play().catch(() => {});
    chip();
  }
  function clearMoment() {
    if (!moment) return;
    moment = null;
    cctx.clearRect(0, 0, coachCanvas.width, coachCanvas.height);
    tactical.invalidate();
    chip();
  }
  on(video, 'seeked', () => { if (moment) moment.settling = false; });
  function momentTick(t) {
    if (!moment || moment.settling) return;
    const w = moment.m.window, half = .5 / fps, sq = moment.seq;
    if (sq) {   // ANALYZE GOAL: the next key moment (the current one in the build-up, the following one after it)
      if (!video.paused && (moment.phase === 'leadup' || moment.phase === 'followup')) {
        const k = moment.phase === 'leadup' ? sq.k : sq.k + 1, next = sq.items[k];
        if (next && t >= next.window.key - half) { goalStep(k); return; }
        if (!next && t >= sq.to - half) { video.pause(); moment.phase = 'end'; chip(); return; }
      }
      if (t < sq.from - 1.5 || t > sq.to + 1.5) clearMoment();
      return;
    }
    if (moment.phase === 'leadup' && !video.paused && t >= w.key - half) {
      video.pause();
      seekMatch(moment.m.seek);
      moment.phase = 'key';
      tactical.invalidate();
      chip();
    } else if (moment.phase === 'followup' && !video.paused && t >= w.t1 - half) {
      video.pause();
      moment.phase = 'end';
      chip();
    } else if (t < w.t0 - 1 || t > w.t1 + 1) clearMoment();
  }
  let markAt = null;
  function drawMoment(t, i) {
    const key = moment ? `${moment.m.id}|${moment.phase}|${t.toFixed(3)}|${video.paused}` : '';
    if (key === markAt) return;
    markAt = key;
    cctx.clearRect(0, 0, coachCanvas.width, coachCanvas.height);
    if (!moment || typeof Coaching === 'undefined') return;
    const m = moment.m, w = m.window;
    if (t < w.t0 - .1 || t > w.t1 + .1) return;
    try {
      if (moment.phase === 'key' && video.paused && m.overlay) Coaching.drawVideo(cctx, m.overlay, coachCanvas.width, coachCanvas.height, colours(), labels);
      else if (m.follow && i >= 0) {
        const people = new Map(frames[i].people.filter((p) => p.id).map((p) => [p.id, p.box]));
        Coaching.drawFollow(cctx, m.follow, {mode: 'video', people, width: coachCanvas.width, height: coachCanvas.height, tier: m.tier, colours: colours(), labels});
      }
    } catch (e) { console.error('moment drawing:', e); }
  }
  tactical.overlays.push((c, g, state) => {
    if (!moment || typeof Coaching === 'undefined') return;
    const m = moment.m, w = m.window;
    try {
      if (moment.phase === 'key' && m.diagram) Coaching.drawBoard(c, g, m.diagram, tactical.colours, state, labels);
      else if (m.follow && state.time >= w.t0 - .05 && state.time <= w.t1 + .05) Coaching.drawFollow(c, m.follow, {mode: 'board', g, state, colours: tactical.colours, labels});
    } catch (e) { console.error('moment board:', e); }
  });
  if ($('coachChipReplay')) $('coachChipReplay').onclick = momentReplay;
  if ($('coachChipContinue')) $('coachChipContinue').onclick = momentContinue;
  if ($('coachChipClose')) $('coachChipClose').onclick = clearMoment;
  if ($('coachChipBack')) $('coachChipBack').onclick = () => { const id2 = moment && moment.m.id; video.pause(); views.show('coaching'); if (id2) reveal(id2); };
  if ($('coachChipView')) $('coachChipView').onclick = () => { views.show(views.active === 'board' ? 'tracking' : 'board'); setTimeout(chip, 50); };
  if ($('coachChipPrev')) $('coachChipPrev').onclick = () => {
    if (!moment) return;
    const k = moment.list.indexOf(moment.m.id);
    if (moment.seq) { goalStep(moment.phase === 'end' ? k : k - 1); return; }
    if (k > 0) watchMoment(moment.list[k - 1], moment.list);
  };
  if ($('coachChipNext')) $('coachChipNext').onclick = () => {
    if (!moment) return;
    const k = moment.list.indexOf(moment.m.id);
    if (moment.seq) {   // the next key moment; after the last, the play on to the goal
      if (k + 1 < moment.seq.items.length) goalStep(k + 1); else momentContinue();
      return;
    }
    if (k >= 0 && k < moment.list.length - 1) watchMoment(moment.list[k + 1], moment.list);
  };
  if ($('coachChipWhy')) $('coachChipWhy').onclick = () => { const box = $('coachChipMore'), why = $('coachChipWhy'); if (!box || !box.textContent) return; box.hidden = !box.hidden; why.setAttribute('aria-expanded', String(!box.hidden)); fitStage(); };

  // ---------- Analytics: the app's own player analytics and team shape, on the prototype's answers ----------
  // Per player (one per position slot) and per team over this video, computed by the app's analytics from the match
  // (tools/demo_static.py: analytics.js); the page asks as it asks the server and is answered from them. The answers
  // are on the video's time: the modules follow the video's clock.
  const anClock = {get currentTime() { return video.currentTime || 0; }, get paused() { return video.paused; }};
  // team shape opens its snapshot at the video's time, moved to the nearest second with the team's whole shape seen
  const shapeSeen = (team) => {
    const shape = A.shape || {}, list = (shape.snaps || {})[`${team}|observed`] || [], out = [];
    list.forEach((s, k) => { const w = s && !s.error && s.widthDepth; if (w && (w.widthStatus === 'complete' || w.widthStatus === 'reliable')) out.push((shape.t0 || 0) + k * (shape.step || 1)); });
    return out;
  };
  // the teams team shape offers: those with a measured width and depth in this video and a second with the whole
  // shape seen (a team the camera never showed whole is left out rather than shown empty)
  const shapeTeams = ['A', 'B'].filter((team) => {
    const r = ((A.shape || {}).reports || {})[`${team}|observed`], w = r && !r.error && r.widthDepth && r.widthDepth.width;
    return !!(w && w.mean !== null && w.mean !== undefined) && shapeSeen(team).length > 0;
  });
  const tsClock = {get currentTime() {
    const v = video.currentTime || 0, seen = shapeSeen(($('tsTeam') && $('tsTeam').value) || 'A');
    return seen.length ? seen.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a)) : v;
  }, get paused() { return video.paused; }};
  const expandAnswer = (c, averages) => {
    const a = JSON.parse(JSON.stringify(c));
    if (a.heatmap && a.heatmap.q) { const top = a.heatmap.max || 1; a.heatmap.grid = a.heatmap.q.map((row) => row.map((v) => v / 1000 * top)); delete a.heatmap.q; }
    if (a.trail) {
      for (const s of a.trail.segments || []) { s.x = s.x.map((v) => v / 1000); s.y = s.y.map((v) => v / 1000); }
      if (typeof a.trail.breaks === 'number') a.trail.breaks = new Array(a.trail.breaks).fill(null);
    }
    a.averages = averages ? averages.averages : (a.average ? [a.average] : []);
    if (averages && averages.averagesQuality) a.averagesQuality = averages.averagesQuality;
    // the prototype draws every average as a plain marker (the app marks a low-coverage one faded, with its share)
    a.averages = (a.averages || []).map((x) => ({...x, low: false}));
    if (a.average) a.average = {...a.average, low: false};
    return a;
  };
  function staticApi(path) {
    const url = new URL(path, 'http://prototype.local/'), q = url.searchParams;
    if (url.pathname === '/api/analytics') {
      const player = q.get('player'), scope = q.get('scope') || 'selected';
      const c = ((A.answers || {}).clip || {})[player];
      if (!c) return Promise.reject(new Error('No positions for this player in this video.'));
      return Promise.resolve(expandAnswer(c, scope === 'selected' ? null : ((A.averages || {}).clip || {})[scope]));
    }
    const shape = A.shape || {};
    // a recorded refusal ({error}) is answered as the server answered it
    const answer = (r, missing) => !r ? Promise.reject(new Error(missing)) : r.error ? Promise.reject(new Error(r.error)) : Promise.resolve(JSON.parse(JSON.stringify(r)));
    if (url.pathname === '/api/team-shape') {
      if (!shapeTeams.includes(q.get('team'))) return Promise.reject(new Error('Not enough of this team was in view in this video.'));
      return answer((shape.reports || {})[`${q.get('team')}|${q.get('mode')}`], 'Team shape is not part of this prototype for this choice.');
    }
    if (url.pathname === '/api/team-shape/snapshot') {
      const list = (shape.snaps || {})[`${q.get('team')}|${q.get('mode')}`] || [];
      const k = clamp(Math.round((Number(q.get('t')) - (shape.t0 || 0)) / (shape.step || 1)), 0, list.length - 1);
      return answer(list[k], 'No snapshot at this time.');
    }
    return Promise.reject(new Error('This part of the app is not in the prototype.'));
  }
  // the range offered: this video (everywhere in the analytics)
  const setRange = (select, wrap, t0, t1, choices) => {
    if (!select) return;
    select.replaceChildren(...choices.map(([v, label]) => { const o = el('option', null, label); o.value = v; return o; }));
    select.value = choices[0][0];
    if (t0) { t0.value = '0'; t0.defaultValue = t0.value; }
    if (t1) { t1.value = String(Math.round(span * 1000) / 1000); t1.defaultValue = t1.value; }
    if (wrap) wrap.style.setProperty('display', 'none', 'important');
  };
  setRange($('anRange'), $('anCustom'), $('anT0'), $('anT1'), [['custom', 'This video']]);
  setRange($('tsRange'), $('tsCustom'), $('tsT0'), $('tsT1'), [['custom', 'This video']]);
  setRange($('psRange'), null, null, null, [['custom', 'This video']]);
  setRange($('tsMode'), null, null, null, [['observed', 'Observed']]);   // a full match has observed team shapes only
  if ($('tsTeam')) {
    for (const o of [...$('tsTeam').options]) if (!shapeTeams.includes(o.value)) o.remove();
    if ($('tsTeam').options.length) { $('tsTeam').value = $('tsTeam').options[0].value; $('tsTeam').options[0].defaultSelected = true; }
  }
  if (!shapeTeams.length) hideAll(document, '#analyticsPanel .an-cats button[data-cat="team"]');
  // the app's Match stats board (matchstats.js, Dec 8) asks the live server: a page captured since then carries its tab
  // and its dashboard, which this prototype does not run
  hideAll(document, '#analyticsPanel .an-cats button[data-cat="stats"], #msDash');
  const analytics = Analytics.create({canvas: $('analyticsCanvas'), notice: $('analyticsNotice'), status: $('anStatus'), legend: $('anLegend'), video: anClock,
    board: tactical, api: staticApi, colourInputs: [$('teamAColour'), $('teamBColour')], insights: $('anInsights'),
    // the snapshot was taken from a full match, with the app's two-halves map shown in place of the board's canvas: the
    // module is given it so it hides it again (this video is one map; else a frozen heatmap covers every tab)
    halvesCanvas: $('anHalves'),
    controls: {tabs: [...document.querySelectorAll('#analyticsPanel [data-cat-tabs=player] button')], team: $('anTeam'), player: $('anPlayer'),
               range: $('anRange'), custom: $('anCustom'), t0: $('anT0'), t1: $('anT1'), scope: $('anScope'), scopeWrap: $('anScopeWrap')}});
  const teamShape = TeamShape.create({canvas: $('analyticsCanvas'), notice: $('analyticsNotice'), status: $('anStatus'), legend: $('anLegend'),
    insights: $('anInsights'), video: tsClock, board: tactical, api: staticApi, post: () => Promise.reject(new Error('Editing is part of the full app.')),
    colourInputs: [$('teamAColour'), $('teamBColour')], under: $('tsUnder'), chart: $('tsChart'), timeline: $('tsTimeline'), snap: $('tsSnap'), snapTime: $('tsSnapTime'),
    controls: {tabs: [...document.querySelectorAll('#analyticsPanel [data-cat-tabs=team] button')], team: $('tsTeam'), range: $('tsRange'), custom: $('tsCustom'),
               t0: $('tsT0'), t1: $('tsT1'), mode: $('tsMode'), modeWrap: $('tsModeWrap'), formationView: $('tsView'), formationViewWrap: $('tsViewWrap')}});
  const cats = (() => {
    const buttons = [...document.querySelectorAll('#analyticsPanel .an-cats button')], grid = document.querySelector('#analyticsPanel .an-grid');
    let cat = 'player';
    const set = (c) => {
      cat = c === 'team' || c === 'possession' ? c : 'player';
      buttons.forEach((b) => { const onB = b.dataset.cat === cat; b.classList.toggle('active', onB); b.setAttribute('aria-selected', String(onB)); });
      for (const e of document.querySelectorAll('#analyticsPanel [data-cat-tabs]')) e.hidden = e.dataset.catTabs !== cat;
      for (const e of document.querySelectorAll('#analyticsPanel [data-cat-bar]')) e.hidden = e.dataset.catBar !== cat;
      $('analyticsPanel').classList.toggle('team-mode', cat === 'team');
      $('analyticsPanel').classList.toggle('possession-mode', cat === 'possession');
      if (grid) grid.hidden = cat === 'possession';
      if ($('psDash')) $('psDash').hidden = cat !== 'possession';
      analytics.setPaused(cat !== 'player');
      teamShape.setActive(cat === 'team');
      setTimeout(fitStage, 0);
    };
    buttons.forEach((b) => b.addEventListener('click', () => set(b.dataset.cat)));
    return {set, get: () => cat};
  })();
  // the players offered: those with positions in this video (a keeper the camera never showed is not); a team opens
  // on its player seen longest
  const seenFor = (pid) => ((((A.answers || {}).clip || {})[pid] || {}).coverage || {}).observedSeconds || 0;
  const anPlayers = (A.players || []).filter((p) => seenFor(p.id) >= 5);
  const pickBest = () => {
    const best = anPlayers.filter((p) => p.team === $('anTeam').value).reduce((a, p) => (!a || seenFor(p.id) > seenFor(a.id) ? p : a), null);
    if (!best || $('anPlayer').value === best.id) return;
    // the answer still on its way for the team's first player is dropped (the module keeps an answered player's from its
    // cache without a new request number, so that older answer would otherwise land last)
    if (typeof analytics.seq === 'number') analytics.seq++;
    $('anPlayer').value = best.id;
    $('anPlayer').dispatchEvent(new Event('change'));
  };
  const anResult = {frames: [], match: {players: anPlayers.filter((p) => p.role === 'PLAYER').map((p) => ({...p, confirmed: true})),
                                       goalkeepers: anPlayers.filter((p) => p.role === 'GOALKEEPER').map((p) => ({...p, confirmed: true}))},
                    tactical: {goalEnds: (A.goalEnds || {}).clip || {}}};   // the goal names of this video's half
  analytics.load(anResult, {video: {fps}});
  teamShape.load(anResult, {video: {fps}});
  on($('anTeam'), 'change', pickBest);   // after the module's own listener has filled the team's players
  pickBest();
  cats.set('player');
  // what the analytics modules write is shown as the prototype shows text: team names, no measurement-quality rows
  // (the modules rewrite their panels on every choice; their times are already the video's)
  const TECHNICAL = /^(Observed coverage|Samples excluded|Identity|Position samples|Players shown|Reliable time|Measured time|Snapshot coverage|Snapshot confidence|Smoothing|Average position|Gaps|Context|Supporting windows|Stable roles|Coverage|Identity confidence|Phase|Defensive unit|PitchIQ prediction)/;
  const tidyAnalytics = () => {
    const panel = $('analyticsPanel');
    if (!panel) return;
    const walker = document.createTreeWalker(panel, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const v = renameText(tidyText(n.nodeValue), P.teams);
      if (v !== n.nodeValue) n.nodeValue = v;
    }
    for (const kv of [...panel.querySelectorAll('#anInsights .kv')]) {
      const label = (kv.querySelector('span') || {}).textContent || '', b = kv.querySelector('b');
      if (TECHNICAL.test(label)) { kv.remove(); continue; }
      if (b && b.classList.contains('low')) b.classList.remove('low');
      if (b && / \(est\.\)/.test(b.textContent)) b.textContent = b.textContent.replace(/ \(est\.\)/g, '');
      if (b && / \u00b7 set by you/.test(b.textContent)) b.textContent = b.textContent.replace(/ \u00b7 set by you/g, '');   // the demo's own setting
      if (b && /^Selected interval/.test(label) && !/^This video/.test(b.textContent)) b.textContent = `This video \u00b7 ${b.textContent}`;
    }
    removeAll(panel, '#anInsights .who small, #anInsights .ts-form');
  };
  // in the observer's own callback (a microtask, before the next paint): what it changes is seen once more and is then
  // left as it is
  const observer = new MutationObserver(() => tidyAnalytics());
  observer.observe($('analyticsPanel'), {childList: true, subtree: true, characterData: true});
  cleanup.push(() => observer.disconnect());
  tidyAnalytics();
  const viewAnalytics = $('viewAnalytics');
  on(viewAnalytics, 'click', (e) => {
    const b = e.target.closest('button');
    if (b && b.closest('#psDash') && !b.closest('details')) toast('The full app answers this choice; the prototype shows this video.');
  });

  // ---------- Coaching report: the snapshots by team, curated (polish.moments), a moment's Watch on the clip ----------
  const co = {team: 'A'};
  let coShown = null;
  const teamMoments = (team) => kept.filter((m) => m.team === team);
  function curate(panel, team) {
    const mine = teamMoments(team), ids = new Set(mine.map((m) => m.id));
    const curated = !!(P.moments && P.moments[team]);
    const featured = new Set(mine.filter((m) => !m.more).map((m) => m.id)), more = new Set(mine.filter((m) => m.more).map((m) => m.id));
    const sec = (name) => panel.querySelector(`section[data-section="${name}"]`);
    const count = (s, n) => { const h = s && s.querySelector('h3'); if (h) h.textContent = h.textContent.replace(/\u00b7\s*\d+/, `\u00b7 ${n}`); };
    for (const name of ['mStrengths', 'mImprovements']) {
      const s = sec(name);
      if (!s) continue;
      for (const c of [...s.querySelectorAll('article.km-card[data-moment]')]) if (!featured.has(c.dataset.moment)) c.remove();
      // a section the clip leaves empty takes the kept compact moments of its kind (they stay playable)
      if (!s.querySelector('article.km-card') && curated) {
        const kind = name === 'mStrengths' ? 'positive' : 'improvement';
        const moreSec0 = sec('mMore');
        for (const c of moreSec0 ? [...moreSec0.querySelectorAll('article.km-card[data-moment]')] : []) {
          const m = mine.find((x) => x.id === c.dataset.moment);
          if (m && more.has(m.id) && m.category === kind) { s.append(c); more.delete(m.id); featured.add(m.id); }
        }
      }
      const n = s.querySelectorAll('article.km-card').length;
      if (!n) s.remove(); else count(s, n);
    }
    const key = sec('mKey');
    if (key) {
      for (const r of [...key.querySelectorAll('li.cr-km-row[data-moment]')]) if (!ids.has(r.dataset.moment)) r.remove();
      for (const k of [...key.querySelectorAll('.km-mark[data-watch]')]) if (!ids.has(k.dataset.watch)) k.remove();
      const n = key.querySelectorAll('li.cr-km-row').length;
      if (!n) key.remove(); else count(key, n);
    }
    const pat = sec('mPatterns');
    if (pat) for (const clips of [...pat.querySelectorAll('.km-clips')]) {
      for (const b of [...clips.querySelectorAll('button[data-watch]')]) if (!ids.has(b.dataset.watch)) b.remove();
      if (!clips.querySelector('button')) clips.remove();
    }
    const moreSec = sec('mMore');
    if (moreSec) {
      const keep = curated ? more : ids;
      for (const c of [...moreSec.querySelectorAll('article.km-card[data-moment]')]) if (!keep.has(c.dataset.moment)) c.remove();
      const n = moreSec.querySelectorAll('article.km-card').length;
      removeAll(moreSec, '.km-more-toggle');
      const list = moreSec.querySelector('.km-more-list');
      if (list) list.hidden = false;
      if (!n) moreSec.remove();
      else { const h = moreSec.querySelector('h3'); if (h) h.textContent = `More moments in this stretch \u00b7 ${n}`; }
    }
    if (P.hideGoals) { const g = sec('mGoals'); if (g) g.remove(); }
    const cov = sec('mCoverage');
    if (cov) cov.remove();
    if (P.hideProfile) hideAll(panel, '.km-profile');
    // the summary's counts as the report now stands
    const counts = panel.querySelector('.km-counts');
    if (counts) {
      const n = {'done well': panel.querySelectorAll('section[data-section="mStrengths"] article.km-card').length,
                 'to improve': panel.querySelectorAll('section[data-section="mImprovements"] article.km-card').length,
                 'key moments': panel.querySelectorAll('section[data-section="mKey"] li.cr-km-row').length,
                 'more moments': panel.querySelectorAll('section[data-section="mMore"] article.km-card').length};
      const plural = {'key moment': 'key moments', 'more moment': 'more moments', goal: 'goals'};
      for (const s of [...counts.querySelectorAll('.cr-metric')]) {
        const shown = s.textContent.replace(/^\s*\d+\s*/, '').trim(), label = plural[shown] || shown, b = s.querySelector('b');
        if (label === 'goals' && P.hideGoals) { s.remove(); continue; }
        if (!(label in n)) continue;
        if (!n[label]) { s.remove(); continue; }
        if (b) b.textContent = String(n[label]);
        const one = Object.keys(plural).find((k) => plural[k] === label), word = n[label] === 1 && one ? one : label;
        textIn(s, (x) => (x.trim() === shown ? x.replace(shown, word) : x));
      }
    }
  }
  // the report on the video's clock: a moment's time is the video's (its half left out), the whole-match timeline bar
  // goes, the analysis keeps only its examples in this video; the possession bar shows the prototype's figures
  const HALF = /\s*\u00b7\s*(?:first|second) half\b/gi;
  const matchT = (s) => { const m = /(\d{1,3}):(\d{2})(?:\.(\d+))?/.exec(s || ''); return m ? Number(m[1]) * 60 + Number(m[2]) + (m[3] ? Number('0.' + m[3]) : 0) : null; };
  const textIn = (root, fn) => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nodes = [];
    for (let n = w.nextNode(); n; n = w.nextNode()) nodes.push(n);
    for (const n of nodes) { const v = fn(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
  };
  function clipReport(panel, team) {
    const retime = (s) => clipTimes(String(s).replace(HALF, ''));
    // a button keeps the match time it stands for (the jumps read it) before it shows the video's
    for (const b of panel.querySelectorAll('button')) {
      if (b.dataset.t) continue;
      const t = matchT(b.getAttribute('title'));
      const u = t !== null ? t : matchT(b.textContent);
      if (u !== null && inClip(u)) b.dataset.t = String(u);
    }
    for (const e of panel.querySelectorAll('.km-when, .cr-time, .km-clip')) textIn(e, retime);
    for (const b of panel.querySelectorAll('button[title]')) { const v = b.getAttribute('title'); if (/\d:\d\d/.test(v)) b.setAttribute('title', retime(v)); }
    for (const s of panel.querySelectorAll('.cr-km-meta span')) if (/^(first|second) half$/i.test(s.textContent.trim())) s.remove();
    for (const m of panel.querySelectorAll('.cr-km-meta')) if (!m.textContent.trim()) m.remove();
    hideAll(panel, '.km-tl');
    const analysis = panel.querySelector('section[data-section="mAnalysis"]');
    if (analysis) textIn(analysis, (s) => s.replace(/\s*\((\d{1,3}:\d{2}(?:,\s*\d{1,3}:\d{2})*)\)/g, (all, list) => {
      const shown = list.split(/,\s*/).map(matchT).filter((t) => t !== null && inClip(t)).map(vclock);
      return shown.length ? ` (${shown.join(', ')})` : '';
    }));
    // the goals of this video: the others' cards go, the kept ones' times are the video's, the counts follow
    const goals = panel.querySelector('section[data-section="mGoals"]');
    if (goals) {
      for (const card of [...goals.querySelectorAll('article.km-goal[data-goal]')]) {
        const t = Number(String(card.dataset.goal).replace(/^goal-/, ''));
        if (!(Number.isFinite(t) && inClip(t))) { card.remove(); continue; }
        textIn(card, retime);
        // the score after the goal as the match stood (polish.goalScores: the app counts only the goals it found)
        const score = (P.goalScores || {})[card.dataset.goal], el2 = card.querySelector('.km-score');
        if (score && el2 && (team === 'A' || team === 'B')) {
          const other = team === 'A' ? 'B' : 'A';
          el2.textContent = `${score[team]}-${score[other]}`;
          el2.title = `After this goal: ${teamName(team)} ${score[team]}, ${teamName(other)} ${score[other]}`;
        }
      }
      let total = 0;
      for (const group of goals.querySelectorAll('.km-goals[data-goals]')) {
        const n = group.querySelectorAll('article.km-goal').length, h = group.querySelector('h4');
        total += n;
        if (h) h.textContent = h.textContent.replace(/\u00b7\s*\d+/, `\u00b7 ${n}`);
        if (!n) {   // about this video (the app's "in this match" counts only the goals it found)
          removeAll(group, '.cr-intro');
          const none = group.querySelector('.cr-none'), words = group.dataset.goals === 'scored' ? 'No goal by this team in this video.' : 'No goal against this team in this video.';
          if (none) none.textContent = words; else group.append(el('p', 'cr-none', words));
        }
      }
      const h3 = goals.querySelector('h3');
      if (h3) h3.textContent = h3.textContent.replace(/\u00b7\s*\d+/, `\u00b7 ${total}`);
      for (const m of [...panel.querySelectorAll('.km-counts .cr-metric')]) {
        if (!/^goals?$/.test(m.textContent.replace(/^\s*\d+\s*/, '').trim())) continue;
        if (!total) { m.remove(); continue; }
        const b = m.querySelector('b');
        if (b) b.textContent = String(total);
        textIn(m, (s) => s.replace(/\bgoals?\b/, total === 1 ? 'goal' : 'goals'));
      }
      if (!total) goals.remove();
    }
    const poss = panel.querySelector('.km-poss'), p = P.possession;
    if (poss && p) {
      const c = colours(), parts = [[teamName('A'), p.A, c.A], ['In contest', p.contested, '#5b6863'], [teamName('B'), p.B, c.B]].filter((x) => x[1] > 0);
      const head = poss.querySelector('.cr-sub-h'), bar = poss.querySelector('.km-pos-bar'), key = poss.querySelector('.km-pos-key');
      if (head) head.textContent = 'Who had the ball';
      if (bar) {
        bar.replaceChildren(...parts.map(([n, v, col]) => { const i = el('i'); i.title = `${n} ${v}%`; i.style.width = `${v}%`; i.style.background = col; return i; }));
        bar.setAttribute('aria-label', 'Who had the ball: ' + parts.map(([n, v]) => `${n} ${v}%`).join(', '));
      }
      if (key) key.replaceChildren(...parts.map(([n, v, col]) => { const s = el('span'), i = el('i'); i.style.background = col; s.append(i, `${n} ${v}%`); return s; }));
      poss.title = PROTOTYPE_NOTE;
    }
  }
  function showCoaching() {
    const team = co.team;
    let name = `coach_${team}_more`;
    if (!snaps[name]) name = `coach_${team}`;
    if (!snaps[name] || name === coShown) return;
    const f = fresh('coachingPanel', snaps[name]);
    if (!f) return;
    hydrate(f);
    curate(f, team);
    clipReport(f, team);
    polish(f);
    for (const b of f.querySelectorAll('.km-teams button[data-team]')) b.setAttribute('aria-pressed', String(b.dataset.team === team));
    coShown = name;
  }
  showCoaching();
  function reveal(mid) {
    const cardEl = document.querySelector(`#coachingPanel article.km-card[data-moment="${mid}"]`) || document.querySelector(`#coachingPanel [data-moment="${mid}"]`);
    if (cardEl) setTimeout(() => cardEl.scrollIntoView({block: 'center', behavior: 'smooth'}), 480);
  }
  const momentTime = (b) => {
    if (b.dataset.t && Number.isFinite(Number(b.dataset.t))) return Number(b.dataset.t);
    const m = /(\d{1,3}):(\d{2})(?:\.\d+)?/.exec(b.getAttribute('title') || b.textContent || '');
    return m ? Number(m[1]) * 60 + Number(m[2]) : null;
  };
  function replayFrom(t, text) {
    if (!inClip(t) && !inClip(t + 15)) { notInClip(t); return; }
    clearMoment();
    views.show('tracking');
    seekMatch(Math.max(start, t));
    video.play().catch(() => {});
    toast(text, 3800);
  }
  function jumpTo(t) {
    if (!inClip(t)) { notInClip(t); return; }
    clearMoment();
    views.show('tracking');
    video.pause();
    seekMatch(t);
    toast(`Paused at ${vclock(t)}.`, 2400);
  }
  const viewCoaching = $('viewCoaching');
  on(viewCoaching, 'click', (e) => {
    const b = e.target.closest('button');
    if (!b || !b.closest('#coachingPanel')) return;
    if (b.closest('.km-teams') && (b.dataset.team === 'A' || b.dataset.team === 'B')) { co.team = b.dataset.team; showCoaching(); return; }
    if (b.dataset.watch) {
      const list = teamMoments(co.team).map((m) => m.id);
      if (watchMoment(b.dataset.watch, list)) return;
      const t = momentTime(b);
      if (t !== null) { notInClip(t); return; }
    }
    if (b.dataset.goal) {   // ANALYZE GOAL (the review played with its key moments), Watch build-up: the goal's play
      const goalT = Number(String(b.dataset.goal).replace(/^goal-/, ''));
      let box = b.parentElement;
      while (box && box !== viewCoaching && !box.querySelector('button[data-seconds][aria-pressed]')) box = box.parentElement;
      const chosen = box && box !== viewCoaching ? box.querySelector('button[data-seconds][aria-pressed="true"]') : null;
      const before = chosen ? Number(chosen.dataset.seconds) || 20 : 20;
      if (b.dataset.km === 'analyze-goal' && startGoalReplay(b.dataset.goal, before)) return;
      if (Number.isFinite(goalT)) { replayFrom(goalT - before, `The goal at ${vclock(Math.round(goalT))}, from ${before} s before it.`); return; }
    }
    if (b.dataset.seconds && b.hasAttribute('aria-pressed')) {
      for (const x of b.parentElement.querySelectorAll('button[data-seconds][aria-pressed]')) x.setAttribute('aria-pressed', String(x === b));
      return;
    }
    if (b.dataset.jump || b.classList.contains('km-ph-seg')) {
      const t = momentTime(b);
      if (t !== null) { jumpTo(t); return; }
    }
    const controls = b.getAttribute('aria-controls');
    if (controls && document.getElementById(controls)) {
      const d = document.getElementById(controls), open = d.hidden;
      d.hidden = !open;
      b.setAttribute('aria-expanded', String(open));
      return;
    }
    const t = momentTime(b);
    if (t !== null && (b.classList.contains('cr-time') || /^Watch\b/.test(b.textContent.trim()))) { jumpTo(t); return; }
    toast('This prototype shows the report as it was built; generating, editing and exporting are part of the full app.');
  });
  on(viewCoaching, 'change', (e) => {
    const c = e.target;
    if (!c.closest || !c.closest('#coachingPanel')) return;
    if (c.id === 'crTeam') { co.team = c.selectedIndex === 1 ? 'B' : 'A'; showCoaching(); return; }
    revert(c);
  });

  // ---------- one clock: the video ----------
  function frame() {
    if (current !== self) return;   // this match was closed (another one opened): its loop ends here
    const t = now(), i = frameIndex(t);
    momentTick(t);
    renderOverlay(t, i);
    drawMoment(t, i);
    tactical.render(t);
    tickPossession(t);
    if (views.active === 'analytics' && cats.get() === 'player') analytics.tick(video.currentTime || 0);
    const v = video.currentTime || 0;
    $('time').textContent = timestamp(v);
    if (document.activeElement !== timeline) timeline.value = String(v);
    timeline.style.setProperty('--played', (100 * clamp(v / span, 0, 1)).toFixed(2) + '%');
    self.raf = requestAnimationFrame(frame);
  }
  if ($('duration')) $('duration').textContent = clock(span);
  sync();
  fitStage();
  self.raf = requestAnimationFrame(frame);
}

function route() {
  const id = decodeURIComponent(location.hash.slice(1));
  if (id && /^[a-z0-9_-]{1,32}$/.test(id)) openMatch(id);
  else showLanding().catch((e) => { console.error(e); toast('The demo could not load its list of matches (' + e.message + ').', 8000); });
}
addEventListener('hashchange', route);
route();
})();
