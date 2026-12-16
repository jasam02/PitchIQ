"""Goal Analysis V3, the sequence engine (soccer/moments/goal_sequence.py), on hand-made frames: who has the ball (in the
image, through a challenge), the ball actions and their evidence tiers (a pass, an interception and a pass that ran past
its target, a challenge, a ball that got away, a change out of sight, a defender's contest that did not win the ball, a
carry that beat a defender against a sideways one that did not), the goal's strike read on the frames (a saved shot is
not a goal), and the judged sequence: an early mistake does not hide the later actions, the moments are distinct and in
time order, the finish is kept, an unseen change is never paused on, the report repeats no sentence, anonymous players
get no invented identity and no text guesses anyone's gender. The Dec 2 'questions' clip (BAR-RMA 89:17-89:29): a
0.3 s jump of the ball track to another object is not the ball (no 50 m 'through ball' of a 17 m pass), a ball rolling
past a player untouched is not his (a struck one is), a short pass behind a running team-mate is the passer's loss,
and a counter-attack's quick run in transition that the first pass found is a key moment of its own.

Frames are built at 15 a second from pitch positions with a simple camera (image x = 100 + 33 x, y = 300 + 33 y, every
player 60 px tall, about 1.8 m), so the ball at a player's feet in the image is the ball at his feet on the pitch.

Run:  python -m unittest test_goal_sequence          (from this directory)
"""
import os
import re
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from soccer.moments import goal_sequence as gq  # noqa: E402

HZ = 15.0


class Data:
    """The match data the engine reads: the pitch, the directions (A attacks towards x = 105), people by index."""
    length, width, fps = 105.0, 68.0, 25.0
    meta = {'videoSize': [1920, 1080]}
    index_of = {}
    people = []

    def sample_at(self, t):
        return 0

    def direction(self, team, s):
        return 1 if team == 'A' else -1


class Goal:
    def __init__(self, team='A', strike=None, kind='open_play'):
        self.team, self.conceding, self.kind = team, ('B' if team == 'A' else 'A'), kind
        self.t_strike, self.t_in = strike, (strike or 20.0)+.5
        self.t = self.t_in

    @property
    def t_end(self):
        return self.t_strike if self.t_strike is not None else self.t_in


def img(x, y):
    return 100.0+33.0*x, 300.0+33.0*y


def frames(t0, t1, players, ball):
    """A Frames from players {key: (team, role, f(t) -> (x, y) or None)} and ball f(t) -> (x, y) or None (not seen)."""
    F = gq.Frames.__new__(gq.Frames)
    F.data, F.t0, F.t1, F.size, F.source = Data(), t0, t1, (1920, 1080), 'test'
    ts = np.arange(t0, t1+1e-9, 1.0/HZ)
    F.t = ts
    F.people, n = [], len(ts)
    F.ball, F.ball_img, F.ball_ms = np.full((n, 2), np.nan), np.full((n, 2), np.nan), np.full(n, np.nan)
    F.ball_seen = np.zeros(n, bool)
    for k, t in enumerate(ts):
        row = []
        for key, (team, role, f) in players.items():
            p = f(t)
            if p is None:
                continue
            ix, iy = img(*p)
            row.append({'key': key, 'pid': None, 'team': team, 'role': role, 'x': float(p[0]), 'y': float(p[1]),
                        'box': (ix-12.0, iy-60.0, 24.0, 60.0), 'idConf': .9})
        F.people.append(row)
        b = ball(t)
        if b is not None:
            F.ball_seen[k] = True
            F.ball[k] = b
            F.ball_img[k] = img(*b)
    F._speeds()
    F.tracks = F._tracks()
    return F


def lerp(a, b, t0, t1):
    """Moving from a (at t0) to b (at t1), still before and after."""
    def f(t):
        u = min(1.0, max(0.0, (t-t0)/(t1-t0)))
        return (a[0]+(b[0]-a[0])*u, a[1]+(b[1]-a[1])*u)
    return f


def still(p):
    return lambda t: p


def run_actions(F, team='A', strike=None):
    geo = gq.Geo(F.data, 0.0, team)
    hold = gq.holders(F)
    sp = gq.spells(F, hold)
    return gq.actions(F, sp, hold, geo, strike_t=strike, scoring=team), sp


def kinds(ev):
    return [e['kind'] for e in ev if e['kind'] != 'carry']


class WhoHasTheBall(unittest.TestCase):
    def test_the_ball_at_a_players_feet_in_the_image(self):
        F = frames(0, 1, {'a1': ('A', 'PLAYER', still((50, 30))), 'b1': ('B', 'PLAYER', still((53, 30)))}, still((50.2, 30.1)))
        hold = gq.holders(F)
        self.assertTrue(all(h[0] == 'a1' for h in hold))

    def test_a_challenge_does_not_move_the_ball_until_the_defender_is_clearly_nearer(self):
        # the attacker carries on with a defender alongside; for a moment the defender is a little nearer the ball
        att = lerp((40, 30), (50, 30), 0, 2)
        dfn = lambda t: (att(t)[0]+.4, 30.9)                                     # noqa: E731
        ball = lambda t: (att(t)[0]+.25, 30.38 if 1.0 <= t <= 1.2 else 30.1)     # noqa: E731
        F = frames(0, 2, {'a1': ('A', 'PLAYER', att), 'b1': ('B', 'PLAYER', dfn)}, ball)
        hold = gq.holders(F)
        self.assertEqual({h[0] for h in hold}, {'a1'})


