"""Formations with and without the ball (soccer/team_shape.phase_formations): the formation windows split by who had
the ball (a possession timeline as fullmatch/possession_match.phase_possession gives it), the team's average role shape
per phase found without naming a formation first, every template fitted to it.

What is checked, on synthetic matches (tests/team_shape_synth.py: hand-placed layouts that differ from the templates):
- a team that defends in a 4-4-2 and attacks in a 4-3-3 is recognised as such, the other team's single shape in both
  phases, with the shape placed on the pitch and the wide midfielders' push forward reported as the change;
- the phase of a window (window_phases): attack, defence, mixed, or none where too little of it is in play;
- a team seen in part (7 of 10 outfield players) still takes part through its partial windows, but never more firmly
  than 'rough' or 'ambiguous', and its place on the pitch is not claimed;
- too few windows in a phase say so; without possession the phases are unavailable and say why (and that possession
  is being worked out, when it is); the report carries the phases.

Run:  python -m unittest test_team_shape_phases      (from this directory; about half a minute)
"""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from soccer import team_shape as ts  # noqa: E402
import team_shape_synth as syn  # noqa: E402

SECONDS, FPS, SWITCH = 240.0, 5.0, 120.0
# The 4-3-3 the 4-4-2's players move into, in the 4-4-2's order (LB LCB RCB RB LM LCM RCM RM LCF RCF): the wide midfielders
# become the wingers, the left centre midfielder the holding one, one striker stays the centre forward and the other
# drops in as the left centre midfielder.
ATTACK_433 = [(27, 8), (24, 25), (24, 43), (27, 60), (53, 9), (34, 34), (38, 47), (53, 59), (58, 33), (38, 21)]


def switching(times, before, after, at, side, seed):
    """A team holding `before` until `at`, `after` from then on, moving as a block."""
    def overrides(t, pos):
        out = pos.copy()
        out[t >= at] = np.array(syn.LAYOUTS[after] if isinstance(after, str) else after, float)
        return out
    return syn.team_track(times, before, side, seed, overrides=overrides)


def possession(runs):
    """A possession timeline from (t0, t1, share of A, share of B, live) runs."""
    runs = list(runs)
    return {'t0': np.array([r[0] for r in runs], float), 't1': np.array([r[1] for r in runs], float),
            'A': np.array([r[2] for r in runs], float), 'B': np.array([r[3] for r in runs], float),
            'live': np.array([r[4] for r in runs], bool), 'fingerprint': f'test-{len(runs)}'}


def b_then_a():
    """B has the ball until SWITCH, A after it (two-second runs, all in play)."""
    edges = np.arange(0.0, SECONDS+1e-9, 2.0)
    return possession((a, b, 0.0 if a < SWITCH else 1.0, 1.0 if a < SWITCH else 0.0, True) for a, b in zip(edges[:-1], edges[1:]))


class Phases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        times = np.arange(0, SECONDS, 1/FPS)
        # A defends in a 4-4-2 while B has the ball, attacks in a 4-3-3 once it has it; B is a 4-2-3-1 throughout
        teams = {'A': (switching(times, '4-4-2', ATTACK_433, SWITCH, 'left', 5), syn.goalkeeper_track(times, 'left', 5)),
                 'B': (syn.team_track(times, '4-2-3-1', 'right', 6), syn.goalkeeper_track(times, 'right', 6))}
        cls.result = syn.make_result(times, teams, {'left': 'A', 'right': 'B'})
        cls.shape = ts.TeamShape(cls.result, possession=b_then_a())
        cls.A, cls.B = cls.shape.phases('A'), cls.shape.phases('B')

    def test_a_team_that_changes_shape_with_the_ball(self):
        A = self.A
        self.assertTrue(A['available'])
        self.assertEqual(A['defence']['formation'], '4-4-2')
        self.assertEqual(A['attack']['formation'], '4-3-3')
        for phase in ('defence', 'attack'):
            p = A[phase]
            self.assertIn(p['confidence'], ('clear', 'likely'), p)
            self.assertTrue(p['placed'])
            self.assertEqual(len(p['roles']), 10)
            for r in p['roles']:
                self.assertTrue(0 <= r['x'] <= 1 and 0 <= r['y'] <= 1, r)
            n = p['numbers']
            self.assertTrue(20 < n['width'] < 60 and 15 < n['depth'] < 45, n)
            self.assertLess(n['backLine'], n['block'])
            self.assertLess(n['block'], n['frontLine'])
            self.assertEqual(len(p['lineGaps']), len(p['lines'])-1)
        self.assertGreater(A['defence']['windows'], 15)
        self.assertGreater(A['attack']['windows'], 15)
        self.assertGreater(A['mixed'], 0, 'the windows across the change of possession belong to neither phase')

    def test_the_change_of_shape_is_reported(self):
        moves = {m['role']: m for m in self.A['movement']}
        self.assertEqual(len(moves), 10)
        for role, wing in (('LM', 'LW'), ('RM', 'RW')):
            m = moves[role]
            self.assertEqual(m['attackRole'], wing, 'the same player: the wide midfielder of the 4-4-2 is the winger of the 4-3-3')
            self.assertEqual(m['by'], 'player')
            self.assertGreater(m['forward'], 5.0, '10 m higher')
        self.assertEqual(moves['LCM']['attackRole'], 'CDM')
        self.assertLess(moves['RCF']['forward'], -10.0, 'the second striker drops into midfield')
        self.assertEqual(self.A['movement'][0]['role'], 'RCF', 'the largest move first')

    def test_a_team_with_one_shape_has_it_in_both_phases(self):
        B = self.B
        self.assertEqual(B['attack']['formation'], '4-2-3-1')
        self.assertEqual(B['defence']['formation'], '4-2-3-1')
        self.assertEqual(B['overall']['formation'], '4-2-3-1')

    def test_the_report_carries_the_phases(self):
        rep = self.shape.report('A')
        ph = rep['formation']['phases']
        self.assertTrue(ph['available'])
        self.assertEqual(ph['defence']['formation'], '4-4-2')
        self.assertIs(self.shape.phases('A', rep['range']['t0'], rep['range']['t1']), ph, 'worked out once per range')

    def test_a_range_with_too_few_windows_says_so(self):
        ph = self.shape.phases('A', 0.0, 80.0)
        self.assertEqual(ph['attack']['confidence'], 'insufficient')
        self.assertIsNone(ph['attack']['formation'])
        self.assertEqual(ph['defence']['formation'], '4-4-2')


