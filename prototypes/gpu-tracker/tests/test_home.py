"""The home page (home.py; home.js and index.html's #home): the matches, what was analysed, the thumbnail, the setup
asked before a full-match analysis, and the page's start. Synthetic folders and a small generated video; no server.

Run:  python -m unittest test_home          (from this directory)
"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = Path(HERE).parent
sys.path.insert(0, str(ROOT))
import home  # noqa: E402


def write_video(path, frames=60, size=(160, 90)):
    import cv2
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), 25.0, size)
    for k in range(frames):
        img = np.full((size[1], size[0], 3), (40, 120+k % 100, 60), np.uint8)
        cv2.putText(img, str(k), (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2)
        out.write(img)
    out.release()
    return path


def match(folder, mid, state, done, total, assembled):
    m = Path(folder)/'matches'/mid
    (m/'assembly').mkdir(parents=True)
    segs = [{'index': k, 'state': 'done' if k < done else 'pending'} for k in range(total)]
    doc = {'matchId': mid, 'state': state, 'created': mid, 'updated': mid, 'segments': segs,
           'assembly': {'state': 'complete'} if assembled else None, 'video': {'duration': 600.0}}
    (m/'manifest.json').write_text(json.dumps(doc), encoding='utf-8')
    if assembled:
        (m/'assembly'/'match.json').write_text('{}', encoding='utf-8')


class Analysis(unittest.TestCase):
    def test_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)/'abcdef0123456789'
            self.assertEqual(home.analysis(run)['state'], 'none')
            seg = run/'20261018-143758-8b0bab'
            seg.mkdir(parents=True)
            (seg/'result.json').write_text('{}', encoding='utf-8')
            (run/'20261009-173122-pitch').mkdir()          # not a run with a result
            a = home.analysis(run)
            self.assertEqual((a['state'], a['segments']), ('segments', 1))
            match(run, '20261101-000000-aaaaaa', 'paused', 3, 10, False)
            a = home.analysis(run)
            self.assertEqual((a['state'], a['progress'], a['full']['id']), ('stopped', .3, '20261101-000000-aaaaaa'))
            match(run, '20261102-000000-bbbbbb', 'complete', 10, 10, True)
            a = home.analysis(run)
            self.assertEqual((a['state'], a['full']['id'], a['progress']), ('full', '20261102-000000-bbbbbb', None))
            match(run, '20261103-000000-cccccc', 'running', 4, 8, False)
            a = home.analysis(run)
            self.assertEqual((a['state'], a['full']['id'], a['progress']), ('running', '20261103-000000-cccccc', .5))

    def test_key_of_an_upload(self):
        self.assertEqual(home.key_of('5333c76af787e77b.mp4'), '5333c76af787e77b')
        for name in ('index.json', 'video.mp4', '5333c76af787e77.mp4', ''):
            self.assertIsNone(home.key_of(name))


class Listing(unittest.TestCase):
    def test_one_match_per_upload_with_its_thumbnail_and_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            uploads, runs = Path(tmp)/'uploads', Path(tmp)/'runs'
            uploads.mkdir()
            write_video(uploads/'0123456789abcdef.avi', frames=50)
            write_video(uploads/'fedcba9876543210.avi', frames=25)
            match(runs/'0123456789abcdef', '20261102-000000-bbbbbb', 'complete', 3, 3, True)
            uploaded = [{'file': '0123456789abcdef.avi', 'name': 'Final.avi', 'sizeMB': 1.0},
                        {'file': 'fedcba9876543210.avi', 'name': 'Friendly.avi', 'sizeMB': .5},
                        {'file': 'not-a-key.avi', 'name': 'x', 'sizeMB': .1}]
            out = home.listing(uploads, runs, uploaded)
            self.assertEqual([m['name'] for m in out], ['Final.avi', 'Friendly.avi'])
            self.assertEqual(out[0]['analysis']['state'], 'full')
            self.assertEqual(out[1]['analysis']['state'], 'none')
            self.assertAlmostEqual(out[0]['video']['duration'], 2.0, places=1)
            self.assertEqual(out[0]['thumb'], '/api/home/thumb?file=0123456789abcdef.avi')
            self.assertTrue((runs/'0123456789abcdef'/'home'/'meta.json').is_file())   # read once, kept
            jpeg = home.thumb(uploads/'0123456789abcdef.avi', runs/'0123456789abcdef'/'home')
            self.assertEqual(jpeg[:2], b'\xff\xd8')
            self.assertEqual(home.thumb(uploads/'0123456789abcdef.avi', runs/'0123456789abcdef'/'home'), jpeg)   # chosen once
            self.assertIsNone(home.thumb(uploads/'missing.avi', Path(tmp)/'nowhere'))


class Setup(unittest.TestCase):
    def test_both_teams_get_the_coaching_setup_and_the_footage_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)/'0123456789abcdef'
            run.mkdir()
            (run/'settings.json').write_text(json.dumps({'imageSize': 960}), encoding='utf-8')

            def validate(payload, meta):
                self.assertEqual(meta, {'duration': 10.0})
                if payload.get('footage') not in ('broadcast', 'singleCamera'):
                    raise ValueError('bad footage')
                return dict(payload, checked=True)
            body = {'ageGroup': 'U12', 'playingLevel': 3, 'format': {'players': 9, 'goalkeeper': True},
                    'style': 'possession', 'federation': 'auto', 'footage': 'singleCamera'}
            out = home.save_setup(run, body, validate, {'duration': 10.0})
            self.assertEqual((out['ageGroup'], out['playingLevel'], out['style'], out['footage']), ('U12', 3, 'possession', 'singleCamera'))
            self.assertEqual(out['format']['players'], 9)
            from soccer.coaching import store
            teams = store.read_settings(run)['teams']
            self.assertEqual((teams['A']['ageGroup'], teams['B']['ageGroup']), ('U12', 'U12'))
            saved = json.loads((run/'settings.json').read_text(encoding='utf-8'))
            self.assertEqual((saved['footage'], saved['imageSize'], saved['checked']), ('singleCamera', 960, True))
            self.assertEqual(saved['maxPerTeam'], 9)                     # 9 a side: the analysis keeps 8 outfield places
            self.assertEqual(home.read_setup(run)['ageGroup'], 'U12')
            with self.assertRaises(ValueError):
                home.save_setup(run, {'playingLevel': 12}, validate, {'duration': 10.0})


class ThePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (ROOT/'index.html').read_text(encoding='utf-8')
        cls.js = (ROOT/'home.js').read_text(encoding='utf-8')

    def test_the_page_opens_on_the_home_unless_the_address_names_the_studio(self):
        self.assertIn("(async()=>{if(window.Home&&Home.wanted()){Home.start();return;}", self.page)
        self.assertIn("startFullMatch();if(window.Home)Home.applyIntent();})();", self.page)
        self.assertIn('<script src="/home.js"></script> <script src="/match.js"></script>', self.page)
        self.assertIn("return !String(location.hash || '').startsWith('#studio');", self.js)
        self.assertIn('if (document.documentElement.dataset.demo) return false;', self.js)

    def test_the_markup_and_the_buttons(self):
        for el in ('id="home"', 'id="hmCards"', 'id="hmSetup"', 'id="hmFootage"', 'id="hmAge"', 'id="hmLevel"',
                   'id="hmFormat"', 'id="hmStyle"', 'id="hmContinue"', 'id="homeBtn"', 'id="i-matches"'):
            self.assertIn(el, self.page)
        for label in ("'See analysis'", "'Analyze full match'", "'Analyze in segments'", "'Continue analysis'", "'See progress'"):
            self.assertIn(label, self.js)
        setup = self.page[self.page.index('id="hmFootage"'):self.page.index('id="hmAge"')]
        self.assertEqual(re.findall(r'data-footage="(\w+)"', setup), ['broadcast', 'singleCamera'])

    def test_ascii_and_crlf(self):
        for name in ('home.js', 'home.py'):
            data = (ROOT/name).read_bytes()
            self.assertEqual([c for c in data.decode('utf-8') if ord(c) > 127], [], name)
            self.assertEqual(data.count(b'\n'), data.count(b'\r\n'), f'{name} keeps CRLF')
        css = self.page[self.page.index('/* ---------- Home: the matches'):self.page.index('</' + 'style></head>')]
        self.assertEqual([c for c in css if ord(c) > 127], [])


if __name__ == '__main__':
    unittest.main()
