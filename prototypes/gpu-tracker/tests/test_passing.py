"""Passes into a run (soccer/moments/passing.py) on a hand-made action layer: the suggested pass goes ahead of a running
team-mate when a pass to his feet could be cut out (BAR-RMA 27:30), a standing team-mate gets it to his feet, no pass
is suggested when none is on; the pass that was played is read as a ball into the space a touch too hard (the keeper
first), cut out (a defender stepping across the runner, BAR-RMA 97:50), or not judged (nobody on it after: a goal or the
ball out; a goal before the other team's touch; a pass for another team-mate; a slow ball), or played behind the
runner (the ball within his reach but behind him as he ran: the questions clip, BAR-RMA 89:17; a ball he ran onto in
front of him is not judged); and the words (coach_words.py) say 'the right pass, a touch too hard' only when the best
target agreed, and that a pass behind the runner went behind them.

Run:  python -m unittest test_passing          (from this directory)
"""
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from soccer.moments import coach_words as cw  # noqa: E402
from soccer.moments import passing as ps  # noqa: E402

DT = .2


class Data:
    length, width = 105.0, 68.0

    def __init__(self, t1=12.0):
        self.t = np.arange(0.0, t1+1e-9, DT)
        self.samples = len(self.t)

    def sample_at(self, t):
        return int(np.clip(round(float(t)/DT), 0, self.samples-1))


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class Layer:
    """The action layer passing.py reads. people: {pid: (team, f(t) -> (x, y) or None, keeper)}; ball: f(t) -> (x, y) or
    None. Team A attacks towards x = 105."""

    def __init__(self, people, ball, data=None):
        self.data = data or Data()
        self.people, self.ball_f = people, ball
        self.after, self.seq_of_control = {}, {}
        self.dead = set()

    def _xy(self, f, s):
        p = f(float(self.data.t[s]))
        return None if p is None else (float(p[0]), float(p[1]))

    def pos(self, pid, s):
        if not 0 <= s < self.data.samples:
            return None
        team, f, _ = self.people[pid]
        p = self._xy(f, s)
        if p is None:
            return None
        a, b = self._xy(f, max(0, s-1)), self._xy(f, min(self.data.samples-1, s+1))
        span = float(self.data.t[min(self.data.samples-1, s+1)]-self.data.t[max(0, s-1)]) or 1.0
        v = ((b[0]-a[0])/span, (b[1]-a[1])/span) if a and b else (0.0, 0.0)
        return p[0], p[1], v[0], v[1]

    def near_pos(self, pid, s, within=2):
        return self.pos(pid, s)

    def people_at(self, s, team=None, outfield=True):
        out = []
        for pid, (tm, f, keeper) in self.people.items():
            if (team is not None and tm != team) or (outfield and keeper):
                continue
            p = self.pos(pid, s)
            if p is not None:
                out.append((pid, p[0], p[1], p[2], p[3]))
        return out

    def depth(self, team, x, s):
        return float(x) if team == 'A' else self.data.length-float(x)

    def ball(self, s):
        return self._xy(self.ball_f, s) if 0 <= s < self.data.samples else None

    def ball_speed(self, s):
        a, b = self.ball(s-1), self.ball(s+1)
        return None if a is None or b is None else math.hypot(b[0]-a[0], b[1]-a[1])/(2*DT)

    def _dead_between(self, s0, s1):
        return any(s0 <= s <= s1 for s in self.dead)

    def control(self, pid, team, t0, t1, index):
        c = Obj(pid=pid, team=team, s0=self.data.sample_at(t0), s1=self.data.sample_at(t1), t0=t0, t1=t1, index=index)
        return c

    def follows(self, a, b):
        """b (a control) came after a (a control): the transfer the layer keeps under a's index."""
        self.after[a.index] = Obj(a=a, b=b, turnover=a.team != b.team)


def line(a, b, t0, t1):
    def f(t):
        u = min(1.0, max(0.0, (t-t0)/(t1-t0)))
        return (a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u)
    return f


def still(p):
    return lambda t: p


