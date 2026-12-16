"""The match's state and events (fullmatch/gamestate.py) on synthetic matches (tests/intel_synth.py): the event cases
of the Full Match Intelligence spec (part 18): the ball over a touchline and a goal line, touching a line without
crossing it, missing while play goes on, still during play; corner setup and the corner taken; throw-in, goal kick,
free kick, penalty; a goal and its celebration and kick-off; a stoppage and its restart; halftime; a substitution
during a stoppage; an unknown restart; a camera cut without a stoppage. Then the masks and what each analysis counts,
the direction check and the coach's event corrections.

Run:  python -m unittest test_intel_state          (from this directory)
"""
import os
import sys
import types
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from fullmatch import gamestate as gs, halftime as ht, persons  # noqa: E402
import intel_synth as S  # noqa: E402


def match(seconds=120.0, **kw):
    m = S.Match(seconds=seconds, **kw)
    m.team('A')
    m.team('B')
    return m


def state_at(result, t):
    return next((r['state'] for r in result['timeline'] if r['t0'] <= t < r['t1']), None)


def events(result, kind=None):
    """The events, without the kick-off every period starts with (law 8; a synthetic clip starts a period)."""
    return [e for e in result['events'] if (kind is None or e['type'] == kind) and not e.get('periodStart')]


def mask_at(result, t):
    return gs.mask_at(gs.masks(result), [t])[0]


