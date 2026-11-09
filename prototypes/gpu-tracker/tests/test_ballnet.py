"""BallNet (soccer/ballnet.py), its fast runner (soccer/ballnet_runner.py) and the tracker over its peaks
(soccer/ball_track.py): shapes, targets and peaks; the GPU warp matching OpenCV's; and what the decoder must keep,
bridge, leave out and never invent."""
import math
import unittest

import numpy as np

import scene  # noqa: F401  (sys.path)
from soccer import ball_track, ballnet

try:
    import torch
    CUDA = torch.cuda.is_available()
except ImportError:   # pragma: no cover
    torch, CUDA = None, False

W, H, FPS = 1280, 720, 25.0


def person(track, x, y, h=72):
    w = h*.38
    return {'track': track, 'box': [(x-w/2)/W, (y-h)/H, w/W, h/H]}


def frames(n, people=()):
    return [{'frame': i, 'time': i/FPS, 'people': list(people)} for i in range(n)]


def still(n):
    return [(np.eye(3).tolist(), True, False)]*n


class Network(unittest.TestCase):
    def test_output_is_a_stride_2_map(self):
        net = ballnet.BallNet().eval()
        x = torch.zeros(1, 15, 64, 96)
        with torch.no_grad():
            y = net(x)
        self.assertEqual(tuple(y.shape), (1, 1, 32, 48))
        self.assertLess(float(torch.sigmoid(y).max()), .05)   # starts unsure everywhere (bias -4.6)

    def test_target_peaks_at_the_ball(self):
        t = ballnet.gaussian_target(40, 60, [(51.0, 31.0, 8.0)])
        v, u = np.unravel_index(np.argmax(t), t.shape)
        self.assertEqual((u, v), (25, 15))               # (51/2-.5, 31/2-.5) rounded
        self.assertEqual(t[v, u], 1.0)
        self.assertLess(t[v, u+4], .2)

    def test_peaks_give_input_pixels_with_subcell_precision(self):
        logits = torch.full((40, 60), -8.0)
        logits[15, 25], logits[15, 26] = 3.0, 3.0      # two equal cells: the centre lies between them
        pk = ballnet.peaks(logits, k=3, floor=.5)
        self.assertEqual(len(pk), 1)
        x, y, s = pk[0]
        self.assertAlmostEqual(x, 52.0, delta=.6)          # cells 25 and 26 at stride 2: centres 51 and 53
        self.assertAlmostEqual(y, 31.0, delta=.6)
        self.assertGreater(s, .9)

    def test_stack_pads_to_a_multiple_of_16_and_aligns_neighbours(self):
        f = [np.zeros((30, 40, 3), np.uint8) for _ in range(3)]
        f[0][10, 12] = 255                                 # a dot in the previous frame, 5 px left of where the camera puts it now
        T = np.array([[1, 0, 5], [0, 1, 0], [0, 0, 1.0]])
        x = ballnet.stack(f, [T, None, None])
        self.assertEqual(x.shape, (9, 32, 48))
        self.assertGreater(x[0, 10, 17], .9)               # carried into the middle frame's pixels


@unittest.skipUnless(CUDA, 'needs a CUDA GPU')
class RunnerWarp(unittest.TestCase):
    def test_gpu_warp_matches_opencv(self):
        import cv2
        from soccer.ballnet_runner import BallRunner
        rng = np.random.default_rng(0)
        img = rng.integers(0, 255, (72, 128, 3), np.uint8)
        T = np.array([[1.01, .002, 3.3], [-.003, .99, -2.1], [1e-6, 0, 1.0]])
        ref = cv2.warpPerspective(img, T, (128, 72), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)/255
        r = BallRunner.__new__(BallRunner)
        r.device, r._grid = 'cuda', None
        t = torch.from_numpy(img).cuda().permute(2, 0, 1).float()/255
        got = r._warp(t, T, 72, 128).permute(1, 2, 0).cpu().numpy()
        self.assertLess(float(np.abs(got[2:-2, 2:-2]-ref[2:-2, 2:-2]).mean()), .01)