class BallActions(unittest.TestCase):
    def test_a_pass_seen_all_the_way_is_observed(self):
        ball = lambda t: (40+(t-1.0)*12.0, 30) if 1.0 <= t <= 2.0 else ((40, 30) if t < 1.0 else (52.3, 30))   # noqa: E731
        F = frames(0, 3, {'a1': ('A', 'PLAYER', still((40, 30))), 'a2': ('A', 'PLAYER', still((52, 30))),
                          'b1': ('B', 'PLAYER', still((46, 40)))}, ball)
        ev, _ = run_actions(F)
        p = [e for e in ev if e['kind'] == 'pass']
        self.assertEqual(len(p), 1)
        self.assertEqual((p[0]['actor'], p[0]['receiver'], p[0]['tier']), ('a1', 'a2', 'observed'))

    def test_an_interception_and_a_pass_that_ran_past_its_target(self):
        # a1 passes to a2; the ball runs past a2's feet at speed and b1, behind a2, takes it
        ball = lambda t: (40+(t-1.0)*14.0, 30) if 1.0 <= t <= 2.0 else ((40, 30) if t < 1.0 else (54.2, 30))   # noqa: E731
        F = frames(0, 3, {'a1': ('A', 'PLAYER', still((40, 30))), 'a2': ('A', 'PLAYER', still((49, 30.3))),
                          'b1': ('B', 'PLAYER', still((54, 30)))}, ball)
        ev, _ = run_actions(F, team='B')
        e = next(e for e in ev if e['kind'] == 'interception')
        self.assertEqual((e['actor'], e['opponent'], e['team']), ('b1', 'a1', 'B'))
        self.assertEqual(e['facts'].get('ranPast'), 'a2')

    def test_a_challenge_is_not_a_loose_ball(self):
        ball = lambda t: (50, 30) if t < 1.0 else (50.6, 30.4)                    # noqa: E731
        F = frames(0, 2, {'a1': ('A', 'PLAYER', lambda t: (49.8, 30) if t < 1.0 else (49.0, 29.5)),
                          'b1': ('B', 'PLAYER', lambda t: (51.6, 30.4) if t < 1.0 else (50.7, 30.4))}, ball)
        ev, _ = run_actions(F, team='B')
        self.assertIn('challenge', kinds(ev))
        self.assertNotIn('loose', kinds(ev))

    def test_a_ball_that_got_away_with_nobody_near(self):
        # a1 has it, the ball rolls slowly away from him with no opponent near, lies free, then b1 arrives
        def ball(t):
            if t < 1.0:
                return (50.2, 30)
            return (50.2+min(t-1.0, 1.0)*3.5, 30)
        F = frames(0, 4, {'a1': ('A', 'PLAYER', still((50, 30))),
                          'b1': ('B', 'PLAYER', lerp((62, 36), (53.8, 30.2), 0, 3.3))}, ball)
        ev, _ = run_actions(F, team='B')
        e = next(e for e in ev if e['kind'] == 'loose')
        self.assertEqual(e['facts'].get('how'), 'got_away')

    def test_a_change_out_of_sight_is_ambiguous(self):
        ball = lambda t: (50, 30) if t < .6 else ((70.2, 20) if t > 2.6 else None)     # noqa: E731
        F = frames(0, 3, {'a1': ('A', 'PLAYER', still((49.8, 30))), 'b1': ('B', 'PLAYER', still((70, 20)))}, ball)
        ev, _ = run_actions(F, team='B')
        e = next(e for e in ev if e['team'] == 'B' and e['kind'] != 'carry')
        self.assertEqual((e['kind'], e['tier']), ('change', 'ambiguous'))

    def test_a_defender_at_the_ball_for_a_moment_is_a_contest_not_a_turnover(self):
        att = lerp((40, 30), (52, 30), 0, 3)
        dfn = lambda t: (att(t)[0]+.6, 30.8)                                     # noqa: E731

        def ball(t):
            if 1.4 <= t <= 1.7:
                return (att(t)[0]+.6, 30.75)                                     # at the defender's feet
            if 1.7 < t < 2.0:
                return None
            return (att(t)[0]+.2, 30.0)
        F = frames(0, 3, {'a1': ('A', 'PLAYER', att), 'b1': ('B', 'PLAYER', dfn)}, ball)
        ev, _ = run_actions(F)
        self.assertIn('contest', kinds(ev))
        self.assertFalse([e for e in ev if e['kind'] in gq.TURNOVERS])

    def test_a_carry_past_a_goal_side_defender_beats_him_a_sideways_one_does_not(self):
        F = frames(0, 3, {'a1': ('A', 'PLAYER', lerp((40, 30), (55, 31), 0, 3)), 'b1': ('B', 'PLAYER', still((47, 31.5)))},
                   lambda t: (lerp((40, 30), (55, 31), 0, 3)(t)[0]+.3, lerp((40, 30), (55, 31), 0, 3)(t)[1]))
        ev, _ = run_actions(F)
        c = next(e for e in ev if e['kind'] == 'carry')
        self.assertEqual(c['facts']['passed'], ['b1'])
        side = lerp((50, 20), (50.5, 40), 0, 3)
        G = frames(0, 3, {'a1': ('A', 'PLAYER', side), 'b1': ('B', 'PLAYER', still((53, 30)))},
                   lambda t: (side(t)[0]+.3, side(t)[1]))
        c = next(e for e in run_actions(G)[0] if e['kind'] == 'carry')
        self.assertEqual(c['facts']['passed'], [])


