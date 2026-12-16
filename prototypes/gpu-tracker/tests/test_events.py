"""The event layer's pieces (soccer/events, soccer/xg.py) on small hand-made inputs: the published fallback xG, a trained
model's tiers and terms, what was known before a shot (cross, rebound, corner), the aim of a strike, the replay guard, a
flight back in play, an attempt going on, a goal whose strike was not seen, corners grouped and accepted, pass types, the offside line and position, a
keeper's pass, involvement by challenging, where the ball went next, the free kick near the offence, the goal mouth left
open, and the frame table's optional columns. The whole analysis over a synthetic match is test_attacking.Analyse.

Run:  python -m unittest test_events          (from this directory)
"""
import math
import sys
import types
import unittest
from unittest import mock
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from soccer import xg  # noqa: E402
from soccer.events import chance as ch, corners as co, frames as fr, offside as of, passes as ps, shots as sh  # noqa: E402
import soccer.events as layer  # noqa: E402

L, W = 105.0, 68.0


class FakeFrames:
    """One frame: the ball and the people placed [(x, y, team code, keeper, raw)]."""
    def __init__(self, people, ball):
        self.L, self.W, self.n = L, W, 1
        self.x, self.y = np.array([float(ball[0])]), np.array([float(ball[1])])
        self.people = people

    def players(self, i):
        p = self.people
        return (np.array([q[0] for q in p], float), np.array([q[1] for q in p], float), np.array([q[2] for q in p], int),
                np.array([q[3] for q in p], bool), np.array([q[4] for q in p], int))


class FallbackXg(unittest.TestCase):
    def test_the_published_fit(self):
        # the Soccermatics lesson's last model, by hand from its coefficient table
        def by_hand(X, C):
            d = math.hypot(X, C)
            a = math.atan(7.32*X/(X*X+C*C-3.66**2))
            a = a if a > 0 else a+math.pi
            z = .5103+.6338*a-.2798*d+.1243*X-.0300*C+.0014*X*X+.0041*C*C-.1251*a*X
            return 1/(1+math.exp(-z))
        for X, C in ((11, 0), (6, 0), (20, 0), (2, 8), (6, 15), (25, 10)):
            self.assertAlmostEqual(xg.fallback(L-X, W/2+C, L, W), by_hand(X, C), places=6)
        self.assertAlmostEqual(xg.fallback(L-11, W/2, L, W), .181, places=3)

    def test_both_goals_alike_and_far_shots_held(self):
        self.assertAlmostEqual(xg.fallback(94.0, 30.0, L, W), xg.fallback(11.0, 30.0, 0.0, W), places=9)
        along = [xg.fallback(L-X, W/2, L, W) for X in (6, 11, 16, 20, 25, 30, 35, 40)]
        self.assertEqual(along, sorted(along, reverse=True), 'less from farther out along the middle')
        self.assertAlmostEqual(xg.fallback(L-55, W/2, L, W), xg.fallback(L-40, W/2, L, W), places=9, msg='held beyond 40 m')

    def test_predict_without_a_trained_model(self):
        p = xg.predict({}, model={}, place=(L-11, W/2, L, W))
        self.assertEqual((p['tier'], p['model'], p['xg']), ('location', 'fallback', .181))
        self.assertEqual(xg.predict({}, penalty=True, model={})['xg'], xg.PENALTY_FALLBACK)
        self.assertIsNone(xg.predict({}, model={}), 'no place, no value')
        about = xg.about(model={})
        self.assertEqual((about['label'], about['model']), ('PitchIQ estimated xG', 'fallback'))
        self.assertIn('soccermatics', about['source'])


class TrainedXg(unittest.TestCase):
    """soccer/xg.py with a trained model file: the richest tier whose features are all known."""
    MODEL = {
        'name': 'test', 'tierOrder': ['full', 'context', 'location'], 'penalty': {'xg': .76},
        'tiers': {
            'full': {'terms': ['dist', 'angle', 'head', 'cross'], 'uses': ['dist', 'angle', 'head', 'cross'],
                     'intercept': -1.0, 'mean': [0, 0, 0, 0], 'scale': [1, 1, 1, 1], 'coef': [-.1, 1.0, -1.0, -.5]},
            'context': {'terms': ['dist', 'angle', 'cross'], 'uses': ['dist', 'angle', 'cross'],
                        'intercept': -1.0, 'mean': [0, 0, 0], 'scale': [1, 1, 1], 'coef': [-.1, 1.0, -.4]},
            'location': {'terms': ['dist', 'angle', 'direct_fk'], 'uses': ['dist', 'angle', 'direct_fk'],
                         'intercept': -1.0, 'mean': [10.0, .5, 0.0], 'scale': [5.0, .25, 1.0], 'coef': [-.5, .8, .2]}}}

    def test_the_richest_known_tier(self):
        base = {'dist': 12.0, 'angle': .6, 'direct_fk': 0}
        full = xg.predict(dict(base, head=1, cross=1), model=self.MODEL)
        self.assertEqual((full['tier'], full['model']), ('full', 'trained'))
        self.assertAlmostEqual(full['xg'], round(1/(1+math.exp(-(-1.0-.1*12.0+.6-1.0-.5))), 3))
        self.assertEqual(xg.predict(dict(base, head=None, cross=1), model=self.MODEL)['tier'], 'context')
        loc = xg.predict(dict(base, head=None, cross=None), model=self.MODEL)
        z = -1.0-.5*(12.0-10.0)/5.0+.8*(.6-.5)/.25
        self.assertEqual(loc['tier'], 'location')
        self.assertAlmostEqual(loc['xg'], round(1/(1+math.exp(-z)), 3))
        self.assertIsNone(xg.predict({'dist': None, 'angle': .6}, model=self.MODEL), 'no place, no value')
        self.assertEqual(xg.predict({}, penalty=True, model=self.MODEL),
                         {'xg': .76, 'tier': 'penalty', 'features': ['penalty'], 'model': 'trained'})

    def test_the_terms(self):
        f = {'dist': 10.0, 'angle': .5, 'head': 1, 'cross': 0, 'rebound': None}
        self.assertEqual((xg.design('angle2', f), xg.design('dist_angle', f)), (.25, 5.0))
        self.assertAlmostEqual(xg.design('logdist', f), math.log(10.0))
        self.assertEqual(xg.design('cross', f), 0.0)
        self.assertIsNone(xg.design('rebound', f), 'unknown stays unknown')
        self.assertEqual(xg.design('head_x_dist', f), 10.0)
        self.assertEqual(xg.design('head_x_angle', dict(f, head=0)), 0.0)
        self.assertIsNone(xg.design('head_x_dist', dict(f, head=None)))
        with self.assertRaises(KeyError):
            xg.design('speed', f)
        about = xg.about(model=self.MODEL)
        self.assertEqual((about['label'], about['model'], about['tiers']['context']),
                         ('PitchIQ estimated xG', 'trained', ['dist', 'angle', 'cross']))
        self.assertTrue(about['note'].startswith('Trained by PitchIQ. '), about['note'])
        self.assertIn('cannot see headers', about['note'])
        noted = xg.about(model=dict(self.MODEL, trainedOn={'shots': 1200, 'dataset': 'some data'}, attribution='Someone (2019).',
                                    licence='CC BY 4.0', evaluation={'tiers': {'full': {'model': {'calibrationSlope': .97}}}}))
        self.assertIn('on 1,200 shots from some data, checked by predicting', noted['note'])
        self.assertIn('calibration slope 0.97;', noted['note'])
        self.assertTrue(noted['note'].endswith('Data: Someone (2019). Licence: CC BY 4.0.'), 'the credit its licence asks for')


