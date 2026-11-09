"""Match kits (fullmatch/kits.py): one kit model for a whole match, locked in every segment."""
import json
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fullmatch import identities, kits  # noqa: E402
from soccer.teams import TeamModel, fit_team_model, hellinger, kit_vote  # noqa: E402
from soccer.tracker import refit_kits  # noqa: E402

OLD_KEYS = {'learned', 'a', 'b', 'referee', 'spread', 'spreadA', 'spreadB', 'shortsA', 'shortsB', 'refereeShorts', 'keepers',
            'samples', 'meaning'}


def hist(spec, rng=None, noise=0.0):
    """A 24-bin jersey histogram from {bin: weight}, with optional noise mass spread over a few neighbours."""
    v = np.zeros(24)
    for k, w in spec.items():
        v[k] += w
    if rng is not None and noise:
        for k in rng.choice(24, 3, replace=False):
            v[k] += noise*rng.random()
    return v/v.sum()


BLUE = {16: .5, 17: .3, 0: .2}          # a blue hue with dark folds
WHITE = {3: .5, 2: .3, 1: .2}           # greys from bright to shaded
YELLOW = {8: .6, 9: .3, 0: .1}
RED = {4: .7, 5: .3}


def shirt(spec, t, cls='player', rng=None, noise=.25):
    return {'t': t, 'cls': cls, 'jersey': hist(spec, rng, noise), 'shorts': np.full(12, 1/12), 'weight': 1.0, 'height': 60.0,
            'swatch': '#808080'}


def match_shirts(rng, blue=400, white=150, referees=60, yellow_players=25):
    out = [shirt(BLUE, i*.5, rng=rng) for i in range(blue)]
    out += [shirt(WHITE, i*.7+.1, rng=rng) for i in range(white)]
    out += [shirt(YELLOW, i*3.0, 'referee', rng=rng, noise=.1) for i in range(referees)]
    out += [shirt(YELLOW, i*5.0+.2, rng=rng, noise=.1) for i in range(yellow_players)]   # referees the detector called players
    return sorted(out, key=lambda s: s['t'])


class TeamModelJson(unittest.TestCase):
    def test_an_unlocked_model_writes_what_it_always_did(self):
        m = TeamModel(hist(BLUE), hist(WHITE), None, .2, 20)
        out = m.to_json()
        self.assertEqual(set(out), OLD_KEYS)
        self.assertEqual(out['meaning'], 'Kit groups learned from torso colour; A/B naming is arbitrary within the run.')
        self.assertFalse(TeamModel.from_json(out).locked)

    def test_a_locked_model_round_trips(self):
        m = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, locked=True)
        back = TeamModel.from_json(json.loads(json.dumps(m.to_json())))
        self.assertTrue(back.locked)
        self.assertLess(hellinger(back.a, m.a), 1e-3)

    def test_locked_needs_two_kits(self):
        self.assertFalse(TeamModel.from_json({'locked': True, 'a': hist(BLUE).tolist(), 'b': None}).locked)


class LockedVote(unittest.TestCase):
    def test_a_locked_model_takes_shirts_a_little_further_from_its_kit(self):
        a, b = hist(BLUE), hist(WHITE)
        # a white shirt in another light: between .5 and .6 from the white kit, far nearer it than the blue one
        shirt_ = None
        for w in np.linspace(.05, .95, 181):
            x = hist({3: w*.5, 2: w*.3, 1: w*.2, 8: 1-w})   # the white kit's greys, part of the shirt in a warm light
            if .5 < hellinger(x, b) < .6 and hellinger(x, a)-hellinger(x, b) > .1:
                shirt_ = x
                break
        self.assertIsNotNone(shirt_)
        unlocked = TeamModel(a, b, None, .3, 500)
        locked = TeamModel(a, b, None, .3, 500, locked=True)
        self.assertIsNone(kit_vote(unlocked, shirt_).team, 'a segment model keeps its .5 limit')
        self.assertEqual(kit_vote(locked, shirt_).team, 'B')


