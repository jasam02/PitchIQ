"""The match camera's per-tick fits (soccer/camera_fit.py) on rendered broadcast frames: the camera at its known place
fitted to a centre view and to both penalty boxes with no prior (search), snapped from a carried prior a little off,
refusing a prior far off and a view with one marking, the people's boxes masked from the paint, the camera's place
refined on several frames, the discovery consensus over well-observed anchors, and the tracker anchoring its model on
every evidence tick from the fits."""
import math
import os
import unittest
from pathlib import Path
# Before anything imports ultralytics (the tracker test builds BoT-SORT): its settings are the pipeline's own file.
(Path(__file__).resolve().parents[1]/'settings'/'Ultralytics').mkdir(parents=True, exist_ok=True)
os.environ['YOLO_CONFIG_DIR'] = str(Path(__file__).resolve().parents[1]/'settings')

import numpy as np

import broadcast
from scene import H, W
from soccer import camera_fit, field, pitch

SIZE = field.PitchSize()
PLACE = (52.5, 113.0, 22.0)   # x, y (pitch metres), height: a broadcast camera behind the near touchline


def view(target, focal, place=PLACE, roll=0.0):
    """The homography (world metres -> pixels, oriented) of a camera at `place` looking at the ground point target."""
    C = np.array([place[0], place[1], -abs(place[2])])
    R = camera_fit.look_at(C, target, roll)
    K = np.array([[focal, 0, W/2], [0, focal, H/2], [0, 0, 1.0]])
    P = K @ R @ np.array([[1.0, 0, -C[0]], [0, 1.0, -C[1]], [0, 0, -C[2]]])
    return field.orient(P/np.linalg.norm(P), W, H)


def evidence(P, boxes=()):
    return camera_fit.Evidence(pitch.line_masks(broadcast.render(P, stands=True)), W, H, boxes)


def landmark_error(Ha, Hb):
    """(max, median) metres between where Ha puts the landmarks Hb shows in the frame and where they are."""
    marks = np.array(list(field.landmarks(SIZE).values()), np.float64)
    pb = field.project(Hb, marks)
    seen = (field.depth(Hb, marks) > 0) & (pb[:, 0] >= 0) & (pb[:, 0] < W) & (pb[:, 1] >= 0) & (pb[:, 1] < H)
    d = np.hypot(*(field.unproject(Ha, pb[seen])-marks[seen]).T)
    return float(d.max()), float(np.median(d))


VIEWS = {'centre': ((52.5, 34), 1300), 'box-right': ((90, 34), 1500), 'box-left': ((16, 30), 1500), 'pan': ((68, 30), 1400)}


