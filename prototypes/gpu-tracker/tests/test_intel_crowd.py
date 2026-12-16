"""The team players without an identity in the match state's team checks (fullmatch/crowd.py, gamestate.Features), and
the centre-spot tolerance that grows with the camera zoomed out (Features.spot_tol), on synthetic matches
(tests/intel_synth.py).

Run:  python -m unittest test_intel_crowd          (from this directory)
"""
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from fullmatch import crowd as cr, gamestate as gs, halftime as ht  # noqa: E402
import intel_synth as S  # noqa: E402


def match(seconds=160.0):
    m = S.Match(seconds=seconds)
    m.team('A')
    m.team('B')
    return m


def crowd_of(data, scene, hidden, t0, t1, extra=()):
    """A Crowd on the data's samples: the people `hidden` (scene indexes, their places taken from `scene` before they
    were hidden) seen without an identity from t0 to t1, plus `extra` rows (team code, keeper, x, y) on every sample."""
    ptr, team, keeper, x, y, vx, vy = [0], [], [], [], [], [], []
    for s in range(data.samples):
        t = float(data.t[s])
        rows = []
        if t0 <= t < t1:
            k = scene['k'](t)
            for pid in hidden:
                p, q = scene['pos'][pid][k], scene['pos'][pid][max(k-1, 0)]
                v = (p-q)*scene['fps']
                rows.append((2 if scene['team'][pid] == 'B' else 1, False, p[0], p[1], v[0], v[1]))
        rows += [(c, kp, px, py, 0.0, 0.0) for c, kp, px, py in extra]
        for c, kp, px, py, a, b in rows:
            team.append(c)
            keeper.append(kp)
            x.append(px)
            y.append(py)
            vx.append(a)
            vy.append(b)
        ptr.append(len(team))
    f = np.array
    return cr.Crowd({'t': f(data.t), 'frame': f(data.frame), 'ptr': f(ptr, np.int64), 'team': f(team, np.int8),
                     'keeper': f(keeper, bool), 'x': f(x, float), 'y': f(y, float), 'vx': f(vx, float),
                     'vy': f(vy, float), 'sigma': np.full(len(x), .5)})


def scene_copy(m):
    s = m.scene
    return {'pos': {i: s.pos[i].copy() for i in range(len(s.people))}, 'k': s.k,
            'team': {i: p['team'] for i, p in enumerate(s.people)}, 'fps': float(getattr(s, 'fps', 25.0))}


def analyse(m, crowd=None):
    data, index = m.build()
    settings = ht.defaults(index)
    ht.apply_to_data(data, index, settings)
    possession = {'deadSpells': sorted(getattr(m, 'spells', []), key=lambda s: s['t0'])}
    return gs.analyse(data, possession, settings, index, crowd=crowd), data


def events(result, kind):
    return [e for e in result['events'] if e['type'] == kind and not e.get('periodStart')]


