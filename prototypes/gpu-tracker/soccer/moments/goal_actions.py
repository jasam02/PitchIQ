"""Ball actions in the window before a goal, from what the tracking saved (nothing re-run): who played the ball, where it
went, and what that was, each with its evidence and how sure it is.

THE BALL'S HOLDER. At every sample of live play (never while the match's state calls the ball dead: a stoppage's
restart walk is not an action) with the ball TRACKED (never a bridged or predicted ball), the player nearest it
within HOLD_M is its holder when nobody else is within HOLD_MARGIN_M of the same distance (else the sample is a
contest). Consecutive samples of one holder (gaps up to SPAN_GAP_S) are a TOUCH SPAN. Identities are the match's slot
labels: a holder whose identity confidence is under MIN_ID_CONF makes the events it is part of 'low'.

EVENTS between consecutive touch spans (P1 then P2) and inside them:
    pass            P1 and P2 of one team, the ball 5 m or more from P1's span to P2's, the two players 5 m or more apart
                    at the release. Subtypes: back-pass (towards the own goal by BACK_M or more, or to the own keeper),
                    line-breaking (BYPASS_MIN or more outfield opponents between the release and the reception, within
                    LANE_HALF_M of the ball's path, nearer the opponents' goal than the release and not nearer than the
                    reception), through ball (a line-breaking pass received beyond the opponents' last outfield player
                    by a receiver who was running at RUN_SPEED or faster at the release), played in from wide (released
                    WIDE_M or more off the middle in the final third, received in the penalty area: a cross or a
                    cut-back; there is no ball height to tell which)
    interception    P1 and P2 of different teams after a flight of FLIGHT_M or more at FLIGHT_SPEED or faster: P1's pass
                    taken by P2. 'Fell short' only when the ball left P1 heading for a team-mate (within SHORT_ANGLE of
                    the line to him) and P2 took it before SHORT_SHARE of the way to him; otherwise the execution and
                    the decision are not told apart. A back-pass taken by an opponent is said as such.
    duel            P1 and P2 of different teams within DUEL_M of each other while the ball changed between them (their
                    closest approach from P1's last touch to P2's first) without a flight: P2 won it from P1 (a tackle or
                    a duel; the contact is not visible)
    recovery        the ball loose (no holder, tracked, nobody within FREE_M) for LOOSE_S or more between P1's span and
                    P2's of the other team: P2 recovered the loose ball
    carry           one span in which the ball moved CARRY_M or more towards the opponents' goal
    clearance       a defender's span in the own third after which the ball moved CLEAR_M or more away from the own goal at
                    CLEAR_SPEED or faster, to nobody of the team
    shot            the goal's strike (goals.Goal): the holder at the sample before it, when one is
At every release the evidence also keeps the pressure on the player (the nearest opponent) and the open options he had
(team-mates 5-25 m away with no opponent within 2.5 m of the straight line to them): context for a decision, never a
verdict by itself.

CONTROL, not proximity: a span is CONTROLLED when it has MIN_HOLD samples or more and the ball moved with the player
(its speed relative to him CONTROL_REL or less over the span): a ball rolling past a player who never touched it is only
near him. A passer must have controlled the ball or seen it on half or more of its way; a receiver must control it or
play it straight on to a team-mate (a one-touch relay); an intercepted passer, both players of a duel and a ball winner
must have controlled it.

STRICTNESS: a pass never had an opponent within HOLD_M of the ball on its way, an interception nobody at all but the two
players (that is a deflection, a contest or a loose ball); a flight faster than MAX_FLIGHT_SPEED is an identity
or a ball jump; an interception needs the ball seen on INTERCEPT_SEEN or more of its flight, a pass on PASS_SEEN or more
unless it took a second or less; a pass takes at most PASS_GAP_S.

FACTS of an interception, for the review's classification (goal_review.py): the team-mate the ball was heading for and
whether it was taken short of him (above), the ball's speed when it was taken (arrivalSpeed, m/s, from the last tracked
samples before the reception; None when not tracked there), how close the tracked ball came to that team-mate on its
way (targetClosestM), the interceptor's speed at the release, whether he stood
within LANE_M of the line from the ball to that team-mate at the release (the lane was covered), and the passer's open
options other than that team-mate.

CONFIDENCE: 'high' when the ball was tracked at both ends and on half or more of the flight and both players' identities
were confident; 'medium' when tracked at both ends; 'low' otherwise. The goal review (goal_review.py) uses only medium
or better.
"""
import math

