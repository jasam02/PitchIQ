"""Coaching Intelligence V5: the coaching-value gate and how the report's featured moments are chosen.

THE GATE. A moment is featured under 'What the team did well' or 'What needs improvement' only when it passes every
check; otherwise it stays available as supporting data ('more moments'), never padded into the main lists:
    action        there is an identifiable action with a start and an end (a run, a press, a ball won, a recovery, a
                  support movement, a first decision after a regain) - a static picture of positions is not one
    context       what is needed to understand it was known: the ball (seen, or the carrier seen) and the area in view
    in play       play was on through it: the median speed of the placed players of IN_PLAY_MS or more (a dead ball the
                  match state called play: amateur B 35:51 'gave it straight back', 0.87 m/s; audit CVA-14)
    consequence   the action changed something (an option created, the ball won, the attack forced back or slowed, the
                  space exposed and used, the ball moved forward, the ball lost again) - CONSEQUENCE_MIN or stronger
    explainable   the report has words for why it mattered (coach_words.KINDS)
    lesson        there is a concrete coaching point for it (coach_words.POINTERS)
    demonstrable  it was seen well enough to show (evidence 'high' or 'medium', reading 'clear' or 'plausible') and
                  the focus player is big enough on the video to see (MIN_BOX_PX tall at the key frame)
    distinct      it is not the same situation as a better moment already chosen (see 'situations' below)
The V2 geometric detectors' episodes (positions at a moment: a defender behind another, a back line level) do not have
an action and fail the gate, except the RISKS whose space the opponents then really used (an opponent free between the
lines who received the ball there ...): the consequence makes them a coaching point. The V2 kinds that V5 reads better
from the ball (pressure, support, runs, recovery) are SUPERSEDED: they are never featured.

THE SCORE (ordinal, for ranking only; a heuristic built from the parts below, not a validated measure of coaching value):
    detector strength (what the action did) x consequence strength x how well it was seen (evidence) x how sure the
    reading is (interpretation) x how visible the focus player is on the video x the level's emphasis (BAND_WEIGHTS)
SITUATIONS. Two moments of one team are one situation when both are positive or both improvements and their key times
are within SAME_S with a person in common, or within SEQUENCE_S and of one kind (one sequence: PSG v Bayern 106:25 and
106:34, one Bayern build-up, 'free between the lines' featured twice); the better stays, the other is listed as
'related'. A positive and an improvement close together are different decisions and both stay.
DIVERSITY. The lists are filled best first, each further moment of an already chosen kind weighted by KIND_DECAY and of
an already covered dimension by DIMENSION_DECAY, at most MAX_PER_KIND of one kind; a moment under MIN_SCORE is never
featured. Fewer moments are shown when fewer pass.
"""
from collections import Counter, defaultdict

import numpy as np

V5_KINDS = {'run_found', 'run_unrewarded', 'run_not_found', 'support_found', 'support_unused', 'press_won',
            'press_forced_back', 'press_delayed', 'press_exposed', 'press_overcommit', 'interception', 'tackle_won',
            'recovery_sprint', 'slow_recovery', 'quick_attack', 'lost_again'}
SUPERSEDED = {'press_and_cover', 'press_no_cover', 'double_press_free', 'offered_support', 'carrier_isolated',
              'run_in_behind', 'created_separation', 'recovery_run', 'slow_reorganisation'}
RISKS = {'free_between_lines': 'opponentReceived', 'gap_attacker': 'opponentReceived', 'dropped_off': 'opponentReceived',
         'stepped_out_open': 'opponentReceived', 'exposed_channel': 'opponentReachedSpace'}
RISK_DIMENSION = {'free_between_lines': 'positional_coordination', 'gap_attacker': 'positional_coordination',
                  'dropped_off': 'positional_coordination', 'stepped_out_open': 'defensive_action',
                  'exposed_channel': 'positional_coordination'}
RISK_TAXONOMY = {'free_between_lines': 'Defensive unit disconnected', 'gap_attacker': 'Untracked dangerous run',
                 'dropped_off': 'Poor defensive spacing in a relevant situation', 'stepped_out_open': 'Missing cover',
                 'exposed_channel': 'Failure to protect a high-risk area'}
