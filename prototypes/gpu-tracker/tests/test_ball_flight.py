"""Where the match ball can be and the ball in the air (soccer/ball_flight.py): the camera a homography and the camera's
place make, the sight-line test against the field, the camera's place recovered from homographies, flights fitted from
their pictures under gravity and drag, and what the ball tracker (soccer/ball_track.py) does with them: peaks the ball
cannot be left out, a lofted ball followed (hidden frames along its flight) with its height and the pitch under it."""
import math
import unittest

import numpy as np

import scene  # noqa: F401  (sys.path)
from soccer import ball_flight as bf
from soccer import ball_track, camera_fit

W, H = 1920, 1080
L, WD = 105.0, 68.0


def camera(place=(52.5, 110.0, 25.0), look=(52.5, 30.0), f=1800.0):
    """A pinhole camera at `place` (x, y, height up) looking at the pitch point `look`: (H, K, R, C z-down)."""
    C = np.array([place[0], place[1], -place[2]])
    R = camera_fit.look_at(C, look)
    K = np.array([[f, 0, W/2], [0, f, H/2], [0, 0, 1.0]])
    Hm = K @ R @ np.array([[1.0, 0, -C[0]], [0, 1.0, -C[1]], [0, 0, -C[2]]])
    return Hm, K, R, C


def truth_pixel(K, R, C, x, y, h):
    p = K @ R @ (np.array([x, y, -h])-C)
    return p[:2]/p[2]


def integrate(p0, v0, k=bf.DRAG_K, w=(0.0, 0.0, 0.0), t=2.0, dt=1e-3):
    """Gravity, quadratic drag and spin (|v| w x v), integrated finely (midpoint): [(time, x, y, h)]."""
    p, v, w = np.array(p0, float), np.array(v0, float), np.array(w, float)

    def acc(v):
        s = np.linalg.norm(v)
        return np.array([0.0, 0.0, -bf.G])-k*s*v+s*np.cross(w, v)
    out = [(0.0, *p)]
    for i in range(int(round(t/dt))):
        v_mid = v+.5*dt*acc(v)
        p = p+dt*v_mid
        v = v+dt*acc(v_mid)
        out.append(((i+1)*dt, *p))
    return np.array(out)


def seen(ref, times, pan=True, noise=.5, seed=3):
    """Cameras and noisy sightings of the integrated flight `ref` at `times` (the camera panning and zooming with it)."""
    rng = np.random.default_rng(seed)
    cams, pixels = [], []
    for t in times:
        look = (40.0+8.0*t, 30.0) if pan else (52.5, 30.0)
        Hm, K, R, C = camera(look=look, f=1800.0+100.0*t if pan else 1800.0)
        row = ref[int(round(t/1e-3))]
        cams.append(bf.Camera(Hm, (52.5, 110.0, 25.0)))
        pixels.append(truth_pixel(K, R, C, *row[1:])+rng.normal(0, noise, 2))
    return cams, pixels


class TheCamera(unittest.TestCase):
    def test_a_point_in_the_air_is_seen_where_the_pinhole_camera_sees_it(self):
        Hm, K, R, C = camera()
        cam = bf.Camera(Hm, (52.5, 110.0, 25.0))
        for x, y, h in [(30.0, 20.0, 0.0), (70.0, 5.0, 8.0), (10.0, 60.0, 2.5), (95.0, 40.0, 20.0)]:
            q, d = cam.project([(x, y, h)])
            np.testing.assert_allclose(q[0], truth_pixel(K, R, C, x, y, h), atol=1e-6)
            self.assertGreater(d[0], 0)

    def test_the_sight_line_at_a_height_is_the_point_seen_there(self):
        Hm, K, R, C = camera()
        cam = bf.Camera(Hm, (52.5, 110.0, 25.0))
        px = truth_pixel(K, R, C, 40.0, 12.0, 6.0)
        np.testing.assert_allclose(cam.at_height([px], 6.0)[0], [40.0, 12.0], atol=1e-6)

    def test_the_camera_a_homography_implies_is_found(self):
        Hm, *_ = camera(f=2100.0)
        f, place = bf.implied_camera(Hm, W, H)
        self.assertAlmostEqual(f, 2100.0, delta=1.0)
        np.testing.assert_allclose(place, (52.5, 110.0, 25.0), atol=.05)
        self.assertEqual(bf.camera_place([Hm]*6, W, H), place)
        self.assertIsNone(bf.camera_place([Hm]*3, W, H))       # too few frames