class ControlSpell:
    """A ball control spell (soccer/moments/actions.Control) as context_xg reads it."""
    def __init__(self, t0, team, contested=False):
        self.t0, self.team, self.contested = t0, team, contested


def shot_at(t, team='A', x=95.0, y=30.0):
    return {'t': t, 'team': team, 'gx': L if team == 'A' else 0.0, 'x': x, 'y': y}


CROSS = {'kind': 'assist', 'pass': {'type': 'cross'}, 'why': 'the pass that led to it'}


class ContextXg(unittest.TestCase):
    """chance.context_xg: what was known before each shot, and the richest tier it allows."""
    def run_it(self, shots, chances, services, corners=(), controls=(), rebound_from=None):
        A = type('A', (), {'controls': list(controls)})()
        with mock.patch.object(xg, 'load', return_value=TrainedXg.MODEL):
            ch.context_xg(A, shots, chances, services, list(corners), W, rebound_from=rebound_from)
        return chances

    def test_a_cross_and_the_rebound_after_it(self):
        c = self.run_it([shot_at(100.0), shot_at(103.0, x=100.0, y=36.0)], [{'how': 'open_play'}, {'how': 'open_play'}],
                        [CROSS, None])
        self.assertEqual(c[0]['xgContext'], {'cross': 1, 'rebound': 0, 'corner': 0})
        self.assertEqual((c[0]['xgTier'], c[0]['xgModel']), ('context', 'trained'))
        self.assertEqual(c[1]['xgContext'], {'cross': 0, 'rebound': 1, 'corner': 0}, 'a rebound was not crossed')
        won = self.run_it([shot_at(100.0), shot_at(103.0, x=100.0, y=36.0)], [{'how': 'open_play'}, {'how': 'open_play'}],
                          [CROSS, None], controls=[ControlSpell(101.5, 'B')])
        self.assertEqual(won[1]['xgContext'], {'cross': None, 'rebound': 0, 'corner': 0}, 'the other team had it in between')
        self.assertEqual(won[1]['xgTier'], 'location', 'the pass unknown: the tier without it')
        fought = self.run_it([shot_at(100.0), shot_at(103.0)], [{'how': 'open_play'}, {'how': 'open_play'}], [CROSS, None],
                             controls=[ControlSpell(101.5, 'B', contested=True)])
        self.assertEqual(fought[1]['xgContext']['rebound'], 1, 'a contested touch is not a change of possession')
        possible = self.run_it([shot_at(103.0)], [{'how': 'open_play'}], [None], rebound_from=[shot_at(100.0)])
        self.assertEqual(possible[0]['xgContext']['rebound'], 1, 'a possible shot after a counted one')

    def test_a_corner_a_free_kick_a_dribble_and_a_penalty(self):
        corner = {'team': 'A', 'goalX': L, 't': 92.0}
        c = self.run_it([shot_at(100.0)], [{'how': 'open_play'}], [None], corners=[corner])
        self.assertEqual(c[0]['xgContext']['corner'], 1)
        for other in (dict(corner, goalX=0.0), dict(corner, team='B'), dict(corner, t=100.0-xg.CORNER_S-1)):
            c = self.run_it([shot_at(100.0)], [{'how': 'open_play'}], [None], corners=[other])
            self.assertEqual(c[0]['xgContext']['corner'], 0, other)
        fk = self.run_it([shot_at(100.0, x=80.0)], [{'how': 'free_kick'}], [None])
        self.assertEqual((fk[0]['xgContext']['cross'], fk[0]['xgTier']), (0, 'context'))
        dribble = {'kind': None, 'why': 'the shooter had the ball before (no pass to find)'}
        self.assertEqual(self.run_it([shot_at(100.0)], [{'how': 'open_play'}], [dribble])[0]['xgContext']['cross'], 0)
        pen = self.run_it([shot_at(100.0, x=94.0, y=34.0)], [{'how': 'penalty', 'xg': .76}], [None])
        self.assertEqual(pen[0], {'how': 'penalty', 'xg': .76}, 'a penalty keeps its value')


class Aim(unittest.TestCase):
    def test_straight_at_goal_and_wide(self):
        self.assertEqual(sh.aim(90.0, 34.0, 20.0, 0.0, L, W), (0.0, 0.0))
        miss, off = sh.aim(90.0, 34.0, 15.0, 16.0*15.0/15.0, L, W)       # towards (105, 50)
        self.assertAlmostEqual(miss, 50.0-(34+3.66), places=2)
        self.assertGreater(off, 0)
        self.assertEqual(sh.aim(90.0, 34.0, -20.0, 0.0, L, W)[1], 180, 'moving away')

    def test_from_the_side_to_the_far_post(self):
        # the circular angle: a strike from the right of the box at the far post is on target (R1's regression)
        miss, off = sh.aim(95.0, 20.0, 10.0, 17.0, L, W)                  # meets the line at y = 37
        self.assertEqual((miss, off), (0.0, 0.0))


def attempt(t, team='A', x=95.0, y=30.0, fx=104.0, fy=33.0, goal=None):
    return {'t': t, 'team': team, 'x': x, 'y': y, 'flight': {'x': fx, 'y': fy}, 'goalOwn': goal}