class OutOfPlay(unittest.TestCase):
    def test_touchline_and_throw_in(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_path(m, 55, 60, (40.0, 60.0), (40.0, 69.5))           # out over the near touchline
        S.ball_at(m, 72, 75.4, 40.0, 68.4)                           # placed on the line for the throw
        S.dead(m, 60, 75, 'out_of_play', 'B')
        r, _, _ = S.state_of(m)
        throw = events(r, 'THROW_IN')
        self.assertEqual(len(throw), 1)
        self.assertAlmostEqual(throw[0]['t'], 75.0, delta=.3)
        self.assertEqual(state_at(r, 64.0), 'OUT_OF_PLAY')
        self.assertEqual(state_at(r, 73.0), 'RESTART_PREPARATION')
        self.assertEqual(state_at(r, 90.0), 'IN_PLAY')

    def test_goal_line_and_goal_kick(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_path(m, 56, 60, (95.0, 30.0), (106.5, 30.0))
        S.ball_at(m, 72, 75.4, 100.0, 30.0)                          # in the goal area
        S.dead(m, 60, 75, 'out_of_play', 'B')
        r, _, _ = S.state_of(m)
        self.assertEqual([e['type'] for e in events(r) if e['type'] in gs.RESTARTS], ['GOAL_KICK'])
        self.assertEqual(state_at(r, 64.0), 'OUT_OF_PLAY')

    def test_touching_the_line_is_not_out(self):
        m = match()
        S.live(m, 10, 130)
        S.ball_path(m, 50, 55, (40.0, 60.0), (40.0, 67.9))            # on the line, never wholly over it
        S.ball_path(m, 55, 60, (40.0, 67.9), (45.0, 55.0))
        r, _, _ = S.state_of(m)
        self.assertEqual(state_at(r, 56.0), 'IN_PLAY')
        self.assertFalse([e for e in events(r) if e['type'] in gs.RESTARTS])

    def test_a_missing_ball_is_not_a_stoppage(self):
        m = match()
        S.live(m, 10, 130)
        S.ball_path(m, 20, 40, (30.0, 30.0), (60.0, 40.0))            # the ball seen, then not for 20 s
        r, _, _ = S.state_of(m)
        for t in (45.0, 50.0, 55.0):
            self.assertEqual(state_at(r, t), 'IN_PLAY')
        self.assertFalse(events(r))

    def test_a_still_ball_in_play_is_not_a_stoppage(self):
        m = match()
        S.live(m, 10, 130)
        S.ball_at(m, 50, 55, 60.0, 30.0)                              # still 5 s, players running, not dead
        r, _, _ = S.state_of(m)
        self.assertEqual(state_at(r, 52.0), 'IN_PLAY')
        self.assertFalse(events(r))


class SetPieces(unittest.TestCase):
    def test_corner_setup_and_taken(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 80, 130)
        S.ball_at(m, 70, 80.4, 104.6, .6)
        S.dead(m, 60, 80, 'out_of_play', 'A')
        r, _, _ = S.state_of(m)
        corner = events(r, 'CORNER_KICK')
        self.assertEqual(len(corner), 1)
        self.assertEqual(state_at(r, 75.0), 'RESTART_PREPARATION')
        self.assertEqual(mask_at(r, 75.0), 'SET_PIECE_PREPARATION')    # never an open-play formation
        self.assertEqual(mask_at(r, 84.0), 'SET_PIECE_EXECUTION')      # taken: live, counted for set pieces
        self.assertEqual(mask_at(r, 95.0), 'ACTIVE_OPEN_PLAY')

    def test_free_kick(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_at(m, 70, 75.4, 70.0, 30.0)
        S.dead(m, 60, 75, 'stoppage', 'A')
        r, _, _ = S.state_of(m)
        self.assertEqual(len(events(r, 'FREE_KICK')), 1)
        self.assertEqual(len(events(r, 'FOUL_OR_WHISTLE_STOPPAGE')), 1)

    def test_penalty_kick(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 85, 130)
        S.penalty_setup(m, 78, 85.4, 105.0, 'A')                     # law 14: keeper on the line, taker, the rest out
        S.ball_at(m, 78, 85.4, 94.0, 34.0)
        S.dead(m, 60, 85, 'stoppage', 'A')
        r, _, _ = S.state_of(m)
        self.assertEqual([e['type'] for e in events(r) if e['type'] in gs.RESTARTS], ['PENALTY_KICK'])

    def test_a_still_ball_on_the_penalty_mark_without_the_layout_is_the_painted_mark(self):
        # Bosnia v Qatar 4:49 and 40:46: the painted mark tracked as a still ball during a corner set-up (12 players in
        # the box) was typed a penalty; without law 14's layout it is no placed ball at all
        m = match()
        S.live(m, 10, 60)
        S.live(m, 85, 130)
        S.box_crowd(m, 70, 85.4, 105.0)
        S.ball_at(m, 78, 85.4, 94.0, 34.0)
        S.dead(m, 60, 85, 'stoppage', 'A')
        r, _, _ = S.state_of(m)
        kinds = [e['type'] for e in events(r) if e['type'] in gs.RESTARTS]
        self.assertNotIn('PENALTY_KICK', kinds)
        self.assertEqual(len(kinds), 1)
        self.assertTrue(any('painted mark' in x for x in events(r, kinds[0])[0]['evidence']))

    def test_a_still_ball_in_the_net_is_no_placed_ball(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_at(m, 70, 75.4, 106.5, 34.0)                          # 1.5 m behind the line between the posts
        S.dead(m, 60, 75, 'stoppage', 'A')
        r, _, _ = S.state_of(m)
        kinds = [e['type'] for e in events(r) if e['type'] in gs.RESTARTS]
        self.assertNotIn('GOAL_KICK', kinds)
        self.assertTrue(any('in the net' in x for e in events(r) for x in e['evidence']))

    def test_a_still_ball_behind_the_goal_line_beside_the_goal_is_no_goal_kick(self):
        # a spare ball 6 m behind the line by the post (BAR-RMA 59:26, amateur 32:24: 'goal kicks' from there)
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_at(m, 70, 75.4, 111.0, 37.0)
        S.dead(m, 60, 75, 'out_of_play', 'B')
        r, _, _ = S.state_of(m)
        self.assertNotIn('GOAL_KICK', [e['type'] for e in events(r) if e['type'] in gs.RESTARTS])
        self.assertTrue(any('behind the goal line' in x for e in events(r) for x in e['evidence']))

    def test_unknown_restart_is_not_named(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.dead(m, 60, 75, 'stoppage')                                 # no ball placed: the kind is not seen
        r, _, _ = S.state_of(m)
        kinds = [e['type'] for e in events(r) if e['type'] in gs.RESTARTS]
        self.assertEqual(kinds, ['UNKNOWN_RESTART'])
        self.assertEqual(state_at(r, 65.0), 'OUT_OF_PLAY')             # confirmed by the restart


class KickOffBurst(unittest.TestCase):
    """gs.kick_offs on hand-made features (10 samples a second; a synthetic match cannot tell the rules apart: its
    players jump back to their formation when the layout ends): a still layout - each team in its own half, someone of
    team B on the centre spot - for 10 s, then the visible players' median speed `after` with the teams staying in their
    halves or mixing. Amateur footage seen whole (the Veo match with the amateur-trained detector, 2026-11-14): after a
    kick-off the median speed rises to about 1.8 m/s and never reaches the 2.6 m/s burst."""

    @staticmethod
    def features(after, mixed=False, layout_s=10.0, total_s=40.0, hz=10):
        t = np.arange(0.0, total_s, 1.0/hz)
        n, late = len(t), t >= layout_s
        half = np.where(late & mixed, .5, 1.0)
        F = types.SimpleNamespace(t=t, act=np.where(late, after, .5), spot=np.where(late, 12.0, .4),
                                  spot_team=np.full(n, 'B', dtype=object), nA=np.full(n, 8), nB=np.full(n, 8),
                                  leftA=half, rightA=1.0-half, leftB=1.0-half, rightB=half,
                                  halfA=np.full(n, 3.0), halfB=np.full(n, 3.0), blind=np.zeros(n, bool))
        F.window = lambda t0, t1: np.flatnonzero((t >= t0) & (t <= t1))
        return F

    def test_a_burst(self):
        kicks = gs.kick_offs(self.features(3.0))
        self.assertEqual([(round(k[1]), k[2]) for k in kicks], [(10, 'B')])
        self.assertNotIn('play resumed', kicks[0][3])

    def test_play_resuming_slowly_is_the_kick(self):
        kicks = gs.kick_offs(self.features(1.8))
        self.assertEqual([(round(k[1]), k[2]) for k in kicks], [(10, 'B')])
        self.assertIn('play resumed', kicks[0][3])

    def test_walking_or_standing_after_the_layout_is_no_kick(self):
        for speed in (1.2, .5):                       # no faster than KICK_STILL_MS: the players walk away or stand
            self.assertEqual(gs.kick_offs(self.features(speed, mixed=True)), [], speed)


class Goals(unittest.TestCase):
    def test_goal_celebration_and_kick_off(self):
        m = match(seconds=160.0)
        S.live(m, 10, 70)
        S.ball_path(m, 66, 70, (85.0, 33.0), (104.5, 34.0))           # into the right goal: team A attacks right
        S.live(m, 70, 78, speed=3.5)                                  # celebrating
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 72, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal, kick = events(r, 'GOAL'), [e for e in events(r, 'KICK_OFF') if not e.get('periodStart')]
        self.assertEqual(len(goal), 1)
        self.assertEqual(goal[0]['team'], 'A')
        self.assertAlmostEqual(goal[0]['t'], 69.6, delta=1.0)
        self.assertIsNone(goal[0]['scorer'])                           # never invented
        self.assertEqual(len(kick), 1)
        self.assertEqual(kick[0]['team'], 'B')
        for t in (74.0, 82.0, 95.0):                                   # the celebration is no open play
            self.assertNotEqual(mask_at(r, t), 'ACTIVE_OPEN_PLAY')
        self.assertEqual(mask_at(r, 120.0), 'ACTIVE_OPEN_PLAY')

    def test_a_kick_off_layout_with_no_play_after_it_is_no_kick_off(self):
        m = match(seconds=160.0)
        S.live(m, 10, 70)
        S.ball_path(m, 66, 70, (85.0, 33.0), (104.5, 34.0))
        S.live(m, 70, 78, speed=3.5)
        S.kickoff_layout(m, 88, 160, 'B')                             # the teams stay in their halves, still
        S.dead(m, 72, 160, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        self.assertEqual([e for e in events(r, 'KICK_OFF') if not e.get('periodStart')], [])
        self.assertEqual(events(r, 'GOAL'), [])

    def test_the_goal_time_is_when_the_ball_went_in(self):
        # struck from 25 m at 25 m/s, in the net for three seconds, then picked out: the last sight of it in the goal
        # mouth is 3 s after it went in
        m = match(seconds=160.0)
        S.live(m, 10, 68)
        S.ball_path(m, 66, 68, (60.0, 34.0), (80.0, 34.0))
        S.ball_path(m, 68, 69, (80.0, 34.0), (105.0, 34.0))
        S.ball_path(m, 69, 72, (105.5, 34.5), (105.5, 34.5))
        S.ball_path(m, 72, 73, (105.5, 34.5), (102.0, 34.0))
        S.live(m, 70, 78, speed=3.5)                                  # celebrating
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 72, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal = events(r, 'GOAL')
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 69.0, delta=.25)
        self.assertTrue(any(e.startswith('it went in at about 69 s') for e in goal[0]['evidence']), goal[0]['evidence'])

    def lost(self, m, t0, t1):
        s = m.scene
        s.ball[s.k(t0):s.k(t1)] = np.nan
        s.ball_state[s.k(t0):s.k(t1)] = 0

    def test_a_ball_seen_on_and_off_in_the_net_is_timed_from_its_first_arrival(self):
        # in at 69 s, then seen in the net on and off for six seconds with a lost spell and a short false sighting far
        # away in between (BAR-RMA 63:09 and 89:29, amateur 16:41 / 69:25 / 78:26: version 6 put them 5-9 s late)
        m = match(seconds=160.0)
        S.live(m, 10, 68)
        S.ball_path(m, 66, 68, (60.0, 34.0), (80.0, 34.0))
        S.ball_path(m, 68, 69, (80.0, 34.0), (105.0, 34.0))
        S.ball_at(m, 69, 70, 105.6, 34.4)
        self.lost(m, 70, 71)
        S.ball_at(m, 71, 71.4, 60.0, 10.0)                           # a false sighting, shorter than AWAY_S
        S.ball_at(m, 71.4, 75, 105.4, 34.6)
        S.live(m, 70, 78, speed=3.5)
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 72, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal = events(r, 'GOAL')
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 69.0, delta=.3)

    def test_an_earlier_stay_in_the_goal_mouth_before_play_elsewhere_is_not_the_goal(self):
        # a shot saved on the line at 40 s, the ball cleared and played up the pitch, then the goal at 69 s
        m = match(seconds=160.0)
        S.live(m, 10, 68)
        S.ball_path(m, 38, 40, (80.0, 34.0), (104.8, 34.0))
        S.ball_at(m, 40, 41, 104.0, 33.0)
        S.ball_path(m, 41, 45, (104.0, 33.0), (60.0, 30.0))           # cleared: far from that goal for seconds
        S.ball_path(m, 66, 68, (60.0, 34.0), (80.0, 34.0))
        S.ball_path(m, 68, 69, (80.0, 34.0), (105.0, 34.0))
        S.ball_at(m, 69, 73, 105.5, 34.5)
        S.live(m, 70, 78, speed=3.5)
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 72, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal = events(r, 'GOAL')
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 69.0, delta=.3)

    def test_a_false_ball_away_while_the_players_walk_after_the_goal_does_not_move_the_goal_later(self):
        # in at 69 s; while the players walk a false 'ball' sits 30 m out for 6 s (a spare ball, a painted mark), then a
        # 'ball' is seen in the net again 16 s after the goal, jumping there from nowhere (Bosnia v Qatar own goal 30:46:
        # version 7 put it at that late sighting, 52 s late)
        m = match(seconds=160.0)
        S.live(m, 10, 68)
        S.ball_path(m, 66, 68, (60.0, 34.0), (80.0, 34.0))
        S.ball_path(m, 68, 69, (80.0, 34.0), (105.0, 34.0))
        S.ball_at(m, 69, 71, 105.5, 34.5)
        self.lost(m, 71, 74)
        S.ball_at(m, 74, 80, 75.0, 10.0)
        self.lost(m, 80, 85)
        S.ball_at(m, 85, 86, 105.4, 34.2)
        S.live(m, 70, 88, speed=1.0)                                  # walking back
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 72, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal = events(r, 'GOAL')
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 69.0, delta=.3)

    def test_a_slow_corner_between_a_save_and_the_goal_ends_the_earlier_stay(self):
        # a shot saved on the line at 40 s; a corner taken slowly (the players under play speed throughout), the ball
        # played out to 17 m and crossed back in, the goal at 60 s (Bosnia v Qatar 3-1: version 8's first rule put it at
        # the save, 54 s early)
        m = match(seconds=160.0)
        S.live(m, 10, 38)
        S.ball_path(m, 38, 40, (80.0, 34.0), (104.8, 34.0))
        S.ball_at(m, 40, 41, 104.0, 33.0)
        self.lost(m, 41, 50)
        S.ball_at(m, 50, 55, 104.5, 67.5)                             # at the corner flag
        S.ball_path(m, 55, 56, (104.5, 67.5), (88.0, 50.0))           # played short
        S.ball_at(m, 56, 58.5, 88.0, 50.0)
        S.ball_path(m, 58.5, 60, (88.0, 50.0), (105.0, 34.0))         # crossed in
        S.ball_at(m, 60, 63, 105.5, 34.5)
        S.live(m, 38, 68, speed=1.4)
        S.live(m, 68, 78, speed=3.5)                                  # celebrating
        S.kickoff_layout(m, 88, 100, 'B')
        S.live(m, 100, 160)
        S.dead(m, 63, 99, 'stoppage', 'B')
        r, _, _ = S.state_of(m)
        goal = events(r, 'GOAL')
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 60.0, delta=.3)

    def goal_without_a_kick_off_layout(self, in_net=True):
        # a goal at 69 s, then 55 s of walking with four of team A among team B (no kick-off layout: the teams are not
        # in their halves), the ball still on the centre spot with a team B player at it, play from 125 s
        m = match(seconds=170.0)
        s = m.scene
        S.live(m, 10, 68)
        S.ball_path(m, 66, 68, (60.0, 34.0), (80.0, 34.0))
        if in_net:
            S.ball_path(m, 68, 69, (80.0, 34.0), (105.0, 34.0))
            S.ball_at(m, 69, 72, 105.5, 34.5)
        else:
            S.ball_path(m, 68, 69, (80.0, 34.0), (96.0, 60.0))          # wide, out for a goal kick
        wrong = [i for i, p in enumerate(s.people) if p['team'] == 'A' and p['role'] != 'GOALKEEPER'][:4]
        for k, i in enumerate(wrong):
            s.pos[i][s.k(72):s.k(125)] = [70.0+3*k, 20.0+8*k]
        taker = next(i for i, p in enumerate(s.people) if p['team'] == 'B' and p['role'] != 'GOALKEEPER')
        s.pos[taker][s.k(110):s.k(125)] = [52.5, 34.6]
        S.ball_at(m, 110, 125, 52.5, 34.0)
        S.live(m, 125, 170)
        r, _, _ = S.state_of(m)
        return r

    def test_a_goal_whose_kick_off_layout_is_not_seen_is_found_from_the_restart_at_the_centre(self):
        r = self.goal_without_a_kick_off_layout()
        goal, kick = events(r, 'GOAL'), events(r, 'KICK_OFF')
        self.assertEqual(len(goal), 1)
        self.assertEqual((goal[0]['team'], goal[0].get('route')), ('A', 'restart'))
        self.assertAlmostEqual(goal[0]['t'], 69.0, delta=.3)
        self.assertEqual([(k['team'], k['confidence']) for k in kick], [('B', 'low')])
        self.assertAlmostEqual(kick[0]['t'], 125.0, delta=4.0)
        self.assertNotEqual(mask_at(r, 100.0), 'ACTIVE_OPEN_PLAY')

    def test_a_long_stop_restarted_from_the_centre_without_the_ball_in_a_goal_mouth_is_no_goal(self):
        r = self.goal_without_a_kick_off_layout(in_net=False)
        self.assertEqual(events(r, 'GOAL'), [])
        self.assertEqual(events(r, 'KICK_OFF'), [])

    def penalty_after_a_goal_kick(self, penalty=True, kick=None):
        # the ball in the right goal mouth (a goal kick) at 60 s, the restart at 70 s and 10 s of play (too short for the
        # 'play went on' run), the foul at 80 s; the penalty set 108-115 s and scored, the ball never seen in the net
        m = match(seconds=220.0)
        s = m.scene
        S.live(m, 10, 60)
        S.ball_at(m, 59, 61, 103.0, 34.0)
        S.dead(m, 61, 70, 'stoppage', 'B')
        S.live(m, 70, 80)
        if penalty:
            taker = next(i for i, p in enumerate(s.people) if p['team'] == 'A' and p['role'] != 'GOALKEEPER')
            keeper = next(i for i, p in enumerate(s.people) if p['team'] == 'B' and p['role'] == 'GOALKEEPER')
            runner = next(i for i, p in enumerate(s.people) if p['team'] == 'A' and p['role'] != 'GOALKEEPER' and i != taker)
            s.pos[taker][s.k(108):s.k(115.2)] = [105.0-11.0-3.0, 34.0]      # 3 m behind the mark
            s.pos[keeper][s.k(108):s.k(116)] = [104.5, 34.0]                 # on the goal line
            s.pos[runner][s.k(115.2):s.k(117)] = [97.0, 40.0]                # into the box at the kick: the layout breaks
            waiting = [i for i, p in enumerate(s.people) if p['team'] == 'A' and p['role'] != 'GOALKEEPER' and i not in (taker, runner)][:3]
            for i, place in zip(waiting, ([86.0, 22.0], [86.0, 46.0], [84.0, 34.0])):
                s.pos[i][s.k(100):s.k(130)] = place                          # attackers waiting outside the box and the arc
        if kick is not None:
            # the ball seen: a shot at the keeper at 79.5 s (the foul's attack), on the mark during the slow set-up, in
            # the net from kick+0.6 s
            S.ball_path(m, 78.5, 79.5, (90.0, 34.0), (104.6, 34.0))
            S.ball_at(m, 79.5, 80, 104.6, 34.0)
            S.ball_at(m, 108, kick, 94.0, 34.0)
            S.ball_path(m, kick, kick+.6, (94.0, 34.0), (105.0, 34.0))
            S.ball_at(m, kick+.6, kick+3, 105.5, 34.5)
        S.dead(m, 80, 139, 'stoppage', 'B')
        S.kickoff_layout(m, 130, 140, 'B')
        S.live(m, 140, 220)
        r, _, _ = S.state_of(m)
        return events(r, 'GOAL')

    def test_a_penalty_after_the_ball_was_in_a_goal_mouth_is_the_goal(self):
        goal = self.penalty_after_a_goal_kick()
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 115.0, delta=.3)
        self.assertEqual((goal[0]['team'], goal[0]['timeUncertain']), ('A', False))
        self.assertTrue(any(e.startswith('a penalty at the right goal at about 115 s') for e in goal[0]['evidence']), goal[0]['evidence'])

    def test_the_goal_after_a_penalty_is_not_taken_back_past_its_kick(self):
        # the layout breaks at 115.2 s (a player into the box early), the kick at 121 s, in the net from 121.6 s; the
        # ball sat on the mark (11 m out) through the slow set-up and was at the keeper at 79.5 s: the walk back from the
        # net must not cross the penalty to that shot (amateur 76:38: version 8's first rule put it 46 s early)
        goal = self.penalty_after_a_goal_kick(kick=121.0)
        self.assertEqual(len(goal), 1)
        self.assertAlmostEqual(goal[0]['t'], 121.5, delta=.4)
        self.assertEqual(goal[0]['team'], 'A')

    def test_no_goal_before_the_last_restart_of_play(self):
        goal = self.penalty_after_a_goal_kick(penalty=False)
        self.assertEqual(len(goal), 1)
        self.assertGreater(goal[0]['t'], 70.0, 'the ball in the goal mouth before the restart at 70 s was not the goal')
        self.assertTrue(goal[0]['timeUncertain'])

    def test_ball_near_the_goal_is_not_a_goal(self):
        m = match()
        S.live(m, 10, 130)
        S.ball_path(m, 50, 54, (90.0, 34.0), (104.0, 34.0))           # at the goal mouth, play goes on
        S.ball_path(m, 54, 60, (104.0, 34.0), (80.0, 40.0))
        r, _, _ = S.state_of(m)
        self.assertFalse(events(r, 'GOAL'))


