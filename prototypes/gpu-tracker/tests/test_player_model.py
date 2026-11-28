"""The opt-in setting playerModel (the person/ball detector fine-tuned on amateur footage, models/players.pt): which
file a run uses, and that the setting travels from the page and the command line into every segment job, while runs
without it keep the default detector (tools/players_data.py, tools/players_train.py)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import scene  # noqa: F401  (sys.path)
import pipeline
from fullmatch import manifest as mf, scheduler
from tools import players_eval, run_segment


class WhichDetector(unittest.TestCase):
    def test_off_means_the_default_detector(self):
        self.assertIsNone(pipeline.player_model_path({}))
        self.assertIsNone(pipeline.player_model_path({'playerModel': False}))

    def test_on_uses_models_players_pt_when_it_exists(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'players.pt'
            with mock.patch.object(pipeline, 'PLAYER_MODEL', path):
                self.assertIsNone(pipeline.player_model_path({'playerModel': True}))   # missing: the default detector
                path.write_bytes(b'x')
                self.assertEqual(pipeline.player_model_path({'playerModel': True}), path)

    def test_a_path_names_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'other.pt')
            Path(path).write_bytes(b'x')
            self.assertEqual(pipeline.player_model_path({'playerModel': path}), Path(path))


class MissingModels(unittest.TestCase):
    """pipeline.missing_models: the model files the settings turn on that are not on this computer (the server refuses
    such a run, audit REL-06)."""

    def test_it_names_what_is_not_installed(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'players.pt'
            with mock.patch.object(pipeline, 'PLAYER_MODEL', path):
                self.assertEqual(pipeline.missing_models({'playerModel': True}), [f'the player model ({path})'])
                path.write_bytes(b'x')
                self.assertEqual(pipeline.missing_models({'playerModel': True}), [])
        self.assertEqual(pipeline.missing_models({'ballModel': 'models/no_such_model.pt'}),
                         ['the ball model (models/no_such_model.pt)'])
        self.assertEqual(pipeline.missing_models({}), [])
        self.assertEqual(pipeline.missing_models({'playerModel': False, 'ballModel': False}), [])


class TheSettingTravels(unittest.TestCase):
    def test_the_command_line_and_the_segment_jobs_carry_it(self):
        config = run_segment.build_config({}, 0, 10, player_model='models/players.pt')
        self.assertEqual(config['playerModel'], 'models/players.pt')
        self.assertNotIn('playerModel', run_segment.build_config({}, 0, 10))
        self.assertIn('playerModel', mf.RESULT_SETTINGS)
        self.assertTrue(scheduler.segment_config({'playerModel': True})['playerModel'])
        self.assertNotIn('playerModel', scheduler.segment_config({}))


class TruthMatching(unittest.TestCase):
    def test_a_box_finds_the_person_whose_feet_are_under_it(self):
        box = (100.0, 100.0, 130.0, 180.0)                 # 30 x 80 px
        self.assertIsNotNone(players_eval.covers(box, 115, 178))
        self.assertIsNotNone(players_eval.covers(box, 115, 190))   # a little below the box: the feet point
        self.assertIsNone(players_eval.covers(box, 115, 120))      # the head is not the feet
        self.assertIsNone(players_eval.covers(box, 170, 178))      # beside the box

    def test_one_box_per_mark_nearest_first(self):
        marks = [{'x': 115, 'y': 180}, {'x': 125, 'y': 180}]
        boxes = [(100.0, 100.0, 130.0, 180.0)]
        self.assertEqual(len(players_eval.match(marks, boxes)), 1)


if __name__ == '__main__':
    unittest.main()
