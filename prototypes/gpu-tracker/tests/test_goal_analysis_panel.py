"""Goal breakdowns and the FULL MATCH ANALYSIS in the key-moments coaching report of a full match: coaching.js run in node
on the two CAN-ISL level-7 reports that carry them (moments_analysis_A/B.json.gz: soccer/moments/report.py as the backend
built them on 2026-11-01, kind 'coaching-moments' v1 with goals[].breakdown (goal_story.py) and matchAnalysis
(performance.py); cut to the moments the lists, patterns, categories and goal findings name, nothing else changed), and
the painter's new 'ball' and 'ballPath' elements.

coaching.js (classes GoalBreakdown, GoalVariants, FullMatchAnalysis, AnalysisVariants, BallDrawing):
- the sections in order: summary, goals, did well, needs improvement, key match moments, patterns, FULL MATCH ANALYSIS,
  training, metrics, coverage, more moments; the team switch;
- a goal card with a breakdown: header (badge, time, score after, kind, attack length, the penalty's delay, a confidence
  chip with its reasons), the phase timeline (segments as wide as the phases, a penalty's stoppage as a hatched break
  with its length, not to scale; "phases split by time"), the buttons (Watch build-up: the attack paused on the goal or
  where a penalty was won; Watch penalty: the kick; Start / Key moment / Finish: phases paused at their key frames) and
  each segment handing the moment player the phase's evidence (frame, seek, the frame's own time as the key, the window
  running on to the goal, diagram, overlay, follow list), Previous / Next along the phases; on request (Breakdown) the
  phases with their screenshots (asked for only then, with the overlay drawn over them, the diagram at tier 'image' or
  when a frame fails), what each team did with source chips, time links and category links, the defended-well wording,
  the players involved, the pointer of the report team's side with its drill, the findings collapsed under "All measured
  facts", the notes visible;
- the full match analysis: the note, the overview, top strengths and priorities (each opening its category), one row per
  category with a read-only bar (role meter, the marker at the score, the label, "Low confidence"; "Not enough data":
  no number, no marker), toggled by click, Enter and Space, its evidence in order (statistics with the counts, examples
  opening the moment player, related moments only when the report has them, goal links opening the goal card, pointers,
  drill, data confidence and rubric), possession as a fact, the bands; an error said quietly; an older report (no
  breakdown, no analysis) as before;
- paint: the ball and its path on the diagram, the board and over the video at tier world (not at pinned / image), the
  path under the players and the ball above them; unknown element types ignored.

Run:  python -m unittest test_goal_analysis_panel          (from this directory; about 10 s)
"""
import copy
import gzip
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from test_coaching_panel import CATALOG, page  # noqa: E402
from test_moments_panel import GOALS_A, INFO, PROFILE, REPORT_A as OLD_A, RUN, SECTIONS as OLD_SECTIONS, SETTINGS, with_goals  # noqa: E402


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
FILES = {name: os.path.join(ROOT, name) for name in ('tactical.js', 'coaching.js')}
MATCH_ID = RUN[len('match-'):]
DOT, DASH, APOS = chr(0xb7), chr(0x2013), chr(0x2019)
SECTIONS = ['mSummary', 'mGoals', 'mStrengths', 'mImprovements', 'mKey', 'mPatterns', 'mAnalysis', 'mTraining', 'mMetrics', 'mCoverage', 'mMore']
FPS = 25.000080239880965


def fixture(team):
    with gzip.open(os.path.join(HERE, f'moments_analysis_{team}.json.gz'), 'rt', encoding='utf-8') as handle:
        return json.load(handle)


NEW_A, NEW_B = fixture('A'), fixture('B')


