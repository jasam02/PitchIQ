"""Full match analysis: how a team played across the whole valid match timeline, in eight categories, each rated only
from enough reliable, repeated evidence, with the evidence kept so the rating can be explained and reproduced.

    scan(engine, rec2)                           -> the measurements (cached per analysis key, no rating in it)
    analyse(engine, scan, team, prof, ...)       -> the section for one team and coaching profile (cheap: a level change
                                                    re-rates the same scan)

HOW EVERY CATEGORY IS RATED (rubric version RUBRIC_VERSION):
1. ELIGIBLE SITUATIONS. Sample-based categories look at one sample a second (every STEP-th sample of the 5 Hz MatchData)
   of LIVE play only: the match state in play (no stoppage, set piece setup or halftime), the frame calibrated, the
   attacking direction known, plus the category's own conditions (the phase as possession v2 names it, the ball or a
   named carrier, enough of the team in view). Consecutive eligible seconds are one SITUATION (gaps of JOIN_S or less
   joined, at most SITUATION_MAX_S long), so a long spell does not count as dozens of independent examples. Event
   categories take one situation per event: a possession spell (ball control), a change of possession (transitions).
2. Each sample or event is POSITIVE, CONCERN or NEUTRAL by the category's rule for the coaching band (development /
   intermediate / advanced: soccer/moments/language.BANDS); a situation is positive or concern by the majority of its
   decided samples, else neutral.
3. A situation's WEIGHT is its reliability (the share of the team's ten outfield players in view) times its relevance
   (nearer the team's own goal for a defensive category, nearer the opponents' for an attacking one).
4. SCORE = 100 x weighted positive / weighted (positive + concern) situations: the share of decided situations the
   rule calls good. Shown when MIN_DECIDED or more situations were decided over MIN_ELIGIBLE_S or more seconds; 'low
   confidence' under CONFIDENT_DECIDED decided situations or with an 80% interval wider than WIDE_INTERVAL points;
   otherwise NOT ENOUGH DATA and no number at all (never a default).
5. EVIDENCE: the counts (eligible, positive, concern, neutral), the seconds, the coverage of the team's live time, the
   80% Wilson interval of the positive share, the indicators behind it, example times (the clearest positive and
   concern situations, a minute or more apart, each with a diagram), the key-moment episodes of the category and the
   goals whose breakdown is evidence for it (goal_story.CATEGORY). Goals are examples only: they never change a score.

The bands (Needs work 0-39, Inconsistent 40-59, Solid 60-74, Strong 75-89, Excellent 90-100) and every threshold are
PitchIQ proposals, not validated standards: there are no expert-labelled matches to tune them on, and a score is the
share of situations the rule calls good, never a comparison with professional numbers. Possession share is shown as a
fact and never scored. A beginner team is not judged against formation discipline: the development band rates
spreading out, going to the ball with help, someone staying back and getting back after losing the ball.

Not measured (no data for it): passes and passing decisions, body orientation, communication, pressing triggers,
effort or intent; areas the camera did not show are never judged.
"""
import math

import numpy as np

from . import context as cx
from . import geometry as geo
from . import overlay as ov
from .detectors import common as cm
from .detectors import pressure as pr

SCAN_VERSION = '3'
PRESS_FROM_S = 1.0          # pressure after a loss counts from this long after it (the loser stands next to the ball)
OBSERVED_MIN_S = .4         # a spell possession v2 observed (not only inferred) this long can be judged a cheap loss
NEAR_GOAL_M = 25.0          # the ball nearer its goal than this: players in the penalty area, not goal-side, count
REST_BEHIND_M = 5.0         # a rest defender is this far or more behind the ball
RUBRIC_VERSION = '1'
STEP = 5                    # every 5th sample: one a second
JOIN_S, SITUATION_MAX_S = 2.0, 10.0
MIN_DECIDED, CONFIDENT_DECIDED = 12, 30
MIN_ELIGIBLE_S = 30.0
WIDE_INTERVAL = 30.0
WILSON_Z = 1.2816           # 80%
EXAMPLE_SPACING_S = 60.0
MAX_EXAMPLES = 3
LABELS = ((90, 'Excellent'), (75, 'Strong'), (60, 'Solid'), (40, 'Inconsistent'), (0, 'Needs work'))
CATEGORIES = (('team_shape', 'Team shape'), ('defensive_organisation', 'Defensive organisation'), ('team_balance', 'Team balance'),
              ('ball_control', 'Ball control'), ('attacking_support', 'Attacking support'), ('transitions', 'Transitions'),
              ('positional_coordination', 'Positional coordination'), ('pressing_cover', 'Pressing and cover'))
BAND_KEYS = ('development', 'intermediate', 'advanced')

