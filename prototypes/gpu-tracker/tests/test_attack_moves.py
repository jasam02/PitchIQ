"""Goal Analysis V4, attacking movement (soccer/moments/attack_moves.py, through goal_sequence.Sequence), on hand-made
frames built like test_goal_sequence.py's (15 a second, a simple camera, team A attacking towards x = 105 unless said):

 1 a run between two defenders met in stride by a through ball (one combination, paused at the release, decisive)
 2 a run made too early: the runner stood waiting before the pass (timing 'run early', not praised as well timed)
 3 a pass played late, behind the run (the runner had to come back for it)
 4 a pass into the space ahead of a runner ('into the path')
 5 a simple forward pass that breaks no line (no through ball, no line-breaking claim)
 6 a diagonal run into space that offered a forward pass (named alone, no pass to it)
 7 a winger moving wide to offer a passing option
 8 an overlapping run round the ball carrier
 9 a third-man run (two passes: the runner was already running when the first was played)
10 a solo dribble with no pass (no combination, no pass claimed)
11 a run in behind the passer did not use (praised without a pass, no pass claimed)
12 movement that drew a defender away from a team-mate who then had the ball there (never called a decoy)
13 a pass that beat reasonable defending (run tracked, cover set: credited, not called a mistake)
14 a 'pass' that is only the ball near two players (never a pass, never a combination)
15 a defender possibly out of view: the open channel is not claimed and not drawn
16 a camera cut in the middle of a run (no run across the gap)
17 the ball not tracked: the run is still praised, no pass asserted
18 the runner's identity broken mid-run (no combination given to the wrong player)
19 a goal near a segment boundary: the frames of two segments' views read as one window
20 the other direction (a team attacking towards x = 0, as after halftime): the same reading
and: the touch out of sight traced from the ball's flight (the clip's goal: inferred, said so), no gendered words,
sentences not repeated across the report's sections, drills only where the library has one, the page's drawing of the new
elements by tier.

Run:  python -m unittest test_attack_moves          (from this directory)
"""
import gzip
import json
import os
import re
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from soccer.moments import attack_moves as am, goal_sequence as gq  # noqa: E402
from test_goal_sequence import Data, Goal, frames, still  # noqa: E402

GENDER = re.compile(r'\b(he|she|his|her|him|hers|himself|herself)\b', re.I)


def path(*pts):
    """Moving through [(t, (x, y)), ...] at constant speed between them; still before the first and after the last."""
    def f(t):
        if t <= pts[0][0]:
            return pts[0][1]
        for (ta, a), (tb, b) in zip(pts, pts[1:]):
            if t <= tb:
                u = (t-ta)/(tb-ta)
                return (a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u)
        return pts[-1][1]
    return f


def feet(f, dx=.3):
    return lambda t: (f(t)[0]+dx, f(t)[1])


def fly(p0, t0, p1, t1):
    return lambda t: (p0[0]+(p1[0]-p0[0])*(t-t0)/(t1-t0), p0[1]+(p1[1]-p0[1])*(t-t0)/(t1-t0))


def script(*parts):
    """The ball from parts [(t0, t1, f or None)]: f(t) on [t0, t1), None = not seen."""
    def f(t):
        for t0, t1, g in parts:
            if t0 <= t < t1:
                return None if g is None else g(t)
        return None
    return f


def sequence(players, ball, t1, strike=None, team='A', view=None, calib=None, band='intermediate', mirror=False):
    if mirror:
        players = {k: (tm, role, (lambda g: (lambda t: None if g(t) is None else (105.0-g(t)[0], g(t)[1])))(f))
                   for k, (tm, role, f) in players.items()}
        b0 = ball
        ball = lambda t: None if b0(t) is None else (105.0-b0(t)[0], b0(t)[1])   # noqa: E731
    F = frames(0.0, t1, players, ball)
    if view is not None:
        F.view = [view]*len(F.t)
    if calib is not None:
        F.calib = np.full(len(F.t), float(calib))
    s = strike if strike is not None else t1-.3
    data = Data()
    if mirror:
        data = MirrorData()
    seq = gq.Sequence(data, None, Goal(team, strike=s), 0.0, s, frames=F, strike=s, name=lambda k: str(k).upper(), band=band)
    seq.build()
    return seq


class MirrorData(Data):
    """The other half: team B attacks towards x = 0 ... and team A towards 105 is swapped: A attacks towards x = 0."""
    def direction(self, team, s):
        return -1 if team == 'A' else 1


def nodes(seq, kind):
    return [n for n in seq.nodes if n['kind'] == kind]


