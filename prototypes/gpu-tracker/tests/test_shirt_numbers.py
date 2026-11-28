"""Shirt numbers read by PARSeq (fullmatch/reid/numbers.py, fullmatch/reid/parseq.py) and one player per place
(fullmatch/persons.py: ESTIMATE_JOINS, FILL_FREE, NUMBER_LINK, the substitution rule) on synthetic matches
(tests/intel_synth.py). No video; the model itself is run only when its weights are in models/ (never downloaded by a
test).

Run:  python -m unittest test_shirt_numbers          (from this directory)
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
from fullmatch import persons, reid, review  # noqa: E402
from fullmatch.reid import numbers as nb  # noqa: E402


class Look:
    """A stand-in for reid.Evidence (as in test_identity_v2): z-scores per pair, shirt numbers per fragment."""

    def __init__(self, z=None, default=-1.0, numbers=None):
        self.z, self.default = dict(z or {}), default
        self.numbers = dict(numbers or {})
        self.numbers_fp = 'test-numbers' if numbers else None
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


def confirmed(n):
    return {'state': 'confirmed', 'number': n, 'support': 3, 'others': 0}


def link_of(res, fragment):
    for plist in res['places'].values():
        for pl in plist:
            for node in pl['nodes']:
                if fragment in node['fragments']:
                    return node.get('link')
    return None


# ---------------------------------------------------------------- readings
class Readings(unittest.TestCase):
    def test_both_crops_must_read_the_same_number(self):
        self.assertEqual(nb.agree([('15', .97), ('15', .93)]), (15, .93))
        self.assertEqual(nb.agree([('15', .97), ('16', .99)]), (0, 0.0))
        self.assertEqual(nb.agree([('15', .97), ('', .99)]), (0, 0.0))

    def test_only_a_number_one_to_ninety_nine_counts(self):
        for text in ('B', '7a', '123', '0', '07', '1.5', ''):
            self.assertEqual(nb.agree([(text, .99), (text, .99)]), (0, 0.0), text)
        self.assertEqual(nb.agree([('9', .95), ('9', .96)]), (9, .95))

    def test_numbers_from_the_stored_readings(self):
        t = np.array([10.0, 20.0, 30.0, 40.0, 5.0, 50.0])
        f = np.array(['A-01', 'A-01', 'A-01', 'A-01', 'A-02', 'A-02'])
        n = np.array([8, 8, 0, 8, 3, 0], np.int16)
        c = np.array([.95, .97, 0, .96, .99, 0], np.float32)
        out = nb.numbers_from(t, f, n, c)
        self.assertEqual((out['A-01']['state'], out['A-01']['number']), ('confirmed', 8))
        self.assertEqual(out['A-02']['state'], 'possible')        # one confident look is never a number

    def test_cut_stays_inside_the_image(self):
        img = np.zeros((100, 200, 3), np.uint8)
        c = nb.cut(img, (190.0, 90.0, 40.0, 80.0), nb.CROPS[0])
        self.assertEqual(c.shape[2], 3)
        self.assertLessEqual(c.shape[0], 100)

    def test_stored_numbers_round_trip_and_key_the_people(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            asm = folder/'assembly'
            (asm/'identity').mkdir(parents=True)
            (asm/'match.json').write_text(json.dumps({'roster': []}), encoding='utf-8')
            ev_fp = reid.fingerprint(folder)
            fp, npz_path, json_path = nb._paths(folder, ev_fp)
            reid._atomic_npz(npz_path, times=np.array([1.0, 9.0]), fragments=np.array(['A-01', 'A-01']),
                             numbers=np.array([4, 4], np.int16), confidence=np.array([.99, .98], np.float16))
            reid._atomic_json(json_path, {'fingerprint': fp, 'reader': nb.READER})
            got = nb.stored(folder, ev_fp)
            self.assertIsNotNone(got)
            self.assertEqual(got[1]['A-01']['number'], 4)
            self.assertEqual(nb.stored_fingerprint(folder, ev_fp), fp)
            self.assertIsNone(nb.stored_fingerprint(folder, 'another-evidence'))
            ev = reid.Evidence({}, {'fingerprint': ev_fp})
            self.assertEqual(reid.identity_key(ev), ev_fp)
            nb.attach(folder, ev, video=None)
            self.assertEqual(ev.numbers['A-01']['number'], 4)
            self.assertEqual(reid.identity_key(ev), f'{ev_fp}+{fp}')   # the people rebuild when numbers arrive

    def test_without_numbers_attach_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            ev = reid.Evidence({}, {'fingerprint': 'x'})
            self.assertIs(nb.attach(tmp, ev, video=None), ev)
            self.assertIsNone(ev.numbers)
            self.assertIsNone(nb.attach(tmp, None))


class Model(unittest.TestCase):
    """The timm-free copy of PARSeq (fullmatch/reid/parseq.py)."""

    def test_the_released_configuration(self):
        from fullmatch.reid import parseq as pq
        self.assertEqual(len(pq.CHARSET), 94)
        self.assertEqual(pq.CHARSET[:10], '0123456789')
        self.assertEqual((pq.EOS, pq.BOS, pq.PAD, pq.NUM_TOKENS), (0, 95, 96, 97))
        self.assertEqual(pq.digit_id(7), 8)

    def test_text_cuts_at_the_end_token(self):
        import torch
        from fullmatch.reid import parseq as pq
        logits = torch.full((1, 4, 95), -10.0)
        for k, tok in enumerate((pq.digit_id(1), pq.digit_id(5), pq.EOS, pq.digit_id(3))):
            logits[0, k, tok] = 10.0
        (s, p), = pq.text(logits)
        self.assertEqual(s, '15')
        self.assertGreater(p, .99)

    @unittest.skipUnless((Path(HERE).parent/'models'/'parseq-bb5792a6.pt').is_file(), 'the PARSeq weights are not in models/')
    def test_the_weights_load_and_read_a_drawn_number(self):
        import cv2
        import torch
        from fullmatch.reid import parseq as pq
        model = pq.load(device='cpu')
        img = np.full((64, 128, 3), 235, np.uint8)
        cv2.putText(img, '27', (22, 52), cv2.FONT_HERSHEY_SIMPLEX, 1.9, (20, 20, 20), 5, cv2.LINE_AA)
        with torch.inference_mode():
            (s, p), = pq.text(model(pq.to_batch([img], 'cpu')))
            probs = model.number_probs(pq.to_batch([img], 'cpu')).numpy()[0]
        self.assertEqual(s, '27')
        self.assertEqual(int(np.argmax(probs)), 27)
        self.assertAlmostEqual(float(probs.sum()), 1.0, places=5)


# ---------------------------------------------------------------- one player per place
class OnePlayerPerPlace(unittest.TestCase):
    def test_a_place_is_one_player_shown_plainly(self):
        m = S.Match(seconds=240)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 90.0, gap=25.0))
        data, index, auto, res = people(m, None)
        self.assertEqual(res['person'][first], res['person'][later])
        p = res['people'][res['person'][first]]
        self.assertEqual((p['provisional'], p['how']), (True, 'estimated from its place'))
        self.assertGreaterEqual(p['estimates'], 1)
        self.assertNotIn('?', p['display'])
        shown = [q['display'] for q in res['people'].values() if q['team'] == 'A']
        self.assertEqual(len(shown), len(set(shown)), 'one player per slot label')
        out = persons.corrected_index(index, res, [])
        entry = next(r for r in out['roster'] if first in r['fragments'])
        self.assertEqual(entry['confidence'], 'estimate')

    def test_the_review_asks_about_the_estimated_link_and_the_answers_hold(self):
        m = S.Match(seconds=240)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 90.0, gap=25.0))
        data, index, auto, res = people(m, None)
        cards = review.cards({'auto': auto, 'people': res, 'items': []}, limit=100)
        card = next(c for c in cards if c['later']['fragment'] == later)
        self.assertEqual(card['earlier']['person'], card['later']['person'])
        self.assertEqual(card['earlier']['fragment'], first)
        same = [{'kind': 'merge', 'target': later, 'into': first}]
        res2 = persons.resolve(auto, same)
        self.assertEqual(res2['person'][first], res2['person'][later])
        self.assertIn(link_of(res2, later), ('start', 'sure'))       # your merge makes them one node of the place
        self.assertFalse(any(c['later']['fragment'] == later for c in review.cards({'auto': auto, 'people': res2, 'items': same}, limit=100)))
        apart = [{'kind': 'different', 'target': later, 'other': first}]
        res3 = persons.resolve(auto, apart)
        self.assertNotEqual(res3['person'][first], res3['person'][later])

    def test_different_confirmed_numbers_keep_a_place_two_players(self):
        m = S.Match(seconds=240)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 90.0, gap=25.0))
        data, index, auto, res = people(m, Look(numbers={first: confirmed(3), later: confirmed(5)}))
        self.assertNotEqual(res['person'][first], res['person'][later])

    def test_the_same_confirmed_number_keeps_one_place_over_a_long_gap(self):
        m = S.Match(seconds=400)
        a = m.team('A')
        m.team('B')
        first = pid(m, a['LB'])
        later = pid(m, m.cut(a['LB'], 100.0, gap=150.0))
        data, index, auto, res = people(m, Look(default=1.0, numbers={first: confirmed(3), later: confirmed(3)}))
        scores = {(x, y): s for x, y, s in auto['teams']['A']['scores']}
        self.assertEqual(scores.get((first, later)), persons.NUMBER_LINK)
        self.assertEqual(res['person'][first], res['person'][later])
        self.assertTrue(any(j.get('by') == 'shirt number' for j in res['joins']))
        self.assertEqual(res['people'][res['person'][first]]['number'], 3)

    def test_going_off_and_coming_on_by_the_halfway_line_is_two_players(self):
        m = S.Match(seconds=200.0)
        a = m.team('A')
        m.team('B')
        s = m.scene
        rm = a['RM']
        s.pos[rm][s.k(100.0):s.k(110.0)] = [55.0, 66.0]
        s.hide(rm, 110.0, 1e9)
        new = m.person('A', 54.0, 66.5, 114.0, 120.0)
        s.pos[new][s.k(120.0):] = s.pos[a['RCM']][s.k(120.0):]+np.array([2.0, 15.0])
        data, index, auto, res = people(m, None)
        rm_id, new_id = pid(m, rm), pid(m, new)
        self.assertNotEqual(res['person'][rm_id], res['person'][new_id])
        self.assertEqual(link_of(res, new_id), 'apart')

    def test_the_places_follow_the_team_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(persons.places_of(tmp), persons.OUTFIELD_SLOTS)
            for size, k in ((11, 10), (9, 8), (7, 6), (5, 4), (14, 10)):
                (Path(tmp)/'manifest.json').write_text(json.dumps({'settings': {'maxPerTeam': size}}), encoding='utf-8')
                self.assertEqual(persons.places_of(tmp), k, size)
        m = S.Match(seconds=120)
        m.team('A')
        m.team('B')
        data, index = m.build()
        auto = persons.build_from(index, data, m.galleries(data), {}, places=8)
        self.assertEqual(auto['k'], 8)
        res = persons.resolve(auto, [])
        self.assertEqual(len(res['places']['A']), 8)
        self.assertEqual(sorted(p['slot'] for p in res['places']['A']), list(range(1, 9)))

    def test_fill_free_places_takes_the_free_place_that_fits(self):
        nodes = {'a': {'t0': 0.0, 't1': 50.0, 'seconds': 50.0, 'frags': ['a']},
                 'b': {'t0': 0.0, 't1': 100.0, 'seconds': 100.0, 'frags': ['b']},
                 'c': {'t0': 60.0, 't1': 70.0, 'seconds': 10.0, 'frags': ['c']},
                 'd': {'t0': 80.0, 't1': 120.0, 'seconds': 40.0, 'frags': ['d']}}
        frag = {'a': {'last': [10.0, 10.0]}, 'b': {'last': [80.0, 50.0]}, 'c': {'first': [12.0, 11.0], 'last': [12.0, 11.0]},
                'd': {'first': [13.0, 12.0]}}
        tracks, filled = persons.fill_free_places([['a', 'd'], ['b']], nodes, {}, frag, K=10)
        self.assertEqual(tracks, [['a', 'c', 'd'], ['b']])     # b's place is busy at 60-70 s
        self.assertEqual(filled, {'c'})
        never = persons.fill_free_places([['a', 'd'], ['b']], nodes, {}, frag, K=10, apart=lambda x, y: (x, y) == ('a', 'c'))
        self.assertEqual(never[0], [['a', 'd'], ['b'], ['c']])  # you separated it: a new place while there are fewer than K
        self.assertEqual(persons.fill_free_places([['a', 'd'], ['b']], nodes, {}, frag, K=2,
                                                  apart=lambda x, y: (x, y) == ('a', 'c'))[1], set())


if __name__ == '__main__':
    unittest.main()
