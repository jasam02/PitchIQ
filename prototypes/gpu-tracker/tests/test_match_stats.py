"""Match stats in the review page's Analytics tab: matchstats.js run in node (skipped without node) with a small DOM on a
made-up full match (two halves, three goals in the match state, possession by match / half / 15 minutes, shots, corners
and entries, the two teams' shapes) and on a Segment run, and the page's wiring of the first category in index.html,
match.js and server.py.

What is checked:
- nothing is asked before the category is shown; then possession, attacking play and each team's shape are asked once;
- the scoreboard: the teams' names (the kit taken off the label) and kits, the score and the half-time score from the
  match state's goals (a removed goal or one without a team left out), each goal's minute (17', 45+2' in added time,
  56' in the second half), Match / 1st half / 2nd half;
- ball possession: the A / contested / B hero with the estimate's level, the rows (ball won with the confirmed ones,
  high regains, spells, average and longest spell, sustained spells, field tilt as two shares adding up to 100), the
  bars split between the teams, possession by 15 minutes with the goals pinned on it, where each team had the ball;
- attacking: the rows are attacking.js's tally() with the coach's checks (so they agree with the Attacking list),
  possible shots to check apart and not counted; the shot maps (counted shots only, the unplaced ones named) and the
  final-third entries by channel;
- the team shape: formations with and without the ball with their confidence, the maps (each role's dot, the number of
  the player who held it most, each player under one dot only, framed on the team), the defensive line gauge, width and
  length shown only with enough of the team in view (teamshape.js's rule);
- a half switches every figure and asks the team shape for the half; back to the match asks nothing again;
- the clips: a goal chip, the longest spell and a shot on the map hand the page's moment player the window and chip,
  Previous / Next step through the goals or the shots, Back returns to Match stats; Details opens the full category;
- the states: a Segment run (?run=, no attacking play, no score, the formation held longest), missing (the build posts
  {match}), building (progress, asked again), errors with Try again, answers this page cannot read, the formations
  waiting for the match's possession, no result; the score and the colours follow the match state and the board;
- index.html (the first category tab, the dashboard, the script, the fenced creation, the switch, the loads),
  match.js (the board loaded, left and redrawn with the match state) and server.py (/matchstats.js).

Run:  python -m unittest test_match_stats          (from this directory)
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
JS = os.path.join(ROOT, 'matchstats.js')
AT_JS = os.path.join(ROOT, 'attacking.js')
PAGE = os.path.join(ROOT, 'index.html')
MATCH_JS = os.path.join(ROOT, 'match.js')
SERVER = os.path.join(ROOT, 'server.py')
DOT, NDASH, ELLIPSIS, RSAQUO = chr(0xb7), chr(0x2013), chr(0x2026), chr(0x203a)
SEP = f'  {DOT}  '

HALVES = [{'name': 'first half', 't0': 0.0, 't1': 2830.0}, {'name': 'second half', 't0': 2900.0, 't1': 5700.0}]
TEAMS = {'A': {'label': 'Reds (red)', 'kit': 'red'}, 'B': {'label': 'Team B', 'kit': None}}


# ---------- possession (fullmatch/possession_estimate.py's answer, trimmed) ----------
def shares(whole, percent=None, level='rough', live=3000.0, resolved=.46, insufficient=False):
    keys = ('A', 'neither', 'B')
    return {'insufficient': insufficient, 'level': level, 'live': live, 'resolved': resolved,
            'whole': dict(zip(keys, whole)), 'percent': dict(zip(keys, percent or whole))}


def won(total, attacking, confirmed):
    return {'total': total, 'attacking': attacking, 'confirmed': {'total': confirmed}}


def spells(n, mean, sustained, longest=()):
    return {'count': n, 'meanSeconds': mean, 'sustained': sustained,
            'longest': [{'t0': a, 't1': b, 'seconds': round(b - a, 1)} for a, b in longest]}


def territory(a, b, tilt):
    zones = ('attacking', 'middle', 'defensive')
    return {'A': {'share': dict(zip(zones, a))}, 'B': {'share': dict(zip(zones, b))}, 'tilt': {'A': tilt, 'B': round(1 - tilt, 3)}}


def period(half, frm, to, t0, t1, whole=None, plus=False):
    return {'half': half, 'from': frm, 'to': to, 'plus': plus, 't0': t0, 't1': t1,
            'shares': shares(whole) if whole else shares((0, 0, 0), insufficient=True)}


MATCH_BLOCK = {'t0': 0.0, 't1': 5700.0, 'shares': shares((52, 8, 40), (52.4, 8.1, 39.5)),
               'turnovers': {'won': {'A': won(40, 6, 10), 'B': won(44, 9, 7)}},
               'spells': {'A': spells(150, 6.3, 12, [(600.0, 631.9), (1500.0, 1520.0)]), 'B': spells(120, 4.2, 2, [(175.0, 195.1)])},
               'territory': territory((.2, .5, .3), (.35, .45, .2), .294)}
FIRST = {'name': 'first half', 't0': 0.0, 't1': 2830.0, 'shares': shares((60, 10, 30), (60.2, 9.9, 29.9), level='solid', live=1500.0, resolved=.5),
         'turnovers': {'won': {'A': won(20, 2, 5), 'B': won(25, 4, 3)}},
         'spells': {'A': spells(80, 7.0, 8, [(600.0, 631.9)]), 'B': spells(60, 4.0, 1, [(175.0, 195.1)])},
         'territory': territory((.25, .5, .25), (.3, .4, .3), .4)}
SECOND = {'name': 'second half', 't0': 2900.0, 't1': 5700.0, 'shares': shares((0, 0, 0), level=None, live=40.0, resolved=.1, insufficient=True),
          'turnovers': {'won': {'A': won(20, 4, 5), 'B': won(19, 5, 4)}},
          'spells': {'A': spells(70, 5.5, 4), 'B': spells(60, 4.4, 1, [(4000.0, 4012.5)])}}
PERIODS = [period(0, 0, 15, 0.0, 900.0, (57, 7, 36)), period(0, 15, 30, 900.0, 1800.0, (50, 9, 41)),
           period(0, 30, 45, 1800.0, 2830.0, (48, 10, 42), plus=True), period(1, 45, 60, 2900.0, 3800.0, (55, 8, 37)),
           period(1, 60, 75, 3800.0, 4700.0), period(1, 75, 90, 4700.0, 5700.0, (52, 8, 40), plus=True)]
POSS = {'state': 'ready', 'teams': TEAMS, 'record': {'t0': 0.0, 't1': 5700.0},
        'estimate': {'match': MATCH_BLOCK, 'halves': [FIRST, SECOND], 'periods': PERIODS, 'directions': True,
                     'method': 'Every second of in-play time goes to a team or to neither.'}}


# ---------- attacking play (fullmatch/attacking.py's answer, trimmed) ----------
def shot(t, team, tier, outcome, depth=None, lateral=None, in_box=None, **kw):
    placed = depth is not None
    s = {'t': t, 'team': team, 'tier': tier, 'outcome': outcome, 'depth': depth, 'lateral': lateral, 'inBox': in_box if placed else None,
         'dist': 15.0 if placed else None, 'setPiece': None, 'shooter': None, 'evidence': 'Seen evidence.',
         'window': {'t0': t - 6.0, 't1': t + 4.0, 'key': t}}
    s.update(kw)
    return s


def corner(t, team, outcome='cleared'):
    return {'t': t, 'team': team, 'side': 'left', 'outcome': outcome, 'evidence': '', 'src': ['ball'], 'window': {'t0': t - 5.0, 't1': t + 10.0, 'key': t}}


def entry(t, team, zone, channel, kept=False):
    return {'t': t, 'team': team, 'zone': zone, 'channel': channel, 'kept': kept}


ANALYSIS = {'version': '1', 'pitch': {'length': 105.0, 'width': 68.0}, 'halves': HALVES,
            'shots': [shot(500.0, 'A', 'likely', 'saved', 85.0, -5.0, False),
                      shot(998.0, 'B', 'goal', 'goal', 95.0, 2.0, True),
                      shot(2758.0, 'A', 'goal', 'goal', 96.0, -3.0, True, shooter={'id': 'p9', 'label': 'Player 9'}),
                      shot(3100.0, 'B', 'possible', 'unclear', 92.0, 0.0, True),
                      shot(3498.0, 'B', 'goal', 'goal', evidence='The match state has a goal here; the strike was not seen.'),
                      shot(4000.0, 'A', 'possible', 'off_target', 80.0, 10.0, False),
                      shot(4200.0, 'A', 'possible', 'blocked', 88.0, 4.0, True)],
            'corners': [corner(1200.0, 'A'), corner(4000.0, 'B'), corner(4500.0, 'B', 'goal')],
            'entries': [entry(50.0, 'A', 'third', 'left', True), entry(60.0, 'A', 'box', 'centre'), entry(300.0, 'A', 'third', 'left'),
                        entry(3100.0, 'B', 'third', 'right'), entry(3200.0, 'B', 'third', 'centre', True), entry(3300.0, 'B', 'box', 'centre', True)],
            'coverage': {'tracked': .66, 'liveSeconds': 3000.0}}
ATT = {'state': 'ready', 'analysis': ANALYSIS, 'teams': TEAMS, 'checks': {'4000.00|A': 'shot', '1.00|B': 'maybe'}}


# ---------- the team shape (soccer/teamshape's report, trimmed) ----------
def role(name, line, depth, across, display=None, share=None):
    q = {'role': name, 'line': line, 'metres': [depth, across]}
    if display:
        q['player'] = {'display': display, 'id': display, 'share': share}
    return q


def shape(formation, confidence, placed, roles, alternative=None, back=None):
    return {'formation': formation, 'confidence': confidence, 'alternative': alternative, 'placed': placed, 'roles': roles,
            'numbers': {'backLine': back}}


DEF_A = shape('4-4-2', 'rough', True, [role('LB', 0, 30.0, 10.0, 'A-04', .6), role('LCB', 0, 28.0, 26.0, 'A-05', .5), role('RCB', 0, 28.0, 42.0, 'A-04', .4),
                                       role('RB', 0, 30.0, 58.0, 'A-?', .9), role('LM', 1, 45.0, 8.0, 'A-07', .3), role('LCM', 1, 44.0, 27.0, 'A-08', .8),
                                       role('RCM', 1, 44.0, 41.0), role('RM', 1, 45.0, 60.0, 'A-11', .35), role('LCF', 2, 60.0, 28.0, 'A-09', .9),
                                       role('RCF', 2, 60.0, 40.0, 'A-10', .7)], alternative='4-3-3', back=30.0)
ATT_A = shape('4-3-3', 'clear', True, [role('LB', 0, 40.0, 8.0, 'A-04', .7), role('LCB', 0, 36.0, 26.0), role('RCB', 0, 36.0, 42.0), role('RB', 0, 40.0, 60.0),
                                       role('LCM', 1, 55.0, 22.0, 'A-08', .6), role('CM', 1, 52.0, 34.0), role('RCM', 1, 55.0, 46.0),
                                       role('LW', 2, 75.0, 8.0), role('CF', 2, 80.0, 34.0, 'A-09', .9), role('RW', 2, 75.0, 60.0)], back=38.0)
DEF_B = shape('4-4-2', 'ambiguous', False, [role('LB', 0, 40.0, 14.0, 'B-02', .7), role('LCB', 0, 38.0, 28.0), role('RCB', 0, 38.0, 40.0), role('RB', 0, 40.0, 54.0),
                                            role('LM', 1, 50.0, 12.0), role('LCM', 1, 50.0, 28.0), role('RCM', 1, 50.0, 40.0, 'B-06', .5), role('RM', 1, 50.0, 56.0),
                                            role('LCF', 2, 62.0, 28.0), role('RCF', 2, 62.0, 40.0, 'B-09', .4)], alternative='3-5-2')
ATT_B = shape('4-2-3-1', 'likely', False, [role('LB', 0, 42.0, 12.0), role('LCB', 0, 38.0, 28.0), role('RCB', 0, 38.0, 40.0), role('RB', 0, 42.0, 56.0),
                                           role('LDM', 1, 50.0, 28.0), role('RDM', 1, 50.0, 40.0), role('LM', 2, 60.0, 12.0), role('CAM', 2, 62.0, 34.0, 'B-10', .6),
                                           role('RM', 2, 60.0, 56.0), role('CF', 3, 72.0, 34.0, 'B-09', .8)])
PERIOD_LABELS = [{'label': '4-4-2', 't0': 0.0, 't1': 3000.0}, {'label': '4-3-3', 't0': 3000.0, 't1': 3500.0}, {'label': '4-3-3', 't0': 3600.0, 't1': 3700.0}]


def report(team, defence, attack, width, depth, line, measured, t0=0.0, t1=5700.0, phases=None, periods=None):
    return {'team': team, 'mode': 'observed', 'range': {'t0': t0, 't1': t1}, 'pitch': {'length': 105.0, 'width': 68.0},
            'formation': {'periods': periods or PERIOD_LABELS,
                          'phases': phases if phases is not None else {'available': True, 'building': None, 'defence': defence, 'attack': attack}},
            'widthDepth': {'width': width, 'depth': depth},
            'line': {'summary': {'height': {'median': line}, 'measuredShare': measured} if line is not None else {'measuredShare': 0.0}}}


def agg(mean, share, seconds):
    return {'mean': mean, 'reliableShare': share, 'reliableSeconds': seconds}


SHAPE_A = report('A', DEF_A, ATT_A, agg(38.2, .4, 2000.0), agg(30.1, .05, 200.0), 33.4, .8)
SHAPE_B = report('B', DEF_B, ATT_B, agg(41.0, .3, 1500.0), agg(33.0, .3, 1500.0), 25.04, .04)
SHAPE_A2 = report('A', shape('4-5-1', 'clear', True, DEF_A['roles'], back=28.0), ATT_A, agg(36.0, .12, 336.0), agg(30.0, .5, 1400.0), 31.0, .7, t0=2900.0)
SHAPE_B2 = report('B', DEF_B, ATT_B, agg(40.0, .12, 250.0), agg(30.0, .5, 1400.0), None, 0.0, t0=2900.0)
WAITING = {'available': False, 'building': True, 'reason': 'The match\'s possession is being worked out.'}
NO_PHASES = {'available': False, 'building': False, 'reason': 'With and without the ball needs a full match.'}

SHAPE_URL = '/api/team-shape?team={}&mode=observed'
ROUTES = {'/api/possession2': [POSS], '/api/attacking': [ATT],
          SHAPE_URL.format('A'): [SHAPE_A], SHAPE_URL.format('B'): [SHAPE_B],
          SHAPE_URL.format('A') + '&t0=2900&t1=5700': [SHAPE_A2], SHAPE_URL.format('B') + '&t0=2900&t1=5700': [SHAPE_B2],
          SHAPE_URL.format('A') + '&t0=0&t1=2830': [SHAPE_A], SHAPE_URL.format('B') + '&t0=0&t1=2830': [SHAPE_B]}


def routes(**over):
    out = dict(ROUTES)
    for key, value in over.items():
        out[{'poss': '/api/possession2', 'att': '/api/attacking', 'shapeA': SHAPE_URL.format('A'), 'shapeB': SHAPE_URL.format('B')}[key]] = value
    return out


def goal(t, team, gid, **kw):
    return dict({'type': 'GOAL', 'team': team, 't': t, 'id': gid}, **kw)


INTEL = {'events': [goal(1000.0, 'B', 'g1'), goal(2760.0, 'A', 'g2'), goal(3500.0, 'B', 'g3'), goal(4000.0, 'B', 'g4', status='removed'),
                    goal(4100.0, None, 'g5'), {'type': 'SHOT', 'team': 'A', 't': 4200.0, 'id': 's1'}],
         'halftime': {'firstHalfEnd': 2830.0, 'secondHalfStart': 2900.0, 'range': [0.0, 5700.0]}}
RESULT = {'matchLevel': {'matchId': 'm1'}}
FULL = {'result': RESULT, 'match': 'm1', 'routes': ROUTES, 'intel': INTEL}

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const copy = (x) => (x === undefined ? undefined : JSON.parse(JSON.stringify(x)));
const settle = async (n = 60) => { for (let k = 0; k < n; k++) await new Promise((r) => setImmediate(r)); };
class Node {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this.parentElement = null; this.attrs = {}; this.dataset = {};
    const style = {setProperty(k, v) { style[k] = String(v); }};
    this.style = style;
    this.listeners = {}; this.hidden = false; this.disabled = false; this.value = ''; this.own = ''; this.cls = ''; this.title = ''; this.type = '';
    this.clientWidth = 0; this.max = 1;
  }
  get className() { return this.cls; }
  set className(v) { this.cls = String(v); }
  get classList() {
    const self = this, list = () => self.cls.split(' ').filter(Boolean);
    return {add: (...c) => { const l = list(); for (const x of c) if (!l.includes(x)) l.push(x); self.cls = l.join(' '); },
            remove: (...c) => { self.cls = list().filter((x) => !c.includes(x)).join(' '); },
            toggle: (c, on) => { const has = list().includes(c), want = on === undefined ? !has : !!on;
                                 self.cls = (want ? list().filter((x) => x !== c).concat([c]) : list().filter((x) => x !== c)).join(' '); return want; },
            contains: (c) => list().includes(c)};
  }
  get textContent() { return this.own + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.own = String(v); for (const c of this.children) c.parentElement = null; this.children = []; }
  append(...cs) { for (const c of cs) { if (c.parentElement && c.parentElement.removeChild) c.parentElement.removeChild(c); c.parentElement = this; this.children.push(c); } }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentElement = null; }
  replaceChildren(...cs) { this.own = ''; for (const c of this.children) c.parentElement = null; this.children = []; this.append(...cs); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  fire(t, extra) { const e = Object.assign({type: t, target: this, preventDefault() { e.prevented = true; }, stopPropagation() {}}, extra || {}); for (const f of (this.listeners[t] || []).slice()) f(e); return e; }
  click() { if (!this.disabled) this.fire('click'); }
  focus() { this.focused = true; }
}
const all = (n, out = []) => { out.push(n); for (const c of n.children || []) all(c, out); return out; };
const find = (root, pred) => all(root).filter((n) => n instanceof Node && pred(n));
const kids = (n) => n.children.filter((c) => c instanceof Node);
const classes = (n) => (n.cls + ' ' + (n.attrs['class'] || '')).split(' ').filter(Boolean);
const has = (n, c) => classes(n).includes(c);
let hold = false, held = [];
const sandbox = {document: {createElement: (t) => new Node(t), createElementNS: (ns, t) => Object.assign(new Node(t), {ns}),
                            createTextNode: (t) => ({textContent: String(t), parentElement: null})},
                 console,
                 setTimeout: (f) => { if (hold) { held.push(f); return {held: held.length - 1}; } return setImmediate(f); },
                 clearTimeout: (h) => { if (h && h.held !== undefined) held[h.held] = null; else if (h) clearImmediate(h); }};
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const js of input.js) vm.runInContext(fs.readFileSync(js, 'utf8'), sandbox, {filename: js});

function setup(job) {
  const s = {root: new Node('div'), asked: [], posted: [], watched: [], opened: [], shown: 0, navs: [], backs: [],
             routes: copy(job.routes), posts: copy(job.posts || []), intel: copy(job.intel === undefined ? null : job.intel),
             inputs: [new Node('input'), new Node('input')]};
  const next = (list, url) => {
    if (!list || !list.length) throw Object.assign(new Error('NOT FOUND ' + url), {status: 404});
    const a = list.length > 1 ? list.shift() : list[0];
    if (a && a.__error) throw new Error(a.__error);
    return copy(a);
  };
  const route = (url) => {
    const keys = Object.keys(s.routes || {});
    const k = keys.find((x) => x === url);
    return k ? s.routes[k] : null;
  };
  const api = async (url) => { s.asked.push(url); return next(route(url), url); };
  const post = async (url, body) => { s.posted.push({url, body: copy(body)}); return next(s.posts, url); };
  s.board = {colours: {A: '#aa0000', B: '#0000bb'}};
  s.view = sandbox.MatchStats.create({root: s.root, api, post, run: () => job.run || null, match: () => job.match || null,
                                      intel: () => s.intel, board: s.board, colourInputs: s.inputs,
                                      watch: job.noWatch ? null : (ev) => { s.watched.push(ev); return true; },
                                      show: job.noShow ? null : () => { s.shown++; },
                                      open: job.noOpen ? null : (c) => { s.opened.push(c); }});
  return s;
}
function row(r) {
  const [va, lab, vb, bar, extra] = kids(r), [name, sub] = kids(lab);
  const cell = (c) => { const [v, note] = kids(c); return {text: v ? v.textContent : '', note: note ? note.textContent : '', go: v && v.tagName === 'BUTTON' ? v.dataset.ms : null, title: v ? v.title : ''}; };
  return {key: r.dataset.row, label: name.textContent, sub: sub.hidden ? null : sub.textContent, a: cell(va), b: cell(vb), lead: r.dataset.lead, kind: r.dataset.kind,
          neutral: has(r, 'neutral'), muted: has(r, 'muted'),
          bar: bar.hidden ? null : {a: kids(bar)[0].style.flexGrow, b: kids(bar)[1].style.flexGrow, colours: [kids(bar)[0].style.background, kids(bar)[1].style.background], empty: has(bar, 'empty')},
          aria: r.attrs['aria-label'], title: r.title, extra: extra.hidden ? null : find(extra, (n) => n.tagName === 'SVG').map((x) => x.attrs['aria-label'])};
}
function figures(box) {
  return kids(box).filter((n) => n.tagName === 'FIGURE').map((f) => {
    const s = kids(f)[0], cap = kids(f)[1];
    return {team: f.dataset.team, cls: classes(f), label: s.attrs['aria-label'], viewBox: s.attrs.viewBox, caption: cap ? cap.textContent : null,
            shots: find(s, (n) => has(n, 'ms-shot')).map((g) => classes(g).filter((c) => c !== 'ms-shot').join(' ')),
            buttons: find(s, (n) => n.attrs.role === 'button').length,
            lanes: find(s, (n) => has(n, 'ms-lane')).map((g) => [g.attrs.opacity, find(g, (n) => has(n, 'ms-lane-n'))[0].textContent]),
            zones: find(s, (n) => has(n, 'ms-zone-pct')).map((t) => t.textContent),
            roles: find(s, (n) => has(n, 'ms-num')).map((t) => t.textContent),
            numbers: find(s, (n) => has(n, 'ms-role-name')).map((t) => t.textContent),
            backline: find(s, (n) => has(n, 'ms-backline')).length, links: find(s, (n) => has(n, 'ms-link')).length,
            none: find(s, (n) => has(n, 'ms-map-none')).map((t) => t.textContent)};
  });
}
function mid(box) {
  const m = kids(box).find((n) => has(n, 'ms-map-mid'));
  return m ? {text: m.textContent, buttons: find(m, (n) => n.tagName === 'BUTTON').map((b) => ({phase: b.dataset.phase, text: b.textContent, pressed: b.attrs['aria-pressed'], disabled: b.disabled}))} : null;
}
function section(S) {
  return {state: S.state.hidden ? null : {text: S.state.textContent, ms: find(S.state, (n) => n.dataset.ms).map((n) => n.dataset.ms),
                                           buttons: find(S.state, (n) => n.tagName === 'BUTTON').map((b) => ({ms: b.dataset.ms, text: b.textContent, disabled: b.disabled})),
                                           progress: find(S.state, (n) => n.tagName === 'PROGRESS').map((p) => p.value)},
          body: !S.body.hidden, wait: has(S.body, 'ms-wait'), chip: S.chip.hidden ? null : {text: S.chip.textContent, level: S.chip.dataset.level || null},
          title: S.h.textContent, more: S.more.hidden ? null : {ms: S.more.dataset.ms, text: S.more.textContent}};
}
function summary(s) {
  const v = s.view, E = v.el, P = E.sec.possession, A = E.sec.attacking, T = E.sec.shape;
  const flow = find(P.flow, (n) => n.tagName === 'SVG')[0] || null;
  return {
    empty: E.empty.hidden ? null : E.empty.textContent, board: !E.board.hidden, order: kids(E.board).map((n) => n.dataset.sec || n.tagName),
    head: {names: ['A', 'B'].map((t) => E.team[t].name.textContent), kits: ['A', 'B'].map((t) => (E.team[t].kit.hidden ? null : E.team[t].kit.textContent)),
           crests: ['A', 'B'].map((t) => E.team[t].crest.style.backgroundColor), vars: [E.board.style['--ta'], E.board.style['--tb']],
           goals: ['A', 'B'].map((t) => kids(E.team[t].goals).map((g) => ({text: g.textContent, out: has(g, 'out'), tag: g.tagName, label: g.attrs['aria-label'] || null, title: g.title}))),
           result: E.result.textContent, score: E.result.dataset.score, vs: has(E.result, 'vs'), resultLabel: E.result.attrs['aria-label'],
           when: E.when.textContent, range: E.range.hidden ? null : kids(E.range).map((b) => [b.dataset.range, b.textContent, b.attrs['aria-pressed']])},
    poss: Object.assign(section(P), {
      hero: {a: P.heroA.textContent, b: P.heroB.textContent, sub: P.heroSub.textContent, lead: P.hero.dataset.lead,
             segs: [P.segA, P.segN, P.segB].map((x) => x.style.flexGrow), empty: has(P.heroBar, 'empty')},
      flow: P.flowBox.hidden || !flow ? null : {periods: find(flow, (n) => has(n, 'ms-period')).length, none: find(flow, (n) => has(n, 'ms-flow-none')).length,
                                                pins: find(flow, (n) => has(n, 'ms-pin')).length, ht: find(flow, (n) => has(n, 'ms-flow-ht')).length,
                                                minutes: find(flow, (n) => has(n, 'ms-flow-min')).map((t) => t.textContent),
                                                pct: find(flow, (n) => has(n, 'ms-flow-pct')).map((t) => t.textContent), label: flow.attrs['aria-label']},
      rows: kids(P.rows).map(row), maps: P.maps.hidden ? null : figures(P.maps), mid: P.maps.hidden ? null : mid(P.maps), foot: P.foot.hidden ? null : P.foot.textContent}),
    att: Object.assign(section(A), {rows: kids(A.rows).map(row), maps: figures(A.maps), mid: mid(A.maps), foot: A.foot.textContent}),
    shape: Object.assign(section(T), {forms: kids(T.forms).map(row), maps: T.maps.hidden ? null : figures(T.maps), mid: T.maps.hidden ? null : mid(T.maps),
                                      rows: kids(T.rows).map(row), foot: T.foot.textContent}),
    asked: s.asked.slice(), posted: copy(s.posted), shown: s.shown, opened: s.opened.slice(), navs: s.navs.slice(), backs: s.backs.slice(),
    watched: s.watched.map((w) => ({moment: w.moment, window: w.window, seek: w.seek, time: w.time, view: w.view, start: w.start, focus: w.focus, chip: w.chip,
                                    nav: typeof w.nav, back: w.back ? {label: w.back.label, title: w.back.title, go: typeof w.back.go} : null})),
    filter: v.filter, phase: v.phase};
}
async function act(s, step, job) {
  const v = s.view, E = v.el;
  const press = (pred, k) => { const b = find(s.root, (n) => n.tagName === 'BUTTON' && pred(n))[k || 0]; if (!b) throw new Error('no button for ' + JSON.stringify(step)); b.click(); };
  if (step.do === 'range') press((n) => n.dataset.range === step.value);
  else if (step.do === 'click') press((n) => n.dataset.ms === step.ms, step.k);
  else if (step.do === 'goal') { const g = kids(E.team[step.team].goals)[step.k || 0]; if (!g) throw new Error('no goal chip'); g.click(); }
  else if (step.do === 'phase') press((n) => n.dataset.phase === step.value);
  else if (step.do === 'shot') {
    const f = kids(E.sec.attacking.maps).find((n) => n.tagName === 'FIGURE' && n.dataset.team === step.team), g = find(f, (n) => has(n, 'ms-shot'))[step.k];
    if (step.key) s.pressed = g.fire('keydown', {key: step.key}).prevented === true; else g.fire('click');
  } else if (step.do === 'nav') s.navs.push(s.watched[s.watched.length - 1].nav(step.d));
  else if (step.do === 'back') s.backs.push(s.watched[s.watched.length - 1].back.go());
  else if (step.do === 'active') v.setActive(step.value);
  else if (step.do === 'load') v.load(step.result === undefined ? job.result : step.result, null);
  else if (step.do === 'release') { hold = step.hold !== false; for (const f of held.splice(0)) if (f) f(); }
  else if (step.do === 'routes') s.routes = copy(step.routes);
  else if (step.do === 'posts') s.posts = copy(step.posts);
  else if (step.do === 'intel') { s.intel = copy(step.intel); v.intelChanged(); }
  else if (step.do === 'colour') { s.board.colours = Object.assign({}, s.board.colours, step.colours); s.inputs[0].fire('input'); }
  else throw new Error('unknown step ' + step.do);
}
async function scenario(job) {
  hold = !!job.hold; held = [];
  const s = setup(job), out = {};
  s.view.load(job.result, null);
  await settle();
  out.inactive = summary(s);
  if (job.activate !== false) { s.view.setActive(true); await settle(); }
  out.first = summary(s);
  for (const step of job.steps || []) { await act(s, step, job); await settle(); if (step.name) out[step.name] = summary(s); }
  out.last = summary(s);
  out.held = held.filter(Boolean).length;
  s.view.setActive(false); hold = false; held = [];
  return out;
}
(async () => {
  const out = [];
  for (const job of input.jobs) out.push(await scenario(job));
  process.stdout.write(JSON.stringify(out), () => process.exit(0));
})().catch((error) => { process.stderr.write(String(error && error.stack || error)); process.exit(1); });
"""