def through_ball(keeper_at=(88.0, 22.0), runner_mate=None, runner_ms=7.0, flight_s=.8, passer=(50.0, 34.0)):
    """At t = 2.0 the passer (at (50, 34)) plays into the path of the runner, who runs from (60, 20) along y = 20 (at 7 m/s)
    with a defender (2 m behind, 5 m/s) chasing; the ball reaches 3.5 m ahead of him flight_s later and keeps 2.5-3.5 m
    ahead of him until the keeper comes out to it at t = 5.4."""
    runner = line((60.0, 20.0), (60.0+runner_ms*5.0, 20.0), 2.0, 7.0)
    meet = runner(2.0+flight_s)
    def ball(t):
        if t < 2.0:
            return (passer[0]+.3, passer[1])
        if t <= 2.0+flight_s:
            return line((passer[0]+.3, passer[1]), (meet[0]+3.5, 20.4), 2.0, 2.0+flight_s)(t)
        r = runner(t)
        return (r[0]+3.5-.25*(t-2.0-flight_s), 20.4) if t < 5.2 else None
    people = {1: ('A', still(passer), False), 2: ('A', runner, False),
              3: ('B', line((58.0, 21.0), (58.0+5.0*5.0, 21.0), 2.0, 7.0), False),
              4: ('B', line((95.0, 30.0), keeper_at, 3.0, 5.4), True)}
    if runner_mate is not None:
        people[5] = ('A', runner_mate, False)
    A = Layer(people, ball)
    c = A.control(1, 'A', 0.0, 2.0, 0)
    k = A.control(4, 'B', 5.4, 6.0, 1)
    A.follows(c, k)
    return A, c


class WhereThePassShouldGo(unittest.TestCase):
    def test_ahead_of_a_runner_when_his_feet_can_be_cut_out(self):
        people = {1: ('A', still((50.0, 34.0)), False),
                  2: ('A', line((60.0, 20.0), (95.0, 20.0), 2.0, 7.0), False),      # running at 7 m/s
                  3: ('B', line((57.0, 21.5), (82.0, 21.5), 2.0, 7.0), False),      # 3 m behind him at 5 m/s
                  4: ('B', still((88.0, 20.0)), False)}                             # the last line, 28 m ahead
        A = Layer(people, lambda t: (50.3, 34.0))
        s = A.data.sample_at(2.4)
        best = ps.best_target(A, 'A', s, 1, 2)
        self.assertIsNotNone(best)
        self.assertEqual(best['kind'], 'space')
        self.assertGreaterEqual(best['aheadM'], ps.SPACE_LEAD_M)
        self.assertTrue(best['seen'])                                   # where he got to, not an extrapolation
        self.assertGreater(best['x'], A.pos(2, s)[0])
        self.assertIn(best['feet'], ('contestable', 'blocked'))
        self.assertEqual(best['feetBy'], 3)
        self.assertGreaterEqual(best['marginS'], ps.WIN_MARGIN_S)

    def test_a_standing_team_mate_gets_it_to_his_feet(self):
        people = {1: ('A', still((50.0, 34.0)), False), 2: ('A', still((62.0, 30.0)), False),
                  3: ('B', still((70.0, 50.0)), False)}
        best = ps.best_target(Layer(people, lambda t: (50.3, 34.0)), 'A', 5, 1, 2)
        self.assertEqual((best['kind'], best['lead'], best['feet']), ('feet', 0.0, 'open'))

    def test_no_pass_is_suggested_when_none_is_on(self):
        people = {1: ('A', still((50.0, 34.0)), False), 2: ('A', still((62.0, 30.0)), False),
                  3: ('B', still((56.0, 32.0)), False)}                             # standing in the lane
        A = Layer(people, lambda t: (50.3, 34.0))
        self.assertIsNone(ps.best_target(A, 'A', 5, 1, 2))
        self.assertEqual(ps.feet_lane(A, 'A', 5, 1, 2), ('blocked', 3))


