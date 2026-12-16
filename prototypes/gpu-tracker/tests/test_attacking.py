"""Attacking play (soccer/attacking.py, fullmatch/attacking.py and its routes): shots with their tiers and outcomes,
corners, entries into the final third and the penalty area, the coach's checks of the shots, on synthetic matches built
from arrays (tests/moments_synth.py for the 5 Hz match data, a frame table at 25 fps made here beside it).

What is checked:
- the strike: the ball leaving a place near a goal fast, faster than before, towards the goal; not away from it, not
  far from it, not across it; one strike per burst;
- the tiers (classify): likely only with the ball reaching the goal area at speed, the keeper or a player standing in
  the goal area then having it, and an attacker on the ball; possible with one of the two; never after the other
  team's ball, along a jumping path, out of play, or from the goal line beside the goal; a defender-led strike at most
  possible;
- the outcome words (saved, off target, blocked, goal, unclear) and the evidence text;
- whole scenes: a saved shot from outside the box (likely, its shooter, place and clip), the same strike scoring (the
  goal tier, the goal's time, the clip to after the goal; the team's earlier strikes in the move not listed again), a
  strike into the goal area and wide with a goal kick after (possible, off target); a corner kicked from the flag with
  a crowd in the box and cleared (both kinds of evidence), the same ball without the crowd (no corner); a carry into
  the final third and on into the box (one entry each, centre channel, kept), a ball along the box line (no box entry);
- analyse(): the summary per team, the halves, the coverage, JSON without NaN;
- the checks (fullmatch/attacking.py): stored beside the analysis, cleared with null, keys and verdicts refused when
  malformed, never removed by a rebuild's clean-up;
- the routes (fullmatch/routes.py through Flask's test client on tests/test_intel_routes.py's synthetic match): the
  answer's states and checks, POST /api/attacking/check (404 unknown match, 400 malformed, null clears).

Run:  python -m unittest test_attacking          (from this directory)
"""
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import moments_synth as ms  # noqa: E402
from soccer import attacking as sa  # noqa: E402
from soccer.moments.engine import Engine  # noqa: E402

FPS = 25.0
L, W = ms.L, ms.W


