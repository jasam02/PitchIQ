"""The halves a full match's player analytics are split into, and when its positions can be laid out in the attacking
frame (fullmatch/analytics.halves, directions_known, MatchSamples orient='attack').

Run:  python -m unittest test_fullmatch_halves          (from this directory)
"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

import scene  # noqa: F401  (adds the prototype directory to sys.path)
from fullmatch import analytics as ma
from soccer import analytics

PERIODS = [{'index': 0, 'name': 'first half', 'start': 0.0, 'end': 100.0, 'attacksRight': 'A', 'defendsLeft': 'A'},
           {'index': 1, 'name': 'second half', 'start': 110.0, 'end': 200.0, 'attacksRight': 'B', 'defendsLeft': 'B'}]


class Halves(unittest.TestCase):
    def test_two_periods_are_two_halves_with_their_goal_ends(self):
        out = ma.halves(PERIODS)
        self.assertEqual([(h['half'], h['label'], h['t0'], h['t1']) for h in out],
                         [(1, 'First half', 0.0, 100.0), (2, 'Second half', 110.0, 200.0)])
        self.assertEqual([h['ends'] for h in out], [{'left': 'A', 'right': 'B'}, {'left': 'B', 'right': 'A'}])

    def test_one_period_is_no_halves_and_extra_time_is_not_a_half(self):
        self.assertEqual(ma.halves(PERIODS[:1]), [])
        self.assertEqual(ma.halves([]), [])
        extra = PERIODS+[{'index': 2, 'start': 205.0, 'end': 220.0, 'defendsLeft': 'A'}]
        self.assertEqual(len(ma.halves(extra)), 2)

    def test_an_unknown_direction_is_said(self):
        self.assertTrue(ma.directions_known(PERIODS))
        unknown = [dict(PERIODS[0], defendsLeft=None), PERIODS[1]]
        self.assertFalse(ma.directions_known(unknown))
        self.assertFalse(ma.directions_known([]))
        self.assertEqual(ma.halves(unknown)[0]['ends'], {}, 'the half\'s goal ends are not named')


class AttackingFrame(unittest.TestCase):
    def test_turned_on_the_fly_as_when_built_turned(self):
        # the routes keep one set of samples (the camera's frame) and turn a selection on the fly (Oriented)
        t = np.arange(0.0, 200.0, .2)
        x, y = .2+.5*(t/200.0), np.where(t < 100, .25, .6)
        meta = {'length': 105.0, 'width': 68.0, 'fps': 25.0, 'start': 0.0, 'end': 200.0, 'excluded': {},
                'people': {'A-03': {'id': 'A-03', 'display': 'A-03', 'team': 'A', 'role': 'PLAYER'},
                           'B-04': {'id': 'B-04', 'display': 'B-04', 'team': 'B', 'role': 'PLAYER'}}}
        arrays = {}
        for pid in ('A-03', 'B-04'):
            arrays.update({f'{pid}|t': t, f'{pid}|x': x, f'{pid}|y': y, f'{pid}|identity': np.ones(len(t), np.float32),
                           f'{pid}|quality': np.full(len(t), .9, np.float32), f'{pid}|sigma': np.full(len(t), .5, np.float32)})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'samples.npz'
            np.savez_compressed(path, __meta__=np.frombuffer(json.dumps(meta).encode('utf-8'), np.uint8), **arrays)
            built = ma.MatchSamples(path, periods=PERIODS, orient='attack', breaks_at=(100.0, 110.0))
            lazy = ma.Oriented(ma.MatchSamples(path, periods=PERIODS, breaks_at=(100.0, 110.0)), PERIODS)
        self.assertEqual(lazy.orient, 'attack')
        for pid in ('A-03', 'B-04'):
            a = analytics.report(lazy, pid, 0.0, 200.0, scope='both', parts=ma.halves(PERIODS), trails=True)
            b = analytics.report(built, pid, 0.0, 200.0, scope='both', parts=ma.halves(PERIODS), trails=True)
            for ha, hb in zip(a['halves'], b['halves']):
                self.assertEqual(ha['trail']['metres'], hb['trail']['metres'], 'the trail tab\'s path of each half')
                for sa, sb in zip(ha['trail']['segments'], hb['trail']['segments']):
                    self.assertEqual(sa['t'], sb['t'])
                    self.assertLess(max(abs(p-q) for p, q in zip(sa['x']+sa['y'], sb['x']+sb['y'])), 1e-3)
            for key in ('frame', 'averagesFrame', 'zones', 'halftimeChange'):
                self.assertEqual(a[key], b[key], (pid, key))
            self.assertEqual([h['average'] for h in a['halves']], [h['average'] for h in b['halves']])
            self.assertEqual([h['zones'] for h in a['halves']], [h['zones'] for h in b['halves']])
            self.assertEqual([h['averages'] for h in a['halves']], [h['averages'] for h in b['halves']], 'the average tab\'s maps')
            self.assertEqual([len(h['averages']) for h in a['halves']], [2, 2])
            self.assertEqual(a['averages'], b['averages'])
            for ha, hb in zip(a['halves'], b['halves']):
                worst = max(abs(p-q) for ra, rb in zip(ha['heatmap']['grid'], hb['heatmap']['grid']) for p, q in zip(ra, rb))
                self.assertLess(worst, 1e-3)

    def test_both_halves_in_the_teams_attacking_frame(self):
        # team B's right back all match: physical (.7, .2) in the first half (B attacks left: his right is the far
        # touchline), (.3, .8) in the second (B attacks right)
        t = np.concatenate([np.arange(10.0, 90.0, .2), np.arange(120.0, 190.0, .2)])
        x, y = np.where(t < 100, .7, .3), np.where(t < 100, .2, .8)
        meta = {'length': 105.0, 'width': 68.0, 'fps': 25.0, 'start': 0.0, 'end': 200.0, 'excluded': {},
                'people': {'B-04': {'id': 'B-04', 'display': 'B-04', 'team': 'B', 'role': 'PLAYER'}}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'samples.npz'
            np.savez_compressed(path, __meta__=np.frombuffer(json.dumps(meta).encode('utf-8'), np.uint8),
                                **{'B-04|t': t, 'B-04|x': x, 'B-04|y': y, 'B-04|identity': np.ones(len(t), np.float32),
                                   'B-04|quality': np.full(len(t), .9, np.float32), 'B-04|sigma': np.full(len(t), .5, np.float32)})
            s = ma.MatchSamples(path, periods=PERIODS, orient='attack')
            rep = analytics.report(s, 'B-04', 0.0, 200.0, parts=ma.halves(PERIODS))
        self.assertEqual(rep['frame'], {'kind': 'attack', 'attacksRight': 'B'})
        self.assertEqual([round(h['average'][0], 2) for h in rep['halves']], [.3, .3])
        self.assertEqual([round(h['average'][1], 2) for h in rep['halves']], [.8, .8], 'turned round, not mirrored')
        self.assertEqual([h['zones']['thirds']['own'] for h in rep['halves']], [100, 100])
        self.assertEqual(rep['zones']['channels']['right'], 100, 'his side as the team attacks')


if __name__ == '__main__':
    unittest.main()
