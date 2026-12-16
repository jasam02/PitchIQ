"""What a shot's chance was like when it was struck: its place (distance and angle to the goal), how it came (penalty,
direct free kick), the situation at the strike from the placed people (the defending keeper's place, defenders in the
lane, pressure on the ball, one-on-one, the goal mouth left open), and PitchIQ's estimated xG (soccer/xg.py).

Only what is known at the strike goes in: never the outcome or the ball's flight.

THE SITUATION (shown with the shot; the xG model in use does not take it in, see soccer/xg.py):
  lane         opponents, keepers apart, inside the triangle between the ball and the two posts (LANE_SLACK_M wider)
  keeper       the defending keeper's distance to the centre of the goal and whether they stand in the lane
  pressure     the nearest opponent's distance to the ball; pressed when PRESSURE_M or less
  oneOnOne     ONE_ON_ONE_M or less from the goal's centre, nobody but the keeper in the lane and no outfield
               opponent within PRESSURE_M of the ball
  open         the share of the goal mouth's angle (seen from the ball) not covered by an opponent's body (BODY_W wide)
               standing between the ball and the goal line: geometry, not the chance of beating the keeper
  placed       how many opponents were placed at that frame: under MIN_PLACED the situation is marked partial (the
               people the camera did not see are not in it)
"""
import math

import numpy as np

from soccer import xg as xgm

BODY_W = .5
LANE_SLACK_M = .5
PRESSURE_M = 2.0
ONE_ON_ONE_M = 18.0
MIN_PLACED = 7
POST_HALF = xgm.GOAL_WIDTH/2
PEN_KINDS = ('penalty',)
FK_KINDS = ('field',)


def _placed_before(still, r):
    """The kind of the ball's still spell that ended just before the strike ('penalty', 'field', ...), or None."""
    tb = r.get('stillBefore')
    if tb is None:
        return None
    sp = next((sp for sp in still if abs(float(sp['t1'])-float(tb)) <= .02), None)
    return sp['kind'] if sp else None


def _in_lane(px, py, bx, by, gx, gy):
    """Is (px, py) inside the triangle ball - left post - right post, LANE_SLACK_M wider, and nearer the goal line?"""
    if abs(px-gx) > abs(bx-gx)+.3:
        return False
    # the lateral bounds at the person's distance from the goal line (linear between the ball and the posts)
    d_ball = abs(bx-gx)
    if d_ball < 1e-6:
        return abs(py-gy) <= POST_HALF+LANE_SLACK_M
    f = abs(px-gx)/d_ball
    lo = gy-POST_HALF+(by-(gy-POST_HALF))*f
    hi = gy+POST_HALF+(by-(gy+POST_HALF))*f
    return min(lo, hi)-LANE_SLACK_M <= py <= max(lo, hi)+LANE_SLACK_M


def _open_share(bx, by, gx, gy, bodies):
    """The share of the goal mouth's angle seen from the ball not covered by the bodies [(x, y)] (see the doc)."""
    a1 = math.atan2(gy-POST_HALF-by, gx-bx)
    a2 = math.atan2(gy+POST_HALF-by, gx-bx)
    lo, hi = min(a1, a2), max(a1, a2)
    if hi-lo > math.pi:                       # the goal straddles the branch cut of atan2 (a shot from x < goal)
        lo, hi = hi, lo+2*math.pi
    width = hi-lo
    if width <= 1e-9:
        return None
    cover = []
    for px, py in bodies:
        d = math.hypot(px-bx, py-by)
        if d < .3:
            continue
        c = math.atan2(py-by, px-bx)
        while c < lo-math.pi:
            c += 2*math.pi
        while c > lo+math.pi:
            c -= 2*math.pi
        h = math.atan2(BODY_W/2, d)
        a, b = max(lo, c-h), min(hi, c+h)
        if b > a:
            cover.append((a, b))
    cover.sort()
    covered, end = 0.0, lo
    for a, b in cover:
        a = max(a, end)
        if b > a:
            covered += b-a
            end = b
    return max(0.0, 1.0-covered/width)


def situation(F, r):
    """The situation at the strike of shot row r (see the module doc), or None when nobody was placed."""
    i = int(r['i'])
    if not 0 <= i < F.n:
        return None
    xs, ys, tm, gk, raw = F.players(i)
    if not len(xs):
        return None
    att = 0 if r['team'] == 'A' else 1
    gx, gy = float(r['gx']), F.W/2
    bx, by = float(r['x']), float(r['y'])
    opp = tm == 1-att
    keeper, lane, bodies = None, [], []
    for k in np.flatnonzero(opp):
        px, py = float(xs[k]), float(ys[k])
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        if abs(px-gx) <= abs(bx-gx)+.3:
            bodies.append((px, py))
        if gk[k]:
            d = math.hypot(px-gx, py-gy)
            if keeper is None or d < keeper['toGoal']:
                keeper = {'toGoal': round(d, 1), 'inLane': _in_lane(px, py, bx, by, gx, gy), 'x': round(px, 1), 'y': round(py, 1)}
            continue
        if _in_lane(px, py, bx, by, gx, gy):
            lane.append((round(px, 1), round(py, 1)))
    dists = [math.hypot(float(xs[k])-bx, float(ys[k])-by) for k in np.flatnonzero(opp) if math.isfinite(float(xs[k]))]
    out_d = [math.hypot(float(xs[k])-bx, float(ys[k])-by) for k in np.flatnonzero(opp & ~gk) if math.isfinite(float(xs[k]))]
    nearest = min(dists) if dists else None
    placed = int(np.sum(opp))
    share = _open_share(bx, by, gx, gy, bodies)
    return {'lane': len(lane), 'laneAt': lane, 'keeper': keeper,
            'pressureM': None if nearest is None else round(nearest, 1),
            'pressed': bool(nearest is not None and nearest <= PRESSURE_M),
            'oneOnOne': bool(math.hypot(bx-gx, by-gy) <= ONE_ON_ONE_M and not lane and (not out_d or min(out_d) > PRESSURE_M)
                             and placed >= MIN_PLACED),
            'open': None if share is None else round(share, 2), 'placed': placed, 'partial': placed < MIN_PLACED}