import numpy as np

from . import context as cx
from . import geometry as geo
from .detectors import common as cm

HOLD_M = 1.6
HOLD_MARGIN_M = 1.0
SPAN_GAP_S = .45
MIN_ID_CONF = .6
PASS_M = 5.0
APART_M = 5.0
BACK_M = 5.0
BYPASS_MIN = 2
LANE_HALF_M = 15.0
RUN_SPEED = 4.0
WIDE_M = 20.0
FLIGHT_M, FLIGHT_SPEED = 4.0, 6.0
SHORT_ANGLE = 15.0
SHORT_SHARE = .7
DUEL_M = 2.0
FREE_M = 2.5
LOOSE_S = .6
CARRY_M = 8.0
CLEAR_M, CLEAR_SPEED = 20.0, 15.0
OPTION_MIN_M, OPTION_MAX_M, LANE_M = 5.0, 25.0, 2.5
PEN_DEPTH, PEN_HALF = 16.5, 20.16
MIN_HOLD = 2
CONTROL_REL = 3.5
MAX_FLIGHT_SPEED = 32.0
INTERCEPT_SEEN, PASS_SEEN = .4, .3
PASS_GAP_S = 3.0
LOST_GAP_S = 2.0


class Window:
    """The ball actions of one window of a MatchData (see the module doc)."""

    def __init__(self, data, engine, t0, t1, strike=None, dead=None):
        self.d, self.e = data, engine
        self.t0, self.t1 = float(t0), float(t1)
        self.strike = strike
        self.L, self.W = float(data.length), float(data.width)
        # dead ball per sample: the caller's (the goal review gives the match state's confirmed stoppages), else the
        # engine's (the same for both teams: the possession record's dead ball and everything that is not open play)
        self.dead = np.asarray(dead, bool) if dead is not None and len(dead) == data.samples else engine.ctx['A'].phase == cx.DEAD
        self.samples = []          # (s, t, ball xy, holder pid or -1, contest bool, free bool)
        self.spans = []
        self.events = []
        self._holders()
        self._spans()
        self._events()

    # ------------------------------------------------------------ holders and spans
    def _holders(self):
        d = self.d
        for s in range(max(0, d.sample_at(self.t0)), min(d.samples-1, d.sample_at(self.t1))+1):
            if d.ballState[s] != 1 or not d.calibrated[s] or self.dead[s]:
                continue
            b = d.ball[s]
            r = d.rows(s)
            if r.stop <= r.start:
                continue
            pid = d.pid[r]
            team = d.team_of[pid]
            keep = team > 0
            if not keep.any():
                continue
            idx = np.arange(r.start, r.stop)[keep]
            dist = np.hypot(d.x[idx]-b[0], d.y[idx]-b[1])
            order = np.argsort(dist)
            near = float(dist[order[0]])
            second = float(dist[order[1]]) if len(order) > 1 else 99.0
            holder, contest = -1, False
            if near <= HOLD_M:
                if second-near >= HOLD_MARGIN_M or second > HOLD_M+HOLD_MARGIN_M:
                    holder = int(d.pid[idx[order[0]]])
                else:
                    contest = True
            self.samples.append((s, float(d.t[s]), (float(b[0]), float(b[1])), holder, contest, near >= FREE_M))

    def _spans(self):
        cur = None
        for s, t, b, h, contest, free in self.samples:
            if h < 0:
                continue
            if cur and cur['pid'] == h and t-cur['t1'] <= SPAN_GAP_S:
                cur['t1'], cur['s1'], cur['b1'] = t, s, b
                cur['n'] += 1
                continue
            if cur:
                self.spans.append(cur)
            cur = {'pid': h, 'team': self._team(h), 't0': t, 't1': t, 's0': s, 's1': s, 'b0': b, 'b1': b, 'n': 1}
        if cur:
            self.spans.append(cur)
        for sp in self.spans:
            sp['controlled'] = self._controlled(sp)

    def _controlled(self, sp):
        """Did the ball move with the player over the span (see CONTROL in the module doc)?"""
        if sp['n'] < MIN_HOLD or sp['t1'] <= sp['t0']:
            return False
        p0, p1 = cm.where(self.d, sp['s0'], sp['pid']), cm.where(self.d, sp['s1'], sp['pid'])
        if not (p0 and p1):
            return False
        bx, by = sp['b1'][0]-sp['b0'][0], sp['b1'][1]-sp['b0'][1]
        px, py = p1[0]-p0[0], p1[1]-p0[1]
        return math.hypot(bx-px, by-py)/(sp['t1']-sp['t0']) <= CONTROL_REL

    def _team(self, pid):
        code = int(self.d.team_of[pid])
        return 'A' if code == 1 else 'B' if code == 2 else None

    # ------------------------------------------------------------ helpers
    def _pos(self, s, pid):
        p = cm.where(self.d, s, pid)
        return (p[0], p[1], p[2], p[3]) if p else None

    def _depth(self, team, x, s):
        return float(self.e.ctx[team].depth(x, s))

    def _lat(self, team, y, s):
        return float(self.e.ctx[team].lateral(y, s))

    def _idconf(self, s, pid):
        i = cm.row_of(self.d, s, pid)
        return float(self.d.idConf[i]) if i >= 0 else 0.0

    def _seen_between(self, s_a, s_b):
        """Share of the samples strictly between s_a and s_b with the ball tracked."""
        if s_b-s_a <= 1:
            return 1.0
        n = s_b-s_a-1
        seen = sum(1 for s in range(s_a+1, s_b) if self.d.ballState[s] == 1)
        return seen/n

    def _touched_between(self, s_a, s_b, team, receiver, passer=None):
        """Did a player of the other team than `team` (the receiver excepted) come within HOLD_M of the tracked ball
        strictly between samples s_a and s_b? team None: anybody but the passer and the receiver."""
        d = self.d
        code = 0 if team is None else (1 if team == 'A' else 2)
        for s, t, b, h, c, free in self.samples:
            if not (s_a < s < s_b):
                continue
            r = d.rows(s)
            pid = d.pid[r]
            other = (d.team_of[pid] != code) & (d.team_of[pid] > 0) & (pid != (receiver if receiver is not None else -1))
            if passer is not None:
                other &= pid != passer
            if other.any():
                idx = np.arange(r.start, r.stop)[other]
                if float(np.min(np.hypot(d.x[idx]-b[0], d.y[idx]-b[1]))) <= HOLD_M:
                    return True
        return False

    def _free_between(self, s_a, s_b):
        """Seconds of tracked samples between s_a and s_b in which nobody was within FREE_M of the ball."""
        n = sum(1 for s, t, b, h, c, free in self.samples if s_a < s < s_b and free)
        return n*.2

    def context(self, s, pid, team):
        """Pressure on the player (nearest opponent, m) and his open options at sample s (see the module doc)."""
        d = self.d
        me = self._pos(s, pid)
        if me is None:
            return {}
        ctx = self.e.ctx[team]
        rows, pids = ctx.players(s, outfield=False, team=team)
        orows, _ = ctx.opponents(s, outfield=False)
        ox, oy = d.x[orows], d.y[orows]
        pressure = float(np.min(np.hypot(ox-me[0], oy-me[1]))) if len(orows) else None
        opts = []
        for i, p in zip(rows, pids):
            if int(p) == pid:
                continue
            dist = math.hypot(float(d.x[i])-me[0], float(d.y[i])-me[1])
            if OPTION_MIN_M <= dist <= OPTION_MAX_M and not geo.lane_blocked(ox, oy, me[0], me[1], float(d.x[i]), float(d.y[i]), width=LANE_M):
                opts.append(int(p))
        return {'pressureM': None if pressure is None else round(pressure, 1), 'openOptions': opts}

    def _confidence(self, a, b, seen):
        ids = min(self._idconf(a['s1'], a['pid']), self._idconf(b['s0'], b['pid']))
        if seen >= .5 and ids >= MIN_ID_CONF:
            return 'high'
        return 'medium' if ids >= MIN_ID_CONF*.8 else 'low'

    def _bypassed(self, team, s, b0, b1):
        """Outfield opponents between the release point b0 and the reception b1 (team coordinates of the passer's team) at
        sample s, within LANE_HALF_M of the ball's straight path: [pid]."""
        d, ctx = self.d, self.e.ctx[team]
        d0, d1 = self._depth(team, b0[0], s), self._depth(team, b1[0], s)
        if d1 <= d0+2:
            return []
        orows, opids = ctx.opponents(s)
        out = []
        for i, p in zip(orows, opids):
            dep = float(ctx.depth(float(d.x[i]), s))
            if not (d0 < dep < d1):
                continue
            if geo.point_segment_distance(float(d.x[i]), float(d.y[i]), b0[0], b0[1], b1[0], b1[1]) <= LANE_HALF_M:
                out.append(int(p))
        return out

    def _last_line(self, team, s):
        """Depth (passer's team coordinates) of the opponents' last outfield player at sample s, or None."""
        ctx = self.e.ctx[team]
        orows, _ = ctx.opponents(s)
        if len(orows) < 3:
            return None
        return float(np.max(ctx.depth(self.d.x[orows], s)))

    # ------------------------------------------------------------ events
    def _add(self, kind, t, team, actor=None, receiver=None, opponents=(), confidence='medium', **facts):
        self.events.append({'type': kind, 't': round(float(t), 2), 'team': team, 'actor': actor, 'receiver': receiver,
                            'opponents': [int(p) for p in opponents if p is not None], 'confidence': confidence,
                            'facts': facts})

    def _events(self):
        d = self.d
        spans = self.spans
        for a in spans:
            team = a['team']
            if team is None or not a['controlled']:
                continue
            moved = self._depth(team, a['b1'][0], a['s1'])-self._depth(team, a['b0'][0], a['s0'])
            if moved >= CARRY_M and a['t1']-a['t0'] >= 1.0:
                self._add('carry', a['t0'], team, a['pid'], metres=round(moved, 1), seconds=round(a['t1']-a['t0'], 1),
                          confidence='medium' if self._idconf(a['s0'], a['pid']) >= MIN_ID_CONF else 'low')
        for k, (a, b) in enumerate(zip(spans, spans[1:])):
            if a['team'] is None or b['team'] is None or a['pid'] == b['pid']:
                continue
            nxt = spans[k+2] if k+2 < len(spans) else None
            s_rel, s_rec = a['s1'], b['s0']
            gap = b['t0']-a['t1']
            dist = math.hypot(b['b0'][0]-a['b1'][0], b['b0'][1]-a['b1'][1])
            seen = self._seen_between(s_rel, s_rec)
            if dist/max(gap, .2) > MAX_FLIGHT_SPEED:
                continue                                  # an identity or a ball jump, not a ball played
            conf = self._confidence(a, b, seen)
            ctx_rel = self.context(s_rel, a['pid'], a['team'])
            if a['team'] == b['team']:
                pa, pb = self._pos(s_rel, a['pid']), self._pos(s_rel, b['pid'])
                apart = math.hypot(pa[0]-pb[0], pa[1]-pb[1]) if pa and pb else None
                relay = b['n'] == 1 and nxt is not None and nxt['team'] == b['team'] and nxt['pid'] != b['pid']
                if (dist < PASS_M or (apart is not None and apart < APART_M) or gap > PASS_GAP_S
                        or (not a['controlled'] and seen < .5) or (seen < PASS_SEEN and gap > 1.0)
                        or not (b['controlled'] or relay) or self._touched_between(s_rel, s_rec, a['team'], None)):
                    continue
                team = a['team']
                dep0, dep1 = self._depth(team, a['b1'][0], s_rel), self._depth(team, b['b0'][0], s_rec)
                lat0, lat1 = self._lat(team, a['b1'][1], s_rel), self._lat(team, b['b0'][1], s_rec)
                keeper = bool(d.is_keeper[b['pid']])
                bypass = self._bypassed(team, s_rel, a['b1'], b['b0'])
                kind = 'pass'
                facts = {'metres': round(dist, 1), 'seconds': round(gap, 1), 'ballSeen': round(seen, 2),
                         'fromGoalM': round(self.L-dep0, 1), 'toGoalM': round(self.L-dep1, 1), **ctx_rel}
                if keeper or dep1 <= dep0-BACK_M:
                    kind = 'back_pass'
                elif len(bypass) >= BYPASS_MIN:
                    kind = 'line_break'
                    last = self._last_line(team, s_rec)
                    v = self._pos(s_rel, b['pid'])
                    speed = math.hypot(v[2], v[3]) if v and math.isfinite(v[2]) else 0.0
                    if last is not None and dep1 >= last-1.0 and speed >= RUN_SPEED:
                        kind = 'through_ball'
                    facts['bypassed'] = len(bypass)
                if kind == 'pass' and dep0 >= 2*self.L/3 and abs(lat0) >= WIDE_M and self.L-dep1 <= PEN_DEPTH and abs(lat1) <= PEN_HALF:
                    kind = 'played_in'
                self._add(kind, a['t1'], team, a['pid'], b['pid'], bypass, conf, **facts)
                continue
            # possession changed between the two spans
            close = None                                  # the two players' closest approach from the release to the reception
            for k in range(s_rel, s_rec+1):
                pa, pb = self._pos(k, a['pid']), self._pos(k, b['pid'])
                if pa and pb:
                    dk = math.hypot(pa[0]-pb[0], pa[1]-pb[1])
                    close = dk if close is None else min(close, dk)
            speed = dist/max(gap, .2)
            free = self._free_between(s_rel, s_rec)
            facts = {'metres': round(dist, 1), 'seconds': round(gap, 1), 'ballSeen': round(seen, 2), **ctx_rel}
            if dist >= FLIGHT_M and speed >= FLIGHT_SPEED:
                if (not a['controlled'] or seen < INTERCEPT_SEEN
                        or self._touched_between(s_rel, s_rec, None, b['pid'], passer=a['pid'])):
                    continue
                team = a['team']
                dep0 = self._depth(team, a['b1'][0], s_rel)
                dep1 = self._depth(team, b['b0'][0], s_rec)
                facts.update(back=bool(dep1 <= dep0-BACK_M), fromGoalM=round(self.L-dep0, 1))
                target = self._target(s_rel, a, b)
                if target:
                    facts.update(target)
                facts.update(self._taken(s_rel, s_rec, a, b, target, ctx_rel))
                self._add('interception', a['t1'], a['team'], a['pid'], b['pid'], [], conf, **facts)
            elif not b['controlled'] or gap > LOST_GAP_S or seen < .5:
                continue                                  # the winner never controlled it, or the spell is not seen enough
            elif free >= LOOSE_S:
                # who lost it is said only when he had it under control and the loose spell was short
                lost = a['pid'] if a['controlled'] and gap <= LOST_GAP_S else None
                self._add('recovery', b['t0'], b['team'], b['pid'], None, [lost] if lost is not None else [], conf, lostBy=lost, **facts)
            elif close is not None and close <= DUEL_M and a['controlled']:
                self._add('duel', b['t0'], b['team'], b['pid'], None, [a['pid']], conf, lostBy=a['pid'],
                          heldS=round(a['t1']-a['t0'], 1), **facts)
        self._clearances()
        self._shot()
        self.events.sort(key=lambda e: e['t'])

    def _target(self, s, a, b):
        """The team-mate the ball was heading for when P1 released it (the nearest within SHORT_ANGLE of its direction),
        whether P2 took it short of him, and whether another team-mate was in that line too: {'target', 'targetM',
        'takenAtM', 'short', 'ambiguous'} or None (no team-mate within SHORT_ANGLE of the ball's direction)."""
        d, team = self.d, a['team']
        bx0, by0 = a['b1']
        bx1, by1 = b['b0']
        dx, dy = bx1-bx0, by1-by0
        n = math.hypot(dx, dy)
        if n < 1e-6:
            return None
        rows, pids = self.e.ctx[team].players(s, outfield=False, team=team)
        cone = []
        for i, p in zip(rows, pids):
            if int(p) == a['pid']:
                continue
            tx, ty = float(d.x[i])-bx0, float(d.y[i])-by0
            dist = math.hypot(tx, ty)
            if dist < 3.0:
                continue
            ang = geo.angle_between(dx, dy, tx, ty)
            if ang <= SHORT_ANGLE:
                cone.append((dist, int(p), ang))
        if not cone:
            return None
        dist, pid, _ = min(cone)
        return {'target': pid, 'targetM': round(dist, 1), 'takenAtM': round(n, 1), 'short': bool(n <= SHORT_SHARE*dist),
                'ambiguous': len(cone) > 1}

    def _taken(self, s_rel, s_rec, a, b, target, ctx_rel):
        """How the interception happened (see FACTS in the module doc): {'arrivalSpeed', 'interceptorSpeed',
        'interceptorInLane', 'otherOptions'}."""
        d = self.d
        track = [(t, bxy) for s, t, bxy, h, c, free in self.samples if s_rel <= s <= s_rec]
        arrival = None
        if len(track) >= 2 and track[-1][0]-track[-2][0] <= .45:
            (ta, pa), (tb, pb) = track[-2], track[-1]
            arrival = round(math.hypot(pb[0]-pa[0], pb[1]-pa[1])/max(tb-ta, .2), 1)
        v = self._pos(s_rel, b['pid'])
        speed = round(math.hypot(v[2], v[3]), 1) if v and math.isfinite(v[2]) and math.isfinite(v[3]) else None
        in_lane = closest = None
        if target and v:
            q = self._pos(s_rel, target['target'])
            if q:
                bx, by = a['b1']
                in_lane = bool(geo.point_segment_distance(v[0], v[1], bx, by, q[0], q[1]) <= LANE_M)
        if target:
            near = []
            for s, t, bxy, h, c, free in self.samples:
                if s_rel < s < s_rec:
                    q = self._pos(s, target['target'])
                    if q:
                        near.append(math.hypot(q[0]-bxy[0], q[1]-bxy[1]))
            closest = round(min(near), 1) if near else None
        opts = [o for o in (ctx_rel.get('openOptions') or []) if not target or o != target['target']]
        return {'arrivalSpeed': arrival, 'interceptorSpeed': speed, 'interceptorInLane': in_lane, 'otherOptions': len(opts),
                'targetClosestM': closest}

    def _clearances(self):
        for a, b in zip(self.spans, self.spans[1:]+[None]):
            team = a['team']
            if team is None or self._depth(team, a['b1'][0], a['s1']) > self.L/3:
                continue
            nxt = [x for x in self.samples if a['s1'] < x[0] <= a['s1']+10]
            if not nxt:
                continue
            s2, t2, b2 = nxt[-1][0], nxt[-1][1], nxt[-1][2]
            moved = self._depth(team, b2[0], s2)-self._depth(team, a['b1'][0], a['s1'])
            speed = moved/max(t2-a['t1'], .2)
            if moved >= CLEAR_M and speed >= CLEAR_SPEED and (b is None or b['team'] != team):
                self._add('clearance', a['t1'], team, a['pid'], confidence='medium', metres=round(moved, 1))

    def _shot(self):
        if self.strike is None:
            return
        d = self.d
        s = d.sample_at(self.strike)
        best = None
        for k in (s-1, s):
            for x in self.samples:
                if x[0] == k and x[3] >= 0:
                    best = x
        if best is None:
            self._add('shot', self.strike, None, confidence='medium', shooter=None)
            return
        team = self._team(best[3])
        self._add('shot', self.strike, team, best[3], confidence='medium' if self._idconf(best[0], best[3]) >= MIN_ID_CONF else 'low',
                  shooter=best[3])


def window(data, engine, t0, t1, strike=None, dead=None):
    """The ball actions between t0 and t1 (see the module doc): Window."""
    return Window(data, engine, t0, t1, strike, dead)