class _Ids:
    """IdentityManager's kit-sample interface, with fixed answers."""

    def __init__(self, team=(), referee=(), keepers=()):
        self.team, self.referee, self.keepers, self.asked = list(team), list(referee), list(keepers), 0

    def team_samples(self, current, time):
        self.asked += 1
        return self.team

    def referee_samples(self, model=None):
        return self.referee

    def keeper_samples(self):
        return self.keepers


class RefitKits(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(3)
        # a segment that sees two other kits: an unlocked model follows them, a locked one does not
        self.ids = _Ids([{'jersey': hist(RED, rng, .1), 'weight': 1, 'order': i} for i in range(10)] +
                        [{'jersey': hist(YELLOW, rng, .1), 'weight': 1, 'order': i+.5} for i in range(10)],
                        [hist(YELLOW)]*3)

    def test_a_locked_model_never_refits_its_team_kits(self):
        m = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, locked=True)
        out = refit_kits(m, self.ids, {}, 10.0)
        self.assertLess(hellinger(out.a, m.a), 1e-6)
        self.assertLess(hellinger(out.b, m.b), 1e-6)
        self.assertTrue(out.locked)
        self.assertEqual(self.ids.asked, 0, 'no team samples are even collected')

    def test_a_locked_model_without_a_referee_kit_learns_it(self):
        m = TeamModel(hist(BLUE), hist(WHITE), None, .3, 500, locked=True)
        out = refit_kits(m, _Ids(referee=[hist(YELLOW), hist(YELLOW)]), {}, 10.0)
        self.assertIsNotNone(out.referee)
        self.assertLess(hellinger(out.a, m.a), 1e-6)

    def test_an_unlocked_model_refits_as_before(self):
        m = TeamModel(hist(BLUE), hist(WHITE), None, .2, 20)
        rng = np.random.default_rng(4)
        # the same two kits under another light: the refit blends towards them
        ids = _Ids([{'jersey': hist({16: .3, 17: .5, 0: .2}, rng, .05), 'weight': 1, 'order': i} for i in range(10)] +
                   [{'jersey': hist({3: .3, 2: .5, 1: .2}, rng, .05), 'weight': 1, 'order': i+.5} for i in range(10)])
        expected = fit_team_model(ids.team_samples({}, 10.0), m)
        out = refit_kits(m, ids, {}, 10.0)
        self.assertLess(hellinger(out.a, expected.a), 1e-6)
        self.assertGreater(hellinger(out.a, m.a), .01, 'the refit moved towards the shirts it saw')


