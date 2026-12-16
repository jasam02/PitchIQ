"""Goal Analysis 2.0 (soccer/moments/goal_review.py, goal_actions.py) on synthetic scenes (moments_synth.Scene): team A
attacks right and scores, team B concedes; every scene is built so the tracked ball and players show exactly one thing.

Technical errors (and what must NOT be called one):
 1. a clearly underhit back-pass: heading for the keeper, slowed to walking pace, taken short of him: TECHNICAL
 2. an accurate back-pass into pressure: it reaches the keeper, who is then dispossessed: no error of the passer, the
    keeper's loss UNDETERMINED (the duel is not visible)
 3. an overhit pass: ran past its target within reach and was taken well beyond him: TECHNICAL
 4. an inaccurate pass towards nobody: the target is unknown: UNDETERMINED, never 'underhit'
 5. a pass intercepted by an opponent who read it (already moving, the ball still fast): UNDETERMINED for the passer, a
    success for the interceptor
 6. a poor first touch: the ball ran away from the receiver with nobody at it: TECHNICAL, on the receiver
 7. a miscontrolled defensive ball under pressure: TECHNICAL, on the defender
 8. a correct pass followed by a team-mate's error: the error is the team-mate's, never the passer's
 9. the ball lost where the action is not visible: UNDETERMINED cause, no error named
10. a false ball detection near an opponent: no interception, no error
plus MIXED: a short, slow back-pass into a covered lane while another option was open (both parts explained).
Positive actions: a through ball (SUCCESSFUL_TACTICAL_ACTION, passer and runner), a run beyond the line, no overlap
claimed (not measured), team-wide positives in the findings but never a pause, an interception by the attacker who
read it, a good defensive interception by the conceding team acknowledged, an organised defence beaten (no blame,
credit the attack) with a scoring positive among the pauses.
The window (20 s, the 15-20 setting, an earlier goal's stoppage trimmed, a stoppage's actions not read, a possible
stoppage read and labelled, a penalty's two parts), the key-moment selection (at most four, chronological, distinct,
the pause on a real frame, a scoring positive) and the coach corrections (validated, merged, kept apart, never in the
generated review).

Run:  python -m unittest test_goal_review        (from this directory)
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import moments_synth as ms  # noqa: E402
from soccer.moments import goal_review as grv  # noqa: E402
from soccer.moments import goal_story as gst  # noqa: E402
from soccer.moments import language as lg  # noqa: E402
from test_goal_breakdown import loose_ball_scene, organised_scene  # noqa: E402
from test_moments_goals import analyse, change, counter_attack, match_state, penalty_scene, rec2  # noqa: E402

NEG = ('TECHNICAL_EXECUTION_ERROR', 'TACTICAL_DECISION_ERROR', 'TACTICAL_ORGANIZATION_ERROR', 'MIXED')


def ball_path(s, t0, t1, p0, p1, ease=False):
    """The ball tracked from pitch point p0 at t0 to p1 at t1 (straight; ease: losing its pace to a stop at p1)."""
    a, b = s.k(t0), s.k(t1)
    for i in range(a, b+1):
        u = (i-a)/max(1, b-a)
        w = 1-(1-u)**2 if ease else u
        s.ball[i] = [p0[0]+(p1[0]-p0[0])*w, p0[1]+(p1[1]-p0[1])*w]
        s.ball_state[i] = 1


def strike(s, pid, t0, t_goal):
    """pid runs at B's goal with the ball from t0 and strikes it in just before t_goal."""
    s.move(pid, t0, t_goal-.6, 99, 0)
    s.ball_with(pid, t0, t_goal-.4)
    k = s.k(t_goal-.4)
    s.ball[k:s.k(t_goal+1.5)] = [105.5, 34.0]
    s.ball_state[k:s.k(t_goal+1.5)] = 1


def keep_box_defended(s, b):
    """B's right back inside B's penalty area, away from the play: a scene is never a penalty's layout."""
    s.place(b['RB'], ms.T0, 8, -14)                # pitch (97, 20)


def run_review(s, goal_t, record, band='intermediate', timeline=None, window_s=grv.WINDOW_S):
    (g,), data = analyse(s, match_state([(goal_t, 'A')], timeline), record)
    names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {})
    st = gst.Story(g)
    R = grv.Review(g, st, names, lg.clock, band, 5, window_s)
    return R, R.record(), data


def ident(s, pid):
    return s.people[pid]['id']


def cands(R, **kw):
    return [c for c in R.cands if all(c.get(k) == v for k, v in kw.items())]