def chance(F, still, r, width):
    """{'dist', 'angle' (degrees), 'how' ('penalty' | 'free_kick' | 'open_play'), 'situation', 'xg', 'xgTier', 'xgModel'}
    of shot row r."""
    gx = float(r['gx'])
    dist, angle = xgm.geometry(float(r['x']), float(r['y']), gx, width)
    kind = _placed_before(still, r)
    if kind in PEN_KINDS and not r.get('statePenalty'):
        kind = 'field'                # a ball on a penalty mark without the players' law-14 layout: a free kick there
    how = 'penalty' if kind in PEN_KINDS else ('free_kick' if kind in FK_KINDS else 'open_play')
    pred = xgm.predict({'dist': dist, 'angle': angle, 'head': None, 'cross': None,
                        'direct_fk': 1 if how == 'free_kick' else 0, 'counter': None},
                       penalty=how == 'penalty', place=(float(r['x']), float(r['y']), gx, width))
    if r.get('placeUnknown'):         # an unseen strike whose place is not known (events._struck): no distance or xG
        return {'dist': None, 'angle': None, 'how': how, 'situation': situation(F, r), 'xg': None, 'xgTier': None,
                'xgModel': None, 'placeUnknown': True}
    return {'dist': round(dist, 1), 'angle': round(math.degrees(angle), 1), 'how': how, 'situation': situation(F, r),
            'xg': None if pred is None else pred['xg'], 'xgTier': None if pred is None else pred['tier'],
            'xgModel': None if pred is None else pred['model']}


def _other_had_it(A, team, a, b):
    """Whether the other team controlled the ball (a spell nobody contested) between times a and b."""
    return any(k.team != team and not k.contested and a < k.t0 < b for k in A.controls)


def context_xg(A, shots, chances, services, corners, width, rebound_from=None):
    """PitchIQ estimated xG again with what was known before each shot (soccer/xg.py FEATURES), in place on its chance:
    'xgContext' {cross, rebound, corner} (None: not known) and 'xg' / 'xgTier' / 'xgModel' from the richest tier those
    allow. The pass type comes from `services` (passes.shot_services, the same order as `shots`): a detected pass gives
    it; a dribble ('the shooter had the ball before') or a rebound means no cross (0); a pass not found leaves it unknown
    (the 'no_service' tier). The app's through ball is not a feature (tools/train_xg.py: a broader thing than the
    training data's). A rebound: a shot of the team (`rebound_from`, default `shots`) within
    xg.REBOUND_S before; a corner: the team's corner at that goal within xg.CORNER_S before; each only while the other
    team did not control the ball in between (the trainer's possession rule). Penalties keep their value; without a
    trained model the place-only fallback stays."""
    pool = shots if rebound_from is None else rebound_from
    for r, c, s in zip(shots, chances, services):
        if c is None or c.get('how') == 'penalty' or c.get('placeUnknown'):
            continue
        t, team, gx = float(r['t']), r['team'], float(r['gx'])
        reb = any(q is not r and q['team'] == team and 0 < t-float(q['t']) <= xgm.REBOUND_S
                  and not _other_had_it(A, team, float(q['t']), t) for q in pool)
        cor = any(k.get('team') == team and k.get('goalX') is not None and abs(float(k['goalX'])-gx) < 1.0
                  and 0 < t-float(k['t']) <= xgm.CORNER_S and not _other_had_it(A, team, float(k['t']), t) for k in corners)
        why = (s or {}).get('why') or ''
        if c.get('how') == 'free_kick':
            cross = 0
        elif s and s.get('kind') in ('assist', 'key_pass') and s.get('pass'):
            cross = int(s['pass'].get('type') == 'cross')
        elif reb or why.startswith('the shooter had the ball before') or why.startswith('a rebound'):
            cross = 0
        else:
            cross = None
        dist, angle = xgm.geometry(float(r['x']), float(r['y']), gx, width)
        feats = {'dist': dist, 'angle': angle, 'head': None, 'cross': cross, 'through': None, 'rebound': int(reb),
                 'corner': int(cor), 'direct_fk': 1 if c.get('how') == 'free_kick' else 0, 'counter': None}
        pred = xgm.predict(feats, place=(float(r['x']), float(r['y']), gx, width))
        c['xgContext'] = {k: feats[k] for k in ('cross', 'rebound', 'corner')}
        if pred is not None:
            c.update(xg=pred['xg'], xgTier=pred['tier'], xgModel=pred['model'])
