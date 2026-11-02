"""The full match analysis (soccer/moments/performance.py): the rubric engine on hand-made measurements (the scan's own
row shapes) and the scan on a synthetic scene (moments_synth.Scene).

- repeated cover behind an attacking team gives a positive team balance; repeated exposure a low one;
- high possession with cheap losses in the own half does not give an excellent ball control (and possession share is a
  fact, not a score); a counter-attacking team with little possession is not rated poorly for it;
- a development team is not judged on formation discipline: its rules are about spreading out, and a shape the advanced
  band calls stretched is not a concern there;
- too few situations: NOT ENOUGH DATA, no number (never a default 50); a few more: low confidence;
- the same measurements and settings give the same result; a level change re-rates the same scan;
- goals are examples only: they never change a score;
- the scan counts the players behind the ball of a synthetic attack, and situations group consecutive seconds.

Run:  python -m unittest test_match_analysis        (from this directory)
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import moments_synth as ms  # noqa: E402
from soccer.moments import context as cx  # noqa: E402
from soccer.moments import engine as en  # noqa: E402
from soccer.moments import language as lg  # noqa: E402
from soccer.moments import performance as pf  # noqa: E402


def scene_engine(seconds=600):
    s = ms.Scene(seconds, 'A')
    s.add_team('A')
    s.add_team('B')
    data = s.build()
    return data, en.Engine(data)


DATA, ENGINE = scene_engine()


def empty_cols(live=3000.0):
    return {'shape': [], 'defence': [], 'balance': [], 'support': [], 'press': [], 'coord': [], 'spells': [], 'transitions': [],
            'liveSeconds': live, 'possession': {'share': .5, 'namedOfLive': .6}}


def rows(n, make, gap=20.0, length=3):
    """n situations of `length` consecutive seconds, `gap` seconds apart: make(t, s) -> a row."""
    out = []
    for k in range(n):
        for j in range(length):
            t = ms.T0+5+k*gap+j
            out.append(make(round(t, 2), DATA.sample_at(t)))
    return out


def section(cols, level=7, goals=None, team='A'):
    prof = {'level': level, 'band': lg.band(level)}
    return pf.analyse(ENGINE, {'version': pf.SCAN_VERSION, 'teams': {team: cols}}, team, prof, (), goals,
                      lg.Names(DATA, team, {'A': 'white', 'B': 'red'}, {}), lg.clock)


def cat(sec, cid):
    return next(c for c in sec['categories'] if c['id'] == cid)


class BalanceTests(unittest.TestCase):
    def test_cover_behind_the_attack_is_a_strength(self):
        c = empty_cols()
        c['balance'] = rows(25, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])           # 3 behind the ball, one central
        b = cat(section(c), 'team_balance')
        self.assertEqual((b['score'], b['status'], b['label']), (100, 'low_confidence', 'Excellent'))
        c['balance'] = rows(40, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        b = cat(section(c), 'team_balance')
        self.assertEqual(b['status'], 'scored')
        self.assertEqual(b['confidence']['positive'], 40)
        self.assertTrue(b['examples'] and all(x['kind'] == 'positive' for x in b['examples']))

    def test_repeated_exposure_rates_low(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 0, 0, 3, 75.0, 10]) + rows(6, lambda t, s: [t, s, 3, 1, 1, 70.0, 10], gap=30.0)
        c['balance'].sort(key=lambda r: r[0])
        b = cat(section(c), 'team_balance')
        self.assertLess(b['score'], 40)
        self.assertEqual(b['label'], 'Needs work')
        self.assertTrue(any(x['kind'] == 'concern' for x in b['examples']))
        self.assertTrue(b['pointers'])


class BallControlTests(unittest.TestCase):
    def test_high_possession_with_cheap_losses_is_not_excellent(self):
        c = empty_cols()
        c['possession'] = {'share': .68, 'namedOfLive': .7}
        c['spells'] = [[10.0+20*k, 12.0+20*k, 2.0, 30.0, 2.0, 'lost', 32.0] for k in range(30)]
        c['spells'] += [[700.0+20*k, 720.0+20*k, 20.0, 40.0, 5.0, 'stop', 45.0] for k in range(10)]
        b = cat(section(c), 'ball_control')
        self.assertLess(b['score'], 60)
        share = [m for m in b['metrics'] if m['label'].startswith('Possession share')]
        self.assertEqual(share[0]['value'], 68)                              # a fact, shown as such ...
        self.assertIn('not a score', share[0]['label'])                     # ... and said not to be a score

    def test_a_counter_attacking_team_is_not_rated_poorly_for_little_possession(self):
        c = empty_cols()
        c['possession'] = {'share': .3, 'namedOfLive': .6}
        # short spells that go forward fast and are lost in the opponents' half (direct play)
        c['spells'] = [[10.0+30*k, 14.0+30*k, 4.0, 40.0, 25.0, 'lost', 80.0] for k in range(35)]
        b = cat(section(c), 'ball_control')
        self.assertGreaterEqual(b['score'], 75)
        self.assertEqual(b['confidence']['concern'], 0)


class LevelTests(unittest.TestCase):
    def test_a_development_team_is_not_judged_on_formation_discipline(self):
        c = empty_cols()
        c['shape'] = rows(40, lambda t, s: [t, s, cx.OPP, 50.0, 40.0, 15.0, 10])    # 50 m long without the ball
        adv, dev = cat(section(c, 7), 'team_shape'), cat(section(c, 1), 'team_shape')
        self.assertEqual(adv['confidence']['concern'], 40)                   # stretched for the advanced band
        self.assertEqual(dev['confidence']['concern'], 0)                    # not a concern for beginners
        for level in (1, 2, 3):
            for c_ in section(c, level)['categories']:
                self.assertNotIn('formation', c_['rubric']['rule'].lower())
                self.assertNotIn('formation', c_['measures'].lower())

    def test_spreading_out_is_what_counts_for_beginners(self):
        c = empty_cols()
        c['coord'] = rows(35, lambda t, s: [t, s, 'crowd', 2, 9.0, 9])
        dev = cat(section(c, 2), 'positional_coordination')
        self.assertEqual((dev['score'], dev['status']), (100, 'scored'))
        c['coord'] = rows(35, lambda t, s: [t, s, 'crowd', 6, 3.0, 9])           # everyone chasing the ball
        dev = cat(section(c, 2), 'positional_coordination')
        self.assertEqual(dev['score'], 0)

    def test_a_level_change_re_rates_the_same_measurements(self):
        c = empty_cols()
        c['support'] = rows(40, lambda t, s: [t, s, 2, 0, 0, 60.0, 10])          # two open options, none forward
        self.assertEqual(cat(section(c, 4), 'attacking_support')['score'], 100)
        self.assertEqual(cat(section(c, 7), 'attacking_support')['confidence']['positive'], 0)   # the advanced band wants 3 + a forward one


class EvidenceTests(unittest.TestCase):
    def test_too_few_situations_give_no_number(self):
        c = empty_cols()
        c['press'] = rows(5, lambda t, s: [t, s, 'press_and_cover', 40.0, 10])
        p = cat(section(c), 'pressing_cover')
        self.assertIsNone(p['score'])
        self.assertEqual((p['status'], p['label']), ('not_enough_data', 'Not enough data'))
        self.assertEqual(p['confidence']['level'], 'none')
        self.assertFalse(p['pointers'])
        empty = cat(section(empty_cols()), 'transitions')
        self.assertIsNone(empty['score'])
        self.assertNotIn('50', empty['summary'])

    def test_the_same_measurements_give_the_same_result(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        c['press'] = rows(30, lambda t, s: [t, s, 'press_no_cover' if t % 2 else 'press_and_cover', 30.0, 10])
        a, b = section(c), section(copy.deepcopy(json.loads(json.dumps(c))))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_goals_never_change_a_score(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        goals = {'scored': [], 'conceded': [{'id': 'goal-100.0', 't': 100.0, 'breakdown': {
            'improvements': [{'type': 'rest_defence', 'category': 'team_balance', 'text': 'Few players behind the ball.', 't': 95.0}]}}]}
        without, with_goal = cat(section(c), 'team_balance'), cat(section(c, goals=goals), 'team_balance')
        self.assertEqual(without['score'], with_goal['score'])
        self.assertEqual(with_goal['goals'], [{'goal': 'goal-100.0', 't': 100.0, 'group': 'conceded',
                                               'text': 'Few players behind the ball.', 'at': 95.0}])
        self.assertTrue(any(line.startswith('Conceded goal at 01:40') for line in with_goal['concerns']))

    def test_situations_join_consecutive_seconds_and_cap_their_length(self):
        samples = [(float(t), None, 1, 1.0, None) for t in range(0, 25)] + [(40.0, None, -1, 1.0, None)]
        sits = pf.situations(samples)
        self.assertEqual([round(b-a) for a, b, *_ in sits], [9, 9, 4, 0])     # 10 s at most, a gap ends one
        self.assertEqual(pf.label_of(39), 'Needs work')
        self.assertEqual(pf.label_of(75), 'Strong')
        self.assertEqual(pf.wilson(0, 0), None)

    def test_the_overview_never_pads(self):
        sec = section(empty_cols())
        self.assertEqual(sec['overview']['strengths'], [])
        self.assertEqual(sec['overview']['priorities'], [])
        self.assertIn('0 of 8 categories', sec['overview']['text'])


class ScanTests(unittest.TestCase):
    def test_the_scan_counts_the_players_behind_the_ball(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        for role in ('LB', 'RB', 'LM', 'RM', 'LCM', 'RCM', 'LS', 'RS'):
            s.place(a[role], 10, 80, ms.F442[role][1])                     # everyone pushed up but the centre-backs
        s.place(a['LCB'], 10, 60, 8)
        s.place(a['RCB'], 10, 60, -8)
        s.possession('A', 10, 48, carrier=a['LCM'])
        s.ball_with(a['LCM'], 10, 48)
        data = s.build()
        sc = pf.scan(en.Engine(data), None)
        bal = sc['teams']['A']['balance']
        self.assertTrue(bal)
        self.assertTrue(all(r[2] == 2 and r[3] == 2 for r in bal), bal[:3])  # the two centre-backs, both central
        self.assertEqual(sc['version'], pf.SCAN_VERSION)


if __name__ == '__main__':
    unittest.main()