class Halftime(unittest.TestCase):
    def test_halftime_interval_and_masks(self):
        m = match(seconds=200.0, halftime=(90.0, 110.0))
        S.live(m, 10, 90)
        S.live(m, 110, 210)
        data, index = m.build()
        settings = dict(ht.defaults(index), mode='break', firstHalfEnd=90.0, secondHalfStart=110.0)   # the break shown
        r, _, _ = S.state_of(m, settings)
        self.assertEqual(state_at(r, 100.0), 'HALFTIME')
        self.assertEqual(mask_at(r, 100.0), 'HALFTIME')
        names = gs.mask_at(gs.masks(r), [50.0, 100.0, 150.0])
        self.assertEqual(gs.eligible(names, 'open_play').tolist(), [True, False, True])
        self.assertEqual(gs.eligible(names, 'movement').tolist(), [True, False, True])

    def test_wrong_direction_setting_is_reported(self):
        m = match(seconds=120.0)
        S.kickoff_layout(m, 10, 20, 'A')
        S.live(m, 21, 120)
        data, index = m.build()
        right = ht.defaults(index)
        wrong = dict(right, teamAFirstHalf='left' if right['teamAFirstHalf'] == 'right' else 'right')
        ok, _, _ = S.state_of(m, right)
        bad, _, _ = S.state_of(m, wrong)
        self.assertEqual((ok['directionCheck']['agree'], ok['directionCheck']['disagree']), (1, 0))
        self.assertEqual(bad['directionCheck']['disagree'], 1)
        self.assertIn('note', bad['directionCheck'])


