"""The Analytics panels' registration note: analytics.js and teamshape.js run in node (skipped without node) on the
reports soccer/analytics.py and soccer/team_shape.py make from synthetic results.

Since the analytics count MEDIUM registrations (analytics.MIN_PITCH_CONFIDENCE = pitch_model.MEDIUM), each report says
how much of the selection's observed time rests on a HIGH and on a MEDIUM registration (`quality`; the player report
also `averagesQuality` for the players the average tab draws). When MEDIUM holds more than half of it the panel's
status line, where the low-coverage note is, says the pitch registration places those positions with only medium
confidence and they are less certain; on a HIGH registration it says nothing of the kind. The pages run with the real tactical.js board in
a vm context whose canvases accept every call and whose elements are plain objects.

Run:  python -m unittest test_analytics_panels          (from this directory)
"""
import json
import os
import shutil
import subprocess
import unittest

import numpy as np

import scene  # noqa: F401  (adds the prototype directory to sys.path)
from soccer import analytics, team_shape as ts
import team_shape_synth as syn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {name: os.path.join(ROOT, name) for name in ('tactical.js', 'analytics.js', 'teamshape.js')}
NODE = shutil.which('node')
NOTE = 'the pitch registration places with only medium confidence'

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const drawn = [], placed = [];   // the texts the canvases were given (fillText), and where, in which font
let font = '';
const context = () => new Proxy({}, {
  get: (o, k) => k === 'measureText' ? (s) => ({width: String(s).length * 6})
    : k === 'createImageData' ? (w, h) => ({data: new Uint8ClampedArray(w * h * 4)})
    : k === 'fillText' ? (s, x, y) => { drawn.push(String(s)); placed.push([String(s), x, y, font]); } : () => {},
  set: (o, k, v) => { if (k === 'font') font = String(v); return true; },
});
function element(tag) {
  return {tagName: tag, children: [], style: {setProperty() {}}, dataset: {}, hidden: false, disabled: false, value: '', textContent: '',
          className: '', width: 0, height: 0, clientWidth: 960, offsetWidth: 960, classList: {toggle() {}, add() {}, remove() {}},
          append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; }, setAttribute() {}, addEventListener() {},
          getContext: () => context(), getBoundingClientRect: () => ({left: 0, top: 0, width: 960, height: 124})};
}
function select(value) {
  // A <select>: replacing its options keeps the value only when an option still has it, else the first option's.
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
const text = (n) => [n.textContent || '', ...(n.children || []).map(text)].filter(Boolean).join(' ');

async function player(job) {
  const tabs = ['heatmap', 'average', 'trail'].map((tab) => Object.assign(element('button'), {dataset: {tab}}));
  const controls = {tabs, team: select(job.team), player: select(job.player), range: select('full'), custom: element('div'),
                    t0: element('input'), t1: element('input'), scope: select(job.scope), scopeWrap: element('div')};
  const status = element('div'), notice = element('div'), asked = [], insights = element('div'), legend = element('div');
  // the answer the page asks for: with the trail (the trail tab's, trail=1) or without (a segment's server answers
  // every tab with the one it has: the camera's frame, which carries the trail)
  const answer = (url) => (job.trailReport && url.includes('trail=1') ? job.trailReport : job.report);
  // the page's canvas for the heatmap of each half (index.html #anHalves, hidden until there are halves to draw)
  const canvas = element('canvas'), halvesCanvas = job.halvesCanvas ? Object.assign(element('canvas'), {hidden: true}) : null;
  const view = sandbox.Analytics.create({canvas, halvesCanvas, notice, status, legend, insights, controls,
                                        api: async (url) => { asked.push(url); return answer(url); }, video: {currentTime: 0}, board: {colours}});
  view.load(job.result, job.info);
  await settle();
  const out = {asked, player: controls.player.value, panels: {}, legends: {}, drawn: {}, placed: {}, shown: {}};
  for (const tab of ['heatmap', 'average', 'trail']) {
    drawn.length = 0; placed.length = 0;
    view.setTab(tab); await settle();
    out[tab] = status.textContent; out.panels[tab] = text(insights); out.legends[tab] = text(legend); out.drawn[tab] = drawn.slice();
    out.placed[tab] = placed.slice();
    out.shown[tab] = {board: !canvas.hidden, halves: !!halvesCanvas && !halvesCanvas.hidden, height: halvesCanvas ? halvesCanvas.height : 0};
  }
  // the trail tab's dot at a few times: where on which map (its geometry's origin)
  out.dots = (job.dots || []).map((t) => { const m = view.markerAt(t); return m ? {x: m.x, y: m.y, ox: m.g.ox, oy: m.g.oy} : null; });
  return out;
}

async function shape(job) {
  const tabs = ['width', 'line', 'formation'].map((tsTab) => Object.assign(element('button'), {dataset: {tsTab}}));
  const controls = {tabs, team: select(job.team), mode: select('observed'), range: select('full'), custom: element('div'), t0: element('input'),
                    t1: element('input'), formationView: select(job.view || 'average'), modeWrap: element('div'), formationViewWrap: element('div')};
  const status = element('div'), notice = element('div'), asked = [], insights = element('div'), under = element('div'), timeline = element('div');
  const api = async (url) => {
    asked.push(url);
    if (url.startsWith('/api/team-shape/snapshot')) return job.snapshot;
    return new URLSearchParams(url.split('?')[1]).get('team') === job.team ? job.report : job.other;
  };
  const view = sandbox.TeamShape.create({canvas: element('canvas'), notice, status, legend: element('div'), insights, controls, api,
                                        post: async () => ({}), video: {currentTime: job.at}, board: {colours}, under,
                                        chart: element('canvas'), timeline, snap: element('input'), snapTime: element('span')});
  view.load(job.result, job.info);
  view.setActive(true);
  await settle();
  const out = {asked};
  // per tab the insight panel's rows apart from its closed 'Data quality' section (details), and that section
  const split = (n) => { const q = (n.children || []).find((c) => c.tagName === 'details');
                         return {main: (n.children || []).filter((c) => c !== q).map(text).filter(Boolean).join(' '), quality: q ? text(q) : null, open: q ? !!q.open : null}; };
  out.insight = {};
  out.notices = {};
  for (const tab of ['width', 'line', 'formation']) {
    view.setTab(tab); await settle(); out[tab] = status.textContent; out.insight[tab] = split(insights); out.notices[tab] = notice.textContent;
  }
  out.formationPanel = text(insights); out.notice = notice.textContent; out.underHidden = under.hidden; out.timelineHidden = timeline.hidden;
  return out;
}

(async () => {
  const out = [];
  for (const job of input.jobs) out.push(await (job.kind === 'shape' ? shape : player)(job));
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def run(*jobs):
    done = subprocess.run([NODE, '-e', HARNESS], input=json.dumps({'files': FILES, 'jobs': list(jobs)}), capture_output=True, text=True,
                          encoding='utf-8', timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


FPS = 30.0


def player_result(confidences):
    """Four seconds of three players standing apart; their pitch confidence per id."""
    teams = {'B-07': 'B', 'A-02': 'A', 'A-03': 'A'}
    spots = {'B-07': (.3, .4), 'A-02': (.6, .6), 'A-03': (.7, .3)}
    frames = []
    for k in range(int(4*FPS)):
        t = round(k/FPS, 4)
        people = [{'time': t, 'track': n+1, 'box': [.5, .5, .02, .1], 'id': pid, 'display': pid, 'team': team, 'role': 'PLAYER', 'state': 'confirmed',
                   'identityConfidence': .9, 'pitch': list(spots[pid]), 'pitchConfidence': confidences[pid], 'pitchSigma': [.5, .5]}
                  for n, (pid, team) in enumerate(teams.items())]
        frames.append({'time': t, 'frame': k, 'calibrated': True, 'people': people})
    return {'version': 3, 'video': {'width': 1920, 'height': 1080, 'fps': FPS}, 'frames': frames,
            'match': {'players': [{'id': pid, 'display': pid, 'team': team} for pid, team in teams.items()], 'goalkeepers': []},
            'tactical': {'pitchSize': {'length': 105.0, 'width': 68.0}, 'goalEnds': {'left': 'A', 'right': 'B'}}}


def player_job(confidences, scope='both'):
    result = player_result(confidences)
    s = analytics.Samples(result)
    a, b = analytics.clamp_range(s)
    report = json.loads(json.dumps(analytics.report(s, 'B-07', a, b, scope)))
    return {'kind': 'player', 'team': 'B', 'player': 'B-07', 'scope': scope, 'result': result, 'info': {'video': result['video']}, 'report': report}


def shape_job(confidence):
    times, teams, ends = syn.match('4-4-2', '4-3-3', seconds=40, fps=5.0, seed=31)
    result = syn.make_result(times, teams, ends, pitch_confidence=confidence)
    shape = ts.TeamShape(result)
    dump = lambda v: json.loads(json.dumps(v))
    return {'kind': 'shape', 'team': 'A', 'at': 20.0, 'result': result, 'info': {'video': result['video']},
            'report': dump(shape.report('A')), 'other': dump(shape.report('B')), 'snapshot': dump(shape.snapshot('A', 20.0))}


def stoppage_job():
    """A snapshot with nobody placed, 20-30 s (a full match's stoppage: open play only is measured; audit UIX-14)."""
    times, teams, ends = syn.match('4-4-2', '4-3-3', seconds=40, fps=5.0, seed=31)
    result = syn.make_result(times, teams, ends)
    for f in result['frames']:
        if 20.0 <= f['time'] < 30.0:
            f['people'] = []
    shape = ts.TeamShape(result)
    dump = lambda v: json.loads(json.dumps(v))
    return {'kind': 'shape', 'team': 'A', 'at': 25.0, 'result': result, 'info': {'video': result['video']},
            'report': dump(shape.report('A')), 'other': dump(shape.report('B')), 'snapshot': dump(shape.snapshot('A', 25.0))}


def sparse_job():
    """Team A mostly half in view: all ten placed for 2 s of 40, four of them otherwise (an average from seconds of data;
    audit ANA-09)."""
    times, teams, ends = syn.match('4-4-2', '4-3-3', seconds=40, fps=5.0, seed=32)
    visible = {'A': np.zeros((len(times), 10), bool)}
    visible['A'][:, :4] = True
    visible['A'][(times >= 10.0) & (times < 12.0)] = True
    result = syn.make_result(times, teams, ends, visible=visible)
    shape = ts.TeamShape(result)
    dump = lambda v: json.loads(json.dumps(v))
    return {'kind': 'shape', 'team': 'A', 'at': 11.0, 'result': result, 'info': {'video': result['video']},
            'report': dump(shape.report('A')), 'other': dump(shape.report('B')), 'snapshot': dump(shape.snapshot('A', 11.0))}


def phase_job(view):
    """The formation tab's Show menu on a formation by phase: team A defends in a 4-4-2 and attacks in a 4-3-3
    (tests/test_team_shape_phases.py's match, its possession timeline)."""
    import test_team_shape_phases as tp
    import numpy as np
    times = np.arange(0, tp.SECONDS, 1/tp.FPS)
    teams = {'A': (tp.switching(times, '4-4-2', tp.ATTACK_433, tp.SWITCH, 'left', 5), syn.goalkeeper_track(times, 'left', 5)),
             'B': (syn.team_track(times, '4-2-3-1', 'right', 6), syn.goalkeeper_track(times, 'right', 6))}
    result = syn.make_result(times, teams, {'left': 'A', 'right': 'B'})
    shape = ts.TeamShape(result, possession=tp.b_then_a())
    dump = lambda v: json.loads(json.dumps(v))
    return {'kind': 'shape', 'team': 'A', 'at': 100.0, 'view': view, 'result': result, 'info': {'video': result['video']},
            'report': dump(shape.report('A')), 'other': dump(shape.report('B')), 'snapshot': dump(shape.snapshot('A', 100.0))}


def halves_job(one_half=False):
    """A full match's player over both halves (soccer/analytics.report with the match's halves): deep on the left in the
    first half, higher on the right in the second, in the attacking frame; the trail tab's answer carries a trail per
    half, and the dot is asked for at 5 s and 40 s. one_half: a range within the second half (one map per tab)."""
    import test_analytics as ta
    frames = ta.regular('B-07', 0, 30, (.2, .15)) + ta.regular('B-07', 30, 60, (.5, .85))
    result = ta.result(frames, players=[ta.entry('B-07')])
    dump = lambda v: json.loads(json.dumps(v))
    attack = ta.attacking(analytics.Samples(result))
    t0, t1 = (35, 55) if one_half else (0, 60)
    return {'kind': 'player', 'team': 'B', 'player': 'B-07', 'scope': 'selected', 'result': result, 'info': {'video': result['video']},
            'halvesCanvas': True, 'report': dump(analytics.report(attack, 'B-07', t0, t1, parts=ta.HALVES)),
            'trailReport': dump(analytics.report(attack, 'B-07', t0, t1, parts=ta.HALVES, trails=True)), 'dots': [5, 40]}


def averages_halves_job(scope='both', old=False):
    """A full match's two players over both halves (soccer/analytics.report with the match's halves): B-07 deep on the
    left in the first half and high on the right in the second, A-02 high on the right in the first half only. old: an
    answer whose halves carry no averages (from before the average tab drew them): the average tab draws one map."""
    import test_analytics as ta
    frames = []
    for k in range(int(60*ta.FPS)):
        t = k/ta.FPS
        people = [ta.person('B-07', t, .2, .15) if t < 30 else ta.person('B-07', t, .6, .85)]
        if t < 30:
            people.append(ta.person('A-02', t, .7, .8, team='A', track=2))
        frames.append((t, people))
    result = ta.result(frames, players=[ta.entry('B-07'), ta.entry('A-02', 'A')])
    dump = lambda v: json.loads(json.dumps(v))
    report = dump(analytics.report(ta.attacking(analytics.Samples(result)), 'B-07', 0, 60, scope, parts=ta.HALVES))
    if old:
        for h in report['halves']:
            h.pop('averages')
            h.pop('averagesQuality')
    return {'kind': 'player', 'team': 'B', 'player': 'B-07', 'scope': scope, 'result': result, 'info': {'video': result['video']},
            'halvesCanvas': True, 'report': report}


def crowd_job():
    """Eight team A players whose average positions lie within a metre of one another in both halves (the average tab
    over team A, A-05 chosen): their labels cannot all fit around the markers."""
    import test_analytics as ta
    ids = [f'A-{k:02d}' for k in range(1, 9)]
    frames = []
    for k in range(300):
        t = k*.2
        frames.append((t, [ta.person(pid, t, .5+.004*n, .5+.006*(n % 3), team='A', track=n+1) for n, pid in enumerate(ids)]))
    result = ta.result(frames, players=[ta.entry(pid, 'A') for pid in ids])
    dump = lambda v: json.loads(json.dumps(v))
    return {'kind': 'player', 'team': 'A', 'player': 'A-05', 'scope': 'A', 'result': result, 'info': {'video': result['video']},
            'halvesCanvas': True, 'report': dump(analytics.report(ta.attacking(analytics.Samples(result)), 'A-05', 0, 60, 'A', parts=ta.HALVES))}


def label_boxes(placed, prefix):
    """The boxes of the drawn labels starting with `prefix` (analytics.js drawMarkers: centred on x, baseline y; the
    harness measures 6 pixels a character)."""
    import re
    out = []
    for text, x, y, font in placed:
        if text.startswith(prefix):
            size, w = float(re.search(r'([\d.]+)px', font).group(1)), 6*len(text)
            out.append((text, (x-w/2-1, y-.8*size, x+w/2+1, y+.2*size)))
    return out


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class HeatmapByHalf(unittest.TestCase):
    """The heatmap colours where the player spent 80% of his time, and over both halves of a full match draws two maps."""

    @classmethod
    def setUpClass(cls):
        cls.match, cls.segment = run(halves_job(), player_job({'B-07': .8, 'A-02': .8, 'A-03': .8}, scope='selected'))

    def test_every_tab_asks_for_the_attacking_frame_only_the_trail_tab_for_the_trail(self):
        asked = self.match['asked']
        self.assertTrue(all('orient=attack' in u for u in asked), asked)
        self.assertEqual(len(asked), 2, "the average tab takes the heatmap's answer")
        self.assertNotIn('trail=1', asked[0], 'a whole match\'s trail is megabytes: the heatmap does not ask for it')
        self.assertIn('trail=1', asked[1])
        self.assertEqual(len(self.segment['asked']), 1, "a segment's answer (the camera's frame) carries the trail: it serves every tab")

    def test_two_maps_on_their_own_canvas_on_every_tab(self):
        shown = self.match['shown']
        for tab in ('heatmap', 'average', 'trail'):
            self.assertEqual((shown[tab]['board'], shown[tab]['halves']), (False, True), tab)
            self.assertGreater(shown[tab]['height'], 0)

    def test_two_maps_with_their_titles_thirds_and_direction(self):
        drawn = self.match['drawn']['heatmap']
        for text in ('First half', 'Second half', 'attacking', 'Team B goal', 'Team A goal', 'Own third 100%', 'Middle third 100%'):
            self.assertIn(text, drawn)
        self.assertTrue(any(t.startswith('00:00\u201300:30 \u00b7 seen 30.0 s') for t in drawn), drawn)
        legend = self.match['legends']['heatmap']
        self.assertIn('Coloured: where the player spent 80% of the observed time', legend)
        self.assertIn('Both halves are drawn with Team B attacking to the right', legend)

    def test_the_insights_per_half(self):
        panel = self.match['panels']['heatmap']
        self.assertIn('First half seen 30.0 s \u00b7 100%', panel)
        self.assertIn('Most time, first half own third 100% \u00b7 left side 100%', panel)
        self.assertIn('Most time, second half middle third 100% \u00b7 right side 100%', panel)
        self.assertIn('Average position after halftime 32 m higher up the pitch \u00b7 from the left side to the right', panel)
        self.assertIn("Coloured area 80% of each half's time", panel)

    def test_the_averages_say_their_frame_and_a_segment_draws_one_map(self):
        self.assertIn('Both halves are laid out with Team B attacking to the right', self.match['legends']['average'])
        drawn = self.segment['drawn']['heatmap']
        self.assertNotIn('First half', drawn)
        self.assertNotIn('attacking', drawn, "the camera's frame: no direction drawn")
        self.assertIn('Coloured: where the player spent 80% of the observed time', self.segment['legends']['heatmap'])
        self.assertIn('Coloured area 80% of the time', self.segment['panels']['heatmap'])


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class TrailByHalf(unittest.TestCase):
    """Over both halves of a full match the trail tab draws two maps too: each half's observed path, laid out as the
    other tabs, with the dot that follows the video on the map of its half."""

    @classmethod
    def setUpClass(cls):
        cls.match, cls.one = run(halves_job(), halves_job(one_half=True))

    def test_each_halfs_path_on_its_map(self):
        drawn = self.match['drawn']['trail']
        for text in ('First half', 'Second half', 'attacking', 'Team B goal', 'Team A goal', 'START 00:00', 'START 00:30'):
            self.assertIn(text, drawn)
        self.assertTrue(any(t.startswith('00:00\u201300:30 \u00b7 seen 30.0 s') for t in drawn), drawn)
        self.assertEqual(sum(t.startswith('START') for t in drawn), 2, 'a start and an end on each map')
        self.assertEqual(sum(t.startswith('END') for t in drawn), 2)

    def test_the_legend_and_insights_per_half(self):
        legend = self.match['legends']['trail']
        self.assertIn("B-07's observed path in each half", legend)
        self.assertIn('Both halves are laid out with Team B attacking to the right (where it attacked left, the path is turned round)', legend)
        self.assertIn('the white dot follows the video on the map of its half', legend)
        panel = self.match['panels']['trail']
        self.assertIn('First half seen 30.0 s \u00b7 100%', panel)
        self.assertRegex(panel, 'Distance observed [0-9][0-9,]* m first half \u00b7 [0-9][0-9,]* m second half')
        self.assertRegex(panel, r'Gaps \(not drawn\) [0-9]+ first half \u00b7 [0-9]+ second half')

    def test_the_dot_follows_the_video_on_the_map_of_its_half(self):
        first, second = self.match['dots']
        self.assertEqual((round(first['x'], 2), round(first['y'], 2)), (.2, .15))
        self.assertEqual((round(second['x'], 2), round(second['y'], 2)), (.5, .85))
        self.assertLess(first['ox'], second['ox'], 'the second half on the map to the right')

    def test_a_range_within_one_half_is_one_map_laid_out_as_the_other_tabs(self):
        shown = self.one['shown']['trail']
        self.assertEqual((shown['board'], shown['halves']), (True, False))
        self.assertIn('attacking', self.one['drawn']['trail'])
        self.assertIn('Laid out with Team B attacking to the right (where it attacked left, the path is turned round)', self.one['legends']['trail'])
        self.assertIn('Distance observed', self.one['panels']['trail'])


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class AveragesByHalf(unittest.TestCase):
    """Over both halves of a full match the average tab draws two maps too: each half's average positions."""

    @classmethod
    def setUpClass(cls):
        cls.both, cls.alone, cls.old, cls.crowd = run(averages_halves_job('both'), halves_job(), averages_halves_job('both', old=True),
                                                      crowd_job())

    def test_crowded_labels_never_cover_one_another(self):
        boxes = label_boxes(self.crowd['placed']['average'], 'A-')
        names = [text for text, _ in boxes]
        self.assertEqual(names.count('A-05'), 2, 'the chosen player is labelled on both maps')
        self.assertLess(len(boxes), 16, 'eight labels a map cannot all fit around a metre-wide crowd')
        self.assertGreater(len(boxes), 2)
        for k, (a, p) in enumerate(boxes):
            for b, q in boxes[k+1:]:
                self.assertFalse(p[0] < q[2] and p[2] > q[0] and p[1] < q[3] and p[3] > q[1], (a, p, b, q))
        self.assertIn('00:00\u201300:30 \u00b7 8 players', self.crowd['drawn']['average'], 'every marker is still drawn and counted')

    def test_each_halfs_averages_on_its_map(self):
        drawn = self.both['drawn']['average']
        for text in ('First half', 'Second half', 'Team A attacking', 'Team A goal', 'Team B goal', 'B-07', 'A-02',
                     '00:00\u201300:30 \u00b7 2 players', '00:30\u201301:00 \u00b7 1 player'):
            self.assertIn(text, drawn)
        self.assertEqual(drawn.count('A-02'), 1, 'taken off at halftime: on the first map only')
        self.assertEqual(drawn.count('B-07'), 2)
        self.assertFalse(any(t.startswith(('Own third', 'Middle third')) for t in drawn), "the heatmap's strips are not drawn")
        shown = self.both['shown']['average']
        self.assertEqual((shown['board'], shown['halves']), (False, True))

    def test_the_legend_says_how_both_teams_are_laid_out(self):
        legend = self.both['legends']['average']
        self.assertIn('Both halves are laid out with Team A attacking to the right and Team B to the left', legend)
        self.assertIn("Each marker is a player's average position in that half", legend)

    def test_the_insights_per_half(self):
        panel = self.both['panels']['average']
        self.assertIn('Average, first half 21 m from own goal \u00b7 24 m left of centre', panel)
        self.assertIn('Average, second half 63 m from own goal \u00b7 24 m right of centre', panel)
        self.assertIn('Average position after halftime 42 m higher up the pitch \u00b7 from the left side to the right', panel)
        self.assertIn('Players shown 2 first half \u00b7 1 second half', panel)
        self.assertIn('First half seen 30.0 s \u00b7 100%', panel)
        self.assertIn('Average position 42 m from own goal', panel, 'the whole range, in words')

    def test_the_player_alone_says_how_long_he_was_seen(self):
        drawn = self.alone['drawn']['average']
        self.assertTrue(any(t.startswith('00:00\u201300:30 \u00b7 seen 30.0 s') for t in drawn), drawn)
        self.assertIn('Team B attacking', drawn)
        self.assertIn('Both halves are laid out with Team B attacking to the right', self.alone['legends']['average'])

    def test_an_answer_without_the_halves_averages_draws_one_map(self):
        shown = self.old['shown']
        self.assertEqual((shown['average']['board'], shown['average']['halves']), (True, False))
        self.assertEqual((shown['heatmap']['board'], shown['heatmap']['halves']), (False, True), 'the heatmap still by half')
        self.assertNotIn('First half', self.old['drawn']['average'])


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class FormationByPhase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.defence, cls.attack, cls.over_time = run(phase_job('defence'), phase_job('attack'), phase_job('average'))

    def test_without_the_ball(self):
        out = self.defence
        self.assertIn('without the ball', out['formationPanel'])
        self.assertIn('4-4-2', out['formationPanel'])
        self.assertIn('With the ball (attacking) 4-3-3', out['formationPanel'], 'the other phase beside it')
        self.assertIn('When the team wins the ball', out['formationPanel'])
        self.assertIn('LM \u2192 LW', out['formationPanel'])
        self.assertIn('Team B 4-2-3-1', out['formationPanel'], 'the opponent too')
        self.assertIn('How it is found', out['formation'])
        self.assertTrue(out['underHidden'], 'the snapshot slider and history serve "Over time" only')
        self.assertTrue(out['timelineHidden'])

    def test_with_the_ball(self):
        out = self.attack
        self.assertIn('with the ball', out['formationPanel'])
        self.assertIn('4-3-3', out['formationPanel'])
        self.assertIn('Without the ball (defending) 4-4-2', out['formationPanel'])

    def test_over_time_is_as_before(self):
        out = self.over_time
        self.assertFalse(out['underHidden'])
        self.assertFalse(out['timelineHidden'])
        self.assertIn('Over time', out['formation'])


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class RegistrationNote(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.medium_player, cls.high_player, cls.medium_shape, cls.high_shape, cls.all_medium = run(
            player_job({'B-07': .4, 'A-02': .8, 'A-03': .8}), player_job({'B-07': .8, 'A-02': .8, 'A-03': .8}), shape_job(.4), shape_job(.9),
            player_job({'B-07': .4, 'A-02': .4, 'A-03': .4}))

    def test_player_panel_says_a_medium_registration_is_less_certain(self):
        out = self.medium_player
        self.assertEqual(out['player'], 'B-07')
        self.assertTrue(any(url.startswith('/api/analytics?') for url in out['asked']), out['asked'])
        for tab in ('heatmap', 'trail'):
            self.assertIn(NOTE, out[tab], tab)
            self.assertIn('100%', out[tab], 'the measured share is said')
            self.assertIn('less certain', out[tab])

    def test_average_tab_speaks_for_the_players_it_draws(self):
        # The average tab draws all three players: two of them on a HIGH registration, so MEDIUM is a third of the time.
        self.assertNotIn(NOTE, self.medium_player['average'])
        # All three on a MEDIUM registration: the average tab says so, for the players it draws.
        self.assertIn(NOTE, self.all_medium['average'])
        self.assertIn("Of the drawn players' observed time, 100%", self.all_medium['average'])

    def test_no_note_on_a_high_registration(self):
        for tab in ('heatmap', 'average', 'trail'):
            self.assertNotIn(NOTE, self.high_player[tab], tab)

    def test_team_shape_panel_says_a_medium_registration_is_less_certain(self):
        for tab in ('width', 'line', 'formation'):
            self.assertIn(NOTE, self.medium_shape[tab], tab)
            self.assertIn('100%', self.medium_shape[tab])
            self.assertNotIn(NOTE, self.high_shape[tab], tab)
        self.assertTrue(any(url.startswith('/api/team-shape/snapshot?') for url in self.medium_shape['asked']))


class AverageNeedsData(unittest.TestCase):
    def test_no_average_from_seconds_of_data(self):
        sparse, full = run(sparse_job(), shape_job(.9))
        main = sparse['insight']['width']['main']
        self.assertIn('Average width \u2013', main)
        self.assertIn('Average depth \u2013', main)
        self.assertIn('Not enough of the team was in view for an average width or depth', sparse['width'])
        self.assertNotIn('Average width \u2013', full['insight']['width']['main'], 'a well observed team keeps its average')
        self.assertNotIn('Not enough of the team was in view', full['width'])


class StoppageSnapshot(unittest.TestCase):
    def test_no_open_play_is_said_not_zero_observed(self):
        out, = run(stoppage_job())
        for tab in ('width', 'line'):
            text = out['notices'][tab]
            self.assertTrue(text.startswith('No open play measured at 00:25.0 (a stoppage, or the camera away from the pitch)'), text)
            self.assertIn('the next measured moment is 00:30.0', text)
            self.assertNotIn('0 of', text)


class DataQuality(unittest.TestCase):
    """The registration and identity shares and the reliable / measured time sit under a closed 'Data quality' section
    at the end of the team-shape insights, not among the coach's rows (audit UIX-13)."""

    @classmethod
    def setUpClass(cls):
        cls.out, = run(shape_job(.9))

    def test_the_technical_rows_are_under_data_quality(self):
        width, line = self.out['insight']['width'], self.out['insight']['line']
        self.assertIn('Average width', width['main'])
        for tab, row in (('width', 'Reliable time'), ('line', 'Measured time')):
            panel = self.out['insight'][tab]
            self.assertIsNotNone(panel['quality'], tab)
            self.assertTrue(panel['quality'].startswith('Data quality'), panel['quality'])
            self.assertIn(row, panel['quality'])
            self.assertNotIn(row, panel['main'])
            self.assertNotIn('Snapshot confidence', panel['main'])
            self.assertFalse(panel['open'], 'closed by default')
        self.assertIn('Defends', line['main'])


if __name__ == '__main__':
    unittest.main()
