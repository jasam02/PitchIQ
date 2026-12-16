"""Goal Analysis 2.0 in the key-moments coaching report of a full match: the goal card's review block and the ANALYZE GOAL
replay (coaching.js: goalPlan, the GoalReplay state machine, its panel, its goal-sequence timeline, the end summary, the
coach's review) and its host in index.html (the goal mark on the coach mark: drawCoachMark -> goalStep, goalMark,
goalKey, goalPlace), run in node on the two CAN-ISL level-7 reports whose goals carry a review
(moments_review_A/B.json.gz: soccer/moments/report.py as the backend rebuilt them on 2026-11-04 with goal_review.py; cut:
matchAnalysis dropped, moments kept when something names them, moreMoments emptied; goals, reviews and labels untouched).
A fake video clock plays in steps of one frame, the replay stepped on every drawn frame as the page's render does.

coaching.js (classes Plan, Card, Replay, Penalty, Corrections):
- goalPlan: the 20 s replay from the window's start, the 15 s setting (max(window start, end - 15), the moments before it
  skipped and greyed), a penalty's two segments, the categories as goal_review.CATEGORIES has them;
- the card: the compact line (goal time, scoring v conceding team, the replay window), how the goal developed, the
  classification chips (glyph and words), the verified key moments, the review status, ANALYZE GOAL, the 15 s / 20 s
  setting (localStorage, also when it throws), a review that failed said quietly with no button, the breakdown kept;
- the replay: the first auto pause at the key moment's time (seeked to its key frame), the popup's text, the players
  drawn, Continue without an immediate pause again, the next pause, Next, Previous, Replay moment, manual seeks back and
  forward, Auto Pause off (labels for 2.5 s of play, no pause), Replay without pauses, a playback rate of 2 and a tick
  that jumped past a moment, the browser refusing playback (READY with Play), match data still loading (SEEKING, never
  paused on a moment whose frame is not there), the report shown meanwhile, the end summary, Exit;
- a penalty: the play that won it, the jump (SEEKING) to the kick, COMPLETE after it;
- the coach's review: a correction posted (mock fetch) with the body the backend accepts, the review the backend merges
  (goal_review.apply_correction + merge, run here) swapped into the card and the replay; a removed moment skipped by the
  replay and struck through; reclassify from the popup, retime, add at the video's time, approve, undo, a refusal.
index.html (class PageGlue, the coach-mark block and the goal glue run in node with the real coaching.js): the replay on
the page's clock and coach mark (the key frame's overlay with the colour language, the board's diagram on the same
frame, the people followed between pauses), Escape through EXITING to normal playback, a seek of the transport, the
panel beside the picture, under it on a narrow stage and over the corner away from the reviewed player in full screen;
the markup, the wiring, ASCII and CRLF.

Run:  python -m unittest test_goal_review_panel          (from this directory)
"""
import copy
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from soccer.moments import goal_review as grv  # noqa: E402
from test_coaching_panel import COACH_BLOCK_END, js_function, page, page_script, span  # noqa: E402
from test_moments_panel import INFO, PROFILE, RUN  # noqa: E402


def readable(label, short=False):
    """coaching.js readableLabel: 'Team A \u00b7 Player 9', '... (unconfirmed)' for a label with '?'; short: without the team."""
    import re as _re
    m = _re.match(r'^([AB])-0*(\d{1,3})(\?)?$', label)
    if m:
        full = f"Team {m.group(1)} \u00b7 Player {m.group(2)}" + (' (unconfirmed)' if m.group(3) else '')
    elif _re.match(r'^[AB]-(?:\?|P[0-9]+$)', label):
        full = f"Team {label[0]} \u00b7 unidentified player"
    elif _re.match(r'^U-P[0-9]+$', label):
        full = 'unidentified player'
    else:
        full = label
    return _re.sub(r'^Team [AB] \u00b7 ', '', full) if short else full


NODE = shutil.which('node')
FILES = [os.path.join(ROOT, name) for name in ('tactical.js', 'coaching.js')]
FPS = 25.000080239880965
DOT, DASH = chr(0xb7), chr(0x2013)
GLUE_START = '/* ---------- Goal Analysis 2.0: ANALYZE GOAL (coaching.js GoalReplay) on this clock and this coach mark ----------'
GLUE_END = "document.addEventListener('keydown',e=>{if(e.key==='Escape'&&coachMark&&!editor)clearCoachMark();});"


def fixture(team):
    with gzip.open(os.path.join(HERE, f'moments_review_{team}.json.gz'), 'rt', encoding='utf-8') as handle:
        return json.load(handle)


REPORT_A, REPORT_B = fixture('A'), fixture('B')


def goal(report, gid):
    return next(g for grp in ('scored', 'conceded') for g in report['goals'][grp] if g['id'] == gid)


def review(report, gid):
    return goal(report, gid)['review']


def km(report, gid, mid):
    return next(m for m in review(report, gid)['keyMoments'] if m['id'] == mid)


def match_result(report, renumber=False):
    """The full match's result object as the page loads it: the report's people with their labels (renumber: the page's
    own labels, A-01.., as after a roster correction)."""
    ids = sorted(set(report['labels']) | {p['id'] for grp in ('scored', 'conceded') for g in report['goals'][grp]
                                          for m in g['review'].get('keyMoments', []) for p in m.get('players', [])})
    shown = {pid: (f'{pid[0]}-{k + 1:02d}' if renumber else report['labels'].get(pid, pid))
             for team in 'AB' for k, pid in enumerate(p for p in ids if p[0] == team)}
    people = [{'id': i, 'display': shown[i], 'team': i[0], 'role': 'PLAYER', 'status': 'ACTIVE'} for i in ids]
    return {'version': 3, 'video': INFO['video'], 'matchLevel': {'matchId': RUN[len('match-'):], 'segments': 33},
            'match': {'players': people, 'goalkeepers': [], 'referees': [], 'retired': [], 'excluded': [], 'withdrawn': []},
            'frames': [{'frame': 250, 'time': 10.0, 'people': []}, {'frame': 144700, 'time': 5788.0, 'people': []}], 'tactical': {}}


def answer(report):
    return {'state': 'ready', 'report': report, 'profile': dict(PROFILE, source='team' if report['team'] == 'A' else 'other team')}


def merged(report, gid, *bodies):
    """What the server answers to the last of these corrections (fullmatch/routes.py goal_reviews_post): the stored
    corrections and the goal's review with them merged, by the backend's own functions."""
    store = {'version': 1, 'goals': {}}
    for body in bodies:
        grv.apply_correction(store, copy.deepcopy(body))
    return {'corrections': store, 'review': grv.merge(review(report, gid), store['goals'].get(gid))}


DOM = r"""
const round4 = (x) => typeof x === 'number' ? Math.round(x * 1e4) / 1e4 : x;
function recorder(log) {
  return new Proxy({}, {get: (o, k) => k in o ? o[k] : k === 'measureText' ? (s) => ({width: String(s).length * 6}) : (...a) => { log.push([k, ...a.map(round4)]); },
                        set: (o, k, v) => { o[k] = v; log.push(['set', k, round4(v)]); return true; }});
}

class Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this.parentElement = null; this.attrs = {}; this.dataset = {}; this.style = {}; this.listeners = {};
    this.hidden = false; this.disabled = false; this.value = ''; this.checked = false; this.own = ''; this.cls = ''; this.title = ''; this.id = ''; this.open = false;
    this.rect = null; this.offsetWidth = 0; this.offsetHeight = 0; this.clientWidth = 0; this.log = null; this.width = 0; this.height = 0;
    const self = this;
    this.classList = {add: (...c) => c.forEach((x) => self.mark(x, true)), remove: (...c) => c.forEach((x) => self.mark(x, false)),
                      toggle: (c, on) => { const want = on === undefined ? !self.classes().includes(c) : !!on; self.mark(c, want); return want; },
                      contains: (c) => self.classes().includes(c)};
  }
  get className() { return this.cls; }
  set className(v) { this.cls = String(v); }
  classes() { return this.cls.split(/\s+/).filter(Boolean); }
  mark(c, on) { const s = new Set(this.classes()); if (on) s.add(c); else s.delete(c); this.cls = [...s].join(' '); }
  get textContent() { return this.own + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.own = String(v); this.clear(); }
  clear() { for (const c of this.children) c.parentElement = null; this.children = []; }
  append(...cs) { for (const c of cs) { if (c.parentElement && c.parentElement.removeChild) c.parentElement.removeChild(c); c.parentElement = this; this.children.push(c); } }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentElement = null; }
  replaceChildren(...cs) { this.own = ''; this.clear(); this.append(...cs); }
  remove() { if (this.parentElement) this.parentElement.removeChild(this); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  getBoundingClientRect() { return this.rect || {left: 0, top: 0, width: 1000, height: 30, right: 1000, bottom: 30}; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  fire(t, extra) {
    const e = Object.assign({type: t, target: this, defaultPrevented: false, stopped: false}, extra || {});
    e.preventDefault = () => { e.defaultPrevented = true; }; e.stopPropagation = () => { e.stopped = true; };
    for (let n = this; n && !e.stopped; n = n.parentElement) { if (typeof n['on' + t] === 'function') n['on' + t](e); for (const f of n.listeners[t] || []) f(e); }
    return e;
  }
  click() { if (this.disabled) return null; return this.fire('click'); }
  contains(n) { for (let x = n; x; x = x.parentElement) if (x === this) return true; return false; }
  focus() { globalThis.document.activeElement = this; }
  scrollIntoView() {}
  getContext() { return recorder(this.log = this.log || []); }
}
globalThis.document = {createElement: (t) => new Node(t), createElementNS: (ns, t) => new Node(t), body: new Node('body'), activeElement: null,
                       createTextNode: (t) => ({nodeType: 3, textContent: String(t), parentElement: null})};
globalThis.localStorage = {store: {}, getItem(k) { return k in this.store ? this.store[k] : null; }, setItem(k, v) { this.store[k] = String(v); }};
globalThis.devicePixelRatio = 1;
globalThis.addEventListener = () => {};
"""