# ---------------------------------------------------------------- the scenes
def back_pass_scene(kind='underhit'):
    """B's left centre-back (A's 83 m) plays back towards his keeper (A's 103 m) at 30 s; A's left striker takes it.
    underhit: the ball loses its pace and stops short, the striker 6 m to the side at the release; covered: the same,
    the striker standing in the lane 5 m from the passer (and B's right centre-back open); accurate: it reaches the keeper,
    who is dispossessed by the striker at 32.6 s."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    cb, gk, st9 = b['LCB'], b['GK'], a['LS']
    s.place(cb, 10, 22, 0)                    # B's coordinates: 22 m from B's goal = A's 83 m, the middle
    s.place(gk, 10, 2, 0)
    s.ball_with(cb, 20, 30.0)
    ids = {'cb': ident(s, cb), 'gk': ident(s, gk), 'st': ident(s, st9)}
    if kind == 'accurate':
        s.place(st9, 10, 90, -6)
        ball_path(s, 30.0, 31.4, (83.6, 34.0), (102.4, 34.0), ease=True)
        s.ball_with(gk, 31.4, 32.6, offset=(-.6, 0.0))
        s.move(st9, 30.0, 32.0, 101.8, -.5)            # at the keeper, 1.3 m from him, by 32 s
        s.move(st9, 32.6, 33.2, 99, -4)
        s.ball_with(st9, 32.6, 34.0)
        strike(s, st9, 34.0, 35.4)
        record = rec2([(10, 32.5, 'B', ids['gk']), (32.6, 37, 'A', ids['st'])],
                      [change('B', 'A', 32.5, 32.8, lost_by=ids['gk'], won_by=ids['st'])])
        return s, record, ids, 35.4
    if kind == 'covered':
        s.place(st9, 10, 88.5, -.5)            # in the lane, 5.5 m from the passer
        ball_path(s, 30.0, 31.2, (83.6, 34.0), (89.1, 34.5), ease=True)
        s.ball_with(st9, 31.2, 32.0)
    else:
        s.place(st9, 10, 90, -6)               # 6 m to the side of the lane
        ball_path(s, 30.0, 31.2, (83.6, 34.0), (94.0, 34.3), ease=True)
        s.move(st9, 30.0, 31.2, 93.4, -.3)
        s.ball_with(st9, 31.2, 32.0)
    strike(s, st9, 32.0, 35.0)
    record = rec2([(10, 30.2, 'B', ids['cb']), (31.0, 37, 'A', ids['st'])],
                  [change('B', 'A', 30.2, 31.0, lost_by=ids['cb'], won_by=ids['st'])])
    return s, record, ids, 35.0


def pass_scene(kind):
    """B's left centre-back (A's 83 m, the middle) passes at 30 s:
    overhit: towards B's right centre-back, the ball running 2.5 m past him and taken 7 m beyond him by A's right striker;
    nowhere: towards the near touchline where no B player is, taken by A's left midfielder;
    read: to B's right centre-back, A's right striker already running into the lane takes it 60% of the way, the ball fast."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    cb, rcb = b['LCB'], b['RCB']
    s.place(cb, 10, 22, 0)
    s.ball_with(cb, 20, 30.0)
    ids = {'cb': ident(s, cb), 'rcb': ident(s, rcb)}
    if kind == 'overhit':
        s.place(rcb, 10, 105-77.1, -9.1)       # pitch (77.1, 24.9): 2.5 m off the ball's path
        s.place(b['RM'], 10, 46, -10)          # pitch (59, 24): out of the ball's line
        taker = a['RS']
        s.place(taker, 10, 69.4, 12.0)        # pitch (69.4, 22.0)
        ball_path(s, 30.0, 31.2, (83.6, 34.0), (70.0, 22.0))
    elif kind == 'nowhere':
        taker = a['LM']
        s.place(taker, 10, 83.0, -18.0)       # pitch (83, 52): towards the camera's touchline
        ball_path(s, 30.0, 31.2, (83.6, 34.0), (83.6, 52.0))
    else:   # read
        s.place(rcb, 10, 30, -8)              # pitch (75, 26)
        taker = a['RS']
        s.place(taker, 10, 74.5, 1.0)         # pitch (74.5, 33), 5.5 m off the lane
        s.move(taker, 29.4, 30.8, 78.0, 4.6)  # running into the lane: at the release about 3.6 m/s
        ball_path(s, 30.0, 30.8, (83.6, 34.0), (78.6, 29.4))
    t_rec = 31.2 if kind != 'read' else 30.8
    s.ball_with(taker, t_rec, 32.0)
    strike(s, taker, 32.0, 37.0)
    ids['taker'] = ident(s, taker)
    record = rec2([(10, 30.2, 'B', ids['cb']), (t_rec, 39, 'A', ids['taker'])],
                  [change('B', 'A', 30.2, t_rec, lost_by=ids['cb'], won_by=ids['taker'])])
    return s, record, ids, 37.0


def touch_scene(pressed=False):
    """B's left centre-back passes to B's right centre-back (A's 75 m) at 30 s; he receives it at 30.8 s, and from 31.2 s
    the ball runs 6 m away from him with nobody at it; A's right striker collects it at 32.4 s and scores.
    pressed: an A striker 3 m from the receiver (on the other side), and the play deep in B's half."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    cb, rcb, taker = b['LCB'], b['RCB'], a['RS']
    s.place(cb, 10, 22, 0)
    s.place(rcb, 10, 30, -8)                  # pitch (75, 26)
    s.place(taker, 10, 64.0, 14.0)            # pitch (64, 20)
    if pressed:
        s.place(a['LS'], 10, 76.5, 5.5)       # pitch (76.5, 28.5): 2.9 m from the receiver, away from the roll
    s.ball_with(cb, 20, 30.0)
    ball_path(s, 30.0, 30.8, (83.6, 34.0), (75.6, 26.0))
    s.ball_with(rcb, 30.8, 31.2)
    ball_path(s, 31.2, 32.4, (75.6, 26.0), (70.0, 21.6), ease=True)
    s.move(taker, 31.6, 32.4, 69.4, 12.4)
    s.ball_with(taker, 32.4, 33.0)
    strike(s, taker, 33.0, 38.0)
    ids = {'cb': ident(s, cb), 'rcb': ident(s, rcb), 'taker': ident(s, taker)}
    record = rec2([(10, 31.2, 'B', ids['rcb']), (32.4, 40, 'A', ids['taker'])],
                  [change('B', 'A', 31.2, 32.4, lost_by=ids['rcb'], won_by=ids['taker'])])
    return s, record, ids, 38.0


def unseen_scene():
    """B's left centre-back has the ball until 29.6 s; the ball is not tracked until A's left striker has it at 31.6 s."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    cb, st9 = b['LCB'], a['LS']
    s.place(cb, 10, 22, 0)
    s.place(st9, 10, 86, 0)                   # 2.4 m from him: near, but the ball is not seen
    s.ball_with(cb, 20, 29.6)
    s.move(st9, 30.0, 31.6, 88, 4)
    s.ball_with(st9, 31.6, 32.4)
    strike(s, st9, 32.4, 36.0)
    ids = {'cb': ident(s, cb), 'st': ident(s, st9)}
    record = rec2([(10, 30.0, 'B', ids['cb']), (31.4, 38, 'A', ids['st'])],
                  [change('B', 'A', 30.0, 31.4, lost_by=ids['cb'], won_by=ids['st'])])
    return s, record, ids, 36.0


