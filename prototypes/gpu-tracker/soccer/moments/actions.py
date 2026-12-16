"""Coaching Intelligence V5, the action layer: what the players did with the ball over the whole match, read from the
saved ball and player positions (soccer/moments/data.MatchData, 5 Hz). Nothing is detected or tracked again.

WHY. The key-moments detectors of V2 judged states (who stood where) and leaned on the match's possession record, which
on single-camera amateur footage names a team for only about an eighth of live play (the Veo match: 12.8%, settled
3.6%) while the ball itself is placed on the pitch for most of it (70.2%). A coaching moment is an ACTION with a
consequence (a press that won the ball, a run that opened a passing lane, a recovery that got a player goal-side), so V5
reads the actions from the ball first and uses the possession record only where the ball was not seen.

CONTROL. A live sample whose ball is tracked on the pitch (ballState 1, with a pitch position: a ball the camera saw but
the frame's calibration could not place, mostly a ball in the air, is nobody's - amateur 10:59, where a cross flying over
everyone was 'at the feet' of whoever came first in the frame's list, as were 252 samples, 77 control spells and 53 of
the 300 turnovers of that match) is CONTROLLED by the nearest team player when
that player is within FEET_M of it and the ball moves with them (relative speed under REL_MS). Measured on both saved
matches: the nearest-player distance to the tracked ball peaks at 0.5-1.25 m, and the relative speed of a ball within
1.5 m of a player has a median of 1.4-1.8 m/s. A sample is CONTESTED when a player of the other team is within
CONTEST_MARGIN_M as near. Consecutive controlled samples of one person (gaps up to SPELL_GAP_S) are a CONTROL spell, the
ball seen at their feet ('observed').

TRANSFERS between consecutive spells, only inside live play (a dead ball ends everything):
    carry      the same person again within SAME_CARRY_S (the ball pushed ahead, a sample without the ball): one spell
    pass       two team-mates, the ball travelled PASS_MIN_M or more within PASS_MAX_S and the receiver was seen
               DISTINCT_M or more from the passer around the release (one person on two tracks is never a pass)
    challenge  the other team within CHALLENGE_S, the ball moved under CUT_MIN_M and the winner was within CHALLENGE_M of
               the carrier at the carrier's last touch: the ball won from the carrier (the tackle itself is not seen)
    cut_out    the other team, the ball travelled CUT_MIN_M or more at flight speed within CUT_MAX_S from the passer's
               last touch to an opponent who stood DUEL_M or more from the passer at the release: a pass that ended with
               an opponent (one standing next to the passer won a duel: 'challenge' or 'won'). READ when the winner stood READ_M or more off the ball's line at the
               release and was on it at the reception: they moved into the passing line (the only part of anticipation
               that positions show); otherwise the pass went straight to them
    loose      the other team after the ball was nobody's for LOOSE_S or more: a loose ball won
    won        the other team in any other way (the ball changed teams; how is not clear)
    unclear    team-mates in any other way (a short gap between two close team-mates, a receiver not seen at the release)
Every transfer carries its evidence: 'observed' when the ball was tracked at both ends and the gap was either a single
sample or showed the ball in flight, else 'inferred'.

SEQUENCES. A team's possession sequence: its spells joined by carries, passes and unclear transfers between team-mates.
It ends at a transfer to the other team, at a dead ball or after SEQ_GAP_S without any control. Depths are in the
team's coordinates (metres from its own goal line, context.TeamContext.depth).

WHAT A WIN OF THE BALL NEEDS (the detectors' checks; amateur 2026-12-03, by eye: 3 of 4 'won the ball back' moments and 2
of 3 'kept it afterwards' were wrong, each a sighting or two of the ball beside a player):
    had_ball     the team that lost it had it: its sequence up to the loss held the ball on HAD_SAMPLES samples or more
                 with nobody of the other team as near (one sighting next to a player is no possession: amateur 00:32,
                 an untracked team-mate's pass read as a pass from the opponent who stood by; nor is a foot in on a
                 carrier: amateur 10:30.5, a defender's two contested samples made the carrier's next touch a 'win')
    kept_for     a MEANINGFUL win: the winning team still had the ball KEPT_S after the win (the winner kept it, or passed
                 it to team-mates who did), with nobody of the other team on it meanwhile and the team seen on the ball at
                 least every KEPT_GAP_S (longer, nobody knows who had it)
    secure       a real spell at a player's feet (a steal that was then given away): held HELD_S or more, the ball seen
                 moving with them (its speed known) on most samples and contested on few
    seen_between the ball seen on SEEN_SHARE of the samples between the two spells of a transfer longer than SEEN_GAP_S: a
                 win across an unseen stretch is no win anyone saw (the ball out of sight, or in the air)

PRESSURE on a carrier at a sample: the nearest opponent's distance and closing speed (the opponent's velocity towards
the carrier minus the carrier's own velocity away from them).

THE BALL'S ISLANDS (ball_islands). The tracked sightings read in time order against the last one kept as the ball: a
stretch of sightings (between two jumps: ISLAND_M or more at over ISLAND_MS) that it cannot reach that way and that lasts
ISLAND_S or less is another object (a spare ball, a boot, a marking) and not the ball here; a longer one is the ball (the
track moved on to it). On the two saved matches about 170 such stretches each, 22 and 21 of them with a player 'on' the
false ball (a pass 50 m away and straight back). Read in time order, a track flicking between the ball and a still object
keeps the ball (BAR-RMA 53:25: the ball crossed into the box while the track flicked to a still spot by the D). The goal
analysis drops the same stretches (goal_sequence.Frames._drop_islands; the questions clip, BAR-RMA 89:21: a 0.3 s jump to
the far touchline made a 50 m through ball of a 17 m pass).

THE BALL'S SPIKES (ball_spikes, used by the goal analysis after the islands). A short excursion the island rule cannot
see because the track went out to the other object at a speed the ball could have had and the jump came on the way
back: the sighting before the excursion reaches the one after it at a possible speed, every sighting of the excursion
lies ISLAND_M or more off that straight path, and the stretch on the far side of the jump lasts longer than the
excursion (Bosnia 98:57: two frames on a defender 20 m away made a 34 m 'line-breaking pass' of a cleared ball).

What this layer cannot know: the touch itself (a tackle, a deflection, a first touch's quality), the ball in the air (a
lofted ball is placed where its projection meets the grass, so only the ends of a flight are trusted), offside, and
anything the camera did not see. It never names a carrier the ball was not seen with.
"""
import math
import time