class KickOffTime(unittest.TestCase):
    def test_the_kick_off_is_timed_by_the_ball_leaving_the_centre_spot(self):
        # the ball still on the spot, kicked at 30 s; the players only speed up 4 s later (BAR-RMA 42:17: the burst came
        # 5 s after the kick)
        m = match(seconds=120.0)
        S.kickoff_layout(m, 10, 34, 'A')
        S.ball_at(m, 12, 30, S.L/2, S.W/2)
        S.ball_path(m, 30, 33, (S.L/2, S.W/2), (S.L/2-15.0, S.W/2+5.0))
        S.live(m, 34, 120)
        r, _, _ = S.state_of(m)
        kos = [e for e in r['events'] if e['type'] == 'KICK_OFF']
        self.assertEqual(len(kos), 1)
        self.assertLess(abs(kos[0]['t']-30.2), .6, kos[0])
        self.assertIn('the ball seen leaving the centre spot', '; '.join(kos[0]['evidence']))
        without = match(seconds=120.0)
        S.kickoff_layout(without, 10, 34, 'A')
        S.live(without, 34, 120)
        r2, _, _ = S.state_of(without)
        self.assertGreater([e for e in r2['events'] if e['type'] == 'KICK_OFF'][0]['t'], 33.0, 'no ball seen: the burst')


