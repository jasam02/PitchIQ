"""The key-moments data layer (soccer/moments/data.py and kits.py): owned frames turned into 5 Hz arrays (positions
smoothed within unbroken runs, velocities, unseen and uncertain positions left out), the possession record per sample
(settled spells, dead balls), the coach's roster corrections applied on load, the cache round trip, the camera's
footprint, and the kit colour names of the CAN-ISL prototypes.

Run: python -m unittest test_moments_data        (from this directory)
"""
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

import moments_synth as ms  # noqa: F401 - puts the gpu-tracker folder on the path
from soccer.moments import data as md
from soccer.moments import kits

L, W = 105.0, 68.0


def frames(n=100, speed=5.0, gap=None, unseen_at=None, low_conf_at=None):
    """Owned frames of one player running along x at `speed` m/s (25 fps), with an optional gap and bad frames."""
    out = []
    for k in range(n):
        x = 20.0+speed*k/25.0
        p = {'id': 'A-01', 'team': 'A', 'role': 'PLAYER', 'evidence': 'observed', 'pitch': [x/L, 30.0/W],
             'pitchConfidence': .9, 'pitchSigma': [.4, .5], 'identityConfidence': .85, 'box': [.1, .1, .01, .03]}
        if gap and gap[0] <= k < gap[1]:
            p = None
        elif unseen_at is not None and k == unseen_at:
            p['evidence'] = 'predicted'
        elif low_conf_at is not None and k == low_conf_at:
            p['pitchConfidence'] = .1
        out.append({'frame': 1000+k, 'time': 40.0+k/25.0, 'calibrated': True, 'pitchConfidence': .9,
                    'pitch': {'level': 'HIGH'}, 'view': [[0, 0], [.5, 0], [1, 0], [1, 1], [.5, 1], [0, 1]],
                    'ball': {'state': 'TRACKED', 'pitch': [.5, .5], 'confidence': .9, 'pitchConfidence': .9},
                    'calibration': {'H': [1, 0, 0, 0, 1, 0, 0, 0, 1]}, 'people': [p] if p else []})
    return out


def collect(fr, possession=None, fps=25.0):
    col = md._Collector(L, W, {'A-01': {'display': 'A-01', 'team': 'A', 'role': 'PLAYER'}})
    for f in fr:
        col.add_frame(f, 0)
    arrays, runs, changes = col.finish(fps, [{'index': 0, 'start': 0, 'end': 999, 'attacksRight': 'A'}], possession or {})
    return arrays, runs, col


def frames_at(fps, seconds, speed=5.0, noise=0.0, seed=0):
    """frames() at another frame rate: one player running along x at `speed` m/s for `seconds`, with optional
    independent position noise (m, sd) per frame."""
    rng = np.random.default_rng(seed)
    out = frames(int(round(seconds*fps)), speed)
    for k, f in enumerate(out):
        f['time'] = 40.0+k/fps
        x = 20.0+speed*k/fps+(rng.normal(0.0, noise) if noise else 0.0)
        f['people'][0]['pitch'] = [x/L, 30.0/W]
    return out


class CollectTests(unittest.TestCase):
    def test_grid_positions_and_velocity(self):
        arrays, _, _ = collect(frames())
        self.assertEqual(len(arrays['t']), 20)                         # every 5th of 100 frames
        mid = slice(int(arrays['obsPtr'][10]), int(arrays['obsPtr'][11]))
        self.assertAlmostEqual(float(arrays['vx'][mid][0]), 5.0, places=3)
        self.assertAlmostEqual(float(arrays['vy'][mid][0]), 0.0, places=3)
        self.assertAlmostEqual(float(arrays['x'][mid][0]), 20.0+5.0*50/25.0, places=3)
        self.assertTrue(np.all(arrays['calibrated']))
        self.assertEqual(arrays['H'].shape, (20, 9))

    def test_a_gap_starts_a_new_run_and_unseen_or_uncertain_positions_are_left_out(self):
        arrays, _, col = collect(frames(gap=(40, 60), unseen_at=10, low_conf_at=15))
        per = np.diff(arrays['obsPtr'])
        self.assertEqual(int(per[2]), 0)                              # frame 10 (sample 2) was only predicted
        self.assertEqual(int(per[3]), 0)                              # frame 15: pitch confidence 0.1
        self.assertTrue(np.all(per[8:12] == 0))                        # the gap
        first_after = int(arrays['obsPtr'][12])
        self.assertTrue(np.isfinite(arrays['vx'][first_after]))        # one-sided at the run's start
        self.assertEqual(col.evidence['predicted'], 1)

    def test_possession_spells_and_settled_samples(self):
        timeline = [{'t0': 40.0, 't1': 41.0, 'team': 'A', 'state': 'control', 'carrier': 'A-01', 'confidence': 'medium'},
                    {'t0': 41.0, 't1': 42.6, 'team': 'A', 'state': 'flight', 'carrier': None, 'confidence': 'medium'},
                    {'t0': 42.6, 't1': 44.0, 'team': None, 'state': 'dead', 'carrier': None, 'confidence': 'medium'}]
        arrays, runs, _ = collect(frames(), {'timeline': timeline})
        self.assertEqual(runs, [{'team': 'A', 't0': 40.0, 't1': 42.6}])  # control + flight of one team: one spell
        t = arrays['t']
        settled = arrays['possSettled']
        self.assertTrue(settled[np.argmin(abs(t-41.4))])
        self.assertFalse(settled[np.argmin(abs(t-40.2))])               # within a second of the spell's start
        self.assertEqual(int(arrays['possState'][np.argmin(abs(t-43.0))]), md.POSS_CODES['dead'])
        self.assertEqual(int(arrays['possCarrier'][np.argmin(abs(t-40.4))]), 0)