def all_text(seq):
    sec = seq.sections(seq.moments(4), seq.band, gq.POINTERS)
    parts = [sec['overview']]+sec['howStarted']+sec['howDeveloped']+sec['decisive']+sec['scoringWell']+sec['concedingImprove']
    for h in sec['attacking']:
        for it in h['items']:
            parts += [it['title']]+it['lines']
    for n in seq.nodes:
        parts += [n['title'], n['observed'], n['interpretation'] or '', n['alternative'] or '']
    return ' '.join(parts), sec


# ------------------------------------------------------------------ scenes
def through_ball(defenders=((60, 22), (60, 38)), release=1.6, extra=None, ball_parts=None):
    """a1 at (50, 34) plays the ball at `release` into a2's diagonal run (52, 20) -> (66, 30) between 0.5 and 3.0 s,
    met at 2.4 s (a2 then carries on to (72, 33) by 4.0); defenders where given, a keeper at (102, 34)."""
    a1 = still((50, 34))
    a2 = path((.5, (52, 20)), (3.0, (66, 30)), (4.0, (72, 33)))
    meet = a2(2.4)
    players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'gk': ('B', 'GOALKEEPER', still((102, 34)))}
    for i, d in enumerate(defenders):
        players[f'b{i+1}'] = ('B', 'PLAYER', d if callable(d) else still(d))
    players.update(extra or {})
    ball = script(*(ball_parts or ((0.0, release, feet(a1)), (release, 2.4, fly(feet(a1)(release), release, meet, 2.4)),
                                   (2.4, 4.0, feet(a2)))))
    return players, ball