class RunsAndCarries(unittest.TestCase):
    """What is measured of a player's movement is what the tracking can support: start to end (the summed frame steps
    add the tracking's jitter), never faster than a player runs, never across a jump of the track."""

    def _sequence(self, runner, carrier=None):
        # a1 keeps the ball still while a2 moves; B defends far away (so a2 runs into space)
        keep = carrier or still((50, 30))
        F = frames(0, 6, {'a1': ('A', 'PLAYER', keep), 'a2': ('A', 'PLAYER', runner), 'b1': ('B', 'PLAYER', still((90, 20)))},
                   lambda t: (keep(t)[0]+.3, keep(t)[1]))
        return gq.Sequence(Data(), None, Goal('A', strike=6.0), 0.0, 6.0, frames=F, strike=6.0)

    def test_a_jittery_run_is_measured_start_to_end(self):
        base = lerp((55, 48), (73, 48), 1.0, 4.0)                                 # 18 m in 3 s: 6 m/s

        def runner(t):
            x, y = base(t)
            return (x, y+(.45 if int(round(t*HZ)) % 2 else -.45))                # +-0.45 m of jitter every frame
        runs = [r for r in self._sequence(runner).runs if r['key'] == 'a2']
        self.assertEqual(len(runs), 1)
        self.assertGreater(runs[0]['speedMs'], 4.5)
        self.assertLess(runs[0]['speedMs'], 7.5)                                  # the summed steps would say about 14

    def test_a_track_that_jumps_is_not_a_run(self):
        # a2 stands still, then the track jumps 20 m towards goal (another player's position, a re-registration)
        runs = self._sequence(lambda t: (55, 48) if t < 3.0 else (75, 48)).runs
        self.assertFalse([r for r in runs if r['key'] == 'a2'])

    def test_a_one_frame_spike_does_not_spoil_a_run(self):
        base = lerp((55, 48), (73, 48), 1.0, 4.0)
        runner = lambda t: (base(t)[0]+9.0, 48) if int(round(t*HZ)) == 37 else base(t)   # noqa: E731  (one frame)
        runs = [r for r in self._sequence(runner).runs if r['key'] == 'a2']
        self.assertEqual(len(runs), 1)
        self.assertLess(runs[0]['speedMs'], 7.5)

    def test_a_carry_faster_than_a_player_runs_is_not_measured(self):
        # a1 has the ball throughout, but the track jumps 25 m in 2.2 s: kept, how far not said
        F = frames(0, 2.2, {'a1': ('A', 'PLAYER', lambda t: (40, 30) if t < 1.1 else (65, 30)),
                            'b1': ('B', 'PLAYER', still((90, 20)))},
                   lambda t: ((40.3, 30) if t < 1.1 else (65.3, 30)))
        c = next(e for e in run_actions(F)[0] if e['kind'] == 'carry')
        self.assertTrue(c['facts'].get('unsteady'))
        self.assertIsNone(c['facts']['metres'])


class GoalTiming(unittest.TestCase):
    def _shot(self, keeper_after):
        def ball(t):
            if t < 2.0:
                return (85.2, 34)
            if t < 2.8:
                return (85.2+(t-2.0)*22.0, 34)                                   # struck at 22 m/s towards x = 105
            return (103.3, 34) if keeper_after else (104.6, 34.2)
        players = {'a9': ('A', 'PLAYER', still((85, 34)))}
        if keeper_after:
            players['k'] = ('B', 'GOALKEEPER', still((103.3, 34)))
        return frames(0, 6, players, ball)

    def test_the_strike_of_a_goal(self):
        F = self._shot(False)
        sp = gq.spells(F, gq.holders(F))
        st = gq.goal_timing(F, sp, gq.Geo(F.data, 0, 'A'), 'A', 0, 6)
        self.assertIsNotNone(st)
        self.assertAlmostEqual(st, 2.0, delta=.15)

    def test_a_strike_out_of_sight_is_placed_where_the_shooter_was(self):
        # a9 runs on at 5 m/s with the ball, seen at the feet until t = 2.0, strikes it at t = 2.6 (out of sight) at
        # 25 m/s; the ball is next seen in flight at t = 3.0
        run = lerp((70, 34), (85, 34), 0, 3)

        def ball(t):
            if t <= 2.0:
                return (run(t)[0]+.3, 34)
            if t < 3.0:
                return None
            return (min(104.8, 83.3+(t-2.6)*25.0), 34)
        F = frames(0, 6, {'a9': ('A', 'PLAYER', run)}, ball)
        sp = gq.spells(F, gq.holders(F))
        st = gq.goal_timing(F, sp, gq.Geo(F.data, 0, 'A'), 'A', 0, 6)
        self.assertIsNotNone(st)
        self.assertAlmostEqual(st, 2.6, delta=.15)                               # not 2.0, the last frame it was seen

    def test_a_saved_shot_is_not_a_goal(self):
        F = self._shot(True)
        sp = gq.spells(F, gq.holders(F))
        self.assertIsNone(gq.goal_timing(F, sp, gq.Geo(F.data, 0, 'A'), 'A', 0, 6))


