"""The footage switch (footage.py): the page asks how a video was filmed instead of showing model checkboxes, and the
choice decides the models of every run - TV broadcast: the ball model trained on broadcasts (its own file) with the
default (broadcast-trained) player detector; single camera (Veo, phone, tripod): the general ball model and the player
detector trained on amateur footage.

What is checked: each choice turns on its models and decides them (a stale model setting beside a choice is replaced);
settings without a choice keep their own model settings (older runs, the command-line tools); an unknown choice is
refused; the choice travels from the page (server.validate, which segment runs and full matches both use) and the
command line (tools/match_run.py, tools/run_segment.py) into every segment job, the broadcast ball model's file name
included (a file named on the command line still wins); a full match's settings fingerprint
follows the models (the choice itself changes none, so older matches still resume); the page shows the switch in the
source row, sends the choice with the settings, restores it, and a segment run or a full match waits for it."""
import importlib.util
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

import scene  # noqa: F401  (sys.path)
import footage
from fullmatch import manifest as mf, scheduler
from tools import match_run, run_segment

ROOT = Path(__file__).resolve().parent.parent
META = {'name': 'clip.mp4', 'width': 1920, 'height': 1080, 'fps': 25.0, 'frames': 2500, 'duration': 100.0}


def load_server(root):
    """server.py as a private module with stand-ins for pipeline and download_model (no torch, no model), its ROOT a
    scratch folder; the real modules, if loaded, are put back."""
    pipeline = types.ModuleType('pipeline')
    pipeline.ROOT, pipeline.RESOURCES = Path(root), types.SimpleNamespace(load=lambda *a: None)
    pipeline.metadata, pipeline.run = (lambda path: dict(META)), (lambda *a, **k: None)
    pipeline.gpu_info = lambda: {'name': 'test', 'torch': '-', 'cuda': '-', 'memoryGB': 0}
    pipeline.missing_models = lambda config: []   # every model installed (server.refuse_missing_models)
    download = types.ModuleType('download_model')
    download.get_model = lambda: None
    saved = {k: sys.modules.get(k) for k in ('pipeline', 'download_model')}
    sys.modules.update(pipeline=pipeline, download_model=download)
    try:
        spec = importlib.util.spec_from_file_location('footage_test_server', ROOT/'server.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    return module


class MissingModels(unittest.TestCase):
    """A footage choice whose model file is not on this computer is refused: the run used to carry on quietly with the
    default detector or the older ball path (audit REL-06)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = load_server(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_missing_model_refuses_the_run(self):
        self.server.missing_models = lambda config: ['the player model (models/players.pt)'] if config.get('playerModel') else []
        with self.assertRaises(ValueError) as caught:
            self.server.validate({'footage': 'singleCamera'}, META)
        self.assertTrue(str(caught.exception).startswith('The player model (models/players.pt) is not installed'), caught.exception)
        self.assertEqual(self.server.validate({'footage': 'broadcast'}, META)['footage'], 'broadcast')   # its models are here


class Choices(unittest.TestCase):
    def test_each_choice_turns_on_its_models(self):
        self.assertEqual(footage.apply({'footage': 'broadcast'}), {'footage': 'broadcast', 'ballModel': footage.BROADCAST_BALL_MODEL})
        self.assertEqual(footage.apply({'footage': 'singleCamera'}), {'footage': 'singleCamera', 'ballModel': True, 'playerModel': True})

    def test_broadcast_names_its_own_ball_model_file(self):
        # the general model (models/ballnet.pt, ballModel true) stays the single camera's; the broadcast one is another file
        self.assertEqual(footage.BROADCAST_BALL_MODEL, 'models/ballnet_broadcast.pt')

    def test_the_choice_decides_the_models(self):
        out = footage.apply({'footage': 'broadcast', 'playerModel': True, 'ballModel': True, 'imageSize': 1536})
        self.assertEqual(out, {'footage': 'broadcast', 'ballModel': footage.BROADCAST_BALL_MODEL, 'imageSize': 1536})
        out = footage.apply({'footage': 'singleCamera', 'ballModel': footage.BROADCAST_BALL_MODEL})
        self.assertEqual(out['ballModel'], True)

    def test_without_a_choice_the_settings_stay_as_they_are(self):
        self.assertEqual(footage.apply({'ballModel': True}), {'ballModel': True})
        self.assertEqual(footage.apply({'footage': None, 'playerModel': True}), {'playerModel': True})
        self.assertEqual(footage.apply({'footage': ''}), {})

    def test_an_unknown_choice_is_refused(self):
        for bad in ('amateur', 'Broadcast', ['broadcast'], 3):
            with self.assertRaises(ValueError):
                footage.apply({'footage': bad})

    def test_the_settings_given_are_not_changed(self):
        given = {'footage': 'singleCamera', 'ballModel': False}
        footage.apply(given)
        self.assertEqual(given, {'footage': 'singleCamera', 'ballModel': False})


class FromThePage(unittest.TestCase):
    """server.validate: the page's settings of a segment run, and of a full match (fullmatch/routes.clean_settings)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = load_server(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def validate(self, payload):
        return self.server.validate(payload, META)

    def test_single_camera(self):
        s = self.validate({'footage': 'singleCamera'})
        self.assertEqual((s['footage'], s.get('ballModel'), s.get('playerModel')), ('singleCamera', True, True))

    def test_broadcast(self):
        s = self.validate({'footage': 'broadcast', 'playerModel': True, 'ballModel': False})
        self.assertEqual((s['footage'], s.get('ballModel')), ('broadcast', footage.BROADCAST_BALL_MODEL))
        self.assertNotIn('playerModel', s)

    def test_payloads_without_a_choice_are_unchanged(self):
        self.assertNotIn('footage', self.validate({}))
        self.assertFalse({'footage', 'ballModel', 'playerModel'} & set(self.validate({'footage': None})))
        s = self.validate({'ballModel': True})
        self.assertEqual((s.get('ballModel'), 'playerModel' in s, 'footage' in s), (True, False, False))

    def test_an_unknown_choice_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'Footage must be'):
            self.validate({'footage': 'amateur'})

    def test_saved_settings_read_back_the_same(self):
        once = self.validate({'footage': 'singleCamera'})
        self.assertEqual(self.validate(dict(once)), once)

    def test_full_match_segments_get_the_models(self):
        single = scheduler.segment_config(self.validate({'footage': 'singleCamera'}))
        self.assertEqual((single.get('ballModel'), single.get('playerModel')), (True, True))
        broadcast = scheduler.segment_config(self.validate({'footage': 'broadcast'}))
        self.assertEqual((broadcast.get('ballModel'), 'playerModel' in broadcast), (footage.BROADCAST_BALL_MODEL, False))

    def test_the_fingerprint_follows_the_models_not_the_choice(self):
        chosen = self.validate({'footage': 'singleCamera'})
        ticked = self.validate({'ballModel': True, 'playerModel': True})
        self.assertNotIn('footage', mf.RESULT_SETTINGS)
        self.assertEqual(mf.settings_fingerprint(chosen), mf.settings_fingerprint(ticked))
        self.assertNotEqual(mf.settings_fingerprint(chosen), mf.settings_fingerprint(self.validate({'footage': 'broadcast'})))