def false_ball_scene():
    """B's left centre-back keeps the ball from 20 s to 31 s, except one false detection at 28 s at the feet of A's left
    midfielder 25 m away; then A's left striker dispossesses him (a duel) at 31 s and scores."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    cb, lm, st9 = b['LCB'], a['LM'], a['LS']
    s.place(cb, 10, 22, 0)
    s.place(lm, 10, 70, -14)                  # pitch (70, 48)
    s.place(st9, 10, 81.8, -.6)               # 1.2 m from the passer
    s.ball_with(cb, 20, 31.0)
    k = s.k(28.0)
    s.ball[k] = [70.6, 48.0]
    s.move(st9, 31.0, 31.6, 80, -3)
    s.ball_with(st9, 31.0, 32.0, offset=(-.6, 0.0))
    strike(s, st9, 32.0, 36.0)
    ids = {'cb': ident(s, cb), 'st': ident(s, st9), 'lm': ident(s, lm)}
    record = rec2([(10, 31.0, 'B', ids['cb']), (31.0, 38, 'A', ids['st'])],
                  [change('B', 'A', 30.9, 31.0, lost_by=ids['cb'], won_by=ids['st'])])
    return s, record, ids, 36.0


def through_ball_scene():
    """A's left central midfielder (A's 60 m) plays the ball at 30 s past B's centre-backs (A's 75 m) and a midfielder into
    the run of A's left striker, who started at A's 72 m running at about 6 m/s and receives it at A's 86 m."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    cm, st9 = a['LCM'], a['LS']
    s.place(cm, 10, 60, 0)
    s.place(b['LCM'], 10, 105-61, -7)          # pitch (61, 27): between the passer and the receiver, off the path
    s.place(st9, 10, 72, 3)
    s.move(st9, 29.0, 31.4, 86, 0)
    s.ball_with(cm, 20, 30.0)
    ball_path(s, 30.0, 31.4, (60.6, 34.0), (86.6, 34.0))
    s.ball_with(st9, 31.4, 32.0)
    strike(s, st9, 32.0, 34.4)
    ids = {'cm': ident(s, cm), 'st': ident(s, st9)}
    record = rec2([(10, 20, 'B', None), (20, 36, 'A', ids['cm'])], [change('B', 'A', 19.8, 20.0, won_by=ids['cm'])])
    return s, record, ids, 34.4


