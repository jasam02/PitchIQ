/* PitchIQ · Attacking: the Analytics tab's fourth category. A dashboard in the place of the pitch and the insight panel
   (index.html #atDash): each team's shots and what came of them, its corners and what came of them, and its entries into
   the final third and the penalty area by channel, over the whole match or a half. Every shot and corner opens its clip
   in the page's moment player (index.html watchMoment), Previous / Next stepping through the list it was opened from;
   the player's back button (labelled Attacking) comes back here, to the shot or corner watched.

   Data. Nothing is judged here. GET /api/attacking (soccer/attacking.py over a full match, made and cached by
   fullmatch/attacking.py) answers {state, analysis, teams} for the open match (index.html's api() adds match=<id>:
   match.js SCOPED). A Segment run has no such analysis: the dashboard says it is made for a full match. The states are
   possession_stats.js's: 'missing' / 'needs-state' offer "Work out attacking play" (POST /api/attacking/build {match}),
   'building' shows the progress and is asked again every POLL_MS while the category is shown, 'error' (or a failed
   request) says why in one line with Try again.

   The analysis (soccer/attacking.py analyse(); its shots, corners, passes and offsides from the event layer,
   soccer/events, since version 2): pitch {length, width}; halves [{name, t0, t1}]; shots [{t, team, tier, depth,
   lateral, dist, inBox, outcome, setPiece, shooter, evidence, window, xg, service}]; corners [{t, team, side, outcome,
   evidence, window, awarded, delay, quick, consecutive, short}]; keyPasses [{t, team, roles ('key_pass' / 'assist' /
   'important'), players {passer, receiver}, passType, shotT, shotOutcome, xg, window}]; importantPasses {A, B: [{t,
   rank, score, why, ...}]}; offsides [{t, team, status ('confirmed' / 'possible'), margin, players {offside},
   window}]; xgModel {label, name, source, note}; entries [{t, team, zone, channel, kept}]; coverage {tracked,
   liveSeconds}; notes [text]. An analysis made before version 2 shows what it has (no xG, passes or offsides). A shot's
   tier: 'goal' (the match state's goal), 'likely' (what happened next confirms it) or 'possible' (to be checked). The
   coach's checks come with the answer (checks {key: 'shot' | 'not'}, key = shotKey()) and are posted one at a time
   (POST /api/attacking/check {match, key, verdict}): a goal always counts, a likely shot unless marked 'not', a
   possible one only when marked 'shot'. Everything shown is counted here from those items for the range chosen (the
   whole match or a half), so the cards always agree with the lists. A team's depth is metres from its own goal line
   along its attack and lateral metres to its left as it attacks: the shot map lays Team A out attacking right and Team
   B attacking left, in both halves; it shows the counted shots.

   Counts are of what was SEEN: a shot, corner or entry the camera or the tracker missed is not counted, so the numbers
   are lower bounds; the share of in-play time the ball was tracked is shown beside them. Every counted shot has one
   outcome (goal, saved, off target, blocked or not seen), so they add up to the shots; shot accuracy is on target of
   all shots, with on target of the shots not blocked beside it. xG is "PitchIQ estimated xG" (soccer/xg.py), never a
   provider's; a key pass or an assist counts with its shot (when the shot is counted). Offsides are estimates, never a
   referee's or VAR's call: 'confirmed' when play stopped and the other team restarted near the place. */