class RecordingBoundaries(unittest.TestCase):
    def test_a_recording_that_joins_play_in_progress_invents_no_kick_off(self):
        # the clip starts in a goalmouth scramble (Bosnia v Qatar starts ~2.5 min into the match): no kick-off layout in
        # its first seconds, so no period kick-off is added and the match minute there is not known
        m = match(seconds=120.0)
        S.box_crowd(m, 0, 40, S.L, n=16)
        S.live(m, 0, 140)              # to the clip's end (its samples run 10-130 s)
        r, _, _ = S.state_of(m)
        self.assertEqual([e for e in r['events'] if e['type'] == 'KICK_OFF' and e.get('periodStart')], [])
        self.assertEqual(r['recording']['joinedInProgress'], [0])
        self.assertTrue(r['recording']['endsInPlay'], 'the players still running at its end')

    def test_a_recording_from_the_kick_off_keeps_the_period_kick_off(self):
        m = match(seconds=120.0)
        S.live(m, 10, 100)
        r, _, _ = S.state_of(m)
        self.assertEqual(len([e for e in r['events'] if e['type'] == 'KICK_OFF' and e.get('periodStart')]), 1)
        self.assertEqual(r['recording'], {'joinedInProgress': [], 'endsInPlay': False})


class Substitution(unittest.TestCase):
    def test_substitution_during_a_stoppage(self):
        m = S.Match(seconds=200.0)
        a = m.team('A')
        m.team('B')
        s = m.scene
        S.live(m, 10, 100)
        S.live(m, 125, 200)
        rm = a['RM']
        s.pos[rm][s.k(100.0):s.k(110.0)] = [55.0, 66.0]               # walks off by the halfway line
        s.hide(rm, 110.0, 1e9)
        new = m.person('A', 54.0, 66.5, 114.0, 120.0)                 # comes on there
        s.pos[new][s.k(120.0):] = s.pos[a['RCM']][s.k(120.0):]+np.array([2.0, 15.0])
        S.dead(m, 100, 124, 'stoppage', 'A')
        data, index = m.build()
        auto = persons.build_from(index, data, m.galleries(data), {})
        people = persons.resolve(auto, [])
        r, _, _ = S.state_of(m, people=people, places=people['places'])
        subs = events(r, 'SUBSTITUTION')
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]['team'], 'A')
        self.assertNotEqual(subs[0]['outPerson'], subs[0]['inPerson'])
        self.assertEqual(subs[0]['confidence'], 'low')                  # a candidate for the coach

    def test_an_anonymous_track_never_makes_a_substitution(self):
        # the same scene, the player coming on an anonymous per-track person (soccer/moments/data.py)
        m = S.Match(seconds=200.0)
        a = m.team('A')
        m.team('B')
        s = m.scene
        S.live(m, 10, 100)
        S.live(m, 125, 200)
        rm = a['RM']
        s.pos[rm][s.k(100.0):s.k(110.0)] = [55.0, 66.0]
        s.hide(rm, 110.0, 1e9)
        new = m.person('A', 54.0, 66.5, 114.0, 120.0)
        s.pos[new][s.k(120.0):] = s.pos[a['RCM']][s.k(120.0):]+np.array([2.0, 15.0])
        S.dead(m, 100, 124, 'stoppage', 'A')
        from fullmatch import gamestate, halftime as ht
        data, index = m.build()
        data.people[new]['anonymous'] = True
        auto = persons.build_from(index, data, m.galleries(data), {})
        people = persons.resolve(auto, [])
        settings = ht.defaults(index)
        ht.apply_to_data(data, index, settings)
        possession = {'deadSpells': sorted(getattr(m, 'spells', []), key=lambda s: s['t0'])}
        r = gamestate.analyse(data, possession, settings, index, people=people, places=people['places'])
        self.assertEqual(events(r, 'SUBSTITUTION'), [])
        data.people[new].pop('anonymous')
        r = gamestate.analyse(data, possession, settings, index, people=people, places=people['places'])
        self.assertEqual(len(events(r, 'SUBSTITUTION')), 1, 'the same person, not anonymous: the substitution')