def defended_once_scene():
    """A's right central midfielder passes at 26 s; B's left central midfielder intercepts it (A's 65 m) and keeps it
    until A's left central midfielder wins it back in a duel at 27.8 s and scores."""
    s = ms.Scene(50, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    keep_box_defended(s, b)
    rcm, lcm, blcm = a['RCM'], a['LCM'], b['LCM']
    s.place(rcm, 10, 55, 4)                    # pitch (55, 30)
    s.place(blcm, 10, 105-65, -2)              # pitch (65, 32)
    s.place(lcm, 10, 63.5, -1.0)               # pitch (63.5, 35): 3.4 m from him
    s.ball_with(rcm, 20, 26.0)
    ball_path(s, 26.0, 26.8, (55.6, 30.0), (64.4, 32.0))
    s.ball_with(blcm, 26.8, 27.6, offset=(-.6, 0.0))
    s.move(lcm, 26.8, 27.6, 64.0, 1.0)         # pitch (64, 33): 1.4 m from him
    s.ball_with(lcm, 27.8, 28.4)
    s.move(lcm, 27.8, 28.4, 68, -4)
    strike(s, lcm, 28.4, 34.0)
    ids = {'rcm': ident(s, rcm), 'lcm': ident(s, lcm), 'blcm': ident(s, blcm)}
    record = rec2([(10, 26.6, 'A', ids['rcm']), (26.8, 27.7, 'B', ids['blcm']), (27.8, 36, 'A', ids['lcm'])],
                  [change('A', 'B', 26.6, 26.8, lost_by=ids['rcm'], won_by=ids['blcm']),
                   change('B', 'A', 27.7, 27.8, lost_by=ids['blcm'], won_by=ids['lcm'])])
    return s, record, ids, 34.0


# ---------------------------------------------------------------- technical errors
class TechnicalErrorTests(unittest.TestCase):
    def test_1_an_underhit_back_pass_is_a_technical_execution_error(self):
        s, record, ids, goal = back_pass_scene('underhit')
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='interception', side='conceding')
        self.assertEqual(len(c), 1, [(x['type'], x['category']) for x in R.cands])
        c = c[0]
        self.assertEqual(c['category'], 'TECHNICAL_EXECUTION_ERROR', c['components'])
        self.assertIn('Back-pass did not reach its target', c['title'])
        self.assertEqual([data.people[i]['id'] for i in c['players']], [ids['cb']])
        self.assertIn('heading for', c['observed'])                      # the intended receiver: named from the facts
        self.assertTrue(any(x['kind'] == 'technical' for x in c['components']))
        km = [m for m in rv['keyMoments'] if m['type'] == 'interception']
        self.assertTrue(km, [m['type'] for m in rv['keyMoments']])
        self.assertEqual(km[0]['classification'], 'TECHNICAL_EXECUTION_ERROR')
        self.assertIn(ids['cb'], km[0]['primaryPlayers'])
        rings = [e for e in km[0]['annotation']['diagram']['elements'] if e['type'] == 'focus']
        self.assertEqual({e['id']: e['semantic'] for e in rings}[ids['cb']], 'error')
        self.assertEqual({e['id']: e['semantic'] for e in rings}[ids['st']], 'good')

    def test_2_an_accurate_back_pass_into_pressure_blames_no_pass(self):
        s, record, ids, goal = back_pass_scene('accurate')
        R, rv, data = run_review(s, goal, record)
        events = [(e['type'], data.people[e['actor']]['id']) for e in R.actions.events if e['actor'] is not None]
        self.assertIn(('back_pass', ids['cb']), events)
        cb = data.index_of[ids['cb']]
        self.assertFalse([c for c in R.cands if cb in c['players'] and c['category'] in NEG])
        lost = cands(R, type='lost_duel')
        self.assertTrue(lost, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(lost[0]['category'], 'UNDETERMINED')
        self.assertIn('not visible', lost[0]['observed'])

    def test_3_an_overhit_pass_is_a_technical_execution_error(self):
        s, record, ids, goal = pass_scene('overhit')
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='interception', side='conceding')
        self.assertEqual(len(c), 1, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(c[0]['category'], 'TECHNICAL_EXECUTION_ERROR', c[0]['facts'])
        self.assertIn('ran past its target', c[0]['title'])

    def test_4_an_inaccurate_pass_to_nobody_is_undetermined(self):
        s, record, ids, goal = pass_scene('nowhere')
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='interception', side='conceding')
        self.assertEqual(len(c), 1, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(c[0]['category'], 'UNDETERMINED')
        self.assertIn('execution or decision uncertain', c[0]['title'])
        self.assertNotIn('underhit', json.dumps(rv).lower())
        self.assertIn('target is unknown', c[0]['components'][0]['text'])

    def test_5_a_pass_read_by_the_opponent_is_not_the_passers_error(self):
        s, record, ids, goal = pass_scene('read')
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='interception', side='conceding')
        self.assertEqual(len(c), 1, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(c[0]['category'], 'UNDETERMINED', c[0]['facts'])
        self.assertIn('already moving', c[0]['components'][0]['text'])
        won = cands(R, type='interception_won', side='scoring')
        self.assertEqual(won[0]['category'], 'SUCCESSFUL_TECHNICAL_ACTION')
        self.assertIn('moving onto it early', won[0]['observed'])

    def test_6_a_poor_first_touch_is_the_receivers_technical_error(self):
        s, record, ids, goal = touch_scene()
        R, rv, data = run_review(s, goal, record)
        lost = cands(R, type='lost_recovery')
        self.assertTrue(lost, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(lost[0]['category'], 'TECHNICAL_EXECUTION_ERROR')
        self.assertEqual([data.people[i]['id'] for i in lost[0]['players']], [ids['rcb']])
        self.assertIn('ran', lost[0]['observed'])

    def test_7_a_miscontrolled_defensive_ball_under_pressure(self):
        s, record, ids, goal = touch_scene(pressed=True)
        R, rv, data = run_review(s, goal, record)
        lost = cands(R, type='lost_recovery')
        self.assertTrue(lost, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(lost[0]['category'], 'TECHNICAL_EXECUTION_ERROR')
        self.assertEqual([data.people[i]['id'] for i in lost[0]['players']], [ids['rcb']])

    def test_8_a_correct_pass_followed_by_a_team_mates_error_blames_the_team_mate(self):
        s, record, ids, goal = touch_scene()
        R, rv, data = run_review(s, goal, record)
        cb = data.index_of[ids['cb']]
        lost = ('interception', 'lost_recovery', 'lost_duel', 'possession_lost', 'loose_ball_lost')
        self.assertFalse([c for c in R.cands if cb in c['players'] and c['type'] in lost])   # the loss is not the passer's
        passes = [e for e in R.actions.events if e['type'] in ('pass', 'back_pass', 'line_break')]
        self.assertTrue(passes)
        self.assertEqual(data.people[passes[0]['actor']]['id'], ids['cb'])

    def test_9_a_loss_not_seen_is_undetermined_and_names_no_error(self):
        s, record, ids, goal = unseen_scene()
        R, rv, data = run_review(s, goal, record)
        lost = cands(R, type='possession_lost')
        self.assertTrue(lost, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(lost[0]['category'], 'UNDETERMINED')
        self.assertEqual(lost[0]['role'], 'cause')
        self.assertFalse([c for c in R.cands if c['side'] == 'conceding' and c['category'] in ('TECHNICAL_EXECUTION_ERROR', 'TACTICAL_DECISION_ERROR', 'MIXED')])

    def test_10_a_false_ball_detection_makes_no_interception(self):
        s, record, ids, goal = false_ball_scene()
        R, rv, data = run_review(s, goal, record)
        self.assertFalse([e for e in R.actions.events if e['type'] == 'interception'])
        self.assertFalse(cands(R, type='interception'))
        lm = data.index_of[ids['lm']]
        self.assertFalse([e for e in R.actions.events if e['actor'] == lm or e['receiver'] == lm])

    def test_mixed_a_short_back_pass_into_a_covered_lane(self):
        s, record, ids, goal = back_pass_scene('covered')
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='interception', side='conceding')
        self.assertEqual(len(c), 1, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(c[0]['category'], 'MIXED', c[0]['facts'])
        kinds = [x['kind'] for x in c[0]['components']]
        self.assertIn('technical', kinds)
        self.assertIn('tactical', kinds)
        km = [m for m in rv['keyMoments'] if m['type'] == 'interception']
        self.assertEqual(km[0]['classification'], 'MIXED')
        # counted once in the findings (not as two independent mistakes)
        self.assertEqual(len([f for f in rv['improvementFindings'] if f['type'] == 'interception']), 1)


# ---------------------------------------------------------------- positive actions
class PositiveActionTests(unittest.TestCase):
    def test_1_a_through_ball_is_a_successful_tactical_action_with_passer_and_runner(self):
        s, record, ids, goal = through_ball_scene()
        R, rv, data = run_review(s, goal, record)
        c = cands(R, type='through_ball')
        self.assertEqual(len(c), 1, [(e['type'], e['facts']) for e in R.actions.events])
        self.assertEqual(c[0]['category'], 'SUCCESSFUL_TACTICAL_ACTION')
        self.assertEqual([data.people[i]['id'] for i in c[0]['players']], [ids['cm'], ids['st']])
        km = [m for m in rv['keyMoments'] if m['type'] == 'through_ball']
        self.assertTrue(km, [m['type'] for m in rv['keyMoments']])
        self.assertEqual(km[0]['role'], 'decisive')
        els = km[0]['annotation']['diagram']['elements']
        self.assertTrue([e for e in els if e['type'] == 'relation' and e.get('semantic') == 'lane'])     # the passing line
        self.assertTrue([e for e in els if e['type'] == 'arrow' and e.get('semantic') == 'observed'])  # the run
        self.assertLessEqual(abs(km[0]['t']-30.0), .21)                                             # at the release

    def test_2_a_run_beyond_the_line_is_a_successful_tactical_action(self):
        s, record, pid = counter_attack()
        R, rv, data = run_review(s, 47.0, record)
        runs = cands(R, type='run_beyond')
        self.assertTrue(runs, [c['type'] for c in R.cands])
        self.assertEqual(runs[0]['category'], 'SUCCESSFUL_TACTICAL_ACTION')

    def test_3_no_overlap_is_claimed_and_the_audit_says_what_is_measured(self):
        s, record, pid = counter_attack()
        R, rv, data = run_review(s, 47.0, record)
        self.assertNotIn('overlap', json.dumps(rv).lower())
        audit = {a['action']: a for a in rv['audit']}
        self.assertEqual(set(audit), {'pass', 'back_pass', 'through_ball', 'line_break', 'cross', 'shot', 'interception',
                                      'tackle', 'clearance', 'first_touch', 'recovery', 'goal'})
        self.assertEqual(audit['first_touch']['status'], 'not measured')
        self.assertEqual(audit['tackle']['status'], 'partly')

    def test_4_team_wide_positives_are_findings_never_pauses(self):
        s, record, pid = counter_attack()
        R, rv, data = run_review(s, 47.0, record)
        self.assertIn('quick_transition', [f['type'] for f in rv['positiveFindings']])
        self.assertNotIn('quick_transition', [m['type'] for m in rv['keyMoments']])

    def test_5_the_attacker_reading_a_pass_is_credited(self):
        s, record, ids, goal = pass_scene('read')
        R, rv, data = run_review(s, goal, record)
        self.assertIn('interception_won', [f['type'] for f in rv['positiveFindings'] if f['side'] == 'scoring'])

    def test_6_a_good_defensive_interception_despite_the_goal_is_acknowledged(self):
        s, record, ids, goal = defended_once_scene()
        R, rv, data = run_review(s, goal, record)
        good = [f for f in rv['positiveFindings'] if f['side'] == 'conceding']
        self.assertTrue(good, [(c['type'], c['side'], c['category']) for c in R.cands])
        self.assertEqual(good[0]['players'], [ids['blcm']])
        self.assertIn('Good:', rv['summary']['conceding'])

    def test_7_an_organised_defence_beaten_blames_nobody(self):
        s, record = organised_scene()
        R, rv, data = run_review(s, 47.0, record)
        self.assertIn('No clear defensive error was measured', rv['summary']['conceding'])
        self.assertFalse([m for m in rv['keyMoments'] if m['side'] == 'conceding' and m['classification'] in NEG])

    def test_8_good_coordination_without_a_mistake_still_pauses_on_a_scoring_positive(self):
        s, record = organised_scene()
        R, rv, data = run_review(s, 47.0, record)
        self.assertTrue([m for m in rv['keyMoments'] if m['side'] == 'scoring' and m['polarity'] == 'positive'],
                        [(c['type'], c['score']) for c in R.cands])


# ---------------------------------------------------------------- evidence rules found on the CAN-ISL video check
class EvidenceTests(unittest.TestCase):
    def test_one_stray_detection_beside_a_player_is_no_loose_ball_contact(self):
        s, record, ids = loose_ball_scene()
        k0, k1 = s.k(38), s.k(40)
        s.ball_state[k0:k1] = 0                               # the rolling ball not tracked ...
        s.ball[k0:k1] = float('nan')
        kb = s.k(39.0)
        q = s.pos[s.people.index(next(p for p in s.people if p['id'] == ids['b7']))][kb]
        s.ball[kb] = [q[0]+.5, q[1]]                          # ... except one detection beside B's midfielder
        s.ball_state[kb] = 1
        R, rv, data = run_review(s, 47.0, record)
        self.assertFalse(cands(R, type='loose_ball_lost'), [(c['type'], c['players']) for c in R.cands])

    def test_a_loose_ball_lost_with_an_opponent_on_him_is_a_lost_50_50(self):
        s, record, ids = loose_ball_scene()
        a7 = next(i for i, p in enumerate(s.people) if p['id'] == ids['a7'])
        s.place(a7, 37, 105-61-1.2, -1.5)                      # A's midfielder 1.4 m from him when the ball passes
        s.move(a7, 39.2, 40.0, 50, 0)
        R, rv, data = run_review(s, 47.0, record)
        c = cands(R, type='loose_ball_lost')
        self.assertTrue(c, [(x['type'], x['category']) for x in R.cands])
        self.assertEqual(c[0]['category'], 'UNDETERMINED')
        self.assertEqual(c[0]['title'], 'Loose ball lost in a challenge')
        self.assertIn('contested', c[0]['components'][0]['text'])
        self.assertIn('with an opponent on him', c[0]['observed'])
        self.assertNotIn('did not keep it', c[0]['observed'])                 # he was challenged: never 'reached it and lost it'

    def test_a_penalty_whose_ball_was_not_tracked_at_the_player_names_nobody(self):
        s, a, b = penalty_scene()
        s.ball[s.k(24):s.k(26)] = [100.0, 30.0]                # the ball where play stopped, 40 m from the named player
        s.ball_state[s.k(24):s.k(26)] = 1
        taker = s.people[a['LS']]['id']
        record = rec2([(10, 25, 'A', taker)], [change('A', 'B', 25.0, 27.0, lost_by=taker)])
        (g,), data = analyse(s, match_state([(45.8, 'A')]), record)
        names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {})
        R = grv.Review(g, gst.Story(g), names, lg.clock)
        won = cands(R, type='penalty_won')
        self.assertTrue(won)
        self.assertEqual(won[0]['players'], [])
        self.assertIn('not identified', won[0]['observed'])
        self.assertIn('2 s earlier', won[0]['components'][0]['text'])

    def test_no_space_is_claimed_at_a_strike_the_ball_was_not_tracked_at(self):
        s, record, ids, goal = through_ball_scene()
        k = s.k(goal-.4)
        s.ball_state[k-2:k+1] = 0                              # the strike's samples only bridged
        R, rv, data = run_review(s, goal, record)
        self.assertFalse(cands(R, type='space_strike'))
        self.assertFalse(cands(R, type='strike_not_closed'))

    def test_a_defender_backing_off_at_the_carriers_pace_is_not_pressing(self):
        s, record, ids, goal = through_ball_scene()
        pid = {p['id']: i for i, p in enumerate(s.people)}
        back, press = pid['B-04'], pid['B-03']                    # B's right and left centre-backs
        s.place(back, ms.T0, 16, 0)                                # pitch (89, 34): 2.4 m ahead of the ball when he sets off ...
        s.move(back, 32.0, 33.8, 3, 0)                             # ... backing off at his pace (13 m in 1.8 s) towards B's goal
        s.place(press, ms.T0, 10, 4)                               # pitch (95, 38)
        s.move(press, 32.0, 33.0, 12, 1)                           # running at the carrier
        R, rv, data = run_review(s, goal, record)
        self.assertFalse(R._closing(back, 33.0, 'B'))
        self.assertTrue(R._closing(press, 33.0, 'B'))

    def test_no_pass_between_the_lines_when_the_ball_was_hardly_seen_on_its_way(self):
        s, record, ids, goal = through_ball_scene()
        s.ball_state[s.k(30.2):s.k(31.2)] = 0                  # seen at the release and the reception only
        R, rv, data = run_review(s, goal, record)
        self.assertFalse(cands(R, type='through_ball') + cands(R, type='line_break'))


# ---------------------------------------------------------------- the window
class WindowTests(unittest.TestCase):
    def test_twenty_seconds_by_default_and_the_setting_between_15_and_20(self):
        s, record, ids, goal = through_ball_scene()
        R, rv, data = run_review(s, goal, record)
        self.assertAlmostEqual(rv['window']['end']-rv['window']['t0'], 20.0, places=1)
        self.assertEqual(rv['windowSeconds'], 20.0)
        self.assertEqual((grv.clamp_window(10), grv.clamp_window(25), grv.clamp_window(17), grv.clamp_window('x')),
                         (15.0, 20.0, 17.0, 20.0))
        s, record, ids, goal = through_ball_scene()
        R, rv, data = run_review(s, goal, record, window_s=15)
        self.assertAlmostEqual(rv['window']['end']-rv['window']['t0'], 15.0, places=1)
        self.assertLessEqual(rv['window']['t1'], goal+grv.AFTER_S+.5)          # nothing long after the goal

    def test_an_earlier_goals_stoppage_is_trimmed_off(self):
        s, record, ids, goal = through_ball_scene()
        tl = [{'t0': ms.T0, 't1': 22.0, 'state': 'OUT_OF_PLAY', 'why': 'goal, then kick off', 'confidence': 'high'},
              {'t0': 22.0, 't1': ms.T0+120.0, 'state': 'IN_PLAY'}]
        R, rv, data = run_review(s, goal, record, timeline=tl)
        self.assertAlmostEqual(rv['window']['t0'], 22.0, places=2)
        self.assertEqual(rv['window']['trimmed']['state'], 'OUT_OF_PLAY')
        self.assertTrue(any('trimmed' in n for n in rv['notes']))

    def test_a_stoppage_is_labelled_and_its_actions_not_read(self):
        s, record, ids, goal = through_ball_scene()
        tl = [{'t0': ms.T0, 't1': 31.0, 'state': 'OUT_OF_PLAY', 'why': 'throw-in', 'confidence': 'high'},
              {'t0': 31.0, 't1': ms.T0+120.0, 'state': 'IN_PLAY'}]
        R, rv, data = run_review(s, goal, record, timeline=tl)
        self.assertIn('stoppage', [p['kind'] for p in rv['parts']])
        self.assertFalse([e for e in R.actions.events if e['t'] < 31.0])         # the pass at 30 s is inside it

    def test_a_possible_stoppage_is_read_and_labelled(self):
        s, record, ids, goal = through_ball_scene()
        tl = [{'t0': ms.T0, 't1': ms.T0+120.0, 'state': 'POSSIBLE_STOPPAGE', 'why': 'a dead ball, no restart seen',
               'confidence': 'low'}]
        R, rv, data = run_review(s, goal, record, timeline=tl)
        self.assertTrue([e for e in R.actions.events if e['type'] == 'through_ball'])
        self.assertTrue(any('unsure' in p['label'] for p in rv['parts']))
        self.assertTrue(any('unsure' in n for n in rv['notes']))

    def test_a_penalty_has_the_play_that_won_it_and_the_kick(self):
        s, a, b = penalty_scene()
        s.ball[s.k(24):s.k(26)] = [100.0, 30.0]            # the attack stopped in B's penalty area (the foul)
        s.ball_state[s.k(24):s.k(26)] = 1
        taker = s.people[a['LS']]['id']
        record = rec2([(10, 25, 'A', taker)], [change('A', 'B', 25.0, 27.0, lost_by=taker)])
        (g,), data = analyse(s, match_state([(45.8, 'A')]), record)
        self.assertEqual(g.kind, 'penalty')
        names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {})
        rv = grv.review(g, gst.Story(g), names, lg.clock)
        self.assertEqual(rv['state'], 'ready')
        self.assertEqual([p['kind'] for p in rv['parts']][-1], 'kick')
        self.assertEqual(len(rv['replayConfiguration']['segments']), 2)
        self.assertEqual(rv['window']['endKind'], 'foul')


# ---------------------------------------------------------------- the key moments and the record
class SelectionTests(unittest.TestCase):
    def check(self, rv, data):
        km = rv['keyMoments']
        self.assertLessEqual(len(km), grv.KEY_MAX)
        self.assertEqual([m['t'] for m in km], sorted(m['t'] for m in km))
        for a, b in zip(km, km[1:]):
            self.assertGreaterEqual(b['t']-a['t'], grv.DISTINCT_S-.21)
        for m in km:
            self.assertEqual(m['t'], m['annotation']['time'])                    # the pause is a real sample's frame
            self.assertIn(m['classification'], grv.CATEGORIES)
            self.assertIn(m['role'], grv.ROLES)
            for k in ('category', 'title', 'time', 'players', 'what', 'why'):
                self.assertIn(k, m['popup'])
            self.assertTrue(m['popup']['what'])
            self.assertIn(m['evidenceConfidence'], ('high', 'medium', 'low'))
            self.assertIn(m['interpretationConfidence'], ('supported', 'plausible', 'uncertain'))
            self.assertTrue(m['provenance'].get('detector'))
            self.assertTrue(m['annotation']['legend'])
        self.assertEqual([p['id'] for p in rv['replayConfiguration']['pauses']], [m['id'] for m in km])
        for k in ('goalId', 'sourceGoalTimestamp', 'scoringTeam', 'concedingTeam', 'reviewStart', 'reviewEnd', 'coachingLevel',
                  'keyMoments', 'technicalFindings', 'tacticalFindings', 'positiveFindings', 'improvementFindings', 'summary',
                  'replayConfiguration', 'reviewStatus'):
            self.assertIn(k, rv)

    def test_the_selection_and_the_record_on_every_scene(self):
        scenes = [back_pass_scene('underhit'), back_pass_scene('covered'), pass_scene('overhit'), pass_scene('read'),
                  touch_scene(), through_ball_scene(), defended_once_scene()]
        for s, record, ids, goal in scenes:
            R, rv, data = run_review(s, goal, record)
            self.check(rv, data)
        for s, record in (organised_scene(), counter_attack()[:2], loose_ball_scene(all_forward=True)[:2]):
            R, rv, data = run_review(s, 47.0, record)
            self.check(rv, data)

    def test_the_initial_problem_leads_and_the_scoring_teams_win_is_its_other_reading(self):
        s, record, ids = loose_ball_scene()
        R, rv, data = run_review(s, 47.0, record)
        km = rv['keyMoments']
        self.assertEqual(km[0]['type'], 'loose_ball_lost')
        self.assertEqual(km[0]['role'], 'cause')
        self.assertIsNotNone(km[0]['other'])
        self.assertEqual(km[0]['other']['side'], 'scoring')
        self.assertEqual(rv['factors']['primary']['title'], 'Loose ball not won')

    def test_the_bands_change_the_words_not_the_classification(self):
        out = {}
        for band in ('development', 'intermediate', 'advanced'):
            s, record, ids = loose_ball_scene(all_forward=True)
            R, rv, data = run_review(s, 47.0, record, band=band)
            out[band] = rv
        cls = {b: [m['classification'] for m in rv['keyMoments']] for b, rv in out.items()}
        self.assertEqual(cls['development'], cls['advanced'])
        self.assertNotEqual(out['development']['keyMoments'][0]['interpretation'], out['advanced']['keyMoments'][0]['interpretation'])
        self.assertEqual(out['advanced']['coachingLevel']['band'], 'advanced')

    def test_no_text_names_an_assist_or_a_shirt_number(self):
        for s, record, ids, goal in (through_ball_scene(), back_pass_scene('underhit')):
            R, rv, data = run_review(s, goal, record)
            text = json.dumps([rv['keyMoments'], rv['summary']]).lower()
            self.assertNotIn('assist', text)
            self.assertNotIn('shirt', text)


# ---------------------------------------------------------------- coach corrections
class CorrectionTests(unittest.TestCase):
    def setUp(self):
        s, record, ids, goal = back_pass_scene('underhit')
        R, self.rv, data = run_review(s, goal, record)
        self.gid = self.rv['goalId']
        self.mid = self.rv['keyMoments'][0]['id']

    def test_validation(self):
        store = {'version': 1, 'goals': {}}
        bad = [None, {'goalId': 'x', 'action': 'confirm'}, {'goalId': self.gid, 'action': 'explode'},
               {'goalId': self.gid, 'action': 'confirm', 'momentId': 'bogus'},
               {'goalId': self.gid, 'action': 'reclassify', 'momentId': self.mid, 'classification': 'GREAT'},
               {'goalId': self.gid, 'action': 'retime', 'momentId': self.mid, 't': -1},
               {'goalId': self.gid, 'action': 'players', 'momentId': self.mid, 'players': ['a b c']},
               {'goalId': self.gid, 'action': 'text', 'momentId': self.mid, 'text': 'x'*601},
               {'goalId': self.gid, 'action': 'add', 't': 30, 'classification': 'MIXED', 'side': 'nobody', 'title': 'a', 'text': 'b'}]
        for body in bad:
            with self.assertRaises(ValueError, msg=body):
                grv.apply_correction(store, body)

    def test_merge_keeps_the_system_values_and_never_touches_the_review(self):
        before = copy.deepcopy(self.rv)
        store = {'version': 1, 'goals': {}}
        for body in ({'action': 'reclassify', 'momentId': self.mid, 'classification': 'UNDETERMINED'},
                     {'action': 'retime', 'momentId': self.mid, 't': 30.4},
                     {'action': 'text', 'momentId': self.mid, 'title': 'Short back-pass', 'text': 'The coach saw it differently.'},
                     {'action': 'add', 't': 33.0, 'classification': 'SUCCESSFUL_TACTICAL_ACTION', 'side': 'scoring',
                      'title': 'Pressed the keeper', 'text': 'The striker pressed early.'}):
            grv.apply_correction(store, dict(body, goalId=self.gid))
        merged = grv.merge(self.rv, store['goals'][self.gid])
        self.assertEqual(self.rv, before)                                         # the generated review is unchanged
        m = next(x for x in merged['keyMoments'] if x['id'] == self.mid)
        self.assertEqual(m['classification'], 'UNDETERMINED')
        self.assertEqual(m['system']['classification'], before['keyMoments'][0]['classification'])
        self.assertEqual(m['t'], 30.4)
        self.assertEqual(m['popup']['title'], 'Short back-pass')
        self.assertEqual(merged['reviewStatus'], 'reviewed')
        added = [x for x in merged['keyMoments'] if x['source'] == 'coach']
        self.assertEqual(added[0]['id'], 'manual-1')
        self.assertIn('manual-1', [p['id'] for p in merged['replayConfiguration']['pauses']])
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'remove', 'momentId': self.mid})
        merged = grv.merge(self.rv, store['goals'][self.gid])
        self.assertTrue(next(x for x in merged['keyMoments'] if x['id'] == self.mid)['removed'])
        self.assertNotIn(self.mid, [p['id'] for p in merged['replayConfiguration']['pauses']])
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'reset', 'momentId': self.mid})
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'approve'})
        merged = grv.merge(self.rv, store['goals'][self.gid])
        self.assertEqual(next(x for x in merged['keyMoments'] if x['id'] == self.mid)['review']['status'], 'system')
        self.assertEqual(merged['reviewStatus'], 'approved')

    def test_merge_keeps_labels_flags_a_retime_recolours_a_reclassification_and_places_an_addition(self):
        store = {'version': 1, 'goals': {}}
        m0 = self.rv['keyMoments'][0]
        ids = [x['id'] for x in m0['players']]
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'players', 'momentId': self.mid, 'players': ids[:1]})
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'retime', 'momentId': self.mid, 't': m0['t']+.2})
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'reclassify', 'momentId': self.mid,
                                     'classification': 'SUCCESSFUL_TECHNICAL_ACTION'})
        grv.apply_correction(store, {'goalId': self.gid, 'action': 'add', 't': self.rv['reviewStart']-4, 'classification': 'UNDETERMINED',
                                     'side': 'conceding', 'title': 'Earlier', 'text': 'Out of the replay.'})
        merged = grv.merge(self.rv, store['goals'][self.gid])
        m = next(x for x in merged['keyMoments'] if x['id'] == self.mid)
        self.assertEqual(m['popup']['players'], [m0['players'][0]['label']])       # labels, not ids
        self.assertTrue(m['annotationStale'])
        self.assertEqual(m['annotation']['category']['classification'], 'SUCCESSFUL_TECHNICAL_ACTION')
        self.assertNotIn('caution', [x['kind'] for x in m['annotation']['legend']])
        self.assertEqual(m0['annotation']['category']['classification'], 'TECHNICAL_EXECUTION_ERROR')   # the generated one kept
        added = next(x for x in merged['keyMoments'] if x['source'] == 'coach')
        self.assertTrue(added['outsideReplay'])
        self.assertEqual((added['seek'], added['clock']), (added['t'], lg.clock(added['t'])))
        self.assertNotIn(added['id'], [p['id'] for p in merged['replayConfiguration']['pauses']])
        with self.assertRaises(ValueError):
            grv.check_add(self.rv, {'action': 'add', 't': self.rv['reviewStart']-4})
        grv.check_add(self.rv, {'action': 'add', 't': self.rv['reviewStart']+1})
        for mid in (self.mid, 'manual-1'):
            grv.apply_correction(store, {'goalId': self.gid, 'action': 'reset', 'momentId': mid})
        self.assertEqual(store['goals'], {})                                       # nothing left: no empty entry

    def test_an_undetermined_moment_rings_amber_not_red(self):
        s, record, ids, goal = unseen_scene()
        R, rv, data = run_review(s, goal, record)
        for m in rv['keyMoments']:
            if m['classification'] == 'UNDETERMINED':
                sem = {e['semantic'] for e in m['annotation']['diagram']['elements'] if e['type'] == 'focus'}
                self.assertNotIn('error', sem)

    def test_stored_apart_and_merged_into_a_served_report(self):
        with tempfile.TemporaryDirectory() as folder:
            store = grv.correct(folder, {'goalId': self.gid, 'action': 'confirm', 'momentId': self.mid})
            self.assertTrue(os.path.isfile(grv.corrections_path(folder)))
            self.assertEqual(grv.load_corrections(folder), store)
            report = {'goals': {'scored': [{'id': self.gid, 'review': self.rv}], 'conceded': []}}
            served = grv.with_corrections(report, folder)
            self.assertIs(report['goals']['scored'][0]['review'], self.rv)           # the stored report is not changed
            m = served['goals']['scored'][0]['review']['keyMoments'][0]
            self.assertEqual(m['review']['status'], 'confirmed')
            self.assertEqual(grv.with_corrections(report, os.path.join(folder, 'none')), report)


