"""BallNet (soccer/ballnet.py), its fast runner (soccer/ballnet_runner.py) and the tracker over its peaks
(soccer/ball_track.py): shapes, targets and peaks; the GPU warp matching OpenCV's; and what the decoder must keep,
bridge, leave out and never invent."""
import math
import unittest
from unittest import mock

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

    def test_an_ensemble_fuses_its_members_peaks_by_the_mean_score(self):
        a = [(100.0, 50.0, .8), (300.0, 90.0, .6)]
        b = [(101.0, 51.0, .4), (500.0, 20.0, .9)]
        fused = ballnet.fuse_peaks([a, b], px=4.0, floor=.02, k=10)
        by = {(round(x), round(y)): sc for x, y, sc in fused}
        self.assertAlmostEqual(by[(100, 50)], .6)            # seen by both: (.8 + .4) / 2, placed between them
        self.assertAlmostEqual(by[(500, 20)], (.9+.02)/2)    # seen by one: the other counts the floor
        self.assertAlmostEqual(by[(300, 90)], (.6+.02)/2)
        self.assertEqual([round(sc, 3) for _, _, sc in fused], sorted([round(sc, 3) for _, _, sc in fused], reverse=True))

    def test_an_ensemble_checkpoint_loads_and_gives_one_map_per_member(self):
        import os
        import tempfile
        nets = [ballnet.BallNet(), ballnet.BallNet()]
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for k, net in enumerate(nets):
                path = os.path.join(d, f'm{k}.pt')
                torch.save({'model': net.state_dict(), 'offsets': list(ballnet.OFFSETS), 'widths': list(ballnet.WIDTHS), 'version': f'm{k}'}, path)
                paths.append(path)
            out = os.path.join(d, 'ens.pt')
            self.assertEqual(ballnet.save_ensemble(paths, out), 'm0+m1')
            ens = ballnet.load(out, 'cpu')
        self.assertEqual(ens.version, 'm0+m1')
        self.assertEqual(ens.offsets, tuple(ballnet.OFFSETS))
        x = torch.zeros(1, 15, 32, 48)
        with torch.no_grad():
            maps = ens.each(x)
            mean = ens(x)
        self.assertEqual(len(maps), 2)
        self.assertEqual(tuple(mean.shape), (1, 1, 16, 24))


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