CONSEQUENCE_MIN = .5
MIN_BOX_PX = 24.0
IN_PLAY_MS = 1.0          # m/s: the median, over a moment's window, of the placed players' median speed per sample
IN_PLAY_MIN_PEOPLE = 6    # ... counted on the samples with this many people placed
SAME_S = 5.0
SEQUENCE_S = 20.0
KIND_DECAY, DIMENSION_DECAY = .6, .85
MAX_PER_KIND = 2
MIN_SCORE = .25
MAX_STRENGTHS = MAX_IMPROVEMENTS = 6
CONF = {'high': 1.0, 'medium': .8, 'low': .45}
READING = {'clear': 1.0, 'plausible': .85, 'uncertain': .5}
# what each level emphasises (PART 17 of the V5 spec): the same facts, a different weight in the choice
BAND_WEIGHTS = {
    'development': {'support_found': 1.2, 'support_unused': 1.0, 'run_unrewarded': 1.05, 'run_found': 1.05,
                    'run_not_found': .85, 'press_won': 1.1, 'press_forced_back': 1.0, 'press_delayed': 1.0,
                    'press_exposed': 1.1, 'press_overcommit': .9, 'interception': 1.0, 'tackle_won': 1.0,
                    'recovery_sprint': 1.2, 'slow_recovery': 1.1, 'quick_attack': .9, 'lost_again': .95},
    'intermediate': {'support_found': 1.0, 'support_unused': 1.0, 'run_unrewarded': 1.1, 'run_found': 1.1,
                     'run_not_found': 1.05, 'press_won': 1.05, 'press_forced_back': 1.0, 'press_delayed': 1.0,
                     'press_exposed': 1.05, 'press_overcommit': 1.0, 'interception': 1.0, 'tackle_won': .95,
                     'recovery_sprint': 1.05, 'slow_recovery': 1.05, 'quick_attack': 1.1, 'lost_again': 1.0},
    'advanced': {'support_found': .9, 'support_unused': 1.0, 'run_unrewarded': 1.15, 'run_found': 1.15,
                 'run_not_found': 1.15, 'press_won': 1.1, 'press_forced_back': 1.05, 'press_delayed': .95,
                 'press_exposed': 1.1, 'press_overcommit': 1.05, 'interception': 1.0, 'tackle_won': .9,
                 'recovery_sprint': 1.0, 'slow_recovery': 1.1, 'quick_attack': 1.15, 'lost_again': 1.0},
}


def video_size(data, ep):
    """The focus player's height on the video at the key frame (pixels), or None."""
    focus = (ep.get('players') or {}).get('focus') or []
    if not focus:
        return None
    pid = focus[0]
    pid = data.index_of.get(pid, -1) if isinstance(pid, str) else int(pid)
    s = int(ep['sKey'])
    r = data.rows(s)
    hit = np.flatnonzero(data.pid[r] == pid)
    if not len(hit):
        return None
    box = data.box[r.start+int(hit[0])]
    if not np.all(np.isfinite(box)):
        return None
    H = float((data.meta.get('videoSize') or [1920, 1080])[1])
    return float(box[3])*H


def play_speed(data, ep):
    """The median, over the episode's window (t0..t1), of the placed people's median speed per sample (m/s), or None
    when it cannot be measured (no velocities, too few people placed)."""
    vx, vy, team_of = getattr(data, 'vx', None), getattr(data, 'vy', None), getattr(data, 'team_of', None)
    if vx is None or vy is None or team_of is None or not hasattr(data, 'sample_at'):
        return None
    try:
        a, b = data.sample_at(float(ep['t0'])), data.sample_at(float(ep['t1']))
    except (KeyError, TypeError, ValueError):
        return None
    per = []
    for s in range(a, b+1):
        r = data.rows(s)
        v = np.hypot(vx[r], vy[r])
        keep = np.isfinite(v) & (team_of[data.pid[r]] > 0)
        if int(keep.sum()) >= IN_PLAY_MIN_PEOPLE:
            per.append(float(np.median(v[keep])))
    return float(np.median(per)) if per else None


def assess(ep, data, band, explainable, lesson):
    """The gate's checks and the score of one episode (see the module doc): {'gate', 'checks', 'failed', 'score',
    'videoPx'}. explainable / lesson: kind -> bool (the words and pointers the report has)."""
    kind = ep['kind']
    checks = {}
    px = video_size(data, ep)
    seen = ep.get('reliability') in ('high', 'medium') and ep.get('interpretation') in ('clear', 'plausible')
    if ep.get('v5'):
        cons = ep.get('consequence') or {}
        ctx = ep.get('context') or {}
        checks['action'] = bool(ep.get('action'))
        checks['context'] = ctx.get('ball') in ('observed', 'inferred') and float(ctx.get('view') or 0) >= .75
        checks['consequence'] = float(cons.get('strength') or 0) >= CONSEQUENCE_MIN
        speed = play_speed(data, ep)
        checks['inPlay'] = speed is None or speed >= IN_PLAY_MS
        strength = float(ep.get('score') or 0)*float(cons.get('strength') or 0)
    elif kind in RISKS:
        used = (ep.get('outcome') or {}).get(RISKS[kind]) is True
        checks['action'] = used               # the opponents' action: they used the space
        checks['context'] = seen
        checks['consequence'] = used
        strength = float(ep.get('score') or 0)*.9
    else:
        checks['action'] = False
        checks['context'] = seen
        checks['consequence'] = False
        strength = 0.0
    checks['explainable'] = bool(explainable(kind))
    checks['lesson'] = bool(lesson(kind))
    checks['demonstrable'] = seen and (px is None or px >= MIN_BOX_PX)
    if kind in SUPERSEDED:
        checks['action'] = False
    video = 1.0 if px is None or px >= 70 else .9 if px >= 45 else .75 if px >= 30 else .55
    weight = BAND_WEIGHTS.get(band, BAND_WEIGHTS['intermediate']).get(kind, 1.0)
    score = strength*CONF.get(ep.get('reliability'), .45)*READING.get(ep.get('interpretation'), .5)*video*weight
    failed = [k for k, v in checks.items() if not v]
    return {'gate': not failed, 'checks': checks, 'failed': failed, 'score': round(float(score), 4),
            'videoPx': round(px, 1) if px is not None else None}


