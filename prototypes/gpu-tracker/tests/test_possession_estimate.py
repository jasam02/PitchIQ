"""The possession estimate (soccer/possession_v2.py, the section 'the estimate'; fullmatch/possession_match.py's estimate
file): every second of in-play time given to team A, team B or neither, the "45 / 15 / 40" of a broadcast.

What is checked:
- the per-frame shares: named frames count as named (contested and free as neither), unresolved ones take the estimate's
  probabilities, excluded frames nothing; a frame without probabilities takes the model's long-run shares;
- whole percentages add up to 100; a range under ESTIMATE_MIN_LIVE seconds gives none;
- the match clock's 15-minute periods (a regular half with stoppage time, a short youth half, extra time);
- a ball hidden for seconds between the same team's control is the estimate's (the measured rates carry the team
  across the gap) where the decoding's own probabilities drift toward an even split;
- where each team had the ball (thirds in its own attacking direction, field tilt), where it won and lost it, its
  possession spells (through short unresolved gaps only), and ranges worked out from the per-run shares;
- a Segment run's record carries its estimate; a match's estimate is stored beside its record, which is never rewritten
  (the coaching report keys on the record), and is made again when it is missing or of another version.

Run:  python -m unittest test_possession_estimate      (from this directory; a few seconds)
"""
import gzip
import json
import os
import shutil
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from soccer import possession_v2 as pv  # noqa: E402
import possession_v2_synth as sy  # noqa: E402


def nowhere(t):
    return None


def hidden_gap_scene(gap=(14.0, 24.0), seconds=40.0):
    """A keeps the ball at A01's feet, the ball is not seen for the gap (longer than the 4 s the last player seen on it
    counts for) with nobody of B near, then A has it again."""
    a01 = sy.lerp([(0, 40, 30), (seconds, 52, 31)])
    a02 = sy.lerp([(0, 44, 36), (seconds, 55, 36)])
    b01 = sy.lerp([(0, 62, 20), (seconds, 66, 22)])
    sc = sy.Scene(seconds).player('A01', 'A', a01).player('A02', 'A', a02).player('B01', 'B', b01)
    sc.ball(sy.switch((gap[0], sy.at(a01)), (gap[1], nowhere), (seconds+1, sy.at(a01))))
    return sc


class Frames(unittest.TestCase):
    def test_named_frames_count_as_named_and_unresolved_ones_take_the_probabilities(self):
        code = np.array([0, 1, 2, 3, 4, 4, 6, 5])
        post = np.zeros((8, pv.NS))
        post[4] = [.5, .2, .1, .0, .1, .1]          # A .5, B .2, neither .3
        post[5] = np.nan                             # no probabilities: the model's long-run shares
        soft = pv.estimate_frames({'code': code}, post)
        np.testing.assert_allclose(soft[0], [1, 0, 0])
        np.testing.assert_allclose(soft[1], [0, 1, 0])
        np.testing.assert_allclose(soft[2], [0, 0, 1])
        np.testing.assert_allclose(soft[3], [0, 0, 1])
        np.testing.assert_allclose(soft[4], [.5, .2, .3])
        np.testing.assert_allclose(soft[5], pv._stationary())
        self.assertAlmostEqual(soft[5][0], soft[5][1], msg='the long-run shares favour neither team')
        np.testing.assert_allclose(soft[6], [0, 0, 0], err_msg='a stoppage counts for nobody')
        np.testing.assert_allclose(soft[7], [0, 0, 0], err_msg='a possible stoppage is left out too')

    def test_whole_percentages_add_up_to_100(self):
        for values in ([1, 1, 1], [33.34, 33.33, 33.33], [612.4, 61.0, 1046.4], [0, 5, 0], [.2, .3, 99.5]):
            out = pv._whole(values)
            self.assertEqual(sum(out), 100, values)
            self.assertTrue(all(o >= 0 for o in out))
        self.assertEqual(pv._whole([0, 0, 0]), [0, 0, 0])

    def test_a_short_range_has_no_percentages(self):
        S = pv._share_block([10.0, 5.0, 1.0], 16.0, 12.0)
        self.assertTrue(S['insufficient'])
        self.assertIsNone(S['percent'])
        S = pv._share_block([300.0, 600.0, 60.0], 960.0, 700.0)
        self.assertFalse(S['insufficient'])
        self.assertEqual(sum(S['whole'].values()), 100)
        self.assertEqual(S['level'], 'solid')
        self.assertEqual(pv._share_block([300.0, 600.0, 60.0], 960.0, 500.0)['level'], 'rough')
        self.assertEqual(pv._share_block([300.0, 600.0, 60.0], 960.0, 300.0)['level'], 'very rough')