def scenario():
    """B loses the ball with a pass that runs past its target; A intercepts, carries 18 m past a defender with nobody else
    goal-side, a team-mate runs into space, and A scores."""
    def ball(t):
        if t < 1.0:
            return (60, 30)
        if t <= 1.8:
            return (60-(t-1.0)*14.0, 30)                     # B's pass towards x = 0 (B attacks left)
        if t < 2.0:
            return (48.7, 30)
        if t <= 5.0:
            return (lerp((48.5, 30), (66.5, 31), 2.0, 5.0)(t)[0]+.3, lerp((48.5, 30), (66.5, 31), 2.0, 5.0)(t)[1])
        if t <= 5.6:
            return (66.8+(t-5.0)*25.0, 31.5)                 # the strike
        return (104.8, 33.5)
    att = lambda t: (48.6, 30) if t < 2.0 else lerp((48.5, 30), (66.5, 31), 2.0, 5.0)(t)    # noqa: E731
    players = {
        'b1': ('B', 'PLAYER', still((60.2, 30))),            # the passer
        'b2': ('B', 'PLAYER', still((51.5, 30.3))),          # the receiver the ball ran past
        'a1': ('A', 'PLAYER', att),                          # the interceptor and carrier
        'b3': ('B', 'PLAYER', lerp((55, 31.5), (58, 31.5), 2.0, 5.0)),    # goal-side at the start, beaten
        'b4': ('B', 'PLAYER', lerp((45, 40), (60, 38), 2.0, 5.0)),        # chasing back
        'a2': ('A', 'PLAYER', lerp((45, 50), (62, 48), 2.0, 4.5)),        # a run into space
        'k': ('B', 'GOALKEEPER', still((103, 34))),
    }
    F = frames(0, 7, players, ball)
    names = {'a1': 'A-07', 'a2': 'a Team A player', 'b1': 'B-04', 'b2': 'B-08', 'b3': 'a Team B player', 'b4': 'B-05'}
    seq = gq.Sequence(Data(), None, Goal('A', strike=5.0), 0.0, 5.0, name=lambda k: names.get(k, 'a player'),
                      team_word=lambda t: f'Team {t}', frames=F, strike=5.0)
    seq.build()
    return seq


class TheSequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seq = scenario()
        cls.chosen = cls.seq.moments(4)
        cls.sec = cls.seq.sections(cls.chosen, 'intermediate', gq.POINTERS)

    def test_the_whole_chain_is_read_not_only_the_first_mistake(self):
        kinds = {n['kind'] for n in self.seq.nodes}
        self.assertIn('pass_not_received', kinds)          # how it started (the conceding team's error)
        self.assertIn('interception_won', kinds)           # the scoring team's good action at the same event
        self.assertIn('carry_forward', kinds)              # what happened after it
        self.assertIn('finish', kinds)
        phases = {n['phase'] for n in self.seq.nodes}
        self.assertTrue({'creation', 'finish'} <= phases)
        self.assertTrue({'decisive', 'development'} & phases)

    def test_a_pass_that_ran_past_its_target_is_not_told_to_be_firmer(self):
        # COA-13: 'A softer pass, or a first touch that kills the ball' beside the pointer 'Pass firmly to your team-mate's
        # feet' (amateur 69:08)
        node = next(n for n in self.seq.nodes if n['kind'] == 'pass_not_received')
        self.assertEqual(node['pointer'], 'execution_soft')
        from soccer.moments import goal_review as gr
        for text in gr.POINTERS['execution_soft'].values():
            self.assertNotIn('firm', text.lower())
        self.assertIn('firmly', gr.POINTERS['execution']['development'], 'a pass that fell short is still told to be firmer')

    def test_the_moments_are_distinct_in_time_order_and_keep_the_finish(self):
        ts = [g['t'] for g in self.chosen]
        self.assertEqual(ts, sorted(ts))
        self.assertGreaterEqual(len(self.chosen), 2)
        prim = [g['primary']['kind'] for g in self.chosen]
        self.assertEqual(len(prim), len(set(prim)))
        self.assertTrue(any(m['kind'] == 'finish' for g in self.chosen for m in g['members']))
        self.assertTrue(any(g['phase'] == 'creation' for g in self.chosen))
        for g in self.chosen:
            self.assertNotEqual(min((m['tier'] for m in g['members']), key=gq.TIERS.index), 'ambiguous')

    def test_both_sides_of_the_turnover_are_one_moment(self):
        g = next(g for g in self.chosen if g['phase'] == 'creation')
        self.assertEqual({m['side'] for m in g['members']}, {'scoring', 'conceding'})

    def test_the_report_repeats_no_sentence(self):
        sentences = []
        for key in ('howStarted', 'howDeveloped', 'decisive', 'scoringWell', 'concedingImprove'):
            sentences += [s for s in self.sec[key]]
        self.assertEqual(len(sentences), len(set(sentences)))
        for s in sentences:
            self.assertNotIn(s, self.sec['overview'])

    def test_no_identity_is_invented_and_no_gender_guessed(self):
        text = ' '.join([self.sec['overview']]+[n['observed']+' '+(n['interpretation'] or '')+' '+(n['alternative'] or '')
                                                 for n in self.seq.nodes])
        self.assertIsNone(re.search(r'\b(he|she|his|her|him|hers)\b', text, re.I), text)
        self.assertNotIn('A-?', text)
        self.assertIn('B-08', text)                        # the named receiver the pass ran past

    def test_no_technical_label_without_the_ball_seen(self):
        for n in self.seq.nodes:
            if n['category'] == 'TECHNICAL_EXECUTION_ERROR':
                self.assertIn(n['tier'], ('observed', 'inferred'))

    def test_an_exchange_before_the_turnover_is_not_judged(self):
        # a challenge the scoring team won and lost straight back before its own turnover: context, not in the lists
        early = dict(self.seq.nodes[0], id='x0', t=-.5, t0=-.5, t1=-.5, kind='challenge_won', side='scoring', phase='initial',
                     category='SUCCESSFUL_TECHNICAL_ACTION', title='Ball won in a challenge', tier='observed',
                     interpretation='Won the duel and came away with the ball (the early one).', pair=None, players=[])
        seq = scenario()
        seq.nodes.insert(0, early)
        sec = seq.sections(seq.moments(4), 'intermediate', gq.POINTERS)
        self.assertFalse([s for s in sec['scoringWell'] if 'the early one' in s])

    def test_an_unseen_change_is_told_once(self):
        # B has the ball, it goes out of sight, A has it next; the possession estimate puts the change in the gap
        def ball(t):
            if t < .6:
                return (50, 30)
            if t < 2.6:
                return None
            if t <= 5.0:
                return (lerp((62, 30), (80, 31), 2.6, 5.0)(t)[0]+.3, 31)
            if t <= 5.6:
                return (80.3+(t-5.0)*25.0, 32)
            return (104.8, 33.5)
        att = lambda t: (62, 30) if t < 2.6 else lerp((62, 30), (80, 31), 2.6, 5.0)(t)      # noqa: E731
        F = frames(0, 7, {'b1': ('B', 'PLAYER', still((49.8, 30))), 'a1': ('A', 'PLAYER', att),
                          'k': ('B', 'GOALKEEPER', still((103, 34)))}, ball)
        seq = gq.Sequence(Data(), None, Goal('A', strike=5.0), 0.0, 5.0, frames=F, strike=5.0,
                          attack={'kind': 'turnover', 't0': 1.6, 'gain': {}})
        seq.build()
        self.assertEqual((seq.creation or {}).get('kind'), 'change')
        sec = seq.sections(seq.moments(4), 'intermediate', gq.POINTERS)
        self.assertEqual(len(sec['howStarted']), len(set(sec['howStarted'])))
        self.assertEqual(sum(any(w in s for w in ('not visible', "n't visible", 'out of sight')) for s in sec['howStarted']),
                         len(sec['howStarted']))
        self.assertLessEqual(len(sec['howStarted']), 2)                          # the two sides of one change, once each
        self.assertNotIn('won the ball (', sec['overview'])

    def _free_kick(self, ball_speed=0.0):
        """a1 stands at the ball 25 m from goal for 6 s (the ball still, or rolling at ball_speed), then strikes it in."""
        def spot(t):
            return (80.0+ball_speed*min(t, 6.0), 34.0)

        def ball(t):
            if t <= 6.0:
                return (spot(t)[0]+.3, 34.0)
            if t <= 7.0:
                return (spot(6.0)[0]+.3+(t-6.0)*24.0, 34.0)                     # the strike
            return (104.8, 34.0)
        F = frames(0, 8, {'a1': ('A', 'PLAYER', spot), 'b1': ('B', 'PLAYER', still((90, 33))), 'b2': ('B', 'PLAYER', still((90, 35))),
                          'k': ('B', 'GOALKEEPER', still((103, 34)))}, ball)
        seq = gq.Sequence(Data(), None, Goal('A', strike=6.0), 0.0, 6.0, frames=F, strike=6.0,
                          name=lambda k: {'a1': 'A-10'}.get(k, 'a player'))
        seq.build()
        return seq

    def test_a_goal_from_a_dead_ball_is_a_set_piece_not_a_ball_kept(self):
        seq = self._free_kick()
        self.assertEqual((seq.creation or {}).get('kind'), 'restart')
        kinds = {n['kind'] for n in seq.nodes}
        self.assertIn('set_piece', kinds)
        self.assertNotIn('kept_ball', kinds)
        fin = next(n for n in seq.nodes if n['kind'] == 'finish')
        self.assertEqual(fin['title'], 'Scored from the set piece')
        chosen = seq.moments(4)
        self.assertEqual([g['primary']['kind'] for g in chosen], ['set_piece', 'finish'])
        sec = seq.sections(chosen, 'intermediate', gq.POINTERS)
        self.assertIn('set piece', sec['overview'])
        self.assertTrue(sec['concedingImprove'][0].startswith('How the set piece was given away is not visible'))

    def test_a_slow_dribble_is_not_a_dead_ball(self):
        seq = self._free_kick(ball_speed=1.6)
        self.assertNotEqual((seq.creation or {}).get('kind'), 'restart')
        self.assertNotIn('set_piece', {n['kind'] for n in seq.nodes})

    def test_an_unseen_ball_gives_no_ball_actions(self):
        F = frames(0, 7, {'a1': ('A', 'PLAYER', lerp((40, 30), (60, 30), 0, 6)), 'b1': ('B', 'PLAYER', still((70, 30)))},
                   lambda t: None)
        seq = gq.Sequence(Data(), None, Goal('A', strike=6.0), 0.0, 6.0, frames=F, strike=6.0)
        seq.build()
        self.assertFalse([e for e in seq.ev if e['kind'] != 'shot'])
        self.assertEqual(seq.moments(4), [])

