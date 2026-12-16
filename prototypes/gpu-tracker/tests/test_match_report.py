"""The coach's PDF match report (soccer/matchreport): the rules that do not need a match video, checked on small made-up
inputs. The full report was checked by eye on the BAR-RMA and amateur runs; these tests guard the rules that decision
rested on.

What is checked:
- match minutes: 17' in the first half, 59' in the second (from 45'), 45+1' and 90+2' in added time, the coach's match
  clock moving the kick-off, a half the recording joined in progress shown as video time;
- the page rule: four pages only when attack and defence have two findings each and transitions or set pieces have
  something to say, else three (never more);
- how well a finding is supported: a counted pattern 3, a whole-match figure or three examples 2, two examples 1, one 0;
- the report's own exercises (exercises.json): each one names its area and scoring rule in one short first sentence,
  has three coaching points, and is offered only within one level of the team's;
- the writing helpers: lists, 'another defender' for the second player of a list, the note of what page 1 leaves out,
  the summary with no priority, the empty list's line on page 1;
- picture captions: one line, the focus first, green for strengths and amber for improvements;
- the training block gives up its third card before a finding is dropped, never below two;
- the cache: the analysis stamp (the code, team, profile, score and every analysis file, the report's own folder left
  out), the coach's score (whole numbers 0 to 99, or none), the stored report and its stamp, the download's file name;
- a report with nothing in it is refused (NotEnough) rather than made.

Run:  python -m unittest test_match_report          (from this directory)
"""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from soccer.matchreport import build as mb          # noqa: E402
from soccer.matchreport import figures as fg        # noqa: E402
from soccer.matchreport import layout as lo         # noqa: E402
from soccer.matchreport import plan as pl           # noqa: E402
from soccer.matchreport import words as wd          # noqa: E402

HALVES = [{'name': 'first half', 't0': 0.0, 't1': 2651.0}, {'name': 'second half', 't0': 3373.0, 't1': 5985.0}]


def ctx_of(**more):
    base = {'name': {'A': 'Team A', 'B': 'Team B'}, 'team': 'A', 'opp': 'B', 'possession': None, 'tally': None,
            'shape': {}, 'band': 'development'}
    base.update(more)
    return types.SimpleNamespace(**base)


def texts(ops):
    return ' '.join(op['text'] for op in ops if op.get('op') == 'text')


class MinutesTest(unittest.TestCase):
    def test_first_and_second_half(self):
        h = fg.clock_halves(HALVES)
        self.assertEqual(fg.minute_text(1002.0, h), "17'")         # 16:42 is the 17th minute
        self.assertEqual(fg.minute_text(4165.43, h), "59'")
        self.assertEqual(fg.minute_text(0.0, h), "1'")

    def test_added_time(self):
        h = fg.clock_halves(HALVES)
        self.assertEqual(fg.minute_text(2700.0, h), "45+1'")
        self.assertEqual(fg.minute_text(3373.0+46*60, h), "90+2'")

    def test_coach_clock_moves_the_kick_off(self):
        h = fg.clock_halves(HALVES, {'t': 100.0, 'minute': 10})
        self.assertEqual(fg.minute_text(100.0, h), "10'")

    def test_joined_in_progress_shows_video_time(self):
        h = fg.clock_halves(HALVES, None, {'joinedInProgress': [0]})
        self.assertEqual(fg.minute_text(1002.0, h), '16:42 (video)')
        self.assertEqual(fg.minute_text(4165.43, h), "59'")


class PagesTest(unittest.TestCase):
    def test_four_pages_need_two_findings_each_and_a_third_topic(self):
        four = pl.pages({'attack': [1, 2], 'defence': [1, 2], 'transition': [1]}, None)
        self.assertEqual(len(four), 4)
        self.assertEqual(four[-1], ['transition', 'setpieces', 'training'])
        self.assertEqual(len(pl.pages({'attack': [1, 2], 'defence': [1, 2], 'transition': []}, {'corners': 3})), 4)

    def test_three_pages_when_findings_are_fewer(self):
        for chosen in ({'attack': [1], 'defence': [1, 2], 'transition': [1]},
                       {'attack': [1, 2], 'defence': [1], 'transition': [1]},
                       {'attack': [1, 2], 'defence': [1, 2], 'transition': []},
                       {'attack': [], 'defence': [], 'transition': []}):
            p = pl.pages(chosen, None)
            self.assertEqual(len(p), 3, chosen)
            self.assertIn('training', p[-1])


class SupportTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(pl.support({'topic': 'runs', 'pattern': {'count': 8}}), 3)
        self.assertEqual(pl.support({'topic': 'runs', 'seen': [60, 600, 1200]}), 2)
        self.assertEqual(pl.support({'topic': 'runs', 'seen': [60, 600]}), 1)
        self.assertEqual(pl.support({'topic': 'runs', 'seen': [60]}), 0)
        self.assertEqual(pl.support({'topic': 'runs'}), 0)
        self.assertEqual(pl.support({'topic': 'chances'}), 2)                  # a whole-match figure
        self.assertEqual(pl.support({'topic': 'goal'}), 0)                     # one goal is one example
        self.assertEqual(pl.support({'topic': 'counter', 'seen': [1], 'goalsLikeThis': [2, 3]}), 2)


class ExercisesTest(unittest.TestCase):
    def setUp(self):
        here = Path(pl.__file__).with_name('exercises.json')
        self.lib = json.loads(here.read_text(encoding='utf-8'))

    def test_each_exercise_is_complete(self):
        self.assertTrue(self.lib['drills'])
        for d in self.lib['drills']:
            self.assertTrue(d['drill_id'].startswith('mr_'), d['drill_id'])
            self.assertTrue(d.get('topics'), d['drill_id'])
            self.assertTrue(d.get('development_level'), d['drill_id'])
            self.assertEqual(len(d.get('coaching_points') or []), 3, d['drill_id'])
            self.assertGreater((d.get('duration') or {}).get('minutes') or 0, 0, d['drill_id'])
            first = wd.first_sentence(d['field_setup']['notes'])
            self.assertTrue(first, d['drill_id'])                      # 4 to 24 words: the area and the scoring rule

    def test_level_window(self):
        ex = pl.exercise_for('runs', {'level': 7})
        self.assertEqual(ex['id'], 'mr_end_zone_runner')
        self.assertEqual(len(ex['coachingPoints']), 3)
        self.assertIsNone(pl.exercise_for('runs', {'level': 3}))          # levels 5-7: two away
        self.assertIsNone(pl.exercise_for('runs', {'level': 7}, avoid={'mr_end_zone_runner'}))
        self.assertIsNone(pl.exercise_for('no such topic', {'level': 5}))


class WordsTest(unittest.TestCase):
    def test_join_list(self):
        self.assertEqual(wd.join_list([]), '')
        self.assertEqual(wd.join_list(['possession']), 'possession')
        self.assertEqual(wd.join_list(['a', 'b']), 'a and b')
        self.assertEqual(wd.join_list(['a', 'b', 'c']), 'a, b and c')

    def test_second_player_of_a_list_is_another(self):
        out = wd.tidy_all(["The right centre-back, a defender and Player 4 closed the gap."], ctx_of())
        self.assertIn('the right centre-back, another defender'.lower(), out[0].lower())
        out = wd.tidy_all(["The left winger, a forward and Player 9 ran."], ctx_of())
        self.assertIn('another forward', out[0])

    def test_missing_note(self):
        note = wd.missing_note(ctx_of())
        for part in ('possession', 'the shot, xG and corner counts', "the team's shape"):
            self.assertIn(part, note)
        self.assertTrue(note.startswith('Not shown'))
        unclear = ctx_of(possession={'A': 50, 'B': 50}, tally={'A': {}, 'B': {}},
                         shape={'A': {'phases': {'attack': {'formation': '4-4-2', 'drawable': False}}}})
        self.assertIn('too unclear', wd.missing_note(unclear))
        clear = ctx_of(possession={'A': 50, 'B': 50}, tally={'A': {}, 'B': {}},
                       shape={'A': {'phases': {'attack': {'formation': '4-4-2', 'drawable': True}}}})
        self.assertEqual(wd.missing_note(clear), '')

    def test_summary_without_a_priority_says_so(self):
        s = wd.summary(ctx_of(), [], [])
        self.assertIn('No weakness came up clearly enough', s)