# ---------------------------------------------------------------- the rubric (PitchIQ proposals, per band)
T = {
    'shape_len_good': (45, 40, 36), 'shape_len_bad': (60, 52, 46),          # out of possession: length (m)
    'shape_gap_good': (16, 13, 11), 'shape_gap_bad': (26, 21, 18),          # back line to midfield (m)
    'shape_wid_good': (30, 36, 40), 'shape_wid_bad': (18, 24, 28),          # in possession: width (m)
    'shape_len_own_bad': (70, 62, 58),                                       # in possession: length (m)
    'def_goal_side_good': (4, 5, 6), 'def_goal_side_bad': (2, 3, 3),         # outfield players between ball and goal
    'def_central_good': (1, 2, 2),                                           # ... of them central, ball near goal
    'def_box_good': (3, 4, 5), 'def_box_bad': (1, 2, 2),                     # ball within NEAR_GOAL_M: players in the box
    'bal_rest_good': (1, 2, 3), 'bal_rest_min': (1, 2, 2),                   # outfield players 10 m+ behind the ball
    'sup_options_good': (1, 2, 3),                                           # open options around the carrier
    'tr_goal_side_good': (3, 4, 5), 'tr_goal_side_bad': (1, 2, 3),           # goal-side 5 s after losing the ball
    'bc_retain_s': (5, 8, 10),                                               # a spell kept this long
    'coord_spread_good': (12, 9, 7), 'coord_spread_bad': (20, 15, 12),       # back line depth spread (m)
}
MEASURES = {
    'team_shape': {'development': 'Whether the team spreads out with the ball and gets closer together without it.',
                   'intermediate': 'Compactness without the ball (length, back line to midfield) and width with it.',
                   'advanced': 'Phase-specific shape: a compact block without the ball, width and connected units with it.'},
    'defensive_organisation': {'development': 'Whether players get between the ball and their own goal when the other team has it.',
                               'intermediate': 'Players goal-side of the ball and the centre protected when the opponents attack.',
                               'advanced': 'Numbers behind the ball and central protection by phase, relative to the danger.'},
    'team_balance': {'development': 'Whether someone stays back when the team attacks.',
                     'intermediate': 'Cover behind the attack: two or more players behind the ball, one of them central.',
                     'advanced': 'Rest defence: numbers and a central screen behind the ball against the opponents left forward.'},
    'ball_control': {'development': 'Keeping the ball together and moving forward with it.',
                     'intermediate': 'How long possession lasts, whether it moves forward, and quick losses in the own half.',
                     'advanced': 'Retention and progression of possession spells; cheap losses in the own half. Possession share is not scored.'},
    'attacking_support': {'development': 'Whether the player with the ball has a team-mate to pass to.',
                          'intermediate': 'Open support options around the ball carrier, and carriers left isolated under pressure.',
                          'advanced': 'Support angles around the carrier including a forward option; isolation under pressure.'},
    'transitions': {'development': 'Running back after losing the ball, and going forward after winning it.',
                    'intermediate': 'Getting goal-side or pressing within 5 s of a loss; moving the ball forward after a gain.',
                    'advanced': 'Counter-pressing or recovering goal-side after a loss; forward play and support after a gain.'},
    'positional_coordination': {'development': 'Spreading out instead of everyone chasing the ball.',
                                'intermediate': 'The back line level as a unit, and not crowding the ball.',
                                'advanced': 'The back line moving as one unit relative to the ball, and space kept between team-mates.'},
    'pressing_cover': {'development': 'Going to the ball, with a team-mate helping behind.',
                       'intermediate': 'Pressure on the ball carrier with a covering player behind the presser.',
                       'advanced': 'Collective pressure: no presser without cover, no two pressing one while an option is free.'},
}
RULES = {
    'team_shape': 'Without the ball: positive when the team is no longer than {shape_len_good} m and its back line and midfield '
                  'are within {shape_gap_good} m; a concern from {shape_len_bad} m long or {shape_gap_bad} m between them. With the '
                  'ball: positive at {shape_wid_good} m wide or more; a concern under {shape_wid_bad} m or from {shape_len_own_bad} m long.',
    'defensive_organisation': 'Opponents on the ball within 70 m of the goal: positive with {def_goal_side_good}+ outfield players '
                              'goal-side (and {def_central_good}+ of them central when the ball is within 40 m); a concern with '
                              '{def_goal_side_bad} or fewer in the own half, or nobody central within 35 m. With the ball within 25 m '
                              '(where nobody can be goal-side): positive with {def_box_good}+ in the penalty area, a concern with '
                              '{def_box_bad} or fewer.',
    'team_balance': 'Team on the ball 40 m+ from its own goal: positive with {bal_rest_good}+ outfield players 5 m or more behind the '
                    'ball (one central above the development band); a concern with fewer than {bal_rest_min} while more opponents '
                    'stand behind the ball.',
    'ball_control': 'Each possession spell: positive when kept {bc_retain_s} s or more or moved 15 m+ towards goal; a concern when lost '
                    'within 3 s in the own half (only a spell PitchIQ saw, not one it only inferred). Direct play lost in the '
                    'opponents\u2019 half is neutral.',
    'attacking_support': 'Named carrier 30 m+ from the own goal: positive with {sup_options_good}+ open options 5-25 m away (a forward '
                         'one at the advanced band); a concern with none while pressed (above the development band: one or none '
                         'while pressed, or none at all).',
    'transitions': 'After a loss (not judged when the ball went 20 m+ away from goal): positive when pressing the ball 1 to 3 s after it or {tr_goal_side_good}+ goal-side 5 s later; a concern with '
                   '{tr_goal_side_bad} or fewer as the ball advances 15 m. After a gain: positive when the ball moves 10 m+ forward '
                   'in 5 s or two players run forward; a concern when lost again within 3 s in the own half.',
    'positional_coordination': 'Development band: positive with one to three team-mates within 8 m of the ball and space between '
                               'players; a concern with 5+ crowding it. Otherwise: the back line within {coord_spread_good} m '
                               'deep without the ball (a concern from {coord_spread_bad} m with the ball in front), and crowding.',
    'pressing_cover': 'Each moment a player pressed the carrier: positive with cover behind (goal-side, 4-15 m); a concern with '
                      'no cover within 55 m of the own goal, or two pressing one while an opponent stood free (not at the '
                      'development band). Not pressing is not judged.',
}
# Key-moment detectors whose episodes are examples for a category, and the drill skill kind (report._drill) per category.
EPISODE_KINDS = {
    'team_shape': ('free_between_lines',),
    'defensive_organisation': ('gap_attacker', 'stepped_out_open', 'stepped_out_covered', 'dropped_off', 'stepped_up_together',
                               'free_between_lines'),
    'team_balance': ('exposed_channel', 'covered_advance', 'rotated_to_cover'),
    'ball_control': ('carrier_isolated', 'offered_support'),
    'attacking_support': ('offered_support', 'carrier_isolated', 'run_in_behind', 'created_separation'),
    'transitions': ('recovery_run', 'slow_reorganisation'),
    'positional_coordination': ('stepped_up_together', 'stepped_out_open', 'dropped_off'),
    'pressing_cover': ('press_and_cover', 'press_no_cover', 'double_press_free'),
}
DRILL_KIND = {'team_shape': 'free_between_lines', 'defensive_organisation': 'gap_attacker', 'team_balance': 'exposed_channel',
              'ball_control': 'offered_support', 'attacking_support': 'offered_support', 'transitions': 'slow_reorganisation',
              'positional_coordination': 'stepped_up_together', 'pressing_cover': 'press_no_cover'}