HELPERS = r"""
const out = {}, job = globalThis.job;
const copy = (x) => JSON.parse(JSON.stringify(x));
const all = (n, acc = []) => { acc.push(n); for (const c of n.children || []) all(c, acc); return acc; };
const find = (root, pred) => all(root).filter((n) => n instanceof Node && pred(n));
const one = (root, pred, what) => { const f = find(root, pred); if (!f.length) throw new Error('nothing: ' + what); return f[0]; };
const settle = async () => { for (let k = 0; k < 60; k++) await new Promise((r) => setImmediate(r)); };
const FPS = job.fps;
const answers = (job.answers || []).slice(), posts = [], asked = [];
const api = async (url) => {
  asked.push(url);
  if (url.startsWith('/api/coaching/moments')) { const team = new URLSearchParams(url.split('?')[1] || '').get('team'); if (job.moments[team]) return copy(job.moments[team]); }
  throw Object.assign(new Error('NOT FOUND'), {status: 404});
};
const post = async (url, body) => {
  posts.push({url, body: copy(body)});
  const a = answers.shift();
  if (!a) throw Object.assign(new Error('no answer'), {status: 500});
  if (a.status) throw Object.assign(new Error(a.error || 'refused'), {status: a.status});
  return copy(a);
};
const controlsOf = () => { const sel = (x) => Object.assign(new Node('select'), {value: x}); return {team: sel(job.team || 'A'), range: sel('whole'), custom: new Node('span'), t0: new Node('input'), t1: new Node('input'), setup: new Node('div'), generate: new Node('button'), pdf: new Node('button')}; };
const panelOf = (pop) => ({hidden: !!pop.hidden, mode: pop.dataset.mode || '', state: pop.dataset.state || '', tone: pop.dataset.tone || '', text: pop.textContent,
  parts: Object.fromEntries(find(pop, (n) => ['category', 'title', 'time', 'players', 'role', 'confidence', 'what', 'why', 'other', 'pointer', 'state', 'flash'].includes(n.dataset.gr)).map((n) => [n.dataset.gr, n.textContent])),
  buttons: find(pop, (n) => n.tagName === 'BUTTON' && n.dataset.gr).map((n) => [n.dataset.gr, n.textContent, !!n.disabled]),
  legend: find(pop, (n) => n.dataset.kind !== undefined && n.parentElement && n.parentElement.dataset.gr === 'legend').map((n) => [n.dataset.kind, n.textContent]),
  notes: find(pop, (n) => n.dataset.gr === 'note').map((n) => n.textContent), detail: find(pop, (n) => n.dataset.gr === 'detail-row').map((n) => n.textContent),
  auto: (find(pop, (n) => n.dataset.gr === 'auto')[0] || {}).checked, sections: find(pop, (n) => n.tagName === 'SECTION').map((n) => [n.dataset.gr, n.textContent]),
  sectionCls: find(pop, (n) => n.tagName === 'SECTION').map((n) => n.className),
  factors: find(pop, (n) => n.dataset.factor).map((n) => n.textContent), corner: pop.dataset.corner || '', cls: pop.className});
const barOf = (bar) => ({hidden: !!bar.hidden, text: bar.textContent,
  markers: find(bar, (n) => n.dataset.gr === 'marker').map((n) => ({id: n.dataset.moment, cls: n.className, label: n.getAttribute('aria-label'), text: n.textContent, left: n.style.left, disabled: !!n.disabled, current: n.getAttribute('aria-current')})),
  parts: find(bar, (n) => n.tagName === 'I' && n.dataset.part !== undefined).map((n) => [n.dataset.part, n.style.left, n.style.width, n.title]),
  lanes: find(bar, (n) => n.className === 'gr-lane').map((n) => n.style.flex), gap: (find(bar, (n) => n.dataset.gr === 'gap')[0] || {textContent: null}).textContent,
  now: find(bar, (n) => n.className === 'gr-now').map((n) => [!!n.hidden, n.style.left || ''])});
"""

VIEW = r"""
const v = {t: 0, w: 1000, paused: true, rate: 1, seeks: [], from: [], plays: 0, refuse: false, waiting: () => false, visible: true};
const marks = [], begun = [], ends = [];
const pop = Object.assign(new Node('div'), {id: 'grPop', hidden: true}), bar = Object.assign(new Node('div'), {id: 'grBar', hidden: true});
let view = null;
const host = {now: () => v.t, paused: () => v.paused, rate: () => v.rate, fps: () => FPS, wall: () => v.w,
  play: () => { v.plays++; if (v.refuse) return Promise.reject(Object.assign(new Error('play() was not allowed'), {name: 'NotAllowedError'})); v.paused = false; return Promise.resolve(); },
  pause: () => { v.paused = true; }, seek: (t) => { v.from.push(round4(v.t)); v.seeks.push(round4(t)); v.t = t; if (view) view.goalSeeking(); },
  waiting: (t) => !!v.waiting(t), key: (m) => (m.draw && m.draw.ev && Number.isFinite(m.draw.ev.seek)) ? m.draw.ev.seek : m.seek,
  mark: (m, how) => marks.push([m ? m.id : null, how || null, m && m.draw ? (m.draw.focus || []).join(',') : '']),
  begin: (p) => begun.push(p.goalId), end: () => ends.push(round4(v.t)), visible: () => v.visible, place: () => {}, els: {pop, bar}};
const video = {};
Object.defineProperty(video, 'currentTime', {get: () => v.t, set: (t) => { v.t = t; }});
const main = new Node('div'), side = new Node('aside'), grid = new Node('div');
grid.append(main, side);
if (job.storage === 'throws') globalThis.localStorage = {getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); }};
if (job.storage === 'fifteen') globalThis.localStorage.setItem('pitchiq.goalReplay.seconds', '15');
view = Coaching.create({main, side, banner: new Node('div'), controls: controlsOf(), api, post, run: () => job.run, video, board: {colours: {A: '#b98cff', B: '#f6b564'}},
                        jump: () => true, watch: () => true, heading: {title: new Node('h2'), lede: new Node('p')}, media: {matches: false, addEventListener() {}}, goal: () => host});
view.load(job.result, job.info); view.setActive(true); await settle();
const gr = () => view.gr;
const frame = () => { v.w += 1 / FPS; if (!v.paused) v.t += v.rate / FPS; view.goalStep(); };
const stall = (s) => { v.w += s; if (!v.paused) v.t += s * v.rate; };   // the page drew no frame for s seconds while the video played
const run = (s) => { for (let k = 0; k < Math.round(s * FPS); k++) frame(); };
const until = (pred, s) => { for (let k = 0; k < Math.round((s || 60) * FPS); k++) { if (pred()) return true; frame(); } return !!pred(); };
const card = (gid) => one(main, (n) => n.tagName === 'ARTICLE' && n.dataset.goal === gid, 'card ' + gid);
const box = (gid) => one(card(gid), (n) => n.dataset.km === 'goal-review', 'review block ' + gid);
const analyze = (gid) => one(card(gid), (n) => n.dataset.km === 'analyze-goal', 'ANALYZE GOAL').click();
const btn = (key) => one(pop, (n) => n.tagName === 'BUTTON' && n.dataset.gr === key, 'panel button ' + key);
const st = () => { const g = gr(); return g ? {state: g.state, active: g.active ? g.active.id : null, t: round4(v.t), paused: v.paused, consumed: [...g.consumed].sort(), label: g.label ? g.label.id : null, auto: g.autoPause} : null; };
const panel = () => panelOf(pop), timeline = () => barOf(bar);
const userSeek = (t) => { v.t = t; view.goalSeeking(); };
"""