class MatchFit(unittest.TestCase):
    def test_a_broad_split_needs_the_fixed_floors(self):
        rng = np.random.default_rng(5)
        # every shirt with mass in three random other bins: the spread hits its cap (.35), so the kits (about .67 apart)
        # are not 2*spread+.1 apart; over a whole match that is the light, not one kit
        samples = [{'jersey': hist(BLUE, rng, .3), 'weight': 1, 'order': i} for i in range(140)]
        samples += [{'jersey': hist(WHITE, rng, .3), 'weight': 1, 'order': i+.5} for i in range(60)]
        self.assertFalse(fit_team_model(samples).ready, 'a segment fit wants the kits apart by more than their spread')
        loose = fit_team_model(samples, relative=False)
        self.assertTrue(loose.ready)
        self.assertEqual({kit_vote(loose, hist(BLUE)).team, kit_vote(loose, hist(WHITE)).team}, {'A', 'B'})

    def test_one_kit_is_still_not_two(self):
        rng = np.random.default_rng(6)
        samples = [{'jersey': hist(BLUE, rng, .3), 'weight': 1, 'order': i} for i in range(200)]
        self.assertFalse(fit_team_model(samples, relative=False).ready)

    def test_the_match_kits_from_the_whole_match(self):
        rng = np.random.default_rng(7)
        out = kits.fit(match_shirts(rng), 500, 500)
        self.assertIsNone(out['refused'])
        model = TeamModel.from_json(out['model'])
        self.assertTrue(model.locked)
        self.assertEqual({kit_vote(model, hist(BLUE)).team, kit_vote(model, hist(WHITE)).team}, {'A', 'B'})
        self.assertTrue(kit_vote(model, hist(YELLOW)).ref_like, 'the referees are their own kit')
        self.assertGreaterEqual(out['agreement']['agree'], kits.AGREE)
        self.assertEqual(out['samples']['players'], 550, 'the yellow shirts the detector called players are left out of the fit')

    def test_one_kit_is_refused(self):
        rng = np.random.default_rng(8)
        shirts = [shirt(BLUE, i*.5, rng=rng) for i in range(600)]
        out = kits.fit(shirts, 500, 500)
        self.assertIsNone(out['model'])
        self.assertIn('two kits', out['refused'])

    def test_too_few_shirts_are_refused(self):
        rng = np.random.default_rng(9)
        out = kits.fit(match_shirts(rng, blue=60, white=30, referees=5, yellow_players=0), 50, 50)
        self.assertIsNone(out['model'])
        self.assertIn('needed', out['refused'])

    def test_swapping_the_letters(self):
        rng = np.random.default_rng(7)
        out = kits.fit(match_shirts(rng), 500, 500)
        sw = kits.swapped(out)
        a, b = TeamModel.from_json(out['model']), TeamModel.from_json(sw['model'])
        self.assertEqual(kit_vote(a, hist(BLUE)).team, {'A': 'B', 'B': 'A'}[kit_vote(b, hist(BLUE)).team])
        self.assertTrue(b.locked)
        self.assertEqual((sw['swatches']['A'], sw['swatches']['B']), (out['swatches']['B'], out['swatches']['A']))

    def test_the_seed_of_a_segment_job(self):
        result = {'model': TeamModel(hist(BLUE), hist(WHITE), None, .3, 500, locked=True).to_json()}
        self.assertIsNone(kits.seed(None, None))
        self.assertEqual(kits.seed({'registry': {'x': 1}}, None), {'registry': {'x': 1}})
        seeded = kits.seed({'registry': {'x': 1}}, result)
        self.assertEqual(seeded['registry'], {'x': 1})
        self.assertTrue(TeamModel.from_json(seeded['teams']).locked)

    def test_sample_times_skip_the_break(self):
        times = kits.sample_times([{'start': 0, 'end': 100}, {'start': 200, 'end': 260}], 10)
        self.assertEqual(times[0], 2.0)
        self.assertTrue(all(t <= 98 or t >= 202 for t in times))
        self.assertFalse(any(100 < t < 200 for t in times))


def unit(v):
    v = np.asarray(v, float)
    return v/np.linalg.norm(v)


def embeddings(rng, centre, n, noise=.6):
    """n unit appearance descriptors scattered about a centre direction."""
    return np.array([unit(centre+noise*rng.normal(size=len(centre))/np.sqrt(len(centre))) for _ in range(n)])


