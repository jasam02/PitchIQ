"""Counter-attacks (soccer/moments/counter.py) and where they are told: the rule itself (the providers' and the research's
definitions, made for tracking), the opponents' set piece read from the match state, a goal's counter start in the
sequence engine (goal_sequence.py: the ball lost told as the start of the counter, the pressing that won it, the
losing team's shape), and the key moments' words (coach_words.py) for a quick attack that was a counter.

Run:  python -m unittest test_counter          (from this directory)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from soccer.moments import coach_words as cw  # noqa: E402
from soccer.moments import counter as ct  # noqa: E402
from soccer.moments import goal_sequence as gq  # noqa: E402
from soccer.moments import goals as gl  # noqa: E402
import test_goal_sequence as tgs  # noqa: E402

L = 105.0


def steps(d0, d1, n):
    """n depths evenly from d0 to d1 (the ball's 1 s readings on the way)."""
    return [d0+(d1-d0)*(i+1)/(n+1) for i in range(n)]


class TheRule(unittest.TestCase):
    def test_a_fast_direct_attack_from_a_regain_in_their_own_half_is_a_counter(self):
        # BAR-RMA 89:29 as measured: won 60 m from goal, 54 m in 11 s
        c = ct.classify(0.0, 11.1, 45.1, 99.1, steps(45.1, 99.1, 10), L)
        self.assertEqual((c['kind'], c['zone'], c['reasons']), ('counter_attack', 'own_half', []))
        self.assertEqual((c['fromGoalM'], c['seconds'], c['progressM']), (59.9, 11.1, 54.0))
        self.assertGreaterEqual(c['paceMS'], ct.PACE_MIN_MS)
        self.assertEqual(c['directness'], 1.0)

    def test_a_build_up_is_too_slow_however_far_it_went(self):
        # the build-ups of the test matches: 1.4-1.9 m/s towards goal
        c = ct.classify(0.0, 47.1, 11.1, 98.2, steps(11.1, 98.2, 46), L)
        self.assertIsNone(c['kind'])
        self.assertIn('too_slow', c['reasons'])
        c = ct.classify(0.0, 25.0, 30.0, 95.0, steps(30.0, 95.0, 24), L)        # fast enough, but longer than COUNTER_MAX_S
        self.assertIn('too_slow', c['reasons'])

    def test_a_short_or_sideways_attack_is_not_a_counter(self):
        self.assertIn('too_short', ct.classify(0.0, 4.0, 50.0, 62.0, steps(50.0, 62.0, 3), L)['reasons'])
        zigzag = [50, 40, 60, 45, 66, 50, 70]                                   # back and forth: a third of it forward
        c = ct.classify(0.0, 7.0, 45.0, 72.0, zigzag, L)
        self.assertIn('not_direct', c['reasons'])
        self.assertLess(c['directness'], ct.DIRECT_MIN)

    def test_a_regain_near_goal_with_a_quick_shot_is_a_high_turnover(self):
        c = ct.classify(0.0, 6.0, 75.0, 92.0, steps(75.0, 92.0, 5), L)            # won 30 m from goal
        self.assertEqual((c['kind'], c['zone']), ('high_turnover', 'high'))
        self.assertIn('too_slow', ct.classify(0.0, 14.0, 75.0, 92.0, [], L)['reasons'])

    def test_a_smaller_pitch_scales_the_distances(self):
        self.assertEqual(ct.scale(105.0), 1.0)
        self.assertAlmostEqual(ct.scale(70.0), 70.0/105.0)
        # 30 m from goal on a 70 m pitch is beyond 40 m * 2/3: no high turnover, its own half's counter rules
        self.assertEqual(ct.zone(40.0, 70.0), 'opposition_half')
        self.assertEqual(ct.zone(50.0, 70.0), 'high')

    def test_the_teams_own_restart_is_never_a_counter_and_their_set_piece_is_kept(self):
        self.assertEqual(ct.classify(0.0, 9.0, 40.0, 95.0, [], L, own_restart=True)['reasons'], ['own_restart'])
        c = ct.classify(0.0, 9.0, 20.0, 95.0, steps(20.0, 95.0, 8), L, after_set_piece='CORNER_KICK')
        self.assertEqual((c['kind'], c['afterSetPiece']), ('counter_attack', 'CORNER_KICK'))
        self.assertEqual(ct.describe(c, 'Team A', 'Team B'), "a counter-attack from their own half after defending Team B's corner")
        self.assertIsNone(ct.classify(0.0, 9.0, 20.0, 95.0, [], L, after_set_piece='GOAL_KICK')['afterSetPiece'])

    def test_directness(self):
        self.assertEqual(ct.directness([10, 20, 30]), 1.0)
        self.assertEqual(ct.directness([10, 20, 10, 20]), 1/3)
        self.assertIsNone(ct.directness([10]))


class TheirSetPieceFromTheMatchState(unittest.TestCase):
    def state(self, restart_team, kind, stop_end=100.0):
        return {'timeline': [{'t0': 90.0, 't1': stop_end, 'state': 'OUT_OF_PLAY'}],
                'events': [{'t': stop_end+.5, 'type': kind, 'team': restart_team}]}

    def test_their_corner_before_the_regain(self):
        self.assertEqual(ct.set_piece_before(self.state('B', 'CORNER_KICK'), 110.0, 'B'), 'CORNER_KICK')

    def test_not_theirs_not_a_set_piece_or_too_long_ago(self):
        self.assertIsNone(ct.set_piece_before(self.state('A', 'CORNER_KICK'), 110.0, 'B'))      # the regaining team's own
        self.assertIsNone(ct.set_piece_before(self.state('B', 'GOAL_KICK'), 110.0, 'B'))
        self.assertIsNone(ct.set_piece_before(self.state('B', 'FREE_KICK'), 100.0+ct.SET_PIECE_DEFEND_S+1, 'B'))
        self.assertIsNone(ct.set_piece_before(None, 110.0, 'B'))
        self.assertIsNone(ct.set_piece_before({'timeline': [], 'events': []}, 110.0, 'B'))


def counter_scene(counter=True):
    """Team B (attacking towards x = 0) pushed up in Team A's half; B-04 passes to B-08, who loses it as it arrives with
    A-07 right on them and A-03 close; A-07 carries on and passes to A-09, who runs on and scores at x = 105."""
    def ball(t):
        if t < 1.0:
            return (40.3, 30.0)
        if t <= 1.4:
            return tgs.lerp((40.3, 30.0), (34.3, 34.0), 1.0, 1.4)(t)             # B-04's pass to B-08
        if t < 1.7:
            return (34.3, 34.0)
        if t <= 4.0:
            return tgs.lerp((35.3, 35.0), (50.3, 34.0), 1.9, 4.0)(t) if t >= 1.9 else (35.0, 34.8)
        if t <= 5.2:
            return tgs.lerp((50.3, 34.0), (75.3, 34.0), 4.0, 5.2)(t)            # A-07's pass to A-09
        if t <= 6.6:
            return tgs.lerp((75.3, 34.0), (88.3, 34.0), 5.2, 6.6)(t)
        if t <= 7.3:
            return (88.3+(t-6.6)*24.0, 34.0)                                     # the strike
        return (104.9, 34.0)
    players = {
        'b1': ('B', 'PLAYER', tgs.still((40.0, 30.0))),
        'b2': ('B', 'PLAYER', tgs.still((34.0, 34.0))),
        'a1': ('A', 'PLAYER', lambda t: tgs.lerp((41.0, 41.0), (35.0, 34.8), 0.0, 1.7)(t) if t < 1.9 else
               tgs.lerp((35.0, 35.0), (50.0, 34.0), 1.9, 4.0)(t)),
        'a3': ('A', 'PLAYER', tgs.still((32.0, 36.2))),
        'a2': ('A', 'PLAYER', lambda t: tgs.lerp((58.0, 40.0), (75.0, 34.0), 3.0, 5.2)(t) if t <= 5.2 else
               tgs.lerp((75.0, 34.0), (88.0, 34.0), 5.2, 6.6)(t)),
        'b3': ('B', 'PLAYER', tgs.lerp((45.0, 20.0), (55.0, 22.0), 2.0, 6.0)),
        'b4': ('B', 'PLAYER', tgs.lerp((48.0, 50.0), (58.0, 46.0), 2.0, 6.0)),
        'b5': ('B', 'PLAYER', tgs.lerp((60.0, 30.0), (70.0, 30.0), 2.0, 6.0)),
        'b6': ('B', 'PLAYER', tgs.lerp((56.0, 40.0), (68.0, 38.0), 2.0, 6.0)),
        'b7': ('B', 'PLAYER', tgs.still((38.0, 12.0))),
        'b8': ('B', 'PLAYER', tgs.still((36.0, 56.0))),
        'k': ('B', 'GOALKEEPER', tgs.still((103.0, 34.0))),
    }
    F = tgs.frames(0, 8, players, ball)
    names = {'a1': 'A-07', 'a2': 'A-09', 'a3': 'A-03', 'b1': 'B-04', 'b2': 'B-08'}
    g = tgs.Goal('A', strike=6.8)
    g.facts = {}
    g.counter = ({'kind': 'counter_attack', 'zone': 'own_half', 'fromGoalM': 70.0, 'seconds': 4.9, 'progressM': 54.0,
                  'directness': 1.0, 'paceMS': 11.0, 'afterSetPiece': None, 'reasons': [], 'wonAt': 1.9} if counter else None)
    seq = gq.Sequence(tgs.Data(), None, g, 0.0, 6.8, name=lambda k: names.get(k, 'a player'),
                      team_word=lambda t: f'Team {t}', frames=F, strike=6.8)
    seq.build()
    return seq


class TheCounterStartInTheGoalSequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seq = counter_scene()
        cls.pair = [n for n in cls.seq.nodes if n['phase'] == 'creation' and n['pair'] is not None]

    def test_the_loss_leads_and_says_where_how_and_what_followed(self):
        co = next(n for n in self.pair if n['side'] == 'conceding')
        cs = co['facts']['counterStart']
        self.assertTrue(cs['pressed'] and cs['received'] and cs['highLine'])
        self.assertIn('a1', cs['tight']+cs['closing'])
        self.assertIn("B-08 lost the ball", co['observed'])
        self.assertIn("in Team A's half as it reached them", co['observed'])
        self.assertIn('A-07', co['observed'])
        self.assertIn('Team B had pushed up', co['interpretation'])
        self.assertIn('keep enough players behind the ball', co['alternative'])
        self.assertEqual(co['pointer'], 'counter_risk')
        self.assertGreaterEqual(co['value'], .9)
        self.assertTrue(co['details'])
        if co['category'] == 'UNDETERMINED':
            self.assertEqual(co['card']['category'], 'Ball lost')   # the card names what it was; the class stays
        # the moment of the counter's start is the loss, with the pressing that won it as the other side's reading
        g = next(g for g in self.seq.moments(4) if g['phase'] == 'creation')
        self.assertIs(g['primary'], co)
        self.assertEqual(self.seq.phase_label('creation'), 'How the counter-attack started')

    def test_the_pressing_that_won_it(self):
        sc = next(n for n in self.pair if n['side'] == 'scoring')
        self.assertEqual((sc['title'], sc['category'], sc['pointer']),
                         ('Pressed and won the ball', 'SUCCESSFUL_TACTICAL_ACTION', 'press_counter'))
        self.assertIn('counter-attack started', sc['interpretation'])
        self.assertTrue(sc['observed'].startswith('A-07'))

    def test_the_overview_names_the_loss_and_no_second_caught_short_moment(self):
        sec = self.seq.sections(self.seq.moments(4), 'intermediate', gq.POINTERS)
        self.assertIn("when Team B lost the ball in Team A's half under pressure", sec['overview'])
        self.assertFalse(any(n['kind'] == 'caught_short' for n in self.seq.nodes))

    def test_without_a_counter_nothing_changes(self):
        seq = counter_scene(counter=False)
        for n in seq.nodes:
            self.assertNotIn('counterStart', n['facts'])
            self.assertNotIn('card', n)
        self.assertEqual(seq.phase_label('creation'), 'How the chance started')


class TheWords(unittest.TestCase):
    def ep(self, counter):
        return {'kind': 'quick_attack', 'facts': {'counter': counter}}

    def test_a_quick_attack_that_was_a_counter_is_called_one(self):
        self.assertEqual(cw.title(self.ep({'kind': 'counter_attack'})), 'Counter-attack after winning the ball')
        self.assertEqual(cw.title(self.ep({'kind': 'counter_attack', 'afterSetPiece': 'CORNER_KICK'})),
                         'Counter-attack after defending a corner')
        self.assertEqual(cw.title(self.ep({'kind': 'high_turnover'})), 'Won the ball high up and attacked at once')
        self.assertEqual(cw.title(self.ep({'kind': None})), 'Quick attack after winning the ball')
        self.assertEqual(cw.title(self.ep(None)), 'Quick attack after winning the ball')

    def test_each_side_of_a_goal_hears_its_own_direction(self):
        self.assertEqual(gl.COUNTER_LEAD['counter_attack'], ('Scored from a counter-attack', 'Conceded from a counter-attack'))
        self.assertNotIn('high up', gl.COUNTER_LEAD['high_turnover'][1])
        self.assertIn('close to their own goal', gl.COUNTER_LEAD['high_turnover'][1])


if __name__ == '__main__':
    unittest.main()