class HighFrameRateTests(unittest.TestCase):
    """Above HIGH_FPS (50, 59.94 fps videos) the frame counts are scaled to the video: 5 Hz samples, the same windows in
    seconds; 25 and 29.97 fps videos sample exactly as before."""

    def test_the_frame_counts(self):
        base = (md.GRID, md.SMOOTH_HALF, md.VEL_HALF, md.RUN_GAP)
        self.assertEqual(base, (5, 2, 5, 2))
        for fps in (None, 0, 24.0, 25.0, 29.97, 30.0, 37.5):
            self.assertEqual(md.sampling(fps), base, fps)
        self.assertEqual(md.sampling(50.0), (10, 4, 10, 4))
        self.assertEqual(md.sampling(59.94), (12, 5, 12, 5))
        self.assertEqual(md.sampling(60.0), (12, 5, 12, 5))

    def test_a_59_94_fps_match_samples_at_5_hz_with_the_25_fps_windows_in_seconds(self):
        a25, _, _ = collect(frames_at(25.0, 10.0), fps=25.0)
        a60, _, _ = collect(frames_at(59.94, 10.0), fps=59.94)
        self.assertEqual(len(a25['t']), 50)
        self.assertEqual(len(a60['t']), 50)                            # 600 frames, every 12th
        self.assertAlmostEqual(float(np.median(np.diff(a60['t']))), 12/59.94, places=6)
        mid = int(a60['obsPtr'][25])
        self.assertAlmostEqual(float(a60['vx'][mid]), 5.0, places=3)
        self.assertAlmostEqual(float(a60['x'][mid]), 20.0+5.0*float(a60['t'][25]-40.0), places=3)

    def test_the_velocity_noise_is_the_25_fps_one(self):
        # the same position noise per frame: the velocity over 0.4 s at both rates (more frames in the window at
        # 59.94 fps), not over 10 frames (0.17 s) as before, which doubled the speed noise
        def spread(fps):
            a, _, _ = collect(frames_at(fps, 60.0, noise=.3, seed=1), fps=fps)
            v = a['vx'][np.isfinite(a['vx'])]
            return float(np.std(v-5.0))
        s25, s60 = spread(25.0), spread(59.94)
        self.assertLess(s60, s25)
        md_old = (md.GRID, md.SMOOTH_HALF, md.VEL_HALF, md.RUN_GAP)
        try:
            md.sampling, keep = (lambda fps: md_old), md.sampling
            a, _, _ = collect(frames_at(59.94, 60.0, noise=.3, seed=1), fps=59.94)
        finally:
            md.sampling = keep
        v = a['vx'][np.isfinite(a['vx'])]
        self.assertGreater(float(np.std(v-5.0)), 1.8*s60)

    def test_the_fingerprint_changes_only_above_37_5_fps(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder/'assembly').mkdir()
            prints = {}
            for fps in (None, 25.0, 29.97, 50.0, 59.94):
                index = {'segments': []} if fps is None else {'segments': [], 'video': {'fps': fps}}
                (folder/'assembly'/'match.json').write_text(json.dumps(index), encoding='utf-8')
                h = md.hashlib.sha256(f'moments-data-{md.VERSION}-{md.GRID}-{md.SMOOTH_HALF}-{md.VEL_HALF}-{md.MAX_SIGMA_M}-'
                                      f'{md.MIN_PITCH_CONF}'.encode())
                h.update(md.hashlib.sha256(json.dumps(index).encode('utf-8')).digest())
                prints[fps] = (md.source_fingerprint(folder), h.hexdigest())
            for fps in (None, 25.0, 29.97):
                self.assertEqual(prints[fps][0], prints[fps][1], fps)     # what it always was
            for fps in (50.0, 59.94):
                self.assertNotEqual(prints[fps][0], prints[fps][1], fps)


