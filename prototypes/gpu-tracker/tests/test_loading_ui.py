"""The page while something is worked out (index.html's loading styles; skipped without node):

- the home page (home.js): a match being analysed shows a green ring over its frame that fills up, the percentage in
  its middle; each poll draws the cards again, so the ring starts at the value it showed last and glides to the new
  one, the percentage counting with it; a paused or failed analysis keeps its ring, amber and still;
- the Analytics board (teamshape.js, analytics.js): while a report is asked for, an overlay (index.html #anBusy) shows a
  pitch being scanned, what is computed and a sweep; it goes when the answer is drawn. The two views share it: the
  view that is not shown never writes to it (box.dataset.owner says whose it is);
- the styles: one look for every <progress>, the reduced-motion rule, ASCII.

Run:  python -m unittest test_loading_ui          (from this directory)
"""
import json
import math
import os
import shutil
import subprocess
import unittest

import scene  # noqa: F401  (adds the prototype directory to sys.path)
from test_analytics_panels import FILES as ANALYTICS_FILES, player_job, shape_job

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which('node')
RING_C = 2 * math.pi * 44

HOME = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class Node {
  constructor(tag) {
    this.tagName = String(tag); this.children = []; this.parentElement = null; this.attrs = {}; this.dataset = {}; this.style = {};
    this.hidden = false; this.disabled = false; this.own = ''; this.cls = ''; this.listeners = {};
    const self = this;
    this.classList = {add: (...c) => c.forEach((x) => self.mark(x, true)), remove: (...c) => c.forEach((x) => self.mark(x, false)),
                      toggle: (c, on) => { const want = on === undefined ? !self.has(c) : !!on; self.mark(c, want); return want; }, contains: (c) => self.has(c)};
  }
  get className() { return this.cls; }
  set className(v) { this.cls = String(v); }
  has(c) { return this.cls.split(/\s+/).includes(c); }
  mark(c, on) { const s = new Set(this.cls.split(/\s+/).filter(Boolean)); if (on) s.add(c); else s.delete(c); this.cls = [...s].join(' '); }
  get textContent() { return this.own + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.own = String(v); this.children = []; }
  get isConnected() { let n = this; while (n.parentElement) n = n.parentElement; return n === root; }
  append(...cs) { for (const c of cs) { c.parentElement = this; this.children.push(c); } }
  replaceChildren(...cs) { for (const c of this.children) c.parentElement = null; this.own = ''; this.children = []; this.append(...cs); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'class') this.cls = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
}
class Text { constructor(t) { this.data = String(t); this.parentElement = null; } get textContent() { return this.data; } set textContent(v) { this.data = String(v); } }
const root = new Node('body'), els = {};
const byId = (id) => els[id] || (els[id] = (() => { const n = new Node('div'); n.id = id; root.append(n); return n; })());
let now = 0, frames = [], timers = [];
const sandbox = {
  document: {getElementById: byId, createElement: (t) => new Node(t), createElementNS: (ns, t) => Object.assign(new Node(t), {ns}),
             createTextNode: (t) => new Text(t), querySelectorAll: () => [], documentElement: {dataset: {}}, body: new Node('body')},
  location: {hash: '', reload() {}}, history: {replaceState() {}}, console: {log() {}, error() {}},
  matchMedia: () => ({matches: !!input.reduced}), requestAnimationFrame: (f) => { frames.push(f); return frames.length; },
  performance: {now: () => now}, setTimeout: (f, ms) => { timers.push(f); return timers.length; }, clearTimeout() {},
  fetch: async () => ({ok: true, json: async () => answers.length > 1 ? answers.shift() : answers[0]}),
  encodeURIComponent, Object, Math, String, Number, JSON, Map, Set, Promise, Array, Error};