class Tracker(unittest.TestCase):
    def decode(self, peaks, people=()):
        fr = frames(len(peaks), people)
        ball_track.finalize(fr, peaks, still(len(peaks)), W, H)
        return fr

    def test_follows_the_ball_and_bridges_a_short_hide(self):
        peaks = []
        for i in range(40):
            x = 300+6*i                                       # 6 px a frame: ~4 m/s at the default 36 px per metre
            peaks.append([] if 15 <= i < 22 else [(x, 400.0, .9)])
        fr = self.decode(peaks)
        for i in range(40):
            b = fr[i]['ball']
            self.assertIn(b['state'], ('TRACKED', 'MISSING'), i)
            self.assertAlmostEqual(b['center'][0]*W, 300+6*i, delta=2.0, msg=i)
        self.assertEqual(fr[18]['ball']['origin'], 'INTERPOLATION')
        self.assertGreater(fr[18]['ball']['uncertaintyPx'], fr[5]['ball']['uncertaintyPx'])

    def test_a_still_white_speck_never_takes_the_path_while_the_ball_is_hidden(self):
        # the ball rolls, is hidden for 15 frames; a doubtful still speck far away is seen the whole time
        peaks = []
        for i in range(50):
            pk = [(900.0, 200.0, .3)]
            if not 20 <= i < 35:
                pk.append((300+5*i, 400.0, .92))
            peaks.append(pk)
        fr = self.decode(peaks)
        for i in range(50):
            b = fr[i]['ball']
            if b['state'] != 'UNKNOWN':
                self.assertLess(abs(b['center'][0]*W-(300+5*i)), 30, i)

    def test_an_isolated_doubtful_peak_is_not_shown(self):
        peaks = [[] for _ in range(30)]
        peaks[12] = [(500.0, 300.0, .45)]
        fr = self.decode(peaks)
        self.assertTrue(all(f['ball']['state'] == 'UNKNOWN' for f in fr))

    def test_nothing_is_invented_long_after_the_last_sighting(self):
        peaks = [[(400+8*i, 300.0, .95)] for i in range(10)]+[[] for _ in range(60)]
        fr = self.decode(peaks)
        shown_after = [i for i in range(10, 70) if fr[i]['ball']['state'] != 'UNKNOWN']
        self.assertTrue(shown_after, 'a short extrapolation is expected')
        self.assertLessEqual(max(shown_after)-9, int(ball_track.EXTRAPOLATE_S*FPS)+1)

    def test_a_still_thing_nobody_comes_near_is_not_the_match_ball(self):
        # a sure, still blob in open grass for 40 frames, no player anywhere near: a speck or a spare ball
        peaks = [[(700.0, 400.0, .7)] for _ in range(40)]
        fr = self.decode(peaks, people=[person(1, 200, 600)])
        self.assertTrue(all(f['ball']['state'] == 'UNKNOWN' for f in fr))

    def test_a_still_ball_at_a_player_is_kept(self):
        # the same blob with a player standing at it (a ball placed for a kick-off or a free kick)
        peaks = [[(700.0, 400.0, .7)] for _ in range(40)]
        fr = self.decode(peaks, people=[person(1, 712, 404)])
        self.assertTrue(all(f['ball']['state'] == 'TRACKED' for f in fr))

    def test_the_ball_among_the_players_beats_a_sharper_one_far_away(self):
        # a sharp still spare ball far from everyone and a less sure moving ball among the players, both all the time
        peaks = [[(150.0, 650.0, .97), (500+4*i, 400.0, .6)] for i in range(40)]
        ppl = [person(1, 480, 404), person(2, 640, 410), person(3, 560, 380)]
        fr = self.decode(peaks, people=ppl)
        for i in range(40):
            b = fr[i]['ball']
            self.assertNotEqual(b['state'], 'UNKNOWN', i)
            self.assertLess(abs(b['center'][0]*W-(500+4*i)), 15, i)

    def test_a_jump_faster_than_any_shot_is_not_the_same_ball(self):
        # a sure ball at x=300 for 10 frames, then a sure peak 900 px away (25 m in 1/25 s at 36 px/m) for 10 frames
        peaks = [[(300.0, 400.0, .95)] for _ in range(10)]+[[(1200.0, 400.0, .95)] for _ in range(10)]
        fr = self.decode(peaks, people=[person(1, 310, 404), person(2, 1190, 404)])   # a player at each (kept as balls)
        # both stretches are shown, but no frame interpolates between them
        self.assertEqual(sum(f['ball']['state'] == 'TRACKED' for f in fr), 20)
        self.assertTrue(all(fr[i]['ball']['origin'] != 'INTERPOLATION' for i in range(20)))


class WhereItIsGoing(unittest.TestCase):
    def test_velocity_heading_and_rolling_forecast(self):
        fr = []
        for i in range(30):
            x = 30.0+10.0*i/FPS                    # 10 m/s along the pitch's length
            fr.append({'time': i/FPS, 'ball': {'state': 'TRACKED', 'pitch': [x/105.0, 34.0/68.0]}})
        ball_track.velocities(fr)
        b = fr[15]['ball']
        self.assertAlmostEqual(b['pitchVelocity'][0], 10.0, delta=.05)
        self.assertAlmostEqual(b['pitchVelocity'][1], 0.0, delta=.05)
        self.assertAlmostEqual(b['heading'], 0.0, delta=.5)
        ahead = b['forecast']['pitch'][0]*105.0-b['pitch'][0]*105.0
        self.assertAlmostEqual(ahead, 10*.5-.5*ball_track.ROLL_DECEL*.25, delta=.05)

    def test_untrusted_or_impossible_pitch_motion_gives_no_velocity(self):
        fr = []
        for i in range(30):
            x = 30.0+80.0*i/FPS                    # 80 m/s: the registration moving, not the ball
            fr.append({'time': i/FPS, 'ball': {'state': 'TRACKED', 'pitch': [x/105.0, .5], 'pitchConfidence': .9}})
        ball_track.velocities(fr)
        self.assertNotIn('pitchVelocity', fr[15]['ball'])
        slow = [{'time': i/FPS, 'ball': {'state': 'TRACKED', 'pitch': [(30.0+5*i/FPS)/105.0, .5], 'pitchConfidence': .3}} for i in range(30)]
        ball_track.velocities(slow, min_confidence=.5)
        self.assertNotIn('pitchVelocity', slow[15]['ball'])

    def test_a_ball_at_rest_gets_no_forecast(self):
        fr = [{'time': i/FPS, 'ball': {'state': 'TRACKED', 'pitch': [.5, .5]}} for i in range(20)]
        ball_track.velocities(fr)
        self.assertNotIn('forecast', fr[10]['ball'])
        self.assertEqual(fr[10]['ball']['pitchVelocity'], [0.0, 0.0])


if __name__ == '__main__':
    unittest.main()