class AnonymousPlayersTests(unittest.TestCase):
    """A match that ran with the match kits keeps team players without an identity as anonymous per-track people."""

    def frames(self):
        out = frames(20)
        for f in out:
            f['people'].append({'id': None, 'team': 'B', 'role': 'PLAYER', 'track': 17, 'state': 'uncertain', 'evidence': 'observed',
                                'pitch': [.6, .5], 'pitchConfidence': .9, 'pitchSigma': [.4, .5], 'identityConfidence': 0.0,
                                'box': [.5, .5, .01, .03]})
            f['people'].append({'id': None, 'team': None, 'role': 'UNKNOWN', 'track': 18, 'state': 'candidate', 'evidence': 'observed',
                                'pitch': [.3, .5], 'pitchConfidence': .9, 'pitchSigma': [.4, .5], 'box': [.3, .5, .01, .03]})
        return out

    def test_only_with_the_match_kits(self):
        for anonymous, expect in ((False, ['A-01']), (True, ['A-01', 'B-?s3t17'])):
            col = md._Collector(L, W, {}, anonymous)
            for f in self.frames():
                col.add_frame(f, 3)
            self.assertEqual([p['id'] for p in col.people], expect)
        self.assertTrue(col.people[1]['anonymous'])
        self.assertEqual((col.people[1]['display'], col.people[1]['team']), ('B-?', 'B'))
        self.assertNotIn('anonymous', col.people[0])

    def test_the_manifest_decides_and_the_fingerprint_changes_only_then(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            (folder/'assembly').mkdir()
            (folder/'assembly'/'match.json').write_text(json.dumps({'segments': []}), encoding='utf-8')
            self.assertFalse(md.match_kits(folder))
            plain = md.source_fingerprint(folder)
            (folder/'manifest.json').write_text(json.dumps({'kits': None}), encoding='utf-8')
            self.assertFalse(md.match_kits(folder))
            self.assertEqual(md.source_fingerprint(folder), plain)
            (folder/'manifest.json').write_text(json.dumps({'kits': {'model': {'locked': True}}}), encoding='utf-8')
            self.assertTrue(md.match_kits(folder))
            self.assertNotEqual(md.source_fingerprint(folder), plain)


class CorrectionsAndCacheTests(unittest.TestCase):
    def scene(self):
        s = ms.Scene(30, 'A')
        p1 = s.add('A', 30, 0)
        p2 = s.add('A', 40, 10)
        p3 = s.add('B', 50, 0)
        s.hide(p1, 25, 40)
        s.hide(p2, 10, 25)                              # never seen together with p1: a merge candidate
        return s, p1, p2, p3

    def test_merge_exclude_and_team_override(self):
        s, p1, p2, p3 = self.scene()
        data = s.build()
        rows_before = len(data.pid)
        md.apply_corrections(data, aliases={'A-02': 'A-01'}, excluded={'B-01'}, teams={'A-01': 'B'})
        self.assertEqual([p['id'] for p in data.people], ['A-01', 'B-01'])
        self.assertEqual(data.people[0]['team'], 'B')
        self.assertNotIn(1, set(data.pid.tolist()))     # B-01's rows are gone (it is index 1 after the merge)
        self.assertLess(len(data.pid), rows_before)
        self.assertEqual(int(data.obsPtr[-1]), len(data.pid))

    def test_save_and_load_round_trip(self):
        s, *_ = self.scene()
        data = s.build()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'data.npz'
            md.save(data, path)
            back = md.load(path)
        for k in md.SAMPLE_FIELDS+md.OBS_FIELDS:
            np.testing.assert_array_equal(np.asarray(getattr(back, k)), np.asarray(getattr(data, k)), err_msg=k)
        self.assertEqual(back.people, data.people)


class FootprintAndKitsTests(unittest.TestCase):
    def test_footprint_contains_and_share(self):
        half = np.array([[0, 0], [26, 0], [52.5, 0], [52.5, 68], [26, 68], [0, 68]], float)
        self.assertTrue(md.footprint_contains(half, np.array([10.0]), np.array([30.0]))[0])
        self.assertFalse(md.footprint_contains(half, np.array([80.0]), np.array([30.0]))[0])
        self.assertAlmostEqual(md.view_share(half, L, W), .5, delta=.05)
        self.assertEqual(md.view_share(np.full((6, 2), np.nan), L, W), 0.0)

    def test_the_can_isl_prototypes_are_white_and_red(self):
        a = [0.0144, 0.0562, 0.1796, 0.7066, 0.0005, 0.0016, 0.0016, 0.0046, 0.0076, 0.0213, 0.0003, 0.0009, 0.0, 0.0,
             0.0, 0.0, 0.0001, 0.0003, 0.0, 0.0001, 0.0001, 0.0006, 0.0005, 0.0031]
        b = [0.0025, 0.0086, 0.0033, 0.0075, 0.0838, 0.2222, 0.0161, 0.0247, 0.0023, 0.0037, 0.0, 0.0, 0.0, 0.0, 0.0,
             0.0, 0.0, 0.0, 0.0, 0.0, 0.0006, 0.0066, 0.13, 0.4881]
        self.assertEqual(kits.team_kits({'teams': {'prototypes': {'A': a, 'B': b}}}), {'A': 'white', 'B': 'red'})
        self.assertEqual(kits.team_kits({'teams': {'prototypes': {'A': a, 'B': a}}}), {'A': None, 'B': None})

    # the prototypes of five other matches (normalised), named as their video shows them (Dec 14)
    SEEN = {
        'bos_A': [0.0253, 0.3175, 0.2939, 0.2768, 0.0006, 0.0011, 0.0091, 0.0103, 0.0119, 0.0132, 0.0001, 0.0001, 0.0, 0.0,
            0.0007, 0.0011, 0.0071, 0.0144, 0.0035, 0.0105, 0.0004, 0.0016, 0.0002, 0.0006],
        'bos_B': [0.3929, 0.3725, 0.0759, 0.0062, 0.0029, 0.0029, 0.0247, 0.0225, 0.0261, 0.0197, 0.0006, 0.0004, 0.0001,
            0.0001, 0.0048, 0.0011, 0.0274, 0.0085, 0.0061, 0.0022, 0.0006, 0.0003, 0.0007, 0.0007],
        'bay_B': [0.2411, 0.3462, 0.1139, 0.0217, 0.0017, 0.0019, 0.0128, 0.0109, 0.0355, 0.0274, 0.0015, 0.0013, 0.0013,
            0.0012, 0.034, 0.0201, 0.0825, 0.0389, 0.0032, 0.0012, 0.0002, 0.0001, 0.0007, 0.0008],
        'ama_A': [0.1804, 0.1373, 0.0352, 0.0166, 0.0018, 0.0029, 0.0038, 0.0033, 0.0102, 0.0065, 0.0128, 0.007, 0.0157,
            0.0077, 0.1754, 0.1239, 0.1357, 0.1142, 0.0033, 0.0036, 0.0005, 0.0005, 0.0007, 0.001],
        'ama_B': [0.0501, 0.1304, 0.1082, 0.2562, 0.0209, 0.0401, 0.0281, 0.0437, 0.0196, 0.0314, 0.0057, 0.0082, 0.0041,
            0.006, 0.0191, 0.0439, 0.0344, 0.0888, 0.0105, 0.0324, 0.0023, 0.0053, 0.0037, 0.0069],
        'bar_B': [0.0969, 0.2812, 0.0592, 0.0024, 0.0027, 0.002, 0.0065, 0.0032, 0.0322, 0.0169, 0.0069, 0.0036, 0.0023,
            0.001, 0.0413, 0.0351, 0.1566, 0.1276, 0.0287, 0.0258, 0.0222, 0.0203, 0.0131, 0.0122],
        'rma_B': [0.0714, 0.3132, 0.0447, 0.0024, 0.0646, 0.0788, 0.0714, 0.0764, 0.0439, 0.044, 0.0009, 0.0005, 0.0001,
            0.0, 0.0001, 0.0, 0.0012, 0.0005, 0.0076, 0.0034, 0.0337, 0.0195, 0.0689, 0.0527],
    }

    def test_white_and_navy_kits_are_not_called_grey(self):
        # Bosnia v Qatar: white against navy (it was 'light grey' against 'grey'); PSG's navy against Bayern
        self.assertEqual(kits.team_kits({'teams': {'prototypes': {'A': self.SEEN['bos_A'], 'B': self.SEEN['bos_B']}}}),
                         {'A': 'white', 'B': 'dark'})
        self.assertEqual(kits.kit_name(self.SEEN['bay_B']), 'navy')

    def test_a_blue_kit_over_both_blue_bins_and_a_plain_white_one_are_named(self):
        # the amateur match: royal blue against white (neither was named); PSG's blue against Barcelona
        self.assertEqual(kits.team_kits({'teams': {'prototypes': {'A': self.SEEN['ama_A'], 'B': self.SEEN['ama_B']}}}),
                         {'A': 'blue', 'B': 'white'})
        self.assertEqual(kits.kit_name(self.SEEN['bar_B']), 'blue')

    def test_a_striped_kit_is_still_not_named(self):
        self.assertIsNone(kits.kit_name(self.SEEN['rma_B']), "Barcelona's stripes: no colour holds enough of the shirt")


if __name__ == '__main__':
    unittest.main()