def run(*jobs):
    payload = {'js': [AT_JS, JS], 'jobs': [dict(FULL, **j) for j in jobs]}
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


def rows(section):
    return {r['key']: r for r in section}


def values(section):
    return {r['key']: (r['a']['text'], r['b']['text']) for r in section}


@unittest.skipUnless(NODE, 'needs node to run matchstats.js')
class Board(unittest.TestCase):
    """The default full match: the board as it first shows."""

    @classmethod
    def setUpClass(cls):
        cls.out = run({})[0]
        cls.first = cls.out['first']

    def test_nothing_is_asked_before_the_category_is_shown(self):
        self.assertEqual(self.out['inactive']['asked'], [])
        self.assertEqual(sorted(self.first['asked']), sorted(['/api/possession2', '/api/attacking', SHAPE_URL.format('A'), SHAPE_URL.format('B')]),
                         'each source asked once: the match id comes from index.html api() (match.js SCOPED)')
        self.assertEqual(self.out['held'], 0, 'nothing left polling once everything is ready')
        self.assertEqual(self.first['order'], ['HEADER', 'possession', 'attacking', 'shape'], 'the score, then possession first, then the rest')
        self.assertEqual([self.first[k]['title'] for k in ('poss', 'att', 'shape')], ['Ball possession', 'Attacking', 'Team shape'])

    def test_the_scoreboard(self):
        h = self.first['head']
        self.assertEqual(h['names'], ['Reds', 'Team B'], "the kit is taken off the server's label")
        self.assertEqual(h['kits'], ['red kit', None])
        self.assertEqual((h['result'], h['score'], h['vs']), (f'1{NDASH}2', '1-2', False))
        self.assertEqual(h['resultLabel'], 'Score: Reds 1, Team B 2')
        self.assertEqual(h['when'], f'HT 1{NDASH}1{SEP}Full match {DOT} 00:00{NDASH}95:00')
        self.assertEqual([[g['text'] for g in side] for side in h['goals']], [["45+2'"], ["17'", "56'"]],
                         'a removed goal and one without a team are left out; added time as 45+2')
        self.assertEqual(h['goals'][1][0]['label'], "Watch Team B's goal, 17'")
        self.assertEqual(h['goals'][1][0]['title'], 'Goal at 16:40 in the video: watch it')
        self.assertTrue(all(g['tag'] == 'BUTTON' and not g['out'] for side in h['goals'] for g in side))
        self.assertEqual(h['range'], [['match', 'Match', 'true'], ['half:0', '1st half', 'false'], ['half:1', '2nd half', 'false']])
        self.assertEqual(h['crests'], ['#aa0000', '#0000bb'], "the board's colours")
        self.assertEqual(h['vars'], ['#aa0000', '#0000bb'])

    def test_ball_possession(self):
        p = self.first['poss']
        self.assertIsNone(p['state'])
        self.assertTrue(p['body'])
        self.assertEqual(p['chip'], {'text': 'Rough estimate', 'level': 'rough'})
        self.assertEqual(p['more'], {'ms': 'open-possession', 'text': f'Details {RSAQUO}'})
        self.assertEqual(p['hero'], {'a': '52%', 'b': '40%', 'sub': 'Contested 8%', 'lead': 'A', 'segs': ['52.4', '8.1', '39.5'], 'empty': False})
        r = rows(p['rows'])
        self.assertEqual(list(r), ['won', 'high', 'spells', 'mean', 'sustained', 'longest', 'tilt'])
        self.assertEqual(values(p['rows']), {'won': ('40', '44'), 'high': ('6', '9'), 'spells': ('150', '120'), 'mean': ('6.3 s', '4.2 s'),
                                             'sustained': ('12', '2'), 'longest': ('31.9 s', '20.1 s'), 'tilt': ('29%', '71%')})
        self.assertEqual(r['won']['sub'], f'confirmed 10 {DOT} 7')
        self.assertEqual(r['high']['label'], 'Ball won in the attacking third')
        self.assertEqual([r[k]['lead'] for k in r], ['B', 'B', 'A', 'A', 'A', 'A', 'B'])
        self.assertEqual(r['won']['bar'], {'a': '0.48', 'b': '0.52', 'colours': ['#aa0000', '#0000bb'], 'empty': False})
        self.assertEqual(r['tilt']['sub'], 'share of the possession in a final third')
        self.assertEqual(r['won']['aria'], 'Ball won: Reds 40, Team B 44')
        self.assertEqual((r['longest']['a']['go'], r['longest']['b']['go']), ('watch-longest', 'watch-longest'))
        self.assertEqual((r['longest']['a']['title'], r['longest']['b']['title']), ('From 10:00: watch it', 'From 02:55: watch it'))
        self.assertIsNone(r['won']['a']['go'])
        self.assertEqual(p['foot'], f'50:00 of play {DOT} the tracking resolved 46% of it; the rest is estimated from the play around it.')
        maps = p['maps']
        self.assertEqual([m['team'] for m in maps], ['A', 'B'])
        self.assertEqual(maps[0]['zones'], ['20%', '50%', '30%'], 'the attacking third at the top')
        self.assertEqual(maps[0]['label'], 'Reds, where it had the ball: Attacking third 20%, Middle third 50%, Own third 30%')
        self.assertEqual(maps[1]['zones'], ['35%', '45%', '20%'])
        self.assertIn('Where they had the ball', p['mid']['text'])

    def test_possession_by_15_minutes(self):
        f = self.first['poss']['flow']
        self.assertEqual((f['periods'], f['none'], f['pins'], f['ht']), (6, 1, 3, 1), 'one period without enough play, the three goals pinned, the halves apart')
        self.assertEqual(f['minutes'], ["0'", "15'", "30'", "45'+", "45'", "60'", "75'", "90'+"])
        self.assertEqual(f['label'], f"Possession by 15 minutes, Reds to Team B: 0'{NDASH}15' 57 to 36; 15'{NDASH}30' 50 to 41; 30'{NDASH}45'+ 48 to 42; "
                                     f"45'{NDASH}60' 55 to 37; 75'{NDASH}90'+ 52 to 40")

    def test_attacking_rows_agree_with_the_attacking_list(self):
        a = self.first['att']
        self.assertIsNone(a['state'])
        self.assertEqual(values(a['rows']), {'shots': ('3', '2'), 'target': ('2', '2'), 'box': ('1', '1'), 'corners': ('1', '2'), 'third': ('2', '2'),
                                             'boxIn': ('1', '1'), 'check': ('1', '1'), 'accuracy': ('67%', '100%'), 'off': ('1', '0'),
                                             'blocked': ('0', '0')},
                         'a likely shot counts, a possible one only when marked a shot; possible shots to check apart')
        r = rows(a['rows'])
        self.assertEqual((r['check']['muted'], r['check']['neutral'], r['check']['lead']), (True, True, ''))
        self.assertEqual(r['check']['sub'], 'not in the counts until you mark them')
        self.assertEqual((r['shots']['lead'], r['target']['lead'], r['corners']['lead']), ('A', '', 'B'))
        self.assertEqual(a['foot'], 'Counts are of what the camera and the tracker saw: the ball was tracked for 66% of the time in play, so the real numbers can be higher.')
        self.assertEqual(a['more'], {'ms': 'open-attacking', 'text': f'Details {RSAQUO}'})

    def test_a_shot_whose_end_was_not_seen_has_its_own_row(self):
        unseen = dict(ANALYSIS, shots=ANALYSIS['shots']+[shot(600.0, 'A', 'likely', 'unclear', 86.0, 1.0, True)])
        out = run({'routes': routes(att=[dict(ATT, analysis=unseen)])})[0]
        v = values(out['first']['att']['rows'])
        self.assertEqual(v['unclear'], ('1', '0'))
        self.assertEqual(int(v['shots'][0]), sum(int(v[k][0]) for k in ('target', 'off', 'blocked', 'unclear')), 'the outcomes add up to the shots')
        self.assertEqual(rows(out['first']['att']['rows'])['unclear']['lead'], '', 'neither team leads it')
        self.assertNotIn('unclear', values(self.first['att']['rows']), 'every end seen: no row')

    def test_the_shot_maps(self):
        maps = self.first['att']['maps']
        self.assertEqual([m['team'] for m in maps], ['A', 'B'])
        self.assertEqual(maps[0]['shots'], ['saved', 'goal', 'off-target'], 'the counted shots only, in time order')
        self.assertEqual(maps[0]['caption'], '3 shots')
        self.assertEqual(maps[0]['buttons'], 3, 'each shot opens its clip')
        self.assertEqual(maps[0]['lanes'], [['1', '2'], ['0.18', '0'], ['0.18', '0']], 'entries into the final third by channel')
        self.assertEqual(maps[1]['shots'], ['goal'])
        self.assertEqual(maps[1]['caption'], '2 shots (1 not on the map: the strike was not seen)')
        self.assertEqual(maps[1]['lanes'], [['0.18', '0'], ['1', '1'], ['1', '1']])
        self.assertEqual(maps[0]['label'], 'Reds: 3 counted shots and the entries into the final third by channel')
        self.assertIn('Shots and entries', self.first['att']['mid']['text'])

    def test_the_team_shape(self):
        s = self.first['shape']
        self.assertIsNone(s['state'])
        self.assertFalse(s['wait'])
        f = rows(s['forms'])
        self.assertEqual(list(f), ['f-defence', 'f-attack'])
        self.assertEqual((f['f-defence']['label'], f['f-attack']['label']), ('Formation out of possession', 'Formation in possession'))
        self.assertEqual((f['f-defence']['a'], f['f-defence']['b']), ({'text': '4-4-2', 'note': 'rough', 'go': None, 'title': ''},
                                                                      {'text': '4-4-2 / 3-5-2', 'note': 'ambiguous', 'go': None, 'title': ''}))
        self.assertEqual((f['f-attack']['a']['text'], f['f-attack']['a']['note'], f['f-attack']['b']['text'], f['f-attack']['b']['note']),
                         ('4-3-3', '', '4-2-3-1', 'likely'))
        self.assertEqual((f['f-defence']['kind'], f['f-defence']['lead'], f['f-defence']['bar']), ('text', '', None))
        maps = s['maps']
        self.assertEqual([m['caption'] for m in maps], [f'Reds {DOT} 4-4-2 {DOT} rough', f'Team B {DOT} 4-4-2 {DOT} ambiguous {DOT} place on the pitch not measured'],
                         "the team's name leads (shown where the two pitches stack, on a narrow screen)")
        a = maps[0]
        self.assertEqual(a['roles'], ['LB', 'LCB', 'RCB', 'RB', 'LM', 'LCM', 'RCM', 'RM', 'LCF', 'RCF'])
        self.assertEqual(a['numbers'], ['4', '5', '8', '11', '9', '10'],
                         'a player under the dot he held most only (A-04: LB not RCB); under 35% of the time or no number: none')
        self.assertEqual(a['label'], 'Reds, 4-4-2: LB number 4, LCB number 5, RCB, RB, LM, LCM number 8, RCM, RM number 11, LCF number 9, RCF number 10')
        self.assertEqual((a['backline'], a['links']), (1, 3), 'the back line of a placed shape, each line linked')
        self.assertEqual(a['viewBox'], '-3 31.6 74 64', 'framed on the team: 64 m of the length around its average')
        self.assertIn('ms-form', a['cls'])
        self.assertEqual(maps[1]['backline'], 0, 'no back line drawn for a shape not placed on the pitch')
        self.assertEqual(s['mid']['buttons'], [{'phase': 'defence', 'text': 'Out of possession', 'pressed': 'true', 'disabled': False},
                                               {'phase': 'attack', 'text': 'In possession', 'pressed': 'false', 'disabled': False}])
        self.assertIn('The dashed line is the back line.', s['mid']['text'])
        r = rows(s['rows'])
        self.assertEqual(list(r), ['line', 'width', 'depth'])
        line = r['line']
        self.assertEqual((line['kind'], line['neutral'], line['bar']), ('gauge', True, None))
        self.assertEqual((line['a']['text'], line['a']['note'], line['b']['text'], line['b']['note']), ('33.4 m', '', '25.0 m', 'measured 4% of the time'))
        self.assertEqual(line['extra'], ['Defensive lines: Reds 33.4 m from its goal, Team B 25.0 m from its goal'])
        self.assertEqual((r['width']['a']['text'], r['width']['b']['text'], r['width']['sub']), ('38.2 m', '41.0 m', 'average, touchline to touchline'))
        self.assertEqual((r['depth']['a']['text'], r['depth']['b']['text'], r['depth']['sub']), (NDASH, '33.0 m', 'not enough of the team in view'),
                         "Team A's length rests on 5% of the match: a dash, not a guess")
        self.assertEqual(s['foot'], 'Average shapes and positions over the range, from the players the camera saw; a shape whose place on the pitch '
                                    'was not measured is drawn around the centre spot.')
        self.assertEqual(s['more'], {'ms': 'open-shape', 'text': f'Details {RSAQUO}'})