class WhereTheBallCanBe(unittest.TestCase):
    def setUp(self):
        self.Hm, self.K, self.R, self.C = camera()
        self.cam = bf.Camera(self.Hm, (52.5, 110.0, 25.0))

    def at(self, x, y, h=0.0):
        return truth_pixel(self.K, self.R, self.C, x, y, h)

    def test_on_the_field_the_sight_line_is_over_it_at_the_grass(self):
        miss, lift = self.cam.outside([self.at(30.0, 30.0)], (L, WD))
        self.assertEqual(miss[0], 0.0)
        self.assertEqual(lift[0], 0.0)

    def test_below_the_near_touchline_nothing_is_the_ball_in_play(self):
        # the ground 10 m beyond the near touchline (a bench): every height only takes the sight line farther away
        miss, lift = self.cam.outside([self.at(40.0, WD+10.0)], (L, WD))
        self.assertAlmostEqual(miss[0], 10.0-bf.MARGIN_M, places=3)
        self.assertEqual(lift[0], math.inf)

    def test_above_the_far_touchline_only_a_ball_in_the_air(self):
        # the ground 10 m beyond the far touchline (the far stands): over the field from the height where the sight line
        # comes back within MARGIN_M of the line
        miss, lift = self.cam.outside([self.at(40.0, -10.0)], (L, WD))
        self.assertEqual(miss[0], 0.0)
        self.assertAlmostEqual(lift[0], 25.0*(10.0-bf.MARGIN_M)/(110.0+10.0), places=3)
        # a ball really 3 m up over the far touchline is seen at a pixel the test allows
        m2, l2 = self.cam.outside([self.at(40.0, 0.0, 3.0)], (L, WD))
        self.assertEqual(m2[0], 0.0)
        self.assertLessEqual(l2[0], 3.0)

    def test_far_above_the_far_stands_is_too_high(self):
        # a pixel whose sight line passes over the field only above ZMAX metres
        q = truth_pixel(self.K, self.R, self.C, 52.5, 0.0, 40.0)
        miss, lift = self.cam.outside([q], (L, WD), zmax=30.0)
        self.assertGreater(miss[0], 0.0)
        self.assertEqual(lift[0], math.inf)

    def test_geometry_leaves_frames_without_a_trusted_registration_alone(self):
        geo = bf.Geometry.build([self.Hm, self.Hm, None], [.9, .2, .9], (L, WD), place=(52.5, 110.0, 25.0), width=W, height=H)
        self.assertIsNotNone(geo.cameras[0])
        self.assertIsNone(geo.cameras[1])                       # confidence under TRUST
        self.assertIsNone(geo.cameras[2])
        self.assertIsNone(geo.outside(1, [self.at(30.0, 30.0)]))

    def test_geometry_places_the_camera_itself_when_not_told(self):
        geo = bf.Geometry.build([self.Hm]*8, [.9]*8, (L, WD), width=W, height=H)
        np.testing.assert_allclose(geo.cameras[0].place, (52.5, 110.0, 25.0), atol=.05)