def dimension_of(ep):
    if ep.get('v5'):
        return ep.get('dimension') or 'other'
    return RISK_DIMENSION.get(ep['kind'], 'positional_coordination')


def taxonomy_of(ep):
    if ep.get('v5'):
        return ep.get('taxonomy')
    return RISK_TAXONOMY.get(ep['kind'])


def _people(ep):
    return {p for g in ('focus', 'support') for p in (ep.get('players') or {}).get(g) or []}


def situations(eps):
    """The episodes grouped into situations (see the module doc): [best, ...] with the others in best['related']."""
    keep = []
    for e in sorted(eps, key=lambda e: -e['value']['score']):
        clash = None
        for k in keep:
            near = abs(k['tKey']-e['tKey'])
            if k['category'] != e['category'] or near > SEQUENCE_S:
                continue
            if (near <= SAME_S and _people(k) & _people(e)) or k['kind'] == e['kind']:
                clash = k
                break
        if clash is not None:
            clash.setdefault('related', []).append(e['id'])
        else:
            keep.append(e)
    return keep


def pick(eps, limit):
    """Best first, diverse (see the module doc)."""
    out, kinds, dims = [], Counter(), Counter()
    pool = [e for e in eps if e['value']['score'] >= MIN_SCORE]
    while pool and len(out) < limit:
        def eff(e):
            return e['value']['score']*KIND_DECAY**kinds[e['kind']]*DIMENSION_DECAY**dims[dimension_of(e)]
        best = max(pool, key=eff)
        pool.remove(best)
        if kinds[best['kind']] >= MAX_PER_KIND:
            continue
        out.append(best)
        kinds[best['kind']] += 1
        dims[dimension_of(best)] += 1
    return out


def select(eps, data, band, explainable, lesson):
    """(strengths, improvements, supporting, counts) for one team's episodes (match ids), each episode given 'value'.
    supporting: the other moments worth listing (passed the gate but not chosen, or seen well enough), best first."""
    for e in eps:
        e['value'] = assess(e, data, band, explainable, lesson)
    passed = [e for e in eps if e['value']['gate']]
    distinct = situations(passed)
    strengths = pick([e for e in distinct if e['category'] == 'positive'], MAX_STRENGTHS)
    improvements = pick([e for e in distinct if e['category'] == 'improvement'], MAX_IMPROVEMENTS)
    chosen = {e['id'] for e in strengths+improvements}
    supporting = sorted([e for e in distinct if e['id'] not in chosen], key=lambda e: -e['value']['score'])
    rejected = Counter()
    for e in eps:
        for f in e['value']['failed']:
            rejected[f] += 1
    v5 = [e for e in eps if e.get('v5')]
    counts = {'candidates': len(eps), 'v5Candidates': len(v5), 'passedGate': len(passed), 'distinct': len(distinct),
              'featuredPositive': len(strengths), 'featuredImprovement': len(improvements),
              'rejectedBy': dict(rejected),
              'rejectedStatic': sum(1 for e in eps if not e.get('v5') and e['kind'] not in RISKS),
              'byKind': dict(Counter(e['kind'] for e in passed)),
              'dimensions': dict(Counter(dimension_of(e) for e in strengths+improvements)),
              'withConsequence': sum(1 for e in passed if e['value']['checks'].get('consequence'))}
    return strengths, improvements, supporting, counts


def patterns(eps, min_count=3, spacing_s=20.0):
    """{kind: [episodes]} for kinds of gate-passing moments that happened min_count or more times spacing_s apart (a
    recurring pattern needs several separate examples, never one)."""
    by_kind = defaultdict(list)
    for e in sorted(eps, key=lambda e: e['tKey']):
        if not e['value']['gate']:
            continue
        if by_kind[e['kind']] and e['tKey']-by_kind[e['kind']][-1]['tKey'] < spacing_s:
            continue
        by_kind[e['kind']].append(e)
    return {k: v for k, v in by_kind.items() if len(v) >= min_count}
