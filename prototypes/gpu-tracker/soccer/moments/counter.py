"""Counter-attacks: when an attack counts as one. One rule for the goals (goals.py: a goal's kind, its review's first key
moment) and the key moments (detectors/transition.py: a quick attack after winning the ball).

WHAT COUNTS, in the data providers' definitions and the research (looked up Dec 2):
  - Opta (Stats Perform), "fast break": an attempt created after a team quickly turns defence into attack, winning the
    ball in its own half (a counter-attack). Its "direct attack" starts just inside the team's own half with at least
    50% of its movement towards the opposition's goal; its "high turnover" is a possession that started in open play 40
    metres or less from the opponents' goal.
  - StatsBomb, play pattern "From Counter": the possession began with an open-play turnover outside the counter-attacking
    team's final third, was at least 75% direct towards goal (their possession-chain measure) and covered at least 18
    yards towards goal.
  - Wyscout: after a turnover the team switches quickly from defence to attack, trying to catch the opponent out of its
    defensive shape.
  - The research (Tenga et al. 2010; Fernandez-Navarro et al. 2018; Gonzalez-Rodenas et al.): counters start with the
    ball won in open play and exploit the opponents' imbalance; the first seconds after the regain count most (England
    Football puts an average counter at about 8 s; coaching sources give 8-12 s before a defence has re-formed).

THE RULE HERE (tracking, not event data: the ball's track is noisier than an event feed's coordinates, so Opta's 50%
rather than StatsBomb's 75% for directness):
  1. the attack began with the ball won from the other team in open play: an interception, a tackle, a loose ball, a
     clearance won. That includes the ball won while defending the opponents' corner, free kick or throw-in (one of
     theirs SET_PIECE_DEFEND_S or less before the regain): 'after their set piece'. A team's own restart is no counter;
  2. where it was won: HIGH_TURNOVER_M (Opta's 40 m) or less from the goal it attacks -> a 'high_turnover' (the ball won
     back high up the pitch, a pressing win) when the shot came HIGH_MAX_S or sooner after it; there is no room, and no
     need, to travel far from there. Farther out -> a 'counter_attack' when
  3. it went towards goal: PROGRESS_MIN_M (18 yards) or more, DIRECT_MIN or more of the ball's movement in depth forward
     (directness: the depth gained over the sum of every 1 s step's change in depth),
  4. quickly: at PACE_MIN_MS or more towards goal on average, the shot (for a key moment, the furthest point reached)
     COUNTER_MAX_S or sooner after the regain. None of the definitions sets a time limit; pace is what tells a break
     from a build-up (Dec 2, on the seven goals of the two test matches: the counters 3.9-4.8 m/s, the build-ups 1.4-1.9
     m/s; an amateur counter of 62 m took 15.8 s).
A brief interruption does not end a counter (goals.py, goal_sequence.py): the other team on the ball BRIEF_S or less
without taking it out of the attacking team's attacking half, the attacking team winning it straight back (a
counter-press), as a coach would tell the attack.
"""
import math

COUNTER_MAX_S = 20.0        # a counter's shot this long or less after the regain ...
PACE_MIN_MS = 3.0           # ... at this pace towards goal or more (metres gained a second)
PROGRESS_MIN_M = 16.5       # 18 yards (StatsBomb)
DIRECT_MIN = .5             # Opta's direct attack: at least half of the movement towards goal
HIGH_TURNOVER_M = 40.0      # won this close to the goal attacked or closer: a high turnover (Opta) ...
HIGH_MAX_S = 10.0           # ... when the shot came this soon after it
SET_PIECE_DEFEND_S = 20.0   # an opposition set piece this long or less before the regain: the counter came from defending it
FULL_LENGTH_M = 105.0       # the distances above are a full-size pitch's: a smaller one (youth formats) scales them
BRIEF_S = 5.0               # the other team on the ball this long or less, the ball kept in the attacking half: an
                            # interruption of the counter, not its end
STEP_S = 1.0                # the ball's depth is read in steps this long for the directness
SET_PIECES = ('CORNER_KICK', 'FREE_KICK', 'THROW_IN')
STOPS = ('OUT_OF_PLAY', 'RESTART_PREPARATION', 'HALFTIME', 'NON_MATCH_FOOTAGE')    # the match state's stoppages (goals.STOPS)
RESTART_NEAR_S = 3.0        # a restart event this close to the end of a stoppage restarted it (goals._restart_before)
KINDS = ('counter_attack', 'high_turnover')
WORDS = {'counter_attack': 'a counter-attack', 'high_turnover': 'a high turnover'}
SET_PIECE_WORDS = {'CORNER_KICK': 'corner', 'FREE_KICK': 'free kick', 'THROW_IN': 'throw-in'}


def directness(depths):
    """The share of the ball's movement in depth that went towards goal: the depth gained over the sum of the changes
    between consecutive readings (1 for a straight run at goal, 0 or less for no progress); None with fewer than two."""
    ds = [float(v) for v in depths if v is not None and math.isfinite(float(v))]
    if len(ds) < 2:
        return None
    moved = sum(abs(b-a) for a, b in zip(ds, ds[1:]))
    if moved <= 1e-6:
        return 0.0
    return (ds[-1]-ds[0])/moved