# How much a category matters for a coaching band when choosing the overview's strengths and priorities (not the score).
RELEVANCE = {
    'development': {'team_shape': .8, 'defensive_organisation': .9, 'team_balance': 1.0, 'ball_control': .7,
                    'attacking_support': 1.0, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': 1.0},
    'intermediate': {'team_shape': .9, 'defensive_organisation': 1.0, 'team_balance': 1.0, 'ball_control': .8,
                     'attacking_support': .9, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': .9},
    'advanced': {'team_shape': 1.0, 'defensive_organisation': 1.0, 'team_balance': 1.0, 'ball_control': .8,
                 'attacking_support': .9, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': 1.0},
}
POINTERS = {
    'team_shape': {'development': 'Spread out when we have the ball, come closer together when we lose it.',
                   'intermediate': 'Without the ball, keep the back line and midfield close together; with it, use the width.',
                   'advanced': 'Compact block without the ball (short distances between units); width and depth with it.'},
    'defensive_organisation': {'development': 'When they have the ball, get between the ball and our goal.',
                               'intermediate': 'Get goal-side quickly and keep the middle closed when the ball comes near our goal.',
                               'advanced': 'Numbers behind the ball and the central lane closed before pressing outward.'},
    'team_balance': {'development': 'When we attack, someone stays back.',
                     'intermediate': 'Keep two players behind the ball while attacking, one of them central.',
                     'advanced': 'Rest defence: numbers and a central screen behind the ball before committing players forward.'},
    'ball_control': {'development': 'Keep the ball with a team-mate close by.',
                     'intermediate': 'Keep the ball longer before risking it in our own half.',
                     'advanced': 'Secure possession in the own half; take risks further up the pitch.'},
    'attacking_support': {'development': 'Give the player with the ball someone to pass to.',
                          'intermediate': 'Two open options around the ball carrier at all times.',
                          'advanced': 'Support at different distances, including one forward option.'},
    'transitions': {'development': 'Lose the ball: run back. Win the ball: go forward.',
                    'intermediate': 'First reaction to a loss: press the ball or get goal-side within 5 seconds.',
                    'advanced': 'Counter-press immediately or recover the inside line; after a regain, play forward first.'},
    'positional_coordination': {'development': 'Find your own space: not everyone goes to the ball.',
                                'intermediate': 'The back line moves together and stays level.',
                                'advanced': 'Units move together relative to the ball, with distances kept between them.'},
    'pressing_cover': {'development': 'When a team-mate goes to the ball, help behind them.',
                       'intermediate': 'Second defender: behind and inside the first, on the way to goal.',
                       'advanced': 'No press without a cover player on the line to goal.'},
}


def _band_index(band):
    return BAND_KEYS.index(band) if band in BAND_KEYS else 1


def _th(name, band):
    return T[name][_band_index(band)]


def label_of(score):
    for lo, word in LABELS:
        if score >= lo:
            return word
    return LABELS[-1][1]


def wilson(pos, n, z=WILSON_Z):
    if n <= 0:
        return None
    p = pos/n
    den = 1+z*z/n
    mid = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [round(100*max(0.0, mid-half), 1), round(100*min(1.0, mid+half), 1)]


# ---------------------------------------------------------------- scan (measurements only)
def _gap_dm(engine, team, pids, dep, s):
    """Median depth of the central midfielders (DM / CM) minus that of the defenders (role line D), or None."""
    dd, mm = [], []
    for k, p in enumerate(pids):
        r = engine.role(team, int(p), s)
        if not r or r.get('confidence') == 'low':
            continue
        if r['line'] == 'D':
            dd.append(float(dep[k]))
        elif r['role'] in ('DM', 'CM'):
            mm.append(float(dep[k]))
    if len(dd) >= 3 and len(mm) >= 2:
        return float(np.median(mm)-np.median(dd)), [float(x) for x in dd]
    return None, ([float(x) for x in dd] if len(dd) >= 3 else None)


def _scan_team(engine, team):
    d, ctx = engine.data, engine.ctx[team]
    code = 1 if team == 'A' else 2
    cols = {k: [] for k in ('shape', 'defence', 'balance', 'support', 'press', 'coord')}
    live = engine.live(team)
    grid = live[live % STEP == 0]
    for s in grid:
        s = int(s)
        t = round(float(d.t[s]), 2)
        phase = int(ctx.phase[s])
        settled = bool(ctx.settled[s])
        rows, pids = ctx.players(s)
        orows, opids = ctx.opponents(s)
        n = len(rows)
        if n < 4:
            continue
        dep, lat = ctx.depth(d.x[rows], s), ctx.lateral(d.y[rows], s)
        odep = ctx.depth(d.x[orows], s) if len(orows) else np.zeros(0)
        ball = cm.ball_at(d, s)
        bd = bl = None
        if ball:
            bd, bl = float(ctx.depth(ball[0], s)), float(ctx.lateral(ball[1], s))
        if n >= 8 and phase in (cx.OWN, cx.OPP):
            gap, line = _gap_dm(engine, team, pids, dep, s)
            cols['shape'].append([t, s, phase, round(float(dep.max()-dep.min()), 1), round(float(lat.max()-lat.min()), 1),
                                  None if gap is None else round(gap, 1), n])
            if phase == cx.OPP and line is not None and bd is not None:
                cols['coord'].append([t, s, 'line', round(max(line)-min(line), 1), round(bd-max(line), 1), n])
        if bd is not None and n >= 6:
            near = int(np.sum(np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1]) <= 8.0))
            if n >= 2:
                xy = np.stack([d.x[rows], d.y[rows]], 1)
                dist = np.hypot(xy[:, None, 0]-xy[None, :, 0], xy[:, None, 1]-xy[None, :, 1])
                np.fill_diagonal(dist, np.inf)
                nt = float(np.median(dist.min(axis=1)))
            else:
                nt = None
            cols['coord'].append([t, s, 'crowd', near, None if nt is None else round(nt, 1), n])
        if phase == cx.OPP and settled and bd is not None and n >= 6 and bd <= 70:
            if bd < NEAR_GOAL_M:
                box = int(np.sum((dep <= 18.5) & (np.abs(lat) <= 22.0)))
                cols['defence'].append([t, s, None, box, round(bd, 1), n])
            else:
                gs = dep < bd
                central = int(np.sum(gs & (np.abs(lat) <= 12.0))) if bd <= 40 else None
                cols['defence'].append([t, s, int(gs.sum()), central, round(bd, 1), n])
        if phase == cx.OWN and settled and bd is not None and n >= 8 and bd >= 40:
            rest = dep <= bd-REST_BEHIND_M
            cols['balance'].append([t, s, int(rest.sum()), int(np.sum(rest & (np.abs(lat) <= 15.0))),
                                    int(np.sum(odep < bd-REST_BEHIND_M)) if len(odep) else 0, round(bd, 1), n])
        if phase == cx.OWN and settled:
            c = int(d.possCarrier[s])
            if c >= 0 and d.team_of[c] == code:
                ci = cm.row_of(d, s, c)
                if ci >= 0:
                    cxp, cyp = float(d.x[ci]), float(d.y[ci])
                    b = d.ball[s]
                    ok = not (np.all(np.isfinite(b)) and d.ballState[s] == 1 and math.hypot(b[0]-cxp, b[1]-cyp) > pr.BALL_M)
                    cdep = float(ctx.depth(cxp, s))
                    if ok and cdep >= 30:
                        ox, oy = d.x[orows], d.y[orows]
                        opts = fwd = 0
                        for i, p in zip(rows, pids):
                            if int(p) == c:
                                continue
                            dist = math.hypot(float(d.x[i])-cxp, float(d.y[i])-cyp)
                            if 5.0 <= dist <= 25.0 and not geo.lane_blocked(ox, oy, cxp, cyp, float(d.x[i]), float(d.y[i]), width=2.5):
                                opts += 1
                                fwd += int(float(ctx.depth(float(d.x[i]), s)) > cdep+2)
                        pressed = bool(len(orows) and float(np.min(np.hypot(ox-cxp, oy-cyp))) <= 3.0)
                        cols['support'].append([t, s, opts, fwd, int(pressed), round(cdep, 1), n])
        if phase == cx.OPP and settled:
            got = pr._sample(engine, team, s)
            if got:
                rec = got[0][1]
                cols['press'].append([t, s, rec['kind'], round(rec['carrierDepth'], 1), n])
            else:
                kind = _pressing_neutral(engine, team, s)
                if kind:
                    cols['press'].append([t, s, kind[0], round(kind[1], 1), n])
    return cols


def _pressing_neutral(engine, team, s):
    """('pressure_other', carrier depth) when the team pressed the opponents' named carrier at s but the pressure detector
    named no kind (cover in the wider cone, or the carrier far from goal): eligible and neutral; else None."""
    d, ctx = engine.data, engine.ctx[team]
    c = int(d.possCarrier[s])
    if c < 0 or d.team_of[c] != (2 if team == 'A' else 1):
        return None
    ci = cm.row_of(d, s, c)
    if ci < 0:
        return None
    cxp, cyp = float(d.x[ci]), float(d.y[ci])
    b = d.ball[s]
    if np.all(np.isfinite(b)) and d.ballState[s] == 1 and math.hypot(b[0]-cxp, b[1]-cyp) > pr.BALL_M:
        return None
    idx, _ = ctx.players(s)
    if len(idx) < 4:
        return None
    dist = np.hypot(d.x[idx]-cxp, d.y[idx]-cyp)
    k = int(np.argmin(dist))
    vx, vy = np.nan_to_num(d.vx[idx[k]]), np.nan_to_num(d.vy[idx[k]])
    closing = (vx*(cxp-d.x[idx[k]])+vy*(cyp-d.y[idx[k]]))/max(float(dist[k]), 1e-6)
    if not (dist[k] <= pr.PRESS_M or (dist[k] <= pr.CLOSING_M and closing >= pr.CLOSING_V)):
        return None
    pts = geo.disc_points(cxp, cyp, pr.VIEW_RADIUS_M)
    if geo.visible_share(d.view[s], pts[0], pts[1], d.length, d.width) < pr.VIEW_SHARE:
        return None
    return 'pressure_other', float(ctx.depth(cxp, s))


def _spells(engine, team, rec2):
    """The team's possession spells (possession v2 runs joined over gaps of 3 s or less in which nobody is named) in
    play: [t0, t1, named seconds, start depth, best progression, end ('lost' / 'stop' / 'end'), loss depth]."""
    from . import goals as gl
    p = gl._possession(rec2)
    if p is None:
        return None
    cols, _ = p
    d, ctx = engine.data, engine.ctx[team]
    code, other = (0, 1) if team == 'A' else (1, 0)
    st, t0, t1 = cols['state'].astype(int), cols['t0'], cols['t1']
    design = cols['designation'].astype(int) if len(cols.get('designation', [])) == len(st) else np.zeros(len(st), int)
    out, i, n = [], 0, len(st)
    while i < n:
        if st[i] != code:
            i += 1
            continue
        a, named, j, gap, seen = float(t0[i]), 0.0, i, 0.0, 0.0
        last = i
        while j < n:
            c = st[j]
            if c == code:
                named += float(t1[j]-t0[j])
                if design[j] == 1:
                    seen += float(t1[j]-t0[j])
                last, gap = j, 0.0
            elif c in (2, 3, 4):
                gap += float(t1[j]-t0[j])
                if gap > 3.0:
                    break
            else:
                break
            j += 1
        b = float(t1[last])
        nxt = st[j] if j < n else None
        end = 'lost' if nxt == other else ('stop' if nxt is not None and nxt >= 5 else 'end')
        deps = []
        for s in range(d.sample_at(a), d.sample_at(b)+1, 2):
            ball = cm.ball_at(d, s)
            if ball and d.calibrated[s] and ctx.dir[s] != 0:
                deps.append(float(ctx.depth(ball[0], s)))
        if named >= 1.0:
            out.append([round(a, 2), round(b, 2), round(named, 1), round(deps[0], 1) if deps else None,
                        round(max(deps)-deps[0], 1) if len(deps) >= 2 else None, end, round(deps[-1], 1) if deps else None,
                        round(seen, 2)])
        i = j if j > i else i+1
    return out


def _transitions(engine, team, rec2):
    """[kind ('loss' / 'gain'), t, measurements] at possession v2's supported changes involving the team, in play."""
    d, ctx = engine.data, engine.ctx[team]
    out = []
    for c in (rec2 or {}).get('changes') or []:
        if not c.get('supported', True):
            continue
        if c.get('from') == team:
            kind, t = 'loss', c.get('lostAt')
        elif c.get('to') == team:
            kind, t = 'gain', c.get('wonAt')
        else:
            continue
        if not isinstance(t, (int, float)):
            continue
        s0, s5 = d.sample_at(float(t)), d.sample_at(float(t)+5.0)
        if s5 <= s0 or not (d.calibrated[s0] and d.calibrated[s5]) or ctx.dir[s0] == 0 or ctx.phase[s0] == cx.DEAD:
            continue
        b0, b5 = cm.ball_at(d, s0), cm.ball_at(d, s5)
        r0, _ = ctx.players(s0)
        r5, _ = ctx.players(s5)
        if not (b0 and b5) or len(r0) < 6 or len(r5) < 6:
            continue
        d0, d5 = float(ctx.depth(b0[0], s0)), float(ctx.depth(b5[0], s5))
        if kind == 'loss':
            g0 = int(np.sum(ctx.depth(d.x[r0], s0) < d0))
            g5 = int(np.sum(ctx.depth(d.x[r5], s5) < d5))
            press = False
            for s in range(d.sample_at(float(t)+PRESS_FROM_S), min(d.samples-1, d.sample_at(float(t)+3.0))+1):
                b = cm.ball_at(d, s)
                rr, _ = ctx.players(s)
                if b and len(rr) and float(np.min(np.hypot(d.x[rr]-b[0], d.y[rr]-b[1]))) <= 3.5:
                    press = True
                    break
            out.append(['loss', round(float(t), 2), {'g0': g0, 'g5': g5, 'advance': round(d0-d5, 1), 'press': press,
                                                     'n': int(min(len(r0), len(r5))), 'depth': round(d0, 1)}])
        else:
            kept = _kept(rec2, team, float(t), 3.0)
            if not kept:
                d5 = d0                                 # what the ball did after the team lost it again is not its progress
            movers = 0
            _, p0 = ctx.players(s0)
            pos0 = {int(p): float(ctx.depth(float(d.x[i]), s0)) for i, p in zip(r0, p0)}
            _, p5 = ctx.players(s5)
            for i, p in zip(r5, p5):
                if int(p) in pos0 and float(ctx.depth(float(d.x[i]), s5))-pos0[int(p)] >= 8.0:
                    movers += 1
            out.append(['gain', round(float(t), 2), {'progress': round(d5-d0, 1), 'kept': kept, 'movers': movers,
                                                     'n': int(min(len(r0), len(r5))), 'depth': round(d0, 1)}])
    return out


def _kept(rec2, team, t, seconds):
    """Did possession v2 keep naming the team (no run of the other team) for `seconds` after t?"""
    from . import goals as gl
    p = gl._possession(rec2)
    if p is None:
        return False
    cols, _ = p
    other = 1 if team == 'A' else 0
    sel = (cols['state'] == other) & (cols['t1'] > t+.2) & (cols['t0'] < t+seconds)
    return not bool(np.any(sel))


def scan(engine, rec2):
    """Every measurement the ratings use, both teams (no rating, no level): see the module doc."""
    data = engine.data
    out = {'version': SCAN_VERSION, 'teams': {}}
    for team in 'AB':
        ctx = engine.ctx[team]
        live = engine.live(team)
        cols = _scan_team(engine, team)
        cols['spells'] = _spells(engine, team, rec2)
        cols['transitions'] = _transitions(engine, team, rec2)
        step = float(np.median(np.diff(data.t))) if data.samples > 1 else .2
        cols['liveSeconds'] = round(len(live)*step, 1)
        named = (ctx.phase == cx.OWN) | (ctx.phase == cx.OPP)
        own = float(np.sum(ctx.phase == cx.OWN))
        cols['possession'] = {'share': round(own/max(1.0, float(named.sum())), 3) if named.sum() else None,
                              'namedOfLive': round(float(named.sum())/max(1, int(np.sum(ctx.phase != cx.DEAD))), 3)}
        out['teams'][team] = cols
    return out


# ---------------------------------------------------------------- rating
def _status_samples(cat, cols, band):
    """[(t, s, status +1 / -1 / 0, weight, note)] of a sample-based category's eligible samples for the band."""
    th = {k: _th(k, band) for k in T}
    out = []
    if cat == 'team_shape':
        for t, s, phase, length, width, gap, n in cols['shape']:
            rel = min(1.0, n/10)
            if phase == cx.OPP:
                if length >= th['shape_len_bad'] or (gap is not None and gap >= th['shape_gap_bad']):
                    st = -1
                elif length <= th['shape_len_good'] and (gap is None or gap <= th['shape_gap_good']):
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('opp', length, width, gap)))
            else:
                if width <= th['shape_wid_bad'] or length >= th['shape_len_own_bad']:
                    st = -1
                elif width >= th['shape_wid_good']:
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('own', length, width, gap)))
    elif cat == 'defensive_organisation':
        for t, s, g, central, bd, n in cols['defence']:
            rel = min(1.0, n/10)*(1.5 if bd <= 35 else 1.0 if bd <= 52.5 else .6)
            if g is None:                     # the ball near the goal: players in the penalty area (central = that count)
                st = -1 if central <= th['def_box_bad'] else (1 if central >= th['def_box_good'] else 0)
            elif (g <= th['def_goal_side_bad'] and bd <= 52.5) or (central is not None and bd <= 35 and central == 0):
                st = -1
            elif g >= th['def_goal_side_good'] and (central is None or central >= th['def_central_good']):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (g, central, bd)))
    elif cat == 'team_balance':
        for t, s, rest, central, opp_high, bd, n in cols['balance']:
            rel = min(1.0, n/10)*(1.3 if bd >= 70 else 1.0)
            if rest < th['bal_rest_min'] and opp_high >= rest+1:
                st = -1
            elif rest >= th['bal_rest_good'] and (band == 'development' or central >= 1):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (rest, central, opp_high, bd)))
    elif cat == 'attacking_support':
        for t, s, opts, fwd, pressed, cdep, n in cols['support']:
            rel = min(1.0, n/10)*(1.3 if cdep >= 70 else 1.0)
            if (opts == 0 and pressed) or (band != 'development' and opts <= 1 and (pressed or opts == 0)):
                st = -1
            elif opts >= th['sup_options_good'] and (band != 'advanced' or fwd >= 1):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (opts, fwd, pressed, cdep)))
    elif cat == 'pressing_cover':
        for t, s, kind, cdep, n in cols['press']:
            rel = min(1.0, n/10)*(1.3 if cdep <= 35 else 1.0)
            if kind == 'press_and_cover':
                st = 1
            elif kind == 'press_no_cover' or (kind == 'double_press_free' and band != 'development'):
                st = -1
            else:
                st = 0
            out.append((t, s, st, rel, (kind, cdep)))
    elif cat == 'positional_coordination':
        for t, s, kind, a, b, n in cols['coord']:
            rel = min(1.0, n/10)
            if kind == 'crowd':
                near, nt = a, b
                if near >= 5:
                    st = -1
                elif band == 'development' and 1 <= near <= 3 and nt is not None and nt >= 6:
                    st = 1
                else:
                    st = 0
                if band != 'development' and st == 0:
                    continue                          # above the development band crowding only counts against
                out.append((t, s, st, rel, ('crowd', near, nt)))
            elif band != 'development':
                spread, ahead = a, b
                if spread >= th['coord_spread_bad'] and ahead >= 5:
                    st = -1
                elif spread <= th['coord_spread_good']:
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('line', spread, ahead)))
    return out