def people(*reports):
    """Every person id ('A-P051') the reports name anywhere."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and re.fullmatch(r'[AB]-P\d+', x):
            out.add(x)
    for r in reports:
        walk(r)
        out.update(r['labels'])
    return sorted(out)


# The page's display labels (the match roster now): every person of the reports renumbered per team, never the label the
# report itself carries (r.labels), so a test sees which one the page shows.
PEOPLE = people(NEW_A, NEW_B)
LABELS = {pid: f'{pid[0]}-{k + 1:02d}' for team in 'AB' for k, pid in enumerate(p for p in PEOPLE if p[0] == team)}


def match_result():
    people = [{'id': i, 'display': LABELS[i], 'team': i[0], 'role': 'PLAYER', 'status': 'ACTIVE'} for i in PEOPLE]
    return {'version': 3, 'video': INFO['video'], 'matchLevel': {'matchId': MATCH_ID, 'segments': 33},
            'match': {'players': people, 'goalkeepers': [], 'referees': [], 'retired': [], 'excluded': [], 'withdrawn': []},
            'frames': [{'frame': 250, 'time': 10.0, 'people': []}, {'frame': 144700, 'time': 5788.0, 'people': []}], 'tactical': {}}


def ready(report):
    return {'state': 'ready', 'report': report, 'profile': dict(PROFILE, source='team' if report['team'] == 'A' else 'other team')}


def job(report_a=None, report_b=None, steps=None, **kw):
    """One page scenario in match playback; `full`: the sections dumped node by node (the others as their text)."""
    return dict({'run': RUN, 'result': match_result(), 'info': INFO, 'profiles': CATALOG or {}, 'settings': SETTINGS,
                 'moments': {'A': [ready(report_a or NEW_A)], 'B': [ready(report_b or NEW_B)]}, 'steps': steps or [],
                 'full': ['mGoals', 'mAnalysis']}, **kw)


HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const round = (x) => typeof x === 'number' ? Math.round(x * 100) / 100 : typeof x === 'string' ? x : null;
function recorder(log) {
  return new Proxy({}, {get: (o, k) => k in o ? o[k] : k === 'measureText' ? (s) => ({width: String(s).length * 6}) : (...a) => { log.push([k, ...a.map(round)]); },
                        set: (o, k, v) => { o[k] = v; log.push(['set', k, round(v)]); return true; }});
}
const scrolled = [];

class Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this.parentElement = null; this.attrs = {}; this.dataset = {}; this.style = {};
    this.listeners = {}; this.hidden = false; this.disabled = false; this.value = ''; this.own = ''; this.cls = ''; this.title = ''; this.id = ''; this.src = '';
    this.open = false; this.log = null;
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
  append(...cs) { for (const c of cs) { if (c.parentElement) c.parentElement.removeChild(c); c.parentElement = this; this.children.push(c); } }
  prepend(...cs) { for (const c of cs.slice().reverse()) { if (c.parentElement) c.parentElement.removeChild(c); c.parentElement = this; this.children.unshift(c); } }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentElement = null; }
  replaceChildren(...cs) { this.own = ''; this.clear(); this.append(...cs); }
  after(c) { const p = this.parentElement; if (!p) return; if (c.parentElement) c.parentElement.removeChild(c); p.children.splice(p.children.indexOf(this) + 1, 0, c); c.parentElement = p; }
  remove() { if (this.parentElement) this.parentElement.removeChild(this); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  getBoundingClientRect() { return {left: 100, top: 0, width: 1000, height: 10}; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  // events bubble from the target up its ancestors, as in a browser
  fire(t, extra) {
    const e = Object.assign({type: t, target: this, defaultPrevented: false, stopped: false}, extra || {});
    e.preventDefault = () => { e.defaultPrevented = true; }; e.stopPropagation = () => { e.stopped = true; };
    for (let n = this; n && !e.stopped; n = n.parentElement) { if (typeof n['on' + t] === 'function') n['on' + t](e); for (const f of n.listeners[t] || []) f(e); }
    return e;
  }
  click() { return this.fire('click'); }
  scrollIntoView(o) { scrolled.push([this.dataset.goal || this.dataset.category || this.dataset.moment || this.tagName, o && o.block]); }
  getContext() { return recorder(this.log = this.log || []); }
}
const all = (n, out = []) => { out.push(n); for (const c of n.children || []) all(c, out); return out; };
const find = (root, pred) => all(root).filter((n) => n instanceof Node && pred(n));
const cls = (n) => (n.attrs.class || n.className || '');
const has = (n, c) => cls(n).split(' ').includes(c);
const sandbox = {document: {createElement: (t) => new Node(t), createElementNS: (ns, t) => new Node(t), body: new Node('body'),
                            createTextNode: (t) => ({nodeType: 3, textContent: String(t), parentElement: null})},
                 console, setTimeout: (f) => setImmediate(f), clearTimeout: (h) => { if (h) clearImmediate(h); },
                 URLSearchParams, Map, Set, JSON, localStorage: {getItem: () => null, setItem() {}}, devicePixelRatio: 1, addEventListener() {}};
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const path of Object.values(input.files)) vm.runInContext(fs.readFileSync(path, 'utf8'), sandbox, {filename: path});
const settle = async () => { for (let k = 0; k < 60; k++) await new Promise((r) => setImmediate(r)); };
const copy = (x) => JSON.parse(JSON.stringify(x));

function setup(job) {
  const grid = new Node('div'), main = new Node('div'), side = new Node('aside'), bar = new Node('div');
  grid.append(main, side);
  const select = (v) => Object.assign(new Node('select'), {value: v});
  const c = {team: select(job.team || 'A'), range: select('whole'), custom: new Node('span'), t0: new Node('input'), t1: new Node('input'), setup: new Node('div'),
             generate: new Node('button'), pdf: new Node('button')};
  bar.append(c.team, c.range, c.custom, c.generate, c.pdf);
  const heading = {title: new Node('h2'), lede: new Node('p')};
  const s = {grid, main, side, bar, c, heading, banner: new Node('div'), asked: [], watches: [], jumps: [], keys: []};
  const next = (map, key) => {
    const list = map && map[key];
    if (!list || !list.length) throw Object.assign(new Error('NOT FOUND'), {status: 404});
    return copy(list.length > 1 ? list.shift() : list[0]);
  };
  const api = async (url) => {
    s.asked.push(url);
    if (url.startsWith('/api/coaching/moments')) return next(job.moments, new URLSearchParams(url.split('?')[1] || '').get('team'));
    const kind = url.startsWith('/api/coaching/profiles') ? 'profiles' : url.startsWith('/api/coaching/settings') ? 'settings' : null;
    if (kind && job[kind]) return copy(job[kind]);
    throw Object.assign(new Error('NOT FOUND'), {status: 404});
  };
  s.view = sandbox.Coaching.create({main, side, banner: s.banner, controls: c, api, post: async () => ({ok: true}), run: () => job.run, video: {currentTime: 0},
                                    board: {colours: {A: '#b98cff', B: '#f6b564'}}, jump: (ev) => { s.jumps.push(ev); return true; },
                                    watch: job.noWatch ? undefined : (ev) => { s.watches.push(ev); return true; }, heading,
                                    media: {matches: false, addEventListener() {}}});
  return s;
}
// The DOM as JSON: tag, class, dataset, attributes, own text, hidden, title, id, style, an image's src; an SVG as its class
// and its shapes and texts (not its nodes); a section not asked for in full as its text.
function dump(n, full) {
  if (!(n instanceof Node)) return {x: String(n.textContent)};
  const o = {t: n.tagName};
  if (n.cls) o.c = n.cls;
  if (Object.keys(n.dataset).length) o.d = Object.assign({}, n.dataset);
  if (Object.keys(n.attrs).length) o.a = Object.assign({}, n.attrs);
  if (n.hidden) o.h = 1;
  if (n.own) o.x = n.own;
  if (n.title) o.ti = n.title;
  if (n.id) o.id = n.id;
  const st = Object.entries(n.style).filter(([, v]) => typeof v === 'string' && v);
  if (st.length) o.s = Object.fromEntries(st);
  if (n.tagName === 'IMG') { o.src = n.src; o.onerror = typeof n.onerror === 'function'; }
  if (n.tagName === 'DETAILS') o.open = !!n.open;
  if (n.tagName === 'SVG') {
    o.svg = {shapes: find(n, (m) => ['CIRCLE', 'ELLIPSE', 'RECT', 'POLYGON', 'POLYLINE'].includes(m.tagName)).length, texts: find(n, (m) => m.tagName === 'TEXT').map((m) => m.textContent)};
    return o;
  }
  if (n.dataset.section && full && !full.includes(n.dataset.section)) { o.x = n.textContent; return o; }
  if (n.children.length) o.k = n.children.map((c) => dump(c, full));
  return o;
}
const slim = (w) => Object.assign({}, w, {diagram: w.diagram ? {title: w.diagram.title, frame: w.diagram.frame, n: w.diagram.elements.length} : null,
                                         overlay: w.overlay ? {tier: w.overlay.tier, width: w.overlay.width, n: w.overlay.elements.length} : null});
const snap = (s, job) => ({main: dump(s.main, job.full), watches: s.watches.map(slim), jumps: s.jumps.map(slim), asked: s.asked.slice(), scrolled: scrolled.slice(),
                           keys: s.keys.slice(), selected: s.view.mSelected});
async function act(s, step) {
  let root = step.within ? find(s.main, (m) => m.dataset.section === step.within)[0] : s.main;
  // inside: the first node under it with these data attributes (and the class _cls)
  if (root && step.inside) root = find(root, (m) => Object.entries(step.inside).every(([k, v]) => k === '_cls' ? has(m, v) : m.dataset[k] === v))[0];
  if (!root) throw new Error('no root ' + JSON.stringify(step));
  const match = (n) => (step.data ? Object.entries(step.data).every(([k, v]) => n.dataset[k] === v) : true) && (step.text === undefined || n.textContent === step.text)
    && (step.tag === undefined || n.tagName === step.tag) && (step.cls === undefined || has(n, step.cls));
  const pick = () => { const n = find(root, match)[step.index || 0]; if (!n) throw new Error('no node ' + JSON.stringify(step)); return n; };
  if (step.do === 'click') pick().click();
  else if (step.do === 'key') { const e = pick().fire('keydown', {key: step.key}); s.keys.push({key: step.key, prevented: e.defaultPrevented}); }
  else if (step.do === 'error') pick().fire('error');
  else if (step.do === 'method') s.view[step.name](...(step.args || []));
}
async function scenario(job) {
  const s = setup(job);
  scrolled.length = 0;
  s.view.load(job.result, job.info);
  s.view.setActive(true);
  await settle();
  const out = {first: snap(s, job)};
  for (const step of job.steps || []) { await act(s, step); await settle(); if (step.name) out[step.name] = snap(s, job); }
  out.last = snap(s, job);
  return out;
}
async function paint(job) {
  // the painter on its three pens: SVG diagram and overlay (their elements in drawing order), the video and board canvases (calls)
  const C = sandbox.Coaching, labels = new Map(), colours = {A: '#b98cff', B: '#f6b564'}, out = {};
  const svgOut = (svg) => find(svg, (m) => ['CIRCLE', 'ELLIPSE', 'RECT', 'POLYGON', 'POLYLINE', 'PATH', 'TEXT'].includes(m.tagName)).map((m) => ({tag: m.tagName,
    fill: m.attrs.fill || null, stroke: m.attrs.stroke || null, opacity: m.attrs['stroke-opacity'] || null, width: m.attrs['stroke-width'] ? Number(m.attrs['stroke-width']) : null,
    r: m.attrs.r ? Number(m.attrs.r) : null, cx: m.attrs.cx ? Number(m.attrs.cx) : null, cy: m.attrs.cy ? Number(m.attrs.cy) : null, points: m.attrs.points || null,
    dash: m.attrs['stroke-dasharray'] || null, text: m.tagName === 'TEXT' ? m.textContent : null}));
  if (job.diagram) {
    out.diagram = svgOut(C.svgDiagram(job.diagram, colours, labels));
    const board = sandbox.Tactical.create({canvas: new Node('canvas'), controls: {}}), log = [], g = board.geometry();
    C.drawBoard(recorder(log), g, job.diagram, colours, {players: []}, labels);
    out.board = log; out.boardRadius = g.playerRadius;
    out.boardBall = g.toPx(job.diagram.elements.find((e) => e.type === 'ball').x, job.diagram.elements.find((e) => e.type === 'ball').y).map(round);
  }
  for (const [k, ov] of Object.entries(job.overlays || {})) {
    out['svg_' + k] = svgOut(C.svgOverlay(ov, colours, labels));
    const log = []; C.drawVideo(recorder(log), ov, 960, 540, colours, labels); out['video_' + k] = log;
  }
  return out;
}
(async () => {
  const out = [];
  for (const job of input.jobs) out.push(await (job.kind === 'paint' ? paint(job) : scenario(job)));
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def run(*jobs):
    done = subprocess.run([NODE, '-e', HARNESS], input=json.dumps({'files': FILES, 'jobs': list(jobs)}), capture_output=True, text=True,
                          encoding='utf-8', timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


# ---------- the dumped DOM ----------
def walk(n):
    yield n
    for c in n.get('k', ()):
        yield from walk(c)


def els(root, pred=lambda n: True):
    return [n for n in walk(root) if 't' in n and pred(n)]


def text(n):
    return n.get('x', '') + ''.join(text(c) for c in n.get('k', ()))


def classes(n):
    return (n.get('a', {}).get('class') or n.get('c') or '').split()


def data(n, key):
    return n.get('d', {}).get(key)


def attr(n, key):
    return n.get('a', {}).get(key)


def by(root, cls=None, tag=None, **kw):
    return els(root, lambda n: (cls is None or cls in classes(n)) and (tag is None or n['t'] == tag) and all(data(n, k) == v for k, v in kw.items()))


def first(root, cls=None, tag=None, **kw):
    found = by(root, cls, tag, **kw)
    if not found:
        raise AssertionError(f'nothing with {cls} {tag} {kw}')
    return found[0]


def seen_text(c):
    # coaching.js kmCatSeen: the clear moments that met the rule and how much of the live play they were judged over
    k = c['confidence']
    parts = [f"{k['positive']} of {k['decided']} clear moments met the rule"] if k.get('decided') else []
    if k.get('coverage') is not None:
        parts.append(f"judged over {int(100*k['coverage']+.5)}% of the live play")
    return ' \u00b7 '.join(parts)


def section(out, key):
    return next(n for n in els(out['main']) if data(n, 'section') == key)


def keys(out):
    return [data(n, 'section') for n in els(out['main']) if data(n, 'section')]


def goal_card(out, gid):
    return first(section(out, 'mGoals'), tag='ARTICLE', goal=gid)


def category(out, cid):
    return first(section(out, 'mAnalysis'), cls='km-cat', category=cid)


def shown(t):
    """A text as the page shows it: the reports' texts name players by their labels already (no track ids to rewrite)."""
    return t