class Play:
    """A synthetic match: a moments_synth.Scene (both teams in a 4-4-2, A attacking right) and the ball at 25 fps; build()
    gives the frame table T (the ball and the people within 6 m of it per frame, everyone placed per frame, the raw
    tracks named as the people) and the MatchData with the same ball at 5 Hz. A keeper's hands are on the ball where keeper_holds() put it."""

    def __init__(self, seconds=60.0):
        self.s = ms.Scene(seconds=seconds, attacks_right='A')
        self.a = self.s.add_team('A')
        self.b = self.s.add_team('B')
        self.n = int(round(seconds*FPS))
        self.t = ms.T0+np.arange(self.n)/FPS
        self.bx = np.full(self.n, np.nan)
        self.by = np.full(self.n, np.nan)
        self.holder = np.full(self.n, -1)

    def f(self, t):
        return int(np.clip(round((t-ms.T0)*FPS), 0, self.n))

    def where(self, pid, t):
        """Person pid's pitch place at time t (their 5 Hz positions interpolated)."""
        p = self.s.pos[pid]
        return float(np.interp(t, self.s.t, p[:, 0])), float(np.interp(t, self.s.t, p[:, 1]))

    def ball_path(self, t0, t1, p0, p1):
        """The ball in a straight line from p0 at t0 to p1 at t1 (pitch metres)."""
        a, b = self.f(t0), self.f(t1)
        w = (self.t[a:b]-t0)/max(t1-t0, 1e-9)
        self.bx[a:b] = p0[0]+(p1[0]-p0[0])*w
        self.by[a:b] = p0[1]+(p1[1]-p0[1])*w

    def ball_with(self, pid, t0, t1, ahead=.6):
        """The ball at person pid's feet, `ahead` metres along the long axis towards the goal their team attacks."""
        sign = self.s.sign(self.s.team_of(pid))
        for k in range(self.f(t0), self.f(t1)):
            x, y = self.where(pid, self.t[k])
            self.bx[k], self.by[k] = x+sign*ahead, y

    def keeper_holds(self, pid, t0, t1):
        for k in range(self.f(t0), self.f(t1)):
            self.bx[k], self.by[k] = self.where(pid, self.t[k])
            self.holder[k] = pid

    def build(self):
        s = self.s
        for k, tk in enumerate(s.t):
            j = min(self.f(tk), self.n-1)
            if np.isfinite(self.bx[j]):
                s.ball[k] = (self.bx[j], self.by[j])
                s.ball_state[k] = 1
        data = s.build()
        starts, dp, team, hands, nx, ny, nraw = [0], [], [], [], [], [], []
        rw_start, rw_x, rw_y, rw_team, rw_raw = [0], [], [], [], []
        for k in range(self.n):
            for pid, person in enumerate(s.people):
                x, y = self.where(pid, self.t[k])
                if not (math.isfinite(x) and math.isfinite(y)):
                    continue
                rw_x.append(x)
                rw_y.append(y)
                rw_team.append(0 if person['team'] == 'A' else 1)
                rw_raw.append(pid)
                if np.isfinite(self.bx[k]):
                    d = math.hypot(x-self.bx[k], y-self.by[k])
                    if d <= 6.0:
                        dp.append(d)
                        team.append(0 if person['team'] == 'A' else 1)
                        hands.append(bool(self.holder[k] == pid))
                        nx.append(x)
                        ny.append(y)
                        nraw.append(pid)
            starts.append(len(dp))
            rw_start.append(len(rw_x))
        speed = np.full(self.n, np.nan)
        ok = np.isfinite(self.bx)
        if ok.sum() >= 3:
            g = np.hypot(np.gradient(np.where(ok, self.bx, np.nan))*FPS, np.gradient(np.where(ok, self.by, np.nan))*FPS)
            speed = np.where(np.isfinite(g), g, np.nan)
        T = {'t': self.t.copy(), 'bx': self.bx.copy(), 'by': self.by.copy(), 'bst': ok.astype(np.int8), 'bspeed': speed,
             'nr_start': np.array(starts, np.int64), 'nr_dp': np.array(dp, float), 'nr_team': np.array(team, np.int8),
             'nr_hands': np.array(hands, bool), 'nr_x': np.array(nx, float), 'nr_y': np.array(ny, float),
             'nr_raw': np.array(nraw, np.int64), 'nr_di': np.full(len(dp), np.inf),
             'rw_start': np.array(rw_start, np.int64), 'rw_x': np.array(rw_x, float), 'rw_y': np.array(rw_y, float),
             'rw_team': np.array(rw_team, np.int8), 'rw_raw': np.array(rw_raw, np.int64),
             'raw_ids': [person['id'] for person in s.people], 'length': L, 'width': W, 'fps': FPS}
        return T, data


def state(events=(), t1=1000.0, timeline=None):
    return {'events': [dict(e) for e in events], 'timeline': timeline or [{'t0': 0.0, 't1': t1, 'state': 'IN_PLAY'}]}


def carry_and_shoot(p, t_strike=20.0, end=(101.0, 34.0), speed=25.0):
    """Team A's right striker carries the ball from depth 60 to 85 down the middle and strikes it at t_strike at `speed`
    towards `end`; returns the strike's place and the time the ball gets there."""
    rs = p.a['RS']
    p.s.place(rs, ms.T0, 60.0, 0.0)
    p.s.move(rs, 12.0, t_strike, 85.0, 0.0)
    p.ball_with(rs, 12.0, t_strike)
    x0, y0 = p.where(rs, t_strike)
    start = (x0+.6, y0)
    dur = math.hypot(end[0]-start[0], end[1]-start[1])/speed
    p.ball_path(t_strike, t_strike+dur, start, end)
    return start, t_strike+dur


# ---------------------------------------------------------------- the rule, piece by piece
def strike(**kw):
    c = {'i': 0, 't': 100.0, 'x': 85.0, 'y': 34.0, 'speed': 20.0, 'before': 3.0, 'dist': 20.0, 'angle': 5.0, 'mouth': 20.0,
         'gx': L, 'team': 'A', 's': 0}
    c.update(kw)
    return c