class Periods(unittest.TestCase):
    def test_a_regular_half_with_stoppage_time(self):
        p = pv.match_periods([{'t0': 15.0, 't1': 15.0+47*60}])
        self.assertEqual([(q['from'], q['to'], q['plus']) for q in p], [(0, 15, False), (15, 30, False), (30, 45, True)])
        self.assertAlmostEqual(p[0]['t1'], 15.0+900)
        self.assertAlmostEqual(p[-1]['t1'], 15.0+47*60, msg='the last period takes the stoppage time')

    def test_the_second_half_counts_on_and_extra_time(self):
        halves = [{'t0': 0.0, 't1': 2700.0}, {'t0': 3600.0, 't1': 3600.0+46*60}, {'t0': 7000.0, 't1': 7900.0}, {'t0': 8000.0, 't1': 8960.0}]
        p = pv.match_periods(halves)
        self.assertEqual([(q['half'], q['from'], q['to'], q['plus']) for q in p],
                         [(0, 0, 15, False), (0, 15, 30, False), (0, 30, 45, False), (1, 45, 60, False), (1, 60, 75, False),
                          (1, 75, 90, True), (2, 90, 105, False), (3, 105, 120, True)])

    def test_a_short_youth_half_ends_at_its_own_minute(self):
        p = pv.match_periods([{'t0': 0.0, 't1': 35*60.0}, {'t0': 2400.0, 't1': 2400.0+30*60+12}])
        self.assertEqual([(q['from'], q['to'], q['plus']) for q in p], [(0, 15, False), (15, 30, False), (30, 35, False), (45, 60, False), (60, 75, False)])
        self.assertAlmostEqual(p[-1]['t1'], 2400.0+30*60+12, msg='a few seconds past the last whole period join it')