sandbox.window = sandbox;
const answers = input.answers.slice();
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(input.file, 'utf8'), sandbox, {filename: input.file});
const settle = async () => { for (let k = 0; k < 20; k++) await new Promise((r) => setImmediate(r)); };
const tick = (ms) => { now += ms; const run = frames; frames = []; for (const f of run) f(now); };
const all = (n, out = []) => { out.push(n); for (const c of n.children || []) all(c, out); return out; };
function look() {
  return byId('hmCards').children.map((card) => {
    const nodes = all(card), thumb = nodes.find((n) => n.has && n.has('hm-thumb')), ring = nodes.find((n) => n.has && n.has('hm-ring'));
    if (!ring) return {thumb: thumb.cls, ring: null};
    const arc = all(ring).find((n) => n.has && n.has('val')), txt = all(ring).find((n) => n.has && n.has('hm-ring-txt'));
    return {thumb: thumb.cls, ring: {cls: ring.cls, role: ring.attrs.role, now: ring.attrs['aria-valuenow'], label: ring.attrs['aria-label'], title: ring.title || '',
                                     offset: Number(arc.style.strokeDashoffset), number: txt.children[0].textContent, word: txt.children[1].textContent,
                                     orbit: all(ring).some((n) => n.has && n.has('orbit')), svg: all(ring).filter((n) => n.ns).length}};
  });
}
(async () => {
  const out = {};
  sandbox.Home.start();
  await settle();
  out.drawn = look();                        // drawn: each ring at the value it showed last (none yet: 0)
  tick(16); tick(16); tick(500);             // the transition starts two frames on; half way
  out.half = look();
  tick(600);
  out.first = look();
  timers.pop()(); await settle();            // the next poll
  out.polled = look();
  tick(16); tick(16); tick(1100);
  out.second = look();
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""

BUSY = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = () => new Proxy({}, {get: (o, k) => k === 'measureText' ? (s) => ({width: String(s).length * 6})
  : k === 'createImageData' ? (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}) : () => {}, set: () => true});
function element(tag) {
  return {tagName: tag, children: [], style: {setProperty() {}}, dataset: {}, hidden: false, disabled: false, value: '', textContent: '',
          className: '', width: 0, height: 0, clientWidth: 960, offsetWidth: 960, classList: {toggle() {}, add() {}, remove() {}},
          append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; }, setAttribute() {}, addEventListener() {},
          getContext: () => context(), getBoundingClientRect: () => ({left: 0, top: 0, width: 960, height: 124})};
}
function select(value) {
  const e = element('select');
  e.value = value;
  e.replaceChildren = function (...c) { this.children = c; if (!c.some((o) => o.value === this.value)) this.value = c.length ? c[0].value : ''; };
  return e;
}
const sandbox = {document: {createElement: element, createTextNode: (text) => ({textContent: text})}, console, setTimeout, clearTimeout, URLSearchParams,
                 localStorage: {getItem: () => null, setItem() {}}, devicePixelRatio: 1, addEventListener() {}};
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const path of Object.values(input.files)) vm.runInContext(fs.readFileSync(path, 'utf8'), sandbox, {filename: path});
const settle = async () => { for (let k = 0; k < 20; k++) await new Promise((r) => setTimeout(r, 0)); };
const colours = {A: '#b98cff', B: '#f6b564'};
const holds = [];
const held = (value) => new Promise((resolve) => holds.push(() => resolve(value)));
const release = async () => { const run = holds.splice(0); for (const f of run) f(); await settle(); };
const busy = {box: Object.assign(element('div'), {hidden: true}), text: element('b'), sub: element('small')};
const look = () => ({hidden: busy.box.hidden, text: busy.text.textContent, sub: busy.sub.textContent, owner: busy.box.dataset.owner || null});