import numpy as np

from . import context as cx

VERSION = '1'
FEET_M = 1.6
REL_MS = 4.5
CONTEST_MARGIN_M = .6
SPELL_GAP_S = .6
SAME_CARRY_S = 1.6
PASS_MIN_M = 4.0
PASS_MAX_S = 4.0
DISTINCT_M = 4.0
CHALLENGE_S, CHALLENGE_M = 1.2, 3.0
CUT_MIN_M = 6.0
CUT_MAX_S = 2.5          # a longer gap is a long ball chased down: 'loose'
DUEL_M = 5.0             # a winner this close to the passer at the release was in a duel with them, not reading a pass
FLIGHT_MS = 6.0
READ_M = 1.5
LOOSE_S = .8
SEQ_GAP_S = 5.0
NEIGHBOUR_S = .45          # the ball's velocity at a sample: from tracked neighbours at most this far away
BLIP_S = 2.0               # one sample of the other team between two spells of a team this close together: a blip
ISLAND_S = 1.0             # the ball's islands (the module doc): a stretch this short ...
ISLAND_M = 5.0             # ... reached and left by a jump this long ...
ISLAND_MS = 35.0           # ... at over this speed (goal_sequence.MAX_BALL_MS) ...
HAD_SAMPLES = 2            # what a win of the ball needs (the module doc): the losing team on the ball this many samples ...
KEPT_S = 5.0               # ... the winning team still on it this long after the win ...
KEPT_GAP_S = 3.5           # ... seen on it at least this often meanwhile ...
HELD_S = 1.0               # ... a steal given away: at the player's feet this long ...
SEEN_GAP_S, SEEN_SHARE = .6, .5   # ... and the ball seen on half the samples of a transfer longer than this