@unittest.skipUnless(torch is not None, 'needs torch')
class FrameStep(unittest.TestCase):
    # the network's frame offsets count frames of 25-30 fps video (all its training footage): at 50 or 59.94 fps each is
    # stretched by 2 so that the input spans the same time
    def test_the_step_is_the_frame_rate_over_25(self):
        self.assertEqual([ballnet.frame_step(f) for f in (25, 29.97, 30, 37, 37.5, 48, 50, 59.94, 60, 100, 120)],
                         [1, 1, 1, 1, 2, 2, 2, 2, 2, 4, 5])
        for bad in (None, 0, -5, float('nan'), float('inf'), 'x'):
            self.assertEqual(ballnet.frame_step(bad), 1, bad)

    @unittest.skipUnless(CUDA, 'the runner needs a CUDA GPU')
    def test_the_runner_stretches_the_offsets_by_the_video_s_frame_rate(self):
        import os
        import tempfile
        import cv2
        from soccer.ballnet_runner import BallRunner
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'clip.avi')
            w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'MJPG'), 50.0, (64, 48))
            for i in range(30):
                w.write(np.full((48, 64, 3), i*8 % 255, np.uint8))
            w.release()
            seen = {}
            for step in (None, 1):
                r = BallRunner.__new__(BallRunner)
                r.net = lambda x: torch.full((x.shape[0], 1, x.shape[2]//2, x.shape[3]//2), -20.0, device=x.device)
                r.offsets, r.step, r.last_step, r.device, r.batch, r.k, r.floor, r._grid = ballnet.OFFSETS, step, None, 'cuda', 1, 10, .02, None
                calls = []
                out = r.run(path, 10, 12, lambda g, t: calls.append((g, t)))
                seen[step] = (r.last_step, sorted({g-t for g, t in calls}), sorted(out))
        self.assertEqual(seen[None], (2, [-8, -4, 4, 8], [10, 11, 12]), '50 fps: every offset two frames')
        self.assertEqual(seen[1], (1, [-4, -2, 2, 4], [10, 11, 12]), 'a forced step of 1: the offsets as frames')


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

    def test_a_person_without_a_track_id_attends_the_ball(self):
        # people of a light run (tools/ballnet_motion.py) are detections without track ids: standing at the ball they
        # make it the match ball all the same
        peaks = [[(700.0, 400.0, .7)] for _ in range(40)]
        fr = self.decode(peaks, people=[{'box': person(1, 712, 404)['box']}])
        self.assertTrue(all(f['ball']['state'] == 'TRACKED' for f in fr))

    def pan(self, n, px=3.0):
        return [(np.array([[1, 0, -px], [0, 1, 0], [0, 0, 1.0]]).tolist(), True, False)]*n

    def test_a_logo_fixed_on_the_picture_while_the_camera_pans_is_left_out(self):
        # a sure peak on the same pixels for 10 s while the camera pans 75 px a second: against the ground it "moves"
        # like a rolling ball, but it is a burned-in logo
        n = 250
        peaks = [[(1100.0, 80.0, .8)] for _ in range(n)]
        fr = frames(n)
        report = ball_track.finalize(fr, peaks, self.pan(n), W, H)
        self.assertTrue(all(f['ball']['state'] == 'UNKNOWN' for f in fr))
        self.assertEqual(report['peaksOnOverlays'], n)

    def test_a_ball_at_rest_under_a_camera_at_rest_is_not_an_overlay(self):
        n = 250
        peaks = [[(700.0, 400.0, .7)] for _ in range(n)]
        fr = frames(n, [person(1, 712, 404)])
        report = ball_track.finalize(fr, peaks, still(n), W, H)
        self.assertEqual(report['peaksOnOverlays'], 0)
        self.assertTrue(all(f['ball']['state'] == 'TRACKED' for f in fr))

    def test_a_ball_the_camera_follows_for_a_moment_is_not_an_overlay(self):
        # in a 30 s stretch the camera pans with a rolling ball for 1.5 s: the ball stays on one place of the picture
        n = 750
        peaks = [[] for _ in range(n)]
        for i in range(100, 200):
            x = 640.0 if 130 <= i < 168 else (640.0-4*(130-i) if i < 130 else 640.0+4*(i-167))
            peaks[i] = [(x, 400.0, .9)]
        fr = frames(n, [person(1, 600, 404)])
        report = ball_track.finalize(fr, peaks, self.pan(n), W, H)
        self.assertEqual(report['peaksOnOverlays'], 0)
        self.assertTrue(all(fr[i]['ball']['state'] == 'TRACKED' for i in range(100, 200)))


class HeldByAPlayer(unittest.TestCase):
    """The ball hidden at a player: shown at that player while it is out of sight (soccer/ball_track.held)."""

    def run_it(self, peaks, walker):
        fr = [{'frame': i, 'time': i/FPS, 'people': [person(7, *walker(i))]} for i in range(len(peaks))]
        report = ball_track.finalize(fr, peaks, still(len(peaks)), W, H)
        return fr, report

    def test_a_ball_that_goes_out_of_sight_at_a_player_and_comes_back_there_stays_with_the_player(self):
        # a player walks right 2 px a frame with the ball at her feet; the ball is not seen for 60 frames (2.4 s)
        walker = lambda i: (400+2*i, 500)
        peaks = [[(walker(i)[0]+6, 496.0, .9)] if i < 10 or i >= 70 else [] for i in range(90)]
        fr, report = self.run_it(peaks, walker)
        self.assertEqual(report['heldFrames'], 60)
        for i in range(10, 70):
            b = fr[i]['ball']
            self.assertEqual((b['state'], b['origin']), ('MISSING', 'HELD'), i)
            self.assertEqual(b['heldBy'], 7)
            self.assertAlmostEqual(b['center'][0]*W, walker(i)[0]+6, delta=3.0, msg=i)   # at her feet all the way
            self.assertAlmostEqual(b['center'][1]*H, 496.0, delta=3.0, msg=i)

    def test_a_ball_that_never_comes_back_is_shown_with_the_player_only_briefly(self):
        walker = lambda i: (400+2*i, 500)
        peaks = [[(walker(i)[0]+6, 496.0, .9)] if i < 10 else [] for i in range(90)]
        fr, report = self.run_it(peaks, walker)
        shown = [i for i in range(10, 90) if fr[i]['ball']['state'] != 'UNKNOWN']
        self.assertTrue(shown)
        self.assertLessEqual(max(shown)-9, int(ball_track.HELD_TAIL_S*FPS)+1)
        self.assertTrue(all(fr[i]['ball']['origin'] == 'HELD' for i in shown))

    def test_a_ball_that_comes_back_somewhere_else_was_not_with_the_player_all_along(self):
        walker = lambda i: (400+2*i, 500)
        peaks = [[(walker(i)[0]+6, 496.0, .9)] if i < 10 else ([(1000.0+3*i, 300.0, .9)] if i >= 70 else []) for i in range(90)]
        fr, report = self.run_it(peaks, walker)
        held = [i for i in range(10, 70) if fr[i]['ball'].get('origin') == 'HELD']
        self.assertLessEqual(len(held), int(ball_track.HELD_TAIL_S*FPS)+1)
        self.assertEqual(fr[40]['ball']['state'], 'UNKNOWN')

    def test_a_ball_lost_in_open_grass_is_not_given_to_anyone(self):
        walker = lambda i: (200, 650)                          # the only player is far away
        peaks = [[(700.0+5*i, 300.0, .9)] if i < 10 or i >= 70 else [] for i in range(90)]
        fr, report = self.run_it(peaks, walker)
        self.assertEqual(report['heldFrames'], 0)
        self.assertEqual(fr[40]['ball']['state'], 'UNKNOWN')


class WhichBall(unittest.TestCase):
    """Several ball-like things in view: which one is the match ball (soccer/ball_track.py: NOT_PLAYING, still things)."""

    def test_a_spectator_at_a_still_ball_does_not_make_it_the_match_ball(self):
        peaks = [[(700.0, 400.0, .7)] for _ in range(40)]
        for state, shown in (('candidate', False), ('nontarget', False), ('confirmed', True), ('uncertain', True)):
            fr = frames(40, [dict(person(1, 712, 404), state=state, role='PLAYER' if shown else 'UNKNOWN')])
            ball_track.finalize(fr, peaks, still(40), W, H)
            self.assertEqual(all(f['ball']['state'] == 'TRACKED' for f in fr), shown, state)
            self.assertEqual(all(f['ball']['state'] == 'UNKNOWN' for f in fr), not shown, state)

    def test_a_thing_lying_still_while_the_ball_is_played_elsewhere_is_never_shown(self):
        # two players pass the ball (free of both for most of its way, hidden for 20 frames); a sharper still thing lies
        # 250 px below, with a third player at it for the first 20 frames only (so it is not "never attended")
        n = 150
        ball = lambda i: 420.0+8*(i-10)
        peaks, ppl = [], []
        for i in range(n):
            pk = [(700.0, 650.0, .9)]
            if 10 <= i <= 80 and not 40 <= i < 60:
                pk.append((ball(i), 400.0, .7))
            peaks.append(pk)
            here = [person(1, 400, 404), person(2, 1000, 404)]
            if i < 20:
                here.append(person(3, 712, 654))
            ppl.append(here)
        fr = [{'frame': i, 'time': i/FPS, 'people': ppl[i]} for i in range(n)]
        report = ball_track.finalize(fr, peaks, still(n), W, H)
        self.assertGreaterEqual(report['spareThings'], 1)
        for i in range(n):
            b = fr[i]['ball']
            if b['state'] != 'UNKNOWN':
                self.assertLess(abs(b['center'][1]*H-400), 40, (i, b['state'], b['origin']))   # never at the still thing
        for i in list(range(10, 40))+list(range(60, 81)):
            self.assertEqual(fr[i]['ball']['state'], 'TRACKED', i)
            self.assertAlmostEqual(fr[i]['ball']['center'][0]*W, ball(i), delta=2.0, msg=i)
        self.assertEqual(fr[50]['ball']['origin'], 'INTERPOLATION')        # the hide is bridged, not spent on the thing

    def test_a_ball_at_rest_with_nothing_played_elsewhere_stays_the_match_ball(self):
        # the same still thing, its taker at it and then three metres back, and no other ball in sight: a free kick
        # waiting to be taken
        n = 150
        peaks = [[(700.0, 650.0, .9)] for _ in range(n)]
        fr = [{'frame': i, 'time': i/FPS, 'people': [person(1, 400, 404), person(3, 712 if i < 20 else 820, 654)]} for i in range(n)]
        report = ball_track.finalize(fr, peaks, still(n), W, H)
        self.assertEqual(report['spareThings'], 0)
        self.assertTrue(all(f['ball']['state'] == 'TRACKED' for f in fr))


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


class EyeDensify(unittest.TestCase):
    """tools/ballnet_eye.densify: the frames between two by-eye marks become training labels where a bright blob lies on
    the straight line between the marks; `shift` leaves out a frame whose blob is off that line (a boot, a shirt patch)."""

    def run_densify(self, **kw):
        import cv2
        from tools import ballnet_eye as eye
        places = {f: (100+2*f, 100) for f in range(7)}
        places[3] = (106, 103)          # the ball is covered; a boot shows 3 px below the ball's line

        def read(video, frames):
            out = {}
            for f in frames:
                img = np.zeros((200, 220, 3), np.uint8)
                img[:] = (40, 120, 40)
                cv2.circle(img, places[f], 2, (255, 255, 255), -1)
                out[f] = img
            return out
        motion = mock.Mock()
        motion.to_frame.return_value = np.eye(3)
        labels = {'run': 'run', 'videoPath': 'video', 'windows': [[0, 6]], 'step': 6,
                  'frames': {'0': {'state': 'visible', 'x': 100.0, 'y': 100.0, 'd': 5.0}, '6': {'state': 'visible', 'x': 112.0, 'y': 100.0, 'd': 5.0}}}
        with mock.patch.object(eye.bl, '_segments', return_value=[]), mock.patch.object(eye.bf, 'StoredMotion', return_value=motion),                 mock.patch.object(eye.bf, 'read_frames', side_effect=read):
            return eye.densify(labels, **kw)

    def test_without_a_shift_limit_a_blob_near_the_line_is_taken(self):
        out, count = self.run_densify()
        self.assertEqual(sorted(out), [0, 1, 2, 3, 4, 5, 6])
        self.assertAlmostEqual(out[3]['y'], 103.0, delta=.5)
        self.assertEqual(count['betweenShifted'], 0)

    def test_a_blob_off_the_line_by_more_than_the_shift_is_left_out(self):
        out, count = self.run_densify(shift=2.0)
        self.assertEqual(sorted(out), [0, 1, 2, 4, 5, 6])
        self.assertEqual((count['between'], count['betweenShifted']), (4, 1))
        self.assertAlmostEqual(out[4]['x'], 108.0, delta=.5)


class WhichModelFile(unittest.TestCase):
    """pipeline.ballnet_file / ballnet_path: the setting ballModel names the file a run uses; a relative name (the
    footage switch's broadcast model, footage.BROADCAST_BALL_MODEL) is read from the app folder, whatever the working
    folder (these tests run from tests/)."""

    @classmethod
    def setUpClass(cls):
        try:
            import pipeline
        except ImportError as e:   # pragma: no cover
            raise unittest.SkipTest(f'pipeline cannot be imported: {e}')
        cls.pipeline = pipeline

    def test_true_is_the_general_model(self):
        p = self.pipeline
        self.assertIsNone(p.ballnet_file({}))
        self.assertIsNone(p.ballnet_file({'ballModel': False}))
        self.assertEqual(p.ballnet_file({'ballModel': True}), p.BALLNET_MODEL)
        self.assertEqual(p.ballnet_file({'ballModel': 'on'}), p.BALLNET_MODEL)

    def test_a_relative_name_is_read_from_the_app_folder(self):
        import footage
        p = self.pipeline
        self.assertEqual(p.ballnet_file({'ballModel': footage.BROADCAST_BALL_MODEL}), p.ROOT/'models'/'ballnet_broadcast.pt')
        with mock.patch.object(p.torch.cuda, 'is_available', return_value=True):
            self.assertEqual(p.ballnet_path({'ballModel': 'footage.py'}), p.ROOT/'footage.py')   # not in tests/
            self.assertIsNone(p.ballnet_path({'ballModel': 'models/no_such_model.pt'}))


if __name__ == '__main__':
    unittest.main()
