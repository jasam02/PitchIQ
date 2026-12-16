"""Attacking in the review page's Analytics tab: attacking.js run in node (skipped without node) with a small DOM on a
made-up analysis (two halves; goals, a likely shot, possible shots, a goal whose strike was not seen; corners; entries),
and the page's wiring of the fourth category in index.html, match.js and server.py.

What is checked:
- the summary per team: goals, the counted shots (a goal always, a likely shot unless marked not a shot, a possible one
  only when marked a shot), the possible shots still to check, on target, from inside the box, corners and entries;
  the note on what was seen and on what is left to check;
- the range: Full match and the halves the analysis names; a half counts only its own items;
- the shot list: All / Counted / To check with their sizes, each shot's status, Shot / Not a shot on every shot but a
  goal; a check posts {match, key, verdict} and the counts follow the answer's checks; pressing the pressed button
  takes the check back (verdict null); a failed check says so and changes nothing;
- the shot map: the counted shots with a place only, and the note naming those it cannot place;
- the clips: Watch hands the page's moment player the item's window and chip (a possible shot asks to be checked),
  and Previous / Next step through the list it was opened from; corners open theirs;
- version 2 (soccer/events): the summary's outcomes, PitchIQ estimated xG, key passes and assists (with their counted
  shots only) and offsides (confirmed, + possible); the key-pass, most-important-pass and offside cards per team and
  their clips (an assist that is also the top pass keeps its own Watch button to come back to); a version-1 analysis
  shows none of them;
- the states: nothing asked before the category is shown; a Segment run is told it needs a full match; missing offers
  "Work out attacking play" (posts {match}), building shows the progress and asks again until ready; an error is one
  line with Try again;
- index.html (the tab, its toolbar, the dashboard, the script, the fenced creation, the loads, the moment player's
  Previous / Next handed to the list), match.js (scoped route, the panel loaded and left with the others) and
  server.py (/attacking.js).

Run:  python -m unittest test_attacking_panel          (from this directory)
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NODE = shutil.which('node')
JS = os.path.join(ROOT, 'attacking.js')
PAGE = os.path.join(ROOT, 'index.html')
MATCH_JS = os.path.join(ROOT, 'match.js')
SERVER = os.path.join(ROOT, 'server.py')
DOT, NDASH = chr(0xb7), chr(0x2013)
TEAMS = {'A': {'label': 'Reds'}, 'B': {'label': 'Blues'}}


def shot(t, team, tier, outcome, place=True, in_box=False, **kw):
    s = {'t': t, 'team': team, 'goal': 'R' if team == 'A' else 'L', 'x': 90.0, 'y': 30.0, 'depth': 88.0 if place else None,
         'lateral': 4.0 if place else None, 'dist': 17.0 if place else None, 'inBox': in_box if place else None, 'speed': 20.0,
         'tier': tier, 'outcome': outcome, 'setPiece': None, 'shooter': None, 'evidence': 'Seen evidence.',
         'window': {'t0': t-6.0, 't1': t+4.0, 'key': t}}
    s.update(kw)
    return s


ANALYSIS = {
    'version': '1', 'pitch': {'length': 105.0, 'width': 68.0},
    'halves': [{'name': 'first half', 't0': 0.0, 't1': 2700.0}, {'name': 'second half', 't0': 2800.0, 't1': 5500.0}],
    'shots': [
        shot(100.0, 'A', 'goal', 'goal', in_box=True, goalTime=100.6, shooter={'id': 'p9', 'label': 'Player 9'}),
        shot(500.0, 'A', 'likely', 'saved'),
        shot(800.0, 'B', 'possible', 'unclear', in_box=True),
        shot(3000.0, 'B', 'possible', 'off_target'),
        shot(3500.0, 'A', 'goal', 'goal', place=False, goalTime=3501.0, evidence='The match state has a goal here; the strike was not seen.'),
    ],
    'corners': [{'t': 1200.0, 'team': 'A', 'side': 'left', 'outcome': 'cleared', 'evidence': 'The other team had the ball next.',
                 'src': ['ball', 'layout'], 'window': {'t0': 1195.0, 't1': 1210.0, 'key': 1200.0}},
                {'t': 4000.0, 'team': 'B', 'side': 'right', 'outcome': 'goal', 'evidence': 'The match state has a goal from it.',
                 'src': ['ball', 'layout', 'state'], 'window': {'t0': 3995.0, 't1': 4010.0, 'key': 4000.0}}],
    'entries': [{'t': 50.0, 'team': 'A', 'zone': 'third', 'channel': 'left', 'kept': True},
                {'t': 60.0, 'team': 'A', 'zone': 'box', 'channel': 'centre', 'kept': False},
                {'t': 3100.0, 'team': 'B', 'zone': 'third', 'channel': 'right', 'kept': False}],
    'coverage': {'tracked': .66, 'liveSeconds': 3000.0}, 'notes': ['A note from the server.']}
READY = {'state': 'ready', 'analysis': ANALYSIS, 'teams': TEAMS, 'checks': {}}
MDASH = chr(0x2014)
# version 2 (soccer/events): the same match with xG on two of the counted shots, an assist and a key pass for Reds, a key
# pass for Blues' possible shot (not counted, so not listed), the most important passes, and two offsides
ANALYSIS2 = json.loads(json.dumps(ANALYSIS))
ANALYSIS2['version'] = '2'
ANALYSIS2['shots'][0].update(xg=0.31, service={'kind': 'assist', 'passType': 'through_ball'})
ANALYSIS2['shots'][1].update(xg=0.08)
ANALYSIS2['keyPasses'] = [
    {'t': 97.0, 'team': 'A', 'shotT': 100.0, 'roles': ['assist'], 'passType': 'through_ball', 'shotOutcome': 'goal', 'xg': 0.31,
     'players': {'passer': {'label': 'A-07'}, 'receiver': {'label': 'Player 9'}}},
    {'t': 498.5, 'team': 'A', 'shotT': 500.0, 'roles': ['key_pass'], 'passType': 'cross', 'shotOutcome': 'saved', 'xg': 0.08,
     'players': {'passer': {'label': 'A-02'}}},
    {'t': 798.0, 'team': 'B', 'shotT': 800.0, 'roles': ['key_pass'], 'passType': 'pass', 'shotOutcome': 'unclear', 'players': {}}]
ANALYSIS2['importantPasses'] = {'A': [{'t': 97.0, 'team': 'A', 'rank': 1, 'passType': 'through_ball',
                                       'why': 'Led to a goal; took 6 opponents out of the game.',
                                       'players': {'passer': {'label': 'A-07'}, 'receiver': {'label': 'Player 9'}}}], 'B': []}
ANALYSIS2['offsides'] = [
    {'t': 1500.0, 'team': 'B', 'status': 'confirmed', 'margin': 2.8, 'players': {'offside': {'label': 'B-54'}}, 'confirm': {'t': 1510.0}},
    {'t': 3300.0, 'team': 'A', 'status': 'possible', 'margin': 2.3, 'players': {}}]
READY2 = dict(READY, analysis=ANALYSIS2)
RESULT = {'matchLevel': {'matchId': 'm1'}}

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const copy = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));
const settle = async (n = 40) => { for (let k = 0; k < n; k++) await new Promise((r) => setImmediate(r)); };
function recorder(log) {
  const s = {fillStyle: '#000000', strokeStyle: '#000000', globalAlpha: 1, lineWidth: 1};
  return new Proxy(s, {get: (o, k) => k in o ? o[k] : (...a) => { log.push([k, ...a.map((x) => typeof x === 'number' ? Math.round(x * 100) / 100 : x)]); },
                       set: (o, k, v) => { o[k] = v; return true; }});
}
class Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this.parentElement = null; this.attrs = {}; this.dataset = {}; this.style = {};
    this.listeners = {}; this.hidden = false; this.disabled = false; this.value = ''; this.own = ''; this.cls = ''; this.title = ''; this.type = '';
    this.clientWidth = 0; this.rect = null; this.log = null; this.width = 0; this.height = 0; this.max = 1;
  }
  get className() { return this.cls; }
  set className(v) { this.cls = String(v); }
  get textContent() { return this.own + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.own = String(v); for (const c of this.children) c.parentElement = null; this.children = []; }
  append(...cs) { for (const c of cs) { if (c.parentElement && c.parentElement.removeChild) c.parentElement.removeChild(c); c.parentElement = this; this.children.push(c); } }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentElement = null; }
  replaceChildren(...cs) { this.own = ''; for (const c of this.children) c.parentElement = null; this.children = []; this.append(...cs); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  fire(t, extra) { const e = Object.assign({type: t, target: this, preventDefault() {}, stopPropagation() {}}, extra || {}); for (const f of (this.listeners[t] || []).slice()) f(e); }
  click() { if (!this.disabled) this.fire('click'); }
  getContext() { return recorder(this.log = this.log || []); }
  getBoundingClientRect() { return this.rect || {left: 0, top: 0, width: 0, height: 0}; }
  scrollIntoView(o) { this.scrolled = (this.scrolled || []).concat([o && o.block]); }
  focus() { this.focused = true; }
}
const all = (n, out = []) => { out.push(n); for (const c of n.children || []) all(c, out); return out; };
const find = (root, pred) => all(root).filter((n) => n instanceof Node && pred(n));
const kids = (n) => n.children.filter((c) => c instanceof Node);
let hold = false, held = [];
const sandbox = {document: {createElement: (t) => new Node(t), createTextNode: (t) => ({textContent: String(t), parentElement: null})}, console, devicePixelRatio: 1,
                 setTimeout: (f) => { if (hold) { held.push(f); return {held: held.length - 1}; } return setImmediate(f); },
                 clearTimeout: (h) => { if (h && h.held !== undefined) held[h.held] = null; else if (h) clearImmediate(h); }};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(input.js, 'utf8'), sandbox, {filename: input.js});

function setup(job) {
  const el = (tag) => new Node(tag || 'div');
  const s = {root: el('div'), range: el('select'), asked: [], posted: [], watched: [], answers: copy(job.answers || [input.ready]), posts: copy(job.posts || []),
             shown: 0, revealed: []};
  const next = (list) => {
    if (!list.length) throw Object.assign(new Error('NOT FOUND'), {status: 404});
    const a = list.length > 1 ? list.shift() : list[0];
    if (a && a.__error) throw new Error(a.__error);
    return copy(a);
  };
  const api = async (url) => { s.asked.push(url); return next(s.answers); };
  const post = async (url, body) => { s.posted.push({url, body: copy(body)}); return next(s.posts); };
  s.view = sandbox.AttackingStats.create({root: s.root, controls: {range: s.range}, api, post, match: () => job.match || null,
                                          board: {colours: {A: '#aa0000', B: '#0000bb'}}, colourInputs: [],
                                          watch: job.noWatch ? null : (ev) => { s.watched.push(ev); return true; },
                                          show: job.noShow ? null : () => { s.shown++; }});
  s.view.el.map.clientWidth = 600; s.view.el.map.rect = {left: 0, top: 0, width: 600, height: 400};
  return s;
}
function summary(s) {
  const v = s.view, E = v.el;
  const table = E.sumTable.children.length ? {head: kids(kids(E.sumTable)[0]).map((tr) => kids(tr).map((c) => c.textContent)),
                                             rows: kids(kids(E.sumTable)[1]).map((tr) => kids(tr).map((c) => c.textContent))} : null;
  return {
    state: {hidden: E.state.hidden, text: E.state.textContent, buttons: find(E.state, (n) => n.tagName === 'BUTTON').map((b) => ({at: b.dataset.at, text: b.textContent, disabled: b.disabled})),
            progress: find(E.state, (n) => n.tagName === 'PROGRESS').map((p) => p.value)},
    bodyHidden: E.body.hidden, table, note: E.sumNote.textContent, range: E.sumRange.textContent,
    options: kids(s.range).map((o) => [o.value, o.textContent]), rangeValue: s.range.value,
    listBar: {hidden: E.listBar.hidden, buttons: kids(E.listBar).map((b) => ({at: b.dataset.at, text: b.textContent, pressed: b.attrs['aria-pressed']}))},
    none: {hidden: E.shotNone.hidden, text: E.shotNone.textContent},
    rows: kids(E.shotList).map((r) => ({tier: r.dataset.tier, status: r.dataset.status, text: kids(r)[2].textContent,
                                         buttons: find(r, (n) => n.tagName === 'BUTTON').map((b) => ({at: b.dataset.at, text: b.textContent, pressed: b.attrs['aria-pressed'] || null, disabled: b.disabled}))})),
    checkNote: {hidden: E.checkNote.hidden, text: E.checkNote.textContent},
    mapNote: E.mapNote.textContent, marks: v.marks.length, mapLabel: E.map.attrs['aria-label'],
    corners: kids(E.cornerBody).map((b) => ({team: b.dataset.team, text: b.textContent, buttons: find(b, (n) => n.tagName === 'BUTTON').map((x) => x.textContent)})),
    entries: kids(E.entryBody).map((b) => ({team: b.dataset.team, text: b.textContent})),
    cards: Object.fromEntries([['passes', E.passCard], ['important', E.impCard], ['offsides', E.offCard]].map(([k, c]) => [k, {hidden: c.hidden,
      teams: find(c, (n) => n.cls === 'at-team').map((b) => ({team: b.dataset.team, title: kids(b)[0].textContent,
        items: find(b, (n) => n.cls === 'at-item').map((r) => ({when: kids(r)[0].textContent, what: kids(r)[1].textContent, why: kids(r)[1].title || null,
          watch: find(r, (n) => n.tagName === 'BUTTON').map((x) => ({at: x.dataset.at, label: x.attrs['aria-label'], disabled: x.disabled}))})),
        empty: find(b, (n) => n.cls === 'ps-left').map((q) => q.textContent)}))}])),
    how: E.howBody.textContent, checks: copy(v.checks), asked: s.asked.slice(), posted: copy(s.posted),
    watched: s.watched.map((w) => ({moment: w.moment, window: w.window, seek: w.seek, chip: w.chip, nav: typeof w.nav,
                                     back: w.back ? {label: w.back.label, title: w.back.title, go: typeof w.back.go} : null})),
    shown: s.shown, revealed: s.revealed.slice(),
    focused: find(s.root, (n) => n.focused).map((n) => ({at: n.dataset.at, label: n.attrs['aria-label'] || n.textContent, scrolled: n.scrolled || []})),
    focusedCard: find(s.root, (n) => n.focused).map((n) => { let q = n.parentElement; while (q && !/ps-card/.test(q.cls)) q = q.parentElement; return q ? q.cls : null; }),
    rootText: s.root.textContent};
}
async function act(s, step, job) {
  const v = s.view;
  if (step.do === 'filter') { s.range.value = step.value; s.range.fire('change'); }
  else if (step.do === 'list') find(v.el.listBar, (n) => n.dataset.at === 'list-' + step.mode)[0].click();
  else if (step.do === 'row') {
    const row = kids(v.el.shotList)[step.k];
    const b = find(row, (n) => n.tagName === 'BUTTON' && n.dataset.at === step.at)[0];
    if (!b) throw new Error('no ' + step.at + ' in row ' + step.k);
    b.click();
  } else if (step.do === 'button') find(s.root, (n) => n.tagName === 'BUTTON' && n.dataset.at === step.at)[step.k || 0].click();
  else if (step.do === 'nav') s.watched[s.watched.length - 1].nav(step.d);
  else if (step.do === 'back') { for (const n of find(s.root, (x) => x.focused)) n.focused = false; s.revealed.push(s.watched[s.watched.length - 1].back.go()); }
  else if (step.do === 'map') v.el.map.fire('click', {clientX: v.marks[step.k].x, clientY: v.marks[step.k].y});
  else if (step.do === 'active') v.setActive(step.value);
  else if (step.do === 'load') v.load(step.result === undefined ? job.result : step.result);
  else if (step.do === 'release') { hold = step.hold !== false; for (const f of held.splice(0)) if (f) f(); }
  else if (step.do === 'answers') s.answers = copy(step.answers);
  else if (step.do === 'posts') s.posts = copy(step.posts);
  else throw new Error('unknown step ' + step.do);
}
async function scenario(job) {
  hold = !!job.hold; held = [];
  const s = setup(job), out = {};
  s.view.load(job.result);
  await settle();
  out.inactive = summary(s);
  if (job.activate !== false) { s.view.setActive(true); await settle(); }
  out.first = summary(s);
  for (const step of job.steps || []) { await act(s, step, job); await settle(); if (step.name) out[step.name] = summary(s); }
  out.last = summary(s);
  hold = false; held = [];
  return out;
}
(async () => {
  const out = [];
  for (const job of input.jobs) out.push(await scenario(job));
  process.stdout.write(JSON.stringify(out));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def run(*jobs):
    payload = {'js': JS, 'ready': READY, 'jobs': [dict({'result': RESULT}, **j) for j in jobs]}
    done = subprocess.run([NODE, '-e', HARNESS], input=json.dumps(payload), capture_output=True, text=True, encoding='utf-8', timeout=300)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def node(script):
    # on stdin, not '-e': the page blocks some scripts embed outgrow a Windows command line (32767 characters)
    done = subprocess.run([NODE, '-'], input=script, capture_output=True, text=True, encoding='utf-8', timeout=120)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def rows_of(table):
    return {r[0]: r[1:] for r in table['rows']}


@unittest.skipUnless(NODE, 'needs node to run attacking.js')
class Dashboard(unittest.TestCase):
    def test_the_summary_counts_goals_likely_and_checked_shots(self):
        out = run({})[0]
        self.assertEqual(out['inactive']['asked'], [], 'nothing asked before the category is shown')
        f = out['first']
        self.assertEqual(f['asked'], ['/api/attacking'])
        self.assertFalse(f['bodyHidden'])
        self.assertEqual(f['table']['head'], [['', ' Reds', ' Blues']])
        self.assertEqual(rows_of(f['table']), {
            'Goals': ['2', '0'], 'Shots': ['3', '0'], 'Possible shots to check': ['0', '2'], 'On target': ['3', '0'],
            'Off target': ['0', '0'], 'Blocked': ['0', '0'], 'Shot accuracy': ['100%', NDASH],
            'From inside the box': ['1', '0'], 'Corners': ['1', '1'], 'Final-third entries': ['1', '1'], 'Penalty-area entries': ['1', '0']})
        self.assertEqual(f['note'], 'Counts are of what the camera and the tracker saw: the ball was tracked for 66% of in-play time, so the real numbers '
                                    'can be higher. 2 possible shots still to check: mark each one Shot or Not a shot in the list below and the counts follow.')
        self.assertEqual(f['range'], 'Full match')
        self.assertEqual(f['options'], [['full', 'Full match'], ['half:0', 'First half'], ['half:1', 'Second half']])
        self.assertIn('A note from the server.', f['how'])
        self.assertIn('about 3 in 10 possible shots were', f['how'])

    def test_a_half_counts_its_own_items(self):
        out = run({'steps': [{'do': 'filter', 'value': 'half:0', 'name': 'first'}, {'do': 'filter', 'value': 'half:1', 'name': 'second'}]})[0]
        first, second = out['first'], out['second']
        self.assertEqual(first['range'], f'First half {DOT} 00:00{NDASH}45:00')
        self.assertEqual(rows_of(first['table'])['Goals'], ['1', '0'])
        self.assertEqual(rows_of(first['table'])['Shots'], ['2', '0'])
        self.assertEqual(rows_of(first['table'])['Possible shots to check'], ['0', '1'])
        self.assertEqual(rows_of(first['table'])['Corners'], ['1', '0'])
        self.assertEqual(rows_of(second['table'])['Goals'], ['1', '0'])
        self.assertEqual(rows_of(second['table'])['Final-third entries'], ['0', '1'])
        self.assertEqual(len(second['rows']), 2)

    def test_the_list_its_statuses_and_filters(self):
        out = run({'steps': [{'do': 'list', 'mode': 'check', 'name': 'check'}, {'do': 'list', 'mode': 'counted', 'name': 'counted'}]})[0]
        f = out['first']
        self.assertEqual([b['text'] for b in f['listBar']['buttons']], ['All 5', 'Counted 3', 'To check 2'])
        self.assertEqual([b['pressed'] for b in f['listBar']['buttons']], ['true', 'false', 'false'])
        self.assertEqual([(r['tier'], r['status']) for r in f['rows']],
                         [('goal', 'goal'), ('likely', 'counted'), ('possible', 'check'), ('possible', 'check'), ('goal', 'goal')])
        self.assertEqual(f['rows'][0]['text'], f'Reds {DOT} Goal {DOT} inside the box, 17 m {DOT} Player 9Goal')
        self.assertEqual(f['rows'][2]['text'], f'Blues {DOT} Outcome not seen {DOT} inside the box, 17 mPossible shot: check the clip')
        self.assertEqual([[b['at'] for b in r['buttons']] for r in f['rows']],
                         [['watch-shot'], ['watch-shot', 'check-shot', 'check-not'], ['watch-shot', 'check-shot', 'check-not'],
                          ['watch-shot', 'check-shot', 'check-not'], ['watch-shot']], 'never a check on a goal')
        self.assertEqual([b['pressed'] for b in f['rows'][1]['buttons'][1:]], ['true', 'false'], 'a likely shot counts until marked not')
        self.assertEqual([b['pressed'] for b in f['rows'][2]['buttons'][1:]], ['false', 'false'])
        self.assertEqual([r['tier'] for r in out['check']['rows']], ['possible', 'possible'])
        self.assertEqual([r['tier'] for r in out['counted']['rows']], ['goal', 'likely', 'goal'])
        self.assertEqual(f['marks'], 2, 'the counted shots with a place')
        self.assertEqual(f['mapNote'], 'The map shows the counted shots (1 not on it: the strike was not seen). Possible shots join it when you mark them as shots.')
        self.assertEqual(f['mapLabel'], 'Shot map: Reds attacking right, Blues attacking left; 3 counted shots in the range')

    def test_a_check_posts_and_the_counts_follow(self):
        steps = [{'do': 'posts', 'posts': [{'checks': {'800.00|B': 'shot'}}]}, {'do': 'row', 'k': 2, 'at': 'check-shot', 'name': 'marked'},
                 {'do': 'posts', 'posts': [{'checks': {}}]}, {'do': 'row', 'k': 2, 'at': 'check-shot', 'name': 'unmarked'},
                 {'do': 'posts', 'posts': [{'checks': {'500.00|A': 'not'}}]}, {'do': 'row', 'k': 1, 'at': 'check-not', 'name': 'not'},
                 {'do': 'posts', 'posts': [{'__error': 'The server is down'}]}, {'do': 'row', 'k': 3, 'at': 'check-shot', 'name': 'failed'}]
        out = run({'steps': steps})[0]
        m = out['marked']
        self.assertEqual(m['posted'], [{'url': '/api/attacking/check', 'body': {'match': 'm1', 'key': '800.00|B', 'verdict': 'shot'}}])
        self.assertEqual(rows_of(m['table'])['Shots'], ['3', '1'])
        self.assertEqual(rows_of(m['table'])['Possible shots to check'], ['0', '1'])
        self.assertEqual(rows_of(m['table'])['On target'], ['3', '0'])
        self.assertEqual(rows_of(m['table'])['Shot accuracy'], ['100%', '0%'], 'the accuracy follows the check')
        self.assertEqual(rows_of(m['table'])['From inside the box'], ['1', '1'])
        self.assertEqual((m['rows'][2]['status'], m['rows'][2]['buttons'][1]['pressed']), ('counted', 'true'))
        self.assertTrue(m['rows'][2]['text'].endswith('Shot ' + DOT + ' checked'))
        self.assertEqual(m['marks'], 3)
        u = out['unmarked']
        self.assertEqual(u['posted'][-1]['body'], {'match': 'm1', 'key': '800.00|B', 'verdict': None}, 'pressing the pressed one takes it back')
        self.assertEqual(rows_of(u['table'])['Shots'], ['3', '0'])
        n = out['not']
        self.assertEqual(n['posted'][-1]['body'], {'match': 'm1', 'key': '500.00|A', 'verdict': 'not'})
        self.assertEqual(rows_of(n['table'])['Shots'], ['2', '0'])
        self.assertEqual(n['rows'][1]['status'], 'not')
        self.assertTrue(n['rows'][1]['text'].endswith('Marked not a shot'))
        fl = out['failed']
        self.assertEqual(fl['checks'], {'500.00|A': 'not'}, 'a failed check changes nothing')
        self.assertFalse(fl['checkNote']['hidden'])
        self.assertEqual(fl['checkNote']['text'], 'The check of the strike at 50:00 was not saved. The server is down.')

    def test_watch_hands_the_clip_and_steps_through_its_list(self):
        steps = [{'do': 'row', 'k': 2, 'at': 'watch-shot', 'name': 'w'}, {'do': 'nav', 'd': 1, 'name': 'next'}, {'do': 'map', 'k': 1, 'name': 'map'},
                 {'do': 'button', 'at': 'watch-corner', 'name': 'corner'}]
        out = run({'steps': steps})[0]
        w = out['w']['watched'][-1]
        self.assertEqual((w['moment'], w['window'], w['seek'], w['nav']), ('shot-800.00', {'t0': 794.0, 't1': 804.0, 'key': 800.0}, 800.0, 'function'))
        c = w['chip']
        self.assertEqual((c['title'], c['badge'], c['when'], c['team'], c['counter'], c['prev'], c['next']),
                         (f'Possible shot {DOT} Blues', 'Shot', '13:20', 'Blues', '3 of 5', True, True))
        self.assertEqual(c['note'], 'Was it a shot? Mark it Shot or Not a shot in the Attacking list.')
        self.assertEqual(c['details'], [['Seen', 'Seen evidence.']])
        nx = out['next']['watched'][-1]
        self.assertEqual((nx['moment'], nx['chip']['counter']), ('shot-3000.00', '4 of 5'))
        mp = out['map']['watched'][-1]
        self.assertEqual((mp['moment'], mp['chip']['title'], mp['chip']['counter'], mp['chip']['note']), ('shot-500.00', f'Shot {DOT} Reds', '2 of 3', ''))
        co = out['corner']['watched'][-1]
        self.assertEqual((co['moment'], co['window'], co['chip']['title'], co['chip']['finding']),
                         ('corner-1200.00', {'t0': 1195.0, 't1': 1210.0, 'key': 1200.0}, f'Corner {DOT} Reds', f'Cleared {DOT} from the left'))

    def test_back_from_a_clip_comes_to_the_item_watched(self):
        # the moment player's back button (labelled Attacking): the page shows Analytics -> Attacking again (its show
        # option), the list is scrolled to the shot or corner watched and its Watch button focused
        steps = [{'do': 'row', 'k': 2, 'at': 'watch-shot', 'name': 'w'}, {'do': 'nav', 'd': 1}, {'do': 'back', 'name': 'shot'},
                 {'do': 'button', 'at': 'watch-corner', 'k': 1}, {'do': 'back', 'name': 'corner'}]
        out, plain = run({'steps': steps}, {'steps': [{'do': 'row', 'k': 2, 'at': 'watch-shot', 'name': 'w'}], 'noShow': True})
        self.assertEqual(out['w']['watched'][-1]['back'], {'label': 'Attacking', 'title': 'Back to the Attacking list', 'go': 'function'})
        self.assertEqual(out['w']['shown'], 0, 'nothing is shown before the coach goes back')
        s = out['shot']
        self.assertEqual((s['shown'], s['revealed']), (1, [True]))
        self.assertEqual(s['focused'], [{'at': 'watch-shot', 'label': 'Watch the shot at 50:00', 'scrolled': ['center']}],
                         'the shot last watched (Next moved on from 13:20 to 50:00)')
        c = out['corner']
        self.assertEqual((c['shown'], c['revealed']), (2, [True, True]))
        self.assertEqual([(f['at'], f['label']) for f in c['focused']], [('watch-corner', '66:40')])
        self.assertIsNone(plain['w']['watched'][-1]['back'], 'without a way to show the dashboard the player keeps its own back button')

    def test_corners_and_entries(self):
        f = run({})[0]['first']
        self.assertEqual([(c['team'], c['buttons']) for c in f['corners']], [('A', ['20:00']), ('B', ['66:40'])])
        self.assertTrue(f['corners'][0]['text'].startswith(f'Reds {DOT} 1 cornerCleared 1'))
        self.assertIn('Final third: 1Left 1Centre 0Right 0kept the ball after 1 of 1', f['entries'][0]['text'])
        self.assertIn('Penalty area: 1Left 0Centre 1Right 0kept the ball after 0 of 1', f['entries'][0]['text'])
        self.assertIn('Penalty area: 0', f['entries'][1]['text'])


@unittest.skipUnless(NODE, 'needs node to run attacking.js')
class EventsV2(unittest.TestCase):
    def test_the_summary_adds_outcomes_xg_passes_and_offsides(self):
        full, half = run({'answers': [READY2]}, {'answers': [READY2], 'steps': [{'do': 'filter', 'value': 'half:0', 'name': 'first'}]})
        full = full['first']
        self.assertEqual(rows_of(full['table']), {
            'Goals': ['2', '0'], 'Shots': ['3', '0'], 'Possible shots to check': ['0', '2'], 'On target': ['3', '0'],
            'Off target': ['0', '0'], 'Blocked': ['0', '0'], 'Shot accuracy': ['100%', NDASH],
            'PitchIQ estimated xG': ['0.39', NDASH], 'Key passes': ['1', '0'], 'Assists': ['1', '0'],
            'From inside the box': ['1', '0'], 'Corners': ['1', '1'], 'Offsides': ['0 (+1 possible)', '1'],
            'Final-third entries': ['1', '1'], 'Penalty-area entries': ['1', '0']},
            "Blues' key pass is for a possible shot: not counted; the goal without a strike seen has no xG")
        first = rows_of(half['first']['table'])
        self.assertEqual((first['Offsides'], first['Key passes'], first['Assists']), (['0', '1'], ['1', '0'], ['1', '0']))

    def test_the_pass_and_offside_cards(self):
        c = run({'answers': [READY2]})[0]['first']['cards']
        self.assertEqual([c[k]['hidden'] for k in ('passes', 'important', 'offsides')], [False, False, False])
        a, b = c['passes']['teams']
        self.assertEqual((a['team'], a['title'], b['title'], b['empty']),
                         ('A', f'Reds {DOT} 1 key pass, 1 assist', f'Blues {DOT} 0 key passes, 0 assists', ['None seen in this range.']))
        self.assertEqual([(i['when'], i['what']) for i in a['items']], [
            ('01:37', f'Assist {DOT} through ball {DOT} A-07 to Player 9 {DOT} goal, 0.31 xG'),
            ('08:19', f'Key pass {DOT} cross {DOT} A-02 to a player {DOT} shot saved, 0.08 xG')])
        self.assertEqual(a['items'][0]['watch'], [{'at': 'watch-pass', 'label': 'Watch the pass at 01:37', 'disabled': False}])
        ia, ib = c['important']['teams']
        self.assertEqual([(i['when'], i['what'], i['why']) for i in ia['items']], [
            ('01:37', f'#1 {DOT} through ball {DOT} A-07 to Player 9 {MDASH} Led to a goal; took 6 opponents out of the game.',
             'Led to a goal; took 6 opponents out of the game.')])
        self.assertEqual(ia['items'][0]['watch'][0]['at'], 'watch-important')
        self.assertEqual(ib['empty'], ['None stood out in this range.'])
        oa, ob = c['offsides']['teams']
        self.assertEqual((oa['title'], ob['title']), (f'Reds {DOT} 0 offsides, 1 possible', f'Blues {DOT} 1 offside'))
        self.assertEqual([(i['when'], i['what']) for i in oa['items'] + ob['items']], [
            ('55:00', f'Possible offside {DOT} 2.3 m beyond the second-last defender'),
            ('25:00', f'Offside {DOT} B-54 {DOT} 2.8 m beyond the second-last defender')])
        self.assertEqual(ob['items'][0]['watch'], [{'at': 'watch-offside', 'label': 'Watch the offside at 25:00', 'disabled': False}])

    def test_watch_a_pass_an_important_pass_and_an_offside(self):
        steps = [{'do': 'button', 'at': 'watch-pass', 'name': 'assist'}, {'do': 'nav', 'd': 1, 'name': 'next'},
                 {'do': 'button', 'at': 'watch-important', 'name': 'important'},
                 {'do': 'button', 'at': 'watch-offside', 'k': 1, 'name': 'offside'},
                 {'do': 'button', 'at': 'watch-offside', 'name': 'possible'},
                 {'do': 'button', 'at': 'watch-pass', 'name': 'again'}, {'do': 'back', 'name': 'back'}]
        out = run({'answers': [READY2], 'steps': steps})[0]
        w = out['assist']['watched'][-1]
        self.assertEqual((w['moment'], w['chip']['title'], w['chip']['badge'], w['chip']['counter'], w['chip']['details']),
                         ('pass-97.00', f'Assist {DOT} Reds', 'Pass', '1 of 2', []))
        self.assertEqual(w['chip']['finding'], f'Assist {DOT} through ball {DOT} A-07 to Player 9 {DOT} goal, 0.31 xG')
        nx = out['next']['watched'][-1]
        self.assertEqual((nx['moment'], nx['chip']['title'], nx['chip']['counter']), ('pass-498.50', f'Key pass {DOT} Reds', '2 of 2'))
        im = out['important']['watched'][-1]
        self.assertEqual((im['moment'], im['chip']['title'], im['chip']['badge'], im['chip']['counter'], im['chip']['details']),
                         ('pass-97.00', f'Important pass {DOT} Reds', 'Pass', '', [['Why it ranks', 'Led to a goal; took 6 opponents out of the game.']]))
        of = out['offside']['watched'][-1]
        self.assertEqual((of['moment'], of['chip']['title'], of['chip']['badge'], of['chip']['details']),
                         ('offside-1500.00', f'Offside {DOT} Blues', 'Offside', [['Restart', 'the other team restarted at 25:10']]))
        self.assertEqual(of['chip']['note'], "An estimate from the tracked positions, not the referee's or VAR's call.")
        po = out['possible']['watched'][-1]
        self.assertEqual((po['chip']['title'], po['chip']['details']), (f'Possible offside {DOT} Reds', []))
        self.assertEqual([(f['at'], f['label']) for f in out['back']['focused']], [('watch-pass', 'Watch the pass at 01:37')])
        self.assertEqual(out['back']['focusedCard'], ['ps-card at-passes'],
                         "back from the assist comes to the assist's own button, not the important pass at the same moment")

    def test_a_version_1_analysis_has_no_new_cards(self):
        f = run({})[0]['first']
        self.assertEqual([f['cards'][k]['hidden'] for k in ('passes', 'important', 'offsides')], [True, True, True])
        self.assertFalse({'PitchIQ estimated xG', 'Key passes', 'Assists', 'Offsides'} & set(rows_of(f['table'])))


@unittest.skipUnless(NODE, 'needs node to run attacking.js')
class States(unittest.TestCase):
    def test_a_segment_run_needs_a_full_match(self):
        out = run({'result': {'matchLevel': None}})[0]
        self.assertEqual(out['first']['asked'], [])
        self.assertIn('Shots, corners and entries are worked out over a full match', out['first']['state']['text'])
        self.assertTrue(out['first']['bodyHidden'])

    def test_missing_offers_the_build_and_building_asks_until_ready(self):
        building = {'state': 'building', 'progress': .5, 'stage': 'reading the match', 'teams': TEAMS}
        out = run({'answers': [{'state': 'missing', 'teams': TEAMS}], 'hold': True,
                   'steps': [{'do': 'posts', 'posts': [building]}, {'do': 'answers', 'answers': [building, READY]},
                             {'do': 'button', 'at': 'build', 'name': 'building'}, {'do': 'release', 'name': 'again'},
                             {'do': 'release', 'hold': False, 'name': 'ready'}]})[0]
        f = out['first']
        self.assertEqual(f['state']['buttons'], [{'at': 'build', 'text': 'Work out attacking play', 'disabled': False}])
        self.assertIn('Attacking play has not been worked out for this match yet.', f['state']['text'])
        b = out['building']
        self.assertEqual(b['posted'], [{'url': '/api/attacking/build', 'body': {'match': 'm1'}}])
        self.assertEqual(b['state']['progress'], [.5])
        self.assertIn('Reading the match.', b['state']['text'])
        self.assertIn('50%', b['state']['text'])
        self.assertFalse(out['ready']['bodyHidden'])
        self.assertTrue(out['ready']['state']['hidden'])

    def test_an_error_is_one_line_with_try_again(self):
        out = run({'answers': [{'state': 'error', 'error': 'it broke', 'teams': TEAMS}]})[0]
        f = out['first']
        self.assertEqual(f['state']['text'], 'It broke.Try again')
        self.assertEqual([b['at'] for b in f['state']['buttons']], ['retry'])
        out = run({'answers': [{'__error': 'offline'}]})[0]
        self.assertEqual(out['first']['state']['text'], 'Attacking play is not shown. Offline.Try again')

    def test_an_answer_this_page_cannot_read(self):
        out = run({'answers': [{'state': 'ready', 'analysis': {'shots': 'no'}, 'teams': TEAMS}]})[0]
        self.assertIn('an analysis this page cannot read', out['first']['state']['text'])

    def test_no_result(self):
        out = run({'result': None})[0]
        self.assertIn('Attacking play appears here after a full match is analysed.', out['first']['state']['text'])
        self.assertEqual(out['first']['asked'], [])


@unittest.skipUnless(NODE, 'needs node to run attacking.js')
class Helpers(unittest.TestCase):
    def test_counted_keys_and_places(self):
        out = node(r"""