class Estimate(unittest.TestCase):
    def test_a_hidden_ball_between_the_same_teams_control_stays_with_it(self):
        p = pv._analyse_parts(hidden_gap_scene().result())
        T, out, post = p['T'], p['out'], p['post']
        gap = (T['t'] >= 19.0) & (T['t'] < 23.0)
        self.assertGreater(np.mean(out['code'][gap] == 4), .5, 'the record does not name the middle of a 10 s hidden ball')
        post_est = pv.estimate_posterior(T, p['M'], p['decoded'], starts=p['starts'])
        soft = pv.estimate_frames(out, post_est)
        own = pv.estimate_frames(out, post)          # the same, with the decoding's faster rates
        self.assertGreater(soft[gap, 0].mean(), .8, 'the estimate gives the gap to the team that had the ball both sides')
        self.assertGreater(soft[gap, 0].mean(), own[gap, 0].mean()+.1, 'the decoding\'s own probabilities drift toward an even split')
        w = pv.weights(T)
        live = np.isin(out['code'], pv.LIVE_CODES)
        np.testing.assert_allclose(soft[live].sum(axis=1), 1.0, atol=1e-9, err_msg='every second of in-play time is given away once')
        self.assertAlmostEqual(float((soft*w[:, None]).sum()), float(w[live].sum()), places=6)

    def test_compute_carries_the_estimate_and_it_adds_up(self):
        rec = pv.compute(hidden_gap_scene().result())
        est = rec['estimate']
        S = est['match']['shares']
        self.assertEqual(est['version'], pv.ESTIMATE_VERSION)
        self.assertEqual(sum(S['whole'].values()), 100)
        self.assertGreater(S['percent']['A'], 85)
        self.assertLess(S['resolved'], 1.0)
        self.assertTrue(est['directions'], 'a Segment run takes its directions from its goal ends')
        self.assertEqual(len(est['runs']['a']), len(rec['timeline']['t0']))
        R = pv.estimate_range(rec, est['runs'])
        self.assertAlmostEqual(R['percent']['A'], S['percent']['A'], delta=1.0, msg='the per-run shares give the whole back')
        part = pv.estimate_range(rec, est['runs'], 0.0, 3.0)
        self.assertTrue(part['insufficient'], 'three seconds are not enough for percentages')
        self.assertAlmostEqual(part['seconds']['A'], 3.0, delta=.1)
        self.assertAlmostEqual(pv.estimate_range(rec, est['runs'], 0.0, 40.0)['live'], 40.0, delta=.1)

    def test_thirds_field_tilt_turnovers_and_spells(self):
        # A (defending the left goal, attacking right) keeps the ball deep in B's half, then B wins it in the middle third
        a09 = sy.lerp([(0, 80, 30), (25, 86, 32), (40, 88, 30)])
        b04 = sy.lerp([(0, 70, 40), (25, 60, 38), (40, 50, 36)])
        ball = sy.switch((25, sy.at(a09)), (25.4, lambda t: (73.0, 35.0)), (41, sy.at(b04, -.4)))
        sc = sy.Scene(40).player('A09', 'A', a09).player('B04', 'B', b04).ball(ball)
        rec = pv.compute(sc.result())
        M = rec['estimate']['match']
        zA, zB = M['territory']['A'], M['territory']['B']
        self.assertGreater(zA['share']['attacking'], .9, 'A had the ball in its attacking third (x > 70 m, attacking right)')
        self.assertGreater(zB['share']['middle']+zB['share']['defensive'], .9, 'B (attacking left) had it between 50 and 70 m')
        self.assertGreater(M['territory']['tilt']['A'], .9)
        won = M['turnovers']['won']['B']
        self.assertEqual(won['total'], 1)
        self.assertEqual(won['unknown'], 0)
        self.assertEqual(M['turnovers']['lost']['A']['total'], 1)
        self.assertEqual(M['turnovers']['lost']['A']['attacking'], 1, 'A lost it in its attacking third (its last touch at 86-87 m)')
        # the confirmed changes by the same places (audit ANA-11): the one change, seen from A's last touch to B's control
        change = rec['changes'][0] if rec.get('changes') else None
        sure = 1 if change and change.get('confidence') == 'high' else 0
        self.assertEqual(won['confirmed'], {'defensive': 0, 'middle': sure, 'attacking': 0, 'unknown': 0, 'total': sure})
        self.assertEqual(won['high'], sure)
        self.assertEqual(M['turnovers']['lost']['A']['confirmed']['attacking'], sure)
        self.assertEqual(M['turnovers']['lost']['B']['confirmed']['total'], 0)
        spells = M['spells']
        self.assertEqual(spells['A']['count'], 1)
        self.assertGreater(spells['A']['longest'][0]['seconds'], 24.0)
        self.assertEqual(spells['A']['sustained'], 1)
        self.assertEqual(spells['B']['count'], 1)

    def test_without_directions_there_are_no_thirds(self):
        result = hidden_gap_scene().result()
        result['tactical']['goalEnds'] = {}
        est = pv.compute(result)['estimate']
        self.assertFalse(est['directions'])
        self.assertIsNone(est['match']['territory']['A']['share'])
        self.assertIsNone(est['match']['territory']['tilt'])
        self.assertTrue(est['notes'])

    def test_spells_run_through_short_gaps_only(self):
        runs = [(0.0, 5.0, 0), (5.0, 6.5, 4), (6.5, 12.0, 0), (12.0, 16.0, 4), (16.0, 20.0, 0), (20.0, 20.5, 3), (20.5, 40.0, 1),
                (41.0, 45.0, 1)]
        s = pv._spells(runs)
        self.assertEqual([(x['t0'], x['t1']) for x in s['A']['longest']], [(0.0, 12.0), (16.0, 20.0)],
                         'a 1.5 s gap joins, a 4 s gap ends the spell')
        self.assertEqual(s['B']['count'], 2, 'a hole in the frames (40-41 s) ends a spell')
        self.assertEqual(s['B']['sustained'], 1)
        self.assertEqual(s['A']['meanSeconds'], 8.0)