def goal(report, gid):
    return next(g for grp in ('scored', 'conceded') for g in report['goals'][grp] if g['id'] == gid)


def phase(report, gid, key):
    return next(p for p in goal(report, gid)['breakdown']['phases'] if p['key'] == key)


def mm(t):
    """coaching.js mmss: rounded whole seconds"""
    s = max(0, int(t + .5))
    return f'{s // 60:02d}:{s % 60:02d}'


def floor_clock(t):
    """coaching.js kmClock: floored whole seconds, as the report's words write a time"""
    s = max(0, int(t))
    return f'{s // 60:02d}:{s % 60:02d}'


def jsround(x):
    """coaching.js / the harness round to the hundredth as JavaScript does (Math.round: halves up)"""
    return math.floor(x * 100 + .5) / 100


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class GoalBreakdown(unittest.TestCase):
    """A goal card with a breakdown (Team A's report: two goals scored in open play, two penalties conceded)."""

    @classmethod
    def setUpClass(cls):
        g1, pen, pen2 = {'goal': 'goal-508.0'}, {'goal': 'goal-4180.6'}, {'goal': 'goal-4684.8'}
        cls.out = run(job(steps=[
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'cls': 'km-ph-seg', 'data': {'phase': 'decisive'}, 'name': 'segment'},
            {'do': 'method', 'name': 'momentNav', 'args': [1]},
            {'do': 'method', 'name': 'momentNav', 'args': [1]},
            {'do': 'method', 'name': 'momentNav', 'args': [-1]},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'km': 'watch-buildup'}, 'name': 'buildup'},
            {'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'km': 'watch-buildup'}},
            {'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'km': 'watch-penalty'}},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'jump': 'start'}},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'jump': 'key'}},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'jump': 'finish'}},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'km': 'breakdown'}, 'name': 'opened'},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'tag': 'BUTTON', 'data': {'seek': '502.45'}},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'cls': 'km-shot', 'index': 2},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'km': 'category', 'category': 'transitions'}, 'name': 'category'},
            {'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'km': 'breakdown'}},
            {'do': 'click', 'within': 'mGoals', 'inside': pen2, 'data': {'km': 'breakdown'}, 'name': 'penalties'},
            {'do': 'click', 'within': 'mGoals', 'inside': pen2, 'cls': 'km-ph-seg', 'data': {'phase': 'finish'}},
            {'do': 'error', 'within': 'mGoals', 'inside': pen2, 'tag': 'IMG', 'index': 0, 'name': 'failed'},
            {'do': 'click', 'within': 'mGoals', 'inside': g1, 'data': {'km': 'breakdown'}, 'name': 'closed'}]))[0]
        cls.watches = cls.out['last']['watches']

    def card(self, name, gid):
        return goal_card(self.out[name], gid)

    def test_the_sections_in_order(self):
        self.assertEqual(keys(self.out['first']), SECTIONS)
        self.assertTrue(text(section(self.out['first'], 'mAnalysis')).startswith('Full match analysis'))

    def test_the_header(self):
        o = self.out['first']
        for gid, badge, when, score, meta, conf in (
                ('goal-508.0', 'Scored', '08:28', '1-0', f'Open play {DOT} 5 s attack', 'High confidence'),
                ('goal-1275.9', 'Scored', '21:16', '2-0', f'Open play {DOT} 3 s attack', 'High confidence'),
                ('goal-4180.6', 'Conceded', '69:41', '2-1', f'A penalty {DOT} attack 35 s, penalty 2 min later', 'Medium confidence'),
                ('goal-4684.8', 'Conceded', '78:05', '2-2', f'A penalty {DOT} attack 12 s, penalty 2 min later', 'High confidence')):
            c = goal_card(o, gid)
            with self.subTest(goal=gid):
                self.assertEqual(data(c, 'breakdown'), '1')
                self.assertEqual(text(first(c, 'cr-badge')), badge)
                self.assertEqual(text(first(c, 'km-when')), when)
                self.assertEqual(text(first(c, 'km-score')), score)
                self.assertEqual(text(first(c, km='goal-meta')), meta)
                chip = first(c, km='confidence')
                self.assertEqual(text(chip), conf)
                self.assertEqual(text(first(c, km='goal-title')), f"{'Team A (white)' if badge == 'Scored' else 'Team B (red)'} scored from {'open play' if 'Open' in meta else 'a penalty'}")
        chip = first(goal_card(o, 'goal-4180.6'), km='confidence')
        self.assertIn('the players were placed on only part of the attack', chip['ti'], 'the reasons in its title')
        self.assertIn('c-medium', classes(chip))
        self.assertEqual(first(goal_card(o, 'goal-508.0'), km='confidence')['ti'], 'How sure PitchIQ is about this breakdown: high.')

    def test_the_phase_timeline_is_proportional(self):
        for gid in ('goal-508.0', 'goal-1275.9'):
            g = goal(NEW_A, gid)
            bar = first(first(self.card('first', gid), km='timeline'), 'km-ph-bar')
            segs = [n for n in bar['k']]
            with self.subTest(goal=gid):
                self.assertEqual([data(s, 'phase') for s in segs], [p['key'] for p in g['breakdown']['phases']])
                self.assertEqual([text(s) for s in segs], [{'buildup': 'Build-up', 'development': 'Development', 'decisive': 'Decisive', 'finish': 'Goal'}[p['key']]
                                                          for p in g['breakdown']['phases']])
                grows = [float(s['s']['flex'].split()[0]) for s in segs]
                self.assertEqual(grows, [jsround(p['t1'] - p['t0']) for p in g['breakdown']['phases']], 'as wide as each phase lasted')
                self.assertTrue(all(s['s']['flex'].endswith(' 1 0') for s in segs))
                self.assertEqual(attr(bar, 'role'), 'group')
                for s, p in zip(segs, g['breakdown']['phases']):
                    self.assertIn(f"{floor_clock(p['t0'])}{DASH}{floor_clock(p['t1'])}", attr(s, 'aria-label'))
        self.assertEqual(by(self.card('first', 'goal-508.0'), km='timing'), [], 'phases split by play: no note')

    def test_a_penalty_shows_its_stoppage_not_to_scale(self):
        g = goal(NEW_A, 'goal-4180.6')
        bar = first(first(self.card('first', 'goal-4180.6'), km='timeline'), 'km-ph-bar')
        self.assertEqual([data(n, 'phase') or data(n, 'km') for n in bar['k']], ['buildup', 'development', 'decisive', 'gap', 'finish'],
                         'the stoppage between the play that won the penalty and the kick')
        gap = first(bar, km='gap')
        self.assertEqual(text(gap), 'stoppage 2 min')
        self.assertNotIn('s', gap, 'a fixed break: no width from its length')
        self.assertEqual(gap['ti'], 'Stoppage between the play that won the penalty and the kick: 1 min 56 s (not play, not to scale)')
        self.assertEqual(g['breakdown']['gap']['seconds'], 115.8)
        self.assertNotEqual(gap['t'], 'BUTTON', 'the stoppage is not play: nothing to open')
        grows = [float(n['s']['flex'].split()[0]) for n in bar['k'] if data(n, 'phase')]
        self.assertEqual(grows, [jsround(p['t1'] - p['t0']) for p in g['breakdown']['phases']])

    def test_the_buttons(self):
        acts = first(self.card('first', 'goal-508.0'), 'km-acts')
        self.assertEqual([text(b) for b in acts['k']], ['Watch build-up', 'Start', 'Key moment', 'Finish', 'Breakdown'])
        self.assertEqual(data(acts['k'][0], 'goal'), 'goal-508.0', 'WATCH, as on the earlier card')
        self.assertIn('primary', classes(acts['k'][0]))
        pen = first(self.card('first', 'goal-4180.6'), 'km-acts')
        self.assertEqual([text(b) for b in pen['k']], ['Watch build-up', 'Watch penalty', 'Start', 'Key moment', 'Finish', 'Breakdown'])
        two = first(self.card('first', 'goal-1275.9'), 'km-acts')
        self.assertEqual([data(b, 'jump') for b in two['k'] if data(b, 'jump')], ['start', 'key', 'finish'], 'a goal without a development phase')

    def test_a_segment_opens_the_player_at_its_key_frame(self):
        w = self.out['segment']['watches'][0]
        p = phase(NEW_A, 'goal-508.0', 'decisive')
        ev = p['evidence']
        self.assertEqual((w['moment'], w['start'], w['view'], w['tier']), ('goal-508.0', 'key', 'tracking', 'world'))
        self.assertEqual((w['frame'], w['seek'], w['time']), (ev['frame'], ev['seek'], ev['time']), "the evidence's frame, its centre, its own time")
        self.assertEqual(w['window'], {'t0': ev['window']['t0'], 't1': goal(NEW_A, 'goal-508.0')['breakdown']['watch']['t1'], 'key': ev['time']},
                         'from just before the phase; Continue plays on to the goal')
        self.assertEqual(w['diagram'], {'title': ev['diagram']['title'], 'frame': ev['frame'], 'n': len(ev['diagram']['elements'])})
        self.assertEqual(w['overlay'], {'tier': 'world', 'width': 1920, 'n': len(ev['videoOverlay']['elements'])})
        self.assertEqual(w['follow'], ev['follow'])
        self.assertEqual(w['focus'], ev['players'])
        c = w['chip']
        self.assertEqual((c['title'], c['badge'], c['kind'], c['counter'], c['prev'], c['next']), (f'Goal {DOT} Team A (white) {DOT} 08:28', 'Scored', 'positive', '3 of 4', True, True))
        self.assertEqual(c['when'], f"Decisive moment {DOT} {floor_clock(p['t0'])}{DASH}{floor_clock(p['t1'])}")
        self.assertEqual(c['finding'], p['text'])
        self.assertIn('selected', classes(self.card('segment', 'goal-508.0')))

    def test_the_paused_frame_is_the_key_frame(self):
        # a phase's key time (window.key, tKey) can fall a frame or two from the frame sampled for it (build-up of the
        # first goal: tKey 503.05, the frame at 502.988): the player pauses on the frame and must read it as the key frame
        phases = [w for w in self.watches if w['start'] == 'key' and w.get('frame') is not None]
        self.assertGreaterEqual(len(phases), 6)
        for w in phases:
            with self.subTest(frame=w['frame']):
                self.assertTrue(w['window']['key'] - .5 / FPS <= w['seek'] < w['window']['key'] + 1 / FPS, (w['seek'], w['window']))
                self.assertTrue(w['window']['t0'] <= w['window']['key'] <= w['window']['t1'])
        start = next(w for w in self.watches if w['start'] == 'key' and w.get('frame') == 12575)
        self.assertEqual(start['window']['key'], 502.988)
        self.assertEqual(phase(NEW_A, 'goal-508.0', 'buildup')['tKey'], 503.05)

    def test_previous_and_next_move_along_the_phases(self):
        w = self.watches
        self.assertEqual([x.get('frame') for x in w[:3]], [12655, 12685, 12655], 'Next to the finish, nothing past it, Previous back')
        self.assertEqual((w[1]['chip']['counter'], w[1]['chip']['next']), ('4 of 4', False))

    def test_watch_build_up_and_watch_penalty(self):
        g = goal(NEW_A, 'goal-508.0')
        b = self.watches[3]
        self.assertEqual((b['moment'], b['start'], b['seek'], b['time']), ('goal-508.0', 'leadup', g['t'], g['t']))
        self.assertEqual(b['window'], {'t0': g['breakdown']['watch']['t0'], 't1': g['breakdown']['watch']['t1'], 'key': g['t']}, 'the whole attack, paused on the goal')
        self.assertEqual((b['diagram'], b['overlay'], b['follow']), (None, None, None))
        c = b['chip']
        self.assertEqual(c['finding'], g['breakdown']['positives'][0]['text'], 'what the team did best')
        self.assertEqual(c['when'], f'Score 1-0 {DOT} Open play {DOT} 5 s attack')
        self.assertEqual((c['counter'], c['prev'], c['next']), ('1 of 2', False, True))
        self.assertEqual([d[0] for d in c['details']], ['Build-up 08:22.', 'Development 08:23.', 'Decisive moment 08:24.', 'Finish 08:27.'], 'the goal phase by phase')
        p = goal(NEW_A, 'goal-4180.6')
        a = self.watches[4]
        self.assertEqual(a['window'], {'t0': p['breakdown']['watch']['t0'], 't1': p['breakdown']['watch']['t1'], 'key': p['breakdown']['sequence']['t1']},
                         'a penalty: the attack that won it, paused where it stopped')
        self.assertIn('paused where the penalty was won', a['chip']['when'])
        self.assertEqual(a['chip']['finding'], p['breakdown']['improvements'][0]['text'], 'what the team (conceding) could improve first')
        k = self.watches[5]
        self.assertEqual((k['start'], k['window']), ('leadup', {'t0': p['breakdown']['kickWatch']['t0'], 't1': p['breakdown']['kickWatch']['t1'], 'key': p['t']}),
                         'Watch penalty: the kick, paused on the goal')
        self.assertEqual(k['chip']['when'], f'Penalty kick {DOT} Score 2-1')
        self.assertEqual(k['chip']['finding'], phase(NEW_A, 'goal-4180.6', 'finish')['text'])

    def test_start_key_moment_and_finish(self):
        frames = [w.get('frame') for w in self.watches[6:9]]
        self.assertEqual(frames, [phase(NEW_A, 'goal-508.0', k)['evidence']['frame'] for k in ('buildup', 'decisive', 'finish')])
        self.assertTrue(all(w['start'] == 'key' for w in self.watches[6:9]))
        self.assertEqual(self.watches[8]['window']['t1'], goal(NEW_A, 'goal-508.0')['breakdown']['watch']['t1'])

    def test_nothing_is_asked_for_before_the_card_is_opened(self):
        o = self.out['first']
        self.assertEqual(els(section(o, 'mGoals'), lambda n: n['t'] == 'IMG'), [], 'no screenshot before Breakdown')
        for gid in ('goal-508.0', 'goal-1275.9', 'goal-4180.6', 'goal-4684.8'):
            det = first(goal_card(o, gid), km='goal-details')
            self.assertEqual((det.get('h'), det.get('k')), (1, None), 'closed and empty')
            self.assertEqual(attr(first(goal_card(o, gid), km='breakdown'), 'aria-expanded'), 'false')

    def test_the_phases_with_their_screenshots(self):
        c = self.card('opened', 'goal-508.0')
        self.assertEqual(attr(first(c, km='breakdown'), 'aria-expanded'), 'true')
        self.assertEqual(text(first(c, km='breakdown')), 'Hide breakdown')
        rows = by(first(c, km='phase-list'), 'km-gph')
        g = goal(NEW_A, 'goal-508.0')
        self.assertEqual([data(r, 'phase') for r in rows], [p['key'] for p in g['breakdown']['phases']])
        for r, p in zip(rows, g['breakdown']['phases']):
            with self.subTest(phase=p['key']):
                self.assertEqual(text(first(r, 'km-gph-name')), p['title'])
                self.assertEqual(text(first(r, km='phase-open')), f"{floor_clock(p['t0'])}{DASH}{floor_clock(p['t1'])}")
                self.assertEqual(text(first(r, 'km-gph-text')), p['text'])
                shot = first(r, 'km-shot')
                img = first(shot, tag='IMG')
                self.assertEqual(img['src'], f"/api/coaching/moments/frame?match={MATCH_ID}&frame={p['evidence']['frame']}&w=640", 'the frame route, this match')
                self.assertTrue(img['onerror'])
                over = first(shot, tag='SVG')
                self.assertEqual(attr(over, 'class'), 'cr-overlay', 'the overlay drawn over the frame')
                self.assertEqual(attr(over, 'viewBox'), '0 0 1920 1080', "in the source video's pixels, stretched over the image")
                self.assertEqual(shot['s'], {'aspectRatio': '1920 / 1080'})
                self.assertEqual(data(shot, 'shot'), 'frame')
        imgs = [n['src'] for n in els(section(self.out['opened'], 'mGoals'), lambda n: n['t'] == 'IMG')]
        self.assertEqual(len(imgs), 4, 'only the opened card asks for its frames')

    def test_a_screenshot_opens_its_phase(self):
        w = self.watches[10]
        self.assertEqual((w['start'], w.get('frame')), ('key', phase(NEW_A, 'goal-508.0', 'decisive')['evidence']['frame']))

    def test_an_image_tier_phase_shows_the_diagram_and_a_failed_frame_too(self):
        c = self.card('penalties', 'goal-4684.8')
        rows = {data(r, 'phase'): r for r in by(c, 'km-gph')}
        fin = first(rows['finish'], 'km-shot')
        self.assertEqual(data(fin, 'shot'), 'diagram')
        self.assertEqual(els(fin, lambda n: n['t'] == 'IMG'), [], 'tier image: no frame asked for')
        self.assertEqual(attr(first(fin, tag='SVG'), 'class'), 'cr-diagram')
        self.assertEqual(first(first(rows['buildup'], 'km-shot'), tag='IMG')['src'], f'/api/coaching/moments/frame?match={MATCH_ID}&frame=114555&w=640')
        w = self.out['failed']['watches'][-1]
        self.assertEqual((w['view'], w['tier']), ('board', 'image'), 'an image-tier phase opens on the 2D match')
        failed = first(by(goal_card(self.out['failed'], 'goal-4684.8'), 'km-gph')[0], 'km-shot')
        self.assertEqual(data(failed, 'shot'), 'diagram', 'a frame that failed to load: the diagram instead')
        self.assertEqual(els(failed, lambda n: n['t'] == 'IMG'), [])
        self.assertEqual(attr(first(failed, tag='SVG'), 'class'), 'cr-diagram')
        self.assertNotIn('h', failed)

    def test_what_went_well_and_what_could_improve(self):
        c = self.card('opened', 'goal-508.0')
        g = goal(NEW_A, 'goal-508.0')['breakdown']
        for side, head in (('positives', 'What Team A (white) did well'), ('improvements', 'What Team B (red) could improve')):
            box = first(c, km=side)
            items = by(box, km='item')
            with self.subTest(side=side):
                self.assertEqual(text(box['k'][0]), head)
                self.assertEqual(len(items), len(g[side]))
                for row, x in zip(items, g[side]):
                    t = first(row, tag='BUTTON', seek=str(x['t']))
                    self.assertEqual(text(t), floor_clock(x['t']))
                    chip = first(row, km='source')
                    self.assertEqual(text(chip), f"{x['source']} {DOT} {x['sure']}")
                    tag = first(row, km='category')
                    self.assertEqual((data(tag, 'category'), tag['t']), (x['category'], 'BUTTON'))
                    self.assertEqual(text(tag), next(k['title'] for k in NEW_A['matchAnalysis']['categories'] if k['id'] == x['category']))
                    self.assertTrue(text(row).startswith(floor_clock(x['t']) + x['text']))
        self.assertEqual(by(c, km='defended-well'), [])
        self.assertEqual(by(c, km='finding'), by(first(c, km='facts'), km='finding'), 'the findings only under All measured facts')

    def test_a_time_link_pauses_the_video_there(self):
        w = self.watches[9]
        g = goal(NEW_A, 'goal-508.0')
        x = g['breakdown']['positives'][0]
        self.assertEqual((w['start'], w['seek'], w['time']), ('key', x['t'], x['t']))
        self.assertEqual(w['window'], {'t0': g['breakdown']['watch']['t0'], 't1': g['breakdown']['watch']['t1'], 'key': x['t']})
        self.assertEqual(w['chip']['finding'], x['text'])
        self.assertEqual(w['chip']['when'], f"{floor_clock(x['t'])} {DOT} possession estimate, estimated")
        self.assertEqual([d[0] for d in w['chip']['details']], ['Went well.'] * 3 + ['Could improve.'] * 2)

    def test_a_category_link_opens_it_in_the_full_match_analysis(self):
        o = self.out['category']
        cat = category(o, 'transitions')
        self.assertIn('open', classes(cat))
        self.assertIn('selected', classes(cat))
        self.assertEqual(attr(first(cat, km='toggle'), 'aria-expanded'), 'true')
        body = first(cat, km='category-body')
        self.assertNotIn('h', body)
        self.assertTrue(body.get('k'), 'its evidence drawn')
        self.assertEqual(o['scrolled'][-1], ['transitions', 'start'])
        self.assertEqual(o['selected'], 'ma-transitions')

    def test_the_players_involved(self):
        o = run(job(steps=[{'do': 'click', 'within': 'mGoals', 'inside': {'goal': 'goal-1275.9'}, 'data': {'km': 'breakdown'}}]))[0]['last']
        box = first(goal_card(o, 'goal-1275.9'), km='players-involved')
        rows = by(box, 'km-gp-row')
        self.assertEqual([data(r, 'person') for r in rows], ['A-P067', 'A-P088', 'A-P052', 'B-P066', 'B-P095'], 'one line per player, in the order given')
        first_row = text(rows[0])
        self.assertTrue(first_row.startswith(readable(LABELS['A-P067']) + ' ' + DOT + ' on the ball: on the ball about 1 s'), first_row)
        self.assertIn('; run: ran about 18 m towards goal', first_row)
        self.assertIn('; struck: the player nearest the ball when it was struck', first_row)
        self.assertNotIn('A-P067', first_row, "the page's label, never the internal id")
        ident = first(rows[0], 'cr-id')
        self.assertEqual(ident['ti'], f"{LABELS['A-P067']} (internal id A-P067)")
        self.assertEqual(first(rows[3], 'km-gp-dot')['s'], {'background': '#f6b564'}, "the team's colour")

    def test_the_pointer_for_the_report_teams_side(self):
        scored = first(self.card('opened', 'goal-508.0'), km='pointer')
        p = goal(NEW_A, 'goal-508.0')['breakdown']['pointers']['scoring']
        self.assertEqual(text(scored), f"Coaching pointer{p['text']}{p['drillNote']}", 'scored: the scoring pointer, no drill: why')
        conceded = first(self.card('penalties', 'goal-4180.6'), km='pointer')
        q = goal(NEW_A, 'goal-4180.6')['breakdown']['pointers']['conceding']
        self.assertTrue(text(conceded).startswith(f"Coaching pointer{q['text']}"), 'conceded: the conceding pointer')
        drill = first(conceded, 'km-drill')
        self.assertEqual(data(drill, 'drill'), q['drill']['id'])
        self.assertIn('(in full under Training priorities)', text(drill), 'a drill of the training priorities: its name line only')

    def test_all_measured_facts_collapsed_and_notes_visible(self):
        c = self.card('opened', 'goal-508.0')
        facts = first(c, km='facts')
        self.assertEqual((facts['t'], facts['open']), ('DETAILS', False))
        g = goal(NEW_A, 'goal-508.0')
        self.assertEqual(text(first(facts, tag='SUMMARY')), f"All measured facts {DOT} {len(g['findings'])}")
        rows = by(facts, km='finding')
        self.assertEqual([text(first(r, km='source')) for r in rows], [f"{f['source']} {DOT} {f['sure']}" for f in g['findings']])
        self.assertEqual([data(first(r, tag='BUTTON'), 'seek') for r in rows], [str(f['t']) for f in g['findings']])

    def test_closing_keeps_the_screenshots_and_says_so(self):
        c = self.card('closed', 'goal-508.0')
        det = first(c, km='goal-details')
        self.assertEqual(det.get('h'), 1)
        self.assertEqual(attr(first(c, km='breakdown'), 'aria-expanded'), 'false')
        self.assertEqual(text(first(c, km='breakdown')), 'Breakdown')