class HydrationBreak(unittest.TestCase):
    def scene(self):
        # play, a stoppage with a hydration break in it (a player walks off by the halfway line and another comes on there:
        # the substitution pattern players walking to and from the benches make), play again
        m = S.Match(seconds=200.0)
        a = m.team('A')
        m.team('B')
        s = m.scene
        S.live(m, 10, 90)
        S.live(m, 125, 200)
        rm = a['RM']
        s.pos[rm][s.k(95.0):s.k(105.0)] = [55.0, 66.0]
        s.hide(rm, 105.0, 1e9)
        new = m.person('A', 54.0, 66.5, 110.0, 118.0)
        s.pos[new][s.k(118.0):] = s.pos[a['RCM']][s.k(118.0):]+np.array([2.0, 15.0])
        S.dead(m, 90, 124, 'stoppage', 'A')
        return m

    def test_the_break_is_its_own_state_and_no_analysis_counts_it(self):
        m = self.scene()
        data, index = m.build()
        auto = persons.build_from(index, data, m.galleries(data), {})
        people = persons.resolve(auto, [])
        plain, _, _ = S.state_of(m, people=people, places=people['places'])
        self.assertEqual(len(events(plain, 'SUBSTITUTION')), 1, 'without the break: one substitution candidate')
        self.assertNotIn('HYDRATION_BREAK', plain['stats']['share'])
        r, _, _ = S.state_of(m, dict(ht.defaults(index), hydration=[[92.0, 122.0]]), people=people, places=people['places'])
        self.assertEqual(state_at(r, 100.0), 'HYDRATION_BREAK')
        row = next(x for x in r['timeline'] if x['state'] == 'HYDRATION_BREAK')
        self.assertEqual((row['t0'], row['t1'], row['confidence'], row['review']), (92.0, 122.0, 'high', False))
        self.assertEqual((state_at(r, 50.0), state_at(r, 150.0)), ('IN_PLAY', 'IN_PLAY'))
        self.assertEqual(mask_at(r, 100.0), 'HYDRATION_BREAK')
        names = gs.mask_at(gs.masks(r), [50.0, 100.0, 150.0])
        for kind in gs.ELIGIBLE:
            self.assertFalse(gs.eligible(names, kind)[1], kind)
        self.assertEqual(gs.eligible(names, 'open_play').tolist(), [True, False, True])
        self.assertEqual([e['type'] for e in r['events'] if 92.0 < e['t'] < 122.0], [], 'nothing in the break is an event')
        self.assertEqual(events(r, 'SUBSTITUTION'), [])
        self.assertAlmostEqual(r['stats']['share']['HYDRATION_BREAK'], 30.0/r['stats']['seconds'], places=2)
        self.assertNotIn('HYDRATION_BREAK', gs.ELIGIBLE['movement'])

    def test_a_break_between_samples_is_one_interval_with_nothing_past_its_edges(self):
        # edges between two samples (the 5 Hz samples here, any edge at 59.94 fps): the gap is closed at the edge, so the
        # break is one row and the rows next to it start and end there (before: a 0.1 s piece of the break after its end)
        m = self.scene()
        data, index = m.build()
        r, _, _ = S.state_of(m, dict(ht.defaults(index), hydration=[[92.1, 121.9]]))
        rows = [x for x in r['timeline'] if x['state'] == 'HYDRATION_BREAK']
        self.assertEqual([(x['t0'], x['t1']) for x in rows], [(92.1, 121.9)])
        i = r['timeline'].index(rows[0])
        self.assertEqual((r['timeline'][i-1]['t1'], r['timeline'][i+1]['t0']), (92.1, 121.9))
        for x, y in zip(r['timeline'], r['timeline'][1:]):
            self.assertLessEqual(x['t1'], y['t0'])
        self.assertNotEqual(state_at(r, 121.95), 'HYDRATION_BREAK')
        self.assertAlmostEqual(r['stats']['byState']['HYDRATION_BREAK'], 29.8, places=1)