class Control:
    """One spell of the ball at a person's feet."""
    __slots__ = ('pid', 'team', 's0', 's1', 't0', 't1', 'samples', 'contested', 'index')

    def __init__(self, pid, team, s, t, contested):
        self.pid, self.team = int(pid), team
        self.s0 = self.s1 = int(s)
        self.t0 = self.t1 = float(t)
        self.samples = [int(s)]
        self.contested = int(bool(contested))
        self.index = -1

    @property
    def duration(self):
        return self.t1-self.t0

    def __repr__(self):
        return f'Control({self.team} {self.pid} {self.t0:.1f}-{self.t1:.1f})'


class Transfer:
    """What happened between two consecutive control spells."""
    __slots__ = ('kind', 'a', 'b', 'gap', 'travel', 'flight', 'evidence', 'read', 'offLine', 'index')

    def __init__(self, kind, a, b, gap, travel, flight, evidence, read=False, off_line=None):
        self.kind, self.a, self.b = kind, a, b
        self.gap, self.travel, self.flight, self.evidence = float(gap), float(travel), bool(flight), evidence
        self.read, self.offLine = bool(read), off_line
        self.index = -1

    @property
    def t(self):
        """The moment the ball arrived with the second person (the reception, the ball won)."""
        return self.b.t0

    @property
    def turnover(self):
        return self.a.team != self.b.team

    def __repr__(self):
        return f'Transfer({self.kind} {self.a.team}{self.a.pid}->{self.b.team}{self.b.pid} at {self.b.t0:.1f})'


class Sequence:
    """A team's spell of possession: control spells joined by carries and passes."""
    __slots__ = ('team', 'controls', 'transfers', 'start', 'end', 'endTransfer', 'index')

    def __init__(self, team, first, start=None):
        self.team = team
        self.controls = [first]
        self.transfers = []
        self.start = start            # the transfer that won the ball for this team (None: after a dead ball / unknown)
        self.end = 'open'             # 'challenge' / 'cut_out' / 'loose' / 'won' / 'dead' / 'lost_track' / 'open'
        self.endTransfer = None
        self.index = -1

    @property
    def t0(self):
        return self.controls[0].t0

    @property
    def t1(self):
        return self.controls[-1].t1

    @property
    def passes(self):
        return [x for x in self.transfers if x.kind == 'pass']

    def __repr__(self):
        return f'Sequence({self.team} {self.t0:.1f}-{self.t1:.1f} {len(self.controls)} spells, end {self.end})'


