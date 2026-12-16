/* PitchIQ - Match stats: the Analytics tab's first category, the match summed up the way a football game's post-match
   screen does it (index.html #msDash). The score across the top with each team's goals; under it one row per figure,
   Team A's value on the left, Team B's on the right and the figure named in the middle over a bar split between the
   two; ball possession first, then attacking play, then the team shape. What has a place on the pitch is drawn on small
   pitches, Team A's on the left and Team B's on the right, each team attacking up the screen: where each team had the
   ball (by thirds), its shots and its entries into the final third by channel, and its formation with and without the
   ball (each role's average place, the player's number in the dot); possession by 15-minute period is a strip with the
   goals pinned on it, and the defensive lines' heights a strip of pitch between the two goals. Match / 1st half /
   2nd half switches every figure (the team shape is asked for again for a half).

   Data. Nothing is judged here: every figure is one the detailed categories show, from the same answers.
   - GET /api/possession2 (?run= for a Segment run; index.html's api() adds match=<id> in a full match, match.js
     SCOPED): the estimate (shares A / contested / B and how firm they are, 15-minute periods, thirds and field tilt,
     the ball won, possession spells) of the match and of each half, as possession_stats.js reads it.
   - GET /api/attacking (a full match only): shots, corners and entries, counted by attacking.js's tally() with the
     coach's checks, so the figures always agree with the Attacking list.
   - GET /api/team-shape?team=A|B&mode=observed[&t0&t1] (teamshape.js reads the same): the formations with and without
     the ball (formation.phases; while possession is being worked out they are asked for again), the average width and
     length (shown only with enough of the team in view: teamshape.js's rule) and the defensive line's median height.
   - The score: the match state's goals (FullMatch.intel, match.js), drawn again when the match state changes
     (intelChanged()), so a goal added or removed in the events drawer shows here.
   A source still being worked out says so in its own section, with its progress, and is asked again; one that failed
   says why with Try again; the others are shown meanwhile. Loading is lazy, as in the other categories: load() drops
   what was shown, and the server is asked when the category is shown (setActive).

   Honesty. Counts are of what the camera and the tracker saw (lower bounds), with the share of play the ball was
   tracked; possession is an estimate shown with its level; a figure resting on too little data is a dash, never a
   guess; possible shots wait for the coach's check and are not in the counts.

   The file is ASCII: typographic characters are written as escapes. */