def _status_events(cat, cols, band):
    """[(t, None, status, weight, note)] of an event category's events for the band."""
    th = {k: _th(k, band) for k in T}
    out = []
    if cat == 'ball_control':
        for t0, t1, named, d0, prog, end, d_end, *rest in cols.get('spells') or []:
            dur = t1-t0
            seen = rest[0] if rest else named
            rel = 1.0 if named >= .7*dur else .7
            if end == 'lost' and dur <= 3.0 and d_end is not None and d_end <= 52.5 and seen >= OBSERVED_MIN_S:
                st = -1
            elif dur >= th['bc_retain_s'] or (prog is not None and prog >= 15):
                st = 1
            else:
                st = 0
            out.append((t0, None, st, rel, (round(dur, 1), prog, end, d_end)))
    elif cat == 'transitions':
        for kind, t, m in cols.get('transitions') or []:
            rel = min(1.0, m['n']/10)
            if kind == 'loss':
                if m['advance'] <= -20 and not m['press']:
                    continue                           # the ball went 20 m+ away from goal: nothing to recover from
                if m['press'] or m['g5'] >= th['tr_goal_side_good']:
                    st = 1
                elif m['g5'] <= th['tr_goal_side_bad'] and m['advance'] >= 15:
                    st = -1
                else:
                    st = 0
            else:
                if not m['kept'] and m['depth'] <= 52.5:
                    st = -1
                elif (m['progress'] >= 10 and m['kept']) or m['movers'] >= 2:
                    st = 1
                else:
                    st = 0
            out.append((t, None, st, rel, (kind, m)))
    return out


