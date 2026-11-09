"""The match-kit routes (fullmatch/routes.py): find, show in the plan, choose, swap, and start a match with them.
The kit pass itself (fullmatch.kits.learn) is replaced by a fixed answer: no detector runs."""
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline  # noqa: E402
from fullmatch import kits, manifest as mf  # noqa: E402
from soccer.teams import TeamModel  # noqa: E402
from test_fullmatch_server import BODY, Scratch  # noqa: E402


def hist(spec):
    v = np.zeros(24)
    for k, w in spec.items():
        v[k] = w
    return v/v.sum()


MODEL = TeamModel(hist({16: .6, 17: .4}), hist({3: .7, 2: .3}), hist({8: .7, 9: .3}), .3, 900, locked=True).to_json()
FOUND = {'version': kits.VERSION, 'model': MODEL, 'refused': None, 'step': 10.0,
         'samples': {'frames': 11, 'sampledFrames': 11, 'players': 900, 'referees': 40, 'goalkeepers': 2},
         'agreement': {'fits': 5, 'agree': 5, 'needed': 4}, 'separation': .7,
         'votes': {'A': .55, 'B': .3, 'none': .15}, 'swatches': {'A': '#2040a0', 'B': '#e0e0e0', 'referee': '#d0c020'}}
REFUSED = {'version': kits.VERSION, 'model': None, 'refused': 'the shirts did not split into two kits', 'step': 10.0,
           'samples': {'frames': 11, 'sampledFrames': 11, 'players': 400, 'referees': 0, 'goalkeepers': 0}}


class _Appearance:
    @staticmethod
    def embed(frame, boxes):
        return [np.zeros(8) for _ in boxes]


class _Loaded:
    detector = None
    appearance = _Appearance()


class MatchKitsRoutes(unittest.TestCase):
    def setUp(self):
        self.s = Scratch()
        self.addCleanup(self.s.close)
        self.answer = FOUND
        self.calls = []

        def learn(video, periods, detector, detail=1280, step=kits.SAMPLE_S, progress=None, cancelled=None, embedder=None):
            self.calls.append({'periods': periods, 'detail': detail, 'embedder': embedder})
            if progress:
                progress(.5, 'Reading shirts')
            return json.loads(json.dumps(self.answer))
        for p in (mock.patch.object(kits, 'learn', learn), mock.patch.object(pipeline.RESOURCES, 'load', lambda path, progress=None: _Loaded()),
                  mock.patch('download_model.get_model', lambda: Path('model.pt'))):
            p.start()
            self.addCleanup(p.stop)

    def find(self, body):
        r = self.s.post('/api/match/kits/find', body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        deadline = time.time()+20
        while time.time() < deadline:
            k = self.s.get('/api/match/kits').get_json()
            if k['state'] != 'finding':
                return k
            time.sleep(.05)
        raise AssertionError('the kits were not found')

    def test_found_kits_are_offered_in_the_plan_and_used_by_the_match(self):
        body = dict(BODY, start=5, end=115, halftime=[55, 65])
        self.assertEqual(self.s.post('/api/match/plan', body).get_json()['kits'], {'state': 'none'})
        k = self.find(body)
        self.assertEqual((k['state'], k['use'], k['swapped']), ('ready', True, False))
        self.assertEqual(self.calls[0]['periods'], [{'start': 5.0, 'end': 55.0}, {'start': 65.0, 'end': 115.0}])
        self.assertEqual(self.calls[0]['detail'], 1280)
        self.assertIsNotNone(self.calls[0]['embedder'], 'the kit pass learns the teams by appearance too')
        self.assertTrue((self.s.folder/'kits.json').exists(), 'stored beside the video settings')
        plan = self.s.post('/api/match/plan', body).get_json()['kits']
        self.assertTrue(plan['matchesPlan'])
        self.assertEqual(plan['swatches']['A'], '#2040a0')
        r = self.s.post('/api/match/start', body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        m = mf.Manifest.load(self.s.folder/'matches'/r.get_json()['matchId']/'manifest.json')
        self.assertTrue(TeamModel.from_json(m.data['kits']['model']).locked)
        self.assertEqual(kits.seed(None, m.data['kits'])['teams'], m.data['kits']['model'], 'each segment job starts with them')
        self.s.wait_state({'complete'})

    def test_swap_and_opt_out(self):
        body = dict(BODY, start=5, end=115)
        self.find(body)
        k = self.s.post('/api/match/kits/choice', {'swap': True}).get_json()
        self.assertTrue(k['swapped'])
        self.assertEqual((k['swatches']['A'], k['swatches']['B']), ('#e0e0e0', '#2040a0'))
        stored = json.loads((self.s.folder/'kits.json').read_text(encoding='utf-8'))
        swapped = TeamModel.from_json(stored['result']['model'])
        self.assertLess(float(np.abs(swapped.a-np.asarray(MODEL['b'])).max()), 1e-6)
        k = self.s.post('/api/match/kits/choice', {'use': False}).get_json()
        self.assertFalse(k['use'])
        r = self.s.post('/api/match/start', body)
        m = mf.Manifest.load(self.s.folder/'matches'/r.get_json()['matchId']/'manifest.json')
        self.assertIsNone(m.data['kits'], 'opted out: every segment learns its own, as before')
        self.s.wait_state({'complete'})

    def test_kits_found_for_another_range_are_not_used(self):
        self.find(dict(BODY, start=5, end=115))
        body = dict(BODY, start=5, end=100)
        plan = self.s.post('/api/match/plan', body).get_json()['kits']
        self.assertFalse(plan['matchesPlan'])
        r = self.s.post('/api/match/start', body)
        m = mf.Manifest.load(self.s.folder/'matches'/r.get_json()['matchId']/'manifest.json')
        self.assertIsNone(m.data['kits'])
        self.s.wait_state({'complete'})

    def test_refused_kits_say_why_and_cannot_be_chosen(self):
        self.answer = REFUSED
        k = self.find(dict(BODY, start=5, end=115))
        self.assertEqual((k['state'], k['use']), ('refused', False))
        self.assertIn('two kits', k['refusal'])
        self.assertEqual(self.s.post('/api/match/kits/choice', {'use': True}).status_code, 400)

    def test_a_segment_run_waits_while_the_kits_are_found(self):
        started = []

        def slow(video, periods, detector, detail=1280, step=kits.SAMPLE_S, progress=None, cancelled=None, embedder=None):
            started.append(1)
            time.sleep(1.0)
            return json.loads(json.dumps(FOUND))
        with mock.patch.object(kits, 'learn', slow):
            self.assertEqual(self.s.post('/api/match/kits/find', dict(BODY, start=5, end=115)).status_code, 200)
            deadline = time.time()+5
            while not started and time.time() < deadline:
                time.sleep(.02)
            refused = self.s.post('/api/run', {'start': 0, 'seconds': 10})
            self.assertEqual(refused.status_code, 400)
            deadline = time.time()+10
            while self.s.get('/api/match/kits').get_json()['state'] == 'finding' and time.time() < deadline:
                time.sleep(.05)


if __name__ == '__main__':
    unittest.main()
