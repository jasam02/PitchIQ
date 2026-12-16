"""The coaching voice (soccer/moments/voice.py): how a player is named (a confident role first, a confirmed label as
'Player N', an unconfirmed one never by its number, the goalkeeper by role), first and later mentions in a paragraph,
the page's chips and the technical details, measurements in words, wording by how sure the evidence is, and the checks
for raw labels, measurements, robotic and generic sentences.

Run:  python -m unittest test_voice          (from this directory)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from soccer.moments import voice as vc  # noqa: E402


class Data:
    people = [{'id': 'A-P001', 'display': 'A-03', 'team': 'A', 'role': 'PLAYER'},
              {'id': 'A-P002', 'display': 'A-09?', 'team': 'A', 'role': 'PLAYER'},
              {'id': 'B-P003', 'display': 'B-?', 'team': 'B', 'role': 'PLAYER'},
              {'id': 'B-P004', 'display': 'GK-B', 'team': 'B', 'role': 'GOALKEEPER'},
              {'id': 'B-P005', 'display': 'B-07?', 'team': 'B', 'role': 'PLAYER'}]

    def sample_at(self, t):
        return 0


class Names(unittest.TestCase):
    def setUp(self):
        self.p = vc.Players(Data(), roles={4: {'role': 'LB', 'confidence': 'high'}, 1: {'role': 'CM', 'confidence': 'medium'}})

    def test_a_confident_role_comes_first(self):
        r = self.p.ref(4)
        self.assertEqual(r.first(), "Team B's left back")
        self.assertEqual(r.again(), 'the left back')

    def test_a_confirmed_label_is_a_player_number_and_never_a_shirt(self):
        r = self.p.ref(0)
        self.assertEqual((r.first(), r.again(), r.chip()), ("Team A's Player 3", 'Player 3', 'Team A \u00b7 Player 3'))
        self.assertNotIn('#', r.first()+r.chip())

    def test_an_unconfirmed_identity_is_never_named_by_its_number(self):
        r = self.p.ref(1)
        self.assertNotIn('9', r.first()+r.again())
        self.assertEqual(r.first(), 'a Team A midfielder')                     # the line the positions suggest (medium)
        self.assertEqual(r.again('runner'), 'the runner')
        self.assertEqual(r.chip(), 'Team A \u00b7 Player 9 (unconfirmed)')        # honest in the chip
        self.assertIn('identity not confirmed', r.tech())
        anon = self.p.ref(2)
        self.assertEqual(anon.first(), 'a Team B player')
        self.assertEqual(anon.first('defender'), "one of Team B's defenders")
        self.assertEqual(anon.chip(), 'Team B \u00b7 unidentified player')
        self.assertEqual(self.p.ref('A-?s19t453').first(), 'a Team A player')

    def test_a_situational_part_never_contradicts_the_positions(self):
        r = self.p.ref(1)                                   # positions suggest a midfielder (medium confidence)
        self.assertEqual(r.first('defender'), 'a Team A midfielder')     # defending a shot: still the midfielder
        self.assertEqual(r.again('defender'), 'the midfielder')
        self.assertEqual(r.first('midfielder'), "one of Team A's midfielders")
        self.assertEqual(self.p.ref(2).first('defender'), "one of Team B's defenders")   # no line known: the part played
        m = vc.Mentions(self.p)
        self.assertEqual(m('A-?s19t453'), 'a Team A player')
        self.assertEqual(m(1, func='defender'), 'another Team A midfielder')   # a second unnamed team-mate, still by line

    def test_the_goalkeeper(self):
        self.assertEqual(self.p.ref(3).first(), "Team B's goalkeeper")

    def test_first_and_later_mentions_in_a_paragraph(self):
        m = vc.Mentions(self.p)
        self.assertEqual(m(4, start=True), "Team B's left back")
        self.assertEqual(m(4), 'the left back')
        self.assertEqual(m(1, func='passer'), 'a Team A midfielder')
        self.assertEqual(m(1, func='passer'), 'the passer')

    def test_two_players_with_the_same_role_words_are_told_apart(self):
        # BAR-RMA 60:24: runner and passer both 'Team B's right centre-back' read as a pass to oneself
        p = vc.Players(Data(), roles={4: {'role': 'LB', 'confidence': 'high'}, 2: {'role': 'LB', 'confidence': 'high'}})
        m = vc.Mentions(p)
        self.assertEqual(m(4, start=True), "Team B's left back")
        self.assertEqual(m(2), 'a team-mate')
        self.assertEqual(m(2), 'the team-mate')
        self.assertEqual(m(4), 'the left back')


class Words(unittest.TestCase):
    def test_measurements_in_words(self):
        self.assertEqual(vc.near(1.2), 'right next to')
        self.assertEqual(vc.near(10), 'some way from')
        self.assertEqual(vc.run(25), 'a long run')
        self.assertEqual(vc.pace(7.4), 'at full speed')
        self.assertEqual(vc.shot_range(17.2), 'from the edge of the box')
        self.assertEqual(vc.often(.93), 'almost always')
        self.assertEqual(vc.often(.3), 'some of the time')
        self.assertEqual(vc.count(2, 'defender'), 'two defenders')
        self.assertEqual(vc.count(1, 'player'), 'one player')

    def test_wording_by_how_sure(self):
        self.assertEqual(vc.soft('observed', 'was caught ahead of the play', 'appears to have been ahead of the play',
                                 'may have been ahead of the play'), 'was caught ahead of the play')
        self.assertEqual(vc.soft('ambiguous', 'a', 'b', 'c'), 'c')
        self.assertEqual(vc.soft('inferred', 'a', 'b', 'c'), 'b')

    def test_the_checks(self):
        found = vc.audit(['At 33:54, centre-back A-09? and right centre-back A-10? were 22 m apart.',
                          '167 of 180 judged situations went well (93%).',
                          'Keep working hard and stay focused.',
                          "Team A's striker made a run in behind at 21:13."])
        self.assertEqual(len(found['labels']), 1)
        self.assertEqual(len(found['measures']), 2)
        self.assertEqual(len(found['robotic']), 1)
        self.assertIn('Keep working hard and stay focused.', found['generic'])
        self.assertIn('167 of 180 judged situations went well (93%).', found['generic'])   # nothing about this match in it
        self.assertFalse([s for s in found['generic'] if 'striker' in s])


if __name__ == '__main__':
    unittest.main()