def situations(samples, event=False):
    """Samples grouped into situations (consecutive within JOIN_S, at most SITUATION_MAX_S): [(t0, t1, key sample index
    into samples, status, weight, n samples)]; an event is its own situation."""
    out = []
    if event:
        for k, (t, s, st, w, note) in enumerate(samples):
            out.append((t, t, k, st, w, 1))
        return out
    cur = []

    def close(group):
        pos = sum(1 for k in group if samples[k][2] > 0)
        con = sum(1 for k in group if samples[k][2] < 0)
        st = 1 if pos > con else (-1 if con > pos else 0)
        decided = [k for k in group if samples[k][2] == st] or group
        key = decided[len(decided)//2]
        out.append((samples[group[0]][0], samples[group[-1]][0], key, st, float(np.mean([samples[k][3] for k in group])), len(group)))
    for k, smp in enumerate(samples):
        if cur and (smp[0]-samples[cur[-1]][0] > JOIN_S or smp[0]-samples[cur[0]][0] >= SITUATION_MAX_S):
            close(cur)
            cur = []
        cur.append(k)
    if cur:
        close(cur)
    return out


def _example_text(cat, note, positive):
    """What was measured at an example, in words."""
    if cat == 'team_shape':
        phase, length, width, gap = note
        if phase == 'opp':
            g = f", back line to midfield {gap:.0f} m" if gap is not None else ''
            return (f"{'Compact' if positive else 'Stretched'} without the ball: {length:.0f} m from back to front{g}.")
        return f"{'Spread' if positive else 'Narrow or stretched'} with the ball: {width:.0f} m wide, {length:.0f} m long."
    if cat == 'defensive_organisation':
        g, central, bd = note
        if g is None:
            return f"{central} outfield player{'s' if central != 1 else ''} in the penalty area with the ball {bd:.0f} m from goal."
        c = f", {central} of them central" if central is not None else ''
        return f"{g} outfield player{'s' if g != 1 else ''} goal-side{c} with the ball {bd:.0f} m from goal."
    if cat == 'team_balance':
        rest, central, opp_high, bd = note
        return (f"{rest} player{'s' if rest != 1 else ''} behind the ball ({central} central) against {opp_high} "
                f"opponent{'s' if opp_high != 1 else ''} left forward, ball {bd:.0f} m out.")
    if cat == 'attacking_support':
        opts, fwd, pressed, cdep = note
        return f"{opts} open option{'s' if opts != 1 else ''} for the carrier ({fwd} forward){', under pressure' if pressed else ''}."
    if cat == 'pressing_cover':
        kind, cdep = note
        return {'press_and_cover': 'Pressure on the carrier with a covering player behind.',
                'press_no_cover': 'Pressure on the carrier with nobody covering behind.',
                'double_press_free': 'Two players pressed the carrier while an opponent stood free nearby.'}.get(kind, 'Pressure on the carrier.')
    if cat == 'positional_coordination':
        if note[0] == 'crowd':
            return f"{note[1]} team-mate{'s' if note[1] != 1 else ''} within 8 m of the ball."
        return f"Back line {note[1]:.0f} m deep from its deepest to its highest defender."
    if cat == 'ball_control':
        dur, prog, end, d_end = note[:4]
        p = f", {prog:.0f} m forward" if prog is not None and prog >= 5 else ''
        e = {'lost': ', then lost', 'stop': ', until the ball went out of play', 'end': ''}[end]
        where = f" {d_end:.0f} m from the own goal" if end == 'lost' and d_end is not None else ''
        return f"Possession kept {dur:.0f} s{p}{e}{where}."
    if cat == 'transitions':
        kind, m = note
        if kind == 'loss':
            if m['press']:
                return f"After losing the ball: pressure on it within 3 s ({m['g5']} goal-side 5 s later)."
            move = (f"as the ball moved {m['advance']:.0f} m towards goal" if m['advance'] >= 1 else
                    f"as the ball went {-m['advance']:.0f} m away from goal" if m['advance'] <= -1 else 'with the ball where it was')
            return f"After losing the ball: {m['g5']} goal-side 5 s later {move}."
        if not m['kept']:
            return f"After winning the ball: lost again within 3 s, {m['depth']:.0f} m from the own goal."
        return (f"After winning the ball: {m['progress']:.0f} m forward in 5 s, {m['movers']} player{'s' if m['movers'] != 1 else ''} "
                f"running forward.")
    return ''


def _examples(cat, samples, sits, polarity):
    """The clearest situations of one polarity, EXAMPLE_SPACING_S apart: [(t, key sample, note)]."""
    picked = []
    for t0, t1, k, st, w, n in sorted((x for x in sits if x[3] == polarity), key=lambda x: -(x[4]*min(3, x[5]))):
        t = samples[k][0]
        if all(abs(t-p[0]) >= EXAMPLE_SPACING_S for p in picked):
            picked.append((t, samples[k][1], samples[k][4]))
        if len(picked) >= MAX_EXAMPLES:
            break
    return sorted(picked)


def _metrics(cat, cols, samples, band):
    """The category's supporting statistics (what is available; nothing invented)."""
    out = []
    pos = [x for x in samples if x[2] > 0]
    con = [x for x in samples if x[2] < 0]

    def med(vals, label, unit):
        vals = [v for v in vals if v is not None]
        if len(vals) >= 10:
            out.append({'label': label, 'value': round(float(np.median(vals)), 1), 'unit': unit, 'samples': len(vals)})
    if cat == 'team_shape':
        med([x[4][1] for x in samples if x[4][0] == 'opp'], 'Length without the ball (median)', 'm')
        med([x[4][3] for x in samples if x[4][0] == 'opp'], 'Back line to midfield without the ball (median)', 'm')
        med([x[4][2] for x in samples if x[4][0] == 'own'], 'Width with the ball (median)', 'm')
    elif cat == 'defensive_organisation':
        med([x[4][0] for x in samples if x[4][0] is not None], 'Outfield players goal-side (median)', '')
        near = [x for x in samples if x[4][2] <= 35]
        if near:
            out.append({'label': 'Time judged with the ball within 35 m of goal', 'value': len(near), 'unit': 's'})
    elif cat == 'team_balance':
        med([x[4][0] for x in samples], 'Players 5 m+ behind the ball while attacking (median)', '')
    elif cat == 'attacking_support':
        med([x[4][0] for x in samples], 'Open options around the carrier (median)', '')
        if samples:
            out.append({'label': 'Carrier moments with a forward option', 'value': round(100*sum(1 for x in samples if x[4][1] >= 1)/len(samples)),
                        'unit': '%', 'samples': len(samples)})
    elif cat == 'pressing_cover':
        if samples:
            out.append({'label': 'Pressing moments with cover', 'value': round(100*len(pos)/len(samples)), 'unit': '%', 'samples': len(samples)})
    elif cat == 'positional_coordination':
        med([x[4][1] for x in samples if x[4][0] == 'line'], 'Back line depth spread without the ball (median)', 'm')
        med([x[4][1] for x in samples if x[4][0] == 'crowd'], 'Team-mates within 8 m of the ball (median)', '')
        med([x[4][2] for x in samples if x[4][0] == 'crowd'], 'Distance to the nearest team-mate (median)', 'm')
    elif cat == 'ball_control':
        spells = cols.get('spells') or []
        if cols.get('possession', {}).get('share') is not None:
            out.append({'label': 'Possession share (where PitchIQ named a team; a fact, not a score)',
                        'value': round(100*cols['possession']['share']), 'unit': '%'})
        if spells:
            out.append({'label': 'Possession spells', 'value': len(spells), 'unit': ''})
            out.append({'label': 'Median spell length', 'value': round(float(np.median([b-a for a, b, *_ in spells])), 1), 'unit': 's'})
            out.append({'label': 'Spells lost within 3 s in the own half', 'value': len(con), 'unit': ''})
    elif cat == 'transitions':
        losses = [x for x in samples if x[4][0] == 'loss']
        gains = [x for x in samples if x[4][0] == 'gain']
        out.append({'label': 'Losses of the ball judged', 'value': len(losses), 'unit': ''})
        out.append({'label': 'Gains of the ball judged', 'value': len(gains), 'unit': ''})
    return out


def _confidence(decided, interval, eligible_s):
    if decided < MIN_DECIDED or eligible_s < MIN_ELIGIBLE_S:
        return 'not_enough_data'
    if decided < CONFIDENT_DECIDED or (interval and interval[1]-interval[0] > WIDE_INTERVAL):
        return 'low_confidence'
    return 'scored'


def rate(cat, cols, band, live_s):
    """One category's assessment for a band: score (or None), status, counts, interval, situations and samples."""
    event = cat in ('ball_control', 'transitions')
    samples = _status_events(cat, cols, band) if event else _status_samples(cat, cols, band)
    sits = situations(samples, event=event)
    pos = [x for x in sits if x[3] > 0]
    con = [x for x in sits if x[3] < 0]
    neu = [x for x in sits if x[3] == 0]
    wp, wc = sum(x[4] for x in pos), sum(x[4] for x in con)
    decided = len(pos)+len(con)
    eligible_s = float(len(samples)) if not event else float(sum(1 for _ in samples))*5.0
    interval = wilson(len(pos), decided)
    status = _confidence(decided, interval, eligible_s)
    score = round(100*wp/(wp+wc)) if status != 'not_enough_data' and wp+wc > 0 else None
    if score is None:
        status = 'not_enough_data'
    return {'score': score, 'status': status, 'samples': samples, 'situations': sits,
            'counts': {'eligible': len(sits), 'positive': len(pos), 'concern': len(con), 'neutral': len(neu), 'decided': decided,
                       'samples': len(samples)},
            'interval': interval, 'eligibleSeconds': eligible_s,
            'coverage': round(eligible_s/max(1.0, live_s), 3) if not event else None}


# ---------------------------------------------------------------- the section
def _evidence(engine, team, cat, t, s, caption, rid):
    """A diagram (and video overlay where the frame's calibration holds) of an example: the people the rule counted."""
    d, ctx = engine.data, engine.ctx[team]
    if s is None:
        s = d.sample_at(t)
    s = int(s)
    spec = {'focus': [], 'support': [], 'opponents': [], 'relations': [], 'arrows': [], 'ballPath': None}
    ball = cm.ball_at(d, s)
    rows, pids = ctx.players(s)
    orows, opids = ctx.opponents(s)
    if ball and len(rows):
        dist = np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1])
        order = [int(pids[k]) for k in np.argsort(dist)]
        if cat in ('pressing_cover', 'attacking_support', 'positional_coordination'):
            spec['focus'] = [(order[0], 'strength')]
            spec['support'] = order[1:3]
        elif cat in ('team_balance', 'defensive_organisation', 'team_shape'):
            bd = float(ctx.depth(ball[0], s))
            dep = ctx.depth(d.x[rows], s)
            behind = [int(pids[k]) for k in np.argsort(dep) if dep[k] < bd][:3]
            spec['support'] = behind
        if len(orows):
            od = np.hypot(d.x[orows]-ball[0], d.y[orows]-ball[1])
            spec['opponents'] = [int(opids[int(np.argmin(od))])]
    return ov.record(d, team, s, spec, caption, rid, (t-4.0, t+3.0, t))