class ThePassThatWasPlayed(unittest.TestCase):
    def test_into_the_space_a_touch_too_hard(self):
        A, c = through_ball()
        att = ps.attempt(A, 'A', c, 2)
        self.assertEqual((att['aim'], att['outcome'], att['touch'], att['by']), ('space', 'overhit', True, 4))
        self.assertLessEqual(att['gapM'], ps.TOUCH_M)
        self.assertEqual(att['release'], 2.0)

    def test_a_defender_stepping_across_the_runner_cut_it_out(self):
        A, c = through_ball(keeper_at=(70.0, 20.5))                          # taken at the runner (97:50's 50/50)
        A.people[4] = ('B', line((95.0, 30.0), (70.0, 20.5), 3.0, 4.4), False)
        A.after[0].b = A.control(4, 'B', 4.4, 5.0, 1)
        att = ps.attempt(A, 'A', c, 2)
        self.assertIsNotNone(att)
        self.assertEqual(att['outcome'], 'cut_out')

    def test_not_judged_without_the_other_team_on_it_after_or_with_a_goal_first(self):
        A, c = through_ball()
        del A.after[0]                                                       # a goal, the ball out, a foul: unknown
        self.assertIsNone(ps.attempt(A, 'A', c, 2))
        A, c = through_ball()
        A.data.match_state = {'events': [{'t': 5.0, 'type': 'GOAL', 'team': 'A'}]}
        self.assertIsNone(ps.attempt(A, 'A', c, 2))                         # 40:57: the keeper's touch was after the goal
        A, c = through_ball()
        A.dead.add(A.data.sample_at(4.0))
        self.assertIsNone(ps.attempt(A, 'A', c, 2))

    def test_not_his_pass_or_not_a_struck_pass(self):
        mate = line((63.0, 21.0), (98.0, 21.0), 2.0, 7.0)                    # a team-mate nearer the ball than the runner
        A, c = through_ball(runner_mate=mate)
        self.assertIsNone(ps.attempt(A, 'A', c, 2))
        # rolled out at a jog's pace (Veo 84:24), never 8 m/s: into his path and ahead of him, but not 'too hard'
        A, c = through_ball(runner_ms=4.5, flight_s=1.0, passer=(63.0, 25.0))
        self.assertLess(max(A.ball_speed(s) or 0 for s in range(10, 27)), ps.BALL_MIN_MS)
        att = ps.attempt(A, 'A', c, 2)
        self.assertEqual((att['aim'], att['outcome']), ('space', 'unclear'))


def behind_pass(cross_from=20.0):
    """At t = 2.0 the passer at (50, 30) rolls the ball at 8 m/s along y = 30 to x = 70, where a defender takes it at
    t = 4.5; the runner crosses that line at x = 60 at 5 m/s from (60, cross_from) towards y = 40 (from 20: past the
    line when the ball gets there, so it goes behind him; from 18: just short of it, so he runs onto it)."""
    def ball(t):
        if t < 2.0:
            return (50.3, 30.0)
        return (min(70.0, 50.3+8.0*(t-2.0)), 30.0)
    people = {1: ('A', still((50.0, 30.0)), False), 2: ('A', line((60.0, cross_from), (60.0, cross_from+20.0), 1.0, 5.0), False),
              3: ('B', line((76.0, 31.0), (70.2, 30.0), 2.0, 4.5), False)}
    A = Layer(people, ball)
    c = A.control(1, 'A', 0.0, 2.0, 0)
    A.follows(c, A.control(3, 'B', 4.5, 5.0, 1))
    return A, c