class Combinations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        players, ball = through_ball()
        cls.seq = sequence(players, ball, 4.8, strike=4.5)
        cls.c = cls.seq.moves.combos[0] if cls.seq.moves.combos else None

    def test_01_a_run_between_defenders_met_in_stride_by_a_through_ball(self):
        self.assertEqual(len(self.seq.moves.combos), 1)
        c = self.c
        self.assertEqual((c['pass']['passer'], c['run']['key']), ('a1', 'a2'))
        self.assertEqual(c['timing']['verdict'], 'in_stride')
        self.assertEqual(c['pass']['kind'], 'through')
        self.assertIn('between', c['run']['kinds'])
        self.assertEqual(c['space']['kind'], 'between')
        self.assertTrue(c['quality']['good'])
        n = nodes(self.seq, 'combination')
        self.assertEqual(len(n), 1)
        self.assertEqual(n[0]['title'], 'Run between defenders and a through ball')
        self.assertEqual(n[0]['phase'], 'decisive')
        self.assertAlmostEqual(n[0]['t'], c['pass']['tRel'], places=3)       # paused at the release
        self.assertTrue(n[0]['draw']['pauseBefore'])
        chosen = self.seq.moments(4)
        self.assertTrue(any(m['kind'] == 'combination' for g in chosen for m in g['members']))
        # told once: no separate pass or run node for the same action
        self.assertFalse(nodes(self.seq, 'pass_decisive') or nodes(self.seq, 'pass_forward') or nodes(self.seq, 'run'))
        self.assertIn('as the run went on', n[0]['observed'])
        self.assertIn('A1', n[0]['observed'])
        self.assertIn('A2', n[0]['observed'])

    def test_04_the_pass_into_the_space_ahead_of_the_runner(self):
        p = self.c['pass']
        self.assertEqual(p['delivery'], 'path')
        self.assertGreaterEqual(p['aheadM'], am.AHEAD_M)
        self.assertTrue(p['laneOpen'])
        self.assertTrue(p['beyondLine'])
        n = nodes(self.seq, 'combination')[0]
        self.assertIn('ahead of A2', n['interpretation'])
        d = n['draw']
        self.assertEqual(len(d['focus']), 2)                                  # the passer and the runner ringed
        self.assertEqual([m[0] for m in d['runMarks']], ['run start', 'at the pass', 'received'])
        self.assertIsNotNone(d['space'])                                      # the gap, drawn from the defenders' positions
        self.assertEqual(len(d['defLine']), 2)

    def test_02_a_run_made_too_early(self):
        a1 = still((50, 34))
        a2 = path((.2, (52, 20)), (1.7, (64, 28)))                            # stops at 1.7 and waits
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'b1': ('B', 'PLAYER', still((70, 22))),
                   'b2': ('B', 'PLAYER', still((70, 40)))}
        ball = script((0.0, 3.0, feet(a1)), (3.0, 3.8, fly(feet(a1)(3.0), 3.0, (64.3, 28), 3.8)), (3.8, 4.6, feet(a2)))
        seq = sequence(players, ball, 4.8, strike=4.5)
        self.assertEqual(len(seq.moves.combos), 1)
        c = seq.moves.combos[0]
        self.assertEqual(c['timing']['verdict'], 'run_early')
        self.assertGreaterEqual(c['timing']['waitedS'], am.WAIT_S)
        self.assertFalse(c['quality']['good'])
        n = nodes(seq, 'combination')[0]
        self.assertEqual(n['title'], 'Run and pass')
        self.assertIn('The run came early', n['alternative'])

    def test_03_a_pass_played_late_behind_the_run(self):
        a1 = still((50, 34))
        a2 = path((.3, (52, 20)), (2.5, (68, 30)), (3.2, (64, 27.5)), (4.2, (70, 30)))   # has to come back for it
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'b1': ('B', 'PLAYER', still((75, 22))),
                   'b2': ('B', 'PLAYER', still((75, 40)))}
        ball = script((0.0, 2.3, feet(a1)), (2.3, 3.2, fly(feet(a1)(2.3), 2.3, (64.3, 27.5), 3.2)), (3.2, 4.2, feet(a2)))
        seq = sequence(players, ball, 4.6, strike=4.4)
        self.assertEqual(len(seq.moves.combos), 1)
        c = seq.moves.combos[0]
        self.assertEqual(c['pass']['delivery'], 'behind')
        self.assertEqual(c['timing']['verdict'], 'behind_runner')
        self.assertIn('behind the run', nodes(seq, 'combination')[0]['alternative'])

    def test_09_a_third_man_run(self):
        a1, a2 = still((40, 34)), still((48, 40))
        a3 = path((.3, (46, 22)), (3.0, (62, 30)), (3.8, (67, 31)))
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'a3': ('A', 'PLAYER', a3),
                   'b1': ('B', 'PLAYER', still((58, 18))), 'b2': ('B', 'PLAYER', still((58, 40)))}
        meet = a3(2.8)
        ball = script((0.0, 1.0, feet(a1)), (1.0, 1.5, fly(feet(a1)(1.0), 1.0, feet(a2)(1.5), 1.5)), (1.5, 2.0, feet(a2)),
                      (2.0, 2.8, fly(feet(a2)(2.0), 2.0, meet, 2.8)), (2.8, 3.8, feet(a3)))
        seq = sequence(players, ball, 4.4, strike=4.1)
        c = next((c for c in seq.moves.combos if c['run']['key'] == 'a3'), None)
        self.assertIsNotNone(c)
        self.assertEqual(c['thirdMan'], {'first': 'a1', 'link': 'a2', 'firstT': c['thirdMan']['firstT']})
        n = next(n for n in nodes(seq, 'combination') if n['players'][0] == 'a3')
        self.assertEqual(n['title'], 'Third-man run')
        self.assertEqual(n['pointer'], 'third_man')

    def test_13_a_pass_that_beat_reasonable_defending(self):
        a2 = path((.5, (52, 20)), (3.0, (66, 30)), (4.0, (72, 33)))
        marker = lambda t: (a2(t)[0]-1.5, a2(t)[1]-2.0)                          # noqa: E731 - goes with the run, 2.5 m off
        players, ball = through_ball(defenders=((60, 22), (60, 38), (70, 30), marker))
        seq = sequence(players, ball, 4.8, strike=4.5)
        self.assertEqual(len(seq.moves.combos), 1)
        d = seq.moves.combos[0]['defending']
        self.assertEqual(d['marker']['state'], 'tracked')
        self.assertEqual(d['verdict'], 'beaten_good')
        tracked = nodes(seq, 'run_tracked')
        self.assertEqual(len(tracked), 1)
        self.assertEqual(tracked[0]['category'], 'SUCCESSFUL_TACTICAL_ACTION')
        self.assertFalse(nodes(seq, 'run_not_tracked'))
        _, sec = all_text(seq)
        self.assertFalse([s for s in sec['concedingImprove'] if 'Reasonable defending' in s])

    def test_20_the_other_direction(self):
        players, ball = through_ball()
        seq = sequence(players, ball, 4.8, strike=4.5, mirror=True)
        self.assertEqual(len(seq.moves.combos), 1)
        c = seq.moves.combos[0]
        self.assertEqual((c['pass']['kind'], c['timing']['verdict']), ('through', 'in_stride'))
        self.assertEqual(nodes(seq, 'combination')[0]['title'], 'Run between defenders and a through ball')