class Replays(unittest.TestCase):
    def test_the_same_attempt_again_is_dropped_a_rebound_kept(self):
        first, again = attempt(100.0), attempt(160.0, x=95.8, y=30.5, fx=104.5, fy=34.0)
        rebound = attempt(103.0, x=101.0, y=36.0)
        other = attempt(161.0, team='B', x=10.0, y=30.0, fx=1.0, fy=33.0)
        kept = sh.replays([first, rebound, again, other])
        self.assertEqual([r['t'] for r in kept], [100.0, 103.0, 161.0])
        self.assertIn('replay', again['why'])

    def test_a_goal_and_a_late_repeat_stay(self):
        self.assertEqual(len(sh.replays([attempt(100.0), attempt(110.0, goal=111.0)])), 2)
        self.assertEqual(len(sh.replays([attempt(100.0), attempt(100.0+sh.REPLAY_S+1)])), 2)


class FlightEnd:
    """Ball sightings [(t, x)] after a flight as soccer/events/frames.Frames has them, and the state's stoppage."""
    def __init__(self, seen, stopped=False):
        self.t = np.array([t for t, _ in seen], float)
        self.x = np.array([x for _, x in seen], float)
        self.oi = np.arange(len(seen))
        self._stopped = stopped

    def seen_between(self, a, b):
        return np.flatnonzero((self.t >= a) & (self.t <= b))

    def stopped(self, a, b, names=None):
        return self._stopped


class BackInPlay(unittest.TestCase):
    def test_the_ball_seen_far_from_the_line_soon_after(self):
        fl = {'reason': 'goal_line', 't': 10.0, 'x': L}
        back = FlightEnd([(10.6, 80.0), (11.0, 78.0), (11.5, 75.0), (12.0, 70.0)])
        a = sh.after_line(back, back, fl, L)
        self.assertEqual(a, {'far': 4, 'stopped': False})
        r = {'flight': fl, 'after': a, 'restartOwn': None, 'gx': L}
        self.assertTrue(sh.back_in_play(r))
        self.assertFalse(sh.went_out(r), 'kept in at the line: no corner or goal kick of it')
        near_line = FlightEnd([(10.6, 100.0), (11.0, 99.0), (11.5, 98.0)])
        self.assertEqual(sh.after_line(near_line, near_line, fl, L)['far'], 0)
        self.assertTrue(sh.after_line(back, FlightEnd([], stopped=True), fl, L)['stopped'])
        for change in ({'after': dict(a, stopped=True)}, {'after': dict(a, far=sh.AFTER_MIN_SEEN-1)},
                       {'restartOwn': {'kind': 'goal_kick', 't': 30.0}}):
            self.assertFalse(sh.back_in_play(dict(r, **change)), change)
            self.assertTrue(sh.went_out(dict(r, **change)), change)
        self.assertIsNone(sh.after_line(back, back, {'reason': 'lost', 't': 10.0}, L), 'only a flight that reached the line')


def candidate(t, team='A', att=None, flight_t=None, goal=None, restart=None):
    gx = L if team == 'A' else 0.0
    return {'t': t, 'team': team, 'gx': gx, 'kind': 'touch', 'before': 0.0, 'holder': -1,
            'kicker': {'att': None if att is None else {'d': att}, 'def': None},
            'flight': {'t': flight_t, 'reason': 'goal_line', 'x': gx, 'y': 34.0}, 'goalOwn': goal, 'restartOwn': restart}


class RestartAfter(unittest.TestCase):
    def test_a_still_ball_on_the_penalty_mark_is_no_goal_kick(self):
        # the painted mark tracked as a still ball, then 'kicked' (the tracker back on the real ball): no goal kick of
        # the shot before it (Bosnia v Qatar 1:19:45 and BAR-RMA 32:36 were 'off target' from it)
        F = FlightEnd([])
        F.W = W
        mark = {'t0': 20.0, 't1': 22.0, 'x': L-11.0, 'y': 34.0, 'kind': 'penalty', 'kick_t': 22.4}
        area = {'t0': 30.0, 't1': 33.0, 'x': L-4.0, 'y': 30.0, 'kind': 'goal_kick', 'kick_t': 33.2}
        S = types.SimpleNamespace(events=[])
        self.assertIsNone(sh.restart_after(F, S, [mark], 10.0, L, 0))
        self.assertEqual(sh.restart_after(F, S, [mark, area], 10.0, L, 0), ('goal_kick', 30.0, 'still'))

    def test_the_state_penalty(self):
        S = types.SimpleNamespace(events=[{'type': 'PENALTY_KICK', 't': 98.0}])
        self.assertTrue(sh.state_penalty(S, 100.0))
        self.assertFalse(sh.state_penalty(S, 110.0))
        S = types.SimpleNamespace(events=[{'type': 'GOAL', 't': 101.0, 'evidence': ['a penalty at the left goal at about 100 s']}])
        self.assertTrue(sh.state_penalty(S, 100.0))
        S = types.SimpleNamespace(events=[{'type': 'GOAL', 't': 101.0, 'evidence': ['the ball placed in the left goal mouth']}])
        self.assertFalse(sh.state_penalty(S, 100.0))


class Track:
    """Ball sightings [(t, x, y)] as soccer/events/frames.Frames has them (one frame per sighting)."""
    def __init__(self, seen):
        self.t = np.array([t for t, _, _ in seen], float)
        self.x = np.array([x for _, x, _ in seen], float)
        self.y = np.array([y for _, _, y in seen], float)
        self.oi = np.arange(len(seen))

    def frame(self, t):
        return int(np.argmin(np.abs(self.t-t)))


