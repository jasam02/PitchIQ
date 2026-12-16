"""Restarts seen from the ball itself: the ball placed still and then kicked, and where (laws 13-17). The match state
(fullmatch/gamestate.py) types restarts from its stoppages; on a tactical or single camera it finds few of them (BAR-RMA:
3 corner kicks, 5 goal kicks, 5 throw-ins in a match that had 12 corners), so the event layer also reads them here.

A STILL spell: seen frames of the ball (soccer/events/frames.py) whose fitted speed is under STILL_MS, consecutive
with gaps of GAP_S or less, lasting STILL_S or more. Its place is the median of its frames. It was KICKED when the ball
was seen at KICK_MS or more within KICK_S after the spell's end (the first such frame is the kick).

What a placed ball is, by its place (the ball's own error and the calibration's allowed for):
    corner      within CORNER_M of a corner point
    goal_kick   inside the goal area grown by AREA_SLACK_M
    penalty     within SPOT_M of a penalty mark
    throw_in    within TOUCH_M of a touchline or beyond it
    field       anywhere else (a free kick, a kick-off, or simply a ball that stood still in play)
A still ball inside a goal area is also where a keeper stands with the ball in their hands; restart() leaves that to
the caller (the keeper's hands are on the frames).
"""
import math

import numpy as np

STILL_MS = 1.2
GAP_S = .4
STILL_S = .6
KICK_MS = 6.0
KICK_S = 4.0
CORNER_M = 4.0
AREA_SLACK_M = 1.5
SPOT_M = 2.0
TOUCH_M = 1.5
SIX_DEPTH, SIX_HALF = 5.5, 9.16
SPOT_DIST = 11.0


def still_spells(F):
    """[{t0, t1, x, y, kind, corner, goal_x, kick_t, kick_q}] of the match (see the module doc)."""
    o = F.oi
    if not len(o):
        return []
    to = F.t[o]
    sp = F.sa
    still = np.isfinite(sp) & (sp < STILL_MS)
    out = []
    k, n = 0, len(o)
    while k < n:
        if not still[k]:
            k += 1
            continue
        j = k
        while j+1 < n and still[j+1] and to[j+1]-to[j] <= GAP_S:
            j += 1
        if to[j]-to[k] >= STILL_S:
            x, y = float(np.median(F.x[o[k:j+1]])), float(np.median(F.y[o[k:j+1]]))
            after = np.flatnonzero((to > to[j]) & (to <= to[j]+KICK_S) & np.isfinite(sp) & (sp >= KICK_MS))
            kq = int(after[0]) if len(after) else None
            kind, corner, gx = place_kind(x, y, F.L, F.W)
            out.append({'t0': float(to[k]), 't1': float(to[j]), 'x': x, 'y': y, 'kind': kind, 'corner': corner, 'goal_x': gx,
                        'kick_t': float(to[kq]) if kq is not None else None, 'kick_q': kq})
        k = j+1
    return out


def place_kind(x, y, L, W):
    """(kind, corner point or None, goal line x or None) of a placed ball (see the module doc)."""
    for cx, cy in ((0.0, 0.0), (0.0, W), (L, 0.0), (L, W)):
        if math.hypot(x-cx, y-cy) <= CORNER_M:
            return 'corner', (cx, cy), cx
    for gx in (0.0, L):
        if abs(x-gx) <= SIX_DEPTH+AREA_SLACK_M and abs(y-W/2) <= SIX_HALF+AREA_SLACK_M:
            return 'goal_kick', None, gx
        spot = SPOT_DIST if gx == 0.0 else L-SPOT_DIST
        if math.hypot(x-spot, y-W/2) <= SPOT_M:
            return 'penalty', None, gx
    if y <= TOUCH_M or y >= W-TOUCH_M:
        return 'throw_in', None, None
    return 'field', None, None