class AWinTheGoalContradicts(unittest.TestCase):
    """BAR-RMA 40:57: the cut-back and the finish went past the goalkeeper, read as 'Team B's goalkeeper won the ball'
    as the goal went in: a ball that reached the conceding team only at the strike was never theirs."""

    def build(self, released, reached):
        real = gq.actions

        def with_keeper_ball(*a, **kw):
            ev = real(*a, **kw)
            ev.append({'kind': 'interception', 't': released, 't0': released, 't1': reached, 'team': 'B', 'actor': 'k',
                       'opponent': 'a1', 'facts': {'seconds': reached-released, 'ballSeen': 1.0}})
            return sorted(ev, key=lambda e: e['t'])
        gq.actions = with_keeper_ball
        try:
            return scenario()
        finally:
            gq.actions = real

    def won_back(self, seq):
        return [n for n in seq.nodes if n['side'] == 'conceding' and n['kind'] == 'won_back']

    def test_a_ball_that_reached_them_at_the_strike_is_dropped(self):
        seq = self.build(4.0, 5.0)                  # the strike at 5.0
        self.assertFalse(self.won_back(seq))
        self.assertIn('finish', {n['kind'] for n in seq.nodes})

    def test_one_they_had_before_the_strike_is_kept(self):
        # Bosnia 99:02: a defender won a duel in a scramble and the scorer stabbed it off another defender's feet
        seq = self.build(1.3, 1.5)
        self.assertTrue(self.won_back(seq))


class TheBallsIslands(unittest.TestCase):
    """actions.ball_islands, the rule both the goal analysis (Frames) and the action layer use."""
    def test_a_short_jump_to_another_object_is_not_the_ball(self):
        from soccer.moments.actions import ball_islands
        t = np.arange(0, 3.0, .2)
        xy = np.array([[50.0+2.0*x, 50.0] for x in t])
        xy[7:9] = [76.0, 9.0]                                    # 0.2 s at the far touchline (BAR-RMA 89:21)
        isl = ball_islands(t, xy)
        self.assertEqual(list(np.flatnonzero(isl)), [7, 8])

    def test_a_flicker_to_a_still_spot_keeps_the_ball_moving_on(self):
        from soccer.moments.actions import ball_islands
        # the ball crosses into the box while the track flicks to a still spot (BAR-RMA 53:25): the spot goes, not the ball
        t = np.arange(0, 3.0, .2)
        xy = np.array([[20.0-3.0*x, 40.0] for x in t])
        for k in (5, 6, 10, 11):
            xy[k] = (17.9, 31.6)
        isl = ball_islands(t, xy)
        self.assertEqual(list(np.flatnonzero(isl)), [5, 6, 10, 11])

    def test_a_fast_pass_and_a_long_stretch_are_the_ball(self):
        from soccer.moments.actions import ball_islands
        t = np.arange(0, 3.0, .2)
        xy = np.array([[30.0+25.0*x, 34.0] for x in t])        # a 25 m/s ball: fast, never a jump
        self.assertFalse(ball_islands(t, xy).any())
        xy = np.array([[30.0, 34.0]]*8+[[70.0, 10.0]]*7)        # the track moves on for 1.2 s: that is the ball now
        self.assertFalse(ball_islands(t, xy).any())

    def test_no_pass_is_read_from_a_jump_of_the_track(self):
        # a1 passes 17 m to a2; for 0.3 s the track sits on a spot 40 m away beside a3 (BAR-RMA 89:21)
        def ball(t):
            if t < 1.0:
                return (40.3, 30)
            if 1.6 <= t < 1.9:
                return (70.0, 9.5)
            if t <= 2.2:
                return (40.3+(t-1.0)*13.5, 30+(t-1.0)*2.0)
            return (56.6, 32.4)
        players = {'a1': ('A', 'PLAYER', still((40, 30))), 'a2': ('A', 'PLAYER', still((56.4, 32.4))),
                   'a3': ('A', 'PLAYER', still((70.2, 9.5))), 'b1': ('B', 'PLAYER', still((48, 40)))}
        F = frames(0, 3, players, ball)
        self.assertGreater(F._drop_islands(), 0)
        ev, _ = run_actions(F)
        passes = [(e['actor'], e['receiver']) for e in ev if e['kind'] == 'pass']
        self.assertEqual(passes, [('a1', 'a2')])