class CameraModelTests(unittest.TestCase):
    def test_params_recovers_the_focal_length_and_the_rotation(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        for target, focal in VIEWS.values():
            f, R, rms = cam.params(view(target, focal))
            self.assertAlmostEqual(f, focal, delta=focal*1e-4)
            self.assertLess(rms, 1e-3)
            Hc = field.orient(cam.homography(f, R), W, H)
            self.assertLess(landmark_error(Hc, view(target, focal))[0], 1e-3)

    def test_from_config_reads_the_segment_config(self):
        cam = camera_fit.MatchCamera.from_config({'position': [55.9, 111.6], 'height': 27.8}, 1920, 1080)
        self.assertEqual(cam.to_json(), {'position': [55.9, 111.6], 'height': 27.8})
        self.assertAlmostEqual(cam.C[2], -27.8)
        for bad in (None, {}, {'position': [1, 2]}, {'position': [1, 2], 'height': 'x'}, {'position': [1, 2], 'height': .5}):
            self.assertIsNone(camera_fit.MatchCamera.from_config(bad, 1920, 1080))


class SearchTests(unittest.TestCase):
    def test_every_view_is_found_with_no_prior(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        for name, (target, focal) in VIEWS.items():
            P = view(target, focal)
            fit = camera_fit.search(cam, evidence(P))
            self.assertIsNotNone(fit, name)
            self.assertEqual(fit.how, 'search')
            # The paint is read at 640 x 360 (2 px of this frame per mask pixel): the truth scores no better on it than the
            # fit, and a mask pixel is .8 m deep at the far touchline.
            worst, median = landmark_error(fit.H, P)
            self.assertLess(worst, .9, name)
            self.assertLess(median, .4, name)
            self.assertGreater(fit.quality['precision'], camera_fit.SEARCH['precision'], name)
            self.assertGreater(fit.observability, .5, name)

    def test_a_view_of_one_line_is_not_a_fit(self):
        # Zoomed on the near touchline: one marking pins two of the four parameters, the rest would be a guess.
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        P = view((40, 67), 5200)
        self.assertIsNone(camera_fit.search(cam, evidence(P)))

    def test_the_halfway_line_and_the_centre_circle_are_found_with_a_level_horizon(self):
        # Zoomed on the centre circle, no touchline in view: one straight line, which no pair search can use (BAR-RMA's
        # last minutes, where the far touchline was too faint, waited 14 s for a fit). This camera stands in line with
        # the halfway line, so the line alone leaves the tilt free (the tilt grid of level_hypotheses).
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        P = view((52.5, 34), 7000*W/1920)
        ev = evidence(P)
        self.assertIsNone(camera_fit.search(cam, ev, level=False))
        fit = camera_fit.search(cam, ev)
        self.assertIsNotNone(fit)
        self.assertEqual(set(fit.markings), {'halfway line', 'centre circle'})
        worst, median = landmark_error(fit.H, P)
        self.assertLess(worst, .5)
        self.assertLess(median, .3)

    def test_level_cameras_put_the_marking_on_the_line(self):
        # Every one-line candidate maps its marking's plane onto the detected line's plane and keeps the horizon within
        # the roll grid; for the truth's line and marking the grid holds a camera within a degree of the truth.
        place = (55.9, 111.6, 27.7)
        cam = camera_fit.MatchCamera(*place, W, H)
        target, focal = (70, 30), 1500
        P = view(target, focal, place)
        ev = evidence(P)
        lines = camera_fit.detect_lines(ev.paint)
        fs, Rs = camera_fit.level_hypotheses(cam, lines, ev.sx, ev.sy, ev.ox, ev.oy)
        self.assertGreater(len(fs), 100)
        rolls = np.degrees(np.arcsin(np.abs(Rs[:, 0, :] @ camera_fit.DOWN)))
        self.assertLessEqual(float(rolls.max()), max(abs(r) for r in camera_fit.LEVEL_ROLLS)+1e-6)
        self.assertTrue(np.all(Rs[:, 2, :] @ camera_fit.DOWN > 0))   # looking down
        truth = camera_fit.look_at(cam.C, target)
        ang = np.degrees(np.arccos(np.clip((np.einsum('nij,ij->n', Rs, truth)-1)/2, -1, 1)))
        self.assertLess(float(np.min(ang+np.abs(np.log(fs/focal))*50)), 1.5)

    def test_the_lines_are_paired_into_cameras_that_include_the_truth(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        target, focal = VIEWS['box-right']
        ev = evidence(view(target, focal))
        lines = camera_fit.detect_lines(ev.paint)
        self.assertGreaterEqual(len(lines), 3)
        hyp = camera_fit.hypotheses(cam, lines, ev.sx, ev.sy)
        truth = camera_fit.look_at(cam.C, target)
        best = min(np.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R.T @ truth)-1)/2))))+abs(math.log(f/focal))*50 for f, R in hyp)
        self.assertLess(best, 1.0)