PAGE_PRELUDE = r"""
let result = job.result, wallMs = 1e6; const info = {video: {fps: FPS, width: 1920, height: 1080}};
globalThis.performance = {now: () => wallMs};
let mode = null, editor = null, fits = 0, invalidated = 0;
const shown = [], selected = [], seeks = [], drawn = [], listeners = {}, keys = [], rings = [];
const closeEditor = () => {}, select = (id) => selected.push(id), fitStage = () => { fits++; };
const views = {active: 'tracking', show(name) { shown.push(name); this.active = name; }};
const video = {currentTime: 0, paused: true, playbackRate: 1, plays: 0, pause() { this.paused = true; }, play() { this.plays++; this.paused = false; return Promise.resolve(); },
               addEventListener(t, f) { (listeners[t] = listeners[t] || []).push(f); }};
const fire = (t) => { for (const f of listeners[t] || []) f(); };
const playback = {seek: (t) => { seeks.push(round4(t)); video.currentTime = Math.max(0, t); fire('seeking'); }, toggle: () => { if (video.paused) video.play(); else video.pause(); }};
const els = {}, $ = (id) => els[id] || (els[id] = Object.assign(new Node('div'), {id}));
for (const id of ['coachChip', 'grPop', 'grBar']) { $(id).hidden = true; }
for (const id of ['coachChip', 'screen', 'grPop', 'grBar', 'transport']) $('stageWrap').append($(id));
$('screen').rect = {left: 14, top: 14, width: 1000, height: 562, right: 1014, bottom: 576};
$('stageWrap').rect = {left: 0, top: 0, width: 1400, height: 700, right: 1400, bottom: 700}; $('stageWrap').clientWidth = 1400;
$('transport').offsetHeight = 50; $('transport').rect = {left: 0, top: 640, width: 1400, height: 50, right: 1400, bottom: 690};
$('grBar').rect = {left: 14, top: 590, width: 1372, height: 44, right: 1386, bottom: 634};
$('grPop').offsetWidth = 336; $('grPop').offsetHeight = 220;
document.querySelector = (s) => s === '.app-header' ? {offsetHeight: 60} : s === '#viewBoard .board.media' ? $('boardMedia') : null;
document.addEventListener = (t, f) => { if (t === 'keydown') keys.push(f); };
document.fullscreenElement = null; document.hidden = false;
const canvas = {width: 1920, height: 1080};
const tactical = {overlays: [], colours: {A: '#b98cff', B: '#f6b564'}, invalidate: () => { invalidated++; }};
const COLORS = {A: '#b98cff', B: '#f6b564'};
const timestamp = (t) => `${Math.floor(t / 60).toString().padStart(2, '0')}:${(t % 60).toFixed(2).padStart(5, '0')}`;
const real = globalThis.Coaching;
const Coaching = Object.assign({}, real, {
  drawVideo: (c, spec, w, h, colours, labels, o) => {
    drawn.push(['video', (spec.elements || []).filter((e) => e.type === 'focus').map((e) => `${e.id}:${e.semantic || ''}`).join(','), o ? o.tone || null : null]);
    const log = []; real.drawVideo(recorder(log), spec, w, h, colours, labels, o); rings.push([...new Set(log.filter((x) => x[0] === 'set' && x[1] === 'strokeStyle').map((x) => x[2]))]);
  },
  drawBoard: (c, g, spec, colours, state, labels, o) => { drawn.push(['board', (spec.elements || []).filter((e) => e.type === 'focus').map((e) => e.id).join(','), o ? o.tone || null : null]); },
  drawFollow: (c, follow, o) => { drawn.push(['follow', o.mode, o.mode === 'video' ? [...o.people.keys()].filter((id) => (follow.focus || []).some((f) => f.id === id)).join(',') : 'board', o.tone || null]); }});
FRAMEINDEX
BLOCK
GLUE
const main = new Node('div'), side = new Node('aside'), grid = new Node('div');
grid.append(main, side);
const coaching = Coaching.create({main, side, banner: new Node('div'), controls: controlsOf(), api, post, run: () => job.run, video, board: tactical,
                                  jump: (ev) => jumpToEvidence(ev), watch: (ev) => watchMoment(ev), heading: {title: new Node('h2'), lede: new Node('p')},
                                  media: {matches: false, addEventListener() {}}, goal: () => goalHostOf()});
coaching.load(result, info); coaching.setActive(true); await settle();
const draw = () => { const i = frameIndex(video.currentTime); drawCoachMark(i); return i; };
const play = (s) => { for (let k = 0; k < Math.round(s * FPS); k++) { wallMs += 1000 / FPS; if (!video.paused) video.currentTime += video.playbackRate / FPS; draw(); } };
const card = (gid) => one(main, (n) => n.tagName === 'ARTICLE' && n.dataset.goal === gid, 'card ' + gid);
const btn = (key) => one($('grPop'), (n) => n.tagName === 'BUTTON' && n.dataset.gr === key, 'panel button ' + key);
const gstate = () => coaching.gr ? {state: coaching.gr.state, active: coaching.gr.active ? coaching.gr.active.id : null, t: round4(video.currentTime), paused: video.paused} : null;
const panel = () => panelOf($('grPop'));
"""

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
(async () => {
  const results = [];
  for (const job of input.jobs) {
    const sandbox = {console, setImmediate, setTimeout: (f) => setImmediate(f), clearTimeout: (h) => { if (h) clearImmediate(h); }, URLSearchParams, job};
    sandbox.window = sandbox;
    vm.createContext(sandbox);
    vm.runInContext(input.dom, sandbox, {filename: 'dom.js'});
    for (const path of input.files) vm.runInContext(fs.readFileSync(path, 'utf8'), sandbox, {filename: path});
    const body = input.helpers + '\n' + (job.kind === 'page' ? input.page : input.view) + '\n' + job.script + '\nreturn out;';
    results.push(await vm.runInContext(`(async () => {\n${body}\n})()`, sandbox, {filename: 'job.js'}));
  }
  process.stdout.write(JSON.stringify(results));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def glue_of(src):
    """The goal glue of the page script: from its heading comment to its last line (the hidden page's timeupdate)."""
    a = src.index(GLUE_START)
    return src[a:src.index('\n', src.index("video.addEventListener('timeupdate'", a))]


def page_parts():
    src = page_script(page())
    block = span(src, 'let coachMark=null;', COACH_BLOCK_END)
    return PAGE_PRELUDE.replace('FRAMEINDEX', js_function(src, 'frameIndex')).replace('BLOCK', block).replace('GLUE', glue_of(src))


def run(*jobs):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'runner.js')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(RUNNER)
        data = {'files': FILES, 'dom': DOM, 'helpers': HELPERS, 'view': VIEW, 'page': page_parts(), 'jobs': list(jobs)}
        done = subprocess.run([NODE, path], input=json.dumps(data), capture_output=True, text=True, encoding='utf-8', timeout=600)
    if done.returncode:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def job(script, report_a=None, report_b=None, **kw):
    a, b = report_a or REPORT_A, report_b or REPORT_B
    return dict({'kind': 'view', 'script': script, 'run': RUN, 'fps': FPS, 'info': INFO, 'team': 'A',
                 'result': match_result(a), 'moments': {'A': answer(a), 'B': answer(b)}}, **kw)


def page_job(script, report=None, frames=None, **kw):
    r = report or REPORT_A
    res = match_result(r)
    res['frames'] = frames if frames is not None else goal_frames(r, 'goal-508.0')
    moments = kw.pop('moments', {'A': answer(REPORT_A), 'B': answer(REPORT_B)}) or {'A': answer(r), 'B': answer(REPORT_B)}
    return dict({'kind': 'page', 'script': script, 'run': RUN, 'fps': FPS, 'info': INFO, 'team': r['team'], 'result': res,
                 'moments': moments}, **kw)


def goal_frames(report, gid, pad=40):
    """Frames of a goal's replay for the page's view: every frame from the window's start to its end, each person a key
    moment draws at the box (normalized) and the board position its key frame's evidence gives (held still)."""
    rv = review(report, gid)
    boxes, pitch = {}, {}
    for m in rv['keyMoments']:
        a = m.get('annotation') or {}
        ov = a.get('videoOverlay') or {}
        for e in ov.get('elements', []):
            if e.get('type') in ('focus', 'support', 'player') and isinstance(e.get('box'), list) and e.get('id'):
                b = e['box']
                boxes.setdefault(e['id'], [round(b[0] / ov['width'], 5), round(b[1] / ov['height'], 5), round(b[2] / ov['width'], 5), round(b[3] / ov['height'], 5)])
        for e in (a.get('diagram') or {}).get('elements', []):
            if e.get('id') and isinstance(e.get('x'), (int, float)):
                pitch.setdefault(e['id'], [e['x'], e['y']])
    segs = rv['replayConfiguration']['segments']
    frames = []
    for s in segs:
        for f in range(int(s['t0'] * FPS) - pad, int(s['t1'] * FPS) + pad):
            frames.append({'frame': f, 'time': round(f / FPS, 6),
                           'people': [{'id': pid, 'box': box, 'pitch': pitch.get(pid)} for pid, box in sorted(boxes.items())]})
    return frames


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Plan(unittest.TestCase):
    """goalPlan on the CAN-ISL reviews: the replay window, the 15 s setting, a penalty's two segments."""

    @classmethod
    def setUpClass(cls):
        # a coach-added moment at 490.0 s (inside goal-508.0's window, before its 15 s start) by the backend's own merge
        added = merged(REPORT_A, 'goal-508.0', {'goalId': 'goal-508.0', 'action': 'add', 't': 490.0, 'classification': 'UNDETERMINED', 'side': 'conceding',
                                                'title': 'Throw-in conceded', 'text': 'The ball went out off a red player.', 'players': []})['review']
        cls.added = added
        cls.out = run(job(r"""
out.plans = {};
for (const g of [...job.moments.A.report.goals.scored, ...job.moments.A.report.goals.conceded]) for (const s of [20, 15]) {
  const p = Coaching.goalPlan(g.review, {seconds: s, fps: FPS});
  out.plans[g.id + '@' + s] = {start: p.start, end: p.end, from: p.from, seconds: p.seconds, segments: p.segments, leadS: p.leadS, autoPause: p.autoPause,
                               moments: p.moments.map((m) => ({id: m.id, t: m.t, seek: m.seek, frame: m.frame, ok: m.ok, skipped: m.skipped, tone: m.tone, focus: m.draw.focus, tier: m.draw.tier}))};
}
for (const s of [20, 15]) { const p = Coaching.goalPlan(job.added, {seconds: s, fps: FPS}); out['added@' + s] = p.moments.map((m) => [m.id, m.ok, m.skipped, m.coach]); }
out.none = [Coaching.goalPlan(null), Coaching.goalPlan({state: 'error'}), Coaching.goalPlan({state: 'ready'})];
out.categories = Coaching.GR_CATEGORIES;
""", added=added))[0]

    def test_the_twenty_second_replay(self):
        for g in REPORT_A['goals']['scored'] + REPORT_A['goals']['conceded']:
            rv, p = g['review'], self.out['plans'][g['id'] + '@20']
            with self.subTest(goal=g['id']):
                self.assertEqual(p['start'], rv['window']['t0'], 'from the window start')
                self.assertEqual(p['start'], rv['replayConfiguration']['start'])
                self.assertEqual(p['end'], rv['replayConfiguration']['segments'][-1]['t1'])
                self.assertEqual([(s['t0'], s['t1']) for s in p['segments']], [(s['t0'], s['t1']) for s in rv['replayConfiguration']['segments']])
                self.assertEqual((p['seconds'], p['leadS'], p['autoPause']), (20, 2.0, True))
                self.assertEqual([m['id'] for m in p['moments']], [m['id'] for m in rv['keyMoments']], 'in time order')
                self.assertEqual([(m['t'], m['seek'], m['frame']) for m in p['moments']],
                                 [(x['t'], x['seek'], x['frame']) for x in rv['replayConfiguration']['pauses']], 'the pauses of the replay configuration')
                self.assertTrue(all(m['ok'] and not m['skipped'] for m in p['moments']))
        self.assertAlmostEqual(self.out['plans']['goal-508.0@20']['end'] - self.out['plans']['goal-508.0@20']['start'], 22.27, places=2)

    def test_the_fifteen_second_setting(self):
        for g in REPORT_A['goals']['scored'] + REPORT_A['goals']['conceded']:
            w, p = g['review']['window'], self.out['plans'][g['id'] + '@15']
            with self.subTest(goal=g['id']):
                self.assertAlmostEqual(p['start'], max(w['t0'], w['end'] - 15), places=6)
                self.assertEqual(p['from'], w['t0'], 'the timeline still begins at the window start (greyed before the replay start)')
                self.assertEqual(p['seconds'], 15)
        self.assertAlmostEqual(self.out['plans']['goal-508.0@15']['start'], 492.39, places=6)
        # the CAN-ISL moments all lie in the last 15 s; a coach-added moment at 08:10 is skipped at 15 s, not at 20 s
        self.assertEqual(self.out['added@20'][0], ['manual-1', True, False, True])
        self.assertEqual(self.out['added@15'][0], ['manual-1', False, True, True])
        self.assertTrue(all(m[1] for m in self.out['added@15'][1:]))

    def test_a_penalty_has_two_segments(self):
        p = self.out['plans']['goal-4180.6@20']
        self.assertEqual([s['label'] for s in p['segments']], ['The play that won the penalty', 'The penalty kick'])
        self.assertEqual((p['segments'][1]['t0'], p['segments'][1]['t1']), (4177.58, 4182.08))
        self.assertEqual([m['id'] for m in p['moments']], ['gr-4180.6-1'])

    def test_what_each_moment_draws(self):
        p = self.out['plans']['goal-508.0@20']
        self.assertEqual([m['focus'] for m in p['moments']], [km(REPORT_A, 'goal-508.0', m['id'])['annotation']['players'] for m in p['moments']])
        self.assertEqual([m['tier'] for m in p['moments']], ['world', 'world', 'pinned'])
        self.assertEqual([m['tone'] for m in p['moments']], ['error', 'caution', 'good'])

    def test_nothing_without_a_ready_review(self):
        self.assertEqual(self.out['none'], [None, None, None])

    def test_the_categories_are_the_backends(self):
        self.assertEqual({k: {'label': v['label'], 'title': v['title'], 'tone': v['tone']} for k, v in grv.CATEGORIES.items()}, self.out['categories'])


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Card(unittest.TestCase):
    """The goal card's review block (Team A's report: two goals scored, two penalties conceded)."""

    @classmethod
    def setUpClass(cls):
        broken = copy.deepcopy(REPORT_A)
        broken['goals']['scored'][1]['review'] = {'version': '1', 'state': 'error', 'goalId': 'goal-1275.9', 'error': 'the match state has no row at this time'}
        cls.broken = broken
        script = r"""
const dumpBox = (gid) => { const b = box(gid); return {text: b.textContent, line: one(b, (n) => n.dataset.km === 'review-line', 'line').textContent,
  dev: (find(b, (n) => n.dataset.km === 'review-developed')[0] || {textContent: null}).textContent,
  chips: find(b, (n) => n.dataset.classification).map((n) => [n.dataset.classification, n.className, n.textContent, n.title]),
  count: (find(b, (n) => n.dataset.km === 'review-count')[0] || {textContent: null}).textContent, status: (find(b, (n) => n.dataset.km === 'review-status')[0] || {textContent: null}).textContent,
  analyze: find(b, (n) => n.dataset.km === 'analyze-goal').map((n) => [n.textContent, n.className, n.title]),
  seconds: find(b, (n) => n.dataset.seconds).map((n) => [n.dataset.seconds, n.getAttribute('aria-pressed')]), off: (find(b, (n) => n.dataset.km === 'review-off')[0] || {textContent: null}).textContent};
};
out.cards = {};
for (const gid of ['goal-508.0', 'goal-1275.9', 'goal-4180.6', 'goal-4684.8']) out.cards[gid] = dumpBox(gid);
out.kept = ['timeline', 'watch-buildup', 'breakdown'].map((k) => find(card('goal-508.0'), (n) => n.dataset.km === k).length);
out.order = card('goal-508.0').children[0].children.map((n) => n.dataset.km || n.className);
one(box('goal-508.0'), (n) => n.dataset.seconds === '15', '15 s').click();
out.after15 = {line: dumpBox('goal-508.0').line, other: dumpBox('goal-4684.8').line, pressed: dumpBox('goal-508.0').seconds, stored: globalThis.localStorage.store};
one(box('goal-508.0'), (n) => n.dataset.km === 'review-toggle', 'toggle').click();
const list = one(box('goal-508.0'), (n) => n.dataset.km === 'review-list', 'list');
out.list = find(list, (n) => n.tagName === 'LI' && n.dataset.moment).map((n) => [n.dataset.moment, n.dataset.status, n.className, one(n, (x) => x.dataset.km === 'review-title', 't').textContent]);
out.listControls = find(find(list, (n) => n.tagName === 'LI' && n.dataset.moment)[0], (n) => n.dataset.review).map((n) => n.dataset.review);
out.notes = find(list, (n) => n.dataset.km === 'review-notes').map((n) => n.textContent);
out.approve = find(list, (n) => n.dataset.km === 'review-approve').map((n) => [n.textContent, !!n.disabled]);
"""
        cls.out = run(job(script), job("out.line = one(box('goal-508.0'), (n) => n.dataset.km === 'review-line', 'line').textContent;", storage='fifteen'),
                      job("one(box('goal-508.0'), (n) => n.dataset.seconds === '15', '15').click(); out.line = one(box('goal-508.0'), (n) => n.dataset.km === 'review-line', 'l').textContent;",
                          storage='throws'),
                      job("out.cards = {}; for (const gid of ['goal-508.0', 'goal-1275.9']) { const b = box(gid); out.cards[gid] = {state: b.dataset.state, text: b.textContent, buttons: find(b, (n) => n.tagName === 'BUTTON').length}; }",
                          report_a=broken))

    def test_the_compact_line(self):
        c = self.out[0]['cards']
        self.assertEqual(c['goal-508.0']['line'], f'08:28 {DOT} Team A (white) v Team B (red) {DOT} Replay 08:07{DASH}08:29, 20 s')
        self.assertEqual(c['goal-1275.9']['line'], f'21:16 {DOT} Team A (white) v Team B (red) {DOT} Replay 20:55{DASH}21:17, 20 s')
        self.assertEqual(c['goal-4180.6']['line'], f'69:41 {DOT} Team B (red) v Team A (white) {DOT} Replay 67:19{DASH}67:41 and the penalty kick 69:37{DASH}69:42, 20 s')
        self.assertEqual(c['goal-508.0']['dev'], review(REPORT_A, 'goal-508.0')['summary']['developed'])

    def test_the_chips_count_and_status(self):
        c = self.out[0]['cards']['goal-508.0']
        self.assertEqual([x[0] for x in c['chips']], ['TECHNICAL_EXECUTION_ERROR', 'TACTICAL_ORGANIZATION_ERROR', 'SUCCESSFUL_TECHNICAL_ACTION'])
        self.assertEqual([x[2] for x in c['chips']], ['!Technical error 1', '!Tactical error 1', '\u2713Good technical action 1'], 'a glyph and words, never colour alone')
        self.assertEqual([x[1] for x in c['chips']], ['gr-chip t-error', 'gr-chip t-caution', 'gr-chip t-good'])
        self.assertEqual(c['chips'][0][3], 'Technical execution error')
        self.assertEqual(c['count'], '3 verified key moments')
        self.assertEqual(c['status'], 'Generated by PitchIQ')
        self.assertEqual(self.out[0]['cards']['goal-4180.6']['count'], '1 verified key moment')
        self.assertEqual([x[0] for x in self.out[0]['cards']['goal-4684.8']['chips']], ['TECHNICAL_EXECUTION_ERROR', 'SUCCESSFUL_TACTICAL_ACTION'])
        self.assertEqual(self.out[0]['cards']['goal-4684.8']['chips'][1][2], '\u2713Good tactical action 2')

    def test_analyze_goal_and_the_setting(self):
        c = self.out[0]['cards']['goal-508.0']
        self.assertEqual(c['analyze'][0][:2], ['ANALYZE GOAL', 'primary km-gr-go'])
        self.assertEqual(c['seconds'], [['15', 'false'], ['20', 'true']], 'default 20 s')
        a = self.out[0]['after15']
        self.assertEqual(a['line'], f'08:28 {DOT} Team A (white) v Team B (red) {DOT} Replay 08:12{DASH}08:29, 15 s')
        self.assertTrue(a['other'].endswith(f'Replay 76:18{DASH}76:34 and the penalty kick 78:01{DASH}78:06, 15 s'), 'every card follows the setting')
        self.assertEqual(a['pressed'], [['15', 'true'], ['20', 'false']])
        self.assertEqual(a['stored'], {'pitchiq.goalReplay.seconds': '15'})
        self.assertTrue(self.out[1]['line'].endswith('Replay 08:12\u201308:29, 15 s'), 'read back from localStorage')
        self.assertTrue(self.out[2]['line'].endswith('Replay 08:12\u201308:29, 15 s'), 'a localStorage that throws: this page keeps the setting')

    def test_the_breakdown_stays(self):
        self.assertEqual(self.out[0]['kept'], [1, 1, 1], 'the phase timeline, Watch build-up and Breakdown are still there')
        order = self.out[0]['order']
        self.assertLess(order.index('goal-review'), order.index('timeline'), 'the review under the title, before the phases')

    def test_the_review_list(self):
        o = self.out[0]
        self.assertEqual([x[:2] for x in o['list']], [['gr-508.0-1', 'system'], ['gr-508.0-2', 'system'], ['gr-508.0-3', 'system']])
        self.assertEqual([x[3] for x in o['list']], ['Loose ball not won', 'Caught too far forward', 'Finish from space'])
        self.assertEqual(o['listControls'], ['confirm', 'incorrect', 'reclassify', 'earlier', 'later', 'now', 'players', 'text', 'remove', 'reset'])
        self.assertEqual(o['notes'][0], ''.join(review(REPORT_A, 'goal-508.0')['notes']))
        self.assertEqual(o['approve'], [['Approve the review', False]])

    def test_a_failed_review_is_said_quietly(self):
        c = self.out[3]['cards']
        self.assertEqual(c['goal-1275.9']['state'], 'error')
        self.assertEqual(c['goal-1275.9']['text'], 'Goal analysis is not available for this goal: the match state has no row at this time')
        self.assertEqual(c['goal-1275.9']['buttons'], 0, 'no ANALYZE GOAL')
        self.assertGreater(c['goal-508.0']['buttons'], 0)


REPLAY = r"""
const snap = (name) => { out[name] = Object.assign(st(), {panel: panel(), timeline: timeline(), seeks: v.seeks.slice(), from: v.from.slice(), marks: marks.slice(), trail: gr() ? gr().trail.slice() : [],
                                                        ends: ends.slice(), begun: begun.slice()}); };
"""


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Replay(unittest.TestCase):
    """ANALYZE GOAL on goal-508.0 (Team A's report): the state machine on a fake clock, its panel and timeline."""

    @classmethod
    def setUpClass(cls):
        main = REPLAY + r"""
analyze('goal-508.0'); snap('started');
frame(); snap('playing');
until(() => gr().state === 'PAUSED_AT_MOMENT', 30); snap('first');
for (let k = 0; k < 5; k++) frame(); snap('held');
btn('continue').click(); frame(); snap('continued');
run(.4); snap('afterContinue');
until(() => gr().state === 'PAUSED_AT_MOMENT', 30); snap('second');
btn('next').click(); snap('next');
btn('prev').click(); snap('prev');
btn('replay').click(); snap('replaySeek');
frame(); until(() => gr().state === 'PAUSED_AT_MOMENT', 10); snap('replayed');
userSeek(500); snap('seekBack');
gr().cont(); until(() => gr().state === 'PAUSED_AT_MOMENT', 10); snap('again');
btn('continue').click(); frame(); userSeek(505.5); snap('seekForward');
until(() => gr().state === 'PAUSED_AT_MOMENT', 10); snap('third');
btn('next').click(); frame(); until(() => gr().state === 'COMPLETE', 10); snap('end');
one(pop, (n) => n.dataset.gr === 'finding' && n.dataset.moment === 'gr-508.0-1', 'finding link').click(); snap('link');
gr().restart(true); frame(); snap('restart');
gr().exit(); snap('exit');
"""
        auto = REPLAY + r"""
analyze('goal-508.0'); frame();
const box2 = one(pop, (n) => n.dataset.gr === 'auto', 'auto'); box2.checked = false; box2.fire('change'); snap('off');
const labels = []; let k = 0;
while (gr().state !== 'COMPLETE' && k++ < 40 * FPS) { frame(); const l = gr().label ? gr().label.id : null; if (!labels.length || labels[labels.length - 1][0] !== l) labels.push([l, round4(v.t), panel().parts.flash || null]); }
snap('done'); out.labels = labels;
btn('replay-plain').click(); frame(); k = 0;
const states = new Set(); while (gr().state !== 'COMPLETE' && k++ < 40 * FPS) { frame(); states.add(gr().state); }
out.plainStates = [...states]; snap('plain');
"""
        fast = REPLAY + r"""
analyze('goal-508.0'); frame(); v.rate = 2;
until(() => gr().state === 'PAUSED_AT_MOMENT', 30); snap('fast');
btn('continue').click(); frame(); v.rate = 1;
while (v.t < 503.6) frame();
v.t += .5; frame(); snap('jumped');
btn('continue').click(); frame(); stall(6); frame(); snap('stalled');
btn('continue').click(); frame(); stall(2); userSeek(503.0); snap('seekAfterStall');
"""
        refused = REPLAY + r"""
v.refuse = true; analyze('goal-508.0'); frame(); await settle(); frame(); snap('refused');
v.refuse = false; btn('play').click(); frame(); snap('played');
"""
        loading = REPLAY + r"""
v.waiting = () => true; analyze('goal-508.0'); for (let k = 0; k < 10; k++) frame(); snap('loadingStart');
v.waiting = (t) => Math.abs(t - 502.2184) < .01; frame(); snap('loaded');
until(() => gr().state !== 'PLAYING', 30); for (let k = 0; k < 5; k++) frame(); snap('loadingMoment');
v.waiting = () => false; frame(); snap('momentLoaded');
v.visible = false; btn('continue').click(); frame(); frame(); snap('hidden');
"""
        renumbered = REPLAY + "analyze('goal-508.0'); frame(); until(() => gr().state === 'PAUSED_AT_MOMENT', 30); snap('first');"
        cls.main, cls.auto, cls.fast, cls.refused, cls.loading, cls.renumbered = run(
            job(main), job(auto), job(fast), job(refused), job(loading), job(renumbered, result=match_result(REPORT_A, renumber=True)))

    def test_twenty_second_replay_starts_at_the_window(self):
        s = self.main['started']
        self.assertEqual(s['seeks'], [487.39], 'seeked to the replay start (the window start)')
        self.assertEqual(s['trail'], ['SEEKING'])
        p = self.main['playing']
        self.assertEqual((p['state'], p['paused']), ('PLAYING', False))
        self.assertEqual(p['panel']['mode'], 'status')
        self.assertIn('Playing', p['panel']['parts']['state'])
        self.assertIn('next key moment 08:22', p['panel']['parts']['state'])

    def test_the_first_auto_pause(self):
        f = self.main['first']
        self.assertEqual((f['state'], f['active'], f['paused']), ('PAUSED_AT_MOMENT', 'gr-508.0-1', True))
        self.assertEqual(f['seeks'][-1], 502.2184, "seeked to the key frame's centre")
        reached = f['from'][-1]
        self.assertGreaterEqual(reached, 502.188 - .5 / FPS - 1e-6, 'paused once the clock reached the pause time minus half a frame')
        self.assertLess(reached, 502.188 - .5 / FPS + 1 / FPS + 1e-6, 'within the frame that reached it')
        self.assertEqual(f['consumed'], ['gr-508.0-1'])
        self.assertEqual(f['marks'][-1], ['gr-508.0-1', 'key', 'B-P044'], 'the whole annotation on the key frame, the reviewed player highlighted')
        self.assertIn(['gr-508.0-1', 'follow', 'B-P044'], f['marks'], 'his ring followed him live through the lead-in')
        self.assertEqual(self.main['held']['state'], 'PAUSED_AT_MOMENT', 'it waits for the user: no timer')

    def test_the_popup(self):
        p = self.main['first']['panel']
        m = km(REPORT_A, 'goal-508.0', 'gr-508.0-1')
        self.assertEqual((p['mode'], p['tone']), ('moment', 'error'))
        self.assertEqual(p['parts']['category'], '!Technical error', 'tone colour plus a glyph and the words')
        self.assertEqual(p['parts']['title'], 'Loose ball not won')
        self.assertEqual(p['parts']['time'], f'08:22 {DOT} 1 of 3')
        self.assertEqual(p['parts']['players'], 'Players: ' + readable('B-01?'))
        self.assertEqual(p['parts']['role'], 'Cause candidate')
        self.assertEqual(p['parts']['confidence'], 'Evidence high, interpretation supported')
        self.assertEqual(p['parts']['what'], 'What happened. ' + m['popup']['what'])
        self.assertEqual(p['parts']['why'], 'Why it mattered. ' + m['popup']['why'])
        self.assertEqual(p['parts']['other'], 'Good technical action (other side). ' + m['popup']['other'])
        self.assertEqual(p['parts']['pointer'], 'Coaching pointer. ' + m['popup']['pointer'])
        self.assertEqual(p['legend'], [['error', 'error to review (amber ring)'], ['observed', 'what happened (solid line)']])
        self.assertEqual(p['detail'], [f"{x['label']}. {x['text']}" for x in m['expanded']])
        self.assertEqual([b[0] for b in p['buttons']], ['continue', 'replay', 'prev', 'next', 'exit'])
        self.assertEqual([b[1] for b in p['buttons']], ['Continue', 'Replay moment', '\u2039 Previous moment', 'Next moment \u203a', 'Exit goal analysis'])
        self.assertTrue(p['buttons'][2][2], 'no earlier moment')
        self.assertTrue(p['auto'], 'Auto pause on by default')
        now = {p['id']: p['display'] for p in match_result(REPORT_A, renumber=True)['match']['players']}['B-P044']
        self.assertNotEqual(now, 'B-01?')
        self.assertEqual(self.renumbered['first']['panel']['parts']['players'], f'Players: {readable(now)}', "the page's own label of the player now")

    def test_the_timeline(self):
        t = self.main['first']['timeline']
        self.assertFalse(t['hidden'])
        self.assertEqual([m['id'] for m in t['markers']], ['gr-508.0-1', 'gr-508.0-2', 'gr-508.0-3'])
        self.assertEqual([m['text'] for m in t['markers']], ['!', '!', '\u2713'])
        self.assertIn('selected', t['markers'][0]['cls'].split())
        self.assertEqual(t['markers'][0]['current'], 'true')
        self.assertEqual(t['markers'][0]['label'], '08:22 Technical error: Loose ball not won')
        self.assertEqual([p[0] for p in t['parts']], ['stoppage', 'context', 'sequence', 'aftermath'], 'the parts: the stoppage hatched, the sequence highlighted')
        self.assertEqual(t['lanes'], ['22.27 1 0'])
        self.assertAlmostEqual(float(t['markers'][0]['left'][:-1]), 100 * (502.188 - 487.39) / 22.27, places=1)

    def test_continue_does_not_pause_again_at_once(self):
        c = self.main['continued']
        self.assertEqual((c['state'], c['paused']), ('PLAYING', False))
        self.assertEqual(c['panel']['mode'], 'status', 'the popup closes while it plays')
        a = self.main['afterContinue']
        self.assertEqual(a['state'], 'PLAYING')
        self.assertGreater(a['t'], 502.2184 + .3, 'played on from the key frame')
        self.assertEqual(a['seeks'], self.main['first']['seeks'], 'no seek back to the moment')

    def test_the_next_pause(self):
        s = self.main['second']
        self.assertEqual((s['state'], s['active'], s['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-2', 503.8184))
        self.assertEqual((s['panel']['tone'], s['panel']['parts']['category']), ('caution', '!Tactical error'))
        self.assertEqual(s['panel']['parts']['players'], 'Players: ' + readable('B-06?'))
        self.assertEqual(s['consumed'], ['gr-508.0-1', 'gr-508.0-2'])

    def test_next_and_previous(self):
        n = self.main['next']
        self.assertEqual((n['state'], n['active'], n['t'], n['paused']), ('PAUSED_AT_MOMENT', 'gr-508.0-3', 507.4184, True), "Next: its key frame, paused")
        self.assertEqual(n['consumed'], ['gr-508.0-1', 'gr-508.0-2', 'gr-508.0-3'])
        self.assertEqual(n['panel']['buttons'][3][1], 'Play to the goal \u203a', 'after the last: on to the goal')
        p = self.main['prev']
        self.assertEqual((p['active'], p['t']), ('gr-508.0-2', 503.8184))
        self.assertEqual(p['consumed'], ['gr-508.0-1', 'gr-508.0-2'], 'consumed: it and every earlier one; the later one eligible again')

    def test_replay_moment(self):
        r = self.main['replaySeek']
        self.assertEqual(r['seeks'][-1], round(503.788 - 2.0, 4), 'max(segment start, t - leadS)')
        self.assertEqual(r['state'], 'SEEKING')
        self.assertNotIn('gr-508.0-2', r['consumed'])
        again = self.main['replayed']
        self.assertEqual((again['state'], again['active'], again['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-2', 503.8184), 'paused on it again')

    def test_manual_seeking(self):
        b = self.main['seekBack']
        self.assertEqual((b['state'], b['active'], b['consumed']), ('READY', None, []), 'a seek back makes the later moments eligible again')
        a = self.main['again']
        self.assertEqual((a['active'], a['t']), ('gr-508.0-1', 502.2184), 'so the first pauses again')
        f = self.main['seekForward']
        self.assertEqual((f['state'], f['active']), ('PLAYING', 'gr-508.0-2'), 'a seek forward: the skipped moment consumed without a pause, the active one updated')
        self.assertEqual(f['consumed'], ['gr-508.0-1', 'gr-508.0-2'])
        third = self.main['third']
        self.assertEqual((third['active'], third['t']), ('gr-508.0-3', 507.4184))

    def test_the_end_summary(self):
        e = self.main['end']
        rv = review(REPORT_A, 'goal-508.0')
        self.assertEqual((e['state'], e['t'], e['paused']), ('COMPLETE', 509.66, True))
        self.assertEqual(e['trail'][-1], 'COMPLETE')
        p = e['panel']
        self.assertEqual(p['mode'], 'end')
        self.assertEqual([s[0] for s in p['sections']], ['developed', 'scoring', 'conceding', 'classification', 'pointers'])
        self.assertEqual(set(p['sectionCls']), {'gr-sum'}, "not the timeline's absolutely placed .gr-part (they stacked over each other in the browser)")
        sec = dict(p['sections'])
        self.assertEqual(sec['developed'], 'How the goal developed' + rv['summary']['developed'])
        self.assertTrue(sec['scoring'].startswith('Team A (white) \u2014 what went well' + rv['summary']['scoring']))
        for f in rv['positiveFindings']:
            self.assertIn(f"{f['clock']} {f['title']} {DOT} {f['label']}", sec['scoring'])
        self.assertTrue(sec['conceding'].startswith('Team B (red) \u2014 what could improve' + rv['summary']['conceding']))
        for f in rv['improvementFindings']:
            self.assertIn(f"{f['clock']} {f['title']}", sec['conceding'])
        self.assertIn(rv['summary']['classification'], sec['classification'])
        self.assertEqual(p['factors'], ['Primary factor: Loose ball not won (Technical error, 08:22)', 'Final action: Finish from space (Good technical action, 08:27)'])
        self.assertEqual(sec['pointers'], 'Coaching pointers' + ''.join(f"{'Team A (white)' if x['team'] == 'A' else 'Team B (red)'}: {x['text']}" for x in rv['summary']['pointers']))
        self.assertEqual([b[0] for b in p['buttons'] if b[0] != 'finding'], ['replay-full', 'replay-plain', 'exit'])
        self.assertIn(rv['notes'][0], p['text'])
        link = self.main['link']
        self.assertEqual((link['state'], link['active'], link['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-1', 502.2184), "a finding's time opens its key moment")

    def test_replay_full_sequence_and_exit(self):
        r = self.main['restart']
        self.assertEqual((r['state'], r['seeks'][-1], r['consumed'], r['auto']), ('PLAYING', 487.39, [], True))
        x = self.main['exit']
        self.assertEqual(x['state'], 'INACTIVE')
        self.assertEqual(x['trail'][-2:], ['EXITING', 'INACTIVE'])
        self.assertTrue(x['panel']['hidden'])
        self.assertTrue(x['timeline']['hidden'])
        self.assertEqual(len(x['ends']), 1, 'the page told to drop the goal mark (normal playback), once')
        self.assertEqual(x['begun'], ['goal-508.0', 'goal-508.0'], 'begun by ANALYZE GOAL and by Replay full sequence')

    def test_auto_pause_off(self):
        self.assertEqual((self.auto['off']['auto'], self.auto['off']['state']), (False, 'PLAYING'))
        d = self.auto['done']
        self.assertEqual(d['state'], 'COMPLETE')
        self.assertNotIn('PAUSED_AT_MOMENT', d['trail'], 'no pause')
        labels = [x for x in self.auto['labels'] if x[0]]
        self.assertEqual([x[0] for x in labels], ['gr-508.0-1', 'gr-508.0-2', 'gr-508.0-3'], 'a brief label for each moment')
        self.assertEqual(labels[0][2], f'!Technical error Loose ball not won {DOT} 08:22')
        ends = {x[0]: self.auto['labels'][k + 1][1] for k, x in enumerate(self.auto['labels'][:-1]) if x[0]}
        self.assertAlmostEqual(ends['gr-508.0-1'] - 502.188, 503.788 - 502.188, delta=2 / FPS, msg='the next moment takes over its label')
        self.assertAlmostEqual(ends['gr-508.0-2'] - 503.788, 2.5, delta=2 / FPS, msg='shown for about 2.5 s of play')
        self.assertIn(['gr-508.0-1', 'follow', 'B-P044'], d['marks'], 'the annotation followed without a pause')

    def test_replay_without_pauses(self):
        self.assertNotIn('PAUSED_AT_MOMENT', self.auto['plainStates'])
        self.assertEqual(self.auto['plain']['state'], 'COMPLETE')
        self.assertFalse(self.auto['plain']['auto'])

    def test_playback_rate_and_a_tick_that_jumped(self):
        f = self.fast['fast']
        self.assertEqual((f['state'], f['active'], f['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-1', 502.2184), 'at 2x: paused and seeked back to the key frame')
        self.assertGreater(f['from'][-1], 502.168)
        j = self.fast['jumped']
        self.assertEqual((j['state'], j['active'], j['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-2', 503.8184), 'a drawn frame 0.5 s late still pauses on the moment it jumped past')
        st = self.fast['stalled']
        self.assertEqual((st['state'], st['active'], st['t']), ('PAUSED_AT_MOMENT', 'gr-508.0-3', 507.4184),
                         'no frame drawn for 6 s (a hidden or occluded page): the next step pauses on the moment passed and seeks back')
        a = self.fast['seekAfterStall']
        self.assertEqual((a['state'], a['active'], a['consumed']), ('PLAYING', 'gr-508.0-1', ['gr-508.0-1']), 'a seek of the user right after a stall is still a seek')

    def test_playback_refused_by_the_browser(self):
        r = self.refused['refused']
        self.assertEqual((r['state'], r['paused']), ('READY', True))
        self.assertEqual(r['panel']['parts']['state'], 'The browser did not start playback: press Play.')
        self.assertEqual(r['panel']['buttons'][0][:2], ['play', 'Play'])
        p = self.refused['played']
        self.assertEqual((p['state'], p['paused']), ('PLAYING', False))

    def test_loading_delays(self):
        s = self.loading['loadingStart']
        self.assertEqual((s['state'], s['paused'], s['t']), ('SEEKING', True, 487.39), 'stays SEEKING while the match data loads')
        self.assertEqual(s['panel']['parts']['state'], 'Loading the match data for this part\u2026')
        self.assertEqual(self.loading['loaded']['state'], 'PLAYING')
        m = self.loading['loadingMoment']
        self.assertEqual((m['state'], m['t'], m['paused']), ('SEEKING', 502.2184, True), "never paused on a moment whose frame is not loaded")
        self.assertNotIn(['gr-508.0-1', 'key', 'B-P044'], m['marks'])
        self.assertEqual(m['panel']['mode'], 'status')
        d = self.loading['momentLoaded']
        self.assertEqual((d['state'], d['active']), ('PAUSED_AT_MOMENT', 'gr-508.0-1'))
        self.assertEqual(d['marks'][-1], ['gr-508.0-1', 'key', 'B-P044'])
        h = self.loading['hidden']
        self.assertEqual((h['state'], h['paused']), ('READY', True), 'the report shown instead: playback waits')


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Penalty(unittest.TestCase):
    """A penalty (goal-4180.6, conceded by Team A): the play that won it, then the kick."""

    @classmethod
    def setUpClass(cls):
        cls.out = run(job(REPLAY + r"""
analyze('goal-4180.6'); snap('started');
until(() => gr().state === 'PAUSED_AT_MOMENT', 40); snap('pause');
btn('continue').click(); frame();
until(() => gr().state === 'SEEKING', 10); snap('jump');
frame(); snap('kick');
until(() => gr().state === 'COMPLETE', 10); snap('end');
"""))[0]

    def test_the_two_segments(self):
        o = self.out
        self.assertEqual(o['started']['seeks'], [4039.54])
        self.assertEqual(o['started']['timeline']['gap'], 'stoppage 2 min', 'the stoppage between them: not to scale')
        self.assertEqual(len(o['started']['timeline']['lanes']), 2)
        self.assertEqual((o['pause']['active'], o['pause']['t']), ('gr-4180.6-1', 4059.607))
        self.assertEqual(o['pause']['panel']['parts']['category'], '\u2713Good tactical action')
        j = o['jump']
        self.assertEqual((j['state'], j['seeks'][-1]), ('SEEKING', 4177.58), 'the end of the play that won it: a seek to the kick')
        self.assertGreaterEqual(j['from'][-1], 4061.04 - .5 / FPS - 1e-6)
        self.assertEqual(o['kick']['state'], 'PLAYING')
        e = o['end']
        self.assertEqual((e['state'], e['t']), ('COMPLETE', 4182.08))
        self.assertEqual(e['trail'], ['SEEKING', 'PLAYING', 'PAUSED_AT_MOMENT', 'PLAYING', 'SEEKING', 'PLAYING', 'COMPLETE'])
        self.assertEqual(o['kick']['timeline']['now'], [[True, ''], [False, '0.00%']], "the playhead on the kick's lane")


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Corrections(unittest.TestCase):
    """The coach's review: each correction posted as the backend accepts it, the review it merges swapped into the card and
    the replay (POST /api/coaching/goal-reviews answered by a mock with goal_review.apply_correction + merge)."""
    BASE = {'run': RUN, 'goalId': 'goal-508.0', 'team': 'A'}

    @classmethod
    def setUpClass(cls):
        B = cls.BASE
        cls.remove = dict(B, momentId='gr-508.0-2', action='remove')
        cls.reclass = dict(B, momentId='gr-508.0-1', action='reclassify', classification='UNDETERMINED')
        cls.later = dict(B, momentId='gr-508.0-3', action='retime', t=507.588)
        cls.now = dict(B, momentId='gr-508.0-1', action='retime', t=501.5)
        cls.add = dict(B, action='add', t=505.0, classification='TACTICAL_DECISION_ERROR', side='conceding', title='Stepped out', text='The centre back left the line.', players=['B-P044'])
        cls.approve = dict(B, action='approve')
        cls.incorrect = dict(B, momentId='gr-508.0-3', action='incorrect', note='The shot came from a rebound.')
        cls.reset = dict(B, momentId='gr-508.0-3', action='reset')
        script = REPLAY + r"""
const row = (mid) => one(box('goal-508.0'), (n) => n.tagName === 'LI' && n.dataset.moment === mid, 'row ' + mid);
const ctl = (mid, act) => one(row(mid), (n) => n.dataset.review === act, act + ' ' + mid);
one(box('goal-508.0'), (n) => n.dataset.km === 'review-toggle', 'toggle').click();
ctl('gr-508.0-2', 'remove').click(); await settle();
out.removed = {posts: copy(posts), count: one(box('goal-508.0'), (n) => n.dataset.km === 'review-count', 'c').textContent, status: one(box('goal-508.0'), (n) => n.dataset.km === 'review-status', 's').textContent,
               row: row('gr-508.0-2').className, rowStatus: row('gr-508.0-2').dataset.status, msg: one(box('goal-508.0'), (n) => n.dataset.km === 'review-msg', 'm').textContent};
analyze('goal-508.0'); frame();
out.bar = timeline().markers.map((m) => [m.id, m.cls, m.disabled]);
const pauses = []; let k = 0;
while (gr().state !== 'COMPLETE' && k++ < 60 * FPS) { frame(); if (gr().state === 'PAUSED_AT_MOMENT') { pauses.push(gr().active.id); btn('continue').click(); frame(); } }
out.pauses = pauses;
gr().jump('gr-508.0-1');
one(pop, (n) => n.dataset.gr === 'review' && n.tagName === 'DETAILS', 'review details');
one(pop, (n) => n.dataset.review === 'reclassify', 'reclassify').click();
const sel = one(pop, (n) => n.dataset.review === 'classification', 'select'); sel.value = 'UNDETERMINED';
one(pop, (n) => n.dataset.review === 'save', 'save').click(); await settle();
out.reclassified = {posts: posts.length, panel: panel(), state: st(), marks: marks.slice(-1)};
one(box('goal-508.0'), (n) => n.tagName === 'LI' && n.dataset.moment === 'gr-508.0-3', 'r3');
ctl('gr-508.0-3', 'later').click(); await settle();
v.t = 501.5; ctl('gr-508.0-1', 'now').click(); await settle();
v.t = 505.0;
const add = one(box('goal-508.0'), (n) => n.dataset.km === 'review-add', 'add');
one(add, (n) => n.dataset.review === 'classification', 'cls').value = 'TACTICAL_DECISION_ERROR';
one(add, (n) => n.dataset.review === 'side', 'side').value = 'conceding';
one(add, (n) => n.dataset.review === 'title', 'title').value = 'Stepped out';
one(add, (n) => n.dataset.review === 'text', 'text').value = 'The centre back left the line.';
one(add, (n) => n.dataset.review === 'players', 'players').value = 'B-P044';
one(add, (n) => n.dataset.review === 'add', 'add button').click(); await settle();
out.added = {plan: gr().plan.moments.map((m) => [m.id, m.t, m.ok, m.coach, m.status]), list: find(box('goal-508.0'), (n) => n.tagName === 'LI' && n.dataset.moment).map((n) => n.dataset.moment)};
one(box('goal-508.0'), (n) => n.dataset.km === 'review-approve', 'approve').click(); await settle();
out.approved = {status: one(box('goal-508.0'), (n) => n.dataset.km === 'review-status', 's').textContent, approve: one(box('goal-508.0'), (n) => n.dataset.km === 'review-approve', 'a').disabled};
ctl('gr-508.0-3', 'incorrect').click();
one(row('gr-508.0-3'), (n) => n.dataset.review === 'note', 'note').value = 'The shot came from a rebound.';
one(row('gr-508.0-3'), (n) => n.dataset.review === 'save', 'save').click(); await settle();
out.incorrect = {row: row('gr-508.0-3').className, status: row('gr-508.0-3').dataset.status};
ctl('gr-508.0-3', 'reset').click(); await settle();
out.reset = {row: row('gr-508.0-3').className, status: row('gr-508.0-3').dataset.status};
ctl('gr-508.0-1', 'confirm').click(); await settle();
out.refused = {msg: one(box('goal-508.0'), (n) => n.dataset.km === 'review-msg', 'm').textContent, cls: one(box('goal-508.0'), (n) => n.dataset.km === 'review-msg', 'm').className};
out.posts = copy(posts);
"""
        answers = [merged(REPORT_A, 'goal-508.0', cls.remove),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later, cls.now),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later, cls.now, cls.add),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later, cls.now, cls.add, cls.approve),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later, cls.now, cls.add, cls.approve, cls.incorrect),
                   merged(REPORT_A, 'goal-508.0', cls.remove, cls.reclass, cls.later, cls.now, cls.add, cls.approve, cls.incorrect, cls.reset),
                   {'status': 400, 'error': 'momentId must be a key moment id'}]
        cls.out = run(job(script, answers=answers))[0]

    def test_each_body_is_what_the_backend_accepts(self):
        bodies = [p['body'] for p in self.out['posts']]
        want = [self.remove, self.reclass, self.later, self.now, self.add, self.approve, self.incorrect, self.reset, dict(self.BASE, momentId='gr-508.0-1', action='confirm')]
        self.assertEqual(bodies, want)
        store = {'version': 1, 'goals': {}}
        for b in bodies:
            grv.apply_correction(store, copy.deepcopy(b))       # raises on a body the server would refuse with 400
        self.assertTrue(all(p['url'] == '/api/coaching/goal-reviews?' + 'match=' + RUN[len('match-'):] for p in self.out['posts']), 'match= as the match coaching requests send it')

    def test_a_removed_moment_is_skipped_and_struck_through(self):
        r = self.out['removed']
        self.assertEqual(r['count'], '2 verified key moments (1 removed by the coach)')
        self.assertEqual(r['status'], 'Reviewed by the coach')
        self.assertIn('removed', r['row'].split())
        self.assertEqual(r['rowStatus'], 'removed')
        self.assertEqual(r['msg'], 'Saved: removed.')
        self.assertEqual(self.out['pauses'], ['gr-508.0-1', 'gr-508.0-3'], 'the replay skips the removed moment')
        bar = {m[0]: m for m in self.out['bar']}
        self.assertIn('removed', bar['gr-508.0-2'][1].split())
        self.assertTrue(bar['gr-508.0-2'][2], 'and its marker cannot be opened')

    def test_reclassified_from_the_popup(self):
        r = self.out['reclassified']
        self.assertEqual(r['posts'], 2)
        self.assertEqual((r['state']['state'], r['state']['active']), ('PAUSED_AT_MOMENT', 'gr-508.0-1'), 'still paused on it')
        self.assertEqual((r['panel']['tone'], r['panel']['parts']['category']), ('neutral', '?Not enough evidence'))
        self.assertIn('Coach review: Edited.', r['panel']['notes'])
        self.assertEqual(r['marks'][-1], ['gr-508.0-1', 'key', 'B-P044'], 'drawn again')

    def test_retimed_and_added(self):
        plan = {m[0]: m for m in self.out['added']['plan']}
        self.assertEqual(plan['gr-508.0-3'][1], 507.588, '+0.2 s')
        self.assertEqual(plan['gr-508.0-1'][1], 501.5, 'set to the video time')
        self.assertEqual(plan['manual-1'][1:4], [505.0, True, True], 'added at the video time, paused on by the replay')
        self.assertEqual(plan['gr-508.0-2'][2], False)
        self.assertEqual(self.out['added']['list'], ['gr-508.0-1', 'gr-508.0-2', 'manual-1', 'gr-508.0-3'])

    def test_approve_incorrect_and_undo(self):
        self.assertEqual(self.out['approved'], {'status': 'Approved by the coach', 'approve': True})
        self.assertIn('removed', self.out['incorrect']['row'].split(), 'an incorrect moment is skipped and struck through too')
        self.assertEqual(self.out['incorrect']['status'], 'incorrect')
        self.assertNotIn('removed', self.out['reset']['row'].split())
        self.assertEqual(self.out['reset']['status'], 'system', 'Undo restored it')

    def test_a_refused_correction_is_said(self):
        self.assertEqual(self.out['refused']['msg'], 'Not saved: momentId must be a key moment id')
        self.assertIn('error', self.out['refused']['cls'].split())


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class PageGlue(unittest.TestCase):
    """index.html: the goal replay on the page's clock and coach mark (the coach-mark block and the goal glue run in node
    with the real coaching.js; the painter's calls recorded, its strokes run on a recorder)."""

    @classmethod
    def setUpClass(cls):
        script = r"""
const snap = (name) => { out[name] = Object.assign(gstate() || {}, {coachMark: coachMark ? {goal: coachMark.goal || null, view: coachMark.view, focus: coachMark.focus, overlay: !!coachMark.overlay, diagram: !!coachMark.diagram} : null,
  drawn: drawn.slice(), rings: rings.slice(), selected: selected.slice(), shown: shown.slice(), seeks: seeks.slice(), panel: panel(), stage: $('stageWrap').className, popStyle: Object.assign({}, $('grPop').style)}); };
one(card('goal-508.0'), (n) => n.dataset.km === 'analyze-goal', 'analyze').click(); snap('started');
draw(); snap('playing');
let k = 0; while (coaching.gr.state !== 'PAUSED_AT_MOMENT' && k++ < 30 * FPS) play(1 / FPS);
const key = draw(); snap('first');
tactical.overlays[0](null, null, {frame: key, time: result.frames[key].time}); out.board = drawn.slice(-1);
$('stageWrap').classList.add('full'); coachChipPlace(); snap('full');
$('stageWrap').classList.remove('full'); $('stageWrap').clientWidth = 700; coachChipPlace(); snap('narrow');
$('stageWrap').clientWidth = 1400; coachChipPlace(); snap('wide');
btn('continue').click(); draw(); play(.3); snap('continued');
k = 0; while (coaching.gr.state !== 'PAUSED_AT_MOMENT' && k++ < 10 * FPS) play(1 / FPS);
draw(); snap('second');
video.currentTime = 495; fire('seeking'); draw(); snap('transportSeek');
keys.forEach((f) => f({key: 'Escape'})); snap('escaped');
video.currentTime = 503; video.play(); play(2); snap('normal');
"""
        cls.out = run(page_job(script))[0]
        # a test variation, not data: the first moment's annotation at tier 'image' (no CAN-ISL moment has one)
        image = copy.deepcopy(REPORT_A)
        ann = km(image, 'goal-508.0', 'gr-508.0-1')['annotation']
        ann['tier'] = ann['videoOverlay']['tier'] = 'image'
        cls.image = run(page_job(r"""
one(card('goal-508.0'), (n) => n.dataset.km === 'analyze-goal', 'analyze').click(); draw();
let k = 0; while (coaching.gr.state !== 'PAUSED_AT_MOMENT' && k++ < 30 * FPS) play(1 / FPS);
drawn.length = 0; const key = draw(); draw();
out.pause = {view: views.active, shown: shown.slice(), t: round4(video.currentTime), noVideo: coachMark.noVideo, overlay: !!coachMark.overlay, diagram: !!coachMark.diagram, drawn: drawn.slice(), notes: panel().notes};
tactical.overlays[0](null, null, {frame: key, time: result.frames[key].time}); out.board = drawn.slice(-1); out.keyTime = round4(result.frames[key].time + .2 / FPS);
btn('continue').click(); draw(); play(.2); out.after = {view: views.active, state: coaching.gr.state};
""", report=image, moments=None))[0]

    def test_wired_to_the_page_clock_and_coach_mark(self):
        s = self.out['started']
        self.assertEqual(s['coachMark']['goal'], 'goal-508.0', 'a goal mark on the one coach mark')
        self.assertEqual(s['seeks'], [487.39], 'seeked through the one transport')
        self.assertEqual(s['shown'], ['tracking'])
        self.assertEqual(self.out['playing']['state'], 'PLAYING')
        f = self.out['first']
        self.assertEqual((f['state'], f['active'], f['t'], f['paused']), ('PAUSED_AT_MOMENT', 'gr-508.0-1', 502.2184, True))
        self.assertEqual(f['coachMark']['focus'], ['B-P044'])
        self.assertTrue(f['coachMark']['overlay'] and f['coachMark']['diagram'])
        self.assertEqual(f['selected'][-1], 'B-P044', 'the reviewed player selected')
        self.assertEqual(f['drawn'][-1], ['video', 'B-P044:error', 'error'], "the key frame's overlay with its colour language")
        self.assertIn('#ff5a4e', f['rings'][-1], 'the error ring red-amber (the default teams)')
        self.assertTrue(any(d[0] == 'follow' and d[2] == 'B-P044' for d in f['drawn']), 'followed live through the lead-in')
        self.assertEqual(self.out['board'], [['board', 'B-P044', 'error']], 'the 2D board draws the diagram on the same frame')

    def test_an_image_tier_moment_is_drawn_on_the_2d_match_only(self):
        p = self.image['pause']
        self.assertEqual((p['view'], p['shown'][-1]), ('board', 'board'), 'its pause switches to the 2D match')
        self.assertEqual(p['t'], self.image['keyTime'], "0.2 frame into the key frame, as the board shows it")
        self.assertTrue(p['noVideo'])
        self.assertFalse(p['overlay'], 'nothing over the video')
        self.assertEqual([d for d in p['drawn'] if d[0] in ('video', 'follow')], [])
        self.assertEqual(self.image['board'], [['board', 'B-P044', 'error']], 'the diagram on the board')
        self.assertIn('Drawn on the 2D match: the camera calibration of this frame does not support drawing over the video.', p['notes'])
        self.assertEqual(self.image['after'], {'view': 'tracking', 'state': 'PLAYING'}, 'Continue goes back to the video')

    def test_the_next_pause_is_amber(self):
        s = self.out['second']
        self.assertEqual((s['active'], s['t']), ('gr-508.0-2', 503.8184))
        self.assertEqual(s['drawn'][-1], ['video', 'B-P037:error', 'caution'])
        self.assertIn('#ffe066', s['rings'][-1], 'a tactical organisation error: amber')
        self.assertEqual(self.out['continued']['state'], 'PLAYING')

    def test_a_seek_of_the_transport(self):
        t = self.out['transportSeek']
        self.assertEqual((t['state'], t['active']), ('READY', None), "the replay re-read at the new time")

    def test_escape_restores_normal_playback(self):
        e = self.out['escaped']
        self.assertEqual(e['state'], 'INACTIVE')
        self.assertIsNone(e['coachMark'])
        self.assertTrue(e['panel']['hidden'])
        n = self.out['normal']
        self.assertFalse(n['paused'], 'no pause at the moments any more')
        self.assertGreater(n['t'], 504.9)

    def test_the_panel_never_covers_the_reviewed_player(self):
        full = self.out['full']
        self.assertIn('over', full['panel']['cls'].split(), 'full screen: over the picture')
        self.assertEqual(full['panel']['corner'], 'tr', 'the corner farthest from B-P044 (left of centre)')
        self.assertEqual(full['popStyle']['left'], f"{1014 - 336 - 18}px")
        self.assertIn('flow', self.out['narrow']['panel']['cls'].split(), 'a narrow stage: under the picture')
        self.assertNotIn('gr-side', self.out['narrow']['stage'].split())
        w = self.out['wide']
        self.assertIn('side', w['panel']['cls'].split(), 'a wide stage: beside the picture')
        self.assertIn('gr-side', w['stage'].split())
        self.assertEqual((w['popStyle']['left'], w['popStyle']['top']), ('1026px', '14px'))

    def test_markup_wiring_ascii_and_crlf(self):
        p, src = page(), page_script(page())
        self.assertIn('<div class="gr-pop" id="grPop" role="region" aria-label="Goal analysis" hidden></div><div class="gr-bar" id="grBar" role="group" aria-label="Goal analysis: the goal sequence" hidden></div>', p)
        self.assertLess(p.index('id="grPop"'), p.index('id="transport"'))
        self.assertIn("show:v=>{reportFrom();views.show(v);}},goal:()=>goalHostOf()});", src)
        self.assertIn("jump:ev=>jumpToEvidence(ev),watch:ev=>watchMoment(ev),heading:{title:$('crTitle'),lede:$('crLede')},marks:{", src)
        block = span(src, 'let coachMark=null;', COACH_BLOCK_END)
        self.assertIn('if(coachMark.goal){if(goalStep()||!coachMark)return;}else if(coachMark.moment&&momentStep(i))return;', block)
        self.assertNotIn('function goalHostOf', block, 'the glue stays out of the block the moment-player tests run')
        self.assertIn('function goalHostOf', src)
        for rule in ('.gr-pop.side{', '.gr-pop.flow{', '.gr-pop.over{', '.gr-mk.t-good{', '.km-gr{', '.stage.gr-side .screen.media{'):
            self.assertIn(rule, p, rule)
        css = p[p.index('/* Goal Analysis 2.0 (coaching.js GoalReplay'):p.index('</style>')]
        self.assertEqual([c for c in css if ord(c) > 127], [], 'ASCII')
        self.assertEqual([c for c in glue_of(src) if ord(c) > 127], [], 'the glue is ASCII')
        with open(os.path.join(ROOT, 'coaching.js'), encoding='utf-8') as handle:
            js = handle.read()
        part = js[js.index('// ---------- Goal Analysis 2.0: ANALYZE GOAL'):js.index('// ---------- the view ----------')]
        part += js[js.index('  // ---------- Goal Analysis 2.0: the goal review on the card'):js.index('  kmFillGoal(det, r, g, group, b, phases) {')]
        self.assertEqual([c for c in part if ord(c) > 127], [], 'the new source is ASCII (typographic characters as \\u escapes)')
        self.assertNotIn('innerHTML', js)
        for name in ('index.html', 'coaching.js', os.path.join('tests', 'test_goal_review_panel.py')):
            with open(os.path.join(ROOT, name), 'rb') as handle:
                data = handle.read()
            self.assertEqual(data.count(b'\n'), data.count(b'\r\n'), f'{name} keeps CRLF')


if __name__ == '__main__':
    unittest.main()