class AppearanceVote(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(11)
        self.ea, self.eb = unit(rng.normal(size=64)), unit(rng.normal(size=64))
        self.model = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, locked=True, emb_a=self.ea, emb_b=self.eb)

    def test_the_appearance_decides_the_team(self):
        # a shaded white shirt: its colour is the blue kit's, its appearance team B's
        v = kit_vote(self.model, hist(BLUE), None, self.eb)
        self.assertEqual(v.team, 'B')
        self.assertTrue(v.by_appearance)
        self.assertFalse(v.outlier)
        self.assertGreater(v.lead, .5)
        self.assertGreaterEqual(v.margin, .06, 'a decided appearance vote passes the role decision margin')

    def test_a_close_call_stays_undecided(self):
        mid = unit(self.ea+self.eb)
        v = kit_vote(self.model, hist(BLUE), None, mid)
        self.assertIsNone(v.team, 'never the colour guess when the appearance cannot tell')
        self.assertTrue(v.by_appearance)

    def test_the_colours_still_find_the_referee(self):
        v = kit_vote(self.model, hist(YELLOW), None, self.ea)
        self.assertTrue(v.ref_like)
        self.assertIsNone(v.team)
        self.assertFalse(v.by_appearance)

    def test_without_centroids_or_an_embedding_the_colour_votes(self):
        plain = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, locked=True)
        self.assertEqual(kit_vote(plain, hist(BLUE), None, self.eb).team, 'A')
        self.assertEqual(kit_vote(self.model, hist(BLUE)).team, 'A')
        unlocked = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, emb_a=self.ea, emb_b=self.eb)
        self.assertEqual(kit_vote(unlocked, hist(BLUE), None, self.eb).team, 'A', 'a segment model never uses them')

    def test_the_centroids_round_trip_and_swap(self):
        back = TeamModel.from_json(json.loads(json.dumps(self.model.to_json())))
        self.assertLess(float(np.abs(back.emb_a-self.ea).max()), 1e-4)
        sw = TeamModel.from_json(kits.swapped({'model': self.model.to_json(), 'swatches': {}, 'votes': {}})['model'])
        self.assertLess(float(np.abs(sw.emb_a-self.eb).max()), 1e-4)
        self.assertEqual(kit_vote(sw, hist(BLUE), None, self.eb).team, 'A')
        unlocked = TeamModel(hist(BLUE), hist(WHITE), None, .2, 20, emb_a=self.ea, emb_b=self.eb).to_json()
        self.assertEqual(set(unlocked), OLD_KEYS, 'an unlocked model writes what it always did')

    def test_an_appearance_vote_is_clear_by_its_lead(self):
        from soccer.identity import IdentityManager
        clear = kit_vote(self.model, hist(BLUE), None, self.eb)
        self.assertTrue(IdentityManager._clear_vote(clear, 'B', self.model))
        rng = np.random.default_rng(12)
        weak = kit_vote(self.model, hist(BLUE), None, unit(self.ea+1.03*self.eb+.001*rng.normal(size=64)))
        if weak.team == 'B':
            self.assertEqual(IdentityManager._clear_vote(weak, 'B', self.model), weak.lead >= .02)