class TheBallInTheAir(unittest.TestCase):
    def test_the_flight_follows_the_full_equations(self):
        for w in [(0.0, 0.0, 0.0), (0.0, 0.0, .01), (0.0, -.006, 0.0)]:      # none, a curl, backspin
            p0, v0 = (30.0, 40.0, .11), (20.0, -8.0, 11.0)
            ref = integrate(p0, v0, k=.018, w=w, t=2.0)
            got = bf.Flight(0.0, p0, v0, k=.018, w=w).at(ref[:, 0])
            self.assertLess(np.linalg.norm(got-ref[:, 1:], axis=1).max(), .01)
        curled = bf.Flight(0.0, p0, v0, w=(0.0, 0.0, .01)).at([1.5])[0]
        straight = bf.Flight(0.0, p0, v0).at([1.5])[0]
        self.assertGreater(np.linalg.norm(curled[:2]-straight[:2]), 2.0)  # a hard curl moves it metres sideways

    def curler(self):
        """A curled corner-like ball from kick to landing, seen every other frame: (ref, times, landing time)."""
        p0, v0 = (30.0, 40.0, .11), (20.0, -8.0, 11.0)
        ref = integrate(p0, v0, k=.02, w=(0.0, 0.0, .008), t=3.0)
        land = int(np.nonzero((ref[:, 3] <= .11) & (ref[:, 0] > .3))[0][0])
        tl = float(ref[land, 0])
        return ref, np.r_[np.arange(0.0, tl-.01, .08), tl], tl

    def test_the_kick_and_the_landing_pin_the_flight(self):
        ref, times, tl = self.curler()
        cams, pixels = seen(ref, times)
        ground = np.zeros(len(times), bool)
        ground[[0, -1]] = True                                                # on the grass: the kick, the landing
        flight = bf.fit(times, pixels, cams, size=(L, WD), ground=ground)
        self.assertLess(flight.rms, 1.0)
        truth = ref[np.round(times/1e-3).astype(int), 1:]
        self.assertLess(np.linalg.norm(flight.at(times)-truth, axis=1).max(), .4)
        t_top, h_top = flight.top()
        top = ref[np.argmax(ref[:, 3])]
        self.assertAlmostEqual(t_top, top[0], delta=.06)
        self.assertAlmostEqual(h_top, top[3], delta=.3)
        launch, landing = flight.grounded()
        self.assertAlmostEqual(launch, 0.0, delta=.03)
        self.assertAlmostEqual(landing, tl, delta=.03)
        self.assertIsNone(bf.judge(flight, (L, WD)))

    def test_one_camera_alone_matches_the_pictures_not_the_distance(self):
        # nearer and held up by spin looks like farther and falling freely: the pictures are matched, the metres are
        # loose (test docs: 2-19 m at worst over kick-to-landing flights) until a ground sighting pins them
        ref, times, tl = self.curler()
        cams, pixels = seen(ref, times)
        free = bf.fit(times, pixels, cams, size=(L, WD))
        self.assertLess(free.rms, 1.0)
        self.assertIsNone(bf.judge(free, (L, WD)))
        ground = np.zeros(len(times), bool)
        ground[0] = True
        kicked = bf.fit(times, pixels, cams, size=(L, WD), ground=ground)
        truth = ref[np.round(times/1e-3).astype(int), 1:]
        e_free = np.linalg.norm(free.at(times)-truth, axis=1).max()
        e_kick = np.linalg.norm(kicked.at(times)-truth, axis=1).max()
        self.assertLess(e_kick, min(1.5, e_free))

    def test_a_wrong_sighting_does_not_spoil_the_flight(self):
        p0, v0 = (30.0, 40.0, .11), (20.0, -8.0, 11.0)
        ref = integrate(p0, v0, k=.015, t=1.8)
        times = np.arange(0.0, 1.8, .08)
        cams, pixels = seen(ref, times)
        pixels[9] = pixels[9]+np.array([40.0, -25.0])                       # a peak on a head in the crowd
        flight = bf.fit(times, pixels, cams, size=(L, WD))
        r = bf.residuals(flight, times, pixels, cams)
        self.assertGreater(r[9], 30.0)
        self.assertLess(np.median(r), 1.0)

    def test_a_ball_rolling_on_the_grass_is_not_a_flight(self):
        Hm, K, R, C = camera()
        cam = bf.Camera(Hm, (52.5, 110.0, 25.0))
        times = np.arange(0.0, 1.0, .04)
        pixels = [truth_pixel(K, R, C, 40.0+9.0*t-.75*t*t, 30.0+2.0*t, .11) for t in times]
        flight = bf.fit(times, pixels, [cam]*len(times), size=(L, WD))
        self.assertIsNotNone(bf.judge(flight, (L, WD)))

    def test_a_thing_in_the_stands_is_not_a_flight(self):
        # a fixed point in the far stands seen by a panning camera: nothing falling under gravity stays put
        times = np.arange(0.0, 1.2, .04)
        cams, pixels = [], []
        for t in times:
            Hm, K, R, C = camera(look=(40.0+8.0*t, 30.0))
            cams.append(bf.Camera(Hm, (52.5, 110.0, 25.0)))
            pixels.append(truth_pixel(K, R, C, 45.0, -14.0, 7.0))
        flight = bf.fit(times, pixels, cams, size=(L, WD))
        self.assertIsNotNone(bf.judge(flight, (L, WD)))

    def test_too_few_sightings_give_no_flight(self):
        Hm, K, R, C = camera()
        cam = bf.Camera(Hm, (52.5, 110.0, 25.0))
        self.assertIsNone(bf.fit([0.0, .04, .08], [(900.0, 500.0), (910.0, 495.0), (920.0, 491.0)], [cam]*3))