class StrikePlace(unittest.TestCase):
    # the ball last seen at (12, 41), lost 0.67 s, seen again 1.4 m from the goal line moving at 20 m/s (Bosnia v Qatar
    # 1:38:11: placed where it reappeared, xG .87)
    seen = [(10.0, 12.0, 41.0), (10.67, 1.4, 32.8)]
    v = ((1.4-12.0)/.67, (32.8-41.0)/.67)

    def test_the_shooter_found_along_the_line(self):
        F = Track(self.seen)
        who = {'att': {'t': 10.17, 'x': 9.0, 'y': 39.0, 'd': 1.0}}
        s = sh.strike_place(F, 1, *self.v, who)
        self.assertEqual(s['how'], 'line')
        self.assertAlmostEqual(s['x'], 1.4-self.v[0]*.5, places=6)
        self.assertIsNone(sh.strike_place(F, 1, *self.v, {'att': {'t': 10.67, 'd': 1.0}}), 'struck where it was seen')

    def test_the_sighting_before_the_gap_on_the_line(self):
        F = Track(self.seen)
        s = sh.strike_place(F, 1, *self.v, {'att': None})
        self.assertEqual((s['how'], s['x'], s['y']), ('before', 12.0, 41.0))
        off = Track([(10.0, 12.0, 50.0), (10.67, 1.4, 32.8)])
        self.assertEqual(sh.strike_place(off, 1, *self.v, {'att': None})['how'], 'unknown', 'not on the line')
        fast = Track([(10.3, 25.0, 51.0), (10.67, 1.4, 32.8)])
        self.assertEqual(sh.strike_place(fast, 1, *self.v, {'att': None})['how'], 'unknown', 'too fast to be one flight')

    def test_the_record_without_a_known_place(self):
        r = {'strike': {'x': None, 'y': None, 't': None, 'how': 'unknown'}, 'x': 1.4, 'y': 32.8}
        self.assertTrue(layer._struck(None, r)['placeUnknown'])
        self.assertIn('not known', layer._place_note('', layer._struck(None, r)))
        seen = {'strike': None, 'x': 1.4}
        self.assertIs(layer._struck(None, seen), seen, 'a seen strike keeps its row')


class Fold(unittest.TestCase):
    def test_nobody_seen_striking_it_right_after_is_the_same_attempt(self):
        first = candidate(100.0, att=.5, flight_t=101.0)
        going_on = candidate(101.3, flight_t=102.5, restart={'kind': 'corner', 't': 130.0})
        self.assertEqual([r['t'] for r in sh.fold([going_on, first])], [100.0])
        self.assertEqual((first['restartOwn'], first['merged']), ({'kind': 'corner', 't': 130.0}, [101.3]))
        self.assertIs(first['continued'], going_on)
        self.assertIn('going on', going_on['why'])
        for other in (candidate(101.3, att=.4, flight_t=102.5), candidate(101.0+sh.FOLD_S+.2, flight_t=103.0),
                      candidate(101.3, team='B', flight_t=102.5), candidate(101.3, flight_t=102.0, goal=102.0)):
            self.assertEqual(len(sh.fold([candidate(100.0, att=.5, flight_t=101.0), other])), 2, other)


class FoldAfterTheKeeper(unittest.TestCase):
    """The ball seen again moving soon after a flight that ended at the keeper or in the goal mouth: the same attempt,
    whoever stood near its line (PSG v Bayern 05:12, the ball in the keeper's hands; 89:40, in the net, given the goal
    while the strike that went in was called saved)."""

    def pair(self, gap, kind='appear', keeper='hands', goal=None):
        first = candidate(100.0, att=.5, flight_t=101.0)
        first['keeper'] = keeper
        later = candidate(101.0+gap, att=1.5, flight_t=101.0+gap+.3, goal=goal)
        later['kind'] = kind
        return first, later

    def test_it_is_folded_and_its_goal_goes_to_the_strike(self):
        first, later = self.pair(1.5, goal=103.0)
        self.assertEqual([r['t'] for r in sh.fold([later, first])], [100.0])
        self.assertEqual(first['goalOwn'], 103.0)

    def test_a_seen_strike_one_after_the_window_or_after_a_flight_elsewhere_is_not(self):
        for kw in ({'gap': 1.5, 'kind': 'touch'}, {'gap': sh.FOLD_ON_S+.3}, {'gap': 1.5, 'keeper': None}):
            first, later = self.pair(**kw)
            if kw.get('keeper', 'hands') is None:
                first['flight']['reason'] = 'touch'
            self.assertEqual(len(sh.fold([first, later])), 2, kw)


class TightAngle(unittest.TestCase):
    """An attempt struck from where the goal mouth was seen under TIGHT_DEG: possible at most (PSG v Bayern 05:10, 22:32,
    31:36, 100:00: crosses along the goal line, a ball on the byline, the corner kick itself)."""

    def row(self, x, y, goal=None):
        r = candidate(100.0, goal=goal)
        r.update(x=x, y=y, why='confirmed by keeper', decision='shot', evidence=['keeper'], conf=.65)
        return r

    def test_from_the_byline_or_the_corner_it_is_possible(self):
        byline, corner = self.row(L-.2, 40.1), self.row(L-2.2, W-.8)
        kept, out = sh.tight([byline, corner], W)
        self.assertEqual((kept, [r['decision'] for r in out]), ([], ['possible', 'possible']))
        self.assertEqual(out[0]['evidence'], [])
        self.assertIn('cross', out[0]['why'])

    def test_a_narrow_real_one_or_a_goal_stays(self):
        narrow, goal = self.row(L-5.9, W-51.4), self.row(L-.2, 40.1, goal=101.0)
        self.assertEqual(sh.tight([narrow, goal], W), ([narrow, goal], []))


class UnseenGoals(unittest.TestCase):
    def test_a_goal_with_no_strike_seen_is_still_a_shot(self):
        data = type('Data', (), {'length': L, 'width': W, 'periods': [], 'sample_at': lambda self, t: 0})()
        F, engine = type('F', (), {'T': {}})(), type('Engine', (), {'ctx': {}})()
        S = sh.State({'timeline': [], 'events': [
            {'type': 'GOAL', 't': 100.0, 'team': 'A', 'evidence': ['the ball placed in the right goal mouth at 104 s, no play after it']},
            {'type': 'GOAL', 't': 300.0, 'team': 'B', 'evidence': ['a penalty at the left goal at about 300 s: the players set out for it 3.0 s (law 14)']},
            {'type': 'GOAL', 't': 500.0, 'team': 'A', 'evidence': []},
            {'type': 'GOAL', 't': 700.0, 'team': 'A', 'evidence': [], 'status': 'removed'}]})
        got = layer._unseen_goals(F, data, engine, None, S, [{'goalOwn': 500.0}])
        self.assertEqual([(r['t'], r['team'], r['goal'], r['outcome'], r['counted'], r['tier']) for r in got],
                         [(99.0, 'A', 'R', 'goal', True, 'goal'), (299.0, 'B', 'L', 'goal', True, 'goal')],
                         'the third has its strike; the fourth was taken back')
        self.assertEqual((got[0]['x'], got[0]['xg'], got[0]['inBox']), (None, None, None), 'no place, no xG')
        pen = got[1]
        self.assertEqual((pen['x'], pen['y'], pen['dist'], pen['setPiece'], pen['how'], pen['inBox']), (11.0, 34.0, 11.0, 'penalty', 'penalty', True))
        self.assertEqual(pen['xg'], xg.predict({}, penalty=True)['xg'])