class KickoffLineups(unittest.TestCase):
    def test_sides_of_the_halfway_line(self):
        line = (np.array([500.0, 100.0]), np.array([520.0, 900.0]))
        boxes = [[300, 400, 330, 480], [700, 400, 730, 480], [505, 400, 530, 480]]
        self.assertEqual(kits.sides(boxes, line), [True, False, None])

    def test_side_accuracy(self):
        rng = np.random.default_rng(13)
        ca, cb = unit(rng.normal(size=32)), unit(rng.normal(size=32))
        E = np.vstack([embeddings(rng, ca, 8, .3), embeddings(rng, cb, 8, .3)])
        left = np.array([True]*8+[False]*8)
        self.assertEqual(kits.side_accuracy(E, left), 1.0)
        mixed = np.array([True, False]*8)
        self.assertLess(kits.side_accuracy(E, mixed), .7)

    def frames(self, rng, ca, cb, times, period, left_team, accuracy=.95, n=8):
        out = []
        for t in times:
            E = np.vstack([embeddings(rng, ca, n), embeddings(rng, cb, n)])
            left = np.array([True]*n+[False]*n) if left_team == 'a' else np.array([False]*n+[True]*n)
            jerseys = [hist(WHITE)]*n+[hist(BLUE)]*n   # team a wears white
            out.append({'period': period, 't': t, 'left': left, 'embedding': E, 'jersey': jerseys, 'accuracy': accuracy})
        return out

    def test_the_line_up_is_the_first_run(self):
        rng = np.random.default_rng(14)
        ca, cb = unit(rng.normal(size=32)), unit(rng.normal(size=32))
        fs = self.frames(rng, ca, cb, [1, 2, 4], 0, 'a')+self.frames(rng, ca, cb, [15], 0, 'b')
        fs += self.frames(rng, ca, cb, [3], 0, 'a', accuracy=.5)
        self.assertEqual([f['t'] for f in kits.lineup(fs, 0)], [1, 2, 4], 'a layout after the kick-off is not the line-up')

    def test_the_ends_swap_and_the_letters_follow_the_colours(self):
        rng = np.random.default_rng(15)
        ca, cb = unit(rng.normal(size=32)), unit(rng.normal(size=32))
        # team a (white) on the image's left in the first period, on its right in the second
        fs = self.frames(rng, ca, cb, [0, 1, 2], 0, 'a')+self.frames(rng, ca, cb, [3370, 3371, 3372], 1, 'b')
        colour = TeamModel(hist(BLUE), hist(WHITE), hist(YELLOW), .3, 500, locked=True)
        found = kits.appearance_teams(fs, colour)
        self.assertTrue(found['report']['used'])
        self.assertEqual(found['report']['shirts'], [48, 48])
        self.assertGreater(float(found['b'] @ ca), float(found['b'] @ cb), 'white team a is colour kit B')
        self.assertEqual(found['report']['firstPeriodLeft'], 'B')
        model = colour.replace(emb_a=found['a'], emb_b=found['b'])
        held = embeddings(rng, ca, 40)
        self.assertGreater(np.mean([kit_vote(model, hist(BLUE), None, e).team == 'B' for e in held]), .9)

    def test_too_few_line_up_shirts_leave_the_colours(self):
        rng = np.random.default_rng(16)
        ca, cb = unit(rng.normal(size=32)), unit(rng.normal(size=32))
        fs = self.frames(rng, ca, cb, [0], 0, 'a', n=6)
        found = kits.appearance_teams(fs, TeamModel(hist(BLUE), hist(WHITE), None, .3, 500, locked=True))
        self.assertIsNone(found['a'])
        self.assertIn('needed', found['report']['refused'])

    def test_fit_with_line_ups_votes_by_appearance(self):
        rng = np.random.default_rng(17)
        shirts = match_shirts(rng, white=300)
        ca, cb = unit(rng.normal(size=32)), unit(rng.normal(size=32))
        for s in shirts:   # the white team's shirts look blue to the colours half the time; their appearance does not
            white = s['jersey'][3] > s['jersey'][16]
            s['embedding'] = embeddings(rng, ca if white else cb, 1)[0] if s['cls'] == 'player' else None
            if white and rng.random() < .25:
                s['jersey'] = hist(BLUE, rng, .25)
        fs = self.frames(rng, ca, cb, [0, 1, 2], 0, 'a')+self.frames(rng, ca, cb, [3370, 3371], 1, 'b')
        out = kits.fit(shirts, 500, 500, lineups=fs)
        self.assertTrue(out['appearance']['used'])
        model = TeamModel.from_json(out['model'])
        self.assertIsNotNone(model.emb_a)
        white = kit_vote(model, hist(WHITE)).team   # the colour kits' letter of the white kit
        mine, other = (model.emb_a, model.emb_b) if white == 'A' else (model.emb_b, model.emb_a)
        self.assertGreater(float(mine @ ca), float(other @ ca), 'the white team keeps the letter of the white kit')
        colour_only = kits.fit(shirts, 500, 500)
        self.assertNotIn('appearance', colour_only)
        self.assertGreater(out['votes'][white], colour_only['votes'][white]+.05, 'the shaded white shirts vote white')