def evidence(**kw):
    f = {'attNear': .6, 'defNear': None, 'outcome': 'reached_goal_area', 'outT': .5, 'keeperHands': 1.0, 'goalAreaHold': 0.0,
         'isGoal': False, 'pathRms': .3, 'ctlTeam': 'A', 'ctlBefore': 0.0, 'ctlPid': 5, 'state': 'IN_PLAY'}
    f.update(kw)
    return f


class Classify(unittest.TestCase):
    def test_likely_needs_fast_held_and_an_attacker_on_the_ball(self):
        self.assertEqual(sa.classify(strike(), evidence()), ('likely', True, True))
        self.assertEqual(sa.classify(strike(), evidence(keeperHands=None, goalAreaHold=.6))[0], 'likely', 'a player in the goal area held it')
        self.assertEqual(sa.classify(strike(), evidence(keeperHands=None, isGoal=True))[0], 'likely', 'the state has a goal')
        self.assertEqual(sa.classify(strike(), evidence(attNear=None)), ('possible', True, True), 'nobody seen striking it')

    def test_one_of_the_two_is_a_possible_shot_and_neither_is_none(self):
        self.assertEqual(sa.classify(strike(), evidence(keeperHands=None)), ('possible', True, False))
        self.assertEqual(sa.classify(strike(), evidence(outT=1.2)), ('possible', False, True), 'too slow to the goal area')
        self.assertEqual(sa.classify(strike(), evidence(outcome='lost')), ('possible', False, True))
        self.assertEqual(sa.classify(strike(), evidence(outcome='lost', keeperHands=None)), (None, False, False))
        self.assertEqual(sa.classify(strike(), evidence(goalAreaHold=sa.HOLD_S-.04, keeperHands=None))[2], False, 'a hold under HOLD_S')

    def test_never_a_shot(self):
        self.assertEqual(sa.classify(strike(), evidence(ctlTeam='B', ctlBefore=.5))[0], None, "the other team's ball until .5 s before")
        self.assertEqual(sa.classify(strike(), evidence(ctlTeam='B', ctlBefore=.1))[0], 'likely', 'a touch of theirs at the strike is not a release')
        self.assertEqual(sa.classify(strike(), evidence(pathRms=sa.PATH_RMS_M+.1))[0], None, 'the tracker jumped')
        self.assertEqual(sa.classify(strike(), evidence(state='OUT_OF_PLAY'))[0], None)
        self.assertEqual(sa.classify(strike(mouth=sa.MOUTH_DEG-.5), evidence())[0], None, 'from the goal line beside the goal')
        self.assertEqual(sa.classify(strike(team=None), evidence())[0], None, 'no direction for the period')

    def test_a_strike_led_by_a_defender_is_at_most_possible(self):
        self.assertEqual(sa.classify(strike(), evidence(defNear=1.0, attNear=1.4))[0], 'possible')
        self.assertEqual(sa.classify(strike(), evidence(defNear=1.0, attNear=.8))[0], 'likely', 'an attacker nearer')
        self.assertEqual(sa.classify(strike(), evidence(defNear=sa.DEF_LED_M+.2, attNear=1.9))[0], 'likely')

    def test_the_outcome_and_its_evidence(self):
        self.assertEqual(sa._outcome(evidence(isGoal=True), None), 'goal')
        self.assertEqual(sa._outcome(evidence(), None), 'saved')
        self.assertEqual(sa._outcome(evidence(keeperHands=None, outcome='past_goal_line_wide'), None), 'off_target')
        self.assertEqual(sa._outcome(evidence(keeperHands=None), 'GOAL_KICK'), 'off_target')
        self.assertEqual(sa._outcome(evidence(keeperHands=None, outcome='defender_touch'), None), 'blocked')
        self.assertEqual(sa._outcome(evidence(keeperHands=None), 'THROW_IN'), 'unclear')
        self.assertEqual(sa._evidence(True, True, evidence(), 'saved'),
                         'The ball reached the goal area 0.5 s after the strike; the keeper had it in their hands 1.0 s later.')
        self.assertEqual(sa._evidence(False, False, evidence(keeperHands=None, outcome='lost'), 'off_target'), 'A goal kick followed.')
        self.assertEqual(sa._evidence(False, False, evidence(keeperHands=None, outcome='lost'), 'unclear'), '')

    def test_channels(self):
        self.assertEqual([sa.channel(v, W) for v in (20.0, 11.0, 0.0, -11.0, -20.0)], ['left', 'centre', 'centre', 'centre', 'right'])