class FakeState:
    """The match state's timeline [(t0, t1, state)] as soccer/events/shots.State has it."""
    def __init__(self, spells):
        self.t0 = np.array([a for a, _, _ in spells], float)
        self.t1 = np.array([b for _, b, _ in spells], float)
        self.name = [n for _, _, n in spells]


class Control:
    """A ball control spell (soccer/moments/actions.Control) at sample s, with the ball at `at`."""
    def __init__(self, s, t0, team, at):
        self.s0 = self.s1 = s
        self.t0, self.team, self.at = t0, team, at


class FakeEngine:
    """engine.actions with its controls and the ball at a sample."""
    def __init__(self, controls):
        self.actions, self.controls = self, controls

    def ball(self, s):
        return next((c.at for c in self.controls if c.s0 == s), None)


class Corners(unittest.TestCase):
    FLAG = (0.0, 68.0)

    def test_the_last_kick_at_the_flag_is_the_corner(self):
        cands = [{'t': 100.0, 'src': 'ball', 'kick': True, 'corner': self.FLAG},
                 {'t': 100.0, 'src': 'layout', 'corner': self.FLAG},
                 {'t': 112.0, 'src': 'still', 'kick': True, 'still_s': 7.0, 'corner': self.FLAG}]
        groups = co.group(cands)
        self.assertEqual([len(g['items']) for g in groups], [3], 'the ball walked to the arc and then kicked: one corner')
        self.assertTrue(co.accepted(groups[0]))
        self.assertEqual(co.kick_of(groups[0]), (112.0, self.FLAG, 'placed'))
        g = {'t0': 100.0, 'items': [{'t': 100.0, 'src': 'still', 'kick': True, 'still_s': 4.0, 'corner': self.FLAG},
                                    {'t': 100.2, 'src': 'ball', 'kick': True, 'corner': self.FLAG},
                                    {'t': 109.0, 'src': 'ball', 'kick': True, 'corner': self.FLAG}]}
        self.assertEqual(co.kick_of(g), (100.0, self.FLAG, 'placed'), 'a touch seconds after a placed kick is play')

    def test_a_layout_forming_again_after_a_kick_was_a_set_up_touch(self):
        g = {'t0': 100.0, 'items': [{'t': 101.0, 'src': 'still', 'kick': True, 'still_s': 5.0, 'corner': self.FLAG}]}
        self.assertEqual(co.kick_of(g, {self.FLAG: [[95.0, 101.5], [102.0, 102.4]]}), (101.0, self.FLAG, 'placed'))
        self.assertEqual(co.kick_of(g, {self.FLAG: [[95.0, 99.0], [110.0, 111.0], [117.0, 118.0]]}), (117.0, self.FLAG, 'layout'))
        self.assertEqual(co.kick_of(g, {self.FLAG: [[95.0, 99.0], [126.0, 127.0]]})[2], 'placed', 'after the corner\'s signals')
        self.assertEqual(co.kick_of(g, {self.FLAG: [[117.0, 118.0]]}, played=lambda a, b: True), (101.0, self.FLAG, 'placed'),
                         'play went on in between: that kick was a corner, the layout the next one\'s')
        S = FakeState([(0.0, 50.0, 'IN_PLAY'), (50.0, 60.0, 'POSSIBLE_STOPPAGE'), (60.0, 62.0, 'IN_PLAY'),
                       (62.0, 79.0, 'OUT_OF_PLAY'), (79.0, 200.0, 'IN_PLAY')])
        self.assertFalse(co.in_play_between(S, 55.0, 78.0), 'two seconds of play is a blip')
        self.assertTrue(co.in_play_between(S, 55.0, 85.0))
        self.assertTrue(co.in_play_between(S, 40.0, 52.0))

    def test_went_out_at_the_stoppage_start(self):
        S = FakeState([(0.0, 50.0, 'IN_PLAY'), (50.0, 60.0, 'POSSIBLE_STOPPAGE'), (60.0, 62.0, 'IN_PLAY'),
                       (62.0, 79.0, 'OUT_OF_PLAY'), (79.0, 200.0, 'IN_PLAY')])
        self.assertEqual(co.stoppage_start(S, 80.0), 50.0, 'an in-play blip and the restart a moment early included')
        self.assertIsNone(co.stoppage_start(S, 90.0), 'play on for seconds before it')
        self.assertEqual(co.awarded(S, 80.0, 0.0, team='A'), {'t': 50.0, 'source': 'state', 'shot_t': None})
        shot = {'t': 45.0, 'team': 'A', 'gx': 0.0, 'flight': {'t': 46.0, 'reason': 'goal_line', 'x': 0.0},
                'restartOwn': {'kind': 'corner', 't': 80.0}}
        self.assertEqual(co.awarded(S, 80.0, 0.0, shots=[shot], team='A'), {'t': 46.0, 'source': 'shot', 'shot_t': 45.0})
        self.assertEqual(co.awarded(S, 80.0, 0.0, shots=[shot], team='A', before=[60.0])['source'], 'state',
                         'an earlier corner came from that shot')
        self.assertEqual(co.awarded(S, 80.0, L, shots=[shot], team='A')['source'], 'state', 'a shot at the other end')
        self.assertTrue(co.no_restart(S, 63.0), 'the ball kept out of play after it')
        self.assertFalse(co.no_restart(S, 76.0))

    def test_played_short_not_delivered_into_the_box(self):
        Engine = FakeEngine

        class Data:
            width = W

        def frames(path):
            F = type('F', (), {})()
            F.t = np.array([t for t, _, _ in path], float)
            F.x = np.array([x for _, x, _ in path], float)
            F.y = np.array([y for _, _, y in path], float)
            F.oi = np.arange(len(path))
            F.seen_between = lambda a, b: np.flatnonzero((F.t >= a) & (F.t <= b))
            return F
        ground = frames([(100.5, 6.0, 60.0), (101.0, 12.0, 56.0)])
        mate = Control(2, 101.5, 'A', (14.0, 57.0))
        self.assertTrue(co.played_short(ground, Data, Engine([mate]), 100.0, 'A', 0.0, self.FLAG))
        self.assertFalse(co.played_short(ground, Data, Engine([Control(2, 101.5, 'B', (14.0, 57.0))]), 100.0, 'A', 0.0, self.FLAG))
        into_box = frames([(100.5, 6.0, 40.0), (101.0, 12.0, 56.0)])
        self.assertFalse(co.played_short(into_box, Data, Engine([mate]), 100.0, 'A', 0.0, self.FLAG), 'the ball went into the box')
        taker = Control(1, 100.4, 'A', (1.0, 67.0))
        self.assertTrue(co.played_short(ground, Data, Engine([taker, mate]), 100.0, 'A', 0.0, self.FLAG), 'not the taker\'s touch')
        late = Control(3, 107.0, 'A', (14.0, 57.0))
        self.assertFalse(co.played_short(ground, Data, Engine([late]), 100.0, 'A', 0.0, self.FLAG))

    def test_one_signal_is_not_enough_except_the_state_or_a_placed_ball(self):
        one = lambda *c: {'t0': c[0]['t'], 'items': list(c)}  # noqa: E731
        self.assertFalse(co.accepted(one({'t': 1.0, 'src': 'ball'})))
        self.assertFalse(co.accepted(one({'t': 1.0, 'src': 'ball'}, {'t': 1.0, 'src': 'shot'})), 'a shot is not a second signal')
        self.assertTrue(co.accepted(one({'t': 1.0, 'src': 'state'})))
        self.assertFalse(co.accepted(one({'t': 1.0, 'src': 'still', 'still_s': 1.0})))
        self.assertTrue(co.accepted(one({'t': 1.0, 'src': 'still', 'still_s': co.STILL_STRONG_S})))