class ThePassBehindTheRunner(unittest.TestCase):
    def test_behind_a_running_team_mate(self):
        r = ps.behind([(60.0, 30.0, 60.0, 31.2, 0.0, 5.0)])
        self.assertEqual((r['behindM'], r['closestM'], r['runnerMs']), (1.2, 1.2, 5.0))
        self.assertIsNone(ps.behind([(60.0, 30.0, 60.0, 31.2, 0.0, 1.5)]))          # standing, not running
        self.assertIsNone(ps.behind([(60.0, 30.0, 60.0, 29.2, 0.0, 5.0)]))          # in front of them: theirs
        self.assertIsNone(ps.behind([(60.0, 30.0, 60.0, 33.4, 0.0, 5.0)]))          # never within their reach

    def test_the_pass_that_went_behind_the_runner(self):
        A, c = behind_pass()
        att = ps.attempt(A, 'A', c, 2)
        self.assertIsNotNone(att)
        self.assertEqual((att['aim'], att['outcome'], att['by']), ('behind', 'behind', 3))
        self.assertGreaterEqual(att['behindM'], ps.BEHIND_M)

    def test_a_ball_the_runner_ran_onto_is_not_judged(self):
        A, c = behind_pass(cross_from=18.0)
        self.assertIsNone(ps.attempt(A, 'A', c, 2))


class Names:
    def team_name(self, team):
        return f'Team {team}'

    def mentions(self, t):
        names = {10: "Team A's right winger", 11: "Team A's Player 5", 20: "Team B's centre-back", 21: "Team B's goalkeeper"}

        def para(p, func=None, start=False):
            w = names.get(p, 'a player')
            return w[:1].upper()+w[1:] if start else w
        return para


def run_episode(right):
    return {'kind': 'run_unrewarded', 'team': 'A', 'tKey': 1650.4,
            'players': {'focus': [10], 'support': [11], 'opponents': [20, 21]},
            'facts': {'runner': ['focus', 0], 'carrier': ['support', 0], 'features': ['between', 'behind'], 'overlap': None,
                      'direction': 'forward', 'pass': {'aim': 'space', 'outcome': 'overhit', 'touch': True, 'gapM': 3.0,
                                                       'right': right, 'release': 1650.4},
                      'option': {'kind': 'space', 'aheadM': 17.0, 'leadS': 2.0, 'feet': 'contestable'},
                      'feetBy': ['opponents', 0], 'by': ['opponents', 1]},
            'measures': {}, 'reliability': 'high', 'interpretation': 'clear'}


class TheWords(unittest.TestCase):
    def test_the_right_pass_a_touch_too_hard(self):
        ep = run_episode(True)
        self.assertEqual(cw.title(ep), 'Run between two defenders, through ball a touch too hard')
        txt = cw.moment_text(ep, Names(), 5)
        self.assertIn("made the right pass, into the space ahead of them; it was just a touch too hard", txt['finding'])
        self.assertIn("rather than to their feet, where Team B's centre-back could have cut it out", txt['what'])
        self.assertIn("Team B's goalkeeper got to it first", txt['what'])
        self.assertIn('only the weight was off', txt['assessment'])
        self.assertEqual(txt['pointer'], cw.PASS_POINTERS['intermediate'])
        self.assertNotIn('did not come', txt['finding'])                # the old words: 'the pass did not come'

    def test_no_claim_of_the_right_pass_when_the_model_did_not_agree(self):
        for right in (None, False):
            txt = cw.moment_text(run_episode(right), Names(), 5)
            self.assertNotIn('right pass', txt['finding'])
            self.assertNotIn('rather than to their feet', txt['what'])
            self.assertIn('touch too hard', txt['finding'])

    def test_a_pass_behind_the_runner(self):
        ep = run_episode(None)
        ep['facts']['pass'] = {'aim': 'behind', 'outcome': 'behind', 'touch': False, 'gapM': 1.2, 'right': None,
                               'release': 1650.4, 'behindM': 1.2}
        self.assertEqual(cw.title(ep), 'Run between two defenders, pass played behind them')
        txt = cw.moment_text(ep, Names(), 5)
        self.assertIn("pass went behind them", txt['finding'])
        self.assertIn('played the ball behind them, where they had been', txt['what'])
        self.assertIn('A pass into the space ahead of them was on.', txt['what'])
        self.assertNotIn('too hard', txt['finding']+txt['what'])
        self.assertIn('Lead the runner', txt['assessment'])
        self.assertEqual(txt['pointer'], cw.PASS_POINTERS['intermediate'])


if __name__ == '__main__':
    unittest.main()