(function (global) {
'use strict';

const POLL_MS = 2000;            // possession or attacking play being worked out: asked again this often
const PHASE_POLL_MS = 4000;      // the formations by phase wait for the match's possession (teamshape.js asks as often)
const DEFAULT_COLOURS = {A: '#b98cff', B: '#f6b564'};   // tactical.js DEFAULT_COLOURS, until the board says otherwise
const NEUTRAL = '#97a3ad';       // neither team: contested and loose balls (possession_stats.js NEUTRAL)
const NS = 'http://www.w3.org/2000/svg';
const NDASH = '\u2013', MDOT = '\u00b7', ELLIPSIS = '\u2026', RSAQUO = '\u203a';
const PITCH = {length: 105, width: 68};
const LEVEL_TEXT = {solid: 'Solid estimate', rough: 'Rough estimate', 'very rough': 'Very rough estimate'};
const CONFIDENCE = {clear: 'clear', likely: 'likely', rough: 'rough', ambiguous: 'ambiguous', insufficient: 'not enough data'};
const PHASES = [['defence', 'Out of possession'], ['attack', 'In possession']];
const AVG_MIN_SHARE = .10, AVG_MIN_S = 300;   // teamshape.js: an average width or length needs this much of the team in view
const LINE_LOW = .5;             // a line measured less of the time than this says so (teamshape.js flags it the same)
const NAMED = .35;               // a role's player is named when he held it this share of the time (teamshape.js)
const FORM_WINDOW = 64;          // metres of the pitch's length a formation is framed on
const TITLE = {possession: 'Ball possession', attacking: 'Attacking', shape: 'Team shape'};
const DETAIL = {possession: 'possession', attacking: 'attacking', shape: 'team'};
const MARKS = [['goal', 'Goal'], ['saved', 'Saved'], ['off_target', 'Off target'], ['blocked', 'Blocked'], ['unclear', 'Outcome not seen']];
const ZONES = [['attacking', 'Attacking third'], ['middle', 'Middle third'], ['defensive', 'Own third']];
const EMPTY = 'Match stats appear here after a run: open a full match from the home page, or analyse a segment.';
const SEGMENT_ATT = 'Shots, corners and entries are worked out over a full match: open one (Analyze full match on the home page) to see them.';

const finite = (v) => typeof v === 'number' && Number.isFinite(v);
const pad2 = (n) => String(n).padStart(2, '0');
const capital = (s) => { const t = String(s === undefined || s === null ? '' : s); return t.charAt(0).toUpperCase() + t.slice(1); };
const sentence = (text) => { const s = String(text || '').trim(); return !s ? '' : /[.!?]$/.test(s) ? s : s + '.'; };
const reason = (error) => capital(sentence(error && error.message || error)) || 'The server did not answer.';
const count = (v) => (finite(v) ? v : 0);
const r2 = (v) => Math.round(v * 100) / 100;     // SVG numbers to the hundredth
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// mm:ss of source time (the minutes run past 59, as on the transport)
function clock(t) { t = Math.max(0, Math.round(finite(t) ? t : 0)); return `${pad2(Math.floor(t / 60))}:${pad2(t % 60)}`; }
function span(s) { s = Math.max(0, Math.round(finite(s) ? s : 0)); return `${Math.floor(s / 60)}:${pad2(s % 60)}`; }
// a short duration: tenths of a second under a minute, else M:SS
function brief(s) { return !finite(s) ? NDASH : s < 59.95 ? `${Math.max(0, s).toFixed(1)} s` : span(s); }
// a percentage (0-100) as a whole number, '<1%' and '>99%' at the ends (possession_stats.js percent)
function percent(p) {
  if (!finite(p)) return NDASH;
  const q = Math.round(p * 10) / 10, r = Math.round(q);
  if (q > 0 && r === 0) return '<1%';
  if (q < 100 && r === 100) return '>99%';
  return `${r}%`;
}
// Team A's percentage as shown and Team B's as its complement, so that the two always add up to 100
function pair(a) {
  const q = Math.round(a * 10) / 10, r = Math.round(q);
  if (q > 0 && r === 0) return ['<1%', '>99%'];
  if (q < 100 && r === 100) return ['>99%', '<1%'];
  return [`${r}%`, `${100 - r}%`];
}
function metres(v) { return finite(v) ? `${v.toFixed(1)} m` : NDASH; }

// the bar of a row: each team's part of the two values (both nothing: an empty bar)
function split(a, b) {
  const x = finite(a) && a > 0 ? a : 0, y = finite(b) && b > 0 ? b : 0, s = x + y;
  return s > 0 ? {a: x / s, b: y / s} : {a: 0, b: 0};
}
function leader(a, b) { return !finite(a) || !finite(b) || a === b ? null : a > b ? 'A' : 'B'; }

// teamshape.js's rule: an average width or length needs 10% of the range and 5 minutes (half the range when shorter)
// of reliable time
function avgEnough(agg, range) {
  if (!agg || !finite(agg.mean)) return false;
  const len = range && finite(range.t0) && finite(range.t1) ? Math.max(0, range.t1 - range.t0) : 0;
  const secs = finite(agg.reliableSeconds) ? agg.reliableSeconds : (agg.reliableShare || 0) * len;
  return (agg.reliableShare || 0) >= AVG_MIN_SHARE && secs >= Math.min(AVG_MIN_S, len / 2);
}

// the shirt number shown in a role's dot: 'A-04' -> '4' (nothing for 'B-?')
function numberOf(display) { const m = /(\d+)\s*$/.exec(String(display || '')); return m ? String(Number(m[1])) : ''; }

// The numbers shown under a formation's dots: a role's player when he held it at least NAMED of the time, each player
// under one dot only (the role he held the largest share of): amateur tracking often names one player for two or
// three roles, and the same number on several dots reads as a mistake. Map role -> number text.
function numbered(roles) {
  const best = new Map();
  for (const q of roles || []) {
    const who = q && q.player, num = who ? numberOf(who.display) : '';
    if (!num || !finite(who.share) || who.share < NAMED) continue;
    const had = best.get(who.display);
    if (!had || who.share > had.player.share) best.set(who.display, q);
  }
  const out = new Map();
  for (const q of best.values()) out.set(q, numberOf(q.player.display));
  return out;
}
// the match state's goals not removed that have a team, in time order: [{t, team, id}]
function goalsOf(intel) {
  const events = intel && Array.isArray(intel.events) ? intel.events : [];
  return events.filter((e) => e && e.type === 'GOAL' && (e.team === 'A' || e.team === 'B') && finite(e.t) && e.status !== 'removed')
    .map((e) => ({t: e.t, team: e.team, id: String(e.id)})).sort((x, y) => x.t - y.t);
}
// the goals of each team, those before `before` only when it is given
function scoreOf(goals, before) {
  const n = {A: 0, B: 0};
  for (const g of goals || []) if (!finite(before) || g.t < before) n[g.team]++;
  return n;
}
// a time as a match report gives it: 17' in the first half, 59' in the second (it starts at 45', as the possession
// periods count), 45+2' after a half's 45 minutes; without halves, minutes from the start. A half may carry `kick`
// (where its clock starts: the coach's match clock, fullmatch/halftime.py) or `unknown` (the recording joined it in
// progress and no clock is set): then the video time, '25:39 (video)'
function minuteText(t, halves, start) {
  if (!finite(t)) return '';
  const hs = Array.isArray(halves) ? halves : [];
  let k = -1;
  for (let i = 0; i < hs.length; i++) if (t >= hs[i].t0 - 1) k = i;
  if (k >= 0 && hs[k].unknown && !finite(hs[k].kick)) {
    const s = Math.max(0, Math.floor(t)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, sec = String(s % 60).padStart(2, '0');
    return `${h ? `${h}:${String(m).padStart(2, '0')}` : m}:${sec} (video)`;
  }
  const base = k >= 0 ? (finite(hs[k].kick) ? hs[k].kick : hs[k].t0) : finite(start) ? start : 0, from = k > 0 ? 45 * k : 0;
  const m = Math.floor(Math.max(0, t - base) / 60) + 1;
  if (k >= 0 && hs.length === 2 && m > 45) return `${from + 45}+${m - 45}'`;
  return `${from + m}'`;
}
// the halves with where each one's clock starts: the coach's match clock {t, minute} in a half sets its `kick` (the
// middle of that minute, as fullmatch/halftime.clock_kick); a half the recording joined in progress without it is
// `unknown` (fullmatch/gamestate 'recording')
function clockHalves(halves, clock, recording) {
  const joined = recording && Array.isArray(recording.joinedInProgress) ? recording.joinedInProgress : [];
  return (halves || []).map((h, k) => {
    const out = Object.assign({}, h);
    if (k < 2 && clock && finite(clock.t) && finite(clock.minute) && clock.t >= h.t0 - 1e-6 && clock.t <= h.t1 + 1e-6) {
      out.kick = clock.t - ((clock.minute - 1 - 45 * k) * 60 + 30);
    } else if (joined.includes(k)) out.unknown = true;
    return out;
  });
}
// a team's name and kit: 'Team A (white)' -> {name: 'Team A', kit: 'white'}
function teamName(teams, k) {
  const t = (teams && teams[k]) || {}, label = typeof t.label === 'string' && t.label ? t.label : `Team ${k}`;
  const kit = typeof t.kit === 'string' && t.kit ? t.kit : null, tail = kit ? ` (${kit})` : null;
  return {name: tail && label.endsWith(tail) ? label.slice(0, -tail.length) : label, kit, label};
}
function pitchOf(p) {
  return p && finite(p.length) && finite(p.width) && p.length > 20 && p.width > 10 ? {length: p.length, width: p.width} : PITCH;
}

// ---------- the DOM ----------
function el(tag, cls, text) {
  const e = global.document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}
const textNode = (t) => global.document.createTextNode(t);
function svg(tag, attrs, text) {
  const d = global.document, e = typeof d.createElementNS === 'function' ? d.createElementNS(NS, tag) : d.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== undefined && v !== null) e.setAttribute(k, String(v));
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}
function setText(node, value) { if (node && node.textContent !== value) node.textContent = value; }
function later(f) {
  // after the next frame is laid out (so that a bar made now glides to its first split); at once without frames
  const raf = global.requestAnimationFrame;
  if (typeof raf === 'function') raf(() => raf(f)); else f();
}
function scanArt() {
  // a small pitch with a beam sweeping across it (index.html .pq-pitch), as on the other build cards
  const art = el('div', 'pq-pitch');
  art.setAttribute('aria-hidden', 'true');
  art.append(el('b'), el('i'), el('i'), el('i'), el('i'), el('i'));
  return art;
}

function pitchSvg(P, half, label) {
  // A pitch attacking up the screen in metres: the goal attacked at the top, the team's left on the left; half: the
  // attacking half only. Returns {root, under, over}: fills go under the markings, markers over them.
  const L = P.length, W = P.width, H = half ? L / 2 : L, m = 3;
  const root = svg('svg', {viewBox: `${-m} ${-m} ${W + 2 * m} ${r2(H + 2 * m)}`, class: 'ms-pitch', role: 'img', 'aria-label': label || 'Pitch'});
  root.append(svg('rect', {x: 0, y: 0, width: W, height: r2(H), class: 'ms-grass'}));
  for (let y = 0, k = 0; y < H - .01; y += 7, k++) if (k % 2) root.append(svg('rect', {x: 0, y: r2(y), width: W, height: r2(Math.min(7, H - y)), class: 'ms-stripe'}));
  const under = svg('g'), lines = svg('g', {class: 'ms-lines'}), over = svg('g');
  const rect = (x, y, w, h) => lines.append(svg('rect', {x: r2(x), y: r2(y), width: r2(w), height: r2(h)}));
  const spot = (y) => lines.append(svg('circle', {cx: r2(W / 2), cy: r2(y), r: .45, class: 'ms-spot'}));
  const dx = Math.sqrt(9.15 * 9.15 - 5.5 * 5.5);
  rect(0, 0, W, H);
  rect(W / 2 - 20.16, 0, 40.32, 16.5); rect(W / 2 - 9.16, 0, 18.32, 5.5); spot(11);
  lines.append(svg('path', {d: `M ${r2(W / 2 - dx)} 16.5 A 9.15 9.15 0 0 0 ${r2(W / 2 + dx)} 16.5`}));
  root.append(svg('rect', {x: r2(W / 2 - 3.66), y: -1.5, width: 7.32, height: 1.5, class: 'ms-net'}));
  if (half) {
    lines.append(svg('path', {d: `M ${r2(W / 2 - 9.15)} ${r2(H)} A 9.15 9.15 0 0 1 ${r2(W / 2 + 9.15)} ${r2(H)}`}));
  } else {
    lines.append(svg('line', {x1: 0, y1: r2(L / 2), x2: W, y2: r2(L / 2)}));
    lines.append(svg('circle', {cx: r2(W / 2), cy: r2(L / 2), r: 9.15}));
    spot(L / 2);
    rect(W / 2 - 20.16, L - 16.5, 40.32, 16.5); rect(W / 2 - 9.16, L - 5.5, 18.32, 5.5); spot(L - 11);
    lines.append(svg('path', {d: `M ${r2(W / 2 - dx)} ${r2(L - 16.5)} A 9.15 9.15 0 0 1 ${r2(W / 2 + dx)} ${r2(L - 16.5)}`}));
    root.append(svg('rect', {x: r2(W / 2 - 3.66), y: r2(L), width: 7.32, height: 1.5, class: 'ms-net'}));
  }
  root.append(under, lines, over);
  return {root, under, over, L, W, H};
}

function fresh() { return {state: 'idle', data: null, error: null, progress: null, stage: null, seq: 0, loading: false, posting: false, timer: null, again: false}; }

class MatchStatsView {
  constructor(options) {
    this.root = options.root || null;
    this.api = options.api; this.post = options.post || options.api;
    this.runName = options.run || (() => null); this.matchOf = options.match || (() => null);
    this.intelOf = options.intel || (() => null);
    this.board = options.board || null;
    this.watchTo = options.watch || null; this.showTo = options.show || null; this.openTo = options.open || null;
    this.active = false; this.result = null; this.info = null; this.gen = 0;
    this.filter = 'match'; this.phase = 'defence'; this.teams = null;
    this.poss = fresh(); this.att = fresh(); this.shapes = new Map(); this.shapeShown = null; this.shapeTimer = null;
    this.rowEls = new Map(); this.drawn = new Map(); this.watching = null; this.rangeKey = null;
    this.build();
    for (const input of options.colourInputs || []) input.addEventListener('input', () => { this.drawn.clear(); this.render(); });
    if (typeof global.ResizeObserver === 'function' && this.el.sec.possession.flow) {
      const flow = this.el.sec.possession.flow;
      new global.ResizeObserver(() => { if (this.active && this.result) { this.drawn.delete(flow); this.renderPossession(); } }).observe(flow);
    }
    this.render();
  }

  // ---------- the skeleton, made once ----------
  build() {
    const E = this.el = {};
    E.empty = el('p', 'ms-empty', EMPTY);
    E.board = el('div', 'ms-board');
    // the scoreboard: each team's crest, name and goals either side of the score and the range switch
    E.head = el('header', 'ms-score');
    E.team = {};
    for (const t of ['A', 'B']) {
      const box = el('div', `ms-team ${t.toLowerCase()}`), crest = el('span', 'ms-crest', t), words = el('div', 'ms-words');
      const name = el('b', 'ms-name'), kit = el('span', 'ms-kit'), goals = el('div', 'ms-goals');
      crest.setAttribute('aria-hidden', 'true');
      box.dataset.team = t;
      words.append(name, kit, goals);
      box.append(crest, words);
      E.team[t] = {box, crest, name, kit, goals, key: null};
    }
    E.mid = el('div', 'ms-mid');
    E.result = el('div', 'ms-result');
    E.result.setAttribute('aria-live', 'polite');
    E.when = el('div', 'ms-when');
    E.range = el('div', 'ms-seg');
    E.range.setAttribute('role', 'group'); E.range.setAttribute('aria-label', 'Which part of the match');
    E.mid.append(E.result, E.when, E.range);
    E.head.append(E.team.A.box, E.mid, E.team.B.box);
    E.board.append(E.head);
    // the sections: a head (title, a chip, Details), a state line and a body
    E.sec = {};
    for (const key of ['possession', 'attacking', 'shape']) {
      const sec = el('section', 'ms-sec'), head = el('div', 'ms-sec-head'), h = el('h3', null, TITLE[key]), chip = el('span', 'ms-chip');
      const more = el('button', 'ms-more', `Details ${RSAQUO}`);
      sec.dataset.sec = key;
      chip.hidden = true;
      more.type = 'button'; more.dataset.ms = `open-${key}`;
      more.title = `Open ${TITLE[key]} in full`;
      more.hidden = !this.openTo;
      more.addEventListener('click', () => this.open(key));
      head.append(h, chip, el('span', 'ms-gap'), more);
      const state = el('div', 'ms-state'), body = el('div', 'ms-body');
      state.setAttribute('role', 'status');
      state.hidden = true;
      sec.append(head, state, body);
      E.sec[key] = {sec, head, h, chip, more, state, body, stateKey: null, buildEl: null};
      E.board.append(sec);
    }
    const P = E.sec.possession;
    P.hero = el('div', 'ms-hero');
    P.heroA = el('b', 'ms-big a'); P.heroB = el('b', 'ms-big b');
    const heroMid = el('div', 'ms-hero-mid');
    P.heroSub = el('span', 'ms-hero-sub');
    heroMid.append(el('span', 'ms-hero-label', 'Possession'), P.heroSub);
    P.heroBar = el('div', 'ms-bar3');
    P.segA = el('i', 'a'); P.segN = el('i', 'n'); P.segB = el('i', 'b');
    for (const s of [P.segA, P.segN, P.segB]) s.style.flexGrow = '1';
    P.heroBar.append(P.segA, P.segN, P.segB);
    P.hero.append(P.heroA, heroMid, P.heroB, P.heroBar);
    P.heroFresh = true;
    P.flowBox = el('div', 'ms-flow-box');
    P.flowHead = el('div', 'ms-flow-head');
    P.flowKey = el('span', 'ms-flow-key', `Bars: each team's share of the time in play ${MDOT} dots: the goals`);
    P.flowHead.append(el('span', 'ms-kicker', 'Possession by 15 minutes'), P.flowKey);
    P.flow = el('div', 'ms-flow');
    P.flowBox.append(P.flowHead, P.flow);
    P.rows = el('div', 'ms-rows');
    P.maps = el('div', 'ms-maps');
    P.foot = el('p', 'ms-foot');
    P.body.append(P.hero, P.flowBox, P.rows, P.maps, P.foot);
    const A = E.sec.attacking;
    A.rows = el('div', 'ms-rows'); A.maps = el('div', 'ms-maps'); A.foot = el('p', 'ms-foot');
    A.body.append(A.rows, A.maps, A.foot);
    const S = E.sec.shape;
    S.forms = el('div', 'ms-rows'); S.maps = el('div', 'ms-maps'); S.rows = el('div', 'ms-rows'); S.foot = el('p', 'ms-foot');
    S.body.append(S.forms, S.maps, S.rows, S.foot);
    if (this.root) this.root.replaceChildren(E.empty, E.board);
  }

  // ---------- state ----------
  load(result, info) {
    // a new run, the same run after a correction, a full match opened or corrected: what was shown is dropped; the
    // server is asked when the category is shown, now or later
    this.gen++; this.stopAll();
    this.result = result || null; this.info = info || null;
    this.poss = fresh(); this.att = fresh(); this.shapes = new Map(); this.shapeShown = null;
    this.teams = null; this.filter = 'match'; this.watching = null; this.drawn.clear();
    if (this.active && this.result) this.refresh(); else this.render();
  }
  setActive(on) {
    this.active = !!on;
    if (!this.active) { this.stopAll(); return; }
    if (this.result) this.refresh(); else this.render();
  }
  intelChanged() {
    // the match state changed (match.js intelDraw): the score and the goal pins follow (when shown: setActive draws)
    if (this.result && this.active) this.render();
  }
  stopAll() {
    for (const s of [this.poss, this.att]) this.stop(s);
    if (this.shapeTimer) { clearTimeout(this.shapeTimer); this.shapeTimer = null; }
  }
  stop(s) { if (s && s.timer) { clearTimeout(s.timer); s.timer = null; } }
  matchId() {
    const r = this.result, m = r && r.matchLevel && r.matchLevel.matchId;
    if (typeof m === 'string' && m) return m;
    try { const id = this.matchOf(); return typeof id === 'string' && id ? id : null; } catch (e) { return null; }
  }
  isMatch() { return !!this.matchId(); }
  colours() { return this.board && this.board.colours ? this.board.colours : DEFAULT_COLOURS; }
  intel() {
    if (!this.isMatch()) return null;
    try { const v = this.intelOf(); return v && typeof v === 'object' ? v : null; } catch (e) { return null; }
  }
  refresh() {
    // what is not there yet, or still being made, is asked for; what came stays
    for (const kind of ['poss', 'att']) if (this[kind].state === 'idle' || this[kind].state === 'building') this.ask(kind);
    this.askShapes();
    this.schedulePhases();
    this.render();
  }
  possUrl() {
    // a Segment run by its name; in a full match index.html's api() adds match=<id> (match.js SCOPED)
    if (this.isMatch()) return '/api/possession2';
    let run = null;
    try { run = this.runName(); } catch (e) { run = null; }
    return typeof run === 'string' && run ? `/api/possession2?run=${encodeURIComponent(run)}` : '/api/possession2';
  }
  async ask(kind) {
    const s = this[kind], gen = this.gen, seq = ++s.seq;
    this.stop(s);
    if (!this.active || !this.result) return;
    if (kind === 'att' && !this.isMatch()) { s.state = 'segment'; this.render(); return; }
    s.loading = true; this.render();
    let a = null, failed = null;
    try { a = await this.api(kind === 'poss' ? this.possUrl() : '/api/attacking'); } catch (error) { failed = error; }
    if (gen !== this.gen || seq !== s.seq) return;   // a newer load or request superseded this one
    s.loading = false;
    this.take(kind, a, failed);
    this.render();
    this.schedule(kind);
  }
  schedule(kind) {
    const s = this[kind];
    if (this.active && s.state === 'building' && !s.timer) s.timer = setTimeout(() => { s.timer = null; this.ask(kind); }, POLL_MS);
  }
  take(kind, a, failed) {
    const s = this[kind], what = kind === 'poss' ? 'Possession' : 'Attacking play';
    if (failed) { s.state = 'error'; s.error = `${what} is not shown. ${reason(failed)}`; return; }
    if (!a || typeof a !== 'object') { s.state = 'error'; s.error = `${what} is not shown. The server sent no answer.`; return; }
    if (a.teams && typeof a.teams === 'object') this.teams = a.teams;
    switch (a.state) {
      case 'ready': {
        const ok = kind === 'poss' ? !!(a.estimate && a.estimate.match && a.estimate.match.shares)
          : !!(a.analysis && Array.isArray(a.analysis.shots) && a.analysis.pitch);
        if (!ok) {
          s.state = 'error';
          s.error = kind === 'poss' ? 'Possession is not shown here: the server sent no possession estimate for this run (Ball possession shows what it has).'
            : 'Attacking play is not shown. The server sent an analysis this page cannot read.';
          return;
        }
        s.state = 'ready'; s.data = a; s.error = null; s.again = false;
        return;
      }
      case 'building': s.state = 'building'; s.progress = a.progress; s.stage = a.stage; s.error = null; return;
      case 'missing': case 'needs-state': s.state = a.state; s.error = a.error || null; return;
      case 'error': s.state = 'error'; s.error = capital(sentence(a.error)) || `${what} could not be worked out.`; return;
      default: s.state = 'error'; s.error = `${what} is not shown. The server answered "${a.state}".`;
    }
  }
  async startBuild(kind) {
    // "Work it out" (a full match only): POST the build with the match id, then ask until it is ready
    const s = this[kind], id = this.matchId();
    if (!id || s.posting) return;
    this.stop(s);
    const gen = this.gen, seq = ++s.seq;
    s.posting = true; this.render();
    let a = null, failed = null;
    try { a = await this.post(kind === 'poss' ? '/api/possession2/build' : '/api/attacking/build', {match: id}); } catch (error) { failed = error; }
    s.posting = false;
    if (gen !== this.gen || seq !== s.seq) return;
    if (failed) { s.state = 'error'; s.error = `${kind === 'poss' ? 'Possession' : 'Attacking play'} could not be started. ${reason(failed)}`; this.render(); return; }
    this.take(kind, a, null);
    this.render();
    this.schedule(kind);
  }
  retry(kind) { if (this.isMatch()) this.startBuild(kind); else this.ask(kind); }

  // ---------- the team shape: one report per team and range ----------
  shapeRange() { const h = this.half(); return h ? {t0: h.t0, t1: h.t1} : null; }
  shapeKey(team, r) { return `${team}|${r ? r.t0 : ''}|${r ? r.t1 : ''}`; }
  askShapes() {
    if (!this.active || !this.result) return;
    const r = this.shapeRange();
    for (const team of ['A', 'B']) {
      const key = this.shapeKey(team, r), s = this.shapes.get(key);
      if (!s || s.state === 'idle' || (s.again && !s.loading)) this.askShape(team, r, key);
    }
  }
  async askShape(team, r, key) {
    const gen = this.gen, s = this.shapes.get(key) || fresh();
    s.again = false; s.loading = true;
    const seq = ++s.seq;
    this.shapes.set(key, s);
    let q = `/api/team-shape?team=${team}&mode=observed`;
    if (r) q += `&t0=${r.t0}&t1=${r.t1}`;
    let a = null, failed = null;
    try { a = await this.api(q); } catch (error) { failed = error; }
    if (gen !== this.gen || seq !== s.seq) return;
    s.loading = false;
    if (failed) { s.state = 'error'; s.error = `The team shape is not shown. ${reason(failed)}`; }
    else if (!a || typeof a !== 'object' || !a.formation || !a.widthDepth || !a.range) {
      s.state = 'error'; s.error = a && a.error ? capital(sentence(a.error)) : 'The team shape is not shown. The server sent a report this page cannot read.';
    } else { s.state = 'ready'; s.data = a; s.error = null; }
    this.render();
    this.schedulePhases();
  }
  phasesWaiting(R) { const ph = R && R.formation && R.formation.phases; return !!(ph && !ph.available && ph.building); }
  schedulePhases() {
    // the formations with and without the ball wait for the match's possession: while the server works it out the
    // reports are asked for again (the shown ones stay meanwhile)
    if (this.shapeTimer) { clearTimeout(this.shapeTimer); this.shapeTimer = null; }
    const r = this.shapeRange(), list = ['A', 'B'].map((t) => this.shapes.get(this.shapeKey(t, r)));
    if (!this.active || !list.some((s) => s && s.state === 'ready' && this.phasesWaiting(s.data))) return;
    const gen = this.gen;
    this.shapeTimer = setTimeout(() => {
      this.shapeTimer = null;
      if (!this.active || gen !== this.gen) return;
      for (const s of list) if (s && s.state === 'ready' && this.phasesWaiting(s.data)) s.again = true;
      this.askShapes();
    }, PHASE_POLL_MS);
  }
  retryShapes() {
    for (const s of this.shapes.values()) if (s.state === 'error') s.state = 'idle';
    this.askShapes();
    this.render();
  }

  // ---------- the range ----------
  estimate() { const d = this.poss.state === 'ready' && this.poss.data; return d && d.estimate && typeof d.estimate === 'object' ? d.estimate : null; }
  halves() {
    // the halves of a full match: the possession estimate's, else attacking play's, else the match state's halftime
    if (!this.isMatch()) return [];
    const pick = (list) => (Array.isArray(list) ? list.filter((h) => h && finite(h.t0) && finite(h.t1) && h.t1 > h.t0)
      .map((h, k) => ({name: String(h.name || (k ? 'second half' : 'first half')), t0: h.t0, t1: h.t1})) : []);
    const e = this.estimate();
    let out = e ? pick(e.halves) : [];
    if (!out.length && this.att.state === 'ready' && this.att.data) out = pick(this.att.data.analysis.halves);
    const i = this.intel(), h = i && i.halftime;
    if (!out.length) {
      if (h && finite(h.firstHalfEnd) && finite(h.secondHalfStart) && Array.isArray(h.range) && finite(h.range[0]) && finite(h.range[1])) {
        out = [{name: 'first half', t0: h.range[0], t1: h.firstHalfEnd}, {name: 'second half', t0: h.secondHalfStart, t1: h.range[1]}];
      }
    }
    return clockHalves(out, h && h.clock, i && i.recording);
  }
  half() { const m = /^half:(\d+)$/.exec(this.filter); return m ? this.halves()[Number(m[1])] || null : null; }
  setFilter(value) {
    const ok = value === 'match' || (/^half:\d+$/.test(String(value)) && Number(String(value).slice(5)) < this.halves().length);
    const next = ok ? value : 'match';
    if (next === this.filter) return;
    this.filter = next;
    this.askShapes();
    this.render();
  }
  extent() {
    // the bounds shown beside the range: the half chosen, the match's halves, or the analysed segment's record
    const h = this.half();
    if (h) return {t0: h.t0, t1: h.t1};
    const hs = this.halves();
    if (hs.length) return {t0: hs[0].t0, t1: hs[hs.length - 1].t1};
    const rec = this.poss.data && this.poss.data.record;
    return rec && finite(rec.t0) && finite(rec.t1) ? {t0: rec.t0, t1: rec.t1} : null;
  }

  // ---------- rendering ----------
  render() {
    if (!this.root) return;
    const E = this.el, on = !!this.result;
    E.empty.hidden = on; E.board.hidden = !on;
    if (!on) return;
    if (this.filter !== 'match' && !this.half()) this.filter = 'match';
    this.renderHead();
    this.renderPossession();
    this.renderAttacking();
    this.renderShape();
  }

  renderHead() {
    const E = this.el, col = this.colours(), intel = this.intel(), goals = goalsOf(intel), hs = this.halves(), h = this.half();
    if (typeof E.board.style.setProperty === 'function') { E.board.style.setProperty('--ta', col.A); E.board.style.setProperty('--tb', col.B); }
    for (const t of ['A', 'B']) {
      const T = E.team[t], n = teamName(this.teams, t);
      setText(T.name, n.name);
      setText(T.kit, n.kit ? `${n.kit} kit` : '');
      T.kit.hidden = !n.kit;
      T.crest.style.backgroundColor = col[t];
      if (typeof T.box.style.setProperty === 'function') T.box.style.setProperty('--team', col[t]);
      const mine = goals.filter((g) => g.team === t), key = JSON.stringify([mine.map((g) => g.t), h ? [h.t0, h.t1] : null, hs.map((x) => x.t0), !!this.watchTo]);
      if (key === T.key) continue;
      T.key = key;
      T.goals.replaceChildren(...mine.map((g) => {
        const k = goals.indexOf(g), min = minuteText(g.t, hs, null), b = el(this.watchTo ? 'button' : 'span', 'ms-goal', min);
        b.dataset.ms = 'goal';
        if (h && !(g.t >= h.t0 && g.t < h.t1)) b.classList.add('out');
        if (this.watchTo) {
          b.type = 'button';
          b.title = `Goal at ${clock(g.t)} in the video: watch it`;
          b.setAttribute('aria-label', `Watch ${n.name}'s goal, ${min}`);
          b.addEventListener('click', () => this.watchGoal(goals, k));
        } else b.title = `Goal at ${clock(g.t)} in the video`;
        return b;
      }));
    }
    // the score: the match state's goals; a Segment run (no match state) has none
    if (intel) {
      const s = scoreOf(goals), key = `${s.A}-${s.B}`;
      if (E.result.dataset.score !== key) {
        E.result.dataset.score = key;
        E.result.classList.remove('vs');
        E.result.replaceChildren(el('b', null, String(s.A)), el('span', null, NDASH), el('b', null, String(s.B)));
      }
      // the names come with the first answer, after the score was first drawn
      E.result.setAttribute('aria-label', `Score: ${teamName(this.teams, 'A').name} ${s.A}, ${teamName(this.teams, 'B').name} ${s.B}`);
    } else if (E.result.dataset.score !== 'vs') {
      E.result.dataset.score = 'vs';
      E.result.classList.add('vs');
      E.result.replaceChildren(el('span', null, 'vs'));
      E.result.setAttribute('aria-label', 'No score: a segment of the match');
    }
    const x = this.extent(), parts = [];
    if (intel && hs.length > 1) { const ht = scoreOf(goals, hs[1].t0); parts.push(`HT ${ht.A}${NDASH}${ht.B}`); }
    const what = h ? capital(h.name) : this.isMatch() ? 'Full match' : 'Analysed segment';
    parts.push(x ? `${what} ${MDOT} ${clock(x.t0)}${NDASH}${clock(x.t1)}` : what);
    setText(E.when, parts.join(`  ${MDOT}  `));
    // Match / 1st half / 2nd half
    const opts = hs.length ? [['match', 'Match']].concat(hs.map((x2, k) => [`half:${k}`, hs.length === 2 ? (k ? '2nd half' : '1st half') : capital(x2.name)])) : [];
    const key = JSON.stringify(opts);
    if (key !== this.rangeKey) {
      this.rangeKey = key;
      E.range.replaceChildren(...opts.map(([value, label]) => {
        const b = el('button', null, label);
        b.type = 'button'; b.dataset.range = value;
        b.addEventListener('click', () => this.setFilter(value));
        return b;
      }));
    }
    E.range.hidden = !opts.length;
    for (const b of E.range.children || []) if (b.dataset) b.setAttribute('aria-pressed', String(b.dataset.range === this.filter));
  }

  sectionState(S, st, info, words) {
    // the section's line: working it out (a build's progress), the button that starts it, the reason it failed
    const box = S.state, nodes = [];
    const key = JSON.stringify([st, info.error || null, !!info.posting, !!info.waiting]);
    if (st === 'building' && S.buildEl && S.buildEl.card.parentElement === box && S.stateKey === key) { this.fillBuild(S.buildEl, info); return; }
    if (key === S.stateKey) return;
    S.stateKey = key;
    S.buildEl = null;
    const line = (text, cls) => { const p = el('p', 'ps-msg' + (cls ? ' ' + cls : '')); p.append(el('i'), el('span', null, text)); return p; };
    if (st === 'loading') nodes.push(line(words.busy, 'busy'));
    else if (st === 'segment') nodes.push(line(words.segment, 'off'));
    else if (st === 'building') {
      const card = el('div', 'ps-build ms-build'), text = el('div', 'ps-build-text'), stage = el('span'), bar = el('progress'), pct = el('b', 'ps-build-pct');
      card.dataset.ms = 'building';
      text.append(el('b', null, words.build), stage);
      bar.max = 1; bar.setAttribute('aria-label', `${words.build}: progress`);
      card.append(scanArt(), text, bar, pct);
      S.buildEl = {card, stage, bar, pct};
      this.fillBuild(S.buildEl, info);
      nodes.push(card);
    } else if (st === 'missing' || st === 'needs-state') {
      const card = el('div', 'ps-build ms-build'), text = el('div', 'ps-build-text');
      card.dataset.ms = st;
      text.append(el('b', null, st === 'needs-state' ? words.needsState : words.missing));
      if (info.error) text.append(el('span', 'ps-build-error', sentence(info.error)));
      const go = el('button', 'primary', info.posting ? `Starting${ELLIPSIS}` : words.start);
      go.type = 'button'; go.dataset.ms = 'build'; go.disabled = !!info.posting || !this.isMatch();
      go.addEventListener('click', () => words.onStart());
      card.append(text, go);
      nodes.push(card);
    } else if (st === 'error') {
      const p = line(info.error || words.failed, 'error');
      p.dataset.ms = 'error';
      const retry = el('button', null, info.posting ? `Starting${ELLIPSIS}` : 'Try again');
      retry.type = 'button'; retry.dataset.ms = 'retry'; retry.disabled = !!info.posting;
      retry.addEventListener('click', () => words.onRetry());
      p.append(retry);
      nodes.push(p);
    }
    box.replaceChildren(...nodes);
    box.hidden = !nodes.length;
  }
  fillBuild(b, info) {
    const p = finite(info.progress) ? clamp(info.progress, 0, 1) : 0, words = info.stage ? capital(sentence(info.stage)) : 'Starting.', pct = `${Math.round(p * 100)}%`;
    setText(b.stage, words);
    b.bar.value = p;
    setText(b.pct, pct);
  }
  stateOf(s) { return s.state === 'idle' || (s.loading && s.state !== 'ready' && s.state !== 'building') ? 'loading' : s.state; }

  // ---------- the rows ----------
  rowsInto(box, list, prefix) {
    // keyed rows: made once, then updated in place, so that a bar glides from the old split to the new one
    const nodes = list.map((spec) => {
      const id = `${prefix}:${spec.key}`;
      let r = this.rowEls.get(id);
      if (!r) { r = this.makeRow(spec); this.rowEls.set(id, r); }
      this.fillRow(r, spec);
      return r.root;
    });
    const now = box.children || [];
    if (now.length !== nodes.length || nodes.some((n, k) => now[k] !== n)) box.replaceChildren(...nodes);
  }
  makeRow(spec) {
    const root = el('div', 'ms-row'), va = el('span', 'ms-val a'), lab = el('span', 'ms-lab'), vb = el('span', 'ms-val b');
    const name = el('b'), sub = el('small'), bar = el('span', 'ms-bar'), ia = el('i', 'a'), ib = el('i', 'b'), extra = el('span', 'ms-extra');
    lab.append(name, sub);
    ia.style.flexGrow = '1'; ib.style.flexGrow = '1';   // the first split glides out from the middle
    bar.append(ia, ib);
    bar.setAttribute('aria-hidden', 'true');
    root.dataset.row = spec.key;
    root.setAttribute('role', 'group');
    root.append(va, lab, vb, bar, extra);
    return {root, va, vb, name, sub, bar, ia, ib, extra, keys: {}, fresh: true, drawKey: null};
  }
  fillRow(r, spec) {
    setText(r.name, spec.label);
    setText(r.sub, spec.sub || '');
    r.sub.hidden = !spec.sub;
    r.root.title = spec.title || '';
    for (const side of ['a', 'b']) this.fillValue(r, side, spec);
    const lead = spec.neutral || spec.kind === 'text' ? null : leader(spec.a, spec.b);
    r.root.dataset.lead = lead || '';
    r.root.dataset.kind = spec.kind || 'bar';
    r.root.classList.toggle('neutral', !!spec.neutral);
    r.root.classList.toggle('muted', !!spec.muted);
    const names = [teamName(this.teams, 'A').name, teamName(this.teams, 'B').name];
    r.root.setAttribute('aria-label', `${spec.label}: ${names[0]} ${this.valueText(spec, 'a')}, ${names[1]} ${this.valueText(spec, 'b')}`);
    const kind = spec.kind || 'bar';
    r.bar.hidden = kind !== 'bar';
    r.extra.hidden = !spec.draw;
    if (spec.draw) {
      if (r.drawKey !== spec.drawKey) { r.drawKey = spec.drawKey; r.extra.replaceChildren(spec.draw()); }
    } else if (r.drawKey !== null) { r.drawKey = null; r.extra.replaceChildren(); }
    if (kind !== 'bar') return;
    const col = this.colours(), sp = finite(spec.a) && finite(spec.b) ? split(spec.a, spec.b) : {a: 0, b: 0};
    r.ia.style.background = col.A; r.ib.style.background = col.B;
    r.bar.classList.toggle('empty', !(sp.a + sp.b));
    const set = () => { r.ia.style.flexGrow = String(r2(sp.a)); r.ib.style.flexGrow = String(r2(sp.b)); };
    if (r.fresh) { r.fresh = false; later(set); } else set();
  }
  valueText(spec, side) {
    const t = spec[`t${side}`];
    if (t !== undefined && t !== null) return String(t);
    const v = spec[side];
    return finite(v) ? String(Math.round(v * 10) / 10) : NDASH;
  }
  fillValue(r, side, spec) {
    const cell = side === 'a' ? r.va : r.vb, text = this.valueText(spec, side), note = spec[`n${side}`] || '';
    const go = spec[`g${side}`] || null, title = spec[`h${side}`] || '';
    const key = JSON.stringify([text, note, title, !!go]);
    if (r.keys[side] === key && !go) return;
    r.keys[side] = key;
    const v = go ? el('button', 'ms-go', text) : el('b', null, text);
    if (go) { v.type = 'button'; v.dataset.ms = `watch-${spec.key}`; v.addEventListener('click', go); }
    if (title) v.title = title;
    cell.replaceChildren(...(note ? [v, el('small', null, note)] : [v]));
  }
  mapsInto(box, key, make) {
    // a pair of maps (Team A, the middle, Team B), drawn again only when what they show changed
    if (this.drawn.get(box) === key) return;
    this.drawn.set(box, key);
    box.replaceChildren(...make());
  }
  figure(team, svgNode, caption, cls) {
    const f = el('figure', `ms-map ${team.toLowerCase()}${cls ? ' ' + cls : ''}`);
    f.dataset.team = team;
    f.append(svgNode);
    if (caption) {
      // a formation names its team (shown on a narrow screen, where the two pitches stack instead of facing each other)
      const c = el('figcaption');
      if (cls === 'ms-form') c.append(el('b', 'ms-map-team', `${teamName(this.teams, team).name} ${MDOT} `));
      c.append(textNode(caption));
      f.append(c);
    }
    return f;
  }

  // ---------- ball possession ----------
  block() {
    // the estimate of the range shown: the match's or a half's (matched by its bounds)
    const e = this.estimate(), h = this.half();
    if (!e) return null;
    if (!h) return e.match || null;
    return (Array.isArray(e.halves) ? e.halves : []).find((x) => x && finite(x.t0) && finite(x.t1) && Math.abs(x.t0 - h.t0) < .01 && Math.abs(x.t1 - h.t1) < .01) || null;
  }
  renderPossession() {
    const P = this.el.sec.possession, s = this.poss, st = this.stateOf(s);
    this.sectionState(P, st, s, {busy: `Working out possession${ELLIPSIS}`, build: 'Working out possession', failed: 'Possession could not be worked out.',
                                 missing: 'Possession has not been worked out for this match yet.', needsState: 'Possession needs the match state first.',
                                 start: 'Work out possession', onStart: () => this.startBuild('poss'), onRetry: () => this.retry('poss')});
    const e = this.estimate(), b = this.block(), ready = st === 'ready' && !!e;
    P.body.hidden = !ready;
    if (!ready) { P.chip.hidden = true; return; }
    const col = this.colours(), S = b && b.shares, ok = !!S && S.insufficient !== true && !!S.whole && !!S.percent
      && ['A', 'B', 'neither'].every((k) => finite(S.whole[k]) && finite(S.percent[k]));
    // the hero: A | contested | B, as wide as their shares
    P.chip.hidden = !ok;
    if (ok) { setText(P.chip, LEVEL_TEXT[S.level] || 'Estimate'); P.chip.dataset.level = S.level || ''; P.chip.title = e.method || ''; }
    setText(P.heroA, ok ? `${S.whole.A}%` : NDASH); setText(P.heroB, ok ? `${S.whole.B}%` : NDASH);
    P.hero.dataset.lead = ok ? leader(S.percent.A, S.percent.B) || '' : '';
    setText(P.heroSub, ok ? `Contested ${S.whole.neither}%` : 'Not enough in-play time to estimate possession');
    P.hero.title = ok ? `Every second in play goes to a team or to neither (a duel or a loose ball): ${percent(S.percent.A)} ${MDOT} ${percent(S.percent.neither)} ${MDOT} ${percent(S.percent.B)}; the tracking resolved ${percent(100 * (S.resolved || 0))} of it, the rest is estimated from the play around it.` : '';
    P.segA.style.background = col.A; P.segN.style.background = NEUTRAL; P.segB.style.background = col.B;
    P.heroBar.classList.toggle('empty', !ok);
    const set = () => {
      P.segA.style.flexGrow = ok ? String(S.percent.A) : '0';
      P.segN.style.flexGrow = ok ? String(S.percent.neither) : '0';
      P.segB.style.flexGrow = ok ? String(S.percent.B) : '0';
    };
    if (P.heroFresh) { P.heroFresh = false; later(set); } else set();
    // possession by 15 minutes, the goals pinned on it
    const h = this.half(), periods = (Array.isArray(e.periods) ? e.periods : []).filter((p) => p && finite(p.t0) && finite(p.t1) && p.t1 > p.t0
      && (!h || (p.t0 >= h.t0 - .01 && p.t0 < h.t1)));
    P.flowBox.hidden = !periods.length || !b;
    if (periods.length && b) {
      const goals = goalsOf(this.intel()), width = Math.round(clamp(P.flow.clientWidth || 860, 320, 1400));
      this.mapsInto(P.flow, JSON.stringify(['flow', periods.map((p) => [p.t0, p.t1, p.shares && p.shares.whole]), goals.map((g) => [g.t, g.team]), col, width]),
                    () => [this.flowChart(periods, goals, width)]);
    }
    // the rows
    const rows = [], dirs = e.directions !== false, T = b && b.turnovers, won = T && T.won, sp = b && b.spells, terr = b && b.territory;
    if (dirs && won && won.A && won.B) {
      const sure = (k) => (won[k].confirmed && finite(won[k].confirmed.total) ? won[k].confirmed.total : null);
      const both = sure('A') !== null && sure('B') !== null;
      rows.push({key: 'won', label: 'Ball won', a: count(won.A.total), b: count(won.B.total),
                 sub: both ? `confirmed ${sure('A')} ${MDOT} ${sure('B')}` : '',
                 title: 'Changes of possession each team won. Confirmed: the last touch of the team that lost the ball and the first control of the team that won it were both seen, within 5 seconds; the others are inferred from the tracking.'});
      rows.push({key: 'high', label: 'Ball won in the attacking third', a: count(won.A.attacking), b: count(won.B.attacking),
                 title: 'Changes of possession won in the third of the pitch the team attacks (a high regain).'});
    }
    if (sp && sp.A && sp.B) {
      const longest = (k) => (Array.isArray(sp[k].longest) ? sp[k].longest : []).filter((x) => x && finite(x.t0) && finite(x.t1) && finite(x.seconds))[0] || null;
      const la = longest('A'), lb = longest('B');
      rows.push({key: 'spells', label: 'Possession spells', a: count(sp.A.count), b: count(sp.B.count), title: 'Spells of possession: the ball kept by one team, a gap under 3 s not breaking it.'});
      rows.push({key: 'mean', label: 'Average spell', a: sp.A.meanSeconds, b: sp.B.meanSeconds, ta: brief(sp.A.meanSeconds), tb: brief(sp.B.meanSeconds)});
      rows.push({key: 'sustained', label: 'Spells of 15 s or more', a: count(sp.A.sustained), b: count(sp.B.sustained)});
      rows.push({key: 'longest', label: 'Longest spell', a: la ? la.seconds : null, b: lb ? lb.seconds : null, ta: la ? brief(la.seconds) : NDASH, tb: lb ? brief(lb.seconds) : NDASH,
                 ga: la && this.watchTo ? () => this.watchSpell('A', la) : null, gb: lb && this.watchTo ? () => this.watchSpell('B', lb) : null,
                 ha: la ? `From ${clock(la.t0)}: watch it` : '', hb: lb ? `From ${clock(lb.t0)}: watch it` : ''});
    }
    if (dirs && terr && terr.tilt && finite(terr.tilt.A) && finite(terr.tilt.B)) {
      const [ta, tb] = pair(100 * terr.tilt.A);
      rows.push({key: 'tilt', label: 'Field tilt', sub: 'share of the possession in a final third', a: terr.tilt.A, b: terr.tilt.B, ta, tb,
                 title: 'Of the time either team had the ball in its attacking third, each team\'s share.'});
    }
    this.rowsInto(P.rows, rows, 'poss');
    // where each team had the ball, by thirds
    const zones = dirs && terr && (terr.A || terr.B);
    P.maps.hidden = !zones;
    if (zones) {
      this.mapsInto(P.maps, JSON.stringify(['zones', terr.A && terr.A.share, terr.B && terr.B.share, col]), () => [
        this.figure('A', this.zoneMap('A', terr), null),
        this.mapsMid('Where they had the ball', 'Each team attacks up the pitch: its own third at the bottom, the third it attacks at the top. Time with the ball\'s place unknown is left out.'),
        this.figure('B', this.zoneMap('B', terr), null)]);
    }
    const notes = [];
    if (ok) notes.push(`${span(S.live)} of play ${MDOT} the tracking resolved ${percent(100 * (S.resolved || 0))} of it; the rest is estimated from the play around it.`);
    if (!dirs) notes.push('The attacking directions are not known, so the thirds and the ball won by third are not shown.');
    setText(P.foot, notes.join(' '));
    P.foot.hidden = !notes.length;
  }
  mapsMid(title, text, extra) {
    const mid = el('div', 'ms-map-mid');
    mid.append(el('span', 'ms-kicker', title));
    if (extra) mid.append(extra);
    if (text) mid.append(el('p', null, text));
    return mid;
  }
  zoneMap(team, terr) {
    const P = pitchSvg(PITCH, false, ''), col = this.colours()[team], z = terr[team] && terr[team].share, name = teamName(this.teams, team).name;
    if (!z) {
      P.over.append(svg('text', {x: r2(P.W / 2), y: r2(P.L / 2), class: 'ms-map-none'}, 'No place known'));
      P.root.setAttribute('aria-label', `${name}: not enough of its possession has a known place`);
      return P.root;
    }
    const max = Math.max(...ZONES.map(([k]) => count(z[k]))) || 1, said = [];
    ZONES.forEach(([k, label], i) => {
      const v = count(z[k]), y = i * P.L / 3;
      P.under.append(svg('rect', {x: 0, y: r2(y), width: P.W, height: r2(P.L / 3), fill: col, 'fill-opacity': r2(.07 + .58 * v / max), class: 'ms-zone'}));
      P.over.append(svg('text', {x: r2(P.W / 2), y: r2(y + P.L / 6), class: 'ms-zone-pct'}, percent(100 * v)));
      said.push(`${label} ${percent(100 * v)}`);
    });
    for (const y of [P.L / 3, 2 * P.L / 3]) P.over.append(svg('line', {x1: 0, y1: r2(y), x2: P.W, y2: r2(y), class: 'ms-third'}));
    P.root.setAttribute('aria-label', `${name}, where it had the ball: ${said.join(', ')}`);
    return P.root;
  }
  flowChart(periods, goals, width) {
    // Team A's share of each 15-minute period up from the middle line, Team B's down; the halves apart; the goals
    // pinned on the scorer's side
    const col = this.colours(), H = 168, mid = 82, amp = 50, pad = 14, gap = 30;
    const groups = [];
    for (const p of periods.slice().sort((x, y) => x.t0 - y.t0)) {
      const last = groups[groups.length - 1];
      if (last && last.half === p.half) last.list.push(p); else groups.push({half: p.half, list: [p]});
    }
    for (const g of groups) { g.t0 = g.list[0].t0; g.t1 = g.list[g.list.length - 1].t1; }
    const total = groups.reduce((s, g) => s + (g.t1 - g.t0), 0) || 1, room = width - 2 * pad - gap * (groups.length - 1);
    let x = pad;
    for (const g of groups) { g.x0 = x; g.w = room * (g.t1 - g.t0) / total; x += g.w + gap; }
    const X = (t) => { const g = groups.find((q) => t >= q.t0 - .01 && t <= q.t1 + .01); return g ? g.x0 + g.w * (t - g.t0) / (g.t1 - g.t0) : null; };
    const root = svg('svg', {viewBox: `0 0 ${width} ${H}`, class: 'ms-flow-svg', role: 'img', width: String(width), height: String(H)});
    const names = [teamName(this.teams, 'A').name, teamName(this.teams, 'B').name], said = [];
    for (const g of groups) {
      root.append(svg('line', {x1: r2(g.x0), y1: mid, x2: r2(g.x0 + g.w), y2: mid, class: 'ms-axis'}));
      for (const p of g.list) {
        const S = p.shares || {}, ok = S.insufficient !== true && S.whole && finite(S.whole.A) && finite(S.whole.B);
        const x0 = X(p.t0) + 2, x1 = X(p.t1) - 2, w = Math.max(2, x1 - x0), label = `${p.from}'${NDASH}${p.to}'${p.plus ? '+' : ''}`;
        const cell = svg('g', {class: 'ms-period'});
        if (ok) {
          const ha = amp * S.whole.A / 100, hb = amp * S.whole.B / 100;
          cell.append(svg('rect', {x: r2(x0), y: r2(mid - 1 - ha), width: r2(w), height: r2(ha), rx: 2, fill: col.A}),
                      svg('rect', {x: r2(x0), y: mid + 1, width: r2(w), height: r2(hb), rx: 2, fill: col.B}),
                      svg('text', {x: r2(x0 + w / 2), y: r2(mid - 6 - ha), class: 'ms-flow-pct'}, `${S.whole.A}%`),
                      svg('text', {x: r2(x0 + w / 2), y: r2(mid + 14 + hb), class: 'ms-flow-pct'}, `${S.whole.B}%`));
          cell.append(svg('title', null, `${label}: ${names[0]} ${S.whole.A}%, contested ${count(S.whole.neither)}%, ${names[1]} ${S.whole.B}%`));
          said.push(`${label} ${S.whole.A} to ${S.whole.B}`);
        } else {
          cell.append(svg('rect', {x: r2(x0), y: mid - 10, width: r2(w), height: 20, rx: 2, class: 'ms-flow-none'}),
                      svg('title', null, `${label}: not enough play to estimate`));
        }
        cell.append(svg('text', {x: r2(x0), y: H - 3, class: 'ms-flow-min'}, `${p.from}'`));
        root.append(cell);
      }
      const end = g.list[g.list.length - 1];
      root.append(svg('text', {x: r2(g.x0 + g.w), y: H - 3, class: 'ms-flow-min end'}, `${end.to}'${end.plus ? '+' : ''}`));
    }
    for (let k = 1; k < groups.length; k++) root.append(svg('text', {x: r2(groups[k].x0 - gap / 2), y: mid + 4, class: 'ms-flow-ht'}, 'HT'));
    for (const g of goals) {
      const gx = X(g.t);
      if (gx === null) continue;
      const up = g.team === 'A', y = up ? 7 : H - 22;
      const pin = svg('g', {class: 'ms-pin'});
      pin.append(svg('line', {x1: r2(gx), y1: up ? y + 5 : mid + 1, x2: r2(gx), y2: up ? mid - 1 : y - 5, stroke: col[g.team]}),
                 svg('circle', {cx: r2(gx), cy: y, r: 5, fill: col[g.team]}),
                 svg('title', null, `Goal: ${g.team === 'A' ? names[0] : names[1]}, ${clock(g.t)} in the video`));
      root.append(pin);
    }
    root.setAttribute('aria-label', `Possession by 15 minutes, ${names[0]} to ${names[1]}: ${said.join('; ')}`);
    return root;
  }

  // ---------- attacking ----------
  renderAttacking() {
    const A = this.el.sec.attacking, s = this.att, st = this.stateOf(s), AS = global.AttackingStats;
    this.sectionState(A, st, s, {busy: `Working out attacking play${ELLIPSIS}`, build: 'Working out attacking play', failed: 'Attacking play could not be worked out.',
                                 segment: SEGMENT_ATT, missing: 'Attacking play has not been worked out for this match yet.',
                                 needsState: 'Attacking play needs the match state first.', start: 'Work out attacking play',
                                 onStart: () => this.startBuild('att'), onRetry: () => this.retry('att')});
    const ready = st === 'ready' && !!s.data && !!AS;
    A.body.hidden = !ready;
    A.chip.hidden = true;
    if (!ready) return;
    const x = s.data.analysis, checks = AS.readChecks(s.data.checks), h = this.half(), bounds = h ? {t0: h.t0, t1: h.t1} : null, c = AS.tally(x, bounds, checks);
    const pct = (v) => (finite(v) ? `${Math.round(100 * v)}%` : NDASH), xgT = (v) => (finite(v) ? v.toFixed(2) : NDASH);
    const rows = [
      {key: 'shots', label: 'Shots', a: c.A.shots, b: c.B.shots, title: 'Goals, shots confirmed by what happened next, and possible shots you marked as shots'},
      {key: 'target', label: 'Shots on target', a: c.A.onTarget, b: c.B.onTarget, title: 'Goals and shots the keeper saved'}];
    if (finite(c.A.xg) || finite(c.B.xg)) {
      rows.push({key: 'xg', label: AS.XG_LABEL || 'PitchIQ estimated xG', a: c.A.xg, b: c.B.xg, ta: xgT(c.A.xg), tb: xgT(c.B.xg),
                 title: 'The sum of the counted shots\' chances of being scored, as PitchIQ estimates them (see How this is counted in Attacking): not an Opta or StatsBomb value.'});
    }
    if (finite(c.A.offTarget) && finite(c.B.offTarget)) {
      rows.push({key: 'accuracy', label: 'Shot accuracy', sub: 'on target of all shots', a: c.A.accuracy, b: c.B.accuracy, ta: pct(c.A.accuracy), tb: pct(c.B.accuracy),
                 na: finite(c.A.accuracyExBlocked) && c.A.blocked ? `${pct(c.A.accuracyExBlocked)} not counting blocked` : '',
                 nb: finite(c.B.accuracyExBlocked) && c.B.blocked ? `${pct(c.B.accuracyExBlocked)} not counting blocked` : '',
                 title: 'Shots on target (goals included) of all shots; below, of the shots that were not blocked'},
                {key: 'off', label: 'Shots off target', a: c.A.offTarget, b: c.B.offTarget, title: 'Wide or over'},
                {key: 'blocked', label: 'Shots blocked', a: c.A.blocked, b: c.B.blocked, title: 'An outfield player stopped the shot before it reached the goal'});
      // a counted shot whose end was not seen gets its own row, so that the outcomes add up to the shots
      if ((c.A.unclear || 0) + (c.B.unclear || 0) > 0) {
        rows.push({key: 'unclear', label: 'Outcome not seen', a: c.A.unclear || 0, b: c.B.unclear || 0, neutral: true,
                   title: 'Counted shots whose end the camera or the tracker did not show: with these, on target + off target + blocked add up to the shots'});
      }
    }
    rows.push({key: 'box', label: 'Shots from inside the box', a: c.A.inBox, b: c.B.inBox},
              {key: 'corners', label: 'Corners', a: c.A.corners, b: c.B.corners});
    if (Array.isArray(x.keyPasses)) {
      rows.push({key: 'keyPasses', label: 'Key passes', a: c.A.keyPasses, b: c.B.keyPasses,
                 title: 'The last pass before a counted shot that did not score; an assist (before a goal) is not among them'});
    }
    if (Array.isArray(x.offsides)) {
      rows.push({key: 'offsides', label: 'Offsides', sub: 'estimated, not the referee\'s call', a: c.A.offsides, b: c.B.offsides,
                 na: c.A.offsidesPossible ? `+${c.A.offsidesPossible} possible` : '', nb: c.B.offsidesPossible ? `+${c.B.offsidesPossible} possible` : '',
                 title: 'From the tracked positions at the pass: counted when play stopped and the other team restarted near the place'});
    }
    rows.push({key: 'third', label: 'Final-third entries', a: c.A.third.total, b: c.B.third.total, title: 'The ball carried or passed into the final third by the team, as seen'},
              {key: 'boxIn', label: 'Penalty-area entries', a: c.A.box.total, b: c.B.box.total});
    if (c.A.toCheck + c.B.toCheck) {
      rows.push({key: 'check', label: 'Possible shots to check', sub: 'not in the counts until you mark them', a: c.A.toCheck, b: c.B.toCheck, muted: true, neutral: true,
                 title: 'Strikes towards goal that may have been shots: watch each one in Attacking and mark it Shot or Not a shot.'});
    }
    this.rowsInto(A.rows, rows, 'att');
    const pitch = pitchOf(x.pitch), lists = {};
    for (const t of ['A', 'B']) lists[t] = (x.shots || []).filter((q) => q && q.team === t && (!bounds || (finite(q.t) && q.t >= bounds.t0 && q.t < bounds.t1)) && AS.counted(q, checks)).sort((p, q) => p.t - q.t);
    const col = this.colours();
    this.mapsInto(A.maps, JSON.stringify(['shots', lists.A.map((q) => [q.t, q.depth, q.lateral, q.outcome, q.xg]), lists.B.map((q) => [q.t, q.depth, q.lateral, q.outcome, q.xg]),
                                          ['A', 'B'].map((t) => [c[t].third.left, c[t].third.centre, c[t].third.right]), col, !!this.watchTo]), () => {
      const key = el('div', 'ms-key');
      for (const [k, label] of MARKS) { const sItem = el('span'), m = el('i', `ms-mark ${k.replace('_', '-')}`); sItem.append(m, textNode(label)); key.append(sItem); }
      if ([...lists.A, ...lists.B].some((q) => finite(q.xg))) key.append(el('span', 'ms-key-note', `Size: ${AS.XG_LABEL || 'PitchIQ estimated xG'}`));
      return [this.figure('A', this.shotMap('A', lists.A, pitch, c.A.third), this.mapCaption(lists.A, c.A)),
              this.mapsMid('Shots and entries', 'Each team attacks up the pitch. The arrows count its entries into the final third by channel, as it faces the goal it attacks; a shot opens its clip.', key),
              this.figure('B', this.shotMap('B', lists.B, pitch, c.B.third), this.mapCaption(lists.B, c.B))];
    });
    const cov = x.coverage || {};
    setText(A.foot, finite(cov.tracked)
      ? `Counts are of what the camera and the tracker saw: the ball was tracked for ${Math.round(cov.tracked * 100)}% of the time in play, so the real numbers can be higher.`
      : 'Counts are of what the camera and the tracker saw, so the real numbers can be higher.');
  }
  mapCaption(list, c) {
    const unplaced = list.filter((q) => !finite(q.depth) || !finite(q.lateral)).length;
    return `${c.shots} ${c.shots === 1 ? 'shot' : 'shots'}${unplaced ? ` (${unplaced} not on the map: the strike was not seen)` : ''}`;
  }
  shotMap(team, list, pitch, third) {
    const P = pitchSvg(pitch, true, ''), col = this.colours()[team], L = P.L, W = P.W, name = teamName(this.teams, team).name;
    P.under.append(svg('line', {x1: 0, y1: r2(L / 3), x2: W, y2: r2(L / 3), class: 'ms-third'}));
    // entries into the final third, one arrow per channel (the team's own left on the left)
    const lanes = [['left', W / 6], ['centre', W / 2], ['right', 5 * W / 6]], most = Math.max(1, ...lanes.map(([k]) => count(third && third[k])));
    if (third && third.total) {
      for (const [k, cx] of lanes) {
        const n = count(third[k]), y0 = L / 3 + 14, y1 = L / 3 + 1.5, op = n ? r2(.35 + .65 * n / most) : .18;
        const g = svg('g', {class: 'ms-lane', opacity: op});
        g.append(svg('line', {x1: r2(cx), y1: r2(y0), x2: r2(cx), y2: r2(y1 + 2.6), stroke: col}),
                 svg('path', {d: `M ${r2(cx - 2.2)} ${r2(y1 + 3)} L ${r2(cx)} ${r2(y1)} L ${r2(cx + 2.2)} ${r2(y1 + 3)} Z`, fill: col}),
                 svg('text', {x: r2(cx + 2.8), y: r2(y0 - 3), class: 'ms-lane-n'}, String(n)),
                 svg('title', null, `${capital(k)} channel: ${n} ${n === 1 ? 'entry' : 'entries'} into the final third`));
        P.over.append(g);
      }
    }
    // the counted shots: Team A's and Team B's alike attacking up (depth from the team's own goal, lateral to its left)
    list.forEach((q, k) => {
      if (!finite(q.depth) || !finite(q.lateral)) return;
      const x = clamp(W / 2 - q.lateral, 0, W), y = clamp(L - q.depth, 0, L / 2), g = svg('g', {class: `ms-shot ${String(q.outcome || 'unclear').replace('_', '-')}`});
      const AS = global.AttackingStats, f = AS && AS.xgScale ? AS.xgScale(q.xg) : 1, h = 1.4 * f;   // the size says the shot's xG
      if (q.outcome === 'goal') g.append(svg('circle', {cx: r2(x), cy: r2(y), r: r2(2 * f + .9), class: 'ring'}), svg('circle', {cx: r2(x), cy: r2(y), r: r2(2 * f), fill: col}));
      else if (q.outcome === 'saved') g.append(svg('circle', {cx: r2(x), cy: r2(y), r: r2(1.7 * f), fill: col}));
      else if (q.outcome === 'off_target') g.append(svg('circle', {cx: r2(x), cy: r2(y), r: r2(1.5 * f), fill: 'none', stroke: col, class: 'hollow'}));
      else if (q.outcome === 'blocked') g.append(svg('path', {d: `M ${r2(x - h)} ${r2(y - h)} L ${r2(x + h)} ${r2(y + h)} M ${r2(x + h)} ${r2(y - h)} L ${r2(x - h)} ${r2(y + h)}`, stroke: col, class: 'cross'}));
      else g.append(svg('circle', {cx: r2(x), cy: r2(y), r: r2(1.1 * f), fill: col, 'fill-opacity': .6}));
      g.append(svg('circle', {cx: r2(x), cy: r2(y), r: 3.6, class: 'hit'}));
      g.append(svg('title', null, `${clock(q.t)} ${MDOT} ${AS ? AS.shotText(q) : (q.outcome || 'Shot')}${this.watchTo ? ' (click to watch)' : ''}`));
      if (this.watchTo) { g.setAttribute('tabindex', '0'); g.setAttribute('role', 'button'); g.addEventListener('click', () => this.watchShot(list, k)); g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this.watchShot(list, k); } }); }
      P.over.append(g);
    });
    P.root.setAttribute('aria-label', `${name}: ${list.length} counted ${list.length === 1 ? 'shot' : 'shots'} and the entries into the final third by channel`);
    return P.root;
  }

  // ---------- team shape ----------
  renderShape() {
    const S = this.el.sec.shape, r = this.shapeRange(), key = (t) => this.shapeKey(t, r);
    const a = this.shapes.get(key('A')), b = this.shapes.get(key('B'));
    const ready = !!(a && b && a.state === 'ready' && b.state === 'ready'), failed = [a, b].find((s) => s && s.state === 'error');
    if (ready) this.shapeShown = {A: a.data, B: b.data};
    const shown = ready ? this.shapeShown : failed ? null : this.shapeShown;
    const st = ready ? 'ready' : failed ? 'error' : shown ? 'ready' : 'loading';
    this.sectionState(S, st, {error: failed ? failed.error : null}, {busy: `Working out the team shape${ELLIPSIS}`, failed: 'The team shape could not be worked out.', onRetry: () => this.retryShapes()});
    S.body.hidden = !shown;
    S.body.classList.toggle('ms-wait', !ready && !!shown);
    S.chip.hidden = true;
    if (!shown) return;
    const R = shown, ph = (t) => (R[t].formation && R[t].formation.phases) || {}, waiting = this.phasesWaiting(R.A) || this.phasesWaiting(R.B);
    const shapeOf = (t, p) => { const x = ph(t)[p]; return x && x.formation ? x : null; };
    const fText = (x) => (!x ? NDASH : x.confidence === 'ambiguous' && x.alternative ? `${x.formation} / ${x.alternative}` : x.formation);
    const fNote = (x) => (x && x.confidence && x.confidence !== 'clear' ? CONFIDENCE[x.confidence] || x.confidence : '');
    const forms = [];
    const any = ['A', 'B'].some((t) => ph(t).available);
    if (any || waiting) {
      for (const [p, label] of PHASES) {
        const fa = shapeOf('A', p), fb = shapeOf('B', p);
        forms.push({key: `f-${p}`, label: `Formation ${label.toLowerCase()}`, kind: 'text', ta: waiting && !fa ? ELLIPSIS : fText(fa), tb: waiting && !fb ? ELLIPSIS : fText(fb),
                    na: fNote(fa), nb: fNote(fb), sub: waiting ? 'waiting for the match\'s possession' : '',
                    title: 'The common formation closest to the team\'s average shape in this phase; clear, likely, rough or ambiguous say how well it fits.'});
      }
    } else {
      const main = (t) => {
        const periods = (R[t].formation.periods || []).filter((q) => q && q.label && finite(q.t0) && finite(q.t1));
        const time = new Map();
        for (const q of periods) time.set(q.label, (time.get(q.label) || 0) + (q.t1 - q.t0));
        let best = null;
        for (const [k, v] of time) if (!best || v > best[1]) best = [k, v];
        return best ? best[0] : NDASH;
      };
      forms.push({key: 'f-main', label: 'Formation', sub: 'the one held longest', kind: 'text', ta: main('A'), tb: main('B'),
                  title: (ph('A').reason || ph('B').reason || 'With and without the ball are not told apart here.')});
    }
    this.rowsInto(S.forms, forms, 'shape');
    // the formations on the pitch: the phase chosen in the middle
    const avail = ['A', 'B'].some((t) => shapeOf(t, this.phase));
    if (!avail && any) this.phase = PHASES.map(([p]) => p).find((p) => ['A', 'B'].some((t) => shapeOf(t, p))) || this.phase;
    const mapsOn = ['A', 'B'].some((t) => shapeOf(t, this.phase));
    S.maps.hidden = !mapsOn;
    if (mapsOn) {
      const col = this.colours(), shapes = {A: shapeOf('A', this.phase), B: shapeOf('B', this.phase)};
      const drawKey = JSON.stringify(['forms', this.phase, ['A', 'B'].map((t) => shapes[t] && [shapes[t].formation, shapes[t].placed, (shapes[t].roles || []).map((q) => [q.role, q.metres, q.player && q.player.display, q.player && q.player.share]), shapes[t].numbers]), col]);
      this.mapsInto(S.maps, drawKey, () => {
        const toggle = el('div', 'ms-seg ms-phase');
        toggle.setAttribute('role', 'group'); toggle.setAttribute('aria-label', 'Which phase');
        for (const [p, label] of PHASES) {
          const btn = el('button', null, label);
          btn.type = 'button'; btn.dataset.phase = p;
          btn.setAttribute('aria-pressed', String(p === this.phase));
          btn.disabled = !['A', 'B'].some((t) => shapeOf(t, p));
          btn.addEventListener('click', () => { if (this.phase !== p) { this.phase = p; this.renderShape(); } });
          toggle.append(btn);
        }
        return [this.figure('A', this.formationMap('A', shapes.A), this.formationCaption(shapes.A), 'ms-form'),
                this.mapsMid('Average positions', `Each role's average place, the team attacking up the pitch; a number is the player who held that role most${['A', 'B'].some((k) => shapes[k] && shapes[k].placed) ? '. The dashed line is the back line' : ''}.`, toggle),
                this.figure('B', this.formationMap('B', shapes.B), this.formationCaption(shapes.B), 'ms-form')];
      });
    }
    // the line, the width and the length
    const rows = [], line = (t) => { const ls = R[t].line && R[t].line.summary; return ls && ls.height && finite(ls.height.median) ? ls : null; };
    const la = line('A'), lb = line('B');
    if (la || lb) {
      const low = (ls) => (ls && finite(ls.measuredShare) && ls.measuredShare < LINE_LOW ? `measured ${percent(100 * ls.measuredShare)} of the time` : '');
      const va = la ? la.height.median : null, vb = lb ? lb.height.median : null, col = this.colours();
      rows.push({key: 'line', label: 'Defensive line height', sub: 'median, metres from its own goal', kind: 'gauge', neutral: true, a: va, b: vb, ta: metres(va), tb: metres(vb), na: low(la), nb: low(lb),
                 drawKey: JSON.stringify([va, vb, col]), draw: () => this.lineGauge(va, vb),
                 title: 'How far from its own goal the team\'s back line stood, when the back line was in view (the median over the time measured).'});
    }
    const wide = (t, k) => { const wd = R[t].widthDepth, agg = wd && wd[k]; return avgEnough(agg, R[t].range) ? agg.mean : null; };
    for (const [k, label, what] of [['width', 'Team width', 'touchline to touchline'], ['depth', 'Team length', 'back to front']]) {
      const va = wide('A', k), vb = wide('B', k), short = va === null || vb === null;
      rows.push({key: k, label, sub: short ? 'not enough of the team in view' : `average, ${what}`, a: va, b: vb, ta: metres(va), tb: metres(vb), neutral: true,
                 title: 'Averaged over the time enough of the team was in view (at least 10% of the range and 5 minutes, half the range when shorter).'});
    }
    this.rowsInto(S.rows, rows, 'shape2');
    const notes = [];
    if (waiting) notes.push('The formations with and without the ball are worked out from the match\'s possession, which is being worked out now; they follow by themselves.');
    notes.push('Average shapes and positions over the range, from the players the camera saw; a shape whose place on the pitch was not measured is drawn around the centre spot.');
    setText(S.foot, notes.join(' '));
  }
  formationCaption(x) {
    if (!x) return 'Not enough data';
    const parts = [x.formation];
    if (x.confidence && x.confidence !== 'clear') parts.push(CONFIDENCE[x.confidence] || x.confidence);
    if (!x.placed) parts.push('place on the pitch not measured');
    return parts.join(` ${MDOT} `);
  }
  formationMap(team, x) {
    const P = pitchSvg(PITCH, false, ''), col = this.colours()[team], name = teamName(this.teams, team).name;
    const roles = x && Array.isArray(x.roles) ? x.roles.filter((q) => q && Array.isArray(q.metres) && finite(q.metres[0]) && finite(q.metres[1])) : [];
    if (!roles.length) {
      P.over.append(svg('text', {x: r2(P.W / 2), y: r2(P.L / 2), class: 'ms-map-none'}, 'Not enough data'));
      P.root.setAttribute('aria-label', `${name}: not enough data for a formation`);
      return P.root;
    }
    const at = (q) => ({x: clamp(q.metres[1], 3, P.W - 3), y: clamp(P.L - q.metres[0], 3, P.L - 3)});
    // the back line (a shape placed on the pitch only)
    const n = x.numbers || {};
    if (x.placed && finite(n.backLine)) {
      const y = clamp(P.L - n.backLine, 0, P.L);
      P.under.append(svg('line', {x1: 0, y1: r2(y), x2: P.W, y2: r2(y), class: 'ms-backline', stroke: col}));
    }
    // the links between the players of a line, then the dots
    const byLine = new Map();
    for (const q of roles) { const k = finite(q.line) ? q.line : 0; if (!byLine.has(k)) byLine.set(k, []); byLine.get(k).push(q); }
    for (const list of byLine.values()) {
      const pts = list.map(at).sort((a, b) => a.x - b.x);
      if (pts.length > 1) P.under.append(svg('path', {d: pts.map((pt, i) => `${i ? 'L' : 'M'} ${r2(pt.x)} ${r2(pt.y)}`).join(' '), class: 'ms-link', stroke: col}));
    }
    const named = numbered(roles), said = [];
    for (const q of roles) {
      const pt = at(q), num = named.get(q) || '', who = q.player && q.player.display ? q.player : null;
      const g = svg('g', {class: 'ms-role'});
      g.append(svg('circle', {cx: r2(pt.x), cy: r2(pt.y), r: 2.7, fill: col}),
               svg('text', {x: r2(pt.x), y: r2(pt.y + .1), class: 'ms-num'}, q.role));
      if (num) g.append(svg('text', {x: r2(pt.x), y: r2(pt.y + 4.6), class: 'ms-role-name'}, num));
      g.append(svg('title', null, `${q.role}${who ? ` ${MDOT} most often ${who.display} (${percent(100 * (who.share || 0))} of the time)` : ''}`));
      P.over.append(g);
      said.push(q.role + (num ? ` number ${num}` : ''));
    }
    // framed on the team: a window of FORM_WINDOW metres of the pitch around its average shape (the same for both
    // teams and phases, so the shapes compare), the whole width shown
    const ys = roles.map((q) => at(q).y), cy = ys.reduce((s, v) => s + v, 0) / ys.length;
    const y0 = clamp(cy - FORM_WINDOW / 2, -3, P.L + 3 - FORM_WINDOW);
    P.root.setAttribute('viewBox', `-3 ${r2(y0)} ${P.W + 6} ${FORM_WINDOW}`);
    P.root.setAttribute('aria-label', `${name}, ${x.formation}: ${said.join(', ')}`);
    return P.root;
  }
  lineGauge(va, vb) {
    // a strip of pitch between Team A's goal (left) and Team B's (right) with each team's line at its height
    const L = PITCH.length, h = 14, col = this.colours();
    const root = svg('svg', {viewBox: `-4 -11 ${L + 8} ${h + 22}`, class: 'ms-gauge', role: 'img'});
    root.append(svg('rect', {x: 0, y: 0, width: L, height: h, rx: 1, class: 'ms-grass'}));
    const g = svg('g', {class: 'ms-lines'});
    g.append(svg('rect', {x: 0, y: 0, width: L, height: h}), svg('line', {x1: r2(L / 2), y1: 0, x2: r2(L / 2), y2: h}),
             svg('rect', {x: 0, y: r2(h * .2), width: 16.5, height: r2(h * .6)}), svg('rect', {x: r2(L - 16.5), y: r2(h * .2), width: 16.5, height: r2(h * .6)}));
    root.append(g);
    const names = [teamName(this.teams, 'A').name, teamName(this.teams, 'B').name];
    root.append(svg('text', {x: 0, y: h + 9, class: 'ms-gauge-end'}, `${names[0]}'s goal`), svg('text', {x: L, y: h + 9, class: 'ms-gauge-end b'}, `${names[1]}'s goal`));
    const mark = (team, v) => {
      if (!finite(v)) return;
      const x = team === 'A' ? clamp(v, 0, L) : clamp(L - v, 0, L);
      root.append(svg('line', {x1: r2(x), y1: -2, x2: r2(x), y2: h + 2, stroke: col[team], class: 'ms-gauge-line'}),
                  svg('text', {x: r2(x), y: -4, class: 'ms-gauge-v', fill: col[team]}, `${Math.round(v)} m`));
    };
    mark('A', va); mark('B', vb);
    root.setAttribute('aria-label', `Defensive lines: ${names[0]} ${metres(va)} from its goal, ${names[1]} ${metres(vb)} from its goal`);
    return root;
  }

  // ---------- the detailed categories and the clips ----------
  open(key) { if (this.openTo) this.openTo(DETAIL[key]); }
  back() { return this.showTo ? {label: 'Match stats', title: 'Back to the match stats', go: () => this.reveal()} : null; }
  reveal() { if (this.showTo) this.showTo(); return true; }
  watchGoal(goals, k) {
    const g = goals[k];
    if (!g || !this.watchTo) return false;
    this.watching = {kind: 'goal', list: goals, k};
    const team = teamName(this.teams, g.team).name, n = goals.length, w = {t0: Math.max(0, g.t - 12), t1: g.t + 4, key: g.t};
    const after = scoreOf(goals.slice(0, k + 1));
    return this.watchTo({moment: `goal-${g.t.toFixed(2)}`, start: 'leadup', seek: w.key, time: w.key, view: 'tracking', focus: [], window: w, nav: (d) => this.step(d),
                         chip: {title: `Goal ${MDOT} ${team}`, finding: `${minuteText(g.t, this.halves(), null)} ${MDOT} ${after.A}${NDASH}${after.B}`, badge: 'Goal', kind: 'positive',
                                when: clock(g.t), team, counter: n > 1 ? `${k + 1} of ${n}` : '', prev: k > 0, next: k < n - 1, note: '', details: []},
                         back: this.back()});
  }
  watchShot(list, k) {
    const q = list[k], AS = global.AttackingStats, w = q && AS ? AS.clipWindow(q) : null;
    if (!q || !w || !this.watchTo) return false;
    this.watching = {kind: 'shot', list, k};
    const team = teamName(this.teams, q.team).name, n = list.length, details = [];
    if (q.shooter && q.shooter.label) details.push(['Shot by', String(q.shooter.label)]);
    if (typeof q.evidence === 'string' && q.evidence) details.push(['Seen', q.evidence]);
    if (finite(q.xg)) details.push([AS.XG_LABEL || 'PitchIQ estimated xG', AS.xgBasis ? `${q.xg.toFixed(2)} (${AS.xgBasis(q)})` : q.xg.toFixed(2)]);
    return this.watchTo({moment: `shot-${finite(q.t) ? q.t.toFixed(2) : k}`, start: 'leadup', seek: w.key, time: w.key, view: 'tracking', focus: [], window: w, nav: (d) => this.step(d),
                         chip: {title: `${q.tier === 'goal' ? 'Goal' : 'Shot'} ${MDOT} ${team}`, finding: `${AS.shotText(q)}${AS.serviceText ? AS.serviceText(q) : ''}`, badge: 'Shot', kind: 'positive', when: clock(q.t), team,
                                counter: n > 1 ? `${k + 1} of ${n}` : '', prev: k > 0, next: k < n - 1, note: '', details},
                         back: this.back()});
  }
  watchSpell(team, x) {
    if (!x || !this.watchTo) return false;
    this.watching = {kind: 'spell', list: [x], k: 0, team};
    const name = teamName(this.teams, team).name, w = {t0: x.t0, t1: x.t1, key: x.t0};
    return this.watchTo({moment: `spell-${team}-${x.t0.toFixed(2)}`, start: 'leadup', seek: w.key, time: w.key, view: 'tracking', focus: [], window: w, nav: (d) => this.step(d),
                         chip: {title: `Longest spell ${MDOT} ${name}`, finding: `${brief(x.seconds)} on the ball`, badge: 'Possession', kind: 'positive', when: clock(x.t0), team: name,
                                counter: '', prev: false, next: false, note: '', details: []},
                         back: this.back()});
  }
  step(d) {
    const w = this.watching;
    if (!w || w.kind === 'spell') return false;
    const k = w.k + (d < 0 ? -1 : 1);
    if (k < 0 || k >= w.list.length) return false;
    return w.kind === 'goal' ? this.watchGoal(w.list, k) : this.watchShot(w.list, k);
  }
}

global.MatchStats = {create: (options) => new MatchStatsView(options), split, leader, goalsOf, scoreOf, minuteText, clockHalves, teamName, numberOf, numbered, avgEnough, percent, pair, brief};
})(typeof window !== 'undefined' ? window : globalThis);