class SnapTests(unittest.TestCase):
    def test_a_prior_a_little_off_snaps_onto_the_paint(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        target, focal = VIEWS['box-left']
        P = view(target, focal)
        prior = view((target[0]+1.2, target[1]-.8), focal*1.04)
        self.assertGreater(landmark_error(prior, P)[0], 1.0)
        fit = camera_fit.snap(cam, evidence(P), prior)
        self.assertIsNotNone(fit)
        self.assertEqual(fit.how, 'snap')
        self.assertLess(landmark_error(fit.H, P)[0], .7)
        self.assertLess(landmark_error(fit.H, P)[1], .4)

    def test_a_prior_far_off_is_refused(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        P = view(*VIEWS['box-right'])
        self.assertIsNone(camera_fit.snap(cam, evidence(P), view((60, 34), 1400)))

    def test_the_peoples_boxes_are_masked(self):
        P = view(*VIEWS['centre'])
        plain = evidence(P)
        ys, xs = np.nonzero(plain.paint)
        x, y = xs[len(xs)//2]/plain.mw, ys[len(ys)//2]/plain.mh
        boxed = evidence(P, [[x-.05, y-.05, .1, .1]])
        self.assertLess(boxed.count, plain.count)
        self.assertFalse(boxed.paint[int(y*plain.mh), int(x*plain.mw)])


def wrong_fit(cam, ev, target, focal):
    """A Fit of the camera looking at target (a view the snaps could hold), scored on this frame's paint."""
    f, R, _ = cam.params(view(target, focal))
    fit = camera_fit._fit(cam, ev, f, R, None, camera_fit.SIGMA_PX, 'snap')
    fit.observability, fit.sigma = .95, .05   # as well pinned as a right view: only the paint tells it is wrong
    return fit


class ChallengeTests(unittest.TestCase):
    def test_a_search_explaining_the_paint_clearly_better_replaces_the_held_view(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        P = view(*VIEWS['centre'])
        ev = evidence(P)
        found = camera_fit.search(cam, ev)
        held = wrong_fit(cam, ev, (52.5, 30), VIEWS['centre'][1]*1.12)
        self.assertGreater(landmark_error(held.H, P)[0], 2.0)
        self.assertTrue(camera_fit.challenger_wins(cam, found, held))
        self.assertFalse(camera_fit.challenger_wins(cam, held, found))
        self.assertFalse(camera_fit.challenger_wins(cam, None, held))
        # The same view held by a snap: nothing to replace.
        same = camera_fit.snap(cam, ev, view((53, 34.5), VIEWS['centre'][1]*1.01))
        self.assertIsNotNone(same)
        self.assertFalse(camera_fit.challenger_wins(cam, found, same))


class PlaceTests(unittest.TestCase):
    def test_the_place_is_refined_on_several_frames(self):
        truth = camera_fit.MatchCamera(*PLACE, W, H)
        wrong = camera_fit.MatchCamera(PLACE[0]+1.5, PLACE[1]-3.0, PLACE[2]+1.2, W, H)
        frames = []
        for target, focal in list(VIEWS.values())+[((30, 40), 1400), ((75, 40), 1400)]:
            P = view(target, focal)
            f, R, _ = wrong.params(P)
            frames.append((evidence(P), f, R))
        refined, precision = camera_fit.refine_place(wrong, frames)
        self.assertLess(np.linalg.norm(refined.C-truth.C), 1.0)   # from 3.6 m off
        self.assertGreater(float(np.median(precision)), .8)


class ConsensusTests(unittest.TestCase):
    def test_poorly_observed_wrong_cameras_do_not_refuse_the_match(self):
        # BAR-RMA: half the anchors wrong (camera low on the near touchline), all of them poorly observed.
        from fullmatch import calibration as cal
        rng = np.random.default_rng(1)
        anchors = []
        for k in range(60):
            p = (PLACE[0]+rng.normal(0, .5), PLACE[1]+rng.normal(0, .5), PLACE[2]+rng.normal(0, .3))
            anchors.append({'index': k, 'route': 'pinhole', 'observability': .85,
                            'camera': {'focal': 1400.0, 'position': [p[0], p[1]], 'height': p[2]}})
        for k in range(60):
            anchors.append({'index': 100+k, 'route': 'pinhole', 'observability': .3,
                            'camera': {'focal': 700.0, 'position': [rng.uniform(40, 65), rng.uniform(40, 60)], 'height': rng.uniform(2, 8)}})
        (x, y), h, share, n = cal.consensus(anchors)
        self.assertEqual(n, 60)
        self.assertGreater(share, .9)
        self.assertLess(math.hypot(x-PLACE[0], y-PLACE[1]), .5)


class WindowCameraTests(unittest.TestCase):
    """A single run finds the camera's place in its own frames (fullmatch.calibration.window_camera) and keeps it for the
    video's later runs (keep_camera / known_camera), which prefer a full match's camera."""

    def test_a_window_of_midfield_views_finds_the_camera_and_keeps_it(self):
        import json
        import shutil
        import tempfile
        import cv2
        from fullmatch import calibration as cal
        folder = Path(tempfile.mkdtemp())
        try:
            path = folder/'clip.avi'
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 4.0, (W, H))
            for k in range(64):   # 16 s: the camera panning slowly over the centre circle (8 frames solved, 2 s apart)
                writer.write(broadcast.render(view((40+.5*k, 34), 1300), seed=k, stands=True))
            writer.release()
            found = cal.window_camera(path, 0.0, 15.9, W, H, SIZE)
            self.assertIsNotNone(found)
            self.assertEqual(found['source'], 'window')
            place = np.array([found['position'][0], found['position'][1], found['height']])
            self.assertLess(np.linalg.norm(place-np.array(PLACE)), 1.5)
            self.assertIsNone(cal.known_camera(folder))
            cal.keep_camera(folder, found)
            kept = cal.known_camera(folder)
            self.assertEqual((kept['position'], kept['height'], kept['source']), (found['position'], found['height'], 'window'))
            # a full match of the video wins over a single run's
            (folder/'matches'/'20261122-090505-d61a38'/'calibration').mkdir(parents=True)
            (folder/'matches'/'20261122-090505-d61a38'/'calibration'/'discovery.json').write_text(
                json.dumps({'refused': None, 'matchCamera': {'position': [55.9, 111.6], 'height': 27.7}}), encoding='utf-8')
            self.assertEqual(cal.known_camera(folder), {'position': [55.9, 111.6], 'height': 27.7, 'source': 'match 20261122-090505-d61a38'})
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def test_a_window_without_the_centre_circle_finds_none(self):
        import shutil
        import tempfile
        import cv2
        from fullmatch import calibration as cal
        folder = Path(tempfile.mkdtemp())
        try:
            path = folder/'clip.avi'
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 5.0, (W, H))
            for k in range(20):   # a penalty box all along: no centre circle, no midfield anchor
                writer.write(broadcast.render(view((92, 34), 1500), seed=k, stands=True))
            writer.release()
            self.assertIsNone(cal.window_camera(path, 0.0, 3.9, W, H, SIZE, widen=()))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class MatchCameraTests(unittest.TestCase):
    """The match's camera place from the discovery's kept anchors (fullmatch.calibration.match_camera), the
    low-observability tier included, refined on their frames' paint."""

    def test_the_kept_anchors_frames_refine_the_consensus_place(self):
        import shutil
        import tempfile
        import cv2
        from fullmatch import calibration as cal
        folder = Path(tempfile.mkdtemp())
        try:
            path = folder/'clip.avi'
            writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 4.0, (W, H))
            targets = [((30+3*k) % 80+12, 30+(k % 5)) for k in range(12)]
            for k, target in enumerate(targets):
                writer.write(broadcast.render(view(target, 1350), seed=k, stands=True))
            writer.release()
            rows = [{'index': k, 'ok': True, 'H': view(t, 1350).tolist()} for k, t in enumerate(targets)]
            index = {'refused': None, 'tier': 'low-observability', 'camera': {'position': [PLACE[0]+1.2, PLACE[1]-2.5], 'height': PLACE[2]+1.0},
                     'keptAnchors': [[k, .4, 1] for k in range(len(targets))]}
            found = cal.match_camera(index, rows, path, W, H, SIZE)
            self.assertIsNotNone(found, index.get('matchCameraNote'))
            place = np.array([found['position'][0], found['position'][1], found['height']])
            self.assertLess(np.linalg.norm(place-np.array(PLACE)), 1.5)   # from 2.9 m off, on 720p paint
            self.assertGreater(found['precision'], cal.CAMERA_MIN_PRECISION)
            self.assertIsNone(cal.match_camera(dict(index, refused='no camera'), rows, path, W, H, SIZE))
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class TrackerTests(unittest.TestCase):
    def test_the_tracker_anchors_every_tick_on_the_camera_fit(self):
        from soccer.local import BotSortTracker
        from soccer.tracker import SoccerTracker, config_from
        P = view(*VIEWS['box-right'])
        frame = broadcast.render(P, stands=True)
        tracker = SoccerTracker(W, H, config_from({}), BotSortTracker(5), None)
        tracker.match_camera = camera_fit.MatchCamera(*PLACE, W, H, tracker.keyframes.size)
        for k in range(4):
            tracker.step(frame, k*.2, np.zeros((0, 6), np.float32))
        sources = [a.source for a in tracker.anchors]
        self.assertEqual(sources, ['camera']*4)
        self.assertEqual(tracker.camera_stats['found'], 1)
        self.assertEqual(tracker.camera_stats['snapped'], 3)
        model = tracker.keyframes.pitch
        self.assertEqual(model.source, 'camera')
        self.assertLess(landmark_error(model.H, P)[0], .7)
        self.assertEqual(model.level, 'HIGH')
        # One pitch event for the search that started the chain, none for the snaps.
        anchored = [m for _, k, m in model.events if k == 'anchored']
        self.assertEqual(len(anchored), 1)
        self.assertIsNone(tracker.midfield)

    def tracker_with_snaps(self, snaps, ticks, P):
        """A tracker fitting `ticks` evidence ticks (.2 s apart) of the rendered view P with camera_fit.snap replaced
        by snaps(camera, ev, prior, time)."""
        from unittest import mock
        from soccer import tracker as tracker_module
        from soccer.local import BotSortTracker
        from soccer.tracker import SoccerTracker, config_from
        frame = broadcast.render(P, stands=True)
        tracker = SoccerTracker(W, H, config_from({}), BotSortTracker(5), None)
        tracker.match_camera = camera_fit.MatchCamera(*PLACE, W, H, tracker.keyframes.size)
        clock = {'t': 0.0}
        real = camera_fit.snap
        with mock.patch.object(tracker_module.camera_fit, 'snap', lambda camera, ev, prior: snaps(camera, ev, prior, clock['t'], real)):
            for k in range(ticks):
                clock['t'] = k*.2
                tracker.step(frame, k*.2, np.zeros((0, 6), np.float32))
        return tracker

    def test_a_wrong_view_the_snaps_hold_is_challenged_and_replaced(self):
        # The snaps hold a wrong view that half fits the paint (BAR-RMA 87:27-87:48): the line-pair search every
        # CAMERA_CHALLENGE_EVERY seconds finds the right one and a new chain starts from it.
        P = view(*VIEWS['centre'])
        tracker = self.tracker_with_snaps(lambda camera, ev, prior, t, real: wrong_fit(camera, ev, (52.5, 30), VIEWS['centre'][1]*1.12), 12, P)
        stats = tracker.camera_stats
        self.assertEqual(stats['found'], 1)                  # the first tick's search
        self.assertEqual(stats['replaced'], 1)
        by_time = {round(a.time, 1): a for a in tracker.anchors}
        self.assertLess(landmark_error(by_time[0.0].H, P)[0], .7)
        self.assertGreater(landmark_error(by_time[1.8].H, P)[0], 2.0)   # held by the stuck snaps ...
        self.assertLess(landmark_error(by_time[2.0].H, P)[0], .7)       # ... until the challenge 2 s after the search
        self.assertNotEqual(by_time[2.0].root, by_time[1.8].root)
        events = [m for _, k, m in tracker.keyframes.pitch.events if k == 'camera']
        self.assertTrue(any('a search fits the paint better' in m for m in events))

    def test_a_view_far_worse_than_the_last_fits_is_challenged_every_second(self):
        # Right snaps for 5.2 s (26 fits), then the chain slips onto a wrong view: it explains far less paint than the
        # chain's usual, so the full search runs a second after the last challenge instead of two. The right view held
        # through the regular challenges at 2 and 4 s is not replaced.
        P = view(*VIEWS['centre'])

        def slipping(camera, ev, prior, t, real):
            return real(camera, ev, prior) if t < 5.1 else wrong_fit(camera, ev, (52.5, 30), VIEWS['centre'][1]*1.12)
        tracker = self.tracker_with_snaps(slipping, 28, P)
        stats = tracker.camera_stats
        self.assertEqual(stats['challenges'], 3)        # 2.0 and 4.0 (pairs), 5.2 (full)
        self.assertEqual(stats['weakChallenges'], 1)
        self.assertEqual(stats['replaced'], 1)
        by_time = {round(a.time, 1): a for a in tracker.anchors}
        self.assertLess(landmark_error(by_time[5.0].H, P)[0], .7)
        self.assertLess(landmark_error(by_time[5.2].H, P)[0], .7)   # replaced on the tick it slipped
        self.assertGreater(landmark_error(by_time[5.4].H, P)[0], 2.0)


def evening(img):
    """An evening match's frame: the render darkened until its grass's darkest channel is ~25 and its markings' ~85, of
    which a 1-2 px line keeps less (PSG v Barcelona's tactical camera: grass 34, markings 72-90)."""
    import cv2
    return cv2.convertScaleAbs(img, alpha=.33, beta=8)


class EveningPaintTests(unittest.TestCase):
    """The paint the camera fits use with the frame's own thresholds (pitch.paint_thresholds, pitch.line_masks' h_paint
    and v_paint): an evening match's dim markings count, textured turf keeps the fixed thresholds, and specks only the
    lower thresholds let through are left out."""

    def test_an_evening_frames_markings_are_found_with_its_own_thresholds(self):
        cam = camera_fit.MatchCamera(*PLACE, W, H)
        for name, (target, focal) in VIEWS.items():
            P = view(target, focal)
            masks = pitch.line_masks(evening(broadcast.render(P, stands=True)))
            self.assertEqual(masks['paintThresholds'], (pitch.PAINT_LOW_FLOOR, pitch.PAINT_TOPHAT_FLOOR), name)
            # With the fixed thresholds the camera finds nothing in this light (PSG v Barcelona: no search found a view
            # in 210 s of play).
            fixed = camera_fit.Evidence({'h_line': masks['h_line'], 'v_line': masks['v_line']}, W, H)
            self.assertIsNone(camera_fit.search(cam, fixed), name)
            fit = camera_fit.search(cam, camera_fit.Evidence(masks, W, H))
            self.assertIsNotNone(fit, name)
            worst, median = landmark_error(fit.H, P)
            self.assertLess(worst, .9, name)
            self.assertLess(median, .4, name)

    def test_textured_turf_keeps_the_fixed_paint(self):
        # Artificial turf's texture (the user's amateur match: the grass's darkest channel spreads by a MAD of 10-11, its
        # top-hat by 5, against 6 and 1-2 on stadium grass; this noise gives 9 and 8): the frame's thresholds are the
        # fixed ones and its paint is the fixed ridge's.
        P = view(*VIEWS['centre'])
        img = broadcast.render(P, stands=True).astype(np.float64)
        img += np.random.default_rng(3).normal(0, 24, img.shape)
        masks = pitch.line_masks(np.clip(img, 0, 255).astype(np.uint8))
        self.assertEqual(masks['paintThresholds'], (pitch.PAINT_LOW, pitch.PAINT_TOPHAT))
        self.assertTrue((masks['h_paint'] == masks['h_line']).all())
        self.assertTrue((masks['v_paint'] == masks['v_line']).all())

    def test_too_little_grass_keeps_the_fixed_thresholds(self):
        low = np.full((360, 640), 30, np.uint8)
        tophat = np.zeros((360, 640), np.uint8)
        grass = np.zeros((360, 640), bool)
        grass[:20, :99] = True   # 1980 pixels
        self.assertEqual(pitch.paint_thresholds(low, tophat, grass), (pitch.PAINT_LOW, pitch.PAINT_TOPHAT))
        grass[:20, :100] = True
        self.assertEqual(pitch.paint_thresholds(low, tophat, grass), (pitch.PAINT_LOW_FLOOR, pitch.PAINT_TOPHAT_FLOOR))

    def test_a_dim_marking_on_the_grass_is_paint_with_the_frames_thresholds(self):
        import cv2
        P = view(*VIEWS['centre'])
        img = evening(broadcast.render(P, stands=False, paint=False))
        cv2.line(img, (300, 560), (1000, 560), (70, 70, 70), 3)      # a dim marking: below the fixed 80
        cv2.rectangle(img, (640, 470), (643, 473), (70, 70, 70), -1)  # a short piece of one, 2 x 2 mask pixels
        masks = pitch.line_masks(img)
        paint = masks['h_paint'] | masks['v_paint']
        self.assertFalse((masks['h_line'] | masks['v_line']).any())
        self.assertGreater(paint[280, 160:490].mean(), .9)   # mask pixels are half the frame's
        self.assertTrue(paint[235:237, 320:322].any())

    def test_specks_off_the_grass_only_the_lower_thresholds_pass_are_left_out(self):
        # pitch._long_paint: a piece is kept when it is long, holds the fixed thresholds' paint, or lies inside the grass.
        h = np.zeros((120, 200), bool)
        v = np.zeros_like(h)
        fixed = np.zeros_like(h)
        grass = np.random.default_rng(1).random(h.shape) < .2     # the stands' noise, read as turf at scattered pixels
        grass[:, 150:] = True                                    # and real grass on the right
        h[20, 10:12] = h[21, 10:12] = True       # a speck in the noise
        h[40, 10:30] = True                      # a long piece in the noise
        h[60, 10:12] = h[61, 10:12] = True       # a speck in the noise holding 3 pixels the fixed thresholds pass
        fixed[60, 10:12] = fixed[61, 10] = True
        v[80:82, 170:172] = True                 # a speck inside the grass
        kept_h, kept_v = pitch._long_paint(h, v, fixed, grass)
        self.assertFalse(kept_h[20:22, 10:12].any())
        self.assertTrue(kept_h[40, 10:30].all())
        self.assertTrue(kept_h[60:62, 10:12].all())
        self.assertTrue(kept_v[80:82, 170:172].all())
        fixed[61, 10] = False                    # 2 pixels: not enough
        self.assertFalse(pitch._long_paint(h, v, fixed, grass)[0][60:62, 10:12].any())


class PlaceVerdictTests(unittest.TestCase):
    """A refined camera place is handed to the segments when its frames' paint precision reaches CAMERA_MIN_PRECISION,
    or a lower CAMERA_AGREE_PRECISION while each frame fitted at the place agrees with its anchor's own homography on the
    ground (fullmatch.calibration.place_verdict)."""

    @classmethod
    def setUpClass(cls):
        targets = [((30+9*k) % 80+12, 28+(k % 4)*3) for k in range(8)]
        cls.homographies = [view(t, 1350) for t in targets]
        cls.seen = []
        for k, P in enumerate(cls.homographies):
            ev = camera_fit.Evidence(pitch.line_masks(evening(broadcast.render(P, seed=k, stands=True))), W, H)
            cls.seen.append((ev, None, None))

    def verdict(self, place, precision):
        from fullmatch import calibration as cal
        camera = camera_fit.MatchCamera(*place, W, H)
        return cal.place_verdict(camera, np.full(len(self.seen), precision), self.seen, self.homographies, SIZE)

    def test_the_right_place_is_kept_on_dim_paint(self):
        from fullmatch import calibration as cal
        ok, median, agreement, note = self.verdict(PLACE, .42)
        self.assertTrue(ok, note)
        self.assertAlmostEqual(median, .42)
        self.assertLess(agreement, cal.CAMERA_AGREE_M)

    def test_a_wrong_place_is_refused_on_dim_paint(self):
        for place in ((PLACE[0], PLACE[1]+8, PLACE[2]), (PLACE[0]+6, PLACE[1], PLACE[2]), (PLACE[0], PLACE[1], PLACE[2]+4)):
            ok, _, agreement, note = self.verdict(place, .42)
            self.assertFalse(ok, place)
            self.assertIn('agreement with the anchors', note)
            self.assertGreater(agreement, 1.0, place)

    def test_too_low_a_precision_is_refused_however_well_it_agrees(self):
        ok, _, agreement, _ = self.verdict(PLACE, .3)
        self.assertFalse(ok)
        self.assertLess(agreement, 1.0)

    def test_a_high_precision_is_kept_as_before(self):
        ok, _, _, note = self.verdict(PLACE, .6)
        self.assertTrue(ok, note)
        self.assertIsNone(note)


if __name__ == '__main__':
    unittest.main()