FPS = 25.0
PLACE = (52.5, 110.0, 25.0)


def lofted(before=10, after=10, hide=(), p0=(40.0, 30.0, bf.BALL_R), v0=(12.0, -3.0, 11.0)):
    """A ball rolled up to p0, lofted from it (v0) and rolling on from where it lands, seen every frame by a still camera
    at PLACE (sightings .5 px off, none on `hide`): (frames, peaks, truth {frame: (x, y, h)}, launch frame, landing
    frame, (Hm, K, R, C))."""
    Hm, K, R, C = camera()
    ref = integrate(p0, v0, t=4.0)
    land = next(i for i in range(200, len(ref)) if ref[i, 3] < bf.BALL_R)
    nf = int(ref[land, 0]*FPS)
    truth = {i: (p0[0]-2.0*(before-i)/FPS, p0[1], bf.BALL_R) for i in range(before)}
    for j in range(nf+1):
        truth[before+j] = tuple(ref[int(round(j/FPS/1e-3)), 1:])
    v = (ref[land, 1:3]-ref[land-10, 1:3])/10e-3
    for j in range(1, after+1):
        truth[before+nf+j] = (ref[land, 1]+.5*v[0]*j/FPS, ref[land, 2]+.5*v[1]*j/FPS, bf.BALL_R)
    n = before+nf+after+1
    rng = np.random.default_rng(5)
    peaks = []
    for i in range(n):
        q = truth_pixel(K, R, C, *truth[i])+rng.normal(0, .5, 2)
        peaks.append([] if i in hide else [(float(q[0]), float(q[1]), .9)])
    frames = [{'frame': i, 'time': i/FPS, 'people': []} for i in range(n)]
    return frames, peaks, truth, before, before+nf, (Hm, K, R, C)


def to_pitch(Hm):
    Hi = np.linalg.inv(Hm)

    def f(i, point):
        p = Hi @ np.array([point[0], point[1], 1.0])
        return [p[0]/p[2]/L, p[1]/p[2]/WD]
    return f


def still(n):
    return [(np.eye(3).tolist(), True, False)]*n