class Strikes(unittest.TestCase):
    def strikes_of(self, path):
        p = Play(seconds=30.0)
        for t0, t1, p0, p1 in path:
            p.ball_path(t0, t1, p0, p1)
        T, data = p.build()
        return sa.strikes(sa._Ball(T), data)

    def test_a_kick_towards_goal_from_near_it(self):
        out = self.strikes_of([(12.0, 20.0, (80.0, 34.0), (85.0, 34.0)), (20.0, 20.8, (85.0, 34.0), (101.0, 34.0))])
        self.assertEqual(len(out), 1)
        c = out[0]
        self.assertAlmostEqual(c['t'], 20.0, delta=.2, msg='the forward fit over FWD_S finds it a sample or three early')
        self.assertEqual((c['gx'], c['team']), (L, 'A'), 'the right goal: the team attacking right in the period')
        self.assertTrue(sa.STRIKE_MS <= c['speed'] <= 20.5, 'fitted over FWD_S from the first fast sample: part of it before the kick')
        self.assertLess(c['angle'], 2.0)
        self.assertAlmostEqual(c['mouth'], math.degrees(2*math.atan(sa.GOAL_HALF/(L-c['x']))), delta=.01)

    def test_not_away_from_goal_far_from_it_or_across_it(self):
        self.assertEqual(self.strikes_of([(12.0, 20.0, (80.0, 34.0), (85.0, 34.0)), (20.0, 21.0, (85.0, 34.0), (65.0, 34.0))]), [], 'away')
        self.assertEqual(self.strikes_of([(12.0, 20.0, (40.0, 34.0), (45.0, 34.0)), (20.0, 21.0, (45.0, 34.0), (65.0, 34.0))]), [],
                         'more than GOAL_M from either goal')
        self.assertEqual(self.strikes_of([(12.0, 20.0, (83.0, 34.0), (85.0, 34.0)), (20.0, 21.0, (85.0, 34.0), (85.0, 54.0))]), [],
                         'across the goal: over ANGLE_DEG off the line to it')

    def test_a_burst_is_one_strike_and_a_steady_fast_ball_none(self):
        out = self.strikes_of([(12.0, 20.0, (80.0, 34.0), (85.0, 34.0)), (20.0, 20.3, (85.0, 34.0), (89.0, 34.0)),
                               (20.3, 20.8, (89.0, 34.0), (99.0, 34.0))])
        self.assertEqual(len(out), 1, 'speeding up again within DEDUP_S')
        self.assertEqual(self.strikes_of([(12.0, 13.5, (75.0, 34.0), (101.0, 34.0))])[1:], [], 'no rise after the first kick')