class TheBallWentPast(unittest.TestCase):
    def test_a_ball_rolling_past_a_player_untouched_is_not_his(self):
        # the ball rolls at 6 m/s along y = 30; a2 runs across it the other way and it passes right by his feet
        ball = lambda t: (40.3, 30) if t < 1.0 else (40.3+6.0*(t-1.0), 30)          # noqa: E731
        players = {'a1': ('A', 'PLAYER', still((40, 30))), 'a2': ('A', 'PLAYER', lerp((46.2, 33), (46.2, 27), 1.0, 2.5)),
                   'b1': ('B', 'PLAYER', still((55, 30)))}
        F = frames(0, 3, players, ball)
        _, sp = run_actions(F, team='B')
        self.assertNotIn('a2', [s['key'] for s in sp])
        self.assertIn('a2', [b['key'] for b in F.brushes])

    def test_a_ball_struck_at_a_players_feet_is_his(self):
        # slow before a1's touch, fast after it: struck there, never 'went past' (Veo 69:24: the shot)
        def ball(t):
            if t < 1.0:
                return (40.0+2.5*t, 30)
            if t < 1.2:
                return (42.5, 30)
            return (42.5+22.0*(t-1.2), 30)
        players = {'a1': ('A', 'PLAYER', still((42.4, 30.2))), 'b1': ('B', 'PLAYER', still((37, 36)))}
        F = frames(0, 2, players, ball)
        sp = gq.spells(F, gq.holders(F))
        self.assertIn('a1', [s['key'] for s in sp])


def counter_scenario():
    """B has the ball; b1 plays it short behind b2, who is running across (the ball passes 1.3 m behind him), and a1 takes
    it at t = 2.37; a2 breaks forward down the right at once and a1 finds him at t = 4.0; a2 carries on and passes to a3,
    who scores at t = 8.2. The goal is a counter-attack (goals.Goal.counter)."""
    def a1(t):
        return (42.0, 34.0) if t < 2.37 else lerp((42.0, 34.0), (50.0, 36.0), 2.37, 4.0)(t)

    def a2(t):
        return lerp((44.0, 44.0), (56.35, 56.35), 2.2, 5.2)(t) if t < 5.2 else lerp((56.35, 56.35), (75.0, 48.0), 5.2, 7.0)(t)
    a3 = lerp((78.0, 42.0), (85.0, 38.0), 5.0, 7.6)

    def ball(t):
        if t < 1.0:
            return (51.8, 34.0)
        if t <= 2.37:
            return (51.8-7.0*(t-1.0), 34.0)
        if t <= 4.0:
            return (a1(t)[0]+.3, a1(t)[1])
        if t <= 5.2:
            return lerp((50.3, 36.0), (56.6, 56.4), 4.0, 5.2)(t)
        if t <= 7.0:
            return (a2(t)[0]+.3, a2(t)[1])
        if t <= 7.6:
            return lerp((75.3, 48.0), (85.3, 38.0), 7.0, 7.6)(t)
        if t <= 8.2:
            return (85.3, 38.0)
        if t <= 9.0:
            return lerp((85.3, 38.0), (104.8, 34.0), 8.2, 9.0)(t)
        return (104.8, 34.0)
    players = {'b1': ('B', 'PLAYER', still((52.0, 34.0))), 'b2': ('B', 'PLAYER', lerp((48.0, 37.0), (48.0, 29.0), 0.0, 3.0)),
               'a1': ('A', 'PLAYER', a1), 'a2': ('A', 'PLAYER', a2), 'a3': ('A', 'PLAYER', a3),
               'b3': ('B', 'PLAYER', still((70.0, 30.0))), 'b4': ('B', 'PLAYER', still((88.0, 30.0))),
               'k': ('B', 'GOALKEEPER', still((103.0, 34.0)))}
    F = frames(0, 9.5, players, ball)
    g = Goal('A', strike=8.2)
    g.counter = {'kind': 'counter_attack', 'wonAt': 2.37, 'zone': 'own_half', 'seconds': 6.0, 'progressM': 52.0,
                 'paceMS': 8.7, 'fromGoalM': 63.0, 'afterSetPiece': None}
    names = {'a1': 'A-05', 'a2': 'A-10', 'a3': 'A-09', 'b1': 'B-04', 'b2': 'B-02'}
    seq = gq.Sequence(Data(), None, g, 0.0, 8.2, name=lambda k: names.get(k, 'a player'), team_word=lambda t: f'Team {t}',
                      frames=F, strike=8.2)
    seq.build()
    return seq