def edited(report, change):
    r = copy.deepcopy(report)
    change(r)
    return r


def defended(r):
    g = goal(r, 'goal-4180.6')
    g['breakdown']['defendedWell'] = True
    g['breakdown']['improvements'] = [{'type': 'organised_beaten', 'text': 'Organised defence beaten: 6 Team A (white) outfield players were goal-side at 67:37.',
                                       't': 4057.58, 'phase': 'decisive', 'source': 'tracking', 'sure': 'measured', 'category': 'defensive_organisation',
                                       'influence': .5, 'players': [], 'moment': None}]
    g['notes'] = ['The ball was hidden behind the players for part of the build-up.']
    goal(r, 'goal-508.0')['breakdown']['timing'] = 'time'


def no_breakdown(r):
    for grp in ('scored', 'conceded'):
        for g in r['goals'][grp]:
            del g['breakdown']


def no_analysis(r):
    del r['matchAnalysis']


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class GoalVariants(unittest.TestCase):
    """The defended-well wording, phases split by time, notes, Team B's report, and the reports without breakdowns."""

    @classmethod
    def setUpClass(cls):
        pen = {'goal': 'goal-4180.6'}
        cls.defended, cls.team_b, cls.plain, cls.older, cls.nophases = run(
            job(edited(NEW_A, defended), steps=[{'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'km': 'breakdown'}}]),
            job(steps=[{'do': 'click', 'data': {'team': 'B'}, 'tag': 'BUTTON', 'name': 'b'},
                       {'do': 'click', 'within': 'mGoals', 'inside': {'goal': 'goal-1275.9'}, 'data': {'km': 'breakdown'}},
                       {'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'km': 'breakdown'}},
                       {'do': 'click', 'within': 'mGoals', 'inside': pen, 'tag': 'BUTTON', 'data': {'seek': '4180.58'}}]),
            job(edited(NEW_A, no_breakdown), steps=[{'do': 'click', 'within': 'mGoals', 'inside': pen, 'data': {'goal': 'goal-4180.6'}, 'tag': 'BUTTON'}]),
            job(with_goals(OLD_A, GOALS_A)),
            job(edited(NEW_A, lambda r: [goal(r, 'goal-508.0')['breakdown'].update(phases=[]),
                                         goal(r, 'goal-1275.9')['breakdown'].update(phases=[], positives=[], improvements=[])])))

    def test_a_defence_that_was_organised_is_said_to_have_been_beaten(self):
        c = goal_card(self.defended['last'], 'goal-4180.6')
        box = first(c, km='improvements')
        self.assertEqual(text(box['k'][0]), 'What Team A (white) could improve')
        self.assertEqual(text(first(box, km='defended-well')),
                         f'Team A (white){APOS}s defence was organised: this goal came from good attacking play, not from a defensive mistake.')
        self.assertEqual(len(by(box, km='item')), 1, 'the organised-defence finding listed after it')

    def test_phases_split_by_time_and_notes(self):
        c = goal_card(self.defended['first'], 'goal-508.0')
        note = first(first(c, km='timeline'), km='timing')
        self.assertEqual(text(note), 'phases split by time')
        n = by(goal_card(self.defended['first'], 'goal-4180.6'), km='note')
        self.assertEqual([text(x) for x in n], ['The ball was hidden behind the players for part of the build-up.'])
        self.assertEqual(first(goal_card(self.defended['first'], 'goal-4180.6'), km='goal-details').get('k'), None, 'notes stay visible, outside the breakdown')

    def test_team_b(self):
        b = self.team_b['b']
        self.assertEqual(keys(b), SECTIONS)
        self.assertEqual([(data(c, 'goal'), data(c, 'group'), text(first(c, 'km-score'))) for c in by(section(b, 'mGoals'), tag='ARTICLE')],
                         [('goal-4180.6', 'scored', '1-2'), ('goal-4684.8', 'scored', '2-2'), ('goal-508.0', 'conceded', '0-1'), ('goal-1275.9', 'conceded', '0-2')])
        last = self.team_b['last']
        conceded = first(goal_card(last, 'goal-1275.9'), km='pointer')
        q = goal(NEW_B, 'goal-1275.9')['breakdown']['pointers']['conceding']
        drill = first(conceded, 'km-drill')
        self.assertEqual(data(drill, 'drill'), q['drill']['id'])
        for part in (q['drill']['name'], q['drill']['setup'], *q['drill']['coachingPoints']):
            self.assertIn(part, text(drill), 'a drill not in the training priorities: in full')
        self.assertEqual(text(first(first(goal_card(last, 'goal-1275.9'), km='positives'), tag='H5')), 'What Team A (white) did well')
        w = last['watches'][-1]
        g = goal(NEW_B, 'goal-4180.6')
        self.assertEqual(w['window'], {'t0': g['breakdown']['kickWatch']['t0'], 't1': g['breakdown']['kickWatch']['t1'], 'key': 4180.58},
                         "a measured fact at the kick: the kick's stretch of play, not the attack two minutes before")

    def test_a_report_without_breakdowns_keeps_the_earlier_cards(self):
        o = self.plain['first']
        self.assertEqual(keys(o), SECTIONS)
        for c in by(section(o, 'mGoals'), tag='ARTICLE'):
            with self.subTest(goal=data(c, 'goal')):
                self.assertIsNone(data(c, 'breakdown'))
                self.assertEqual(by(c, km='timeline'), [])
                self.assertEqual([text(b) for b in by(c, tag='BUTTON') if data(b, 'goal')], ['Watch goal'])
                self.assertEqual(len(by(c, km='finding')), len(goal(NEW_A, data(c, 'goal'))['findings']), 'the findings shown, as before')
                self.assertEqual(by(c, tag='DETAILS'), [])
        w = self.plain['last']['watches'][-1]
        self.assertEqual((w['moment'], w['start']), ('goal-4180.6', 'leadup'))
        o = self.older['first']
        self.assertEqual(keys(o), ['mSummary', 'mGoals'] + OLD_SECTIONS[1:], 'an older report: no full match analysis')
        self.assertEqual(by(section(o, 'mGoals'), km='timeline'), [])
        self.assertEqual(sorted(data(c, 'goal') for c in by(section(o, 'mGoals'), tag='ARTICLE')), sorted(g['id'] for g in GOALS_A['scored'] + GOALS_A['conceded']))

    def test_a_breakdown_with_nothing_to_show_keeps_the_earlier_card(self):
        o = self.nophases['first']
        self.assertEqual(data(goal_card(o, 'goal-508.0'), 'breakdown'), '1', 'what went well still to show: the breakdown card, no timeline')
        self.assertEqual(by(goal_card(o, 'goal-508.0'), km='timeline'), [])
        self.assertEqual([data(b, 'jump') for b in by(goal_card(o, 'goal-508.0'), tag='BUTTON') if data(b, 'jump')], [])
        self.assertIsNone(data(goal_card(o, 'goal-1275.9'), 'breakdown'), 'no phase and nothing to say: the earlier card')


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class FullMatchAnalysis(unittest.TestCase):
    """The FULL MATCH ANALYSIS section of Team A's report."""

    @classmethod
    def setUpClass(cls):
        ts, do, bc = ({'_cls': 'km-cat', 'category': c} for c in ('team_shape', 'defensive_organisation', 'ball_control'))
        cls.out = run(job(steps=[
            {'do': 'click', 'within': 'mAnalysis', 'inside': ts, 'cls': 'km-cat-row', 'name': 'clicked'},
            {'do': 'click', 'within': 'mAnalysis', 'inside': ts, 'cls': 'km-meter', 'name': 'clicked2'},
            {'do': 'key', 'within': 'mAnalysis', 'inside': do, 'data': {'km': 'toggle'}, 'key': 'Enter', 'name': 'enter'},
            {'do': 'key', 'within': 'mAnalysis', 'inside': do, 'data': {'km': 'toggle'}, 'key': 'a', 'name': 'other'},
            {'do': 'key', 'within': 'mAnalysis', 'inside': do, 'data': {'km': 'toggle'}, 'key': ' ', 'name': 'space'},
            {'do': 'key', 'within': 'mAnalysis', 'inside': do, 'data': {'km': 'toggle'}, 'key': 'Enter'},
            {'do': 'click', 'within': 'mAnalysis', 'inside': do, 'data': {'goalLink': 'goal-4180.6'}, 'name': 'goal'},
            {'do': 'click', 'within': 'mAnalysis', 'data': {'km': 'open-category', 'category': 'ball_control'}, 'name': 'top'},
            {'do': 'click', 'within': 'mAnalysis', 'inside': bc, 'data': {'km': 'example', 'example': '0'}},
            {'do': 'method', 'name': 'momentNav', 'args': [1]},
            {'do': 'click', 'within': 'mAnalysis', 'inside': ts, 'cls': 'km-cat-row'}]))[0]
        cls.ma = NEW_A['matchAnalysis']
        cls.cats = {c['id']: c for c in cls.ma['categories']}

    def test_the_section(self):
        s = section(self.out['first'], 'mAnalysis')
        self.assertEqual(text(s['k'][0]), 'Full match analysis')
        self.assertEqual(text(s['k'][1]), self.ma['note'], 'the note as the intro')
        self.assertEqual(text(first(s, km='overview')), self.ma['overview']['text'])
        st, pr = first(s, km='strengths'), first(s, km='priorities')
        self.assertEqual(text(st['k'][0]), 'Top strengths')
        self.assertEqual(text(pr['k'][0]), 'Improvement priorities')
        self.assertEqual([data(b, 'category') for b in by(st, km='open-category')], [x['category'] for x in self.ma['overview']['strengths']])
        want = [x['title']+('low confidence' if x.get('confidence') == 'low' else '') for x in self.ma['overview']['priorities']]
        self.assertEqual([text(b) for b in by(pr, km='open-category')], want, 'no 0-100 number or band (audit COA-03)')
        self.assertIn('Pointer. ' + self.ma['overview']['priorities'][0]['pointer'], text(pr))
        self.assertEqual(text(first(s, km='possession')),
                         'Possession: Team A (white) had the ball 37% of the time PitchIQ could name a team on it (39% of the live play). A fact, not a score.')
        self.assertEqual(by(s, km='bands'), [], 'no bands legend: no 0-100 numbers are shown')
        self.assertEqual([data(c, 'category') for c in by(s, 'km-cat')], [c['id'] for c in self.ma['categories']])
        self.assertEqual(len(self.ma['categories']), 8)

    def test_the_bars(self):
        s = section(self.out['first'], 'mAnalysis')
        for cid, c in self.cats.items():
            row = first(category(self.out['first'], cid), 'km-cat-row')
            meter = first(row, 'km-meter')
            score, label = first(row, 'km-cat-score'), first(row, 'km-cat-label')
            with self.subTest(category=cid):
                self.assertEqual(text(first(row, 'km-cat-t')), c['title'])
                self.assertEqual(text(first(category(self.out['first'], cid), km='summary')), c['summary'])
                if c['status'] == 'not_enough_data':
                    self.assertIsNone(c['score'])
                    self.assertEqual(text(score), '', 'no number')
                    self.assertEqual(text(label), 'Not enough data')
                    self.assertEqual(by(meter, 'km-meter-mark'), [], 'no marker')
                    self.assertIn('none', classes(meter), 'a muted track')
                    self.assertIsNone(attr(meter, 'role'))
                    self.assertEqual(attr(meter, 'aria-hidden'), 'true')
                    continue
                # no 0-100 number, marker or band (audit COA-03): what the judgement rests on, in words
                self.assertEqual(text(score), '', 'no number')
                self.assertEqual(by(meter, 'km-meter-mark'), [], 'no marker')
                self.assertIsNone(attr(meter, 'role'))
                self.assertEqual(attr(meter, 'aria-hidden'), 'true')
                low = c['status'] == 'low_confidence'
                self.assertEqual(text(label), seen_text(c) + ('Low confidence' if low else ''))
                self.assertEqual(len(by(label, 'km-cat-low')), 1 if low else 0)
        self.assertEqual(els(s, lambda n: n['t'] in ('INPUT', 'PROGRESS')), [], 'a read-only bar, never an input')
        self.assertEqual(els(s, lambda n: attr(n, 'role') == 'slider'), [])
        self.assertEqual({c['status'] for c in self.cats.values()}, {'scored', 'low_confidence', 'not_enough_data'}, 'the fixture has every status')

    def test_collapsed_rows(self):
        for cid in self.cats:
            cat = category(self.out['first'], cid)
            toggle = first(cat, km='toggle')
            body = first(cat, km='category-body')
            with self.subTest(category=cid):
                self.assertEqual({k: attr(toggle, k) for k in ('role', 'tabindex', 'aria-expanded', 'aria-controls')},
                                 {'role': 'button', 'tabindex': '0', 'aria-expanded': 'false', 'aria-controls': body['id']})
                self.assertEqual((body.get('h'), body.get('k')), (1, None), 'closed, drawn when opened')
                self.assertEqual(attr(first(cat, 'km-cat-chev'), 'aria-hidden'), 'true')
        self.assertEqual(els(section(self.out['first'], 'mAnalysis'), lambda n: n['t'] == 'IMG'), [], 'no screenshot before a category opens')

    def test_click_toggles(self):
        cat = category(self.out['clicked'], 'team_shape')
        self.assertEqual(attr(first(cat, km='toggle'), 'aria-expanded'), 'true')
        self.assertIn('open', classes(cat))
        body = first(cat, km='category-body')
        self.assertNotIn('h', body)
        c = self.cats['team_shape']
        self.assertEqual([data(p, 'part') for p in by(body, 'km-cat-part')], ['measures', 'why', 'positives', 'concerns', 'statistics', 'examples', 'moments', 'pointers'])
        imgs = [n['src'] for n in els(body, lambda n: n['t'] == 'IMG')]
        self.assertEqual(imgs, [f"/api/coaching/moments/frame?match={MATCH_ID}&frame={e['evidence']['frame']}&w=640" for e in c['examples']
                                if e['evidence']['tier'] in ('world', 'pinned')], "the examples' frames, asked for now")
        cat2 = category(self.out['clicked2'], 'team_shape')
        self.assertEqual(attr(first(cat2, km='toggle'), 'aria-expanded'), 'false', 'a click on the bar closes it again')
        self.assertEqual(first(cat2, km='category-body').get('h'), 1)

    def test_enter_and_space_toggle(self):
        self.assertEqual(attr(first(category(self.out['enter'], 'defensive_organisation'), km='toggle'), 'aria-expanded'), 'true')
        self.assertEqual(attr(first(category(self.out['other'], 'defensive_organisation'), km='toggle'), 'aria-expanded'), 'true', 'another key: nothing')
        self.assertEqual(attr(first(category(self.out['space'], 'defensive_organisation'), km='toggle'), 'aria-expanded'), 'false')
        self.assertEqual(self.out['space']['keys'], [{'key': 'Enter', 'prevented': True}, {'key': 'a', 'prevented': False}, {'key': ' ', 'prevented': True}],
                         'Enter and Space are taken (no page scroll), other keys left alone')

    def test_the_evidence_in_order(self):
        cat = category(self.out['goal'], 'defensive_organisation')
        c = self.cats['defensive_organisation']
        body = first(cat, km='category-body')
        parts = {data(p, 'part'): p for p in by(body, 'km-cat-part')}
        self.assertEqual(list(parts), ['measures', 'why', 'positives', 'concerns', 'statistics', 'examples', 'moments', 'goals', 'pointers'])
        self.assertEqual([text(p['k'][0]) for p in parts.values()], ['What this measures', 'Why PitchIQ gave this rating', 'What the team did well',
                                                                    'What needs improvement', 'Supporting statistics', 'Key video examples', 'Related key moments',
                                                                    'Related goals', 'Coaching pointers'])
        self.assertEqual(text(parts['measures']), 'What this measures' + c['measures'])
        self.assertEqual(text(parts['why']), 'Why PitchIQ gave this rating' + c['why'])
        self.assertEqual([text(li) for li in by(parts['concerns'], tag='LI')], c['concerns'])
        chips = [text(x) for x in by(parts['statistics'], 'cr-metric')]
        self.assertEqual(chips, ['Outfield players goal-side (median) 9', 'Moments with the ball within 35 m of goal 63 s', 'Eligible situations 64', 'Decided 52',
                                 'Positive / concern / neutral 48 / 4 / 12', 'Time judged 2 min 48 s', 'Coverage of live play 6%', f'80% range 86{DASH}96'])
        self.assertEqual([(text(first(li, km='example')), text(first(li, 'km-ex-kind'))) for li in by(parts['examples'], tag='LI')],
                         [(e['clock'], 'Went well' if e['kind'] == 'positive' else 'Concern') for e in c['examples']])
        present = [m['id'] for m in c['moments'] if m['id'] in NEW_A['moments']]
        self.assertEqual([data(b, 'watch') for b in by(parts['moments'], tag='BUTTON')], present)
        self.assertEqual([text(b) for b in by(parts['goals'], tag='BUTTON')], ['See conceded goal at 69:41', 'See conceded goal at 78:05'], 'one link per goal')
        foot = first(body, km='rubric')
        self.assertEqual(text(foot), f"Data confidence: normal (coverage 6% of the team{APOS}s live play). Rubric version 1, advanced band: {c['rubric']['rule']}")

    def test_related_moments_only_when_the_report_has_them(self):
        cat = category(self.out['last'], 'team_shape')
        c = self.cats['team_shape']
        ids = [m['id'] for m in c['moments']]
        present = [i for i in ids if i in NEW_A['moments']]
        self.assertLess(len(present), len(ids), 'the fixture names a moment the report does not have')
        part = first(cat, 'km-cat-part', part='moments')
        self.assertEqual([data(li, 'moment') for li in by(part, tag='LI')], present)

    def test_a_goal_link_opens_the_goal_card(self):
        o = self.out['goal']
        card = goal_card(o, 'goal-4180.6')
        self.assertEqual(first(card, km='goal-details').get('h'), None, 'its breakdown opened')
        self.assertEqual(attr(first(card, km='breakdown'), 'aria-expanded'), 'true')
        self.assertIn('selected', classes(card))
        self.assertEqual(o['scrolled'][-1], ['goal-4180.6', 'start'])

    def test_an_overview_item_opens_its_category(self):
        o = self.out['top']
        cat = category(o, 'ball_control')
        self.assertEqual(attr(first(cat, km='toggle'), 'aria-expanded'), 'true')
        self.assertIn('selected', classes(cat))
        self.assertEqual(o['scrolled'][-1], ['ball_control', 'start'])
        drill = first(first(cat, 'km-cat-part', part='drill'), 'cr-none')
        self.assertEqual(text(drill), self.cats['ball_control']['drillNote'], 'no drill: why')

    def test_an_example_opens_the_moment_player(self):
        ws = self.out['last']['watches']
        c = self.cats['ball_control']
        for w, e, k in ((ws[0], c['examples'][0], 0), (ws[1], c['examples'][1], 1)):
            ev = e['evidence']
            with self.subTest(example=k):
                self.assertEqual((w['moment'], w['start'], w['frame'], w['seek'], w['time']), ('ma-ball_control', 'leadup', ev['frame'], ev['seek'], ev['time']))
                self.assertEqual(w['window'], {'t0': min(ev['window']['t0'], ev['time']), 't1': max(ev['window']['t1'], ev['time']), 'key': ev['time']})
                self.assertTrue(w['window']['key'] - .5 / FPS <= w['seek'] < w['window']['key'] + 1 / FPS)
                self.assertEqual(w['diagram'], {'title': ev['diagram']['title'], 'frame': ev['frame'], 'n': len(ev['diagram']['elements'])})
                self.assertEqual(w['overlay']['n'], len(ev['videoOverlay']['elements']))
                self.assertEqual((w['tier'], w['follow'], w['focus']), (ev['tier'], ev['follow'], ev['players']))
                self.assertEqual((w['chip']['title'], w['chip']['finding'], w['chip']['when'], w['chip']['counter']), ('Ball control', e['text'], e['clock'], f'{k + 1} of 6'))
                self.assertEqual(w['chip']['badge'], 'Positive' if e['kind'] == 'positive' else 'Concern')
                seen = seen_text(c)
                self.assertEqual(w['chip']['details'][0], ['Judged.', seen[0].upper()+seen[1:]+('.' if c['status'] != 'low_confidence' else ' (low confidence).')])
        self.assertEqual(c['examples'][0]['t'], 247.89)
        self.assertNotEqual(c['examples'][0]['evidence']['window']['key'], c['examples'][0]['evidence']['time'], 'the key time a frame or two from the frame shown')

    def test_watching_a_related_moment(self):
        o = run(job(steps=[{'do': 'click', 'within': 'mAnalysis', 'inside': {'_cls': 'km-cat', 'category': 'team_balance'}, 'cls': 'km-cat-row'},
                           {'do': 'click', 'within': 'mAnalysis', 'inside': {'part': 'moments'}, 'tag': 'BUTTON'}]))[0]
        cat = category(o['last'], 'team_balance')
        ids = [data(li, 'moment') for li in by(first(cat, 'km-cat-part', part='moments'), tag='LI')]
        w = o['last']['watches'][-1]
        self.assertEqual(w['moment'], ids[0])
        m = NEW_A['moments'][ids[0]]
        self.assertEqual((w['start'], w['seek'], w['window']), ('leadup', m['evidence']['seek'], m['evidence']['window']), "as a moment card's WATCH")
        self.assertEqual(w['chip']['counter'], f'1 of {len(ids)}')


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class AnalysisVariants(unittest.TestCase):
    def test_an_error_is_said_quietly_and_the_rest_renders(self):
        broken = edited(NEW_A, lambda r: r.update(matchAnalysis={'kind': 'full-match-analysis', 'version': 1, 'team': 'A', 'error': 'the scan of the match failed'}))
        none, err, gone = run(job(edited(NEW_A, no_analysis)), job(broken), job(edited(NEW_A, lambda r: r.update(matchAnalysis=None))))
        self.assertEqual(keys(none['first']), [k for k in SECTIONS if k != 'mAnalysis'], 'no analysis: no section')
        o = err['first']
        self.assertEqual(keys(o), SECTIONS)
        self.assertEqual(text(section(o, 'mAnalysis')), 'Full match analysisThe full match analysis could not be made: the scan of the match failed.')
        self.assertIn('cr-none', classes(first(section(o, 'mAnalysis'), km='analysis-error')))
        self.assertTrue(text(section(o, 'mTraining')).startswith('Training priorities'))
        self.assertEqual(text(section(gone['first'], 'mAnalysis')), 'Full match analysisThe full match analysis could not be made: it is not part of this report.')

    def test_category_tags_without_the_analysis_are_not_links(self):
        o = run(job(edited(NEW_A, no_analysis), steps=[{'do': 'click', 'within': 'mGoals', 'inside': {'goal': 'goal-508.0'}, 'data': {'km': 'breakdown'}}]))[0]['last']
        tags = by(goal_card(o, 'goal-508.0'), 'km-cat-tag')
        self.assertTrue(tags)
        self.assertTrue(all(t['t'] == 'SPAN' and 'off' in classes(t) for t in tags), 'nothing to jump to')
        self.assertEqual(text(tags[0]), 'Transitions')

    def test_team_b(self):
        o = run(job(steps=[{'do': 'click', 'data': {'team': 'B'}, 'tag': 'BUTTON'}]))[0]['last']
        self.assertEqual(keys(o), SECTIONS)
        ma = NEW_B['matchAnalysis']
        s = section(o, 'mAnalysis')
        self.assertEqual(text(first(s, km='overview')), ma['overview']['text'])
        nd = [c['id'] for c in ma['categories'] if c['status'] == 'not_enough_data']
        self.assertEqual(nd, ['transitions', 'pressing_cover'])
        for cid in nd:
            self.assertEqual(text(first(category(o, cid), 'km-cat-score')), '')
        self.assertIn('Team B (red) had the ball 63%', text(first(s, km='possession')))


def ball_spec():
    return {'team': 'A', 'attack': 'right', 'title': 'Development', 'elements': [
        {'type': 'player', 'id': 'A-01', 'team': 'A', 'x': .5, 'y': .5, 'kind': 'O'},
        {'type': 'ball', 'x': .5, 'y': .55},
        {'type': 'ballPath', 'points': [[.4, .5], [.45, .52], [.5, .55]]},
        {'type': 'zzz', 'x': .2, 'y': .2, 'points': [[.1, .1], [.2, .2]]},
        {'type': 'ballPath', 'points': [[.1, .1]]},
        {'type': 'ball', 'x': 'left', 'y': .3}]}


def overlay_spec(tier):
    return {'width': 1920, 'height': 1080, 'tier': tier, 'elements': [
        {'type': 'player', 'id': 'A-01', 'x': 600, 'y': 560, 'box': [585, 520, 30, 40], 'kind': 'O', 'emphasis': True},
        {'type': 'ball', 'x': 500, 'y': 540},
        {'type': 'ballPath', 'points': [[100, 500], [300, 520], [500, 540]]},
        {'type': 'zzz', 'x': 10, 'y': 10}]}


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class BallDrawing(unittest.TestCase):
    """paint: the ball (a small light disc with a dark halo, above the players; over the video a thin light ring around
    it, never a disc over the ball) and its observed path (a thin solid light line, under the players; over the video a
    thin ribbon) on the diagram, the board and the video at tier world; unknown element types ignored."""

    @classmethod
    def setUpClass(cls):
        cls.out = run({'kind': 'paint', 'diagram': ball_spec(), 'overlays': {t: overlay_spec(t) for t in ('world', 'pinned', 'image')}})[0]

    def test_the_diagram(self):
        d = self.out['diagram']
        M, L, W = 4.5, 105, 68
        balls = [k for k, x in enumerate(d) if x['tag'] == 'CIRCLE' and x['fill'] == '#f4f7f4' and x['r'] == jsround(1.6 * .45)]
        self.assertEqual(len(balls), 1, 'one ball: the malformed one is skipped')
        ball = d[balls[0]]
        self.assertEqual((ball['cx'], ball['cy'], ball['stroke']), (M + .5 * L, jsround(M + .55 * W), '#07131bd9'), 'a light disc with a dark halo')
        pts = ' '.join(f'{jsround(M + x * L):g},{jsround(M + y * W):g}' for x, y in [[.4, .5], [.45, .52], [.5, .55]])
        path = [k for k, x in enumerate(d) if x['tag'] == 'POLYLINE' and x['points'] == pts]
        self.assertEqual(len(path), 2, 'the path over its halo')
        self.assertEqual([d[k]['stroke'] for k in path], ['#07131bd9', '#f4f7f4'])
        self.assertIsNone(d[path[1]]['dash'], 'solid: observed')
        self.assertEqual(d[path[1]]['width'], jsround(.35 * .65), 'thin')
        player = next(k for k, x in enumerate(d) if x['tag'] == 'CIRCLE' and x['fill'] == '#b98cff')
        self.assertLess(max(path), player, 'the path under the player')
        self.assertGreater(balls[0], player, 'the ball above the player')
        self.assertFalse(any(x['cx'] == M + .2 * L or (x['points'] or '').startswith(f'{M + .1 * L:g},') for x in d), 'an unknown type draws nothing')

    def test_the_video_overlay_at_world_only(self):
        world = self.out['svg_world']
        u = 1920 / 640
        u = 1920 / 960                      # the report's frame: TELE units of a picture shown about 960 px wide
        balls = [x for x in world if x['tag'] == 'CIRCLE' and x['stroke'] == '#f4f7f4']
        self.assertEqual([(b['cx'], b['cy'], b['r'], b['fill']) for b in balls], [(500, 540, jsround(7 * u), 'none')], 'a thin ring around the ball')
        self.assertGreaterEqual(len([x for x in world if x['tag'] == 'POLYGON' and x['fill'] == '#f4f7f4']), 1, 'its path: a thin ribbon')
        for tier in ('pinned', 'image'):
            spec = self.out['svg_' + tier]
            with self.subTest(tier=tier):
                self.assertFalse(any('#f4f7f4' in (x['fill'], x['stroke']) for x in spec), 'no ball and no path where the registration is not pitch-accurate')
                self.assertTrue(any(x['tag'] in ('ELLIPSE', 'PATH', 'RECT') for x in spec), 'the player is still drawn (a ring; a box at the image tier)')
        arcs = lambda log: [c for c in log if c[0] == 'arc' and c[1:4] == [250, 270, jsround(7 * .5)]]
        self.assertEqual(len(arcs(self.out['video_world'])), 2, 'the canvas over the video (960 px wide): the ring over its dark edge')
        self.assertIn(['set', 'strokeStyle', '#f4f7f4'], self.out['video_world'])
        self.assertEqual(arcs(self.out['video_image']), [])
        self.assertNotIn(['set', 'strokeStyle', '#f4f7f4'], self.out['video_image'])

    def test_the_board(self):
        log, (x, y), r = self.out['board'], self.out['boardBall'], self.out['boardRadius']
        self.assertEqual(len([c for c in log if c[0] == 'arc' and c[1:4] == [x, y, jsround(r * .45)]]), 1, 'the ball on the 2D board')
        self.assertIn(['set', 'fillStyle', '#f4f7f4'], log)
        self.assertTrue(any(c[0] == 'lineTo' for c in log), 'and its path')


class Styles(unittest.TestCase):
    def test_the_styles(self):
        p = page()
        for rule in ('.km-ph-seg{', '.km-ph-gap{', 'repeating-linear-gradient(135deg', '.km-meter{', 'linear-gradient(90deg,var(--danger),var(--amber) 50%,var(--green))',
                     '.km-meter-mark{', '.km-meter.none{', '.km-cat-row{', '.km-cat-row:hover{', '.km-cat-t:focus-visible{', '.km-cat.open .km-cat-chev{',
                     '.km-cat-body[hidden]{display:none}', '.km-shot{', '.km-shot .cr-overlay{', 'details.km-facts', '.km-conf.c-low{'):
            self.assertIn(rule, p, rule)
        css = p[p.index('.km-goal-meta{'):p.index('</style>')]
        self.assertEqual([c for c in css if ord(c) > 127], [], 'ASCII')
        with open(os.path.join(ROOT, 'index.html'), 'rb') as handle:
            data_ = handle.read()
        self.assertEqual(data_.count(b'\n'), data_.count(b'\r\n'), 'index.html keeps CRLF')


if __name__ == '__main__':
    unittest.main()