class CrowdCounts(unittest.TestCase):
    def test_players_without_an_identity_count_in_the_team_checks(self):
        m = match()
        S.live(m, 10, 150)
        data, index = m.build()
        team_of = {p['id']: p.get('team') for p in data.people}
        keeper_of = {p['id']: p.get('role') == 'GOALKEEPER' for p in data.people}
        bare = gs.Features(data, team_of, keeper_of, set())
        extra = [(1, False, 30.0, 20.0), (1, False, 40.0, 50.0), (2, False, 70.0, 30.0),   # on the pitch: counted
                 (1, True, 2.0, 34.0),                                                     # a keeper: not outfield
                 (2, False, 50.0, -4.0)]                                                   # by the touchline: no player
        full = gs.Features(data, team_of, keeper_of, set(), crowd=crowd_of(data, scene_copy(m), (), 0, 0, extra))
        seen = bare.nA > 0
        self.assertTrue(seen.any())
        np.testing.assert_array_equal(full.idA[seen], bare.nA[seen])           # the identified ones, as before
        np.testing.assert_array_equal(full.nA[seen], bare.nA[seen]+2)
        np.testing.assert_array_equal(full.nB[seen], bare.nB[seen]+1)

    def test_a_match_with_nobody_identified_counts_its_crowd(self):
        # the full suite's assembly test: no identity at all (data.people empty) made the team checks fail ('~' on an
        # empty float array), so the match state was not made
        m = S.Match(seconds=60.0)
        data, index = m.build()
        self.assertEqual(len(data.people), 0)
        F = gs.Features(data, {}, {}, set(), crowd=crowd_of(data, None, (), 0, 0, [(1, False, 30.0, 20.0), (2, False, 70.0, 30.0)]))
        self.assertTrue((F.nA == 1).all() and (F.nB == 1).all())
        self.assertTrue((F.idA == 0).all() and (F.idB == 0).all())

    def test_the_kick_off_after_a_goal_is_found_with_identities_lost_at_the_celebration(self):
        # team A scores at 69.6 s; from the celebration on the tracker keeps an identity on only 2 of team B's outfield
        # players (Bosnia v Qatar, Dec 10: team B fell to 0-1 identified at both goals); the detector still sees them all
        def build():
            m = match()
            S.live(m, 10, 70)
            S.ball_path(m, 66, 70, (85.0, 33.0), (104.5, 34.0))
            S.live(m, 70, 78, speed=3.5)
            S.kickoff_layout(m, 88, 100, 'B')
            S.live(m, 100, 160)
            S.dead(m, 72, 99, 'stoppage', 'B')
            return m
        m = build()
        r, _ = analyse(m)
        self.assertEqual(len(events(r, 'KICK_OFF')), 1)                        # all identified: found
        m = build()
        copy = scene_copy(m)
        s = m.scene
        hidden = [i for i, p in enumerate(s.people) if p['team'] == 'B' and p['role'] != 'GOALKEEPER'][:8]
        for i in hidden:
            s.pos[i][s.k(72):] = np.nan
        r, data = analyse(m)
        # two identified players are too few to say who kicked off (the goal's team then comes from its end alone)
        self.assertEqual([k['team'] for k in events(r, 'KICK_OFF')], [None])
        r, _ = analyse(m, crowd=crowd_of(data, copy, hidden, 72, 1e9))
        kick, goal = events(r, 'KICK_OFF'), events(r, 'GOAL')
        self.assertEqual([k['team'] for k in kick], ['B'])
        self.assertEqual([g['team'] for g in goal], ['A'])
        self.assertAlmostEqual(goal[0]['t'], 69.6, delta=1.0)


class SpotTolerance(unittest.TestCase):
    def test_the_centre_spot_tolerance_grows_with_the_camera_zoomed_out(self):
        m = match(seconds=60.0)
        S.live(m, 5, 55)
        data, _ = m.build()
        n = data.samples
        scale = np.full(n, 20.0)
        scale[n//2:n//2+20] = 10.0                  # zoomed out to half the usual pixels per metre
        scale[n//2+20:n//2+40] = 4.0                # far out: capped
        scale[n//2+40:n//2+50] = 40.0               # zoomed in: never under SPOT_M
        H = np.zeros((n, 9))
        H[:, 0], H[:, 4], H[:, 8] = scale, scale, 1.0
        data.H = H
        team_of = {p['id']: p.get('team') for p in data.people}
        F = gs.Features(data, team_of, {}, set())
        np.testing.assert_allclose(F.pxm, scale)
        self.assertAlmostEqual(F.spot_tol[0], gs.SPOT_M)
        self.assertAlmostEqual(F.spot_tol[n//2], gs.SPOT_M*2.0)
        self.assertAlmostEqual(F.spot_tol[n//2+20], gs.SPOT_M*gs.SPOT_ZOOM_MAX)
        self.assertAlmostEqual(F.spot_tol[n//2+40], gs.SPOT_M)

    def test_no_homography_keeps_the_fixed_tolerance(self):
        m = match(seconds=30.0)
        S.live(m, 5, 25)
        data, _ = m.build()
        data.H = np.full((data.samples, 9), np.nan)
        F = gs.Features(data, {p['id']: p.get('team') for p in data.people}, {}, set())
        self.assertTrue(np.all(F.spot_tol == gs.SPOT_M))


if __name__ == '__main__':
    unittest.main()