class WindowPhases(unittest.TestCase):
    def test_attack_defence_mixed_and_too_little_play(self):
        poss = possession([(0, 10, 1, 0, True), (10, 20, 0, 1, True), (20, 30, .4, .4, True), (30, 45, 0, 0, False), (45, 60, 1, 0, True)])
        windows = [{'t0': 0, 't1': 10}, {'t0': 10, 't1': 20}, {'t0': 2, 't1': 17}, {'t0': 20, 't1': 30}, {'t0': 30, 't1': 45},
                   {'t0': 40, 't1': 55}, {'t0': 50, 't1': 60}]
        self.assertEqual(ts.window_phases(windows, 'A', poss), ['attack', 'defence', 'mixed', 'mixed', None, 'attack', 'attack'])
        self.assertEqual(ts.window_phases(windows, 'B', poss), ['defence', 'attack', 'mixed', 'mixed', None, 'defence', 'defence'])


class PartialView(unittest.TestCase):
    def test_a_team_seen_in_part_is_never_called_firmly(self):
        times = np.arange(0, SECONDS, 1/FPS)
        teams = {'A': (syn.team_track(times, '4-4-2', 'left', 8), syn.goalkeeper_track(times, 'left', 8)),
                 'B': (syn.team_track(times, '4-3-3', 'right', 9), syn.goalkeeper_track(times, 'right', 9))}
        visible = {'A': np.ones((len(times), 10), bool)}
        rng = np.random.default_rng(3)
        for k0 in range(0, len(times), int(15*FPS)):
            # each 15 s three different players are out of view (a camera that never shows the whole team)
            visible['A'][k0:k0+int(15*FPS), rng.choice(10, 3, replace=False)] = False
        result = syn.make_result(times, teams, {'left': 'A', 'right': 'B'}, visible=visible)
        shape = ts.TeamShape(result, possession=b_then_a())
        ok = [w for w in shape.shapes['A']['windows'] if w['status'] == 'ok']
        partial = [w for w in shape.shapes['A']['windows'] if w.get('partial')]
        self.assertLess(len(ok), len(partial), 'most windows see too few players for a formation of their own')
        A = shape.phases('A')
        for phase in ('attack', 'defence', 'overall'):
            p = A[phase]
            self.assertIn(p['confidence'], ('rough', 'ambiguous', 'insufficient'), (phase, p.get('confidence'), p.get('players')))
            if p['formation']:
                self.assertFalse(p['placed'])
                self.assertIsNone(p['numbers']['block'])
                self.assertIsNone(p['numbers']['backLine'])
        self.assertEqual(A['movement'], [], 'no move between the phases is claimed from shapes that are not placed')


class Unavailable(unittest.TestCase):
    def test_without_possession(self):
        times, teams, ends = syn.match('4-4-2', '4-3-3', seconds=60, fps=5.0, seed=11)
        shape = ts.TeamShape(syn.make_result(times, teams, ends))
        ph = shape.phases('A')
        self.assertFalse(ph['available'])
        self.assertIn('Possession', ph['reason'])
        self.assertFalse(shape.report('A')['formation']['phases']['available'])
        shape.set_possession(None, unavailable='Possession is being worked out.', building=True)
        self.assertEqual(shape.phases('A'), {'available': False, 'reason': 'Possession is being worked out.', 'building': True})
        shape.set_possession(possession([(0, 60, 1, 0, True)]))
        self.assertTrue(shape.phases('A')['available'], 'the phases follow when the possession comes')

    def test_a_lineup_without_formations(self):
        times, teams, ends = syn.match('4-4-2', '4-3-3', seconds=60, fps=5.0, seed=12)
        shape = ts.TeamShape(syn.make_result(times, teams, ends), settings={'lineup': {'A': 7, 'B': 7}},
                             possession=possession([(0, 60, 1, 0, True)]))
        ph = shape.phases('A')
        self.assertFalse(ph['available'])
        self.assertIn('9 or 10 outfield players', ph['reason'])


if __name__ == '__main__':
    unittest.main()