class Runs(unittest.TestCase):
    def _carrier(self, a, b, t0=0.0, t1=3.0):
        f = path((t0, a), (t1, b))
        return f, feet(f)

    def test_06_a_diagonal_run_into_space_that_offered_a_forward_pass(self):
        car, ball = self._carrier((40, 34), (46, 34), 0.0, 3.0)
        runner = path((.5, (44, 20)), (2.5, (56, 28)))
        players = {'a1': ('A', 'PLAYER', car), 'a3': ('A', 'PLAYER', runner), 'b1': ('B', 'PLAYER', still((75, 25))),
                   'b2': ('B', 'PLAYER', still((75, 42)))}
        seq = sequence(players, script((0.0, 3.4, ball)), 3.6, strike=3.3)
        r = next(r for r in seq.moves.runs if r['key'] == 'a3')
        self.assertIn('diagonal', r['kinds'])
        self.assertIn('option', r['kinds'])
        n = nodes(seq, 'move')
        self.assertEqual(len(n), 1)
        self.assertEqual(n[0]['title'], 'Run that offered a forward pass')
        self.assertIn('diagonal run', n[0]['observed'])
        self.assertFalse(seq.moves.combos)

    def test_07_a_winger_moving_wide_to_offer_a_passing_option(self):
        car, ball = self._carrier((50, 30), (53, 30), 0.0, 3.0)
        winger = path((.5, (55, 45)), (2.5, (58, 58)))
        players = {'a1': ('A', 'PLAYER', car), 'a4': ('A', 'PLAYER', winger), 'b1': ('B', 'PLAYER', still((75, 30))),
                   'b2': ('B', 'PLAYER', still((75, 45)))}
        seq = sequence(players, script((0.0, 3.4, ball)), 3.6, strike=3.3)
        r = next(r for r in seq.moves.runs if r['key'] == 'a4')
        self.assertTrue({'option', 'support'} & set(r['kinds']))
        _, sec = all_text(seq)
        heads = [h['heading'] for h in sec['attacking']]
        self.assertIn('Supporting movements', heads)

    def test_08_an_overlapping_run(self):
        car, ball = self._carrier((48, 52), (57, 52), .2, 3.2)
        back = path((.2, (44, 50)), (1.8, (52, 60)), (3.2, (62, 60)))
        players = {'a1': ('A', 'PLAYER', car), 'a5': ('A', 'PLAYER', back), 'b1': ('B', 'PLAYER', still((75, 30))),
                   'b2': ('B', 'PLAYER', still((75, 50)))}
        seq = sequence(players, script((0.0, 3.6, ball)), 3.8, strike=3.5)
        r = next(r for r in seq.moves.runs if r['key'] == 'a5')
        self.assertIn('overlap', r['kinds'])
        self.assertEqual(nodes(seq, 'move')[0]['title'], 'Overlapping run')

    def test_10_a_solo_dribble_with_no_pass(self):
        car = path((0.0, (60, 34)), (4.0, (85, 34)))
        players = {'a1': ('A', 'PLAYER', car), 'b1': ('B', 'PLAYER', still((75, 30))), 'b2': ('B', 'PLAYER', still((78, 40))),
                   'gk': ('B', 'GOALKEEPER', still((102, 34)))}
        seq = sequence(players, script((0.0, 4.0, feet(car))), 4.6, strike=4.3)
        self.assertFalse(seq.moves.passes)
        self.assertFalse(seq.moves.combos)
        self.assertFalse(nodes(seq, 'combination') or nodes(seq, 'line_pass'))
        self.assertTrue(nodes(seq, 'carry_forward') or nodes(seq, 'kept_ball'))

    def test_11_a_run_in_behind_the_passer_did_not_use(self):
        car, ball = self._carrier((45, 34), (52, 34), 0.0, 3.0)
        runner = path((.5, (55, 26)), (2.5, (68, 28)))
        players = {'a1': ('A', 'PLAYER', car), 'a2': ('A', 'PLAYER', runner), 'b1': ('B', 'PLAYER', still((62, 22))),
                   'b2': ('B', 'PLAYER', still((62, 38)))}
        seq = sequence(players, script((0.0, 3.4, ball)), 3.6, strike=3.3)
        n = nodes(seq, 'move')
        self.assertEqual(len(n), 1)
        self.assertIn(n[0]['title'], ('Run between defenders', 'Run in behind'))
        self.assertNotIn('pass', n[0]['observed'].lower())
        self.assertFalse(seq.moves.combos)

    def test_12_movement_that_drew_a_defender(self):
        a1 = still((60, 34))
        r = path((.5, (70, 36)), (2.5, (73, 52)))
        d = path((.5, (72, 37)), (2.5, (74, 48)))
        a3 = path((0.0, (66, 40)), (2.8, (71, 37)))
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', r), 'a3': ('A', 'PLAYER', a3), 'b1': ('B', 'PLAYER', d),
                   'b2': ('B', 'PLAYER', still((82, 20)))}
        ball = script((0.0, 2.2, feet(a1)), (2.2, 2.8, fly(feet(a1)(2.2), 2.2, feet(a3)(2.8), 2.8)), (2.8, 3.6, feet(a3)))
        seq = sequence(players, ball, 3.8, strike=3.5)
        run = next(x for x in seq.moves.runs if x['key'] == 'a2')
        self.assertIn('drew', run['kinds'])
        self.assertEqual((run['facts']['drew'], run['facts']['drewFor']), ('b1', 'a3'))
        n = next(n for n in nodes(seq, 'move') if n['players'][0] == 'a2')
        self.assertEqual(n['title'], 'Movement that drew a defender')
        self.assertNotIn('decoy', (n['observed']+' '+(n['interpretation'] or '')).lower())

    def test_16_a_camera_cut_in_the_middle_of_a_run(self):
        a1 = still((50, 34))
        full = path((.2, (52, 20)), (3.6, (72, 32)))
        cut = lambda t: None if 1.2 < t < 2.2 else full(t)                   # noqa: E731 - not seen for a second
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', cut), 'b1': ('B', 'PLAYER', still((80, 22))),
                   'b2': ('B', 'PLAYER', still((80, 40)))}
        seq = sequence(players, script((0.0, 3.8, feet(a1))), 4.0, strike=3.8)
        for r in seq.moves.runs:
            if r['key'] == 'a2':
                self.assertLessEqual(max(np.diff(r['pathT'])), .5, 'no run across the gap')


