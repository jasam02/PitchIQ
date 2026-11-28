"""Player Identity V2 (PLAYER_IDENTITY_V2.md): the identity evidence (fullmatch/reid), shirt-number consensus
(fullmatch/reid/jersey.py), the people's automatic joins and constraints (fullmatch/persons.py), the review list
(fullmatch/review.py), the review's corrections and routes. Synthetic matches (tests/intel_synth.py) with a stand-in
for the match's own appearance evidence; no video, no GPU.

Run:  python -m unittest test_identity_v2          (from this directory)
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import intel_synth as S  # noqa: E402
from fullmatch import corrections, persons, reid, review  # noqa: E402
from fullmatch.reid import jersey  # noqa: E402


class Look:
    """A stand-in for reid.Evidence: z-scores per (earlier, later) pair, a default for every other pair, shirt numbers."""

    def __init__(self, z=None, default=-1.0, numbers=None):
        self.z, self.default = dict(z or {}), default
        self.numbers = dict(numbers or {})
        self.meta = {'fingerprint': 'test-evidence', 'model': {'version': 'stub'}}
        self.gal = {}

    def look(self, a, b):
        z = self.z.get((a, b), self.default)
        return (.5+.1*z, z, None)


def people(m, evidence=None, items=()):
    data, index = m.build()
    auto = persons.build_from(index, data, m.galleries(data), {}, evidence=evidence)
    return data, index, auto, persons.resolve(auto, list(items))


def pid(m, k):
    return m.scene.people[k]['id']


# ---------------------------------------------------------------- the evidence's own helpers
class Evidence(unittest.TestCase):
    def test_k_centre_keeps_spread_samples(self):
        E = np.array([[1, 0], [.99, .14], [0, 1], [-1, 0], [.98, .2]], float)
        E /= np.linalg.norm(E, axis=1, keepdims=True)
        chosen = reid.k_centre(E, 3)
        self.assertEqual(len(chosen), 3)
        self.assertTrue({2, 3} <= set(chosen.tolist()), 'the far-apart samples are kept')
        self.assertEqual(reid.k_centre(E, 9).tolist(), list(range(5)))

    def test_galleries_head_tail_and_whole(self):
        from fullmatch.reid import crops as cr
        rows = np.zeros((6, len(cr.COLS)))
        rows[:, cr.C['time']] = [0, 10, 50, 200, 250, 300]
        emb = np.eye(6, 4)[:, :4]+.01
        emb /= np.linalg.norm(emb, axis=1, keepdims=True)
        g = reid.galleries(rows, emb, {i: 'A-01' for i in range(6)}, k=8, head_s=90.0)
        self.assertEqual(len(g['A-01']['head']), 3)           # 0, 10, 50 s
        self.assertEqual(len(g['A-01']['tail']), 2)           # 250 and 300 s (200 is more than 90 s before the end)
        self.assertEqual(len(g['A-01']['whole']), 6)

    def test_scaled_against_the_certain_different_pairs(self):
        ev = reid.Evidence({}, {'scale': {'n': 100, 'mean': .5, 'std': .1, 'quantiles': list(np.linspace(.3, .7, 200))}})
        z, share = ev.scaled(.7)
        self.assertAlmostEqual(z, 2.0, places=5)
        self.assertLess(share, .02)
        self.assertGreater(ev.scaled(.3)[1], .98)
        self.assertEqual(reid.Evidence({}, {'scale': {'n': 3}}).scaled(.9), (0.0, None))

    def test_negative_scale_needs_enough_pairs(self):
        gal = {f'A-{k:02d}': {'whole': np.eye(1, 4, k % 4)} for k in range(30)}
        team_of = {f: 'A' for f in gal}
        together = {f'A-{k:02d}|A-{k+1:02d}': 10 for k in range(29)}
        scale = reid.negative_scale(gal, together, team_of)
        self.assertEqual(scale['n'], 29)
        self.assertIn('quantiles', scale)
        self.assertEqual(reid.negative_scale(gal, {'A-00|A-01': 10}, team_of), {'n': 1})


# ---------------------------------------------------------------- shirt numbers
class Numbers(unittest.TestCase):
    def probs(self, number, p):
        row = np.full(100, (1-p)/99)
        row[number] = p
        return row

    def test_heads_make_a_distribution_over_the_numbers(self):
        legible = np.array([.9, .1])
        tens = np.zeros((2, 10)); tens[:, 0] = 1.0                # blank tens: a single digit
        units = np.zeros((2, 10)); units[:, 8] = 1.0
        P = jersey.number_probs(legible, tens, units)
        self.assertTrue(np.allclose(P.sum(1), 1.0))
        self.assertAlmostEqual(P[0, 8], .9)
        self.assertAlmostEqual(P[1, 0], .9)                        # mostly no legible number
        tens2 = np.zeros((1, 10)); tens2[0, 1] = 1.0
        self.assertAlmostEqual(jersey.number_probs([1.0], tens2, units[:1])[0, 18], 1.0)

    def test_neighbouring_frames_are_one_occasion(self):
        occ = jersey.occasions([10.0, 10.4, 10.8, 30.0], [self.probs(8, .95)]*4)
        self.assertEqual(len(occ), 2)
        self.assertEqual(occ[0][4], 3)

    def test_one_weak_3_does_not_override_strong_8s(self):
        times = [12*60+20, 12*60+21, 19*60+47, 27*60+33]
        probs = [self.probs(8, .7), self.probs(8, .97), self.probs(8, .96), self.probs(3, .45)]
        c = jersey.consensus(jersey.occasions(times, probs))
        self.assertEqual((c['state'], c['number']), ('confirmed', 8))

    def test_repeats_of_one_poor_image_do_not_confirm(self):
        c = jersey.consensus(jersey.occasions([5.0, 5.2, 5.4, 5.6], [self.probs(8, .97)]*4))
        self.assertEqual(c['state'], 'possible')                  # one occasion, however many frames

    def test_two_strong_numbers_conflict_and_mark_the_hand_over(self):
        times = [10.0, 20.0, 30.0, 100.0, 110.0, 120.0]
        probs = [self.probs(8, .95)]*3+[self.probs(12, .96)]*3
        c = jersey.consensus(jersey.occasions(times, probs))
        self.assertEqual(c['state'], 'conflicted')
        self.assertEqual(c['numbers'], [8, 12])
        self.assertAlmostEqual(jersey.hand_over(times, probs), 65.0)

    def test_nothing_legible_is_unknown(self):
        c = jersey.consensus(jersey.occasions([1.0, 9.0], [self.probs(0, .9)]*2))
        self.assertEqual(c['state'], 'unknown')


# ---------------------------------------------------------------- the people: automatic joins and constraints
class Joins(unittest.TestCase):
    def test_rule_needs_confidence_lead_and_a_short_gap(self):
        tracks = [['a', 'b'], ['c', 'd'], ['e', 'f']]
        conf = {('a', 'b'): .95, ('c', 'd'): .95, ('e', 'f'): .6}
        scores = {('a', 'b'): 4.0, ('x', 'b'): 0.5, ('c', 'd'): 4.0, ('e', 'f'): 4.0}
        gaps = {('a', 'b'): .4, ('c', 'd'): 5.0, ('e', 'f'): .4}
        out = persons.automatic_joins(tracks, conf, scores, lambda a, b: gaps[(a, b)])
        self.assertEqual([(a, b) for a, b, *_ in out], [('a', 'b')])

    def test_a_sub_second_gap_with_a_clear_look_is_one_person(self):
        m = S.Match(seconds=200)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 80.0, gap=.4))
        data, index, auto, res = people(m, Look({(first, later): 5.0}))
        self.assertEqual(res['person'][first], res['person'][later])
        p = res['people'][res['person'][first]]
        self.assertEqual(p['how'], 'joined automatically')
        self.assertFalse(p['provisional'])
        self.assertTrue(any(j['from'] == first and j['to'] == later for j in res['joins']))

    def test_a_long_gap_is_never_joined_automatically(self):
        m = S.Match(seconds=200)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 80.0, gap=20.0))
        data, index, auto, res = people(m, Look({(first, later): 6.0}))
        # never joined SURE: the place joins them as an estimate only (one player per place), for the review
        self.assertFalse(any(j['from'] == first and j['to'] == later and not j.get('estimate') for j in res['joins']))
        self.assertTrue(res['people'][res['person'][later]]['provisional'])             # still an estimate
        self.assertFalse(res['people'][res['person'][later]]['display'].endswith('?'))  # shown plainly

    def test_different_player_blocks_the_join_and_says_why(self):
        m = S.Match(seconds=200)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 80.0, gap=.4))
        data, index, auto, res = people(m, Look({(first, later): 5.0}),
                                        items=[{'kind': 'different', 'target': later, 'other': first}])
        self.assertNotEqual(res['person'][first], res['person'][later])
        self.assertNotIn((first, later), {(j['from'], j['to']) for j in res['joins']})

    def test_a_join_you_already_made_is_no_conflict(self):
        m = S.Match(seconds=200)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 80.0, gap=.4))
        data, index, auto, res = people(m, Look({(first, later): 5.0}),
                                        items=[{'kind': 'merge', 'target': later, 'into': first}])
        self.assertEqual(res['person'][first], res['person'][later])
        self.assertEqual(res['conflicts'], [])
        self.assertEqual(res['people'][res['person'][first]]['how'], 'joined by you')

    def test_without_evidence_nothing_changes_for_a_two_second_gap(self):
        m = S.Match(seconds=200)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 80.0, gap=2.0))
        data, index, auto, res = people(m, None)
        self.assertFalse(any(j['to'] == later and not j.get('estimate') for j in res['joins']))     # no sure join
        self.assertTrue(res['people'][res['person'][later]]['provisional'])


class ShirtNumbers(unittest.TestCase):
    def match(self):
        m = S.Match(seconds=300)
        a = m.team('A')
        m.team('B')
        self.lb1 = pid(m, a['LB'])
        self.lb2 = pid(m, m.cut(a['LB'], 100.0, gap=60.0))
        self.rb = pid(m, a['RB'])
        return m

    def confirmed(self, n):
        return {'state': 'confirmed', 'number': n}

    def test_the_same_confirmed_number_joins_across_a_long_gap(self):
        m = self.match()
        ev = Look(default=.5, numbers={self.lb1: self.confirmed(3), self.lb2: self.confirmed(3), self.rb: self.confirmed(2)})
        data, index, auto, res = people(m, ev)
        self.assertEqual(res['person'][self.lb1], res['person'][self.lb2])
        self.assertTrue(any(j.get('by') == 'shirt number' for j in res['joins']))
        p = res['people'][res['person'][self.lb1]]
        self.assertEqual((p['number'], p['numberState']), (3, 'confirmed'))
        self.assertNotEqual(res['person'][self.rb], res['person'][self.lb1])

    def test_an_appearance_against_it_stops_a_number_join(self):
        m = self.match()
        ev = Look(default=-2.0, numbers={self.lb1: self.confirmed(3), self.lb2: self.confirmed(3)})
        data, index, auto, res = people(m, ev)
        self.assertFalse(any(j.get('by') == 'shirt number' for j in res['joins']))   # no join by the number

    def test_different_numbers_are_never_linked(self):
        m = self.match()
        ev = Look(default=3.0, numbers={self.lb1: self.confirmed(3), self.lb2: self.confirmed(7)})
        data, index, auto, res = people(m, ev)
        scored = {(a, b) for a, b, s in auto['teams']['A']['scores']}
        self.assertNotIn((self.lb1, self.lb2), scored)
        self.assertNotEqual(res['person'][self.lb1], res['person'][self.lb2])

    def test_a_number_join_never_makes_one_person_seen_twice(self):
        m = S.Match(seconds=300)
        a = m.team('A')
        m.team('B')
        x = pid(m, a['LB'])
        y = pid(m, m.cut(a['LB'], 150.0, gap=30.0))
        z = pid(m, a['LCB'])                                  # on the pitch the whole time: overlaps both
        ev = Look(default=.5, numbers={x: self.confirmed(4), y: self.confirmed(4), z: self.confirmed(4)})
        data, index, auto, res = people(m, ev)
        self.assertNotEqual(res['person'][z], res['person'][x])
        self.assertNotEqual(res['person'][z], res['person'][y])


# ---------------------------------------------------------------- the review list and its corrections
class Review(unittest.TestCase):
    def setUp(self):
        m = S.Match(seconds=300)
        a = m.team('A')
        m.team('B')
        self.first = pid(m, a['LB'])
        self.later = pid(m, m.cut(a['LB'], 100.0, gap=20.0))
        self.short = pid(m, m.cut(a['RB'], 200.0, gap=20.0))
        self.data, self.index, self.auto, self.res = people(m, None)

    def snap(self, items=()):
        return {'auto': self.auto, 'people': persons.resolve(self.auto, list(items)), 'items': list(items)}

    def test_cards_ask_about_the_places_estimates_most_time_first(self):
        cards = review.cards(self.snap())
        pairs = [(c['earlier']['fragment'], c['later']['fragment']) for c in cards]
        self.assertIn((self.first, self.later), pairs)
        self.assertEqual(cards, sorted(cards, key=lambda c: -c['priority']))
        c = next(c for c in cards if c['later']['fragment'] == self.later)
        self.assertEqual(c['team'], 'A')
        self.assertGreater(c['gapSeconds'], 15)

    def test_answered_questions_do_not_come_back(self):
        for kind in ('unsure', 'different'):
            items = [{'kind': kind, 'target': self.later, 'other': self.first, 'id': 'x'}]
            pairs = [(c['earlier']['fragment'], c['later']['fragment']) for c in review.cards(self.snap(items))]
            self.assertNotIn((self.first, self.later), pairs, kind)
        items = [{'kind': 'merge', 'target': self.later, 'into': self.first, 'id': 'y'}]
        pairs = [(c['earlier']['fragment'], c['later']['fragment']) for c in review.cards(self.snap(items))]
        self.assertNotIn((self.first, self.later), pairs)

    def test_the_corrections_accept_different_and_unsure(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'assembly').mkdir()
            people_now = persons.resolve(self.auto, [])
            e = corrections.add(folder, self.index, {}, {'kind': 'different', 'target': self.later, 'other': self.first},
                                people=people_now)
            self.assertEqual((e['kind'], e['target'], e['other']), ('different', self.later, self.first))
            corrections.add(folder, self.index, {}, {'kind': 'unsure', 'target': self.later, 'other': self.first}, people=people_now)
            with self.assertRaises(ValueError):
                corrections.add(folder, self.index, {}, {'kind': 'different', 'target': self.later, 'other': self.later},
                                people=people_now)
            with self.assertRaises(ValueError):
                corrections.add(folder, self.index, {}, {'kind': 'different', 'target': self.later, 'other': self.first})
            self.assertEqual([c['kind'] for c in corrections.load(folder)], ['different', 'unsure'])


class Routes(unittest.TestCase):
    def test_review_and_pictures(self):
        import test_intel_routes as T
        with tempfile.TemporaryDirectory() as tmp:
            video, folder = T.write_match(Path(tmp))
            client = T.app_for(video)
            r = client.get(f'/api/match/identity/review?id={T.MATCH}')
            self.assertEqual(r.status_code, 200)
            self.assertIn(r.get_json()['state'], ('not-ready', 'ready'))
            client.post('/api/match/intel/build', json={'match': T.MATCH})
            for _ in range(300):
                if client.get(f'/api/match/intel?id={T.MATCH}').get_json()['state'] in ('ready', 'error'):
                    break
                import time
                time.sleep(.1)
            d = client.get(f'/api/match/identity/review?id={T.MATCH}').get_json()
            self.assertEqual(d['state'], 'ready')
            self.assertIsInstance(d['cards'], list)
            self.assertFalse(d['pictures'])                    # no video: no evidence, no pictures
            r = client.get(f'/api/match/identity/thumb?id={T.MATCH}&fragment=A-01')
            self.assertEqual(r.status_code, 404)
            import threading
            for t in threading.enumerate():
                if t.name in ('match-intel', 'match-possession2', 'moments-build'):
                    t.join(timeout=60)


if __name__ == '__main__':
    unittest.main()
