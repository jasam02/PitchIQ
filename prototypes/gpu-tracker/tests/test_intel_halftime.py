"""The halftime of a full match (fullmatch/halftime.py): defaults from the plan's break and the inferred direction, the
coach's settings validated, the direction periods by time (a halftime inside a processing segment too), team_shape's
direction, the per-sample periods of the match data with the break left out, persistence, and what it never changes
(positions, identities). The hydration breaks: the plan's as the defaults, checked (inside a half, 30 s to 10 min,
apart), saved with the halftime and back to the plan's on reset, in the fingerprint only when there are some (the
caches of a match without them stay valid), no period inside them, the directions unchanged.

Run:  python -m unittest test_intel_halftime          (from this directory)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from fullmatch import halftime as ht  # noqa: E402
import intel_synth as S  # noqa: E402


def index_two_halves(first='B'):
    second = 'A' if first == 'B' else 'B'
    return {'periods': [{'index': 0, 'start': 10.0, 'end': 2854.0, 'name': 'first half', 'attacksRight': first,
                         'defendsLeft': first, 'directionAgreement': .97},
                        {'index': 1, 'start': 2885.0, 'end': 5791.7, 'name': 'second half', 'attacksRight': second,
                         'defendsLeft': second, 'directionAgreement': .85}]}


class Defaults(unittest.TestCase):
    def test_plan_gap_and_inferred_direction(self):
        d = ht.defaults(index_two_halves('B'))                    # a 31 s gap the recording left out: one marker
        self.assertEqual((d['mode'], d['firstHalfEnd'], d['secondHalfStart']), ('marker', 2854.0, 2854.0))
        self.assertEqual(d['teamAFirstHalf'], 'left')            # B attacks right in the first half: A attacks left
        self.assertTrue(d['inferred']['consistent'])
        self.assertFalse(d['confirmed'])

    def test_a_recorded_break_gives_two_times(self):
        index = index_two_halves('B')
        index['periods'][1]['start'] = 3800.0                      # the 16-minute break was recorded
        d = ht.defaults(index)
        self.assertEqual((d['mode'], d['firstHalfEnd'], d['secondHalfStart']), ('break', 2854.0, 3800.0))
        self.assertEqual(ht.interval(d), (2854.0, 3800.0))

    def test_one_period_has_no_halftime_until_set(self):
        d = ht.defaults({'periods': [{'index': 0, 'start': 0.0, 'end': 600.0, 'attacksRight': 'A'}]})
        self.assertIsNone(d['firstHalfEnd'])
        self.assertIsNone(ht.interval(d))
        self.assertEqual(d['teamAFirstHalf'], 'right')


class Clean(unittest.TestCase):
    def setUp(self):
        self.index = index_two_halves()

    def test_marker_mode_is_one_time(self):
        s = ht.clean(self.index, {'mode': 'marker', 'firstHalfEnd': 2900, 'secondHalfStart': 3000, 'teamAFirstHalf': 'left'})
        self.assertEqual((s['firstHalfEnd'], s['secondHalfStart']), (2900.0, 2900.0))
        self.assertTrue(s['confirmed'])

    def test_break_mode_keeps_the_interval(self):
        s = ht.clean(self.index, {'mode': 'break', 'firstHalfEnd': 2850, 'secondHalfStart': 3790, 'teamAFirstHalf': 'right'})
        self.assertEqual(ht.interval(s), (2850.0, 3790.0))

    def test_refusals(self):
        bad = [{'mode': 'break', 'firstHalfEnd': 3000, 'secondHalfStart': 2900, 'teamAFirstHalf': 'left'},   # backwards
               {'mode': 'marker', 'firstHalfEnd': 9999, 'teamAFirstHalf': 'left'},                       # outside
               {'mode': 'marker', 'firstHalfEnd': 5, 'teamAFirstHalf': 'left'},
               {'mode': 'marker', 'firstHalfEnd': 2900, 'teamAFirstHalf': 'up'},                         # direction
               {'mode': 'sideways', 'firstHalfEnd': 2900, 'teamAFirstHalf': 'left'},
               {'mode': 'marker', 'firstHalfEnd': 'soon', 'teamAFirstHalf': 'left'}]
        for body in bad:
            with self.assertRaises(ValueError, msg=str(body)):
                ht.clean(self.index, body)


class MatchClock(unittest.TestCase):
    # a recording that joins the first half in progress (Bosnia v Qatar starts ~2.5 min in): the coach gives the match
    # minute at a moment (the 1-0 was 29'); that half's clock counts from it, the other half keeps its own kick-off
    def setUp(self):
        self.index = index_two_halves()
        self.body = {'mode': 'marker', 'firstHalfEnd': 2870, 'teamAFirstHalf': 'left'}

    def test_kept_and_checked(self):
        s = ht.clean(self.index, dict(self.body, clock={'t': 1539.7, 'minute': 29}))
        self.assertEqual(s['clock'], {'t': 1539.7, 'minute': 29})
        self.assertNotIn('clock', ht.clean(self.index, dict(self.body, clock=None)))
        self.assertEqual(ht.fingerprint(s), ht.fingerprint(ht.clean(self.index, self.body)), 'no state or mask changes')
        for bad in ({'t': 1539.7}, {'t': 'soon', 'minute': 29}, {'t': 99999, 'minute': 29}, {'t': 1539.7, 'minute': 80},
                    {'t': 4000, 'minute': 12}):
            with self.assertRaises(ValueError, msg=str(bad)):
                ht.clean(self.index, dict(self.body, clock=bad))

    def test_where_the_half_would_have_kicked_off(self):
        s = {'clock': {'t': 1539.7, 'minute': 29}}
        self.assertAlmostEqual(ht.clock_kick(s, 0, 10.0, 2870.0), 1539.7-(28*60+30))
        self.assertIsNone(ht.clock_kick(s, 1, 2870.0, 5791.7), 'set in the other half')
        self.assertAlmostEqual(ht.clock_kick({'clock': {'t': 3500.0, 'minute': 56}}, 1, 2870.0, 5791.7), 3500.0-(10*60+30))
        self.assertIsNone(ht.clock_kick({}, 0, 10.0, 2870.0))

    def test_the_events_clock(self):
        from soccer.events import model as md

        class Data:
            periods = [{'start': 10.0, 'end': 2870.0}, {'start': 2870.0, 'end': 5791.7}]
        data = Data()
        joined = {'events': [{'type': 'KICK_OFF', 't': 2880.0, 'periodStart': True}], 'recording': {'joinedInProgress': [0]}}
        kick = md.kickoffs(data, joined)
        self.assertIsNone(md.clock(1539.7, data, kick), 'joined in progress, no clock set: the minute is not known')
        self.assertEqual(md.clock(3500.0, data, kick)['minute'], 56, 'the second half from its own kick-off')
        data.clock_kicks = {0: ht.clock_kick({'clock': {'t': 1539.7, 'minute': 29}}, 0, 10.0, 2870.0)}
        kick = md.kickoffs(data, joined)
        self.assertEqual([md.clock(t, data, kick)['minute'] for t in (1539.7, 1845.1, 2342.1)], [29, 34, 42])


class Periods(unittest.TestCase):
    def test_direction_flips_at_the_marker(self):
        index = index_two_halves()
        s = {'mode': 'marker', 'firstHalfEnd': 2700.0, 'secondHalfStart': 2700.0, 'teamAFirstHalf': 'right'}
        p = ht.periods(index, s)
        self.assertEqual([(q['start'], q['end'], q['attacksRight']) for q in p], [(10.0, 2700.0, 'A'), (2700.0, 5791.7, 'B')])
        self.assertEqual(p[0]['defendsLeft'], 'A')

    def test_break_interval_is_between_the_halves(self):
        index = index_two_halves()
        s = {'mode': 'break', 'firstHalfEnd': 2800.0, 'secondHalfStart': 2950.0, 'teamAFirstHalf': 'left'}
        p = ht.periods(index, s)
        self.assertEqual((p[0]['end'], p[1]['start']), (2800.0, 2950.0))
        self.assertEqual((p[0]['attacksRight'], p[1]['attacksRight']), ('B', 'A'))

    def test_team_shape_direction(self):
        index = index_two_halves()
        s = {'mode': 'marker', 'firstHalfEnd': 2700.0, 'secondHalfStart': 2700.0, 'teamAFirstHalf': 'right'}
        self.assertEqual(ht.direction_settings(index, s), {'A': 'left', 'switchAt': 2700.0})   # A defends the left goal
        s['teamAFirstHalf'] = 'left'
        self.assertEqual(ht.direction_settings(index, s)['A'], 'right')

    def test_fingerprint_follows_the_settings(self):
        a = {'mode': 'marker', 'firstHalfEnd': 2700.0, 'secondHalfStart': 2700.0, 'teamAFirstHalf': 'right'}
        b = dict(a, firstHalfEnd=2701.0, secondHalfStart=2701.0)
        self.assertNotEqual(ht.fingerprint(a), ht.fingerprint(b))
        self.assertEqual(ht.fingerprint(a), ht.fingerprint(dict(a, confirmed=True, at='x')))


class MatchData(unittest.TestCase):
    def setUp(self):
        m = S.Match(seconds=120.0, halftime=(60.0, 70.0))
        m.team('A')
        m.team('B')
        self.data, self.index = m.build(segment_s=20.0)

    def test_periods_by_time_inside_a_segment(self):
        x0, y0, pid0 = self.data.x.copy(), self.data.y.copy(), self.data.pid.copy()
        s = {'mode': 'marker', 'firstHalfEnd': 45.0, 'secondHalfStart': 45.0, 'teamAFirstHalf': 'left'}
        ht.apply_to_data(self.data, self.index, s)
        t = self.data.t
        self.assertTrue(np.all(self.data.period[t < 45.0] == 0))
        self.assertTrue(np.all(self.data.period[t > 45.0] == 1))
        self.assertEqual(int(self.data.segment[np.searchsorted(t, 45.0)]), 1)   # the marker inside the second segment
        self.assertEqual(self.data.periods[0]['attacksRight'], 'B')
        self.assertEqual(self.data.periods[1]['attacksRight'], 'A')
        # never a position, never an identity
        np.testing.assert_array_equal(self.data.x, x0)
        np.testing.assert_array_equal(self.data.y, y0)
        np.testing.assert_array_equal(self.data.pid, pid0)

    def test_the_break_has_no_period(self):
        s = {'mode': 'break', 'firstHalfEnd': 60.0, 'secondHalfStart': 70.0, 'teamAFirstHalf': 'right'}
        ht.apply_to_data(self.data, self.index, s)
        t = self.data.t
        inside = (t > 60.0) & (t < 70.0)
        self.assertTrue(inside.any())
        self.assertTrue(np.all(self.data.period[inside] == -1))
        # every sample keeps its place in the timeline: none duplicated, none dropped
        self.assertEqual(len(self.data.period), len(t))
        self.assertTrue(np.all(np.diff(t) > 0))


class Persistence(unittest.TestCase):
    def test_saved_settings_come_back_and_reset(self):
        index = index_two_halves()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'assembly').mkdir()
            s = ht.clean(index, {'mode': 'break', 'firstHalfEnd': 2840, 'secondHalfStart': 2890, 'teamAFirstHalf': 'right'})
            ht.save(folder, s)
            back = ht.load(folder, index)                   # the match opened again
            self.assertEqual((back['firstHalfEnd'], back['secondHalfStart'], back['teamAFirstHalf'], back['confirmed']),
                             (2840.0, 2890.0, 'right', True))
            ht.reset(folder)
            again = ht.load(folder, index)
            self.assertEqual((again['firstHalfEnd'], again['teamAFirstHalf'], again['confirmed']), (2854.0, 'left', False))


class Hydration(unittest.TestCase):
    def setUp(self):
        self.index = index_two_halves()            # first half 10-2854 s, second 2885-5791.7 s
        self.index['hydration'] = [[4400.0, 4605.0], [1165.0, 1368.0]]
        self.base = {'mode': 'marker', 'firstHalfEnd': 2854, 'teamAFirstHalf': 'left'}

    def test_the_plan_s_breaks_are_the_defaults(self):
        d = ht.defaults(self.index)
        self.assertEqual(d['hydration'], [[1165.0, 1368.0], [4400.0, 4605.0]])
        self.assertEqual(ht.hydration(d), [(1165.0, 1368.0), (4400.0, 4605.0)])
        self.assertEqual(ht.defaults(index_two_halves())['hydration'], [])

    def test_the_coach_s_are_checked(self):
        s = ht.clean(self.index, dict(self.base, hydration=[[4400, 4605], [1165, 1368]]))
        self.assertEqual(s['hydration'], [[1165.0, 1368.0], [4400.0, 4605.0]])
        self.assertNotIn('hydration', ht.clean(self.index, self.base), "without them the plan's stay (load)")
        bad = [[[2800, 2900]],                    # over the halftime marker
               [[1165, 1180]],                    # 15 s
               [[1000, 1700]],                    # 11 min 40 s
               [[1165, 1368], [1300, 1500]],      # overlapping
               [[1000, 1100], [2000, 2100], [3000, 3100]],
               [[5, 100]],                        # before the match starts (10 s)
               [[5700, 5800]],                    # past its end (5791.7 s)
               [['soon', 1368]], 'x', [5, 6]]
        for h in bad:
            with self.assertRaises(ValueError, msg=str(h)):
                ht.clean(self.index, dict(self.base, hydration=h))
        with self.assertRaises(ValueError):          # inside a recorded halftime break
            ht.clean(self.index, dict(self.base, mode='break', secondHalfStart=3000, hydration=[[2950, 3100]]))

    def test_at_the_plan_each_lies_inside_a_period(self):
        periods = [(0.0, 2857.0), (3855.0, 6925.0)]       # Bosnia v Qatar: halftime 47:37-1:04:15
        self.assertEqual(ht.clean_hydration([[5240, 5445], [1165, 1368]], periods), [[1165.0, 1368.0], [5240.0, 5445.0]])
        self.assertEqual((ht.clean_hydration(None, periods), ht.clean_hydration([], periods)), ([], []))
        for h in ([[2800, 3900]], [[3000, 3200]]):     # across the halftime gap, in it
            with self.assertRaises(ValueError, msg=str(h)):
                ht.clean_hydration(h, periods)

    def test_saved_with_the_halftime_and_the_plan_s_again_on_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'assembly').mkdir()
            self.assertEqual(ht.hydration(ht.load(folder, self.index)), [(1165.0, 1368.0), (4400.0, 4605.0)])
            ht.save(folder, ht.clean(self.index, dict(self.base, hydration=[[1200, 1400]])))
            self.assertEqual(ht.hydration(ht.load(folder, self.index)), [(1200.0, 1400.0)])
            ht.save(folder, ht.clean(self.index, dict(self.base, hydration=[])))
            self.assertEqual(ht.hydration(ht.load(folder, self.index)), [], 'all removed by the coach')
            ht.reset(folder)
            self.assertEqual(len(ht.hydration(ht.load(folder, self.index))), 2)

    def test_the_fingerprint_changes_only_when_there_are_some(self):
        a = ht.defaults(index_two_halves())
        before = {k: a[k] for k in ('mode', 'firstHalfEnd', 'secondHalfStart', 'teamAFirstHalf')}
        self.assertEqual(ht.fingerprint(a), ht.fingerprint(before), 'no breaks: the caches made before stay valid')
        b = ht.defaults(self.index)
        self.assertNotEqual(ht.fingerprint(b), ht.fingerprint(a))
        self.assertNotEqual(ht.fingerprint(b), ht.fingerprint(dict(b, hydration=[[1165.0, 1370.0], [4400.0, 4605.0]])))

    def test_a_break_the_halftime_was_moved_onto_is_left_out(self):
        s = dict(ht.defaults(self.index), mode='marker', firstHalfEnd=1200.0, secondHalfStart=1200.0)
        self.assertEqual(ht.hydration(s), [(4400.0, 4605.0)])

    def test_the_directions_do_not_change(self):
        p = ht.periods(self.index, ht.defaults(self.index))
        self.assertEqual([(q['start'], q['end'], q['attacksRight']) for q in p], [(10.0, 2854.0, 'B'), (2854.0, 5791.7, 'A')])

    def test_no_period_inside_a_break(self):
        m = S.Match(seconds=120.0)
        m.team('A')
        m.team('B')
        data, index = m.build(segment_s=20.0)
        x0 = data.x.copy()
        ht.apply_to_data(data, index, dict(ht.defaults(index), hydration=[[30.0, 65.0]]))
        inside = (data.t > 30.0) & (data.t < 65.0)
        self.assertTrue(inside.any())
        self.assertTrue(np.all(data.period[inside] == -1))
        self.assertTrue(np.all(data.period[~inside] >= 0))
        np.testing.assert_array_equal(data.x, x0)


if __name__ == '__main__':
    unittest.main()