def _episodes_for(cat, eps, team):
    kinds = EPISODE_KINDS.get(cat, ())
    return [e for e in eps if e.get('team') == team and e.get('kind') in kinds and e.get('reliability') in ('high', 'medium')]


def _goal_refs(cat, goals_section, team):
    out = []
    for group, side in (('scored', 'positives'), ('conceded', 'improvements')):
        for g in (goals_section or {}).get(group) or []:
            for item in (g.get('breakdown') or {}).get(side) or []:
                if item.get('category') == cat:
                    out.append({'goal': g.get('id'), 't': g.get('t'), 'group': group, 'text': item.get('text'), 'at': item.get('t')})
    return out


def _summary_line(title, res, band):
    if res['status'] == 'not_enough_data':
        return f"Not enough reliable situations to rate this ({res['counts']['decided']} decided)."
    c = res['counts']
    share = round(100*c['positive']/max(1, c['decided']))
    word = label_of(res['score']).lower()
    return f"{word.capitalize()}: {c['positive']} of {c['decided']} judged situations went well ({share}%)."


def analyse(engine, scan_out, team, prof, eps=(), goals_section=None, names=None, clock=None, drill=None):
    """The full match analysis section of one team for a coaching profile (see the module doc)."""
    band = prof.get('band') or 'intermediate'
    cols = scan_out['teams'][team]
    live_s = float(cols.get('liveSeconds') or 0.0)
    cats = []
    for cat, title in CATEGORIES:
        res = rate(cat, cols, band, live_s)
        rule = RULES[cat].format(**{k: _th(k, band) for k in T})
        pos_ex = _examples(cat, res['samples'], res['situations'], 1)
        con_ex = _examples(cat, res['samples'], res['situations'], -1)
        examples = []
        for polarity, items in ((1, pos_ex), (-1, con_ex)):
            for t, s, note in items:
                text = _example_text(cat, note, polarity > 0)
                ev = _evidence(engine, team, cat, t, s, text if len(text) <= 90 else title, f"ev-fm-{cat}-{t:.1f}")
                examples.append({'t': round(float(t), 2), 'kind': 'positive' if polarity > 0 else 'concern', 'text': text,
                                 'clock': clock(t) if clock else None, 'evidence': ev})
        epis = _episodes_for(cat, eps, team)
        moments = [{'id': e.get('id'), 'kind': e.get('kind'), 'category': e.get('category'), 't': round(float(e['tKey']), 2)}
                   for e in sorted(epis, key=lambda e: -float(e.get('score') or 0))[:4]]
        goals = _goal_refs(cat, goals_section, team)
        c = res['counts']
        positives, concerns = [], []
        if c['positive']:
            positives.append(f"{c['positive']} situation{'s' if c['positive'] != 1 else ''} met the rule: "
                             + (pos_ex and _example_text(cat, pos_ex[0][2], True) or ''))
        if c['concern']:
            concerns.append(f"{c['concern']} situation{'s' if c['concern'] != 1 else ''} fell short: "
                            + (con_ex and _example_text(cat, con_ex[0][2], False) or ''))
        for g in goals:
            when = clock(math.floor(float(g['t'])+.5)) if clock else g['t']     # rounded, as the goal cards show it
            line = f"{'Scored' if g['group'] == 'scored' else 'Conceded'} goal at {when}: {g['text']}"
            (positives if g['group'] == 'scored' else concerns).append(line)
        if res['status'] == 'not_enough_data':
            why = (f"Only {c['decided']} situation{'s' if c['decided'] != 1 else ''} could be judged with enough of the team in "
                   f"view (at least {MIN_DECIDED} are needed): no rating is given.")
        else:
            iv = res['interval']
            why = (f"{c['positive']} positive and {c['concern']} concern situations ({c['neutral']} neutral) out of {c['eligible']} "
                   f"eligible; weighted for how much of the team was in view and how close to goal, {res['score']}% of the decided "
                   f"ones met the rule (80% range {iv[0]:.0f}-{iv[1]:.0f}%). Rule: {rule}")
        d_rec, d_note = drill(DRILL_KIND.get(cat)) if drill else (None, None)
        cats.append({'id': cat, 'title': title, 'measures': MEASURES[cat][band], 'score': res['score'], 'status': res['status'],
                     'label': label_of(res['score']) if res['score'] is not None else 'Not enough data',
                     'summary': _summary_line(title, res, band), 'why': why, 'positives': positives, 'concerns': concerns,
                     'metrics': _metrics(cat, cols, res['samples'], band), 'examples': examples, 'moments': moments, 'goals': goals,
                     'pointers': [POINTERS[cat][band]] if res['score'] is not None and (res['score'] < 75 or c['concern'] >= 3) else [],
                     'drill': d_rec if (res['score'] is not None and res['score'] < 75) else None, 'drillNote': d_note,
                     'confidence': {'level': {'scored': 'normal', 'low_confidence': 'low', 'not_enough_data': 'none'}[res['status']],
                                    'eligible': c['eligible'], 'decided': c['decided'], 'positive': c['positive'], 'concern': c['concern'],
                                    'neutral': c['neutral'], 'samples': c['samples'], 'seconds': res['eligibleSeconds'],
                                    'coverage': res['coverage'], 'interval': res['interval']},
                     'rubric': {'version': RUBRIC_VERSION, 'band': band, 'rule': rule}})
    overview = _overview(cats, band, names.team_word(team) if names else f'Team {team}', live_s, cols)
    return {'kind': 'full-match-analysis', 'version': 1, 'rubricVersion': RUBRIC_VERSION, 'scanVersion': scan_out.get('version'),
            'team': team, 'band': band, 'level': prof.get('level'), 'liveSeconds': live_s, 'overview': overview, 'categories': cats,
            'possession': cols.get('possession'),
            'bands': [{'from': lo, 'label': word} for lo, word in LABELS],
            'note': ('Ratings are the share of judged situations that met PitchIQ\u2019s rule for this level, weighted for how much was '
                     'in view: proposals, not validated standards, and never a comparison with professional numbers. Goals are '
                     'shown as examples and do not change a rating. Possession share is a fact, not a score.')}