class Evidence(unittest.TestCase):
    def test_05_a_simple_forward_pass_breaks_no_line(self):
        a1, a2 = still((40, 34)), still((50, 30))
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'b1': ('B', 'PLAYER', still((70, 25))),
                   'b2': ('B', 'PLAYER', still((70, 40)))}
        ball = script((0.0, 1.0, feet(a1)), (1.0, 1.6, fly(feet(a1)(1.0), 1.0, feet(a2)(1.6), 1.6)), (1.6, 3.0, feet(a2)))
        seq = sequence(players, ball, 3.4, strike=3.2)
        self.assertEqual([p['kind'] for p in seq.moves.passes], ['forward'])
        self.assertFalse(seq.moves.combos)
        self.assertFalse(nodes(seq, 'line_pass'))
        self.assertNotIn('through', all_text(seq)[0].lower())

    def test_14_the_ball_near_two_players_is_not_a_pass(self):
        a1, a2 = still((50, 34)), still((60, 30))
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'b1': ('B', 'PLAYER', still((75, 30)))}
        ball = script((0.0, 1.0, feet(a1)), (1.0, 3.0, None), (3.0, 4.0, feet(a2)))       # never seen between them
        seq = sequence(players, ball, 4.2, strike=4.0)
        self.assertFalse([e for e in seq.ev if e['kind'] == 'pass'])
        self.assertFalse(seq.moves.passes)
        self.assertFalse(seq.moves.combos)
        self.assertFalse(nodes(seq, 'combination'))

    def test_15_a_defender_possibly_out_of_view(self):
        players, ball = through_ball()
        view = [(0.0, 0.0), (61.0, 0.0), (61.0, 68.0), (0.0, 68.0)]           # the area behind the line not in the picture
        seq = sequence(players, ball, 4.8, strike=4.5, view=view)
        c = seq.moves.combos[0]
        self.assertIs(c['space']['inView'], False)
        self.assertFalse(c['quality']['spaceClaim'])
        n = nodes(seq, 'combination')[0]
        self.assertIsNone(n['draw']['space'])                                 # nothing drawn that the camera did not show
        self.assertIn('beyond the defenders in view', n['observed'])
        self.assertTrue(any('out of view' in line for line in n['attack']['details']))

    def test_17_the_ball_not_tracked_the_run_still_praised(self):
        a1 = still((50, 34))
        a2 = path((.5, (55, 26)), (2.5, (68, 28)), (4.6, (72, 30)))           # then on slowly with the ball, shooting later
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'b1': ('B', 'PLAYER', still((62, 22))),
                   'b2': ('B', 'PLAYER', still((62, 38)))}
        ball = script((0.0, 2.6, None), (2.6, 4.6, feet(a2)))                 # first seen at the runner's feet
        seq = sequence(players, ball, 5.0, strike=4.8)
        self.assertFalse(seq.moves.combos)
        n = nodes(seq, 'move')
        self.assertEqual(len(n), 1)
        self.assertNotIn('pass', n[0]['observed'].lower())

    def test_18_an_identity_broken_mid_run(self):
        a1 = still((50, 34))
        full = path((.5, (52, 20)), (3.0, (66, 30)), (4.0, (72, 33)))
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', lambda t: full(t) if t < 1.5 else None),
                   'a2x': ('A', 'PLAYER', lambda t: full(t) if t >= 1.5 else None),
                   'b1': ('B', 'PLAYER', still((60, 22))), 'b2': ('B', 'PLAYER', still((60, 38)))}
        ball = script((0.0, 1.6, feet(a1)), (1.6, 2.4, fly(feet(a1)(1.6), 1.6, full(2.4), 2.4)), (2.4, 4.0, feet(full)))
        seq = sequence(players, ball, 4.8, strike=4.5)
        for c in seq.moves.combos:
            self.assertEqual(c['run']['key'], c['pass']['receiver'])
        for n in nodes(seq, 'combination'):
            self.assertNotIn('a2', n['players'])

    def test_the_touch_out_of_sight_traced_from_the_balls_flight(self):
        # the clip's goal: a1 wins the ball from b1 out of sight and plays it into a2's run; the ball is seen in flight
        a1 = path((0.0, (44, 34)), (1.4, (49.5, 34)))
        b1 = path((0.0, (52, 34)), (1.4, (50.5, 35)))
        a2 = path((.2, (50, 18)), (3.0, (66, 28)), (4.0, (72, 31)))
        meet = a2(2.6)
        players = {'a1': ('A', 'PLAYER', a1), 'b1': ('B', 'PLAYER', b1), 'a2': ('A', 'PLAYER', a2),
                   'b2': ('B', 'PLAYER', still((62, 20))), 'b3': ('B', 'PLAYER', still((62, 38)))}
        start = (49.8, 33.7)
        ball = script((0.0, .8, feet(b1, -.3)), (.8, 1.9, None), (1.9, 2.6, fly(start, 1.5, meet, 2.6)), (2.6, 4.0, feet(a2)))
        seq = sequence(players, ball, 4.6, strike=4.4)
        traced = [s for s in seq.sp if s.get('inferred')]
        self.assertEqual([s['key'] for s in traced], ['a1'])
        p = next(e for e in seq.ev if e['kind'] == 'pass')
        self.assertEqual((p['actor'], p['receiver'], p['tier']), ('a1', 'a2', 'inferred'))
        self.assertIs(p['facts']['releaseSeen'], False)
        c = seq.moves.combos[0]
        self.assertTrue(c['runBeforeWin'])
        n = nodes(seq, 'combination')[0]
        self.assertIn('out of sight', n['observed'])
        self.assertEqual(n['tier'], 'inferred')
        self.assertTrue(c['evidence']['passer'].startswith('inferred'))

    def test_an_opponent_at_the_traced_touch_names_no_passer(self):
        a1 = path((0.0, (44, 34)), (1.4, (49.5, 34)))
        b1 = still((49.9, 33.2))                                               # right at the point the flight leads back to
        a2 = path((.2, (50, 18)), (3.0, (66, 28)), (4.0, (72, 31)))
        players = {'a1': ('A', 'PLAYER', a1), 'b1': ('B', 'PLAYER', b1), 'a2': ('A', 'PLAYER', a2),
                   'b2': ('B', 'PLAYER', still((62, 20))), 'b3': ('B', 'PLAYER', still((62, 38)))}
        ball = script((0.0, .8, feet(a1)), (.8, 1.9, None), (1.9, 2.6, fly((49.8, 33.7), 1.5, a2(2.6), 2.6)), (2.6, 4.0, feet(a2)))
        seq = sequence(players, ball, 4.6, strike=4.4)
        self.assertFalse([s for s in seq.sp if s.get('inferred')])

    def test_19_a_goal_near_a_segment_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            asm = os.path.join(tmp, 'assembly')
            os.makedirs(os.path.join(asm, 'views'))
            segs = []
            for i, (a, b) in enumerate(((0, 50), (50, 100))):
                name = f'views/s{i:03d}.json.gz'
                fr = [{'frame': k, 'time': k/25.0, 'calibrated': True, 'pitchConfidence': .9,
                       'view': [[0, 0], [.6, 0], [.6, 1], [0, 1]],
                       'people': [{'id': 'A-1', 'team': 'A', 'role': 'PLAYER', 'evidence': 'observed', 'box': [.4, .4, .01, .03],
                                   'pitch': [.5+k*.001, .5], 'pitchConfidence': .9, 'identityConfidence': .9}],
                       'ball': {'state': 'TRACKED', 'center': [.41, .43], 'pitch': [.5+k*.001, .5]}}
                      for k in range(max(0, a-6), min(100, b+6))]                    # the views overlap at the boundary
                with gzip.open(os.path.join(asm, name), 'wt', encoding='utf-8') as h:
                    json.dump({'video': {'width': 1920, 'height': 1080}, 'frames': fr}, h)
                segs.append({'index': i, 'cut0': a, 'cut1': b, 'view': name})
            with open(os.path.join(asm, 'match.json'), 'w', encoding='utf-8') as h:
                json.dump({'segments': segs}, h)
            F = gq.Frames(Data(), __import__('pathlib').Path(tmp), 1.0, 3.0)
        self.assertEqual(F.source, 'views')
        self.assertTrue(np.all(np.diff(F.t) > 0), 'one frame per time, in order, across the boundary')
        self.assertTrue(F.t.min() < 2.0 < F.t.max())
        self.assertAlmostEqual(F.view[0][1][0], .6*105.0)
        self.assertTrue(np.all(F.calib >= .9))

    def test_a_weakly_registered_frame_needs_a_wider_lane(self):
        car = path((0.0, (50, 30)), (3.0, (53, 30)))
        winger = path((.5, (55, 45)), (2.5, (58, 58)))
        near = lambda t: (57.7, 43.5)                                          # noqa: E731 - 2.5 m from the line at the end
        players = {'a1': ('A', 'PLAYER', car), 'a4': ('A', 'PLAYER', winger), 'b9': ('B', 'PLAYER', near),
                   'b1': ('B', 'PLAYER', still((75, 30)))}
        sure = sequence(players, script((0.0, 3.4, feet(car))), 3.6, strike=3.3)
        rough = sequence(players, script((0.0, 3.4, feet(car))), 3.6, strike=3.3, calib=.5)
        r_sure = next(r for r in sure.moves.runs if r['key'] == 'a4')
        r_rough = next(r for r in rough.moves.runs if r['key'] == 'a4')
        self.assertTrue(r_sure['facts']['laneOpen'])
        self.assertFalse(r_rough['facts']['laneOpen'])


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        players, ball = through_ball()
        cls.seqs = {band: sequence(players, ball, 4.8, strike=4.5, band=band) for band in ('development', 'intermediate', 'advanced')}

    def test_no_gendered_words_and_no_invented_identity(self):
        for seq in self.seqs.values():
            text, _ = all_text(seq)
            self.assertIsNone(GENDER.search(text), text)
            self.assertNotIn('decoy', text.lower())
            self.assertNotIn('offside', text.lower())

    def test_the_bands_explain_the_same_evidence_differently(self):
        why = {band: nodes(seq, 'combination')[0]['interpretation'] for band, seq in self.seqs.items()}
        self.assertEqual(len(set(why.values())), 3)
        self.assertNotRegex(re.sub(r'\bA\d\b', '', why['development']), r'\d')   # no numbers for the youngest (names aside)
        ptr = {band: gq.POINTERS[nodes(seq, 'combination')[0]['pointer']][band] for band, seq in self.seqs.items()}
        self.assertEqual(len(set(ptr.values())), 3)

    def test_the_attacking_sections_say_nothing_twice(self):
        seq = self.seqs['intermediate']
        _, sec = all_text(seq)
        heads = [h['heading'] for h in sec['attacking']]
        self.assertEqual(heads, ['Attacking combinations'])
        lines = [x for h in sec['attacking'] for it in h['items'] for x in it['lines']]
        others = [sec['overview']]+sec['howStarted']+sec['howDeveloped']+sec['decisive']+sec['scoringWell']+sec['concedingImprove']
        for line in lines:
            self.assertFalse(any(line in o for o in others), line)
        self.assertEqual(len(lines), len(set(lines)))
        self.assertTrue(any(line.startswith('Timing:') for line in lines))
        self.assertTrue(any(line.startswith('Evidence:') for line in lines))
        ptr = sec['pointers']
        self.assertTrue(all('kind' in x for x in ptr))

    def test_the_replay_prose_has_no_measurements(self):
        # the coach's words carry no metres, speeds or percentages and no robotic phrases (voice.py); the numbers are kept
        from soccer.moments import voice as vc
        for seq in self.seqs.values():
            prose = [x for n in seq.nodes for x in (n['observed'], n['interpretation'], n['alternative']) if x]
            found = vc.audit(prose)
            self.assertEqual(found['measures'], [], found['measures'])
            self.assertEqual(found['robotic'], [])
            combo = nodes(seq, 'combination')[0]
            self.assertTrue(any(line.startswith('Timing:') and 'm/s' in line for line in combo['attack']['details']))

    def test_drills_only_where_the_library_has_one(self):
        from soccer.moments import report as rp
        prof = {'level': 3, 'band': 'intermediate', 'format': '9v9'}
        goals = {'scored': [{'review': {'summary': {'pointers': [{'kind': 'through_ball', 'text': 'x'}, {'kind': 'track_runner', 'text': 'y'}]}}}]}
        rp.attach_drills(goals, prof)
        a, b = goals['scored'][0]['review']['summary']['pointers']
        self.assertIsNone(a['drill'])
        self.assertIn('no exercise', a['drillNote'])
        self.assertIsNotNone(b['drill'], b.get('drillNote'))