class Shots(unittest.TestCase):
    def scene(self, events=(), keeper=True, end=(101.0, 34.0)):
        p = Play(seconds=40.0)
        start, arrive = carry_and_shoot(p, end=end)
        if keeper:
            p.keeper_holds(p.b['GK'], arrive, arrive+3.0)
        T, data = p.build()
        engine = Engine(data)
        return sa.shots(T, data, engine, state(events)), start, data

    def test_a_saved_shot_from_outside_the_box_is_likely(self):
        out, start, data = self.scene()
        self.assertEqual(len(out), 1)
        s = out[0]
        self.assertEqual((s['team'], s['goal'], s['tier'], s['outcome'], s['inBox'], s['setPiece']), ('A', 'R', 'likely', 'saved', False, None))
        self.assertAlmostEqual(s['t'], 20.0, delta=.2)
        self.assertAlmostEqual(s['dist'], L-start[0], delta=.8)
        self.assertAlmostEqual(s['depth'], start[0], delta=.8)
        self.assertAlmostEqual(s['lateral'], 0.0, delta=.3)
        self.assertEqual(s['shooter'], {'id': 'A-11', 'label': 'A-11'}, "the striker's control before the strike (A's 11th person: RS)")
        self.assertIn('the keeper had it in their hands', s['evidence'])
        self.assertEqual(s['window'], {'t0': round(s['t']-sa.CLIP_BEFORE_S, 2), 't1': round(s['t']+sa.CLIP_AFTER_S, 2), 'key': s['t']})

    def test_the_same_strike_scoring_is_the_goal(self):
        out, _, _ = self.scene(events=[{'type': 'GOAL', 't': 21.0, 'team': 'A'}])
        self.assertEqual([x['tier'] for x in out], ['goal'])
        g = out[0]
        self.assertEqual((g['outcome'], g['goalTime']), ('goal', 21.0))
        self.assertAlmostEqual(g['t'], 20.0, delta=.2)
        self.assertGreaterEqual(g['window']['t1'], 23.0, 'the clip runs on past the goal')

    def test_a_goal_without_a_strike_seen_has_no_place(self):
        out, _, _ = self.scene(events=[{'type': 'GOAL', 't': 36.0, 'team': 'A'}])
        g = [x for x in out if x['tier'] == 'goal']
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]['x'], g[0]['depth'], g[0]['goalTime']), (None, None, 36.0))
        self.assertIn('the strike was not seen', g[0]['evidence'])
        self.assertEqual([x['tier'] for x in out if x['tier'] != 'goal'], ['likely'], "the strike 16 s before is the team's own shot")

    def test_into_the_goal_area_and_wide_with_a_goal_kick_is_possible_off_target(self):
        out, _, _ = self.scene(events=[{'type': 'GOAL_KICK', 't': 26.0, 'team': 'B'}], keeper=False, end=(104.5, 37.0))
        self.assertEqual([(x['tier'], x['outcome']) for x in out], [('possible', 'off_target')])
        self.assertIn('a goal kick followed', out[0]['evidence'])


class Corners(unittest.TestCase):
    def scene(self, crowd=True):
        p = Play(seconds=50.0)
        a, b = p.a, p.b
        p.s.place(a['RM'], 25.0, 104.3, 33.6)                        # A's taker by the right end's corner at y = 0, from 25 s
        if crowd:
            for role, (d, l) in (('LS', (97.0, -6.0)), ('RS', (93.0, -10.0)), ('LCM', (92.0, 12.0))):
                p.s.place(a[role], ms.T0, d, l)
            for role, (d, l) in (('LCB', (7.0, -4.0)), ('RCB', (7.0, 5.0))):
                p.s.place(b[role], ms.T0, d, l)
        p.ball_path(30.0, 33.0, (104.6, .4), (104.6, .4))             # still by the flag
        p.ball_path(33.0, 34.5, (104.6, .4), (98.0, 29.4))            # the delivery, to B's left centre-back at (98, 30)
        p.ball_with(b['LCB'], 34.6, 38.0)                              # headed and controlled by B
        T, data = p.build()
        engine = Engine(data)
        return sa.corners(T, data, engine, state(), []), data

    def test_a_corner_from_the_flag_into_a_crowded_box_cleared(self):
        out, _ = self.scene()
        self.assertEqual(len(out), 1)
        c = out[0]
        self.assertEqual((c['team'], c['side'], c['outcome'], c['src']), ('A', 'left', 'cleared', ['ball', 'layout']))
        self.assertAlmostEqual(c['t'], 33.0, delta=.3)
        self.assertEqual(c['window'], {'t0': round(c['t']-sa.CORNER_CLIP_BEFORE_S, 2), 't1': round(c['t']+sa.CORNER_CLIP_AFTER_S, 2), 'key': c['t']})

    def test_the_ball_alone_is_not_a_corner(self):
        out, _ = self.scene(crowd=False)
        self.assertEqual(out, [])

    def test_the_state_corner_kick_counts_alone(self):
        p = Play(seconds=30.0)
        T, data = p.build()
        out = sa.corners(T, data, Engine(data), state([{'type': 'CORNER_KICK', 't': 20.0, 'team': 'B'}]), [])
        self.assertEqual([(c['team'], c['src'], c['side']) for c in out], [('B', ['state'], None)])