// a full match's server: the trail only when it is asked for (a segment's answer carries it always and serves every tab)
const bare = (report) => { const r = JSON.parse(JSON.stringify(report)); delete r.trail; for (const h of r.halves || []) delete h.trail; return r; };
function playerView(job) {
  const tabs = ['heatmap', 'average', 'trail'].map((tab) => Object.assign(element('button'), {dataset: {tab}}));
  const controls = {tabs, team: select(job.team), player: select(job.player), range: select('full'), custom: element('div'),
                    t0: element('input'), t1: element('input'), scope: select(job.scope), scopeWrap: element('div')};
  return sandbox.Analytics.create({canvas: element('canvas'), notice: element('div'), status: element('div'), legend: element('div'), insights: element('div'),
                                   controls, busy, api: (url) => held(url.includes('trail=1') ? job.report : bare(job.report)), video: {currentTime: 0}, board: {colours}});
}
function shapeView(job) {
  const tabs = ['width', 'line', 'formation'].map((tsTab) => Object.assign(element('button'), {dataset: {tsTab}}));
  const controls = {tabs, team: select(job.team), mode: select('observed'), range: select('full'), custom: element('div'), t0: element('input'),
                    t1: element('input'), formationView: select('average'), modeWrap: element('div'), formationViewWrap: element('div')};
  const api = (url) => held(url.startsWith('/api/team-shape/snapshot') ? job.snapshot
    : new URLSearchParams(url.split('?')[1]).get('team') === job.team ? job.report : job.other);
  return sandbox.TeamShape.create({canvas: element('canvas'), notice: element('div'), status: element('div'), legend: element('div'), insights: element('div'),
                                   controls, api, busy, post: async () => ({}), video: {currentTime: job.shape.at}, board: {colours}, under: element('div'),
                                   chart: element('canvas'), timeline: element('div'), snap: element('input'), snapTime: element('span')});
}
(async () => {
  const out = {};
  const player = playerView(input.player), shape = shapeView(Object.assign({shape: input.shape}, input.shape));
  // the player analytics ask for their first answer: the overlay says what is computed for whom
  player.load(input.player.result, input.player.info); await settle();
  out.player = look();
  await release();
  out.playerDone = look();
  // team shape shown: the player view pauses, team shape asks for its report, then the snapshot at the video's time
  player.setPaused(true);
  shape.load(input.shape.result, input.shape.info); shape.setActive(true); await settle();
  out.shape = look();
  await release();
  out.shapeSnapshot = look();
  await release(); await release();
  out.shapeDone = look();
  // a player answer on its way when team shape is shown: its overlay goes with it, and team shape's never shows for it
  shape.setActive(false); player.setPaused(false); await settle();
  player.setTab('trail'); await settle();
  out.trail = look();
  player.setPaused(true); await settle();
  out.paused = look();
  await release();
  out.pausedDone = look();
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def node(script, payload):
    done = subprocess.run([NODE, '-e', script], input=json.dumps(payload), capture_output=True, text=True, encoding='utf-8', timeout=120)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def match(key, state, progress=None, full_state=None, stage=None):
    a = {'state': state, 'segments': 0, 'full': {'id': f'm-{key}', 'state': full_state or state, 'done': 3, 'segments': 10}, 'progress': progress}
    if stage:
        a['stage'] = stage
    return {'key': key, 'file': f'{key}.mp4', 'name': f'{key}.mp4', 'thumb': f'/api/home/thumb?file={key}.mp4', 'added': None,
            'video': {'duration': 5400.0, 'height': 1080}, 'sizeMB': 900.0, 'analysis': a}


def listing(*matches):
    return {'matches': list(matches), 'open': None, 'busy': True, 'readOnly': False}


@unittest.skipUnless(NODE, 'needs node to run home.js')
class TheHomeRing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first = listing(match('run', 'running', .37, stage='Tracking'), match('paused', 'stopped', .5), match('failed', 'stopped', .2, full_state='failed'),
                        match('done', 'full'), match('new', 'none'))
        second = listing(match('run', 'running', .42, stage='Tracking'), match('paused', 'stopped', .5), match('failed', 'stopped', .2, full_state='failed'),
                         match('done', 'full'), match('new', 'none'))
        cls.out = node(HOME, {'file': os.path.join(ROOT, 'home.js'), 'answers': [first, second]})

    def test_a_running_match_fills_a_green_ring_with_its_percentage(self):
        run = self.out['first'][0]
        self.assertIn('is-busy', run['thumb'].split())
        r = run['ring']
        self.assertEqual((r['cls'], r['role'], r['now'], r['word'], r['orbit']), ('hm-ring', 'progressbar', '37', 'Analyzing', True))
        self.assertEqual(r['number'], '37%')
        self.assertAlmostEqual(r['offset'], RING_C * (1 - .37), places=3)
        self.assertEqual(r['label'], 'run.mp4: full match analysis')
        self.assertEqual(r['title'], 'Tracking: 37%')
        self.assertEqual(r['svg'], 5, 'the svg, its track, the arc, the light running round (a group and its circle)')

    def test_the_ring_starts_where_it_was_and_glides(self):
        drawn, half = self.out['drawn'][0]['ring'], self.out['half'][0]['ring']
        self.assertEqual((drawn['number'], drawn['offset']), ('0%', RING_C), 'first drawn empty')
        self.assertAlmostEqual(half['offset'], RING_C * (1 - .37), places=3, msg='the arc is given its value (CSS makes it glide)')
        self.assertTrue(0 < int(half['number'][:-1]) < 37, half['number'])
        polled = self.out['polled'][0]['ring']
        self.assertEqual((polled['number'], polled['now']), ('37%', '42'), 'the next poll starts at the value shown last')
        self.assertAlmostEqual(polled['offset'], RING_C * (1 - .37), places=3)
        second = self.out['second'][0]['ring']
        self.assertEqual(second['number'], '42%')
        self.assertAlmostEqual(second['offset'], RING_C * (1 - .42), places=3)

    def test_a_paused_or_failed_analysis_keeps_a_still_amber_ring(self):
        paused, failed = self.out['first'][1]['ring'], self.out['first'][2]['ring']
        self.assertEqual((paused['cls'], paused['word'], paused['number'], paused['orbit']), ('hm-ring is-stopped', 'Paused', '50%', False))
        self.assertEqual((failed['word'], failed['number']), ('Failed', '20%'))
        self.assertEqual(self.out['polled'][1]['ring']['number'], '50%', 'unchanged: drawn at its value at once')

    def test_no_ring_on_an_analysed_or_new_match(self):
        for card in self.out['first'][3:]:
            self.assertIsNone(card['ring'])
            self.assertEqual(card['thumb'], 'hm-thumb')


@unittest.skipUnless(NODE, 'needs node to run the analytics views')
class TheAnalysisOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = node(BUSY, {'files': ANALYTICS_FILES, 'player': player_job({'B-07': .8, 'A-02': .8, 'A-03': .8}), 'shape': shape_job(.9)})

    def test_the_player_analytics_say_what_is_computed_for_whom(self):
        self.assertEqual(self.out['player'], {'hidden': False, 'text': 'Computing the heatmap', 'sub': 'B-07 \u00b7 the whole analysed range', 'owner': 'player'})
        self.assertTrue(self.out['playerDone']['hidden'], 'gone once the answer is drawn')

    def test_team_shape_keeps_it_until_its_snapshot_is_drawn(self):
        self.assertEqual(self.out['shape'], {'hidden': False, 'text': 'Computing team shape', 'sub': 'Team A \u00b7 the whole analysed range', 'owner': 'team'})
        self.assertFalse(self.out['shapeSnapshot']['hidden'], 'the report is in, the snapshot on its way')
        self.assertTrue(self.out['shapeDone']['hidden'])

    def test_a_view_put_aside_takes_its_overlay_with_it(self):
        self.assertEqual((self.out['trail']['hidden'], self.out['trail']['text']), (False, 'Computing the movement trail'))
        self.assertTrue(self.out['paused']['hidden'], 'paused for team shape: its overlay goes')
        self.assertTrue(self.out['pausedDone']['hidden'], 'and its late answer does not bring it back')


class TheStyles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, 'index.html'), encoding='utf-8') as handle:
            cls.page = handle.read()
        cls.css = cls.page[cls.page.index('/* ---------- Loading and progress'):cls.page.index('/* ---------- Home: the matches')]

    def test_one_look_for_every_bar(self):
        self.assertIn('progress{-webkit-appearance:none;appearance:none;width:100%;height:6px;', self.page)
        for rule in ('progress::-webkit-progress-value{', 'progress::-moz-progress-bar{', 'progress:indeterminate{', '@keyframes pq-sheen{',
                     '.pq-pitch{', '.pq-busy{', '.km-build[data-state=building]', '.km-steps li.now{', '.cr-building{', '.hm-ring{', '.hm-ring .val{',
                     '.cr-empty p.cr-loading::before{'):
            self.assertIn(rule, self.css, rule)
        self.assertNotIn('.hm-bar', self.page, 'the home card bar gave way to the ring')

    def test_the_overlay_markup_and_its_wiring(self):
        self.assertIn('<div class="pq-busy" id="anBusy" hidden><div class="pq-busy-card" role="status" aria-live="polite">', self.page)
        self.assertEqual(self.page.count("busy:{box:$('anBusy'),text:$('anBusyText'),sub:$('anBusySub')}"), 2, 'team shape and the player analytics')

    def test_motion_can_be_turned_off_and_the_styles_are_ascii(self):
        reduced = self.css[self.css.index('@media(prefers-reduced-motion:reduce)'):]
        for sel in ('progress::-webkit-progress-value', '.pq-pitch b', '.pq-busy', '.km-art-doc i', '.hm-ring .orbit', '.hm-ring .val', '.cr-empty p.cr-loading::before'):
            self.assertIn(sel, reduced, sel)
        self.assertEqual([c for c in self.css if ord(c) > 127], [])


if __name__ == '__main__':
    unittest.main()