class Actions:
    """The action layer of one MatchData (see the module doc). `contexts`: {'A': TeamContext, 'B': ...} (the engine's)."""

    def __init__(self, data, contexts):
        started = time.perf_counter()
        self.data, self.ctx = data, contexts
        n = data.samples
        a = contexts['A']
        self.dead = a.phase == cx.DEAD
        self.live = data.calibrated.astype(bool) & (a.dir != 0) & ~self.dead
        self.dead_cum = np.concatenate([[0], np.cumsum(self.dead)])
        self._tracks()
        self._ball_velocity()
        self._controls()
        self._transfers()
        self._sequences()
        self.owner_seq = np.full(n, -1, np.int32)        # sample -> sequence index covering it (first control to last)
        for q in self.sequences:
            self.owner_seq[q.controls[0].s0:q.controls[-1].s1+1] = q.index
        self.seconds = round(time.perf_counter()-started, 2)

    # ---------------------------------------------------------------- people
    def _tracks(self):
        d = self.data
        obs_s = d.obs_sample()
        if not len(obs_s):
            self.tracks = {}                          # nobody placed on the pitch (a run without positions)
            return
        order = np.lexsort((obs_s, d.pid))
        pids = d.pid[order]
        starts = np.flatnonzero(np.r_[True, pids[1:] != pids[:-1]])
        ends = np.r_[starts[1:], len(order)]
        self.tracks = {int(pids[a]): (obs_s[order[a:b]], order[a:b]) for a, b in zip(starts, ends)}

    def row(self, pid, s):
        """The observation row of person pid at sample s, or -1."""
        tr = self.tracks.get(int(pid))
        if tr is None:
            return -1
        i = int(np.searchsorted(tr[0], s))
        return int(tr[1][i]) if i < len(tr[0]) and tr[0][i] == s else -1

    def pos(self, pid, s):
        """(x, y, vx, vy) of person pid at sample s (velocity NaN-free: 0 when unknown), or None."""
        i = self.row(pid, s)
        if i < 0:
            return None
        d = self.data
        vx, vy = float(d.vx[i]), float(d.vy[i])
        return float(d.x[i]), float(d.y[i]), (vx if math.isfinite(vx) else 0.0), (vy if math.isfinite(vy) else 0.0)

    def near_pos(self, pid, s, within=2):
        """pos() at s or at the nearest sample within `within` samples."""
        for k in range(within+1):
            for q in ((s,) if k == 0 else (s-k, s+k)):
                if 0 <= q < self.data.samples:
                    p = self.pos(pid, q)
                    if p:
                        return p
        return None

    def path(self, pid, s0, s1):
        """(samples, x, y, vx, vy) of person pid over samples s0..s1 (inclusive), where seen."""
        tr = self.tracks.get(int(pid))
        if tr is None:
            z = np.zeros(0)
            return z.astype(int), z, z, z, z
        a, b = np.searchsorted(tr[0], s0), np.searchsorted(tr[0], s1, side='right')
        rows = tr[1][a:b]
        d = self.data
        return tr[0][a:b], d.x[rows], d.y[rows], np.nan_to_num(d.vx[rows]), np.nan_to_num(d.vy[rows])

    def team_code(self, pid):
        return int(self.data.team_of[int(pid)])

    def team_of(self, pid):
        return {1: 'A', 2: 'B'}.get(self.team_code(pid))

    def people_at(self, s, team=None, outfield=True):
        """[(pid, x, y, vx, vy)] of the people of `team` ('A' / 'B', None: both teams) at sample s."""
        d = self.data
        r = d.rows(s)
        pid = d.pid[r]
        code = d.team_of[pid]
        mask = code > 0 if team is None else code == (1 if team == 'A' else 2)
        if outfield:
            mask = mask & ~d.is_keeper[pid]
        out = []
        for i in np.arange(r.start, r.stop)[mask]:
            vx, vy = float(d.vx[i]), float(d.vy[i])
            out.append((int(d.pid[i]), float(d.x[i]), float(d.y[i]), vx if math.isfinite(vx) else 0.0,
                        vy if math.isfinite(vy) else 0.0))
        return out

    # ---------------------------------------------------------------- the ball
    def _islands(self, tracked):
        """The tracked samples that are islands of the ball's track (ball_islands), as a mask."""
        d = self.data
        out = np.zeros(len(tracked), bool)
        idx = np.flatnonzero(tracked)
        if len(idx):
            out[idx[ball_islands(d.t[idx], d.ball[idx])]] = True
        return out

    def _ball_velocity(self):
        d = self.data
        n = d.samples
        # tracked AND placed on the pitch: a sighting without a pitch position is nobody's (the module doc, CONTROL)
        tracked = (d.ballState == 1) & np.all(np.isfinite(d.ball), axis=1)
        self.islands = self._islands(tracked)
        tracked = tracked & ~self.islands
        v = np.full((n, 2), np.nan)
        for s in np.flatnonzero(tracked):
            lo = s-1 if s-1 >= 0 and tracked[s-1] and d.t[s]-d.t[s-1] <= NEIGHBOUR_S else None
            hi = s+1 if s+1 < n and tracked[s+1] and d.t[s+1]-d.t[s] <= NEIGHBOUR_S else None
            if lo is None and hi is None:
                continue
            a, b = (lo if lo is not None else s), (hi if hi is not None else s)
            dt = float(d.t[b]-d.t[a])
            if dt > 0:
                v[s] = (d.ball[b]-d.ball[a])/dt
        self.bvel = v
        self.tracked = tracked & self.live

    def ball(self, s):
        """(x, y) of the tracked ball at sample s on live play, or None."""
        if 0 <= s < self.data.samples and self.tracked[s]:
            return float(self.data.ball[s][0]), float(self.data.ball[s][1])
        return None

    def ball_speed(self, s):
        v = self.bvel[s]
        return float(math.hypot(v[0], v[1])) if np.all(np.isfinite(v)) else None

    # ---------------------------------------------------------------- control spells
    def _controls(self):
        d = self.data
        n = d.samples
        owner = np.full(n, -1, np.int64)
        contested = np.zeros(n, bool)
        for s in np.flatnonzero(self.tracked):
            r = d.rows(int(s))
            pid = d.pid[r]
            code = d.team_of[pid]
            keep = code > 0
            if not keep.any():
                continue
            x, y = d.x[r][keep], d.y[r][keep]
            bx, by = d.ball[s]
            dist = np.hypot(x-bx, y-by)
            k = int(np.argmin(dist))
            if dist[k] > FEET_M:
                continue
            bv = self.bvel[s]
            if np.all(np.isfinite(bv)):
                pvx, pvy = float(d.vx[r][keep][k]), float(d.vy[r][keep][k])
                pvx, pvy = (pvx if math.isfinite(pvx) else 0.0), (pvy if math.isfinite(pvy) else 0.0)
                if math.hypot(bv[0]-pvx, bv[1]-pvy) > REL_MS:
                    continue                                # the ball going past them
            owner[s] = int(pid[keep][k])
            other = code[keep] != code[keep][k]
            if other.any() and float(dist[other].min())-float(dist[k]) < CONTEST_MARGIN_M:
                contested[s] = True
        self.owner = owner
        self.contested = contested
        spells = []
        cur = None
        for s in np.flatnonzero(owner >= 0):
            s = int(s)
            p = int(owner[s])
            t = float(d.t[s])
            if cur is not None and cur.pid == p and t-cur.t1 <= SPELL_GAP_S and not self._dead_between(cur.s1, s):
                cur.s1, cur.t1 = s, t
                cur.samples.append(s)
                cur.contested += int(contested[s])
                continue
            if cur is not None:
                spells.append(cur)
            cur = Control(p, self.team_of(p), s, t, contested[s])
        if cur is not None:
            spells.append(cur)
        # the same person again soon after (the ball pushed ahead, a sample without it): one spell (a carry)
        merged = []
        for c in spells:
            last = merged[-1] if merged else None
            if last is not None and last.pid == c.pid and c.t0-last.t1 <= SAME_CARRY_S and not self._dead_between(last.s1, c.s0):
                last.s1, last.t1 = c.s1, c.t1
                last.samples.extend(c.samples)
                last.contested += c.contested
            else:
                merged.append(c)
        # a single sighting of the ball near a player of the OTHER team between two spells of one team, close in time, is a
        # blip (a ball passing a player, a misplaced detection): it never makes two turnovers
        kept = []
        for k, c in enumerate(merged):
            prev = kept[-1] if kept else None
            nxt = merged[k+1] if k+1 < len(merged) else None
            if (len(c.samples) == 1 and prev is not None and nxt is not None and prev.team == nxt.team != c.team
                    and nxt.t0-prev.t1 <= BLIP_S):
                continue
            kept.append(c)
        for i, c in enumerate(kept):
            c.index = i
        self.controls = kept

    def _dead_between(self, s0, s1):
        return bool(self.dead_cum[s1+1]-self.dead_cum[s0] > 0)

    # ---------------------------------------------------------------- transfers
    def _flight_seen(self, s0, s1):
        """Whether the tracked ball was seen moving at flight speed between samples s0 and s1 (exclusive)."""
        for s in range(s0+1, s1):
            if self.tracked[s]:
                v = self.ball_speed(s)
                if v is not None and v >= FLIGHT_MS:
                    return True
        return False

    def _distinct(self, a, b):
        """Whether the passer and the receiver were two people: both seen DISTINCT_M or more apart around the release."""
        for s in range(max(0, a.s1-2), min(self.data.samples, a.s1+3)):
            pa, pb = self.pos(a.pid, s), self.pos(b.pid, s)
            if pa and pb:
                return math.hypot(pa[0]-pb[0], pa[1]-pb[1]) >= DISTINCT_M
        return False

    def _transfers(self):
        d = self.data
        out = []
        for a, b in zip(self.controls, self.controls[1:]):
            if self._dead_between(a.s1, b.s0):
                continue
            gap = b.t0-a.t1
            if gap > SEQ_GAP_S:
                continue
            ba, bb = d.ball[a.s1], d.ball[b.s0]
            travel = float(math.hypot(bb[0]-ba[0], bb[1]-ba[1]))
            flight = self._flight_seen(a.s1, b.s0) or (gap > 0 and travel/gap >= FLIGHT_MS)
            adjacent = b.s0-a.s1 <= 1
            seen_between = sum(1 for s in range(a.s1+1, b.s0) if self.tracked[s])
            evidence = 'observed' if adjacent or (self._flight_seen(a.s1, b.s0) and seen_between >= max(1, (b.s0-a.s1-1)//2)) \
                else 'inferred'
            if a.team == b.team:
                if a.pid == b.pid:
                    kind = 'carry'
                elif travel >= PASS_MIN_M and gap <= PASS_MAX_S and self._distinct(a, b):
                    kind = 'pass'
                else:
                    kind = 'unclear'
                out.append(Transfer(kind, a, b, gap, travel, flight, evidence))
                continue
            pa = self.near_pos(a.pid, a.s1)
            pb = self.near_pos(b.pid, a.s1)
            close = pa is not None and pb is not None and math.hypot(pa[0]-pb[0], pa[1]-pb[1]) <= CHALLENGE_M
            near_passer = pa is not None and pb is not None and math.hypot(pa[0]-pb[0], pa[1]-pb[1]) < DUEL_M
            if gap <= CHALLENGE_S and travel < CUT_MIN_M and close:
                out.append(Transfer('challenge', a, b, gap, travel, flight, evidence))
            elif travel >= CUT_MIN_M and gap <= CUT_MAX_S and flight and not near_passer:
                off = None
                if pb is not None:
                    off = _off_line(pb[0], pb[1], ba, bb)
                read = off is not None and off >= READ_M
                out.append(Transfer('cut_out', a, b, gap, travel, flight, evidence, read=read, off_line=off))
            elif gap >= LOOSE_S:
                out.append(Transfer('loose', a, b, gap, travel, flight, evidence))
            else:
                out.append(Transfer('won', a, b, gap, travel, flight, 'inferred'))
        for i, x in enumerate(out):
            x.index = i
        self.transfers = out
        self.after = {x.a.index: x for x in out}            # control index -> the transfer that followed it
        self.before = {x.b.index: x for x in out}           # control index -> the transfer that led to it

    # ---------------------------------------------------------------- sequences
    def _sequences(self):
        seqs = []
        cur = None
        for c in self.controls:
            tr = self.before.get(c.index)
            if cur is not None and tr is not None and tr.a is cur.controls[-1] and not tr.turnover:
                cur.controls.append(c)
                cur.transfers.append(tr)
                continue
            if cur is not None:
                if tr is not None and tr.a is cur.controls[-1] and tr.turnover:
                    cur.end, cur.endTransfer = tr.kind, tr
                elif self._dead_between(cur.controls[-1].s1, c.s0):
                    cur.end = 'dead'
                else:
                    cur.end = 'lost_track'
                seqs.append(cur)
            start = tr if (tr is not None and tr.turnover) else None
            cur = Sequence(c.team, c, start)
        if cur is not None:
            seqs.append(cur)
        for i, q in enumerate(seqs):
            q.index = i
        self.sequences = seqs
        self.seq_of_control = {c.index: q for q in seqs for c in q.controls}

    # ---------------------------------------------------------------- queries
    def control_at(self, s):
        """The control spell covering sample s (or None)."""
        p = int(self.owner[s]) if 0 <= s < len(self.owner) else -1
        if p < 0:
            return None
        lo, hi = 0, len(self.controls)-1
        while lo <= hi:
            m = (lo+hi)//2
            c = self.controls[m]
            if c.s1 < s:
                lo = m+1
            elif c.s0 > s:
                hi = m-1
            else:
                return c
        return None

    def sequence_at(self, s):
        """The possession sequence (either team) covering sample s, or None."""
        i = int(self.owner_seq[s]) if 0 <= s < len(self.owner_seq) else -1
        return self.sequences[i] if i >= 0 else None

    def carrier_at(self, s, slack=2):
        """The control spell at s, or the one that ended at most `slack` samples before s inside the same sequence (the
        carrier between two sightings of the ball)."""
        c = self.control_at(s)
        if c is not None:
            return c
        q = self.sequence_at(s)
        if q is None:
            return None
        best = None
        for c in q.controls:
            if c.s1 <= s and s-c.s1 <= slack:
                best = c
        return best

    # ---------------------------------------------------------------- what a win of the ball needs (the module doc)
    def _clear(self, controls):
        """The samples of these spells on which nobody of the other team was as near the ball (not contested)."""
        return sum(1 for k in controls for s in k.samples if not self.contested[s])

    def had_ball(self, c, samples=HAD_SAMPLES):
        """Whether the team of control spell c had the ball: its sequence up to and including c held it on `samples`
        samples or more with nobody of the other team as near (a challenge on a carrier is no possession of the
        challenger: amateur 10:30.5, two samples of a defender's foot beside the carrier made a 'win' back)."""
        q = self.seq_of_control.get(c.index)
        if q is None:
            return False
        return self._clear([k for k in q.controls if k.index <= c.index]) >= samples

    def possessed(self, c, samples=HAD_SAMPLES):
        """Whether the team that got the ball at control spell c then had it: its sequence from c on held it on
        `samples` uncontested samples or more (the other team's 'regain' that was one sighting, or a foot in, is no
        regain)."""
        q = self.seq_of_control.get(c.index)
        if q is None:
            return False
        return self._clear([k for k in q.controls if k.index >= c.index]) >= samples

    def kept_for(self, c, seconds=KEPT_S):
        """Whether the team that got the ball at control spell c kept it for `seconds` (the module doc): its sequence
        still had the ball that long after c began (no transfer to the other team before), the team seen on the ball at
        least every KEPT_GAP_S meanwhile."""
        q = self.seq_of_control.get(c.index)
        if q is None or q.t1-c.t0 < seconds:
            return False
        prev = None
        for k in q.controls:
            if k.index < c.index:
                continue
            if prev is not None and k.t0-prev.t1 > KEPT_GAP_S:
                return False
            if k.t0 > c.t0+seconds:
                break
            prev = k
        return True

    def secure(self, c, held_s=HELD_S):
        """Whether control spell c was a clean spell at the person's feet: held for held_s or more, the ball's speed known
        (seen moving with them) on most of its samples and contested on few."""
        if c.t1-c.t0 < held_s:
            return False
        known = sum(1 for s in c.samples if np.all(np.isfinite(self.bvel[s])))
        return known >= .6*len(c.samples) and c.contested <= .3*len(c.samples)

    def seen_between(self, x):
        """Whether the ball was seen through transfer x: its spells adjacent or SEEN_GAP_S apart or less, else the ball
        tracked on SEEN_SHARE or more of the samples between them."""
        if x.b.t0-x.a.t1 <= SEEN_GAP_S or x.b.s0-x.a.s1 <= 1:
            return True
        between = range(x.a.s1+1, x.b.s0)
        return sum(1 for s in between if self.tracked[s]) >= SEEN_SHARE*len(between)

    def real_turnover(self, x):
        """A change of possession both sides of which were seen (the module doc): the losing team had the ball, the winning
        team then had it, and the ball was seen through it."""
        return x.turnover and self.had_ball(x.a) and self.possessed(x.b) and self.seen_between(x)

    def pressure(self, carrier_pid, s):
        """(opponent pid, distance m, closing m/s) of the nearest opponent of the carrier at sample s, or None."""
        me = self.pos(carrier_pid, s)
        team = self.team_of(carrier_pid)
        if me is None or team is None:
            return None
        best = None
        for q, x, y, vx, vy in self.people_at(s, 'B' if team == 'A' else 'A'):
            dist = math.hypot(x-me[0], y-me[1])
            if best is None or dist < best[1]:
                if dist > 0:
                    ux, uy = (me[0]-x)/dist, (me[1]-y)/dist
                    closing = vx*ux+vy*uy-(me[2]*ux+me[3]*uy)
                else:
                    closing = 0.0
                best = (q, dist, closing)
        return best

    def depth(self, team, x, s):
        return float(self.ctx[team].depth(x, s))

    def summary(self):
        from collections import Counter
        return {'controls': len(self.controls), 'controlled': int((self.owner >= 0).sum()),
                'transfers': dict(Counter(x.kind for x in self.transfers)),
                'reads': sum(1 for x in self.transfers if x.kind == 'cut_out' and x.read),
                'sequences': len(self.sequences), 'ends': dict(Counter(q.end for q in self.sequences)),
                'seconds': self.seconds}


def ball_islands(t, xy, island_s=ISLAND_S, island_m=ISLAND_M, island_ms=ISLAND_MS):
    """Per placed sighting of the ball (times t, positions xy (n, 2), in time order), whether it is an island (the module
    doc): read in time order against the last sighting kept, a stretch between two jumps that the kept track cannot
    reach and that lasts island_s or less is not the ball. The first stretch is kept unless it is that short and the
    next one, longer, cannot be reached from it (the track started on another object)."""
    n = len(t)
    out = np.zeros(n, bool)
    if n < 2:
        return out

    def jump(i, j):
        dist = float(math.hypot(float(xy[j][0]-xy[i][0]), float(xy[j][1]-xy[i][1])))
        return dist >= island_m and dist > island_ms*max(1e-3, float(t[j]-t[i]))
    starts = [0]+[i+1 for i in range(n-1) if jump(i, i+1)]
    ends = starts[1:]+[n]
    first = 0
    if len(starts) > 1 and float(t[ends[0]-1]-t[0]) <= island_s and             float(t[ends[1]-1]-t[starts[1]]) > float(t[ends[0]-1]-t[0]):
        out[:ends[0]] = True
        first = 1
    last = None
    for a, b in zip(starts[first:], ends[first:]):
        if last is not None and jump(last, a) and float(t[b-1]-t[a]) <= island_s:
            out[a:b] = True
            continue
        last = b-1
    return out


def ball_spikes(t, xy, spike_s=ISLAND_S, spike_m=ISLAND_M, max_ms=ISLAND_MS):
    """Per placed sighting of the ball (times t, positions xy (n, 2), in time order, the islands already out), whether it
    belongs to a spike (the module doc): at each jump left, the shortest tail of the stretch before it, or else head of
    the stretch after it, lasting spike_s or less, without which the track joins up at a possible speed, every sighting
    of it spike_m or more off that joined path, and the stretch across the jump longer than it."""
    n = len(t)
    out = np.zeros(n, bool)
    if n < 3:
        return out

    def dist(i, j):
        return float(math.hypot(float(xy[j][0]-xy[i][0]), float(xy[j][1]-xy[i][1])))

    def jump(i, j):
        dd = dist(i, j)
        return dd >= spike_m and dd > max_ms*max(1e-3, float(t[j]-t[i]))

    def off_path(k, i, j):
        ax, ay, bx, by = float(xy[i][0]), float(xy[i][1]), float(xy[j][0]), float(xy[j][1])
        vx, vy = bx-ax, by-ay
        L2 = vx*vx+vy*vy
        u = 0.0 if L2 < 1e-9 else min(1.0, max(0.0, ((float(xy[k][0])-ax)*vx+(float(xy[k][1])-ay)*vy)/L2))
        return math.hypot(float(xy[k][0])-(ax+u*vx), float(xy[k][1])-(ay+u*vy))

    jumps = [i for i in range(n-1) if jump(i, i+1)]
    bounds = [0]+[i+1 for i in jumps]+[n]

    def stretch_s(i):
        """How long the stretch holding sighting i (between two jumps) lasts."""
        a = max(b for b in bounds if b <= i)
        b = min(b for b in bounds if b > i)
        return float(t[b-1]-t[a])
    for i in jumps:
        if out[i] or out[i+1]:
            continue
        best = None
        s = i
        while s >= 1 and float(t[i]-t[s]) <= spike_s:
            p = s-1
            if not jump(p, i+1) and all(off_path(k, p, i+1) >= spike_m for k in range(s, i+1)):
                if stretch_s(i+1) > float(t[i]-t[s]):
                    best = (s, i)
                break
            s -= 1
        if best is None:
            e = i+1
            while e <= n-2 and float(t[e]-t[i+1]) <= spike_s:
                q = e+1
                if not jump(i, q) and all(off_path(k, i, q) >= spike_m for k in range(i+1, e+1)):
                    if stretch_s(i) > float(t[e]-t[i+1]):
                        best = (i+1, e)
                    break
                e += 1
        if best is not None:
            out[best[0]:best[1]+1] = True
    return out


def _off_line(px, py, a, b):
    """Distance of point P from the infinite line through a and b (b != a), metres."""
    dx, dy = float(b[0]-a[0]), float(b[1]-a[1])
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return math.hypot(px-a[0], py-a[1])
    return abs(-(px-a[0])*dy+(py-a[1])*dx)/L