class Entries(unittest.TestCase):
    def scene(self):
        p = Play(seconds=60.0)
        lcm = p.a['LCM']
        p.s.place(lcm, ms.T0, 60.0, 7.0)
        p.s.move(lcm, 12.0, 20.0, 78.0, 7.0)                          # into the final third (70 m)
        p.s.move(lcm, 22.0, 28.0, 94.0, 7.0)                          # into the box (88.5 m), well inside
        p.ball_with(lcm, 12.0, 30.0)
        rm = p.a['RM']
        p.s.place(rm, 30.0, 84.0, -14.0)
        p.s.move(rm, 40.0, 42.0, 88.6, -14.0)                         # onto the box line ...
        p.s.move(rm, 42.0, 46.0, 88.7, -2.0)                          # ... and along it
        p.s.move(rm, 46.0, 48.0, 84.0, -2.0)
        p.ball_with(rm, 40.0, 48.0, ahead=0.0)
        T, data = p.build()
        return sa.entries(data, Engine(data)), data

    def test_one_entry_per_zone_in_the_centre_kept(self):
        out, _ = self.scene()
        third = [e for e in out if e['zone'] == 'third']
        box = [e for e in out if e['zone'] == 'box']
        self.assertEqual([(e['team'], e['channel'], e['kept']) for e in third], [('A', 'centre', True)])
        self.assertAlmostEqual(third[0]['t'], 12.0+8.0*(70.0-60.6)/18.0, delta=.3, msg='the ball (.6 m ahead) crossing 70 m')
        self.assertEqual([(e['team'], e['channel'], e['kept']) for e in box], [('A', 'centre', True)], 'the line is never one: the ball 0.2 m in')
        self.assertLess(box[0]['t'], 30.0)
        for e in out:
            self.assertTrue(all(math.isfinite(v) for v in e['from']+e['to']))

    def test_the_box_reach(self):
        _, data = self.scene()
        engine = Engine(data)
        ctx = engine.ctx['A']
        s = data.sample_at(43.0)
        self.assertLess(sa._box_reach(data, engine.actions, ctx, s, 46.0), sa.ENTRY_DEEP_M)
        s = data.sample_at(26.0)
        self.assertGreater(sa._box_reach(data, engine.actions, ctx, s, 29.0), 4.0)


class Analyse(unittest.TestCase):
    def test_the_whole_analysis(self):
        p = Play(seconds=40.0)
        _, arrive = carry_and_shoot(p)
        p.keeper_holds(p.b['GK'], arrive, arrive+3.0)
        T, data = p.build()
        out = sa.analyse(T, data, Engine(data), state())
        text = json.dumps(out, allow_nan=False)
        self.assertTrue(text)
        self.assertEqual(out['version'], sa.VERSION)
        self.assertEqual(out['pitch'], {'length': L, 'width': W})
        self.assertEqual(out['halves'], [{'name': 'match', 't0': ms.T0, 't1': round(float(data.t[-1]), 2)}])
        old_keys = ('goals', 'shots', 'onTarget', 'possible', 'corners')
        self.assertEqual({k: out['summary']['A'][k] for k in old_keys}, {'goals': 0, 'shots': 1, 'onTarget': 1, 'possible': 0, 'corners': 0})
        self.assertEqual({k: out['summary']['B'][k] for k in old_keys}, {'goals': 0, 'shots': 0, 'onTarget': 0, 'possible': 0, 'corners': 0})
        for team in ('A', 'B'):
            sm = out['summary'][team]
            self.assertEqual(sm['shots'], sm['onTarget']+sm['offTarget']+sm['blocked']+sm['unclassified'])
        self.assertEqual(out['summary']['A']['accuracy'], 1.0)
        self.assertIsNone(out['summary']['B']['accuracy'])
        shot = next(s for s in out['shots'] if s['tier'] == 'likely')
        self.assertEqual((shot['team'], shot['outcome'], shot['inBox']), ('A', 'saved', False))   # struck 20 m out
        self.assertTrue(0 < shot['xg'] < 1)
        self.assertEqual(out['xgModel']['label'], 'PitchIQ estimated xG')
        self.assertTrue(all(e['id'].startswith(e['type']+'-') for e in out['events']))
        self.assertEqual(set(out['entrySummary']), {'A', 'B'})
        self.assertTrue(0 < out['coverage']['tracked'] <= 1)
        self.assertIn('No corner was seen', ' '.join(out['notes']))


