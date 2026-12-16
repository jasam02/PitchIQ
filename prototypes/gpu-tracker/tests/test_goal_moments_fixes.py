"""Goal analysis fixes of Dec 13 (the four Bosnia v Qatar clips, then every goal of BAR-RMA, the amateur match and PSG v
Bayern checked by eye), on hand-made frames: what the ball track cannot be (a still 'ball' beyond a line the track jumped
to and back from, a sighting the ball jumped to), whose ball it was by a goalkeeper (a forward beside the keeper's ball is
not a turnover, a long kick won in midfield is), a touch that turned the ball in at the goal mouth, a strike the ball was
played on from, when a set piece was taken (at the kick, not when the ball was last seen still), crosses and cut-backs
(from where, to where, with pace), a goal nobody was seen to strike that came from a cross, a through ball against a
pass into a marked run, the ball kept under pressure only with an opponent on the carrier, a run nothing came of is not
paused on, and the play before the conceding team last won the ball is another passage of play; then (PSG v Bayern and
BAR-RMA) throw-ins read from the ball in the thrower's hands, a scramble only with both teams at the ball before the last
release, a strike hidden from the moment it left the scorer, and a cut-back into a run told as a cut-back.

Frames come from test_goal_sequence (15 a second, a simple camera, every player 60 px tall). Team A attacks x = 105.

Run:  python -m unittest test_goal_moments_fixes          (from this directory)
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from soccer.moments import goal_sequence as gq  # noqa: E402
from soccer.moments import attack_moves as am  # noqa: E402
from test_goal_sequence import Data, Goal, frames, img, lerp, still, run_actions, kinds  # noqa: E402
from test_attack_moves import path, feet, fly, script, sequence as moves_sequence  # noqa: E402

NAMES = {'a1': 'A-07', 'a2': 'A-09', 'a3': 'A-10', 'b1': 'B-04', 'b2': 'B-05', 'b3': 'B-06'}


def sequence(F, strike, t0=0.0, goal=None):
    seq = gq.Sequence(Data(), None, goal or Goal('A', strike=strike), t0, strike, name=lambda k: NAMES.get(k, 'a player'),
                      team_word=lambda t: f'Team {t}', frames=F, strike=strike)
    seq.build()
    return seq


def node(seq, kind):
    return next((n for n in seq.nodes if n['kind'] == kind), None)


def chosen_kinds(seq):
    return [g['primary']['kind'] for g in seq.moments(4)]


class TheBallTrack(unittest.TestCase):
    def test_a_still_ball_beyond_the_touchline_the_track_jumped_to_is_not_the_ball(self):
        # the ball lies still at the free-kick spot; for 3 s the track sits on a spare ball beyond the far touchline
        # (PSG v Bayern 85:44), then the kick is seen in flight from the spot
        t = np.arange(0, 10.0, 1/15.0)
        xy = np.array([[70.3, 30.0]]*len(t))
        spare = (t >= 6.0) & (t < 9.0)
        xy[spare] = [60.0, -0.5]
        after = t >= 9.0
        xy[after] = np.array([[70.3+20.0*(s-8.8), 30.0] for s in t[after]])
        exc = gq.off_pitch_excursions(t, xy, 105.0, 68.0)
        self.assertTrue(exc[spare].all())
        self.assertFalse(exc[~spare].any())
        inside = xy.copy()
        inside[spare] = [60.0, 3.0]                                   # the same stretch on the pitch: kept (not sure)
        self.assertFalse(gq.off_pitch_excursions(t, inside, 105.0, 68.0).any())

    def test_a_ball_rolling_out_of_play_is_the_ball(self):
        t = np.arange(0, 4.0, 1/15.0)
        xy = np.array([[50.0, 10.0-4.0*s] if s < 3.0 else [50.0, -2.0] for s in t])   # rolls over the line, stops
        self.assertFalse(gq.off_pitch_excursions(t, xy, 105.0, 68.0).any())

    def test_a_jump_of_the_track_between_two_sightings(self):
        F = frames(0, 2, {'a1': ('A', 'PLAYER', still((40, 30)))},
                   lambda t: (40.3, 30) if t < 1.0 else (75.0, 30))           # 35 m in one frame
        self.assertTrue(gq._ball_jumped(F, 0, len(F.t)-1))
        G = frames(0, 2, {'a1': ('A', 'PLAYER', still((40, 30)))}, lambda t: (40.3+25.0*t, 30))
        self.assertFalse(gq._ball_jumped(G, 0, len(G.t)-1))


class TheGoalkeepersBall(unittest.TestCase):
    def test_a_forward_beside_the_keepers_ball_did_not_win_it(self):
        # the keeper has the ball; for 0.8 s a forward's feet are nearer it (the ball in his hands is at his chest in the
        # image), then it is the keeper's again (Bosnia 30:29)
        def ball(t):
            if 1.5 <= t < 2.3:
                return (100.6, 35.0)
            return (100.2, 34.1)
        F = frames(0, 4, {'k': ('B', 'GOALKEEPER', still((100, 34))), 'a1': ('A', 'PLAYER', still((100.6, 35.3)))}, ball)
        ev, _ = run_actions(F, team='A')
        self.assertIn('contest', kinds(ev))
        self.assertFalse([e for e in ev if e['kind'] in gq.TURNOVERS and e['team'] == 'A'])

    def test_a_long_kick_won_in_midfield_is_won(self):
        # the keeper kicks long; a1 wins it 40 m away 2 s later, then loses it again (PSG v Bayern 22:39)
        def ball(t):
            if t < 1.5:
                return (100.2, 34.0)
            if t < 3.5:
                return (100.2-20.0*(t-1.5), 34.0)
            if t < 4.3:
                return (60.3, 34.0)
            if t < 5.13:
                return (60.3-12.0*(t-4.3), 34.0)
            return (50.3, 34.0)
        F = frames(0, 6, {'k': ('B', 'GOALKEEPER', still((100, 34))), 'a1': ('A', 'PLAYER', still((60, 34))),
                          'b2': ('B', 'PLAYER', still((50, 34)))}, ball)
        ev, _ = run_actions(F, team='B')
        self.assertTrue([e for e in ev if e['kind'] in gq.TURNOVERS and e['team'] == 'A' and e['actor'] == 'a1'])


class TheStrike(unittest.TestCase):
    def _turned_in(self):
        # a1 crosses low across the six-yard box from wide; a2, standing in its way, turns it into the goal
        def ball(t):
            if t < 1.0:
                return (99.3, 8.2)
            if t < 2.245:
                return lerp((99.3, 8.2), (97.0, 33.0), 1.0, 2.245)(t)
            if t < 2.69:
                return lerp((97.0, 33.0), (105.0, 34.2), 2.245, 2.69)(t)
            return (105.6, 34.2)
        return frames(0, 4, {'a1': ('A', 'PLAYER', still((99, 8))), 'a2': ('A', 'PLAYER', still((97.2, 33.3))),
                             'k': ('B', 'GOALKEEPER', still((104, 27))), 'b1': ('B', 'PLAYER', still((99, 40)))}, ball)

    def test_a_touch_that_turned_the_ball_in_is_the_strike(self):
        F = self._turned_in()
        geo = gq.Geo(F.data, 0.0, 'A')
        sp = gq.redirect_spells(F, gq.spells(F, gq.holders(F)), geo, 'A', 0, 4)
        turned = [s for s in sp if s.get('redirect')]
        self.assertEqual([s['key'] for s in turned], ['a2'])
        st = gq.goal_timing(F, sp, geo, 'A', 0, 4, t_goal=3.0)
        self.assertIsNotNone(st)
        self.assertAlmostEqual(st, 2.245, delta=.15)
        seq = gq.Sequence(Data(), None, Goal('A', strike=st), 0.0, st, frames=F, strike=st)
        self.assertEqual(seq.shot['actor'], 'a2')
        self.assertTrue(seq.shot['facts'].get('redirect'))
        self.assertEqual(seq.shot['tier'], 'inferred')

    def test_a_shot_the_ball_was_played_on_from_is_not_the_goal(self):
        # a1 shoots at 2.0, the ball is out of sight by the goal line, then a defender has it in the field for 0.6 s
        # (5.0-5.6), and the goal comes at 8.0 out of sight (Bosnia 98:56: a block 8 s before the goal)
        def ball(t):
            if t < 2.0:
                return (92.3, 34.0)
            if t < 2.575:
                return (92.3+20.0*(t-2.0), 34.0)
            if 5.0 <= t < 5.6:
                return (96.2, 42.0)
            return None
        F = frames(0, 8.5, {'a1': ('A', 'PLAYER', still((92, 34))), 'b1': ('B', 'PLAYER', still((96, 42)))}, ball)
        sp = gq.spells(F, gq.holders(F))
        geo = gq.Geo(F.data, 0.0, 'A')
        self.assertAlmostEqual(gq.goal_timing(F, sp, geo, 'A', 0, 8.5), 2.0, delta=.15)      # the goal time not known
        st = gq.goal_timing(F, sp, geo, 'A', 0, 8.5, t_goal=8.0)
        self.assertTrue(st is None or st > 5.6)


class TheSetPiece(unittest.TestCase):
    def test_a_set_piece_is_taken_at_the_kick_and_told_into_the_box(self):
        # the ball still at the spot for 6 s with a1 over it; the track sits on a spare ball beyond the touchline for 2 s;
        # the kick (at 8.0) is next seen in flight; a2 controls it in the box (.6 s) and scores (PSG v Bayern 85:49)
        def ball(t):
            if t < 6.0:
                return (70.3, 30.0)
            if t < 8.13:
                return (60.0, -0.5)
            if t < 9.29:
                return lerp((70.3, 30.0), (96.2, 32.0), 8.0, 9.29)(t)
            if t < 9.9:
                return (96.2, 32.0)
            if t < 10.5:
                return lerp((96.2, 32.0), (105.4, 33.8), 9.9, 10.5)(t)
            return (105.4, 33.8)
        F = frames(0, 11, {'a1': ('A', 'PLAYER', still((70, 30))), 'a2': ('A', 'PLAYER', still((96, 32))),
                           'b1': ('B', 'PLAYER', still((95, 40))), 'b2': ('B', 'PLAYER', still((80, 45))),
                           'k': ('B', 'GOALKEEPER', still((104, 40)))}, ball)
        self.assertGreater(F._drop_islands(), 0)
        self.assertFalse(np.isfinite(F.ball[F.frame_at(7.0), 0]))
        seq = sequence(F, 9.9)
        self.assertEqual((seq.creation or {}).get('kind'), 'restart')
        self.assertAlmostEqual(seq.creation['t'], 8.0, delta=.15)            # the kick, not the last still frame (6.0)
        sp = node(seq, 'set_piece')
        self.assertIsNotNone(sp)
        self.assertIn('into the box', sp['observed'])
        self.assertTrue(sp['facts'].get('intoBox'))


def cross_scene(cross_ms=16.0):
    """a1 on the left wing outside the box crosses to a2 near the goal line; a2 pulls it back to a3, who hits it first
    time from 11 m (Bosnia 38:58-39:01)."""
    t_rec = 1.0+20.8/cross_ms

    def ball(t):
        if t < 1.0:
            return (88.3, 8.2)
        if t < t_rec:
            return lerp((88.3, 8.2), (100.7, 25.1), 1.0, t_rec)(t)
        if t < t_rec+.7:
            return (100.7, 25.1)
        t_cb = t_rec+.7
        if t < t_cb+.74:
            return lerp((100.7, 25.1), (94.2, 33.0), t_cb, t_cb+.74)(t)
        if t < t_cb+.82:                                 # arrives at t_cb+.74, hit first time a frame later
            return (94.2, 33.0)
        t_s = t_cb+.82
        if t < t_s+.5:
            return lerp((94.2, 33.0), (105.4, 34.5), t_s, t_s+.5)(t)
        return (105.4, 34.5)
    players = {'a1': ('A', 'PLAYER', still((88, 8))), 'a2': ('A', 'PLAYER', still((100.5, 25))),
               'a3': ('A', 'PLAYER', still((94, 33))), 'b1': ('B', 'PLAYER', still((101, 20))),
               'b2': ('B', 'PLAYER', still((95.2, 34.4))), 'b3': ('B', 'PLAYER', still((90, 45))),
               'k': ('B', 'GOALKEEPER', still((104, 40)))}
    F = frames(0, t_rec+3.5, players, ball)
    return F, t_rec+.7+.82


class CrossesAndCutBacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        F, st = cross_scene()
        cls.seq = sequence(F, st)

    def test_the_cross_and_the_cut_back_are_told_as_such(self):
        cross = node(self.seq, 'cross')
        self.assertIsNotNone(cross)
        self.assertEqual((cross['title'], cross['players']), ('Cross into the box', ['a1']))
        self.assertIn('crossed from the left into the box', cross['observed'])
        cut = node(self.seq, 'pass_decisive')
        self.assertEqual((cut['title'], cut['players']), ('Cut-back that set up the shot', ['a2']))

    def test_the_finish_first_time_from_the_right_place(self):
        fin = node(self.seq, 'finish')
        self.assertTrue(fin['facts'].get('firstTime'))
        self.assertIn('first time', fin['observed'])
        self.assertTrue(fin['interpretation'].startswith('Was in the right place'))

    def test_the_cut_back_and_the_finish_are_both_moments(self):
        # the finish comes .08 s after the cut-back arrived: both are moments (MOMENT_GAP_FINISH_S), the cross too
        ks = chosen_kinds(self.seq)
        self.assertIn('pass_decisive', ks)
        self.assertIn('finish', ks)
        self.assertIn('cross', ks)
        ov = self.seq.sections(self.seq.moments(4), 'intermediate', gq.POINTERS)['overview']
        self.assertIn('the cut-back that set up the shot', ov)

    def test_a_ball_rolled_across_slowly_is_not_a_cross(self):
        F, st = cross_scene(cross_ms=4.5)
        seq = sequence(F, st)
        self.assertIsNone(node(seq, 'cross'))


class AGoalNobodyWasSeenToStrike(unittest.TestCase):
    def _goal(self, passer_at, to):
        # a1 delivers it into the box; it comes off b1 and goes in: who touched it last is not in the tracking
        def ball(t):
            if t < 1.0:
                return (passer_at[0]+.3, passer_at[1]+.2)
            if t < 2.2:
                return lerp((passer_at[0]+.3, passer_at[1]+.2), to, 1.0, 2.2)(t)
            if t < 2.7:
                return lerp(to, (105.4, 34.0), 2.2, 2.7)(t)
            return (105.4, 34.0)
        F = frames(0, 4, {'a1': ('A', 'PLAYER', still(passer_at)), 'b1': ('B', 'PLAYER', still((to[0]+.9, to[1]+.9))),
                          'b2': ('B', 'PLAYER', still((92, 45))), 'k': ('B', 'GOALKEEPER', still((104, 26)))}, ball)
        g = Goal('A', strike=2.25)                      # the match state's estimate of the strike
        g.t = g.t_in = 2.8
        seq = gq.Sequence(Data(), None, g, 0.0, 2.8, name=lambda k: NAMES.get(k, 'a player'), team_word=lambda t: f'Team {t}',
                          frames=F)
        seq.build()
        return seq

    def test_the_cross_that_led_to_the_goal(self):
        seq = self._goal((86, 6), (99, 33))
        self.assertTrue(seq.shot is None or seq.shot.get('actor') is None)
        n = node(seq, 'cross_goal')
        self.assertIsNotNone(n)
        self.assertEqual((n['title'], n['phase']), ('The cross that led to the goal', 'finish'))
        self.assertIn("isn't clear in the tracking", n['observed'])
        self.assertIn('cross_goal', chosen_kinds(seq))
        self.assertIn('The goal came from a cross into the box', seq.sections(seq.moments(4), 'intermediate', {})['overview'])

    def test_the_cut_back_that_led_to_the_goal(self):
        seq = self._goal((100, 14), (99, 32))
        n = node(seq, 'cross_goal')
        self.assertIsNotNone(n)
        self.assertEqual(n['title'], 'The cut-back that led to the goal')


def throw_in_scene(thrower_team='A'):
    """The thrower walks the ball to the near touchline in his hands (its image at his chest: on the pitch it lands 1.2 m
    beyond him, at the feet of the opponent beside him) and throws it to a2; a2 passes to a3, who scores (PSG v Bayern
    76:57)."""
    walk = lerp((85.0, 66.0), (85.0, 67.8), 0.0, 1.4)
    other = 'B' if thrower_team == 'A' else 'A'

    def ball(t):
        if t < 1.6:
            p = walk(t)
            return (p[0], p[1]-1.2)                     # where the ball at his chest lands on the pitch
        if t < 2.2:
            return lerp((85.0, 67.3), (88.0, 60.3), 1.6, 2.2)(t)
        if t < 3.0:
            return (88.3, 60.0)
        if t < 4.0:
            return lerp((88.3, 60.0), (95.2, 36.0), 3.0, 4.0)(t)
        if t < 4.5:
            return lerp((95.2, 36.0), (105.4, 34.5), 4.0, 4.5)(t)
        return (105.4, 34.5)
    players = {'thr': (thrower_team, 'PLAYER', walk), 'opp': (other, 'PLAYER', still((85.4, 64.7))),
               'a2': ('A', 'PLAYER', still((88, 60))), 'a3': ('A', 'PLAYER', still((95, 36))),
               'b1': ('B', 'PLAYER', still((97, 45))), 'k': ('B', 'GOALKEEPER', still((104, 40)))}
    F = frames(0, 5.5, players, ball)
    for k in range(len(F.t)):
        if F.t[k] < 1.6:                                 # the ball in the picture at the thrower's chest
            ix, iy = img(*walk(F.t[k]))
            F.ball_img[k] = (ix, iy-40.0)
    return F


class ThrowIn(unittest.TestCase):
    def test_a_ball_carried_in_the_hands_to_the_line_and_thrown_is_a_throw_in(self):
        F = throw_in_scene()
        ws = gq.throw_ins(F, 0.0, 5.0, 68.0)
        self.assertEqual([w['key'] for w in ws], ['thr'])
        self.assertAlmostEqual(ws[0]['tThrow'], 1.6, delta=.15)
        g = Goal('A', strike=4.0)
        g.counter = {'kind': 'counter_attack', 'zone': 'own_half', 'seconds': 3.0, 'wonAt': 2.3, 'afterSetPiece': None}
        seq = gq.Sequence(Data(), None, g, 0.0, 4.0, name=lambda k: NAMES.get(k, 'a player'),
                          team_word=lambda t: f'Team {t}', frames=F, strike=4.0)
        seq.build()
        self.assertEqual((seq.creation['kind'], seq.creation['facts']['how'], seq.creation['actor']), ('restart', 'throw_in', 'thr'))
        self.assertFalse([e for e in seq.ev if e['kind'] in gq.TURNOVERS])      # the opponent beside him won nothing
        n = node(seq, 'throw_in')
        self.assertEqual((n['title'], n['pausable']), ('Throw-in', False))
        self.assertIsNone(seq.counter())                                        # a team's own restart is no counter
        ov = seq.sections(seq.moments(4), 'intermediate', {})['overview']
        self.assertIn('It came from a throw-in taken at', ov)
        self.assertNotIn('counter', ov)
        self.assertEqual(seq.phase_label('creation'), gq.PHASE_LABELS['creation'])

    def test_the_other_teams_throw_in_is_not_a_ball_won(self):
        F = throw_in_scene(thrower_team='B')
        seq = sequence(F, 4.0)
        self.assertFalse([e for e in seq.ev if e['kind'] in gq.TURNOVERS and e['t'] < 1.8])
        self.assertIsNone(seq.restart)

    def test_a_ball_bouncing_at_the_hip_inside_the_pitch_is_not_a_throw_in(self):
        # Bosnia 25:16: a ball controlled at the hip (.6 of the height) 4 m in from the line
        walk = lerp((48.0, 62.0), (49.0, 63.5), 0.0, 1.4)
        F = frames(0, 3, {'a1': ('A', 'PLAYER', walk), 'b1': ('B', 'PLAYER', still((60, 50)))},
                   lambda t: (walk(t)[0], walk(t)[1]-.6) if t < 1.6 else lerp((49.0, 62.9), (60.0, 55.0), 1.6, 2.4)(t))
        for k in range(len(F.t)):
            if F.t[k] < 1.6:
                ix, iy = img(*walk(F.t[k]))
                F.ball_img[k] = (ix, iy-24.0)
        self.assertEqual(gq.throw_ins(F, 0.0, 3.0, 68.0), [])


class Scramble(unittest.TestCase):
    def test_kept_alive_among_defenders_in_the_box(self):
        # the ball 4 s in the box among both teams: b1 has it, a2 gets it between b1 and b2, taps it to a3, who scores
        def ball(t):
            if t < 1.0:
                return (95.3, 30.0)
            if t < 1.4:
                return lerp((95.3, 30.0), (97.0, 33.3), 1.0, 1.4)(t)
            if t < 2.0:
                return (97.0, 33.3)
            if t < 2.3:
                return lerp((97.0, 33.3), (96.3, 36.0), 2.0, 2.3)(t)
            if t < 3.5:
                return (96.3, 36.0)
            if t < 3.8:
                return lerp((96.3, 36.0), (94.3, 34.0), 3.5, 3.8)(t)
            if t < 3.9:
                return (94.3, 34.0)
            return lerp((94.3, 34.0), (105.4, 34.5), 3.9, 4.4)(t)
        F = frames(0, 5, {'a1': ('A', 'PLAYER', still((95, 30))), 'b1': ('B', 'PLAYER', still((97, 33))),
                          'a2': ('A', 'PLAYER', still((96, 36))), 'b2': ('B', 'PLAYER', still((97.1, 37.0))),
                          'b3': ('B', 'PLAYER', still((95.0, 37.2))), 'a3': ('A', 'PLAYER', still((94, 34))),
                          'k': ('B', 'GOALKEEPER', still((104, 34)))}, ball)
        seq = sequence(F, 3.9)
        n = node(seq, 'scramble')
        self.assertIsNotNone(n)
        self.assertEqual(n['players'], ['a2'])
        self.assertIn('among two defenders', n['observed'])
        self.assertIn('fell to A-10', n['observed'])

    def test_a_cut_back_across_a_crowded_box_is_not_a_scramble(self):
        # a1 dribbles 2 s in the box on the right and cuts it back across, past two defenders, to a2 (PSG v Bayern 77:13)
        car = lerp((92.0, 55.0), (98.0, 50.0), 0.0, 2.0)

        def ball(t):
            if t < 2.0:
                return (car(t)[0]+.3, car(t)[1])
            if t < 3.2:
                return lerp((98.3, 50.0), (92.3, 27.0), 2.0, 3.2)(t)
            if t < 3.3:
                return (92.3, 27.0)
            return lerp((92.3, 27.0), (105.4, 33.0), 3.3, 4.0)(t)
        F = frames(0, 5, {'a1': ('A', 'PLAYER', car), 'b1': ('B', 'PLAYER', still((97.4, 45.6))),
                          'b2': ('B', 'PLAYER', still((95.6, 38.6))), 'a2': ('A', 'PLAYER', still((92, 27))),
                          'k': ('B', 'GOALKEEPER', still((104, 34)))}, ball)
        seq = sequence(F, 3.3)
        self.assertIsNone(node(seq, 'scramble'))


class StrikeInTheLastFrames(unittest.TestCase):
    def test_a_strike_hidden_from_the_moment_it_left_the_scorer_is_his(self):
        # the cut-back reaches a3 at 3.2; two frames at his feet, the second already moving at goal at 13 m/s, then the
        # ball is out of sight until the goal; the match state's estimate is .1 s before his first frame with it
        def ball(t):
            if t < 2.0:
                return (98.3, 50.0)
            if t < 3.2:
                return lerp((98.3, 50.0), (92.3, 27.0), 2.0, 3.2)(t)
            if t < 3.25:
                return (92.3, 27.0)
            if t < 3.3:
                return (93.2, 27.4)
            return None
        F = frames(0, 5, {'a1': ('A', 'PLAYER', still((98, 50))), 'a2': ('A', 'PLAYER', still((92, 27))),
                          'b1': ('B', 'PLAYER', still((88, 36))), 'k': ('B', 'GOALKEEPER', still((104, 34)))}, ball)
        g = Goal('A', strike=3.1)
        g.t = g.t_in = 4.6
        seq = gq.Sequence(Data(), None, g, 0.0, 3.1, frames=F)
        self.assertEqual((seq.shot or {}).get('actor'), 'a2')
        self.assertTrue(seq.shot['facts']['firstTime'])


class RunAndPassShape(unittest.TestCase):
    def test_a_cut_back_into_a_run_is_told_as_a_cut_back(self):
        # a1 by the goal line on the right of the box pulls the ball back into a2's diagonal run towards the penalty spot
        # (BAR-RMA 89:27, PSG v Bayern 77:11): the run and the pass are one moment, and it says how the ball came
        a1 = still((100, 50))
        a2 = path((.5, (84, 26)), (3.0, (96, 34)), (4.0, (99, 35)))
        meet, rel = a2(2.4), 1.4
        players = {'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'gk': ('B', 'GOALKEEPER', still((104, 34))),
                   'b1': ('B', 'PLAYER', still((101, 37))), 'b2': ('B', 'PLAYER', still((89, 41)))}
        ball = script((0.0, rel, feet(a1, dx=-.3)), (rel, 2.4, fly(feet(a1, dx=-.3)(rel), rel, meet, 2.4)),
                      (2.4, 3.2, feet(a2)), (3.2, 3.8, fly(feet(a2)(3.2), 3.2, (105.4, 34.5), 3.6)))
        seq = moves_sequence(players, ball, 4.2, strike=3.2)
        self.assertEqual([(c['pass']['passer'], c['run']['key']) for c in seq.moves.combos], [('a1', 'a2')])
        self.assertEqual(seq._pass_shape(seq.moves.combos[0]['pass']['event']), 'cutback')
        n = node(seq, 'combination')
        self.assertIn('pulled the ball back across the box into their path', n['observed'])


class ThroughBall(unittest.TestCase):
    def _pass(self, marked):
        # a1 plays it past b1 into the space ahead of a2, running at 6 m/s; b2 follows a2 goal-side 2 m away, or is far
        run = lerp((60, 45), (75, 40), 0.5, 3.0)

        def ball(t):
            if t < 1.0:
                return (50.3, 30.0)
            if t < 2.2:
                return lerp((50.3, 30.0), (70.5, 41.6), 1.0, 2.2)(t)
            return (run(t)[0]+.3, run(t)[1])
        players = {'a1': ('A', 'PLAYER', still((50, 30))), 'a2': ('A', 'PLAYER', run), 'b1': ('B', 'PLAYER', still((57, 38))),
                   'b9': ('B', 'PLAYER', still((85, 20)))}
        if marked:
            players['b2'] = ('B', 'PLAYER', lambda t: (run(t)[0]+1.8, run(t)[1]+1.2))
        F = frames(0, 5, players, ball)
        seq = gq.Sequence(Data(), None, Goal('A', strike=5.0), 0.0, 5.0, frames=F, strike=5.0)
        e = next(e for e in seq.ev if e['kind'] == 'pass' and e['actor'] == 'a1')
        self.assertEqual(e['receiver'], 'a2')
        return am.pass_facts(seq, e)

    def test_into_the_space_ahead_of_a_free_runner(self):
        p = self._pass(False)
        self.assertEqual(p['kind'], 'through')
        self.assertIsNone(p['goalSideMarkerM'])

    def test_into_a_run_the_marker_followed_goal_side_is_not_through(self):
        p = self._pass(True)
        self.assertNotEqual(p['kind'], 'through')
        self.assertLess(p['goalSideMarkerM'], 3.0)
        self.assertFalse(am._space(p))                                     # no 'space around them'


class KeptUnderPressure(unittest.TestCase):
    def _seq(self, gap):
        # a1 carries the ball 6 m in 2.5 s (a carry, not a run forward) with b1 alongside, then passes to a2
        car = lerp((60, 30), (66, 30), 0.0, 2.5)

        def ball(t):
            if t < 2.5:
                return (car(t)[0]+.3, 30.0)
            if t < 3.35:
                return lerp((66.3, 30.0), (66.3, 40.0), 2.5, 3.35)(t)
            return (66.3, 40.0)
        F = frames(0, 5, {'a1': ('A', 'PLAYER', car), 'a2': ('A', 'PLAYER', still((66, 40.3))),
                          'b1': ('B', 'PLAYER', lambda t: (car(t)[0]+gap*.6, 30.0-gap*.8)),   # the far side of the pass
                          'b9': ('B', 'PLAYER', still((90, 20)))}, ball)
        return sequence(F, 4.5)

    def test_an_opponent_on_the_carrier(self):
        self.assertIsNotNone(node(self._seq(1.6), 'kept_under_pressure'))

    def test_nobody_close_is_no_pressure(self):
        self.assertIsNone(node(self._seq(4.0), 'kept_under_pressure'))


class RunsAndPassagesOfPlay(unittest.TestCase):
    def test_a_run_nothing_came_of_is_not_paused_on(self):
        # a1 keeps the ball while a2 runs 18 m into space; the ball never goes to a2
        keep = still((50, 30))
        F = frames(0, 6, {'a1': ('A', 'PLAYER', keep), 'a2': ('A', 'PLAYER', lerp((55, 48), (73, 48), 1.0, 4.0)),
                          'b1': ('B', 'PLAYER', still((90, 20)))}, lambda t: (keep(t)[0]+.3, keep(t)[1]))
        seq = sequence(F, 6.0)
        runs = [n for n in seq.nodes if n['kind'] in ('run', 'move') and n['players'] == ['a2']]
        self.assertTrue(runs)
        self.assertFalse([n for n in runs if n['pausable']])

    def test_the_play_before_the_conceding_team_last_won_the_ball(self):
        # a1 intercepts b1's pass (1.5) and carries on; b3 wins it from him (3.2) and keeps it, then clears it straight
        # to a2, who hits it first time: the regain is the strike, so the interception is another passage of play
        # (PSG v Bayern 22:32-22:46)
        a1 = lambda t: (47.0, 34.0) if t < 1.5 else lerp((47.0, 34.0), (55.0, 34.0), 1.5, 3.0)(t)   # noqa: E731

        def ball(t):
            if t < 1.0:
                return (40.3, 34.0)
            if t < 1.5:
                return (40.3+13.0*(t-1.0), 34.0)
            if t < 3.0:
                return (a1(t)[0]+.3, 34.0)
            if t < 5.0:
                return (56.3, 34.6)
            if t < 5.5:
                return lerp((56.3, 34.6), (86.2, 30.0), 5.0, 5.5)(t)
            if t < 5.7:
                return (86.2, 30.0)
            if t < 6.4:
                return lerp((86.2, 30.0), (105.4, 33.0), 5.7, 6.4)(t)
            return (105.4, 33.0)
        F = frames(0, 7, {'b1': ('B', 'PLAYER', still((40, 34))), 'a1': ('A', 'PLAYER', a1),
                          'b3': ('B', 'PLAYER', still((56, 35))), 'a2': ('A', 'PLAYER', still((86, 30))),
                          'b4': ('B', 'PLAYER', still((95, 25))), 'k': ('B', 'GOALKEEPER', still((104, 40)))}, ball)
        seq = sequence(F, 5.7)
        self.assertIsNone(seq.creation)
        self.assertAlmostEqual(getattr(seq, 'lost_at', -1), 3.0, delta=.4)
        early = [n for n in seq.nodes if n['t'] < 2.9]
        self.assertTrue(early)
        self.assertFalse([n for n in early if n['pausable']])
        self.assertFalse([g for g in seq.moments(4) if g['t'] < 2.9])


if __name__ == '__main__':
    unittest.main()