class FromTheCommandLine(unittest.TestCase):
    def test_match_run_settings(self):
        s = match_run.processing_settings({'footage': 'singleCamera', 'imageSize': 1280})
        self.assertEqual((s['footage'], s.get('ballModel'), s.get('playerModel')), ('singleCamera', True, True))
        self.assertNotIn('footage', match_run.processing_settings({'ballModel': True}))

    def test_run_segment_config(self):
        single = run_segment.build_config({'footage': 'singleCamera'}, 0, 10)
        self.assertEqual((single.get('ballModel'), single.get('playerModel')), (True, True))
        broadcast = run_segment.build_config({'footage': 'broadcast', 'playerModel': True}, 0, 10)
        self.assertEqual((broadcast.get('ballModel'), 'playerModel' in broadcast), (footage.BROADCAST_BALL_MODEL, False))
        # a full match's segment job carries the file name without the choice (scheduler.segment_config): kept as it is
        job = run_segment.build_config(scheduler.segment_config({'ballModel': footage.BROADCAST_BALL_MODEL}), 0, 10)
        self.assertEqual(job['ballModel'], footage.BROADCAST_BALL_MODEL)
        named = run_segment.build_config({'footage': 'broadcast'}, 0, 10, player_model='models/other.pt')
        self.assertEqual(named['playerModel'], 'models/other.pt')     # a file named on the command line still wins
        named = run_segment.build_config({'footage': 'broadcast'}, 0, 10, ball_model='models/other.pt')
        self.assertEqual(named['ballModel'], 'models/other.pt')
        self.assertIs(run_segment.build_config({'ballModel': True}, 0, 10)['ballModel'], True)
        self.assertFalse({'ballModel', 'playerModel'} & set(run_segment.build_config({}, 0, 10)))


class ThePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (ROOT/'index.html').read_text(encoding='utf-8')
        cls.match = (ROOT/'match.js').read_text(encoding='utf-8')

    def test_the_switch_replaces_the_model_checkboxes(self):
        row = self.page[self.page.index('id="sourceRow"'):self.page.index('id="trim"')]
        self.assertIn('id="footage"', row)
        self.assertEqual(re.findall(r'data-footage="(\w+)"', row), list(footage.FOOTAGE))
        self.assertNotIn('id="ballModel"', self.page)
        self.assertNotIn('id="playerModel"', self.page)

    def test_the_choice_is_sent_restored_and_waited_for(self):
        settings = re.search(r'function settings\(\)\{return \{(.*?)\};\}', self.page).group(1)
        self.assertIn('footage,', settings)
        self.assertNotRegex(settings, r'ballModel|playerModel')
        self.assertIn("footage=s.footage||(s.playerModel?'singleCamera':null);", self.page)
        self.assertIn("$('run').onclick=async()=>{try{if(needFootage())return;", self.page)
        self.assertRegex(self.match, r'function canStart\(\) \{[^}]*footageChosen\(\);\s*\}')
        self.assertIn('repaint: () => paint()', self.match)


if __name__ == '__main__':
    unittest.main()