class TheCounterAttack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seq = counter_scenario()
        cls.chosen = cls.seq.moments(4)
        cls.sec = cls.seq.sections(cls.chosen, 'intermediate', gq.POINTERS)

    def test_the_pass_behind_the_runner_is_the_passers_loss(self):
        c = self.seq.creation
        self.assertEqual((c['actor'], c['opponent']), ('a1', 'b1'))
        self.assertEqual(c['facts']['missed']['receiver'], 'b2')
        node = next(n for n in self.seq.nodes if n['kind'] == 'pass_behind')
        self.assertEqual((node['side'], node['players']), ('conceding', ['b1']))
        self.assertIn('b2', node['related'])
        self.assertIn('B-04', node['observed'])
        self.assertIn('behind B-02', node['observed'])
        self.assertEqual(node['pointer'], 'pass_in_front')
        self.assertIn('in front of the runner', node['alternative'])
        self.assertTrue(node['facts'].get('counterStart', {}).get('missed'))

    def test_the_quick_run_in_transition_is_a_moment_of_its_own(self):
        tr = self.seq.transition
        self.assertIsNotNone(tr)
        self.assertEqual((tr['runner'], tr['passer']), ('a2', 'a1'))
        node = tr['node']
        self.assertEqual((node['kind'], node['title'], node['phase']), ('transition', 'Quick run in transition', 'development'))
        self.assertIn('As soon as Team A won the ball, A-10 broke forward down the right, and A-05 found them', node['observed'])
        self.assertEqual(node['pointer'], 'transition_outlet')
        kinds = [m['kind'] for g in self.chosen for m in g['members']]
        self.assertIn('pass_behind', kinds)
        self.assertIn('transition', kinds)
        self.assertEqual(len([n for n in self.seq.nodes if n['kind'] == 'transition']), 1)

    def test_the_overview_tells_the_start_and_the_transition(self):
        ov = self.sec['overview']
        self.assertIn('with a pass behind its runner', ov)
        self.assertIn('A-10 broke forward at once and A-05 found them', ov)
        self.assertNotIn('a quick run in transition (', ov)                    # told once, not again in the list

    def test_no_transition_moment_without_a_counter(self):
        seq = counter_scenario()
        self.assertIsNotNone(seq.transition)
        g = Goal('A', strike=8.2)                                               # the same play, not a counter
        seq2 = gq.Sequence(Data(), None, g, 0.0, 8.2, frames=seq.F, strike=8.2)
        seq2.build()
        self.assertIsNone(seq2.transition)
        self.assertNotIn('transition', [n['kind'] for n in seq2.nodes])


class TheFlightCameFromThere(unittest.TestCase):
    """A ball seen in flight came from where it was struck (goal_sequence._flew_from): a flight heading back towards the
    end of a spell was not struck from it; a dead ball's kick is read from the first flight that can have come from its
    spot when the sightings before it cannot have been the ball (_kick_through_noise); the shooter's nearest defender is
    read across a frame his track misses (PSG v Bayern 32:34, a corner, and 79:38)."""

    def test_a_flight_heading_back_towards_the_spell_is_not_its_strike(self):
        # false sightings at a1's feet by the goal until t = 2.0; the ball next seen at t = 3.0, 22 m away, flying back
        # towards him (a corner crossing the box): no strike of his
        def ball(t):
            if t <= 2.0:
                return (100.3, 25.0)
            if t < 3.0:
                return None
            return (90.0+(t-3.0)*8.0, max(30.0, 50.0-(t-3.0)*16.0))
        F = frames(0, 5, {'a1': ('A', 'PLAYER', still((100.0, 25.0)))}, ball)
        sp = gq.spells(F, gq.holders(F))
        self.assertFalse(gq._flew_from(F, F.frame_at(3.0), (100.3, 25.0)))
        self.assertTrue(gq._flew_from(F, F.frame_at(3.0), (80.0, 70.0)))
        self.assertIsNone(gq.goal_timing(F, sp, gq.Geo(F.data, 0, 'A'), 'A', 0, 5))

    def _corner(self, short):
        spot = (0.5, 67.5)

        def ball(t):
            if t <= 2.0:
                return spot                                       # the ball placed at the corner flag
            if t < 3.0:
                return None
            if t <= 5.0:
                return (5.0, 60.0) if short else (4.5, 32.0+.05*np.sin(9*t))   # a team-mate's feet / false sightings
            if t < 6.0:
                return None if not short else (5.0, 60.0)
            if t <= 6.3:
                d = (t-6.0)
                return (5.5+d*12.0, 59.5-d*20.0) if short else (11.6-d*4.4, 52.4-d*25.0)
            return None
        return frames(0, 7, {}, ball), spot

    def test_a_corner_waiting_out_of_sight_is_kicked_when_its_flight_left_the_flag(self):
        F, spot = self._corner(False)
        t = gq._kick_through_noise(F, F.frame_at(2.0), np.array(spot), 7.0)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t, 6.0-18.7/25.4, delta=.1)

    def test_a_short_corner_received_is_not_noise(self):
        F, spot = self._corner(True)
        self.assertIsNone(gq._kick_through_noise(F, F.frame_at(2.0), np.array(spot), 7.0))

    def test_the_shooters_nearest_defender_across_a_missed_frame(self):
        def ball(t):
            return (85.3, 34.0) if t <= 2.0 else (min(104.8, 85.3+(t-2.0)*22.0), 34.0)
        d5 = lambda t: None if abs(t-2.0) < 1e-6 else (86.8, 34.5)              # noqa: E731 - missing on the strike frame
        F = frames(0, 4, {'a9': ('A', 'PLAYER', still((85.0, 34.0))), 'b5': ('B', 'PLAYER', d5),
                          'b6': ('B', 'PLAYER', still((89.0, 30.0))), 'k': ('B', 'GOALKEEPER', still((103.0, 34.0)))}, ball)
        seq = gq.Sequence(Data(), None, Goal('A', strike=2.0), 0.0, 2.0, frames=F, strike=2.0)
        at = seq._at_strike()
        self.assertIsNotNone(at)
        self.assertEqual(at['facts']['nearest'], 'b5')
        self.assertLess(at['facts']['nearestM'], 2.5)


if __name__ == '__main__':
    unittest.main()