require(%s);
const S = globalThis.AttackingStats;
const g = {t: 1, team: 'A', tier: 'goal'}, l = {t: 2.5, team: 'B', tier: 'likely'}, p = {t: 1234.567, team: 'A', tier: 'possible'};
process.stdout.write(JSON.stringify({
  keys: [S.shotKey(l), S.shotKey(p)],
  plain: [g, l, p].map((s) => S.counted(s, {})),
  marked: [g, l, p].map((s) => S.counted(s, {'1.00|A': 'not', '2.50|B': 'not', '1234.57|A': 'shot'})),
  read: S.readChecks({'1.00|A': 'shot', '2.00|B': 'maybe', '3.00|A': 'not'}),
  readBad: [S.readChecks(null), S.readChecks([1]), S.readChecks('x')],
  placeA: S.shotPlace({team: 'A', depth: 90, lateral: 5}, {length: 105, width: 68}),
  placeB: S.shotPlace({team: 'B', depth: 90, lateral: 5}, {length: 105, width: 68}),
  none: S.shotPlace({team: 'A', depth: null, lateral: 5}, {length: 105, width: 68}),
  clip: [S.clipWindow({t: 10}), S.clipWindow({t: 10, window: {t0: 5, t1: 20, key: 30}}), S.clipWindow({})],
  text: S.shotText({outcome: 'off_target', inBox: false, dist: 24.4, setPiece: 'free_kick'}),
  unseen: S.shotText({outcome: 'goal', inBox: null, dist: null, setPiece: null})}));