class MatchFile(unittest.TestCase):
    """fullmatch/possession_match.py: the estimate stored beside the record, which is never rewritten."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        folder = self.folder = os.path.join(self.dir, 'match')
        os.makedirs(os.path.join(folder, 'assembly', 'views'))
        result = hidden_gap_scene().result()
        with gzip.open(os.path.join(folder, 'assembly', 'views', 's0.json.gz'), 'wt', encoding='utf-8') as fh:
            json.dump(result, fh)
        size = os.path.getsize(os.path.join(folder, 'assembly', 'views', 's0.json.gz'))
        index = {'segments': [{'index': 0, 'view': 'views/s0.json.gz', 'viewBytes': size, 'cut0': 0, 'cut1': 10**9}],
                 'periods': [{'index': 0, 'name': 'first half', 'start': 0.0, 'end': 40.0, 'attacksRight': 'A'}]}
        with open(os.path.join(folder, 'assembly', 'match.json'), 'w', encoding='utf-8') as fh:
            json.dump(index, fh)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_estimate_sits_beside_the_record_and_the_record_is_never_rewritten(self):
        from pathlib import Path
        from fullmatch import possession_match as pm
        folder = Path(self.folder)
        rec = pm.build(folder, None)
        intel = folder/'assembly'/'intel'
        record_file = intel/f"possession2-{rec['fingerprint']}.json"
        est_file = intel/f"{pm.ESTIMATE_PREFIX}{rec['fingerprint']}.json"
        self.assertTrue(record_file.exists() and est_file.exists())
        est = pm.latest_estimate(folder, rec)
        self.assertEqual(est['record'], rec['fingerprint'])
        self.assertTrue(est['directions'], 'the periods\' attacking directions are used')
        self.assertNotIn('estimate', json.loads(record_file.read_text(encoding='utf-8')), 'the record file holds no estimate')
        before = record_file.read_bytes()
        stamp = record_file.stat().st_mtime_ns
        # an estimate of another version (or none) is made again from the stored record, which stays as it was
        data = json.loads(est_file.read_text(encoding='utf-8'))
        data['version'] = -1
        est_file.write_text(json.dumps(data), encoding='utf-8')
        self.assertIsNone(pm.latest_estimate(folder, rec))
        again = pm.build(folder, None)
        self.assertEqual(again['fingerprint'], rec['fingerprint'])
        self.assertEqual(record_file.read_bytes(), before)
        self.assertEqual(record_file.stat().st_mtime_ns, stamp)
        self.assertEqual(pm.latest_estimate(folder, rec)['version'], pv.ESTIMATE_VERSION)
        est_file.unlink()
        pm.build(folder, None)
        self.assertTrue(est_file.exists())
        self.assertEqual(record_file.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in intel.glob(f'{pm.ESTIMATE_PREFIX}*')), [est_file.name], 'one estimate file')

    def test_phase_possession(self):
        from pathlib import Path
        from fullmatch import possession_match as pm
        rec = pm.build(Path(self.folder), None)
        poss = pm.phase_possession(rec, pm.latest_estimate(Path(self.folder), rec))
        n = len(rec['timeline']['t0'])
        for key in ('t0', 't1', 'live', 'A', 'B'):
            self.assertEqual(len(poss[key]), n)
        self.assertTrue(np.all(poss['A']+poss['B'] <= 1.0+1e-9))
        self.assertGreater(float(((poss['t1']-poss['t0'])*poss['A']).sum()), 10.0)
        self.assertIsNone(pm.phase_possession(rec, None))
        self.assertIsNone(pm.phase_possession(rec, {'runs': {'a': [1], 'b': [0]}}), 'runs of another timeline are refused')


if __name__ == '__main__':
    unittest.main()