(function (global) {
'use strict';

const POLL_MS = 1500;
const DEFAULT_COLOURS = {A: '#b98cff', B: '#f6b564'};   // tactical.js DEFAULT_COLOURS, until the board says otherwise
const LEAD_S = 6, FOLLOW_S = 4;                         // a clip without a window: this lead-up and follow-up around the key time
const OUTCOME = {goal: 'Goal', saved: 'Saved', off_target: 'Off target', blocked: 'Blocked', unclear: 'Outcome not seen'};
const ON_TARGET = new Set(['goal', 'saved']);
const CORNER_OUTCOME = {goal: 'Goal', shot: 'Shot', keeper: 'Keeper claimed', cleared: 'Cleared', kept: 'Kept the ball', short: 'Played short',
                        unclear: 'Not seen'};
const SET_PIECE = {free_kick: 'free kick', penalty: 'penalty', corner: 'from a corner'};
const PASS_TYPE = {cross: 'cross', cutback: 'cut-back', through_ball: 'through ball', pass: 'pass'};
const SHOT_AFTER = {goal: 'goal', saved: 'shot saved', off_target: 'shot off target', blocked: 'shot blocked', unclear: 'shot'};
const XG_LABEL = 'PitchIQ estimated xG';
const CHANNELS = [['left', 'Left'], ['centre', 'Centre'], ['right', 'Right']];
const PITCH = {line: 'rgba(241,245,242,.42)', grass: '#16201b', mark: '#f1f5f2'};
const HIT_PX = 9;                                       // CSS px around a shot's marker that clicks it
const EMPTY = 'Attacking play appears here after a full match is analysed.';
const SEGMENT = 'Shots, corners and entries are worked out over a full match: open a full match (Analyze full match on the home page) to see them.';

const finite = (v) => typeof v === 'number' && Number.isFinite(v);
const pad2 = (n) => String(n).padStart(2, '0');
const capital = (s) => { const t = String(s === undefined || s === null ? '' : s); return t.charAt(0).toUpperCase() + t.slice(1); };
const sentence = (text) => { const s = String(text || '').trim(); return !s ? '' : /[.!?]$/.test(s) ? s : s + '.'; };
const reason = (error) => capital(sentence(error && error.message || error)) || 'The server did not answer.';
const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;

// mm:ss of source time (the minutes run past 59, as on the transport)
function clock(t) { t = Math.max(0, Math.round(finite(t) ? t : 0)); return `${pad2(Math.floor(t / 60))}:${pad2(t % 60)}`; }
function percentOf(part, whole) { return whole > 0 ? `${Math.round(100 * part / whole)}%` : '–'; }
function xgText(v) { return finite(v) ? v.toFixed(2) : '–'; }
// what a shot's xG was worked out from (soccer/xg.py: the richest tier of what was known before the shot; xgContext
// cross / rebound / corner: 1 yes, 0 no, null not seen)
function xgBasis(s) {
  if (!s || !finite(s.xg)) return '';
  if (s.how === 'penalty') return 'a penalty';
  const c = s.xgContext && typeof s.xgContext === 'object' ? s.xgContext : null;
  if (s.xgModel !== 'trained' || !c) return 'from where it was struck';
  const fk = s.how === 'free_kick', extra = [];
  if (fk) extra.push('as a direct free kick');
  else if (c.cross === 1) extra.push('after a cross');
  if (c.rebound === 1) extra.push('as a rebound');
  if (c.corner === 1) extra.push('after a corner');
  const unseen = !fk && c.cross !== 0 && c.cross !== 1;
  return `from where it was struck${extra.length ? `, ${extra.join(', ')}` : ''}${unseen ? '; the pass before it was not seen' : ''}`;
}
function labelOf(person) { return person && typeof person.label === 'string' && person.label ? person.label : null; }

function el(tag, cls, text) {
  const e = global.document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = String(text);
  return e;
}
const textNode = (t) => global.document.createTextNode(t);
function scanArt() {
  // a small pitch with a beam sweeping across it and the players lighting up as it passes (index.html .pq-pitch)
  const art = el('div', 'pq-pitch');
  art.setAttribute('aria-hidden', 'true');
  art.append(el('b'), el('i'), el('i'), el('i'), el('i'), el('i'));
  return art;
}

// ---------- the counts (shared with the tests) ----------
function inRange(item, range) { return !range || (finite(item.t) && item.t >= range.t0 && item.t < range.t1); }
// a shot's key in the coach's checks: its strike time to the hundredth and its team (fullmatch/attacking.py shot_key)
function shotKey(shot) { return `${Number(shot.t).toFixed(2)}|${shot.team}`; }
// counted: a goal always, a likely shot unless the coach marked it 'not', a possible one when marked 'shot'
function counted(shot, checks) {
  const c = checks ? checks[shotKey(shot)] : undefined;
  if (shot.tier === 'goal') return true;
  if (shot.tier === 'likely') return c !== 'not';
  return c === 'shot';
}
// the checks of an answer: {key: 'shot' | 'not'}, anything else dropped
function readChecks(raw) {
  const out = {};
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return out;
  for (const [k, v] of Object.entries(raw)) if (v === 'shot' || v === 'not') out[k] = v;
  return out;
}
// what the list says of a shot: its tier and the coach's check
function shotStatus(shot, checks) {
  const c = checks ? checks[shotKey(shot)] : undefined;
  if (shot.tier === 'goal') return {key: 'goal', text: 'Goal'};
  if (c === 'not') return {key: 'not', text: 'Marked not a shot'};
  if (shot.tier === 'likely') return {key: 'counted', text: c === 'shot' ? 'Shot · checked' : 'Shot'};
  if (c === 'shot') return {key: 'counted', text: 'Shot · checked'};
  return {key: 'check', text: 'Possible shot: check the clip'};
}

function tally(analysis, range, checks) {
  // {A: {...}, B: {...}} of the items in the range: goals, counted shots, on target, inside the box, set pieces, the
  // possible shots still to check; corners and their outcomes; entries per zone with their channels and how many were kept
  const out = {};
  const a = analysis || {};
  const countedShot = new Set((a.shots || []).filter((s) => s && inRange(s, range) && counted(s, checks)).map((s) => shotKey(s)));
  for (const team of ['A', 'B']) {
    const mine = (a.shots || []).filter((s) => s && s.team === team && inRange(s, range));
    const shots = mine.filter((s) => counted(s, checks));
    const corners = (a.corners || []).filter((c) => c && c.team === team && inRange(c, range));
    const entries = (a.entries || []).filter((e) => e && e.team === team && inRange(e, range));
    const zone = (z) => {
      const sel = entries.filter((e) => e.zone === z), row = {total: sel.length, kept: sel.filter((e) => e.kept).length};
      for (const [ch] of CHANNELS) row[ch] = sel.filter((e) => e.channel === ch).length;
      return row;
    };
    const cornerOut = {};
    for (const c of corners) cornerOut[c.outcome] = (cornerOut[c.outcome] || 0) + 1;
    const on = shots.filter((s) => ON_TARGET.has(s.outcome)).length, off = shots.filter((s) => s.outcome === 'off_target').length;
    const blocked = shots.filter((s) => s.outcome === 'blocked').length, xgs = shots.map((s) => s.xg).filter(finite);
    // a key pass or an assist counts with its shot: in the range and counted
    const passes = (a.keyPasses || []).filter((p) => p && p.team === team && finite(p.shotT) && countedShot.has(`${Number(p.shotT).toFixed(2)}|${team}`));
    const role = (r) => passes.filter((p) => Array.isArray(p.roles) && p.roles.includes(r)).length;
    const offs = (a.offsides || []).filter((o) => o && o.team === team && inRange(o, range));
    out[team] = {toCheck: mine.filter((s) => s.tier === 'possible' && !(checks && checks[shotKey(s)])).length,
                 shots: shots.length, goals: shots.filter((s) => s.outcome === 'goal').length,
                 onTarget: on, offTarget: off, blocked, unclear: shots.length - on - off - blocked,
                 xg: xgs.length ? xgs.reduce((x, y) => x + y, 0) : null, xgShots: xgs.length,
                 accuracy: shots.length ? on / shots.length : null, accuracyExBlocked: shots.length - blocked > 0 ? on / (shots.length - blocked) : null,
                 keyPasses: role('key_pass'), assists: role('assist'),
                 inBox: shots.filter((s) => s.inBox).length,
                 setPieces: shots.filter((s) => s.setPiece).length, corners: corners.length, cornerOutcomes: cornerOut,
                 cornersShort: corners.filter((c) => c.short).length, cornersQuick: corners.filter((c) => c.quick).length,
                 cornersConsecutive: corners.filter((c) => c.consecutive).length,
                 offsides: offs.filter((o) => o.status === 'confirmed').length, offsidesPossible: offs.filter((o) => o.status === 'possible').length,
                 third: zone('third'), box: zone('box')};
  }
  return out;
}

// a shot marker's size factor from its xG (1 without one): .8 at nothing, about 1.3 at .1, 2.2 at a penalty
function xgScale(xg) { return finite(xg) ? Math.min(2.2, .8 + 1.6 * Math.sqrt(Math.max(0, Math.min(1, xg)))) : 1; }

function shotPlace(shot, pitch) {
  // the shot's place on the map: Team A attacking right, Team B attacking left (metres)
  const L = pitch.length, W = pitch.width;
  if (!finite(shot.depth) || !finite(shot.lateral)) return null;
  return shot.team === 'B' ? {x: L - shot.depth, y: W / 2 + shot.lateral} : {x: shot.depth, y: W / 2 - shot.lateral};
}

function cornerText(c) {
  // 'Cleared · from the left · taken quickly, 9 s after the ball went out'
  const parts = [CORNER_OUTCOME[c.outcome] || 'Corner'];
  if (c.side) parts.push(`from the ${c.side}`);
  const kinds = [];
  if (c.short) kinds.push('played short');
  if (c.quick) kinds.push('taken quickly');
  if (c.consecutive) kinds.push('straight after another');
  if (finite(c.delay)) kinds.push(`${Math.round(c.delay)} s after the ball went out`);
  if (kinds.length) parts.push(kinds.join(', '));
  return parts.join(' · ');
}

function clipWindow(item) {
  // the item's clip: its window when the analysis gives one, else LEAD_S before and FOLLOW_S after its time
  const w = item && item.window;
  if (w && finite(w.t0) && finite(w.t1) && finite(w.key) && w.t0 <= w.key && w.key <= w.t1) return {t0: w.t0, t1: w.t1, key: w.key};
  if (!item || !finite(item.t)) return null;
  return {t0: Math.max(0, item.t - LEAD_S), t1: item.t + FOLLOW_S, key: item.t};
}

function shotText(shot) {
  // 'Saved · inside the box, 11 m · free kick'; a goal whose strike was not seen has no place: 'Goal · strike not seen'
  const parts = [OUTCOME[shot.outcome] || 'Shot'];
  if (typeof shot.inBox === 'boolean') {
    const where = [shot.inBox ? 'inside the box' : 'outside the box'];
    if (finite(shot.dist)) where.push(`${Math.round(shot.dist)} m`);
    parts.push(where.join(', '));
  } else {
    parts.push('strike not seen');
  }
  if (shot.setPiece && SET_PIECE[shot.setPiece]) parts.push(SET_PIECE[shot.setPiece]);
  if (finite(shot.xg)) parts.push(`${shot.xg.toFixed(2)} xG`);
  return parts.join(' · ');
}

function serviceText(shot) {
  // ' · assisted by a cross' / ' · from a through ball' (the pass that set the shot up), '' without one
  const v = shot && shot.service;
  if (!v || (v.kind !== 'assist' && v.kind !== 'key_pass')) return '';
  const type = PASS_TYPE[v.passType] || 'pass';
  return v.kind === 'assist' ? ` · assisted by a ${type}` : ` · from a ${type}`;
}

function passText(p) {
  // 'Assist · through ball · B-07 to B-06 · goal' / 'Key pass · cross · B-02 to a player · shot saved, 0.08 xG'
  const roles = Array.isArray(p.roles) ? p.roles : [];
  const parts = [roles.includes('assist') ? 'Assist' : roles.includes('key_pass') ? 'Key pass' : 'Pass'];
  if (PASS_TYPE[p.passType]) parts.push(PASS_TYPE[p.passType]);
  const pl = p.players || {}, a = labelOf(pl.passer), b = labelOf(pl.receiver);
  if (a || b) parts.push(`${a || 'a player'} to ${b || 'a player'}`);
  if (finite(p.shotT)) parts.push(`${SHOT_AFTER[p.shotOutcome] || 'shot'}${finite(p.xg) ? `, ${p.xg.toFixed(2)} xG` : ''}`);
  else if (typeof p.ledTo === 'string' && p.ledTo) parts.push(p.ledTo);
  return parts.join(' · ');
}

function importantText(p) {
  // '#1 · through ball · A-10 to A-08 — Led to a goal; took 6 opponents out of the game.'
  const pl = p.players || {}, a = labelOf(pl.passer), b = labelOf(pl.receiver);
  const parts = [`#${p.rank || '–'}`, PASS_TYPE[p.passType] || 'pass'];
  if (a || b) parts.push(`${a || 'a player'} to ${b || 'a player'}`);
  return parts.join(' · ') + (typeof p.why === 'string' && p.why ? ` — ${p.why}` : '');
}

function offsideText(o) {
  // 'Offside · A-09 · 2.3 m beyond the line' / 'Possible offside · ...'
  const parts = [o.status === 'confirmed' ? 'Offside' : 'Possible offside'];
  const who = labelOf(o.players && o.players.offside);
  if (who) parts.push(who);
  if (o.close) parts.push('within a metre of the second-last defender (too close to measure)');
  else if (finite(o.margin)) parts.push(`${o.margin.toFixed(1)} m beyond the second-last defender`);
  return parts.join(' · ');
}

class AttackingView {
  constructor(options) {
    this.root = options.root; this.c = options.controls || {};
    this.api = options.api; this.post = options.post || options.api;
    this.matchOf = options.match || (() => null);
    this.board = options.board || null; this.watchTo = options.watch || null; this.showTo = options.show || null;
    this.watchButtons = {shot: new Map(), corner: new Map(), pass: new Map(), important: new Map(), offside: new Map()};
    this.dpr = () => Math.min(3, global.devicePixelRatio || 1);
    this.active = false; this.result = null; this.gen = 0; this.seq = 0; this.timer = null; this.loading = false; this.posting = false;
    this.state = 'off'; this.stateInfo = {}; this.analysis = null; this.teams = null; this.filter = 'full'; this.stale = true;
    this.stateKey = null; this.marks = []; this.watching = null;
    this.checks = {}; this.checking = new Set(); this.checkError = null; this.listMode = 'all';
    this.build();
    if (this.c.range) this.c.range.addEventListener('change', () => this.setFilter(this.c.range.value));
    for (const input of options.colourInputs || []) input.addEventListener('input', () => { if (this.analysis) this.render(); });
    if (typeof global.ResizeObserver === 'function' && this.el.map) new global.ResizeObserver(() => { if (this.active && this.analysis) this.drawMap(); }).observe(this.el.map);
    this.fillRange();
    this.render();
  }

  // ---------- the skeleton, made once ----------
  build() {
    const E = this.el = {};
    E.state = el('div', 'ps-state');
    E.state.setAttribute('role', 'status');
    E.body = el('div', 'ps-body');
    // the summary: one row per count, a column per team
    E.sumCard = el('section', 'ps-card at-summary');
    const sumHead = el('div', 'ps-head');
    E.sumRange = el('span', 'ps-range');
    sumHead.append(el('h3', null, 'Attacking summary'), E.sumRange);
    E.sumTable = el('table', 'ps-table at-table');
    E.sumNote = el('p', 'ps-left');
    E.sumCard.append(sumHead, E.sumTable, E.sumNote);
    // the shot map and the shot list
    E.mapCard = el('section', 'ps-card at-map-card');
    const mapHead = el('div', 'ps-head');
    E.mapRange = el('span', 'ps-range');
    mapHead.append(el('h3', null, 'Shots'), E.mapRange);
    E.map = el('canvas', 'at-map');
    E.map.setAttribute('role', 'img');
    E.map.addEventListener('click', (e) => this.mapClick(e));
    E.mapKey = el('div', 'ps-legend at-key');
    E.mapNote = el('p', 'ps-left at-map-note');
    // the list's filter: every shot, the counted ones, the possible ones still to check
    E.listBar = el('div', 'at-list-bar');
    E.listBar.setAttribute('role', 'group');
    E.listBar.setAttribute('aria-label', 'Which shots to list');
    E.listButtons = {};
    for (const [mode, label] of [['all', 'All'], ['counted', 'Counted'], ['check', 'To check']]) {
      const b = el('button', null, label);
      b.type = 'button'; b.dataset.at = `list-${mode}`;
      b.addEventListener('click', () => { this.listMode = mode; this.render(); });
      E.listButtons[mode] = b;
      E.listBar.append(b);
    }
    E.shotNone = el('p', 'ps-left');
    E.shotList = el('div', 'at-list');
    E.checkNote = el('p', 'ps-left at-check-note');
    E.checkNote.setAttribute('role', 'status');
    E.mapCard.append(mapHead, E.map, E.mapKey, E.mapNote, E.listBar, E.shotNone, E.shotList, E.checkNote);
    // corners
    E.cornerCard = el('section', 'ps-card at-corners');
    E.cornerBody = el('div', 'at-teams');
    E.cornerCard.append(el('h3', null, 'Corners'), E.cornerBody);
    // entries
    E.entryCard = el('section', 'ps-card at-entries');
    E.entryBody = el('div', 'at-teams');
    E.entryNote = el('p', 'ps-left');
    E.entryCard.append(el('h3', null, 'Entries into the final third and the box'), E.entryBody, E.entryNote);
    E.row = el('div', 'ps-row');
    E.row.append(E.cornerCard, E.entryCard);
    // the passes that made chances (key passes, assists) and the most important passes
    E.passCard = el('section', 'ps-card at-passes');
    E.passBody = el('div', 'at-teams');
    E.passNote = el('p', 'ps-left');
    E.passCard.append(el('h3', null, 'Key passes and assists'), E.passBody, E.passNote);
    E.impCard = el('section', 'ps-card at-important');
    E.impBody = el('div', 'at-teams');
    E.impNote = el('p', 'ps-left');
    E.impCard.append(el('h3', null, 'Most important passes'), E.impBody, E.impNote);
    // offsides (estimates)
    E.offCard = el('section', 'ps-card at-offsides');
    E.offBody = el('div', 'at-teams');
    E.offNote = el('p', 'ps-left');
    E.offCard.append(el('h3', null, 'Offsides'), E.offBody, E.offNote);
    // the short lines side by side; the important passes (with their reasons) across the page
    E.row2 = el('div', 'ps-row');
    E.row2.append(E.passCard, E.offCard);
    E.row3 = el('div', 'ps-row one');
    E.row3.append(E.impCard);
    // how it is counted
    E.how = el('details', 'ps-how');
    E.howBody = el('div', 'ps-how-body');
    E.how.append(el('summary', null, 'How this is counted'), E.howBody);
    E.body.append(E.sumCard, E.mapCard, E.row, E.row2, E.row3, E.how);
    if (this.root) this.root.replaceChildren(E.state, E.body);
  }

  // ---------- state ----------
  load(result) {
    // a new run, the same run after a correction, a full match opened or corrected: what was shown is dropped; the server
    // is asked when the category is active, now or later
    this.gen++; this.stopPoll();
    this.result = result || null; this.analysis = null; this.teams = null; this.loading = false; this.posting = false;
    this.state = this.result ? 'idle' : 'off'; this.stateInfo = {}; this.stale = true; this.marks = [];
    this.checks = {}; this.checking = new Set(); this.checkError = null;
    this.fillRange();
    if (this.active && this.result) this.request(); else this.render();
  }
  setActive(on) {
    this.active = !!on;
    if (!this.active) { this.stopPoll(); return; }
    if (this.result && (this.stale || this.state === 'building' || this.state === 'idle')) this.request();
    else this.render();
  }
  matchId() {
    const r = this.result, m = r && r.matchLevel && r.matchLevel.matchId;
    if (typeof m === 'string' && m) return m;
    try { const id = this.matchOf(); return typeof id === 'string' && id ? id : null; } catch (e) { return null; }
  }
  colours() { return this.board && this.board.colours ? this.board.colours : DEFAULT_COLOURS; }
  teamLabels() {
    const t = this.teams || {}, label = (k) => (t[k] && typeof t[k].label === 'string' && t[k].label) || `Team ${k}`;
    return {A: label('A'), B: label('B')};
  }

  async request() {
    this.stopPoll();
    if (!this.active || !this.result) { this.render(); return; }
    if (!this.matchId()) { this.state = 'segment'; this.stale = false; this.render(); return; }
    const gen = this.gen, seq = ++this.seq;
    this.loading = true; this.render();
    let answer = null, failed = null;
    try { answer = await this.api('/api/attacking'); } catch (error) { failed = error; }
    if (gen !== this.gen || seq !== this.seq) return;   // a newer load or request superseded this one
    this.loading = false; this.stale = false;
    this.take(answer, failed);
    this.render();
    this.schedule();
  }
  take(a, failed) {
    if (failed) { this.state = 'error'; this.stateInfo = {error: `Attacking play is not shown. ${reason(failed)}`}; return; }
    if (!a || typeof a !== 'object') { this.state = 'error'; this.stateInfo = {error: 'Attacking play is not shown. The server sent no answer.'}; return; }
    if (a.teams && typeof a.teams === 'object') this.teams = a.teams;
    switch (a.state) {
      case 'ready': {
        const x = a.analysis;
        if (!x || typeof x !== 'object' || !Array.isArray(x.shots) || !x.pitch || !finite(x.pitch.length) || !finite(x.pitch.width)) {
          this.state = 'error'; this.stateInfo = {error: 'Attacking play is not shown. The server sent an analysis this page cannot read.'}; return;
        }
        this.analysis = x; this.state = 'ready'; this.stateInfo = {};
        this.checks = readChecks(a.checks);
        this.fillRange();
        return;
      }
      case 'building': this.state = 'building'; this.stateInfo = {progress: a.progress, stage: a.stage}; return;
      case 'missing': case 'needs-state': this.state = a.state; this.stateInfo = {error: a.error || null}; return;
      case 'error': this.state = 'error'; this.stateInfo = {error: capital(sentence(a.error)) || 'Attacking play could not be worked out.'}; return;
      default: this.state = 'error'; this.stateInfo = {error: `Attacking play is not shown. The server answered "${a.state}".`};
    }
  }
  schedule() {
    if (this.active && this.state === 'building' && !this.timer) this.timer = setTimeout(() => { this.timer = null; this.request(); }, POLL_MS);
  }
  stopPoll() { if (this.timer) { clearTimeout(this.timer); this.timer = null; } }
  async startBuild() {
    const id = this.matchId();
    if (!id || this.posting) return;
    this.stopPoll();
    const gen = this.gen, seq = ++this.seq;
    this.posting = true; this.render();
    let answer = null, failed = null;
    try { answer = await this.post('/api/attacking/build', {match: id}); } catch (error) { failed = error; }
    this.posting = false;
    if (gen !== this.gen || seq !== this.seq) return;
    if (failed) { this.state = 'error'; this.stateInfo = {error: `Attacking play could not be started. ${reason(failed)}`}; this.render(); return; }
    this.take(answer, null);
    this.render();
    this.schedule();
  }

  // ---------- the range ----------
  halves() {
    const a = this.analysis;
    return a && Array.isArray(a.halves) ? a.halves.filter((h) => h && finite(h.t0) && finite(h.t1) && h.t1 > h.t0) : [];
  }
  fillRange() {
    const sel = this.c.range;
    if (!sel || typeof sel.replaceChildren !== 'function') return;
    const opts = [['full', 'Full match']];
    this.halves().forEach((h, k) => opts.push([`half:${k}`, capital(h.name || `period ${k + 1}`)]));
    sel.replaceChildren(...opts.map(([value, label]) => { const o = el('option', null, label); o.value = value; return o; }));
    if (!opts.some(([value]) => value === this.filter)) this.filter = 'full';
    sel.value = this.filter;
  }
  setFilter(value) {
    const ok = value === 'full' || (/^half:\d+$/.test(String(value)) && Number(String(value).slice(5)) < this.halves().length);
    this.filter = ok ? value : 'full';
    if (this.c.range && this.c.range.value !== this.filter) this.c.range.value = this.filter;
    this.render();
  }
  range() {
    // {label, t0, t1} of the chosen half, or {label} for the whole match (no bounds)
    if (this.filter.startsWith('half:')) {
      const h = this.halves()[Number(this.filter.slice(5))];
      if (h) return {label: capital(h.name || 'Half'), t0: h.t0, t1: h.t1};
    }
    return {label: 'Full match', t0: null, t1: null};
  }

  // ---------- rendering ----------
  render() {
    if (!this.root) return;
    this.renderState();
    const ready = this.state === 'ready' && !!this.analysis;
    this.el.body.hidden = !ready;
    if (!ready) return;
    const r = this.range(), bounds = finite(r.t0) ? {t0: r.t0, t1: r.t1} : null, counts = tally(this.analysis, bounds, this.checks);
    const when = bounds ? `${r.label} · ${clock(r.t0)}–${clock(r.t1)}` : r.label;
    this.el.sumRange.textContent = when; this.el.mapRange.textContent = when;
    this.renderSummary(counts);
    this.renderShots(bounds);
    this.renderCorners(counts, bounds);
    this.renderEntries(counts);
    this.renderPasses(bounds);
    this.renderImportant(bounds);
    this.renderOffsides(counts, bounds);
    this.renderHow();
  }
  fillBuild(b) {
    const info = this.stateInfo || {}, p = finite(info.progress) ? Math.max(0, Math.min(1, info.progress)) : 0;
    const words = info.stage ? capital(sentence(info.stage)) : 'Starting.', pct = `${Math.round(p * 100)}%`;
    if (b.stage.textContent !== words) b.stage.textContent = words;
    b.bar.value = p;
    if (b.pct.textContent !== pct) b.pct.textContent = pct;
  }
  renderState() {
    const box = this.el.state, st = this.state, info = this.stateInfo || {}, nodes = [];
    const key = JSON.stringify([!!this.result, st, info, this.loading && !this.analysis, this.posting]);
    if (key === this.stateKey) return;
    this.stateKey = key;
    const line = (text, cls) => { const p = el('p', 'ps-msg' + (cls ? ' ' + cls : '')); p.append(el('i'), el('span', null, text)); return p; };
    if (!this.result) nodes.push(line(EMPTY, 'off'));
    else if (st === 'segment') nodes.push(line(SEGMENT, 'off'));
    else if (st === 'idle' || (this.loading && !this.analysis && st !== 'building')) nodes.push(line('Working out attacking play…', 'busy'));
    else if (st === 'building') {
      // the card stays while the build runs and only its words, bar and percentage change: the bar glides to the new
      // value and the pitch scan runs on
      const b = this.buildEl;
      if (b && b.card.parentElement === box && box.children.length === 1) { this.fillBuild(b); box.hidden = false; return; }
      const card = el('div', 'ps-build'), text = el('div', 'ps-build-text'), stage = el('span'), bar = el('progress'), pct = el('b', 'ps-build-pct');
      card.dataset.at = 'building';
      text.append(el('b', null, 'Working out attacking play'), stage);
      bar.max = 1; bar.setAttribute('aria-label', 'Attacking play build progress');
      card.append(scanArt(), text, bar, pct);
      this.buildEl = {card, stage, bar, pct};
      this.fillBuild(this.buildEl);
      nodes.push(card);
    } else if (st === 'missing' || st === 'needs-state') {
      const card = el('div', 'ps-build'), text = el('div', 'ps-build-text');
      card.dataset.at = st;
      text.append(el('b', null, st === 'needs-state' ? 'Attacking play needs the match state first.' : 'Attacking play has not been worked out for this match yet.'),
                  el('span', null, st === 'needs-state' ? 'Working it out builds the match state (stoppages, half-time, restarts) first, about a minute, then the shots, corners and entries.'
                    : 'Shots, corners and entries are read from the saved tracking in under a minute; nothing is tracked again.'));
      if (info.error) text.append(el('span', 'ps-build-error', sentence(info.error)));
      const go = el('button', 'primary', this.posting ? 'Starting…' : 'Work out attacking play');
      go.type = 'button'; go.dataset.at = 'build'; go.disabled = this.posting || !this.matchId();
      go.addEventListener('click', () => this.startBuild());
      card.append(text, go);
      nodes.push(card);
    } else if (st === 'error') {
      const p = line(info.error || 'Attacking play could not be worked out.', 'error');
      p.dataset.at = 'error';
      const retry = el('button', null, this.posting ? 'Starting…' : 'Try again');
      retry.type = 'button'; retry.dataset.at = 'retry'; retry.disabled = this.posting || this.loading;
      retry.addEventListener('click', () => (this.matchId() ? this.startBuild() : this.request()));
      p.append(retry);
      nodes.push(p);
    }
    box.replaceChildren(...nodes);
    box.hidden = !nodes.length;
  }

  renderSummary(counts) {
    const E = this.el, teams = this.teamLabels(), col = this.colours();
    const head = el('thead'), hr = el('tr');
    hr.append(el('th', null, ''));
    for (const t of ['A', 'B']) {
      const th = el('th'), sw = el('i', 'ps-sw');
      sw.style.background = col[t];
      th.append(sw, textNode(' ' + teams[t]));
      th.dataset.team = t;
      hr.append(th);
    }
    head.append(hr);
    const body = el('tbody');
    const row = (label, f, title) => {
      const tr = el('tr'), th = el('th', null, label);
      if (title) th.title = title;
      tr.append(th);
      for (const t of ['A', 'B']) tr.append(el('td', null, f(counts[t])));
      body.append(tr);
    };
    const any = (k) => counts.A[k] + counts.B[k] > 0, has = (k) => finite(counts.A[k]) || finite(counts.B[k]);
    row('Goals', (c) => String(c.goals));
    row('Shots', (c) => String(c.shots), 'Goals, shots confirmed by what happened next, and possible shots you marked as shots');
    row('Possible shots to check', (c) => String(c.toCheck), 'Strikes towards goal that may have been shots: watch each one and mark it in the list below');
    row('On target', (c) => String(c.onTarget), 'Goals and shots the keeper saved');
    row('Off target', (c) => String(c.offTarget), 'Wide or over: the ball went past the goal line beside or above the goal');
    row('Blocked', (c) => String(c.blocked), 'An outfield player stopped the shot before it reached the goal');
    if (any('unclear')) row('Outcome not seen', (c) => String(c.unclear), 'Counted shots whose end the camera or the tracker did not show');
    row('Shot accuracy', (c) => (c.shots ? `${percentOf(c.onTarget, c.shots)}${finite(c.accuracyExBlocked) && c.blocked ? ` (${Math.round(100 * c.accuracyExBlocked)}% not counting blocked)` : ''}` : '–'),
        'Shots on target (goals included) of all shots; in brackets, of the shots that were not blocked');
    if (has('xg')) row(XG_LABEL, (c) => xgText(c.xg), this.xgTitle());
    if (Array.isArray(this.analysis.keyPasses)) {
      row('Key passes', (c) => String(c.keyPasses), 'The last pass before a shot that did not score (Opta\'s definition), for the counted shots');
      row('Assists', (c) => String(c.assists), 'The last pass before a goal; none for a penalty, a direct free kick, a rebound, or after the other team had the ball');
    }
    row('From inside the box', (c) => String(c.inBox));
    row('Corners', (c) => String(c.corners));
    if (Array.isArray(this.analysis.offsides)) {
      row('Offsides', (c) => `${c.offsides}${c.offsidesPossible ? ` (+${c.offsidesPossible} possible)` : ''}`,
          'Estimated from the tracked positions at the pass, not the referee\'s or VAR\'s call: counted when play stopped and the other team restarted near the place; possible otherwise');
    }
    row('Final-third entries', (c) => String(c.third.total), 'The ball carried or passed into the final third by the team, as seen');
    row('Penalty-area entries', (c) => String(c.box.total));
    E.sumTable.replaceChildren(head, body);
    const cov = this.analysis.coverage || {};
    const seen = finite(cov.tracked)
      ? `Counts are of what the camera and the tracker saw: the ball was tracked for ${Math.round(cov.tracked * 100)}% of in-play time, so the real numbers can be higher.`
      : 'Counts are of what the camera and the tracker saw, so the real numbers can be higher.';
    const left = counts.A.toCheck + counts.B.toCheck;
    E.sumNote.textContent = left ? `${seen} ${plural(left, 'possible shot')} still to check: mark each one Shot or Not a shot in the list below and the counts follow.` : seen;
  }

  xgTitle() {
    const m = this.analysis.xgModel || {};
    const what = m.model === 'fallback'
      ? `From a published model of the place of the shot only (${m.name || 'a public model'}), used until PitchIQ trains its own: a rough guide.`
      : 'PitchIQ\'s model of the chance a shot like this one is scored.';
    return `${XG_LABEL}: the sum over the counted shots. ${what} Not an Opta or StatsBomb value.`;
  }
  shotsIn(bounds) {
    return (this.analysis.shots || []).filter((s) => s && (s.team === 'A' || s.team === 'B') && inRange(s, bounds)).slice().sort((x, y) => x.t - y.t);
  }
  renderShots(bounds) {
    const E = this.el, all = this.shotsIn(bounds), teams = this.teamLabels(), col = this.colours(), checks = this.checks;
    const mapped = all.filter((s) => counted(s, checks)), toCheck = all.filter((s) => shotStatus(s, checks).key === 'check');
    const mode = this.listMode, shots = mode === 'counted' ? mapped : mode === 'check' ? toCheck : all;
    this.mapped = mapped; this.shown = shots;
    const sizes = {all: all.length, counted: mapped.length, check: toCheck.length}, names = {all: 'All', counted: 'Counted', check: 'To check'};
    for (const [m, b] of Object.entries(E.listButtons)) {
      b.setAttribute('aria-pressed', String(m === mode));
      b.textContent = `${names[m]} ${sizes[m]}`;
    }
    E.listBar.hidden = !all.length;
    E.shotNone.hidden = shots.length > 0;
    E.shotNone.textContent = !all.length ? 'No shots were seen in this range.'
      : mode === 'check' ? 'Nothing left to check in this range.' : 'No counted shots in this range.';
    // the key: the outcomes by marker shape
    const key = [['goal', 'Goal'], ['saved', 'Saved'], ['off_target', 'Off target'], ['blocked', 'Blocked'], ['unclear', 'Outcome not seen']];
    E.mapKey.replaceChildren(...key.map(([k, label]) => { const s = el('span'), m = el('i', `at-mark at-${k.replace('_', '-')}`); s.append(m, textNode(label)); return s; }));
    if (mapped.some((s) => finite(s.xg))) E.mapKey.append(el('span', 'ps-key-note', `Size: ${XG_LABEL}`));
    E.map.setAttribute('aria-label', `Shot map: ${teams.A} attacking right, ${teams.B} attacking left; ${plural(mapped.length, 'counted shot')} in the range`);
    const unplaced = mapped.filter((s) => !shotPlace(s, this.analysis.pitch)).length;
    E.mapNote.textContent = `The map shows the counted shots${unplaced ? ` (${unplaced} not on it: the strike was not seen)` : ''}. Possible shots join it when you mark them as shots.`;
    // the list: one row per shot, Watch opens its clip; Shot / Not a shot record the coach's check (not for goals)
    this.watchButtons.shot = new Map();
    const rows = shots.map((s, k) => {
      const st = shotStatus(s, checks), sk = shotKey(s), busy = this.checking.has(sk), c = checks[sk];
      const row = el('div', 'at-item'), sw = el('i', 'ps-sw'), when = el('span', 'at-when', clock(s.t)), what = el('span', 'at-what');
      row.dataset.kind = 'shot'; row.dataset.outcome = s.outcome || ''; row.dataset.tier = s.tier || ''; row.dataset.status = st.key;
      sw.style.background = col[s.team];
      const who = s.shooter && typeof s.shooter.label === 'string' && s.shooter.label ? ` · ${s.shooter.label}` : '';
      const tag = el('span', 'at-status', st.text);
      if (typeof s.evidence === 'string' && s.evidence) tag.title = s.evidence;
      what.append(el('b', null, teams[s.team]), textNode(` · ${shotText(s)}${serviceText(s)}${who}`), tag);
      const acts = el('span', 'at-acts'), watch = el('button', null, 'Watch');
      watch.type = 'button'; watch.dataset.at = 'watch-shot';
      watch.disabled = !this.watchTo || !clipWindow(s);
      watch.setAttribute('aria-label', `Watch the shot at ${clock(s.t)}`);
      watch.addEventListener('click', () => this.watch('shot', shots, k));
      this.watchButtons.shot.set(sk, watch);
      acts.append(watch);
      if (s.tier !== 'goal') {
        for (const [verdict, label] of [['shot', 'Shot'], ['not', 'Not a shot']]) {
          const b = el('button', 'at-check', busy ? '…' : label);
          const on = verdict === 'shot' ? (c === 'shot' || (s.tier === 'likely' && c !== 'not')) : c === 'not';
          b.type = 'button'; b.dataset.at = `check-${verdict}`;
          b.setAttribute('aria-pressed', String(on));
          b.setAttribute('aria-label', `${label}: the strike at ${clock(s.t)}`);
          b.disabled = busy || !this.matchId();
          b.addEventListener('click', () => this.check(s, verdict));
          acts.append(b);
        }
      }
      row.append(sw, when, what, acts);
      return row;
    });
    E.shotList.replaceChildren(...rows);
    E.checkNote.hidden = !this.checkError;
    E.checkNote.textContent = this.checkError || '';
    this.drawMap();
  }
  async check(shot, verdict) {
    // the coach's check of one shot, saved with the match; pressing the pressed button takes the check back
    const id = this.matchId(), sk = shotKey(shot);
    if (!id || this.checking.has(sk)) return false;
    const next = this.checks[sk] === verdict ? null : verdict, gen = this.gen;
    this.checking.add(sk); this.checkError = null; this.render();
    let answer = null, failed = null;
    try { answer = await this.post('/api/attacking/check', {match: id, key: sk, verdict: next}); } catch (error) { failed = error; }
    if (gen !== this.gen) return false;
    this.checking.delete(sk);
    if (failed || !answer || typeof answer !== 'object' || !answer.checks || typeof answer.checks !== 'object') {
      this.checkError = `The check of the strike at ${clock(shot.t)} was not saved. ${failed ? reason(failed) : 'The server sent no answer.'}`;
    } else this.checks = readChecks(answer.checks);
    this.render();
    return !this.checkError;
  }
  drawMap() {
    const E = this.el, a = this.analysis, canvas = E.map;
    if (!a || !canvas || typeof canvas.getContext !== 'function') return;
    const L = a.pitch.length, W = a.pitch.width, cssW = Math.max(240, canvas.clientWidth || 640), pad = 10;
    const scale = (cssW - 2 * pad) / L, cssH = Math.round(W * scale + 2 * pad), dpr = this.dpr();
    canvas.width = Math.round(cssW * dpr); canvas.height = Math.round(cssH * dpr);
    if (canvas.style) canvas.style.height = `${cssH}px`;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);
    const X = (x) => pad + x * scale, Y = (y) => pad + y * scale;
    ctx.fillStyle = PITCH.grass; ctx.fillRect(X(0), Y(0), L * scale, W * scale);
    ctx.strokeStyle = PITCH.line; ctx.lineWidth = 1.2;
    ctx.strokeRect(X(0), Y(0), L * scale, W * scale);
    ctx.beginPath(); ctx.moveTo(X(L / 2), Y(0)); ctx.lineTo(X(L / 2), Y(W)); ctx.stroke();
    ctx.beginPath(); ctx.arc(X(L / 2), Y(W / 2), 9.15 * scale, 0, 2 * Math.PI); ctx.stroke();
    for (const side of [0, 1]) {
      const gx = side ? L : 0, s = side ? -1 : 1;
      ctx.strokeRect(Math.min(X(gx), X(gx + s * 16.5)), Y(W / 2 - 20.16), 16.5 * scale, 40.32 * scale);
      ctx.strokeRect(Math.min(X(gx), X(gx + s * 5.5)), Y(W / 2 - 9.16), 5.5 * scale, 18.32 * scale);
      ctx.beginPath(); ctx.arc(X(gx + s * 11), Y(W / 2), 1.2, 0, 2 * Math.PI); ctx.fillStyle = PITCH.line; ctx.fill();
      ctx.lineWidth = 3; ctx.strokeStyle = PITCH.mark;
      ctx.beginPath(); ctx.moveTo(X(gx), Y(W / 2 - 3.66)); ctx.lineTo(X(gx), Y(W / 2 + 3.66)); ctx.stroke();
      ctx.lineWidth = 1.2; ctx.strokeStyle = PITCH.line;
    }
    const col = this.colours();
    this.marks = [];
    for (const [k, s] of (this.mapped || []).entries()) {
      const p = shotPlace(s, a.pitch);
      if (!p) continue;
      const x = X(Math.max(0, Math.min(L, p.x))), y = Y(Math.max(0, Math.min(W, p.y))), c = col[s.team] || '#ffffff', f = xgScale(s.xg);
      this.marks.push({x, y, k});
      ctx.globalAlpha = 1; ctx.lineWidth = 2; ctx.strokeStyle = c; ctx.fillStyle = c;
      if (s.outcome === 'goal') {
        ctx.beginPath(); ctx.arc(x, y, 6 * f, 0, 2 * Math.PI); ctx.fill();
        ctx.strokeStyle = PITCH.mark; ctx.beginPath(); ctx.arc(x, y, 6 * f + 2.5, 0, 2 * Math.PI); ctx.stroke();
      } else if (s.outcome === 'saved') {
        ctx.beginPath(); ctx.arc(x, y, 5 * f, 0, 2 * Math.PI); ctx.fill();
      } else if (s.outcome === 'off_target') {
        ctx.beginPath(); ctx.arc(x, y, 4.5 * f, 0, 2 * Math.PI); ctx.stroke();
      } else if (s.outcome === 'blocked') {
        const h = 4 * f;
        ctx.beginPath(); ctx.moveTo(x - h, y - h); ctx.lineTo(x + h, y + h); ctx.moveTo(x + h, y - h); ctx.lineTo(x - h, y + h); ctx.stroke();
      } else {
        ctx.globalAlpha = .6; ctx.beginPath(); ctx.arc(x, y, 3.5 * f, 0, 2 * Math.PI); ctx.fill(); ctx.globalAlpha = 1;
      }
    }
    ctx.globalAlpha = 1;
  }
  mapClick(e) {
    const rect = this.el.map.getBoundingClientRect(), x = e.clientX - rect.left, y = e.clientY - rect.top;
    let best = null, bd = HIT_PX;
    for (const m of this.marks) { const d = Math.hypot(m.x - x, m.y - y); if (d <= bd) { bd = d; best = m; } }
    if (best) this.watch('shot', this.mapped || [], best.k);
  }

  renderCorners(counts, bounds) {
    this.watchButtons.corner = new Map();
    const E = this.el, teams = this.teamLabels(), col = this.colours(), all = (this.analysis.corners || []).filter((c) => c && inRange(c, bounds)).sort((x, y) => x.t - y.t);
    const boxes = ['A', 'B'].map((t) => {
      const box = el('div', 'at-team'), name = el('div', 'ps-zone-name'), sw = el('i'), c = counts[t], mine = all.filter((x) => x.team === t);
      sw.style.background = col[t];
      name.append(sw, textNode(`${teams[t]} · ${plural(c.corners, 'corner')}`));
      box.dataset.team = t;
      box.append(name);
      if (!mine.length) { box.append(el('p', 'ps-left', 'None seen in this range.')); return box; }
      const outs = Object.entries(c.cornerOutcomes).sort((x, y) => y[1] - x[1]).map(([k, n]) => `${CORNER_OUTCOME[k] || k} ${n}`);
      box.append(el('p', 'at-line', outs.join(' · ')));
      const kinds = [[c.cornersShort, 'played short'], [c.cornersQuick, 'taken quickly'], [c.cornersConsecutive, 'straight after another']]
        .filter(([n]) => n > 0).map(([n, w]) => `${n} ${w}`);
      if (kinds.length) box.append(el('p', 'at-line', capital(kinds.join(' · '))));
      const list = el('div', 'ps-spell-list');
      mine.forEach((x, k) => {
        const b = el('button', null, clock(x.t));
        b.type = 'button'; b.dataset.at = 'watch-corner';
        b.title = `${cornerText(x)}: watch it`;
        b.disabled = !this.watchTo || !clipWindow(x);
        b.addEventListener('click', () => this.watch('corner', mine, k));
        this.watchButtons.corner.set(shotKey(x), b);
        list.append(b);
      });
      box.append(list);
      return box;
    });
    E.cornerBody.replaceChildren(...boxes);
  }

  passList(box, teams, col, mine, kind, text, empty) {
    // one row per item, Watch opens its clip (the list it was opened from steps with Previous / Next)
    if (!mine.length) { box.append(el('p', 'ps-left', empty)); return; }
    const list = el('div', 'at-list');
    mine.forEach((x, k) => {
      const row = el('div', 'at-item'), when = el('span', 'at-when', clock(x.t)), what = el('span', 'at-what', text(x));
      row.dataset.kind = kind;
      const acts = el('span', 'at-acts'), watch = el('button', null, 'Watch');
      watch.type = 'button'; watch.dataset.at = `watch-${kind}`;
      watch.disabled = !this.watchTo || !clipWindow(x);
      watch.setAttribute('aria-label', `Watch the ${kind === 'offside' ? 'offside' : 'pass'} at ${clock(x.t)}`);
      watch.addEventListener('click', () => this.watch(kind, mine, k));
      this.watchButtons[kind].set(shotKey(x), watch);
      acts.append(watch);
      if (typeof x.why === 'string' && x.why) what.title = x.why;
      row.append(when, what, acts);
      row.style.gridTemplateColumns = 'auto minmax(0,1fr) auto';
      list.append(row);
    });
    box.append(list);
  }
  teamBox(t, teams, col, title) {
    const box = el('div', 'at-team'), name = el('div', 'ps-zone-name'), sw = el('i');
    sw.style.background = col[t];
    name.append(sw, textNode(title));
    box.dataset.team = t;
    box.append(name);
    return box;
  }
  renderPasses(bounds) {
    this.watchButtons.pass = new Map();
    const E = this.el, a = this.analysis, teams = this.teamLabels(), col = this.colours();
    E.passCard.hidden = !Array.isArray(a.keyPasses);
    if (E.passCard.hidden) return;
    const shots = new Map((a.shots || []).filter((s) => s && counted(s, this.checks)).map((s) => [shotKey(s), s]));
    const all = a.keyPasses.filter((p) => p && finite(p.shotT) && shots.has(`${Number(p.shotT).toFixed(2)}|${p.team}`)
                                       && inRange({t: p.shotT}, bounds)).sort((x, y) => x.t - y.t);
    E.passBody.replaceChildren(...['A', 'B'].map((t) => {
      const mine = all.filter((p) => p.team === t), assists = mine.filter((p) => (p.roles || []).includes('assist')).length;
      const box = this.teamBox(t, teams, col, `${teams[t]} · ${plural(mine.length - assists, 'key pass', 'key passes')}, ${plural(assists, 'assist')}`);
      this.passList(box, teams, col, mine, 'pass', passText, 'None seen in this range.');
      return box;
    }));
    E.passNote.textContent = 'The last pass before each counted shot: an assist when it scored, a key pass when not. A pass whose flight or receiver the tracking did not see is not listed, so the counts are lower bounds; the players are named as the tracking labels them.';
  }
  renderImportant(bounds) {
    this.watchButtons.important = new Map();
    const E = this.el, a = this.analysis, teams = this.teamLabels(), col = this.colours(), imp = a.importantPasses;
    E.impCard.hidden = !imp || typeof imp !== 'object';
    if (E.impCard.hidden) return;
    const listed = (t) => (Array.isArray(imp[t]) ? imp[t] : []).filter((p) => p && inRange(p, bounds)).sort((x, y) => (x.rank || 99) - (y.rank || 99));
    E.impBody.replaceChildren(...['A', 'B'].map((t) => {
      const mine = listed(t), box = this.teamBox(t, teams, col, teams[t]);
      this.passList(box, teams, col, mine, 'important', importantText, 'None stood out in this range.');
      return box;
    }));
    E.impNote.textContent = 'Each team\'s completed passes in its attacking half, ranked by what they did: the chance they led to (its xG), opponents taken out of the game, getting in behind the last line or into the box, the receiver\'s space and the metres gained. A ranking of the passes seen, not a probability.';
  }
  renderOffsides(counts, bounds) {
    this.watchButtons.offside = new Map();
    const E = this.el, a = this.analysis, teams = this.teamLabels(), col = this.colours();
    E.offCard.hidden = !Array.isArray(a.offsides);
    if (E.offCard.hidden) return;
    const all = a.offsides.filter((o) => o && (o.team === 'A' || o.team === 'B') && inRange(o, bounds)).sort((x, y) => x.t - y.t);
    E.offBody.replaceChildren(...['A', 'B'].map((t) => {
      const c = counts[t], mine = all.filter((o) => o.team === t);
      const box = this.teamBox(t, teams, col, `${teams[t]} · ${plural(c.offsides, 'offside')}${c.offsidesPossible ? `, ${c.offsidesPossible} possible` : ''}`);
      this.passList(box, teams, col, mine, 'offside', offsideText, 'None seen in this range.');
      return box;
    }));
    E.offNote.textContent = 'Estimated from the tracked positions when the ball was played forward: an attacker beyond the second-last defender who then played the ball. Counted as offside only when play stopped and the other team restarted near the place; otherwise listed as possible when clearly beyond. Within a metre of the line the camera cannot tell (too close to measure): those count only on that restart. Never a referee\'s or VAR\'s decision.';
  }

  renderEntries(counts) {
    const E = this.el, teams = this.teamLabels(), col = this.colours();
    const boxes = ['A', 'B'].map((t) => {
      const box = el('div', 'at-team'), name = el('div', 'ps-zone-name'), sw = el('i');
      sw.style.background = col[t];
      name.append(sw, textNode(teams[t]));
      box.dataset.team = t;
      box.append(name);
      for (const [zone, label] of [['third', 'Final third'], ['box', 'Penalty area']]) {
        const z = counts[t][zone], line = el('div', 'at-zone');
        line.dataset.zone = zone;
        line.append(el('span', 'at-zone-name', `${label}: `), el('b', null, String(z.total)));
        if (z.total) {
          const bar = el('div', 'ps-zone-bar');
          for (const [ch, chLabel] of CHANNELS) {
            const seg = el('i');
            seg.dataset.channel = ch; seg.hidden = !z[ch];
            seg.style.flex = `${z[ch]} 1 0px`; seg.style.background = col[t];
            seg.style.opacity = ch === 'centre' ? '1' : '.6';
            seg.title = `${chLabel}: ${z[ch]}`;
            bar.append(seg);
          }
          const legend = el('div', 'ps-zone-legend');
          for (const [ch, chLabel] of CHANNELS) { const s = el('span'); s.append(textNode(`${chLabel} `), el('b', null, String(z[ch]))); legend.append(s); }
          const kept = el('span');
          kept.append(textNode('kept the ball after '), el('b', null, `${z.kept} of ${z.total}`));
          legend.append(kept);
          line.append(bar, legend);
        }
        box.append(line);
      }
      return box;
    });
    E.entryBody.replaceChildren(...boxes);
    E.entryNote.textContent = 'Left, centre and right are the attacking team’s own, as it faces the goal it attacks. Kept: the team still had the ball in the zone a few seconds later.';
  }

  renderHow() {
    const a = this.analysis, body = this.el.howBody, notes = Array.isArray(a.notes) ? a.notes.filter((n) => typeof n === 'string' && n) : [];
    const items = Array.isArray(a.keyPasses) ? [
      'A shot is an attacker’s strike towards goal, found from the ball’s path and the players around it (a strike the camera missed is traced back from where the ball reappeared). It counts when the match state has a goal, or when what happened next confirms an attempt: the keeper reached the ball, it went on to the goal line, a goal kick or a corner followed at that end, or a defender stopped it straight after the strike. A pass to a team-mate, a keeper’s kick, the tracker jumping between objects and the same attempt shown again in a replay are left out; a rebound is a new shot.',
      'Strikes that may have been shots but were not confirmed are listed as possible shots: watch each one and mark it Shot or Not a shot; it counts once marked a shot.',
      'Every counted shot has one outcome: a goal; saved (the keeper stopped it); off target (wide or over: past the goal line, or a goal kick followed); blocked (an outfield player stopped it); or not seen. So the shots add up: on target + off target + blocked + not seen. Shot accuracy is on target of all shots, and in brackets of the shots not blocked.',
      `${XG_LABEL} is the chance a shot like this one is scored, from what was known when it was struck. ${(a.xgModel && a.xgModel.note) || ''} It is PitchIQ’s estimate, not an Opta or StatsBomb value.`,
      'A key pass is the last pass before a shot that did not score; an assist the last pass before a goal (none for a penalty, a direct free kick, a rebound, or after the other team had the ball). The most important passes are ranked by the chance they led to, the opponents they took out of the game, getting in behind the last line, the receiver’s space and the metres gained.',
      'A corner is counted from the ball placed at a corner flag and kicked, a crowd in that penalty area, and the match state’s corner kick (two of them, or the ball placed for a second and a half). Its kick is the last one from the flag: touches that walk the ball to the arc or set it up are not corners. Quick: taken within 12 s of the ball going out, when that moment is known (the shot that went out, or the match state’s stoppage, which can be some seconds late); short: passed to a team-mate instead of delivered into the box; straight after another: the same team’s corner at that end in the 90 s before.',
      'Offsides are estimates (see the Offsides card), never a referee’s or VAR’s decision.',
      'An entry is the ball moving into the final third or the penalty area with the team in possession, counted once per move; its channel is where it crossed into the zone.',
    ] : [
      'A shot is a strike towards goal, found from the ball’s path and the players around it. It counts when the match state has a goal, or when what happened next confirms it: the ball reached the goal area at speed and the keeper (or a player standing in the goal area) then had it, with an attacker on the ball when it was struck.',
      'Other strikes that may have been shots are listed as possible shots: on single-camera footage most strikes towards goal are something else (a cross, a back-pass, a clearance, the keeper’s kick). Watch each one and mark it Shot or Not a shot; it counts once marked a shot. Checked by eye on two test matches: the counted shots were real, and about 3 in 10 possible shots were.',
      'Saved means the keeper (or a player standing in the goal area) ended up with the ball; off target that the ball went past the goal line beside the goal or a goal kick followed; blocked that a defender stopped it before the goal area.',
      'A corner is counted when the ball is seen still by a corner flag and then kicked while players crowd that penalty area, or when the match state has the corner kick; what came of it is the play in the next few seconds.',
      'An entry is the ball moving into the final third or the penalty area with the team in possession, counted once per move; its channel is where it crossed into the zone.',
    ];
    const list = el('ul');
    for (const t of items.concat(notes)) list.append(el('li', null, t));
    body.replaceChildren(el('p', null, 'Everything here is read from the saved tracking of the whole match; nothing is detected again. Low or distant camera angles hide more of the play: the higher the camera, the more is seen.'), list);
  }

  // ---------- clips ----------
  watch(kind, list, k) {
    const item = list[k], w = clipWindow(item);
    if (!item || !w || !this.watchTo) return false;
    this.watching = {kind, list, k};
    const teams = this.teamLabels(), n = list.length, st = kind === 'shot' ? shotStatus(item, this.checks) : null;
    const roles = Array.isArray(item.roles) ? item.roles : [];
    const passWhat = roles.includes('assist') ? 'Assist' : roles.includes('key_pass') ? 'Key pass' : 'Important pass';
    const isPass = kind === 'pass' || kind === 'important';   // a key pass or assist, or one of the most important passes
    const what = isPass ? passWhat : kind === 'offside' ? (item.status === 'confirmed' ? 'Offside' : 'Possible offside')
      : !st ? 'Corner' : st.key === 'goal' ? 'Goal' : st.key === 'check' ? 'Possible shot' : st.key === 'not' ? 'Not a shot (your check)' : 'Shot';
    const title = `${what} · ${teams[item.team] || ''}`;
    const note = st && st.key === 'check' ? 'Was it a shot? Mark it Shot or Not a shot in the Attacking list.'
      : kind === 'offside' ? 'An estimate from the tracked positions, not the referee\'s or VAR\'s call.' : '';
    const finding = kind === 'shot' ? `${shotText(item)}${serviceText(item)}` : isPass ? passText(item) : kind === 'offside' ? offsideText(item) : cornerText(item);
    const details = [];
    if (kind === 'shot' && item.shooter && item.shooter.label) details.push(['Shot by', String(item.shooter.label)]);
    if (kind === 'shot' && typeof item.evidence === 'string' && item.evidence) details.push(['Seen', item.evidence]);
    if (kind === 'shot' && finite(item.xg)) details.push([XG_LABEL, `${xgText(item.xg)} (${xgBasis(item)})`]);
    if (kind === 'corner' && typeof item.evidence === 'string' && item.evidence) details.push(['Seen', item.evidence]);
    if (isPass && typeof item.why === 'string' && item.why) details.push(['Why it ranks', item.why]);
    if (kind === 'offside' && item.confirm && finite(item.confirm.t)) details.push(['Restart', `the other team restarted at ${clock(item.confirm.t)}`]);
    const badge = {shot: 'Shot', corner: 'Corner', pass: 'Pass', important: 'Pass', offside: 'Offside'}[kind] || 'Moment';
    return this.watchTo({moment: `${isPass ? 'pass' : kind}-${finite(item.t) ? item.t.toFixed(2) : k}`, start: 'leadup', seek: w.key, time: w.key, view: 'tracking', focus: [],
                         window: w, nav: (d) => this.step(d),
                         chip: {title, finding, badge, kind: 'positive', when: clock(item.t), team: teams[item.team] || '',
                                counter: n > 1 ? `${k + 1} of ${n}` : '', prev: k > 0, next: k < n - 1, note, details},
                         back: this.showTo ? {label: 'Attacking', title: 'Back to the Attacking list', go: () => this.reveal(kind, item)} : null});
  }
  reveal(kind, item) {
    // back from a clip: this dashboard shown again (the page's show option), scrolled to the shot or corner watched,
    // its Watch button focused; the list itself when the item is no longer in it. The scroll waits a turn and a frame:
    // the view just shown is laid out (and the stage fitted) after this one, which moved the list by a screen
    if (this.showTo) this.showTo();
    const b = item ? (this.watchButtons[kind] || new Map()).get(shotKey(item)) || null : null;
    const target = b || (kind === 'shot' ? this.el.shotList : kind === 'pass' ? this.el.passCard : kind === 'important' ? this.el.impCard
      : kind === 'offside' ? this.el.offCard : this.el.cornerCard);
    if (b && typeof b.focus === 'function') b.focus({preventScroll: true});
    const frame = typeof global.requestAnimationFrame === 'function' ? (f) => global.requestAnimationFrame(f) : (f) => f();
    if (target && typeof target.scrollIntoView === 'function') {
      setTimeout(() => frame(() => { if (target.isConnected !== false) target.scrollIntoView({block: 'center'}); }), 0);
    }
    return !!b;
  }
  step(d) {
    const w = this.watching;
    if (!w) return false;
    const k = w.k + (d < 0 ? -1 : 1);
    if (k < 0 || k >= w.list.length) return false;
    return this.watch(w.kind, w.list, k);
  }
}

global.AttackingStats = {create: (options) => new AttackingView(options), tally, shotPlace, clipWindow, shotText, clock, shotKey, counted, shotStatus, readChecks,
                         passText, importantText, offsideText, cornerText, serviceText, xgScale, xgBasis, XG_LABEL};
})(typeof window !== 'undefined' ? window : globalThis);