def scale(length):
    """The factor the full-size distances take on a pitch this long (1 on a 105 m pitch, never above 1)."""
    return min(1.0, max(.4, float(length)/FULL_LENGTH_M)) if length else 1.0


def zone(depth_won, length):
    """'own_half', 'opposition_half' (past halfway, farther than HIGH_TURNOVER_M from goal) or 'high' (HIGH_TURNOVER_M or
    closer, scaled to the pitch) for a regain this far (m) from the team's own goal line."""
    if length-depth_won <= HIGH_TURNOVER_M*scale(length):
        return 'high'
    return 'own_half' if depth_won <= length/2 else 'opposition_half'


def classify(won_t, end_t, depth_won, depth_end, depths, length, after_set_piece=None, own_restart=False):
    """Does the attack from a regain at won_t (depth_won metres from the team's own goal line) to end_t (the shot, or the
    furthest point reached, depth_end) count as a counter-attack? depths: the ball's depth every STEP_S from the regain
    (None where it was not seen); after_set_piece: the opponents' restart type just before the regain, if any;
    own_restart: the attack came from the team's own restart (never a counter).
    Returns {'kind': 'counter_attack' | 'high_turnover' | None, 'zone', 'fromGoalM', 'seconds', 'progressM', 'directness',
    'afterSetPiece', 'reasons' (why not, when not)}."""
    out = {'kind': None, 'zone': None, 'fromGoalM': None, 'seconds': None, 'progressM': None, 'directness': None,
           'afterSetPiece': after_set_piece if after_set_piece in SET_PIECES else None, 'reasons': []}
    if own_restart:
        out['reasons'].append('own_restart')
        return out
    if won_t is None or end_t is None or depth_won is None or depth_end is None or not length:
        out['reasons'].append('unmeasured')
        return out
    seconds = float(end_t)-float(won_t)
    progress = float(depth_end)-float(depth_won)
    direct = directness([depth_won]+list(depths or [])+[depth_end])
    out.update(zone=zone(float(depth_won), float(length)), fromGoalM=round(float(length)-float(depth_won), 1),
               seconds=round(seconds, 1), progressM=round(progress, 1), directness=None if direct is None else round(direct, 2),
               paceMS=round(progress/seconds, 1) if seconds > 0 else None)
    if seconds < 0:
        out['reasons'].append('unmeasured')
        return out
    if out['zone'] == 'high':
        # won back near the goal: a high turnover when the shot came soon after (no distance to travel)
        if seconds > HIGH_MAX_S:
            out['reasons'].append('too_slow')
        else:
            out['kind'] = 'high_turnover'
        return out
    if seconds > COUNTER_MAX_S or (seconds > 0 and progress/seconds < PACE_MIN_MS):
        out['reasons'].append('too_slow')
    if progress < PROGRESS_MIN_M*scale(length):
        out['reasons'].append('too_short')
    if direct is not None and direct < DIRECT_MIN:
        out['reasons'].append('not_direct')
    if not out['reasons']:
        out['kind'] = 'counter_attack'
    return out


def set_piece_before(state, t_won, team):
    """The set piece (SET_PIECES) `team` restarted play with, SET_PIECE_DEFEND_S or less before t_won, per the match state
    (fullmatch/gamestate.py: the last stoppage ending in that time, and the restart event at its end, as goals.py reads a
    goal's); None without a state, a stoppage, a restart event of `team` or when it was another restart (a goal kick, a
    kick-off). The key moments use it (detectors/transition.py); where the ball was restarted is never guessed from."""
    if not state:
        return None
    end = None
    for r in state.get('timeline') or []:
        try:
            t1 = float(r['t1'])
        except (KeyError, TypeError, ValueError):
            continue
        if r.get('state') in STOPS and t_won-SET_PIECE_DEFEND_S <= t1 <= t_won-.3 and (end is None or t1 > end):
            end = t1
    if end is None:
        return None
    near = []
    for e in state.get('events') or []:
        try:
            dt = abs(float(e['t'])-end)
        except (KeyError, TypeError, ValueError):
            continue
        if e.get('status') != 'removed' and dt <= RESTART_NEAR_S and str(e.get('type') or '').endswith(('_KICK', 'THROW_IN', '_RESTART')):
            near.append((dt, e))
    if not near:
        return None
    e = min(near, key=lambda r: r[0])[1]
    return e['type'] if e.get('team') == team and e.get('type') in SET_PIECES else None


def describe(c, team_word='The team', other_word='the other team'):
    """A few words for a counter (classify's record): 'a counter-attack from their own half after Team B's corner'."""
    if not c or c.get('kind') not in KINDS:
        return ''
    where = {'own_half': ' from their own half', 'opposition_half': ' from midfield', 'high': ' high up the pitch'}.get(c.get('zone'), '')
    sp = c.get('afterSetPiece')
    after = f" after defending {other_word}'s {SET_PIECE_WORDS[sp]}" if sp in SET_PIECE_WORDS else ''
    return f"{WORDS[c['kind']]}{where}{after}"