class CaptionAndLayoutTest(unittest.TestCase):
    def test_caption_is_one_line_focus_first(self):
        drawn = {'focus', 'opponent', 'relation', 'suggestedMove', 'suggestedZone', 'support', 'run', 'pass', 'ballPath',
                 'space', 'defLine'}
        for tone, colour in (('improve', 'amber'), ('strength', 'green')):
            cap = lo.caption("90+3'", '94:42', drawn, tone, ['Player 3'])
            self.assertEqual(len(lo.lines(cap, lo.CAPTION, lo.IMG_W)), 1, cap)
            self.assertTrue(cap.startswith("90+3'"), cap)
            self.assertIn(f'{colour} ring: Player 3', cap)
        self.assertEqual(lo.caption("5'", '04:06', set(), 'strength', [], vector='shots'), 'Every shot the team took in the match')

    def test_training_gives_up_its_third_card_only(self):
        t = lo.Training([{'title': f'Card {k}'} for k in range(3)])
        self.assertEqual(t.keep, 3)
        self.assertTrue(t.fewer())
        self.assertEqual(t.keep, 2)
        self.assertFalse(t.fewer())
        self.assertEqual(len(t.cards), 2)

    def test_empty_priorities_get_a_line(self):
        head = {'title': 'Team A v Team B', 'for': 'Coaching report for Team A', 'meta': 'U14', 'note': 'Score not confirmed.'}
        full = lo.Overview(head, [], 'A summary.', [('Pressing', 'Five times.')], [('Keep the ball', 'Seen twice.')])
        empty = lo.Overview(head, [], 'A summary.', [('Pressing', 'Five times.')], [])
        self.assertIn('Nothing came up often or clearly enough', texts(empty.draw(0)))
        self.assertNotIn('Nothing came up', texts(full.draw(0)))
        self.assertGreater(empty.height(), 0)


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='match-report-test-'))
        self.run = self.tmp/'20261123-024638-ca3fa4'
        (self.run/'assembly'/'coaching').mkdir(parents=True)
        (self.run/'calibration').mkdir()
        (self.run/'assembly'/'match.json').write_text('{"a": 1}', encoding='utf-8')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stamp(self):
        one = mb.analysis_stamp(self.run, 'A', {'level': 3}, None)
        self.assertEqual(one, mb.analysis_stamp(self.run, 'A', {'level': 3}, None))
        self.assertNotEqual(one, mb.analysis_stamp(self.run, 'B', {'level': 3}, None))
        self.assertNotEqual(one, mb.analysis_stamp(self.run, 'A', {'level': 4}, None))
        self.assertNotEqual(one, mb.analysis_stamp(self.run, 'A', {'level': 3}, {'A': 2, 'B': 1}))
        own = mb.cache_dir(self.run)
        own.mkdir(parents=True)
        (own/'report-A-x.json').write_text('{}', encoding='utf-8')            # the report's own files do not count
        self.assertEqual(one, mb.analysis_stamp(self.run, 'A', {'level': 3}, None))
        (self.run/'calibration'/'keyframes.json').write_text('[]', encoding='utf-8')   # a coach correction does
        self.assertNotEqual(one, mb.analysis_stamp(self.run, 'A', {'level': 3}, None))

    def test_score(self):
        self.assertIsNone(mb.load_score(self.run))
        self.assertEqual(mb.save_score(self.run, {'A': 2, 'B': 1}), {'A': 2, 'B': 1})
        self.assertEqual(mb.load_score(self.run), {'A': 2, 'B': 1})
        for bad in ({'A': True, 'B': 1}, {'A': 100, 'B': 0}, {'A': -1, 'B': 0}, {'A': '1', 'B': 0}, {'A': 1}, [1, 2]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                mb.save_score(self.run, bad)
        self.assertEqual(mb.load_score(self.run), {'A': 2, 'B': 1})
        self.assertIsNone(mb.save_score(self.run, None))
        self.assertIsNone(mb.load_score(self.run))

    def test_store_mark_current(self):
        self.assertIsNone(mb.current(self.run, 'A'))
        mb.store(self.run, 'A', 'k1', b'%PDF-1.4 one', {'pages': 3})
        mb.mark(self.run, 'A', 'k1', 's1', created='12 Dec 2026')
        cur = mb.current(self.run, 'A')
        self.assertEqual((cur['key'], cur['stamp'], cur['created'], cur['info']['pages']), ('k1', 's1', '12 Dec 2026', 3))
        mb.store(self.run, 'A', 'k2', b'%PDF-1.4 two', {'pages': 4})          # one report per team is kept
        self.assertIsNone(mb.cached(self.run, 'A', 'k1'))
        self.assertIsNone(mb.current(self.run, 'A'))                           # its stamp named the removed one
        mb.mark(self.run, 'A', 'k2', 's2')
        self.assertEqual(mb.current(self.run, 'A')['info']['pages'], 4)
        self.assertIsNone(mb.current(self.run, 'B'))

    def test_filename(self):
        self.assertEqual(mb.filename({'A': 'Team A (white)'}, 'A', '20261123-024638-ca3fa4'),
                         'pitchiq-match-report-team-a-white-20261123-024638.pdf')
        self.assertEqual(mb.filename({}, 'B', '20261203-040355-693a3d'), 'pitchiq-match-report-team-b-20261203-040355.pdf')


class NothingToReportTest(unittest.TestCase):
    def test_refused(self):
        inputs = {'team': 'A', 'report': {'moments': {}, 'patterns': [], 'labels': {}, 'profile': {'level': 3},
                                          'goals': {'scored': [], 'conceded': []}},
                  'possession': {'state': 'missing'}, 'attacking': {'state': 'missing'}, 'intel': {}, 'shape': {},
                  'teams': {}, 'score': None, 'video': {'path': os.path.join(tempfile.gettempdir(), 'no-such.mp4'), 'fps': 25}}
        with self.assertRaises(mb.NotEnough):
            mb.make(inputs)


if __name__ == '__main__':
    unittest.main()