""" % json.dumps(JS))
        self.assertEqual(out['keys'], ['2.50|B', '1234.57|A'])
        self.assertEqual(out['plain'], [True, True, False])
        self.assertEqual(out['marked'], [True, False, True], 'a goal always counts')
        self.assertEqual(out['read'], {'1.00|A': 'shot', '3.00|A': 'not'})
        self.assertEqual(out['readBad'], [{}, {}, {}])
        self.assertEqual(out['placeA'], {'x': 90, 'y': 29})
        self.assertEqual(out['placeB'], {'x': 15, 'y': 39})
        self.assertIsNone(out['none'])
        self.assertEqual(out['clip'], [{'t0': 4, 't1': 14, 'key': 10}, {'t0': 4, 't1': 14, 'key': 10}, None])
        self.assertEqual(out['text'], f'Off target {DOT} outside the box, 24 m {DOT} free kick')
        self.assertEqual(out['unseen'], f'Goal {DOT} strike not seen', 'a goal with no strike seen claims no place')


def page():
    with open(PAGE, encoding='utf-8') as handle:
        return handle.read().replace('\r\n', '\n')


def page_script(p):
    scripts = re.findall(r'<script>(.*?)</script>', p, re.S)
    return max(scripts, key=len)


class PageWiring(unittest.TestCase):
    """index.html, match.js and server.py around the module."""

    @classmethod
    def setUpClass(cls):
        cls.page = page()
        cls.src = page_script(cls.page)
        with open(MATCH_JS, encoding='utf-8') as handle:
            cls.match = handle.read().replace('\r\n', '\n')
        with open(SERVER, encoding='utf-8') as handle:
            cls.server = handle.read().replace('\r\n', '\n')
        with open(JS, encoding='utf-8') as handle:
            cls.js = handle.read()

    def test_the_markup(self):
        p = self.page
        self.assertIn('<button type="button" data-cat="possession" role="tab" aria-selected="false">Ball possession</button>'
                      '<button type="button" data-cat="attacking" role="tab" aria-selected="false">Attacking</button></div>', p)
        self.assertIn('<div class="toolbar" data-cat-bar="attacking" hidden><label>Range <select id="atRange"><option value="full">Full match</option>'
                      '</select></label></div></div><div class="an-grid" hidden>', p)
        self.assertIn('<div class="ps at" id="atDash" role="region" aria-label="Attacking play" hidden></div><div class="ms" id="msDash"', p)
        self.assertRegex(p, r'<script src="/possession_stats.js"></script>\s*<script src="/attacking.js"></script>')
        self.assertIn('#atDash[hidden]{display:none!important}', p)
        self.assertIn('.at-list-bar button[aria-pressed=true],.at-check[aria-pressed=true]{', p)
        self.assertNotIn('innerHTML', self.js, 'labels and reasons are never parsed as HTML')

    def test_the_wiring(self):
        src = self.src
        line = next(l for l in src.split('\n') if l.startswith('const attackingStats=(()=>{try{return AttackingStats.create('))
        for part in ("root:$('atDash')", "controls:{range:$('atRange')}", 'api:path=>api(path)', 'post:(path,body)=>api(path,body)',
                     'match:()=>(window.matchMode&&window.matchMode.id)||null', 'board:tactical', 'watch:ev=>watchMoment(ev)'):
            self.assertIn(part, line)
        self.assertIn("return {load(){},setActive(){}};", line, 'a stand-in when the script is missing or throws')
        self.assertLess(src.index('const attackingStats='), src.index('const analyticsCats='))
        self.assertIn("possessionStats.setActive(cat==='possession');attackingStats.setActive(cat==='attacking');", src)
        self.assertIn("$('atDash').hidden=cat!=='attacking';", src)
        self.assertIn('possessionStats.load(null,info);attackingStats.load(null,info);', src)
        self.assertIn('possessionStats.load(data,info);attackingStats.load(data,info);', src)
        self.assertIn("nav:typeof ev.nav==='function'?ev.nav:null", src, "the moment player keeps the list's own stepping")
        self.assertIn("if(coachMark&&coachMark.moment&&typeof coachMark.moment.nav==='function'){coachMark.moment.nav(d);return;}", src)

    @unittest.skipUnless(NODE, 'needs node to check the scripts')
    def test_the_scripts_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'page.js')
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(self.src)
            for script in (path, JS):
                done = subprocess.run([NODE, '--check', script], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_match_js_scopes_the_route_and_loads_the_panel(self):
        m = self.match
        scoped = json.loads(re.search(r"const SCOPED = (\[[^\]]*\]);", m).group(1).replace("'", '"'))
        self.assertIn('/api/attacking', scoped)
        self.assertIn("function attackPanel() { try { return typeof attackingStats !== 'undefined' && attackingStats ? attackingStats : null; } catch (e) { return null; } }", m)
        self.assertIn("['ball possession', statsPanel()], ['attacking', attackPanel()], ['match stats', statsBoard()]]) {", m)
        self.assertIn('for (const panel of [analytics, teamShape, coaching, possession, statsPanel(), attackPanel(), statsBoard()]) {', m)

    def test_the_server_serves_the_script(self):
        self.assertIn("@app.get('/attacking.js')\n    def attacking_script():\n        return send_file(ROOT/'attacking.js', mimetype='application/javascript')", self.server)


if __name__ == '__main__':
    unittest.main()