def _node_harness():
    try:
        from test_coaching_panel import NODE, run
    except Exception:   # noqa: BLE001 - the page's own tests carry the harness
        return None, None
    return NODE, run


NODE, PANEL_RUN = _node_harness()


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class PageDrawing(unittest.TestCase):
    """coaching.js paint(): the space a run attacked, the pass line, the back line and a run's marks, by tier (over the
    video in the broadcast look of Dec 2: the space an area filled most along its edge (Dec 15), ribbons, the back line in dashed pieces, a run's steps as dots whose
    words appear only with the style's 'Measurements and notes')."""

    @classmethod
    def setUpClass(cls):
        els = [{'type': 'focus', 'id': 'A-09', 'x': 900, 'y': 600, 'box': [890, 540, 20, 60], 'tone': 'strength', 'semantic': 'good'},
               {'type': 'channel', 'polygon': [[1000, 500], [1100, 500], [1150, 560], [990, 560]], 'semantic': 'space'},
               {'type': 'passLine', 'from': [800, 620], 'to': [1000, 580], 'semantic': 'lane'},
               {'type': 'defLine', 'ids': ['B-10', 'B-02'], 'points': [[980, 520], [1080, 600]], 'semantic': 'line'},
               {'type': 'runMark', 'x': 700, 'y': 650, 'label': 'run start', 'semantic': 'observed'},
               {'type': 'caption', 'text': 'Run between defenders and a through ball'}]
        world = {'width': 1920, 'height': 1080, 'tier': 'world', 'elements': els}
        diagram = {'preset': 'goal', 'title': 't', 'attack': 'right', 'pitch': {'length': 105, 'width': 68}, 'elements': [
            {'type': 'channel', 'polygon': [[.6, .3], [.7, .3], [.7, .5], [.6, .5]], 'semantic': 'space'},
            {'type': 'passLine', 'from': [.45, .5], 'to': [.62, .4]},
            {'type': 'defLine', 'ids': ['B-10', 'B-02'], 'points': [[.58, .3], [.59, .55]]},
            {'type': 'runMark', 'x': .5, 'y': .3, 'label': 'received'}]}
        cls.world, cls.pinned, cls.diagram = PANEL_RUN({'kind': 'paint2', 'overlay': world},
                                                       {'kind': 'paint2', 'overlay': dict(world, tier='pinned')},
                                                       {'kind': 'paint2', 'diagram': diagram})

    def test_world_draws_the_space_the_pass_the_line_and_the_marks(self):
        sh = self.world['overlay']['shapes']
        space = [s for s in sh if s['tag'] == 'POLYGON' and s['fill'] == '#5ef2c8' and s['fillOpacity']]
        self.assertTrue(space and all(float(s['fillOpacity']) <= .16 for s in space), 'the space: a faint area')
        bands = [s for s in sh if s['tag'] == 'PATH' and s['fill'] == '#5ef2c8' and s['fillRule'] == 'evenodd']
        fades = [float(s['fillOpacity']) for s in bands]
        self.assertGreaterEqual(len(bands), 8, 'filled most along its edge: bands of the area cut even-odd (Dec 15)')
        self.assertTrue(all(x > y for x, y in zip(fades, fades[1:])), 'fainter towards the middle')
        self.assertTrue(any(s['tag'] == 'POLYGON' and s['stroke'] == '#5ef2c8' and not s['dash'] and float(s['opacity'] or 0) >= .85 for s in sh),
                        'a thin bright solid edge')
        self.assertTrue(any(s['tag'] == 'CIRCLE' and s['fill'] == '#5ef2c8' for s in sh), 'the run start: a small mark on the path')
        self.assertNotIn('run start', [t['text'] for t in self.world['overlay']['texts']], 'its words only on request (no clutter)')
        self.assertGreater(len([s for s in sh if s['tag'] == 'POLYGON' and s['fill'] == '#F1F5F2']), 1, 'the back line: thin dashed pieces')

    def test_pinned_keeps_the_back_line_only(self):
        sh = self.pinned['overlay']['shapes']
        self.assertFalse(any(s['tag'] == 'POLYGON' and s['fill'] == '#5ef2c8' for s in sh), 'no space and no pass where the registration is not pitch-accurate')
        self.assertFalse(any(s['fillRule'] == 'evenodd' for s in sh), 'no band of the space either')
        self.assertFalse(any(s['tag'] == 'CIRCLE' and s['fill'] == '#5ef2c8' for s in sh), 'no run marks')
        self.assertGreater(len([s for s in sh if s['tag'] == 'POLYGON' and s['fill'] == '#F1F5F2']), 1, 'the back line through the feet of the defenders stays')
        self.assertLess(len(sh), len(self.world['overlay']['shapes']))

    def test_the_diagram_draws_all_four(self):
        d = self.diagram['diagram']
        self.assertTrue(any(s['tag'] == 'POLYGON' and s['fillOpacity'] == '0.12' for s in d['shapes']), 'the space: a faint area')
        self.assertIn('received', [t['text'] for t in d['texts']])


if __name__ == '__main__':
    unittest.main()