class WonJustBeforeTheGoal(unittest.TestCase):
    """Audit CVP-04: 'Team B's goalkeeper won the ball' 1.5 s before Real Madrid scored (BAR-RMA 40:57) is not listed."""

    def veto(self, **c):
        import types
        me = types.SimpleNamespace(g=types.SimpleNamespace(t_in=100.0))
        return grv.Review._won_just_before(me, c)

    def test_a_win_by_the_conceding_team_just_before_the_goal_is_vetoed(self):
        self.assertTrue(self.veto(side='conceding', t=98.5, type='won_duel'))
        self.assertTrue(self.veto(side='conceding', t=96.0, type='tackle', pointerKey=('action', 'won_ball')))

    def test_earlier_wins_the_scorers_and_other_actions_stay(self):
        self.assertFalse(self.veto(side='conceding', t=90.0, type='won_duel'))          # 10 s before
        self.assertFalse(self.veto(side='scoring', t=98.5, type='won_duel'))
        self.assertFalse(self.veto(side='conceding', t=98.5, type='run_not_tracked'))
        self.assertFalse(self.veto(side='conceding', t=None, type='won_duel'))


class TheSetPieceStartsTheAttack(unittest.TestCase):
    """PSG v Bayern 32:34: a corner taken after 36 s of players walking into the box (read as play by the match state)
    was told as 'the attack that led to the goal'; the scoring team's set piece starts the attack at its kick."""

    def run_start(self, team='A', how='set_piece', corner=True, kick=60.0, seq=None, creation=True, restart=None):
        import types
        r = {'t0': kick-1.0, 't1': kick, 'team': team, 'facts': {'how': how, 'corner': corner}}
        sq = types.SimpleNamespace(restart=r, creation=r if creation else None)
        me = types.SimpleNamespace(team='A', window={'t0': 30.0, 'end': 70.0}, seq=seq, parts=None,
                                   g=types.SimpleNamespace(restart=restart))
        me._parts = lambda: setattr(me, 'parts', 'cut')
        grv.Review._set_piece_start(me, sq)
        return me

    def test_the_scoring_teams_corner_starts_the_attack_at_the_kick(self):
        me = self.run_start(seq={'t0': 31.0, 't1': 70.0, 'kind': 'open'})
        self.assertEqual((me.seq['t0'], me.seq['t1'], me.seq['kind'], me.seq['setPiece']), (60.0, 70.0, 'set_piece', 'corner'))
        self.assertEqual(me.parts, 'cut', 'the window is cut again at the kick')
        self.assertEqual(self.run_start(corner=False).seq['setPiece'], 'set piece')

    def test_other_restarts_and_kicks_outside_the_window_change_nothing(self):
        before = {'t0': 31.0, 't1': 70.0, 'kind': 'open'}
        for kw in ({'team': 'B'}, {'how': 'throw_in'}, {'creation': False}, {'kick': 75.0}, {'kick': 25.0}):
            me = self.run_start(seq=dict(before), **kw)
            self.assertEqual((me.seq, me.parts), (before, None), kw)
        # an attack already starting at (or half a second before) the kick is kept
        me = self.run_start(seq={'t0': 59.6, 't1': 70.0, 'kind': 'open'})
        self.assertEqual((me.seq['kind'], me.parts), ('open', None))

    def test_a_breakdown_starting_at_a_restart_read_on_the_frames_names_it(self):
        # goals.Goal._from_restart started the breakdown at this restart (PSG v Bayern 76:58, a throw-in): named so
        for how, corner, word in (('throw_in', False, 'throw-in'), ('set_piece', True, 'corner'), ('set_piece', False, 'set piece')):
            me = self.run_start(how=how, corner=corner, seq={'t0': 60.0, 't1': 70.0, 'kind': 'restart'},
                                restart={'t': 60.0, 'how': 'frames'})
            self.assertEqual((me.seq['kind'], me.seq['setPiece'], me.parts), ('set_piece', word, 'cut'), how)
        # a restart the match state saw keeps its words; a throw-in never moves the start
        me = self.run_start(seq={'t0': 60.0, 't1': 70.0, 'kind': 'restart'}, restart={'t': 60.0})
        self.assertEqual((me.seq['kind'], me.parts), ('restart', None))
        me = self.run_start(how='throw_in', seq={'t0': 31.0, 't1': 70.0, 'kind': 'open'})
        self.assertEqual((me.seq['t0'], me.parts), (31.0, None))


if __name__ == '__main__':
    unittest.main()