class Camera(unittest.TestCase):
    def test_a_camera_cut_is_not_a_stoppage(self):
        m = match()
        S.live(m, 10, 130)
        for pid in range(len(m.scene.people)):
            m.scene.hide(pid, 60.0, 65.0)                              # no picture of the pitch for 5 s, no dead spell
        r, _, _ = S.state_of(m)
        self.assertEqual(state_at(r, 62.0), 'UNKNOWN')
        self.assertFalse([e for e in events(r) if e['type'] in gs.RESTARTS])

    def test_stoppage_without_restart_is_only_possible(self):
        m = match()
        S.live(m, 10, 60)
        S.dead(m, 60, 75, 'stoppage')                                   # dead, but nobody speeds up after it
        r, _, _ = S.state_of(m)
        self.assertEqual(state_at(r, 65.0), 'POSSIBLE_STOPPAGE')
        self.assertEqual(mask_at(r, 65.0), 'UNKNOWN')


class Corrections(unittest.TestCase):
    def test_confirm_retype_move_remove_add_state(self):
        m = match()
        S.live(m, 10, 60)
        S.live(m, 75, 130)
        S.ball_at(m, 70, 75.4, 70.0, 30.0)
        S.dead(m, 60, 75, 'stoppage', 'A')
        r, _, _ = S.state_of(m)
        fk = events(r, 'FREE_KICK')[0]
        items = [{'kind': 'retype', 'id': fk['id'], 'type': 'THROW_IN'},
                 {'kind': 'move', 'id': fk['id'], 't': 74.0},
                 {'kind': 'add', 'event': {'id': 'user-1', 'type': 'GOAL', 't': 100.0, 't0': 100.0, 't1': 100.0,
                                           'team': 'B', 'confidence': 'confirmed', 'evidence': ['added by you'],
                                           'source': 'you'}},
                 {'kind': 'state', 't0': 100.0, 't1': 110.0, 'state': 'OUT_OF_PLAY'}]
        out = gs.apply_corrections(r, items)
        e = next(x for x in out['events'] if x['id'] == fk['id'])
        self.assertEqual((e['type'], e['t'], e['status']), ('THROW_IN', 74.0, 'confirmed'))
        self.assertIn('user-1', {x['id'] for x in out['events']})
        self.assertEqual(state_at(out, 105.0), 'OUT_OF_PLAY')
        gone = gs.apply_corrections(r, [{'kind': 'remove', 'id': fk['id']}])
        self.assertEqual(next(x for x in gone['events'] if x['id'] == fk['id'])['status'], 'removed')
        self.assertNotIn('FREE_KICK', gone['stats']['events'])
        nothing = gs.apply_corrections(r, [])
        self.assertEqual(len(nothing['events']), len(r['events']))      # the automatic result is never lost