class TheTrackerUsesThem(unittest.TestCase):
    def geometry(self, n, Hm):
        return bf.Geometry.build([Hm]*n, [.9]*n, (L, WD), PLACE)

    def test_a_lofted_ball_is_shown_in_the_air_with_the_pitch_under_it(self):
        frames, peaks, truth, up, down, (Hm, K, R, C) = lofted()
        report = ball_track.finalize(frames, peaks, still(len(frames)), W, H, to_pitch(Hm), geometry=self.geometry(len(frames), Hm))
        self.assertGreaterEqual(report['air']['flights'], 1)
        top = max(range(up, down), key=lambda i: truth[i][2])
        b = frames[top]['ball']
        self.assertEqual(b['state'], 'TRACKED')
        self.assertIn('flight', b)
        self.assertAlmostEqual(b['height'], truth[top][2], delta=1.0)
        x, y = b['pitch'][0]*L, b['pitch'][1]*WD
        self.assertLess(math.hypot(x-truth[top][0], y-truth[top][1]), 2.0)          # the point of the pitch under it
        px, py = b['pitchProjected'][0]*L, b['pitchProjected'][1]*WD
        self.assertGreater(math.hypot(px-truth[top][0], py-truth[top][1]), 10.0)    # where its sight line meets the grass
        self.assertLess(b['pitchConfidence'], .9)                                     # metres, not centimetres, from one camera
        for i in range(up-3):
            self.assertNotIn('height', frames[i]['ball'])                             # rolling before the kick
        ball_track.velocities(frames, (L, WD))
        self.assertEqual(frames[top]['ball']['pitchVelocity'], b['pitchVelocity'])   # its own, from the flight

    def test_hidden_frames_of_a_flight_are_shown_along_it(self):
        frames, peaks, truth, up, down, (Hm, K, R, C) = lofted(hide=range(28, 44))
        ball_track.finalize(frames, peaks, still(len(frames)), W, H, to_pitch(Hm), geometry=self.geometry(len(frames), Hm))
        for i in range(28, 44):
            b = frames[i]['ball']
            self.assertIsNotNone(b.get('center'), i)
            q = truth_pixel(K, R, C, *truth[i])
            self.assertLess(math.hypot(b['center'][0]*W-q[0], b['center'][1]*H-q[1]), 6.0, i)
            self.assertIsNotNone(b.get('height'), i)

    def test_a_peak_the_ball_cannot_be_at_any_height_is_left_out(self):
        frames, peaks, truth, up, down, (Hm, K, R, C) = lofted()
        bench = truth_pixel(K, R, C, 60.0, WD+12.0, 1.0)                               # a bench below the near touchline
        stands = truth_pixel(K, R, C, 50.0, -15.0, 6.0)                               # a head in the far stands
        n = len(frames)
        T0, breaks0, _ = ball_track._chain(still(n))
        mixed = [pk+[(float(bench[0]), float(bench[1]), .95), (float(stands[0]), float(stands[1]), .95)] for pk in peaks]
        kept, found, flight_of, lone, counts = ball_track.in_the_air(mixed, [f['time'] for f in frames], T0, breaks0, [[]]*n, W, H,
                                                                     self.geometry(n, Hm))
        self.assertEqual(counts['impossiblePeaks'], n)
        self.assertTrue(all((float(bench[0]), float(bench[1])) not in {(q[0], q[1]) for q in pk} for pk in kept))
        self.assertTrue(all((float(stands[0]), float(stands[1])) in s for s in lone))   # only the ball in the air could be there
        members = {(peaks[f][k][0], peaks[f][k][1]) for fl in found for f, k in fl['members'].items()}
        self.assertTrue(members)
        self.assertFalse(any(m in s for s in lone for m in members))                   # the flight's own sightings are not lone

    def test_without_cameras_the_tracker_is_unchanged(self):
        frames, peaks, truth, up, down, (Hm, K, R, C) = lofted()
        a = [dict(f) for f in frames]
        b = [dict(f) for f in frames]
        ball_track.finalize(a, peaks, still(len(a)), W, H, to_pitch(Hm))
        ball_track.finalize(b, peaks, still(len(b)), W, H, to_pitch(Hm), geometry=None)
        self.assertEqual([f['ball'] for f in a], [f['ball'] for f in b])
        self.assertFalse(any('height' in f['ball'] for f in a))


class ThePipelineGivesThemCameras(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pipeline
        except ImportError as e:   # pragma: no cover
            raise unittest.SkipTest(f'pipeline cannot be imported: {e}')
        cls.pipeline = pipeline

    def test_trusted_homographies_get_the_match_camera(self):
        from soccer.field import PitchSize
        Hm, *_ = camera()
        timeline = [{'H': Hm, 'confidence': .9}, {'H': Hm, 'confidence': .2}, {'H': None, 'confidence': 0.0}]

        class Match:
            C = np.array([52.5, 110.0, -25.0])
        g = self.pipeline.flight_geometry(timeline, 4, PitchSize(L, WD), Match(), W, H)
        self.assertIsNotNone(g.cameras[0])
        self.assertEqual([c is None for c in g.cameras], [False, True, True, True])
        np.testing.assert_allclose(g.cameras[0].place, PLACE)
        self.assertIsNone(self.pipeline.flight_geometry(None, 4, PitchSize(L, WD), Match(), W, H))


if __name__ == '__main__':
    unittest.main()