# ---------------------------------------------------------------- the checks and the routes
class Checks(unittest.TestCase):
    def setUp(self):
        from fullmatch import attacking as fa
        self.fa = fa
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)/'match'

    def tearDown(self):
        self.tmp.cleanup()

    def test_stored_cleared_and_refused(self):
        fa = self.fa
        self.assertEqual(fa.checks(self.folder), {})
        self.assertEqual(fa.shot_key({'t': 1234.5, 'team': 'A'}), '1234.50|A')
        self.assertEqual(fa.set_check(self.folder, '1234.50|A', 'shot'), {'1234.50|A': 'shot'})
        self.assertEqual(fa.set_check(self.folder, '99.00|B', 'not'), {'1234.50|A': 'shot', '99.00|B': 'not'})
        self.assertEqual(fa.checks(self.folder), {'1234.50|A': 'shot', '99.00|B': 'not'})
        stored = json.loads(fa.checks_path(self.folder).read_text(encoding='utf-8'))
        self.assertEqual(stored, {'version': 1, 'shots': {'1234.50|A': 'shot', '99.00|B': 'not'}})
        self.assertEqual(fa.set_check(self.folder, '1234.50|A', None), {'99.00|B': 'not'})
        for key in ('1234.5|A', '1234.50|C', '../x', 12.5, None, '1234.50|A|B'):
            with self.assertRaises(ValueError):
                fa.set_check(self.folder, key, 'shot')
        for verdict in ('yes', '', 1, True):
            with self.assertRaises(ValueError):
                fa.set_check(self.folder, '1.00|A', verdict)
        self.assertEqual(fa.checks(self.folder), {'99.00|B': 'not'}, 'nothing stored by a refused check')

    def test_a_damaged_file_reads_as_none_and_a_rebuild_keeps_the_checks(self):
        fa = self.fa
        path = fa.checks_path(self.folder)
        path.parent.mkdir(parents=True)
        path.write_text('{not json', encoding='utf-8')
        self.assertEqual(fa.checks(self.folder), {})
        path.write_text(json.dumps({'version': 1, 'shots': {'1.00|A': 'shot', '2.00|B': 'maybe'}}), encoding='utf-8')
        self.assertEqual(fa.checks(self.folder), {'1.00|A': 'shot'}, 'unknown verdicts dropped')
        self.assertFalse(fa.CHECKS.startswith(fa.PREFIX), "build() removes the older attacking-*.json: never the checks")
        self.assertEqual(list(path.parent.glob(f'{fa.PREFIX}*.json')), [])


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import test_intel_routes as tir
        except ImportError as error:   # Flask missing here
            raise unittest.SkipTest(f'cannot load the routes: {error}')
        cls.tir = tir
        cls.tmp = tempfile.TemporaryDirectory()
        cls.video, cls.folder = tir.write_match(Path(cls.tmp.name))
        cls.client = tir.app_for(cls.video)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_check_route(self):
        c, match = self.client, self.tir.MATCH
        r = c.post('/api/attacking/check', json={'match': 'nope', 'key': '1.00|A', 'verdict': 'shot'})
        self.assertEqual(r.status_code, 404)
        r = c.post('/api/attacking/check', json={'match': match, 'key': '12.34|A', 'verdict': 'shot'})
        self.assertEqual((r.status_code, r.get_json()), (200, {'checks': {'12.34|A': 'shot'}}))
        r = c.post('/api/attacking/check', json={'match': match, 'key': '12.34|A', 'verdict': 'maybe'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('error', r.get_json())
        r = c.post('/api/attacking/check', json={'match': match, 'key': 'x', 'verdict': 'not'})
        self.assertEqual(r.status_code, 400)
        r = c.post('/api/attacking/check', json={'match': match, 'key': '12.34|A', 'verdict': None})
        self.assertEqual(r.get_json(), {'checks': {}})

    def test_the_answer_before_the_state_is_built(self):
        r = self.client.get('/api/attacking?match=' + self.tir.MATCH)
        self.assertEqual(r.status_code, 200)
        out = r.get_json()
        self.assertIn(out['state'], ('needs-state', 'missing', 'building', 'ready'))
        self.assertIn('teams', out)
        self.assertEqual(self.client.get('/api/attacking?match=nope').status_code, 404)


if __name__ == '__main__':
    unittest.main()