class PassTypes(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(ps.pass_type((92.0, 5.0), (100.0, 34.0), L, L, W, False), 'cross')
        self.assertEqual(ps.pass_type((102.0, 22.0), (93.0, 32.0), L, L, W, False), 'cutback')
        self.assertEqual(ps.pass_type((70.0, 34.0), (90.0, 30.0), L, L, W, True), 'through_ball')
        self.assertEqual(ps.pass_type((70.0, 34.0), (72.0, 50.0), L, L, W, True), 'pass', 'not forward enough')
        self.assertEqual(ps.pass_type((13.0, 5.0), (5.0, 34.0), 0.0, L, W, False), 'cross', 'towards the other goal alike')
        self.assertEqual(ps.pass_type(None, (5.0, 34.0), 0.0, L, W, False), 'pass')


class PassMatch:
    """A few seconds at 10 frames a second for soccer/events/offside.detect: team A (code 0) attacks the goal at x = L;
    A's raw 5 passes at 1.0 s from (60, 34) at (12, -6) m/s; A's attacker `raw` stands at (84, 20) at the pass, 4 m
    beyond B's second-last defender (x = 80; B's keeper at 103), and walks onto the ball's path at (84, 22) at 3.0 s;
    the ball runs on to (96, 16) at 4.0 s and is not touched again."""
    FPS = 10.0

    def __init__(self, raw=9):
        self.L, self.W = L, W
        self.t = np.arange(0.0, 8.0, 1/self.FPS)
        self.n = len(self.t)
        self.oi = np.arange(self.n)
        self.raw_id = raw
        b = np.array([self.ball(t) for t in self.t])
        self.x, self.y = b[:, 0], b[:, 1]
        v = np.array([(0.0, 0.0) if t < 1.0 else (12.0, -6.0) for t in self.t])
        self.va = v
        self.sa = np.hypot(v[:, 0], v[:, 1])

    @staticmethod
    def ball(t):
        return (60.0, 34.0) if t < 1.0 else (60.0+12.0*(t-1.0), 34.0-6.0*(t-1.0))

    def people(self, t):
        a = min(1.0, max(0.0, (t-1.0)/2.0))
        return [(103.0, 34.0, 1, True, 20), (80.0, 30.0, 1, False, 21), (79.0, 40.0, 1, False, 22),
                (59.5, 34.0, 0, False, 5), (84.0, 20.0+2.0*a, 0, False, self.raw_id)]

    def frame(self, t):
        return int(min(self.n-1, max(0, round(t*self.FPS))))

    def touches(self):
        return np.array([self.frame(1.0)])

    def goal_of(self, team, t):
        return L if team == 'A' else 0.0

    def players(self, i):
        p = self.people(float(self.t[i]))
        return (np.array([q[0] for q in p], float), np.array([q[1] for q in p], float), np.array([q[2] for q in p], int),
                np.array([q[3] for q in p], bool), np.array([q[4] for q in p], int))

    def near(self, i):
        bx, by = float(self.x[i]), float(self.y[i])
        out = []
        for x, y, team, gk, r in self.people(float(self.t[i])):
            d = math.hypot(x-bx, y-by)
            if d <= 6.0:
                out.append({'d': d, 'dp': d, 'team': team, 'gk': gk, 'hands': False, 'x': x, 'y': y, 'raw': r, 'pid': r})
        return out

    def ball_at(self, t, tol):
        k = self.frame(t)
        return float(self.x[k]), float(self.y[k])

    def seen_between(self, t0, t1):
        return np.flatnonzero((self.t >= t0) & (self.t <= t1))


class Offside(unittest.TestCase):
    DEF = [(103.0, 34.0, 1, True, 20), (88.0, 20.0, 1, False, 21), (86.0, 40.0, 1, False, 22), (80.0, 34.0, 1, False, 23)]

    def test_involved_by_reaching_the_ball_and_confirmed_by_the_free_kick(self):
        S = sh.State({'timeline': [{'t0': 0.0, 't1': 100.0, 'state': 'IN_PLAY'}], 'events': []})
        free_kick = [{'t0': 8.0, 't1': 9.0, 'x': 84.0, 'y': 21.0, 'kind': 'field', 'kick_t': 9.5}]
        got = of.detect(PassMatch(), S, free_kick)
        self.assertEqual([(r['raw'], r['status'], r['margin']) for r in got], [(9, 'confirmed', 4.0)],
                         'the ball went on 12 m past where he stood, but he reached it first')
        self.assertEqual(got[0]['confirm']['source'], 'ball')
        possible = of.detect(PassMatch(), S, [])
        self.assertEqual([(r['raw'], r['status']) for r in possible], [(9, 'possible')], 'no restart, 4 m beyond: possible')
        rejected = []
        self.assertEqual(of.detect(PassMatch(raw=-1), S, free_kick, rejected=rejected), [],
                         'an unidentified track is nobody: not matched to the attacker')
        self.assertEqual([r['why'] for r in rejected], ['no attacker in an offside position played the ball next'])

    def test_a_ball_placed_and_adjusted_is_one_dead_ball(self):
        still = [{'t0': 10.0, 't1': 12.0, 'x': 6.8, 'y': 40.6, 'kind': 'goal_kick', 'kick_t': None},
                 {'t0': 12.3, 't1': 15.0, 'x': 7.7, 'y': 40.0, 'kind': 'field', 'kick_t': None},
                 {'t0': 15.4, 't1': 19.0, 'x': 10.5, 'y': 39.5, 'kind': 'field', 'kick_t': 19.2},
                 {'t0': 19.6, 't1': 21.0, 'x': 10.6, 'y': 39.5, 'kind': 'field', 'kick_t': 21.5},
                 {'t0': 30.0, 't1': 31.0, 'x': 40.0, 'y': 39.5, 'kind': 'field', 'kick_t': None}]
        dead = of.dead_balls(still)
        self.assertEqual([(d['t0'], d['kick_t'], d['kind'], d['x']) for d in dead],
                         [(10.0, 19.2, 'field', 10.5), (19.6, 21.5, 'field', 10.6), (30.0, None, 'field', 40.0)],
                         'kicked: the next spell is another ball; far away: another')

    def test_the_line_is_the_second_last_opponent(self):
        F = FakeFrames(self.DEF, (70.0, 34.0))
        line, how = of.line_at(F, 0, 0, L)
        self.assertEqual(line, 88.0)
        self.assertIn('keeper placed', how)
        F = FakeFrames(self.DEF[1:], (70.0, 34.0))
        self.assertEqual(of.line_at(F, 0, 0, L), (88.0, 'the last outfield defender (keeper not placed: taken to be behind)'))
        self.assertEqual(of.line_at(FakeFrames(self.DEF[:2], (70.0, 34.0)), 0, 0, L)[0], 88.0, 'the keeper and one defender')
        self.assertEqual(of.line_at(FakeFrames(self.DEF[:1], (70.0, 34.0)), 0, 0, L), (None, 'one defender placed'))
        few = [q for q in self.DEF[1:] if q[0] > L/2][:of.KEEPER_MISSING_MIN-1]
        self.assertIsNone(of.line_at(FakeFrames(few, (70.0, 34.0)), 0, 0, L)[0], 'too few to tell without the keeper')

    def test_who_is_in_an_offside_position(self):
        att = [(91.0, 30.0, 0, False, 1), (88.5, 40.0, 0, False, 2), (40.0, 34.0, 0, False, 3), (70.0, 34.0, 0, False, 4)]
        F = FakeFrames(self.DEF+att, (70.0, 34.0))
        offs, how, line = of.at_pass(F, 0, 0, L, passer_raw=4)
        got = {o['raw']: (round(o['margin'], 1), o['clear']) for o in offs}
        self.assertEqual(got, {1: (3.0, True), 2: (.5, False)})
        # level with or behind the ball: never offside
        F = FakeFrames(self.DEF+att, (92.0, 34.0))
        self.assertEqual([o['raw'] for o in of.at_pass(F, 0, 0, L, passer_raw=4)[0]], [])

    def test_towards_the_other_goal(self):
        mirror = [(L-x, y, t, g, r) for x, y, t, g, r in self.DEF]
        F = FakeFrames([(x, y, 0 if t == 1 else 1, g, r) for x, y, t, g, r in mirror]+[(L-91.0, 30.0, 1, False, 1)], (L-70.0, 34.0))
        offs = of.at_pass(F, 0, 1, 0.0)[0]
        self.assertEqual([(o['raw'], round(o['margin'], 1)) for o in offs], [(1, 3.0)])


class KeeperPass(PassMatch):
    """PassMatch with the pass played by A's keeper (raw 5)."""
    def people(self, t):
        return [(q[0], q[1], q[2], True, q[4]) if q[4] == 5 else q for q in super().people(t)]


class Challenge(PassMatch):
    """PassMatch where B's raw 24 runs from (70, 20) to (96.5, 14.8) and plays the ball at 4.0 s while A's raw 9 (run)
    runs on beside the ball's path to 1.8 m from it, never within reach before; or stays at (84, 20) (not run)."""
    def __init__(self, raw=9, run=True):
        self.run = run
        super().__init__(raw)

    def people(self, t):
        a = min(1.0, max(0.0, (t-1.0)/3.0))
        r = a if self.run else 0.0
        return [(103.0, 34.0, 1, True, 20), (80.0, 30.0, 1, False, 21), (79.0, 40.0, 1, False, 22),
                (70.0+26.5*a, 20.0-5.2*a, 1, False, 24), (59.5, 34.0, 0, False, 5),
                (84.0+12.8*r, 20.0-2.4*r, 0, False, self.raw_id)]

    def touches(self):
        return np.array([self.frame(1.0), self.frame(4.0)])


class OverHeads(PassMatch):
    """PassMatch with a touch at 2.0 s where nobody is at the ball (a lofted ball's ground point passing over)."""
    def touches(self):
        return np.array([self.frame(1.0), self.frame(2.0), self.frame(3.0)])


class Close(PassMatch):
    """PassMatch with A's attacker 0.5 m beyond B's second-last defender at the pass (80.5, 20), reaching the ball's path
    at (84, 22) at 3.0 s."""
    def people(self, t):
        a = min(1.0, max(0.0, (t-1.0)/2.0))
        return [(103.0, 34.0, 1, True, 20), (80.0, 30.0, 1, False, 21), (79.0, 40.0, 1, False, 22),
                (59.5, 34.0, 0, False, 5), (80.5+3.5*a, 20.0+2.0*a, 0, False, self.raw_id)]


class OffsideInvolvement(unittest.TestCase):
    S = sh.State({'timeline': [{'t0': 0.0, 't1': 100.0, 'state': 'IN_PLAY'}], 'events': []})

    def test_a_keepers_kick_is_a_pass(self):
        got = of.detect(KeeperPass(), self.S, [])
        self.assertEqual([(r['raw'], r['passer_raw'], r['status']) for r in got], [(9, 5, 'possible')])
        goal_kick = [{'t0': -5.0, 't1': .9, 'x': 60.0, 'y': 34.0, 'kind': 'goal_kick', 'kick_t': 1.0}]
        self.assertEqual(of.detect(KeeperPass(), self.S, goal_kick), [], 'law 11.3: not straight from a goal kick')

    def test_involved_by_challenging_an_opponent_for_the_ball(self):
        free_kick = [{'t0': 8.0, 't1': 9.0, 'x': 96.0, 'y': 16.5, 'kind': 'field', 'kick_t': 9.5}]
        got = of.detect(Challenge(), self.S, free_kick)
        self.assertEqual([(r['raw'], r['status'], r['involved']) for r in got],
                         [(9, 'confirmed', 'challenging an opponent for the ball')])
        rejected = []
        self.assertEqual(of.detect(Challenge(run=False), self.S, free_kick, rejected=rejected), [], 'nowhere near it')
        self.assertEqual([r['why'] for r in rejected], ['no attacker in an offside position played the ball next'])

    def test_where_the_ball_went_next_is_a_touch_with_somebody_at_it(self):
        F = OverHeads()
        tq = F.touches()
        place, t_next = of._next_place(F, int(tq[0]), 1.0, F.t[F.oi[tq]])
        self.assertEqual((round(place[0], 1), round(place[1], 1), round(t_next, 1)), (84.0, 22.0, 3.0))

    def test_too_close_to_measure_counts_only_on_the_restart(self):
        free_kick = [{'t0': 8.0, 't1': 9.0, 'x': 84.0, 'y': 21.0, 'kind': 'field', 'kick_t': 9.5}]
        got = of.detect(Close(), self.S, free_kick)
        self.assertEqual([(r['raw'], r['status'], r['margin'], r['close']) for r in got], [(9, 'confirmed', .5, True)],
                         'half a metre: within the camera error, but play stopped and B restarted there')
        rejected = []
        self.assertEqual(of.detect(Close(), self.S, [], rejected=rejected), [], 'no restart: never listed as possible')
        self.assertEqual([r['why'] for r in rejected], [f'no stoppage confirmed it and the margin is under {of.CLEAR_POSSIBLE_M:g} m'])
        clear = of.detect(PassMatch(), self.S, free_kick)
        self.assertEqual([(r['margin'], r['close']) for r in clear], [(4.0, False)])

    def test_a_free_kick_is_taken_inside_the_field(self):
        F = PassMatch()
        self.assertTrue(of._in_field(F, L+of.FIELD_TOL_M-.1, 30.0), 'on the line within the camera error')
        self.assertFalse(of._in_field(F, L+of.FIELD_TOL_M+1.5, 30.0), 'a ball standing behind the goal line')
        self.assertFalse(of._in_field(F, 50.0, -of.FIELD_TOL_M-.5), 'beyond the touchline')
        free_kick = [{'t0': 8.0, 't1': 9.0, 'x': 84.0, 'y': 21.0, 'kind': 'field', 'kick_t': 9.5}]
        with mock.patch.object(of, '_in_field', return_value=False):
            self.assertEqual([(r['status']) for r in of.detect(PassMatch(), self.S, free_kick)], ['possible'],
                             'the restart outside the field does not confirm it')

    def test_the_free_kick_near_where_the_player_became_involved(self):
        who = {'x': 84.0, 'y': 20.0}
        self.assertTrue(of._near_offence(84.0+of.PLACE_M-.5, 20.0, who, None))
        far = (84.0+of.PLACE_M+5.0, 20.0)
        self.assertFalse(of._near_offence(*far, who, None))
        self.assertTrue(of._near_offence(*far, who, (far[0]-1.0, 20.0)), 'near where the ball went next')


class Situation(unittest.TestCase):
    def test_the_goal_mouth_left_open(self):
        self.assertEqual(ch._open_share(94.0, 34.0, L, 34.0, []), 1.0)
        one = ch._open_share(94.0, 34.0, L, 34.0, [(100.0, 34.0)])
        goal = 2*math.atan(3.66/11.0)
        self.assertAlmostEqual(one, 1-2*math.atan(.25/6.0)/goal, places=6)
        self.assertEqual(ch._open_share(94.0, 34.0, L, 34.0, [(100.0, 34.0), (100.0, 34.0)]), one, 'one body counted once')
        self.assertAlmostEqual(ch._open_share(11.0, 34.0, 0.0, 34.0, [(5.0, 34.0)]), one, places=6, msg='the other goal alike')

    def test_the_lane(self):
        self.assertTrue(ch._in_lane(100.0, 34.0, 94.0, 34.0, L, 34.0))
        self.assertFalse(ch._in_lane(100.0, 45.0, 94.0, 34.0, L, 34.0))
        self.assertFalse(ch._in_lane(90.0, 34.0, 94.0, 34.0, L, 34.0), 'behind the ball')

    def test_a_penalty_is_a_penalty(self):
        F = FakeFrames([(104.0, 34.0, 1, True, 9)], (94.0, 34.0))
        r = {'i': 0, 'team': 'A', 'gx': L, 'x': 94.0, 'y': 34.0, 'stillBefore': 50.0, 'statePenalty': True}
        still = [{'t1': 50.0, 'kind': 'penalty'}]
        c = ch.chance(F, still, r, W)
        self.assertEqual(c['how'], 'penalty')
        if xg.load() is None:
            self.assertEqual((c['xg'], c['xgModel']), (xg.PENALTY_FALLBACK, 'fallback'))
        # a ball still on the mark without the match state's penalty (the players' law-14 layout): a free kick there, or
        # the painted mark (amateur 76:37: a free kick with a wall, given penalty xG before)
        self.assertEqual(ch.chance(F, still, dict(r, statePenalty=False), W)['how'], 'free_kick')
        self.assertEqual(c['situation']['keeper']['toGoal'], 1.0)
        self.assertEqual(ch.chance(F, [{'t1': 50.0, 'kind': 'field'}], r, W)['how'], 'free_kick')
        self.assertEqual(ch.chance(F, [], r, W)['how'], 'open_play')


class Table(unittest.TestCase):
    def test_the_optional_columns(self):
        T = {'t': np.arange(4)/25.0, 'nr_dp': np.array([1.0, 2.0]), 'nr_start': np.array([0, 1, 2, 2, 2])}
        out = fr._with_defaults(T)
        self.assertEqual(len(out['nr_di']), 2)
        self.assertTrue(np.all(np.isinf(out['nr_di'])))
        self.assertEqual(list(out['nr_raw']), [-1, -1])
        self.assertEqual(list(out['rw_start']), [0, 0, 0, 0, 0])
        self.assertEqual(out['raw_ids'], [])
        self.assertNotIn('nr_di', T, 'the given table is not changed')


if __name__ == '__main__':
    unittest.main()