def _overview(cats, band, team_word, live_s, cols):
    rated = [c for c in cats if c['score'] is not None]
    rel = RELEVANCE[band]

    def evidence(c):
        sure = .7 if c['status'] == 'low_confidence' else 1.0
        return sure*min(1.0, c['confidence']['decided']/40)*(1.15 if c['moments'] or c['goals'] else 1.0)
    strengths = sorted((c for c in rated if c['score'] >= 60), key=lambda c: -(rel[c['id']]*evidence(c)*(c['score']-50)/50))
    priorities = sorted((c for c in rated if c['score'] < 75),
                        key=lambda c: -(rel[c['id']]*evidence(c)*((75-c['score'])/75+min(.3, c['confidence']['concern']/100))))
    strengths = [c for c in strengths if c not in priorities[:3] or c['score'] >= 75]
    lines = []
    minutes = live_s/60
    lines.append(f"{team_word}: about {minutes:.0f} minutes of live play reviewed; {len(rated)} of {len(cats)} categories had enough "
                 f"reliable situations to rate.")
    if strengths:
        lines.append('Strongest: ' + ', '.join(f"{c['title'].lower()} ({c['score']})" for c in strengths[:2]) + '.')
    if priorities:
        lines.append('Most to work on: ' + ', '.join(f"{c['title'].lower()} ({c['score']})" for c in priorities[:2]) + '.')
    missing = [c['title'].lower() for c in cats if c['score'] is None]
    if missing:
        lines.append('Not rated (too little reliable data): ' + ', '.join(missing) + '.')

    def item(c, side):
        ex = next((x for x in c['examples'] if x['kind'] == ('positive' if side == 'strength' else 'concern')), None)
        return {'category': c['id'], 'title': c['title'], 'score': c['score'], 'label': c['label'],
                'text': (c['positives'][0] if side == 'strength' and c['positives'] else c['concerns'][0] if c['concerns'] else c['summary']),
                'pointer': c['pointers'][0] if side == 'priority' and c['pointers'] else None,
                't': ex['t'] if ex else None, 'confidence': c['confidence']['level']}
    return {'text': ' '.join(lines), 'strengths': [item(c, 'strength') for c in strengths[:3]],
            'priorities': [item(c, 'priority') for c in priorities[:3]]}