class BurnedInOverlays(unittest.TestCase):
    """fixed_overlays: a box that never moves while the picture around it does is a burned-in overlay (a watermark)."""
    LOGO = [.9, .889, .019, .044]

    def frames(self, n, moving_scene=True, logo=True, still_person=False, rng=None):
        rng = rng or np.random.default_rng(21)
        sightings, thumbs = [], {}
        for k in range(n):
            base = rng.integers(0, 255, size=(36, 64)).astype(np.uint8) if moving_scene else np.full((36, 64), 90, np.uint8)
            thumbs[k] = base
            if logo:
                jitter = rng.normal(0, .0005, 2)
                sightings.append((k, [self.LOGO[0]+jitter[0], self.LOGO[1]+jitter[1], self.LOGO[2], self.LOGO[3]]))
            if still_person:
                sightings.append((k, [.4, .5, .02, .07]))
            sightings.append((k, [float(rng.uniform(.05, .8)), float(rng.uniform(.2, .8)), .015, .05]))   # someone moving
        return sightings, thumbs

    def test_the_watermark_is_an_overlay(self):
        sightings, thumbs = self.frames(100)
        found = kits.fixed_overlays(sightings, thumbs, 100)
        self.assertEqual(len(found), 1)
        self.assertLess(max(abs(a-b) for a, b in zip(found[0]['box'], self.LOGO)), .002)
        self.assertGreaterEqual(found[0]['scene'], kits.OVERLAY_SCENE)

    def test_someone_still_before_a_still_camera_is_not(self):
        sightings, thumbs = self.frames(100, moving_scene=False, logo=False, still_person=True)
        self.assertEqual(kits.fixed_overlays(sightings, thumbs, 100), [], 'the picture never changed: no overlay')

    def test_a_rare_spot_is_not(self):
        sightings, thumbs = self.frames(100)
        rare = [(k, b) for k, b in sightings if not (abs(b[0]-self.LOGO[0]) < .01 and k % 25)]
        self.assertEqual(kits.fixed_overlays(rare, thumbs, 100), [], 'seen in 4% of the frames only')

    def test_on_overlay_and_the_seed(self):
        logo = [{'box': self.LOGO}]
        self.assertTrue(kits.on_overlay([.9, .88, .02, .05], logo))
        self.assertFalse(kits.on_overlay([.5, .5, .02, .06], logo))
        self.assertFalse(kits.on_overlay([.85, .70, .1, .25], logo), 'a near player walking past: the centre is elsewhere')
        result = {'model': TeamModel(hist(BLUE), hist(WHITE), None, .3, 500, locked=True).to_json(), 'overlays': logo}
        self.assertEqual(kits.seed(None, result)['overlays'], [self.LOGO])
        self.assertNotIn('overlays', kits.seed(None, {'model': result['model'], 'overlays': []}))

    def test_the_tracker_rejects_detections_on_an_overlay(self):
        from soccer import tracker as tr
        self.assertTrue(tr._on_overlay([.9, .885, .02, .05], [self.LOGO]))
        self.assertFalse(tr._on_overlay([.3, .5, .02, .06], [self.LOGO]))


class LockedMapping(unittest.TestCase):
    def digest(self, index, a, b, locked):
        return {'index': index, 'entries': {}, 'kit': {'learned': True, 'a': hist(a).tolist(), 'b': hist(b).tolist(), 'samples': 20,
                                                       'locked': locked}}

    def test_locked_segments_keep_their_letters(self):
        digests = [self.digest(0, BLUE, WHITE, True), self.digest(1, WHITE, BLUE, True)]
        mapping, _ = identities.team_mapping(digests, {})
        self.assertEqual(mapping[1], {'swap': False, 'method': 'locked'})

    def test_unlocked_segments_are_still_mapped_by_kit(self):
        digests = [self.digest(0, BLUE, WHITE, False), self.digest(1, WHITE, BLUE, False)]
        mapping, _ = identities.team_mapping(digests, {})
        self.assertTrue(mapping[1]['swap'])
        self.assertEqual(mapping[1]['method'], 'kit')


if __name__ == '__main__':
    unittest.main()