class TheGoalIsTheBallInTheNet(unittest.TestCase):
    """The goal's time (gamestate._net_visit): the last visit of the ball to the goal mouth that showed it in the net, not
    an earlier visit that only came to the line (PSG v Bayern 22:48 and 31:58: a back pass to the keeper and a saved shot,
    slow play between them and the goal, were taken for the goals of 24:06 and 32:36)."""

    class F:
        W = 68.0

        def __init__(self, rows):
            self.t = np.array([r[0] for r in rows], float)
            self.ball = [np.array(r[1], float) for r in rows]
            self.ball_ok = np.ones(len(rows), bool)

        def window(self, a, b):
            return [i for i in range(len(self.t)) if a <= self.t[i] <= b]

    def _walk(self, net_later):
        # the goal at x = 0: front(i) is the ball's distance in front of that line
        rows = [(0.0+.2*i, (1.0, 34.0)) for i in range(6)]                       # a save at the line, t 0-1
        rows += [(1.2+.2*i, (25.0, 34.0)) for i in range(20)]                    # play away from the goal, 4 s
        rows += [(5.2+.2*i, (1.2 if i < 2 or not net_later else -.8, 33.0)) for i in range(6)]
        F = self.F(rows)
        stay = [i for i, r in enumerate(rows) if r[1][0] < 5.0]
        return gs._net_visit(F, stay, lambda i: float(F.ball[i][0]))

    def test_the_visit_with_the_ball_in_the_net_is_the_goal(self):
        self.assertAlmostEqual(self._walk(True), 5.2, places=3)

    def test_no_ball_seen_in_the_net_leaves_the_old_rule(self):
        self.assertIsNone(self._walk(False))

    def test_of_two_visits_in_the_net_the_last_one_the_ball_was_seen_reaching(self):
        # a shot over the bar projected into the net at 1-2 s, play away, then the goal at 6 s: both reached by a flight
        rows = [(.2*i, (20.0-3.55*i, 34.0)) for i in range(5)]                    # the first shot, 0-0.8 s
        rows += [(1.0+.2*i, (1.0 if i != 2 else -.8, 34.0)) for i in range(6)]   # over the bar: 'in the net' once
        rows += [(2.2+.2*i, (25.0, 34.0)) for i in range(15)]                    # play away, 2.2-5.0 s
        rows += [(5.2+.2*i, (20.0-3.55*i, 34.0)) for i in range(4)]              # the goal's shot, 5.2-5.8 s
        rows += [(6.0+.2*i, (1.2 if i < 2 else -.8, 33.0)) for i in range(6)]
        F = self.F(rows)
        stay = [i for i, r in enumerate(rows) if r[1][0] < 5.0]
        self.assertAlmostEqual(gs._net_visit(F, stay, lambda i: float(F.ball[i][0])), 6.0, places=3)


if __name__ == '__main__':
    unittest.main()