@unittest.skipUnless(NODE, 'needs node to run matchstats.js')
class Range(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run({'steps': [{'do': 'range', 'value': 'half:1', 'name': 'second'}, {'do': 'phase', 'value': 'attack', 'name': 'attack'},
                                 {'do': 'range', 'value': 'match', 'name': 'back'}, {'do': 'range', 'value': 'half:0', 'name': 'firstHalf'}]})[0]

    def test_a_half_switches_every_figure(self):
        s = self.out['second']
        h = s['head']
        self.assertEqual(h['when'], f'HT 1{NDASH}1{SEP}Second half {DOT} 48:20{NDASH}95:00')
        self.assertEqual(h['range'], [['match', 'Match', 'false'], ['half:0', '1st half', 'false'], ['half:1', '2nd half', 'true']])
        self.assertEqual([[g['out'] for g in side] for side in h['goals']], [[True], [True, False]], 'the goals of the other half dimmed')
        self.assertEqual(h['result'], f'1{NDASH}2', 'the score stays the match score')
        p = s['poss']
        self.assertEqual(p['hero'], {'a': NDASH, 'b': NDASH, 'sub': 'Not enough in-play time to estimate possession', 'lead': '', 'segs': ['0', '0', '0'], 'empty': True},
                         'a half with too little play: dashes, not a guess')
        self.assertIsNone(p['chip'])
        self.assertEqual(values(p['rows']), {'won': ('20', '19'), 'high': ('4', '5'), 'spells': ('70', '60'), 'mean': ('5.5 s', '4.4 s'),
                                             'sustained': ('4', '1'), 'longest': (NDASH, '12.5 s')})
        self.assertEqual((rows(p['rows'])['longest']['a']['go'], rows(p['rows'])['longest']['b']['go']), (None, 'watch-longest'))
        self.assertIsNone(p['maps'], 'no thirds for this half')
        self.assertIsNone(p['foot'])
        self.assertEqual((p['flow']['periods'], p['flow']['none'], p['flow']['pins'], p['flow']['ht']), (3, 1, 1, 0), "the half's periods and goals only")
        self.assertEqual(values(s['att']['rows']), {'shots': ('1', '1'), 'target': ('0', '1'), 'box': ('0', '0'), 'corners': ('0', '2'), 'third': ('0', '2'),
                                                    'boxIn': ('0', '1'), 'check': ('1', '1'), 'accuracy': ('0%', '100%'), 'off': ('1', '0'),
                                                    'blocked': ('0', '0')})
        self.assertEqual([m['shots'] for m in s['att']['maps']], [['off-target'], []])
        self.assertEqual(s['att']['maps'][1]['caption'], '1 shot (1 not on the map: the strike was not seen)')
        sh = s['shape']
        self.assertEqual(rows(sh['forms'])['f-defence']['a']['text'], '4-5-1')
        self.assertEqual(rows(sh['forms'])['f-defence']['a']['note'], '')
        r = rows(sh['rows'])
        self.assertEqual((r['line']['a']['text'], r['line']['b']['text']), ('31.0 m', NDASH))
        self.assertEqual(r['line']['extra'], ['Defensive lines: Reds 31.0 m from its goal, Team B ' + NDASH + ' from its goal'])
        self.assertEqual((r['width']['a']['text'], r['width']['b']['text']), ('36.0 m', NDASH),
                         'B: 12% of the half but under 5 minutes of reliable time')
        self.assertEqual((r['depth']['a']['text'], r['depth']['b']['text'], r['depth']['sub']), ('30.0 m', '30.0 m', 'average, back to front'))

    def test_the_team_shape_is_asked_for_the_half_and_kept(self):
        asked = self.out['last']['asked']
        self.assertEqual(asked.count('/api/possession2'), 1, 'the halves come with the match estimate')
        self.assertEqual(asked.count('/api/attacking'), 1)
        for team in 'AB':
            self.assertEqual(asked.count(SHAPE_URL.format(team)), 1, 'back to the match: the report already shown is kept')
            self.assertEqual(asked.count(SHAPE_URL.format(team) + '&t0=2900&t1=5700'), 1)
            self.assertEqual(asked.count(SHAPE_URL.format(team) + '&t0=0&t1=2830'), 1)
        self.assertEqual(self.out['back']['head']['range'][0], ['match', 'Match', 'true'])
        self.assertEqual(values(self.out['back']['poss']['rows'])['won'], ('40', '44'))
        first = self.out['firstHalf']
        self.assertEqual(first['poss']['hero']['a'], '60%')
        self.assertEqual(first['poss']['chip'], {'text': 'Solid estimate', 'level': 'solid'})
        self.assertEqual(rows(first['poss']['rows'])['won']['sub'], f'confirmed 5 {DOT} 3')
        self.assertEqual([[g['out'] for g in side] for side in first['head']['goals']], [[False], [False, True]])

    def test_the_phase_switch(self):
        s = self.out['attack']['shape']
        self.assertEqual(self.out['attack']['phase'], 'attack')
        self.assertEqual([m['caption'] for m in s['maps']], [f'Reds {DOT} 4-3-3', f'Team B {DOT} 4-2-3-1 {DOT} likely {DOT} place on the pitch not measured'])
        self.assertEqual([b['pressed'] for b in s['mid']['buttons']], ['false', 'true'])
        self.assertEqual(s['maps'][0]['numbers'], ['4', '8', '9'])
        self.assertEqual(self.out['back']['phase'], 'attack', 'the phase chosen stays across the range')


@unittest.skipUnless(NODE, 'needs node to run matchstats.js')
class Clips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run({'steps': [{'do': 'goal', 'team': 'B', 'k': 0, 'name': 'goal'}, {'do': 'nav', 'd': 1}, {'do': 'nav', 'd': 1},
                                 {'do': 'nav', 'd': 1, 'name': 'goals'}, {'do': 'back', 'name': 'back'},
                                 {'do': 'click', 'ms': 'watch-longest', 'k': 0}, {'do': 'nav', 'd': 1, 'name': 'spell'},
                                 {'do': 'shot', 'team': 'A', 'k': 1}, {'do': 'nav', 'd': -1}, {'do': 'shot', 'team': 'B', 'k': 0, 'key': 'Enter', 'name': 'shots'},
                                 {'do': 'click', 'ms': 'open-shape'}, {'do': 'click', 'ms': 'open-possession'}, {'do': 'click', 'ms': 'open-attacking', 'name': 'details'}]},
                      {'noWatch': True, 'noShow': True, 'noOpen': True})
        cls.watch, cls.plain = cls.out

    def test_a_goal_opens_the_moment_player_and_steps_through_the_goals(self):
        w = self.watch['goals']['watched']
        self.assertEqual([x['moment'] for x in w], ['goal-1000.00', 'goal-2760.00', 'goal-3500.00'])
        g = w[0]
        self.assertEqual((g['window'], g['seek'], g['time'], g['view'], g['start'], g['focus']),
                         ({'t0': 988.0, 't1': 1004.0, 'key': 1000.0}, 1000.0, 1000.0, 'tracking', 'leadup', []))
        self.assertEqual(g['chip'], {'title': f'Goal {DOT} Team B', 'finding': f"17' {DOT} 0{NDASH}1", 'badge': 'Goal', 'kind': 'positive', 'when': '16:40',
                                     'team': 'Team B', 'counter': '1 of 3', 'prev': False, 'next': True, 'note': '', 'details': []})
        self.assertEqual(g['back'], {'label': 'Match stats', 'title': 'Back to the match stats', 'go': 'function'})
        self.assertEqual((w[1]['chip']['title'], w[1]['chip']['finding'], w[1]['chip']['counter']), (f'Goal {DOT} Reds', f"45+2' {DOT} 1{NDASH}1", '2 of 3'))
        self.assertEqual((w[2]['chip']['finding'], w[2]['chip']['next']), (f"56' {DOT} 1{NDASH}2", False))
        self.assertEqual(self.watch['goals']['navs'], [True, True, False], 'Next past the last goal does nothing')
        self.assertEqual((self.watch['back']['backs'], self.watch['back']['shown']), ([True], 1), 'Back shows Match stats again')

    def test_the_longest_spell(self):
        w = self.watch['spell']['watched'][-1]
        self.assertEqual(w['moment'], 'spell-A-600.00')
        self.assertEqual(w['window'], {'t0': 600.0, 't1': 631.9, 'key': 600.0})
        self.assertEqual((w['chip']['title'], w['chip']['finding'], w['chip']['counter'], w['chip']['badge']),
                         (f'Longest spell {DOT} Reds', '31.9 s on the ball', '', 'Possession'))
        self.assertEqual(self.watch['spell']['navs'][-1], False, 'one spell: nothing to step to')

    def test_a_shot_on_the_map(self):
        w = self.watch['shots']['watched'][-3:]
        self.assertEqual([x['moment'] for x in w], ['shot-2758.00', 'shot-500.00', 'shot-998.00'])
        self.assertEqual(w[0]['window'], {'t0': 2752.0, 't1': 2762.0, 'key': 2758.0})
        self.assertEqual((w[0]['chip']['title'], w[0]['chip']['counter'], w[0]['chip']['badge']), (f'Goal {DOT} Reds', '2 of 3', 'Shot'))
        self.assertEqual(w[0]['chip']['details'], [['Shot by', 'Player 9'], ['Seen', 'Seen evidence.']])
        self.assertTrue(w[0]['chip']['finding'].startswith('Goal'))
        self.assertEqual((w[1]['chip']['title'], w[1]['chip']['counter']), (f'Shot {DOT} Reds', '1 of 3'), 'Previous steps through the shots on that map')
        self.assertEqual((w[2]['chip']['title'], w[2]['chip']['counter']), (f'Goal {DOT} Team B', '1 of 2'), 'Enter opens a shot too; the unplaced goal counted')

    def test_details_open_the_full_category(self):
        self.assertEqual(self.watch['details']['opened'], ['team', 'possession', 'attacking'])

    def test_without_a_moment_player(self):
        first = self.plain['first']
        self.assertEqual({g['tag'] for side in first['head']['goals'] for g in side}, {'SPAN'})
        self.assertEqual(first['head']['goals'][1][0]['title'], 'Goal at 16:40 in the video')
        longest = rows(first['poss']['rows'])['longest']
        self.assertEqual((longest['a']['go'], longest['b']['go']), (None, None))
        self.assertEqual([m['buttons'] for m in first['att']['maps']], [0, 0])
        self.assertEqual([first[k]['more'] for k in ('poss', 'att', 'shape')], [None, None, None], 'no Details without the categories to open')


@unittest.skipUnless(NODE, 'needs node to run matchstats.js')
class States(unittest.TestCase):
    def test_a_segment_run(self):
        seg_poss = dict(POSS, estimate=dict(POSS['estimate'], halves=[], periods=[]), record={'t0': 100.0, 't1': 280.0})
        no_phase = {t: report(t, None, None, agg(38.0, .5, 90.0), agg(30.0, .5, 90.0), 30.0, .9, t0=100.0, t1=280.0, phases=NO_PHASES,
                              periods=[{'label': '4-4-2', 't0': 100.0, 't1': 200.0}, {'label': '4-3-3' if t == 'A' else '4-4-2', 't0': 200.0, 't1': 230.0},
                                       {'label': '4-3-3' if t == 'A' else '3-5-2', 't0': 230.0, 't1': 245.0}])
                    for t in 'AB'}
        out = run({'result': {'frames': []}, 'match': None, 'run': 'run 7/x', 'intel': INTEL,
                   'routes': {'/api/possession2?run=run%207%2Fx': [seg_poss], SHAPE_URL.format('A'): [no_phase['A']], SHAPE_URL.format('B'): [no_phase['B']]}})[0]
        f = out['first']
        self.assertEqual(sorted(f['asked']), sorted(['/api/possession2?run=run%207%2Fx', SHAPE_URL.format('A'), SHAPE_URL.format('B')]),
                         'the run by name; attacking play is a full match only')
        self.assertEqual(f['att']['state']['text'], 'Shots, corners and entries are worked out over a full match: open one (Analyze full match on the home page) to see them.')
        self.assertFalse(f['att']['body'])
        h = f['head']
        self.assertEqual((h['result'], h['vs'], h['resultLabel']), ('vs', True, 'No score: a segment of the match'))
        self.assertEqual(h['goals'], [[], []], 'no match state: no goals')
        self.assertEqual(h['when'], f'Analysed segment {DOT} 01:40{NDASH}04:40')
        self.assertIsNone(h['range'], 'no halves in a segment')
        self.assertEqual(values(f['poss']['rows'])['won'], ('40', '44'))
        self.assertIsNone(f['poss']['flow'])
        forms = f['shape']['forms']
        self.assertEqual([(r['key'], r['label'], r['sub'], r['a']['text'], r['b']['text']) for r in forms],
                         [('f-main', 'Formation', 'the one held longest', '4-4-2', '4-4-2')])
        self.assertEqual(forms[0]['title'], 'With and without the ball needs a full match.')
        self.assertIsNone(f['shape']['maps'])
        self.assertEqual(values(f['shape']['rows'])['width'], ('38.0 m', '38.0 m'), 'a short range needs half of it reliable: 90 s of 180 s')

    def test_missing_then_building_then_ready(self):
        out = run({'hold': True, 'routes': routes(poss=[{'state': 'missing'}], att=[{'state': 'building', 'progress': .25, 'stage': 'finding the shots'}, ATT]),
                   'posts': [{'state': 'building', 'progress': .4, 'stage': 'reading the ball'}],
                   'steps': [{'do': 'click', 'ms': 'build', 'name': 'posted'}, {'do': 'routes', 'routes': ROUTES}, {'do': 'release', 'name': 'ready'}]})[0]
        f = out['first']
        p = f['poss']['state']
        self.assertEqual(p['ms'], ['missing', 'build'])
        self.assertEqual(p['buttons'], [{'ms': 'build', 'text': 'Work out possession', 'disabled': False}])
        self.assertIn('Possession has not been worked out for this match yet.', p['text'])
        self.assertFalse(f['poss']['body'])
        a = f['att']['state']
        self.assertEqual((a['ms'], a['progress']), (['building'], [.25]))
        self.assertIn('Working out attacking play', a['text'])
        self.assertIn('Finding the shots.', a['text'])
        self.assertIn('25%', a['text'])
        self.assertTrue(f['shape']['body'], 'the other sections are shown meanwhile')
        posted = out['posted']
        self.assertEqual(posted['posted'], [{'url': '/api/possession2/build', 'body': {'match': 'm1'}}])
        self.assertEqual((posted['poss']['state']['ms'], posted['poss']['state']['progress']), (['building'], [.4]))
        self.assertIn('Reading the ball.', posted['poss']['state']['text'])
        ready = out['ready']
        self.assertIsNone(ready['poss']['state'])
        self.assertIsNone(ready['att']['state'])
        self.assertEqual(ready['poss']['hero']['a'], '52%')
        self.assertEqual(values(ready['att']['rows'])['shots'], ('3', '2'))
        self.assertEqual(ready['asked'].count('/api/possession2'), 2)
        self.assertEqual(ready['asked'].count('/api/attacking'), 2)
        self.assertEqual(out['held'], 0)

    def test_errors_say_why_with_try_again(self):
        out = run({'routes': routes(poss=[{'state': 'error', 'error': 'the ball track is missing'}], att=[{'__error': 'Server error 500'}],
                                    shapeA=[{'error': 'no tracking for team A'}, SHAPE_A]),
                   'posts': [POSS],
                   'steps': [{'do': 'click', 'ms': 'retry', 'k': 0, 'name': 'poss'}, {'do': 'click', 'ms': 'retry', 'k': 1, 'name': 'shape'}]})[0]
        f = out['first']
        self.assertEqual(f['poss']['state']['text'], 'The ball track is missing.Try again')
        self.assertEqual(f['poss']['state']['ms'], ['error', 'retry'])
        self.assertEqual(f['att']['state']['text'], 'Attacking play is not shown. NOT FOUND /api/attacking.Try again'.replace('NOT FOUND /api/attacking', 'Server error 500'))
        self.assertEqual(f['shape']['state']['text'], 'No tracking for team A.Try again')
        self.assertFalse(f['shape']['body'])
        self.assertEqual(out['poss']['posted'], [{'url': '/api/possession2/build', 'body': {'match': 'm1'}}], 'in a full match Try again starts the build again')
        self.assertIsNone(out['poss']['poss']['state'])
        self.assertEqual(out['poss']['poss']['hero']['a'], '52%')
        self.assertIsNone(out['shape']['shape']['state'])
        self.assertEqual(out['shape']['asked'].count(SHAPE_URL.format('A')), 2, 'Try again asks for the team shape again')
        self.assertEqual(rows(out['shape']['shape']['forms'])['f-defence']['a']['text'], '4-4-2')

    def test_answers_this_page_cannot_read(self):
        out = run({'routes': routes(poss=[{'state': 'ready', 'estimate': {}}], att=[{'state': 'ready', 'analysis': {'shots': 'no'}}], shapeB=[{'formation': {}}])},
                  {'routes': routes(att=[{'state': 'weird'}])})
        f = out[0]['first']
        self.assertIn('Possession is not shown here: the server sent no possession estimate for this run', f['poss']['state']['text'])
        self.assertIn('Attacking play is not shown. The server sent an analysis this page cannot read.', f['att']['state']['text'])
        self.assertIn('The team shape is not shown. The server sent a report this page cannot read.', f['shape']['state']['text'])
        self.assertIn('Attacking play is not shown. The server answered "weird".', out[1]['first']['att']['state']['text'])

    def test_formations_wait_for_the_matchs_possession(self):
        wait = {t: report(t, None, None, agg(38.0, .5, 900.0), agg(30.0, .5, 900.0), 30.0, .9, phases=WAITING) for t in 'AB'}
        out = run({'hold': True, 'routes': routes(shapeA=[wait['A'], SHAPE_A], shapeB=[wait['B'], SHAPE_B]), 'steps': [{'do': 'release', 'name': 'ready'}]})[0]
        f = out['first']['shape']
        forms = rows(f['forms'])
        self.assertEqual([(forms[k]['a']['text'], forms[k]['b']['text'], forms[k]['sub']) for k in ('f-defence', 'f-attack')],
                         [(ELLIPSIS, ELLIPSIS, "waiting for the match's possession")] * 2)
        self.assertIsNone(f['maps'])
        self.assertTrue(f['foot'].startswith("The formations with and without the ball are worked out from the match's possession, which is being worked out now"))
        self.assertEqual(out['first']['asked'].count(SHAPE_URL.format('A')), 1)
        r = out['ready']
        self.assertEqual(r['asked'].count(SHAPE_URL.format('A')), 2, 'asked again while possession is worked out')
        self.assertEqual(rows(r['shape']['forms'])['f-defence']['a']['text'], '4-4-2')
        self.assertEqual(len(r['shape']['maps']), 2)
        self.assertEqual(out['held'], 0, 'no more asking once they came')

    def test_no_result(self):
        out = run({'result': None, 'match': None})[0]
        self.assertEqual(out['first']['empty'], 'Match stats appear here after a run: open a full match from the home page, or analyse a segment.')
        self.assertFalse(out['first']['board'])
        self.assertEqual(out['first']['asked'], [])

    def test_the_score_and_the_colours_follow(self):
        later = dict(INTEL, events=INTEL['events'] + [goal(5000.0, 'A', 'g6')])
        out = run({'steps': [{'do': 'intel', 'intel': later, 'name': 'goal'}, {'do': 'colour', 'colours': {'A': '#00ff00'}, 'name': 'colour'}]})[0]
        h = out['goal']['head']
        self.assertEqual((h['result'], h['resultLabel']), (f'2{NDASH}2', 'Score: Reds 2, Team B 2'))
        self.assertEqual([g['text'] for g in h['goals'][0]], ["45+2'", "81'"])
        self.assertEqual(out['goal']['poss']['flow']['pins'], 4, 'the new goal pinned too')
        c = out['colour']
        self.assertEqual(c['head']['crests'], ['#00ff00', '#0000bb'])
        self.assertEqual(rows(c['poss']['rows'])['won']['bar']['colours'], ['#00ff00', '#0000bb'])
        self.assertEqual(out['goal']['asked'], out['first']['asked'], 'nothing asked again for a new goal or a colour')

    def test_a_new_load_drops_what_was_shown(self):
        out = run({'steps': [{'do': 'range', 'value': 'half:1'}, {'do': 'load', 'name': 'again'}]})[0]
        a = out['again']
        self.assertEqual(a['filter'], 'match')
        self.assertEqual(a['asked'].count('/api/possession2'), 2, 'the server is asked again for the new result')
        self.assertEqual(a['head']['range'][0], ['match', 'Match', 'true'])


@unittest.skipUnless(NODE, 'needs node to run matchstats.js')
class Helpers(unittest.TestCase):
    def test_the_helpers(self):
        out = node(r"""
require(%s);
const M = globalThis.MatchStats, H = [{t0: 0, t1: 2830}, {t0: 2900, t1: 5700}];
const goals = M.goalsOf({events: [{type: 'GOAL', team: 'B', t: 3500, id: 'g3'}, {type: 'GOAL', team: 'A', t: 2760, id: 7}, {type: 'GOAL', team: 'B', t: 1000, id: 'g1'},
                                  {type: 'GOAL', team: 'B', t: 4000, id: 'x', status: 'removed'}, {type: 'GOAL', team: null, t: 4100, id: 'y'},
                                  {type: 'GOAL', team: 'A', t: null, id: 'z'}, {type: 'SHOT', team: 'A', t: 10, id: 's'}, null]});
const roles = [{role: 'LB', player: {display: 'A-04', share: .6}}, {role: 'RCB', player: {display: 'A-04', share: .4}}, {role: 'RB', player: {display: 'A-05', share: .34}},
               {role: 'LM', player: {display: 'A-07', share: .35}}, {role: 'CF', player: {display: 'B-?', share: .9}}, {role: 'CM'}];
process.stdout.write(JSON.stringify({
  split: [M.split(3, 1), M.split(0, 0), M.split(-1, 2), M.split(null, 5)],
  leader: [M.leader(1, 2), M.leader(2, 1), M.leader(1, 1), M.leader(null, 1)],
  goals, score: [M.scoreOf(goals), M.scoreOf(goals, 2900), M.goalsOf(null)],
  minutes: [M.minuteText(1000, H), M.minuteText(2760, H), M.minuteText(2899.5, H), M.minuteText(3500, H), M.minuteText(6100, H), M.minuteText(130, [], 100),
            M.minuteText(null, H), M.minuteText(200, [{t0: 0, t1: 2000}])],
  clocked: [M.clockHalves(H, {t: 1539.7, minute: 29}, {joinedInProgress: [0]}), M.clockHalves(H, null, {joinedInProgress: [0]}), M.clockHalves(H, null, null)]
    .map((hs) => [M.minuteText(1539.7, hs), M.minuteText(2342.1, hs), M.minuteText(3500, hs)]),
  names: [M.teamName({A: {label: 'Team A (white)', kit: 'white'}}, 'A'), M.teamName(null, 'B'), M.teamName({B: {label: 'Blues', kit: 'blue'}}, 'B')],
  numbers: ['A-04', 'B-10', 'B-?', null, 'Player 7'].map(M.numberOf),
  numbered: [...M.numbered(roles)].map(([q, n]) => [q.role, n]),
  avg: [M.avgEnough({mean: 30, reliableShare: .1, reliableSeconds: 300}, {t0: 0, t1: 5400}), M.avgEnough({mean: 30, reliableShare: .09, reliableSeconds: 600}, {t0: 0, t1: 5400}),
        M.avgEnough({mean: 30, reliableShare: .5, reliableSeconds: 299}, {t0: 0, t1: 5400}), M.avgEnough({mean: 30, reliableShare: .5, reliableSeconds: 100}, {t0: 0, t1: 180}),
        M.avgEnough({mean: 30, reliableShare: .2}, {t0: 0, t1: 5400}), M.avgEnough({mean: null, reliableShare: .5, reliableSeconds: 900}, {t0: 0, t1: 5400}),
        M.avgEnough(null, null)],
  percent: [M.percent(0.3), M.percent(99.7), M.percent(57.04), M.percent(null), M.percent(0)],
  pair: [M.pair(29.4), M.pair(0.2), M.pair(99.8), M.pair(50)],
  brief: [M.brief(6.34), M.brief(59.94), M.brief(59.96), M.brief(125), M.brief(null)]}));
""" % json.dumps(JS))
        self.assertEqual(out['split'], [{'a': .75, 'b': .25}, {'a': 0, 'b': 0}, {'a': 0, 'b': 1}, {'a': 0, 'b': 1}])
        self.assertEqual(out['leader'], ['B', 'A', None, None])
        self.assertEqual(out['goals'], [{'t': 1000, 'team': 'B', 'id': 'g1'}, {'t': 2760, 'team': 'A', 'id': '7'}, {'t': 3500, 'team': 'B', 'id': 'g3'}],
                         'in time order; removed, teamless or timeless goals left out')
        self.assertEqual(out['score'], [{'A': 1, 'B': 2}, {'A': 1, 'B': 1}, []])
        self.assertEqual(out['minutes'], ["17'", "45+2'", "46'", "56'", "90+9'", "1'", '', "4'"],
                         'the second half from 45 (a second early still counts), added time past 45 minutes of a half')
        self.assertEqual(out['clocked'], [["29'", "42'", "56'"], ['25:39 (video)', '39:02 (video)', "56'"], ["26'", "40'", "56'"]],
                         "the coach's match clock sets the half's minutes; joined in progress without it, the video time")
        self.assertEqual(out['names'], [{'name': 'Team A', 'kit': 'white', 'label': 'Team A (white)'}, {'name': 'Team B', 'kit': None, 'label': 'Team B'},
                                        {'name': 'Blues', 'kit': 'blue', 'label': 'Blues'}])
        self.assertEqual(out['numbers'], ['4', '10', '', '', '7'])
        self.assertEqual(out['numbered'], [['LB', '4'], ['LM', '7']], 'a player under his main role only; 35% of the time at least')
        self.assertEqual(out['avg'], [True, False, False, True, True, False, False])
        self.assertEqual(out['percent'], ['<1%', '>99%', '57%', NDASH, '0%'])
        self.assertEqual(out['pair'], [['29%', '71%'], ['<1%', '>99%'], ['>99%', '<1%'], ['50%', '50%']])
        self.assertEqual(out['brief'], ['6.3 s', '59.9 s', '1:00', '2:05', NDASH])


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
        self.assertIn('<div class="tabs an-cats" role="tablist" aria-label="Analytics category"><button type="button" data-cat="stats" class="active" role="tab" '
                      'aria-selected="true">Match stats</button><button type="button" data-cat="player" role="tab" aria-selected="false">Player</button>', p,
                      'the first category, chosen when the page opens')
        self.assertIn('<div class="ps at" id="atDash" role="region" aria-label="Attacking play" hidden></div>'
                      '<div class="ms" id="msDash" role="region" aria-label="Match stats"></div></div></section>', p)
        self.assertIn('<div class="an-grid" hidden>', p, "the player and team tools start hidden behind Match stats")
        self.assertRegex(p, r'<script src="/attacking.js"></script>\s*<script src="/matchstats.js"></script>', 'after attacking.js, whose tally() it uses')
        self.assertIn('#msDash[hidden],.ms [hidden]{display:none!important}', p)
        self.assertIn('.ms-map.ms-form svg{max-width:330px;overflow:hidden;border-radius:4px}.ms-map-team{display:none;', p,
                      'a formation framed on its team is clipped to its box; its team name hidden while the pitches face each other')
        self.assertIn('.ms-hero{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:8px 10px}.ms-hero-label{font-size:11px;letter-spacing:.12em}'
                      '.ms-map.ms-form{grid-column:1/-1}.ms-map-team{display:inline}}', p, 'on a narrow screen: the hero fits, the formations stack, named')
        self.assertIn('.ms-bar i,.ms-bar3 i,.ms-zone,.ms-body{animation:none!important;transition:none!important}', p, 'no gliding bars with reduced motion')
        self.assertNotIn('innerHTML', self.js, 'labels and reasons are never parsed as HTML')
        self.assertTrue(all(ord(c) < 128 for c in self.js), 'the file is ASCII (typographic characters as escapes)')

    def test_the_wiring(self):
        src = self.src
        line = next(l for l in src.split('\n') if l.startswith('const matchStats=(()=>{try{return MatchStats.create('))
        for part in ("root:$('msDash')", 'api:path=>api(path)', 'post:(path,body)=>api(path,body)', 'run:()=>resultRun',
                     'match:()=>(window.matchMode&&window.matchMode.id)||null',
                     'intel:()=>(window.matchMode&&window.FullMatch&&FullMatch.intel&&FullMatch.intel.state&&FullMatch.intel.state.ready)||null',
                     'board:tactical', "colourInputs:[$('teamAColour'),$('teamBColour')]", 'watch:ev=>watchMoment(ev)',
                     "show:()=>{views.show('analytics');analyticsCats.set('stats');}", 'open:c=>analyticsCats.set(c)'):
            self.assertIn(part, line)
        self.assertIn('return {load(){},setActive(){},intelChanged(){}};', line, 'a stand-in when the script is missing or throws')
        self.assertLess(src.index('const attackingStats='), src.index('const matchStats='))
        self.assertLess(src.index('const matchStats='), src.index('const analyticsCats='))
        self.assertIn("let cat='stats';", src)
        self.assertIn("if(grid)grid.hidden=cat!=='player'&&cat!=='team';$('msDash').hidden=cat!=='stats';", src)
        self.assertIn("attackingStats.setActive(cat==='attacking');matchStats.setActive(cat==='stats');", src)
        self.assertIn("})();\nanalyticsCats.set('stats');", src, 'the page opens on Match stats')
        self.assertIn('attackingStats.load(null,info);matchStats.load(null,info);', src)
        self.assertIn('attackingStats.load(data,info);matchStats.load(data,info);', src)

    @unittest.skipUnless(NODE, 'needs node to check the scripts')
    def test_the_scripts_parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'page.js')
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(self.src)
            for script in (path, JS, MATCH_JS):
                done = subprocess.run([NODE, '--check', script], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)

    @unittest.skipUnless(NODE, 'needs node to run the page script')
    def test_the_category_switch(self):
        line = next(l for l in self.src.split('\n') if l.startswith('const analyticsCats=(()=>{'))
        script = r"""
const calls = [];
const mk = (attrs) => Object.assign({hidden: false, dataset: {}, attrs: {}, cls: new Set(), listeners: {},
  classList: {toggle(c, on) { on ? this.owner.cls.add(c) : this.owner.cls.delete(c); }}, setAttribute(k, v) { this.attrs[k] = v; },
  addEventListener(t, f) { this.listeners[t] = f; }}, attrs);
const own = (e) => { e.classList.owner = e; return e; };
const buttons = ['stats', 'player', 'team', 'possession', 'attacking'].map((c) => own(mk({dataset: {cat: c}})));
const tabs = ['player', 'team'].map((c) => own(mk({dataset: {catTabs: c}}))), bars = ['player', 'team', 'possession', 'attacking'].map((c) => own(mk({dataset: {catBar: c}})));
const grid = own(mk({})), els = {analyticsPanel: own(mk({})), psDash: own(mk({hidden: true})), atDash: own(mk({hidden: true})), msDash: own(mk({}))};
const document = {querySelectorAll: (q) => q.includes('.an-cats') ? buttons : q.includes('data-cat-tabs') ? tabs : bars, querySelector: () => grid};
const $ = (id) => els[id];
const analytics = {setPaused: (v) => calls.push('paused ' + v)}, teamShape = {setActive: (v) => calls.push('team ' + v)};
const possessionStats = {setActive: (v) => calls.push('possession ' + v)}, attackingStats = {setActive: (v) => calls.push('attacking ' + v)};
const matchStats = {setActive: (v) => calls.push('stats ' + v)};
const setTimeout = (f) => f(), fitStage = () => calls.push('fit');
LINE
const out = {first: analyticsCats.get()};
for (const c of ['stats', 'player', 'team', 'possession', 'nonsense']) {
  calls.length = 0;
  buttons.find((b) => b.dataset.cat === c) ? buttons.find((b) => b.dataset.cat === c).listeners.click() : analyticsCats.set(c);
  out[c] = {cat: analyticsCats.get(), calls: calls.slice(), grid: grid.hidden, ms: els.msDash.hidden, ps: els.psDash.hidden, at: els.atDash.hidden,
            bars: bars.map((b) => b.hidden), tabs: tabs.map((b) => b.hidden), selected: buttons.map((b) => b.attrs['aria-selected']), mode: [...els.analyticsPanel.cls].sort()};
}
process.stdout.write(JSON.stringify(out));
""".replace('LINE', line)
        out = node(script)
        self.assertEqual(out['first'], 'stats')
        self.assertEqual(out['stats'], {'cat': 'stats', 'calls': ['paused true', 'team false', 'possession false', 'attacking false', 'stats true', 'fit'],
                                        'grid': True, 'ms': False, 'ps': True, 'at': True, 'bars': [True, True, True, True], 'tabs': [True, True],
                                        'selected': ['true', 'false', 'false', 'false', 'false'], 'mode': ['stats-mode']})
        self.assertEqual(out['player']['calls'], ['paused false', 'team false', 'possession false', 'attacking false', 'stats false', 'fit'])
        self.assertEqual((out['player']['grid'], out['player']['ms'], out['player']['mode']), (False, True, []))
        self.assertEqual((out['team']['grid'], out['team']['ms'], out['team']['mode']), (False, True, ['team-mode']))
        self.assertEqual((out['possession']['grid'], out['possession']['ms'], out['possession']['ps']), (True, True, False))
        self.assertEqual(out['nonsense']['cat'], 'stats', 'anything else: Match stats')

    @unittest.skipUnless(NODE, 'needs node to run the page script')
    def test_a_failing_script_never_stops_the_page(self):
        line = next(l for l in self.src.split('\n') if l.startswith('const matchStats=(()=>{'))
        script = r"""
const out = [];
for (const kind of ['missing', 'throws', 'works']) {
  const els = {}, $ = (id) => els[id] || (els[id] = {id, textContent: ''});
  const asked = [], api = (path, body) => { asked.push([path, body === undefined ? null : body]); return null; }, tactical = {}, resultRun = 'run1';
  const window = {matchMode: null}, FullMatch = {intel: {state: {ready: {events: []}}}};
  const calls = [], views = {show: (v) => calls.push('show ' + v)}, analyticsCats = {set: (c) => calls.push('cat ' + c)};
  const watchMoment = (ev) => { calls.push('watch ' + ev.moment); return 'shown'; };
  const console = {error: () => {}};
  let options = null;
  const MatchStats = kind === 'missing' ? undefined : {create: (o) => { if (kind === 'throws') throw new Error('boom'); options = o; return {load() {}, setActive() {}, intelChanged() {}, real: true}; }};
  LINE
  matchStats.load(null, {}); matchStats.setActive(true); matchStats.intelChanged();
  const entry = {kind, real: !!matchStats.real, message: els.msDash ? els.msDash.textContent : ''};
  if (options) {
    options.api('/api/possession2'); options.post('/api/attacking/build', {match: 'm1'});
    entry.run = options.run(); entry.match = [options.match()]; entry.intel = [options.intel()];
    window.matchMode = {id: 'm1'}; entry.match.push(options.match()); entry.intel.push(options.intel());
    window.FullMatch = FullMatch; entry.intel.push(options.intel());
    entry.watch = options.watch({moment: 'goal-1'}); options.show(); options.open('possession');
    entry.calls = calls; entry.asked = asked; entry.board = options.board === tactical; entry.root = options.root.id; entry.inputs = options.colourInputs.map((r) => r.id);
  }
  out.push(entry);
}
process.stdout.write(JSON.stringify(out));
""".replace('LINE', line)
        out = node(script)
        self.assertEqual([o['real'] for o in out], [False, False, True], 'missing or throwing: a stand-in that does nothing')
        self.assertIn('Match stats could not be loaded (boom); the other views are unaffected.', out[1]['message'])
        w = out[2]
        self.assertEqual(w['asked'], [['/api/possession2', None], ['/api/attacking/build', {'match': 'm1'}]])
        self.assertEqual((w['run'], w['match'], w['intel']), ('run1', [None, 'm1'], [None, None, {'events': []}]),
                         "the match state's events only in a full match")
        self.assertEqual(w['watch'], 'shown')
        self.assertEqual(w['calls'], ['watch goal-1', 'show analytics', 'cat stats', 'cat possession'])
        self.assertEqual((w['board'], w['root'], w['inputs']), (True, 'msDash', ['teamAColour', 'teamBColour']))

    def test_match_js_loads_the_board_and_redraws_the_score(self):
        m = self.match
        self.assertIn("function statsBoard() { try { return typeof matchStats !== 'undefined' && matchStats ? matchStats : null; } catch (e) { return null; } }", m)
        self.assertIn("['ball possession', statsPanel()], ['attacking', attackPanel()], ['match stats', statsBoard()]]) {", m)
        self.assertIn('for (const panel of [analytics, teamShape, coaching, possession, statsPanel(), attackPanel(), statsBoard()]) {', m)
        self.assertRegex(m, r"const board = statsBoard\(\);[^\n]*\n\s*if \(board && typeof board.intelChanged === 'function'\) \{ try \{ board.intelChanged\(\); \}",
                         'the score follows the match state')

    def test_the_server_serves_the_script(self):
        self.assertIn("@app.get('/matchstats.js')\n    def matchstats_script():\n        return send_file(ROOT/'matchstats.js', mimetype='application/javascript')", self.server)


if __name__ == '__main__':
    unittest.main()
