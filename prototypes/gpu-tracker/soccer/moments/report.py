"""The key-moments report of one team ('coaching-moments', version 1): what the team did well, what needs improvement,
the key moments as a browsable timeline, repeated patterns, training priorities, then the team-shape numbers as
supporting context and what could not be assessed.

    build(folder, team, profile)   -> report (dict), cached in assembly/coaching/moments/
    build(..., stage=say)          say(name) is told each step of STAGES as the build reaches it (the page's build card)

Stages and caches (each keyed by everything it depends on):
    data        soccer/moments/data.match_data: the match as 5 Hz arrays (built once from the views, ~1 min on CAN-ISL)
    episodes    every detector over the whole match, both teams (data + the coach's roster corrections + ENGINE_VERSION)
    performance the full match analysis's measurements (performance.scan, both teams, no rating): data + corrections
    report      selection, suggestions, words, evidence for one team and coaching profile (level, age, format), the goal
                breakdowns (goals.py, goal_story.py) and the full match analysis rated for the level (performance.py)
A level change re-uses the episodes and the measurements: it only re-selects, re-words, re-suggests and re-rates.
When the stored possession v2 record does not match the match state as it is now (a halftime set later, a correction),
a build works it out in memory from the cached frame table (two to three seconds) and does not save it, so nothing
else that reads the stored record changes; 'Work out possession' on the page saves it. Nothing is detected again.

Selection (per team). Main lists take episodes observed with 'high' or 'medium' reliability and read 'clear' or
'plausible' (MAIN_RELIABILITY, MAIN_INTERPRETATION); the rest of the medium-or-better ones go to 'more moments' (marked
'uncertain context' when the reading was uncertain). Duplicates: episodes of one team whose key times are within DEDUP_S
and that share a person keep only the higher score. Patterns: one kind of moment that happened PATTERN_MIN or more times,
PATTERN_SPACING_S apart. Strengths and improvements: by score, at most MAX_PER_KIND of one kind and MAX_PER_PATTERN of
one pattern among the shown ones, up to MAX_STRENGTHS / MAX_IMPROVEMENTS; fewer when fewer met the bar (never padded).

Every moment carries an evidence record the page's annotation drawing (coaching.js paint / drawFollow, index.html
jumpToEvidence) takes as it is: the 2D diagram (normalized pitch coordinates), the video overlay of the key frame (source
pixels; areas only when the key frame's calibration put the involved players' pitch positions within PROJECT_MAX_PX of
their feet), the window (lead-up and follow-up) and the people to follow.
"""
import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import coach_words as cw
from . import data as md
from . import engine as en
from . import geometry as geo
from . import goals as gl
from . import kits as kt
from . import language as lg
from . import overlay as ov
from . import performance as pf
from . import roles as rl
from . import suggest as sg
from . import value as vl
from .detectors import LEGACY, common as cm
from .detectors import detect_all

ENGINE_VERSION = '2'          # 2: Coaching Intelligence V5 (the action detectors, the coaching-value gate, value.py)
KIND = 'coaching-moments'
MAIN_RELIABILITY = ('high', 'medium')
MAIN_INTERPRETATION = ('clear', 'plausible')
# the steps of a build, in order, as build(stage=) names them; a cached step passes quickly, 'analysing the goals' only
# when the match state is built
STAGES = ('reading the match', 'finding the key moments', 'analysing the goals', 'measuring the full match', 'writing the report')
DEDUP_S = 4.0
SEQUENCE_S = 20.0
PATTERN_MIN, PATTERN_SPACING_S = 3, 20.0
MAX_STRENGTHS = MAX_IMPROVEMENTS = 8
MAX_PER_KIND, MAX_PER_PATTERN = 3, 2
MAX_PATTERNS, MAX_KEY, MAX_MORE, MAX_TRAINING = 5, 12, 80, 3
WON_KINDS = {'press_won', 'interception', 'tackle_won'}   # moments that say the team won the ball ...
WON_VETO_S = 5.0            # ... are not listed when the team conceded this soon after (assemble)
PROJECT_MAX_PX, TRAIL_S = ov.PROJECT_MAX_PX, ov.TRAIL_S
SKILLS = {'exposed_channel': ('wide_defender_support', 'someone_back_when_attacking'),
          'rotated_to_cover': ('wide_defender_support', 'someone_back_when_attacking'),
          'covered_advance': ('wide_defender_support', 'someone_back_when_attacking'),
          'stepped_out_open': ('back_line_coordination', 'pressure_and_cover'),
          'stepped_out_covered': ('back_line_coordination', 'pressure_and_cover'),
          'gap_attacker': ('back_line_coordination',), 'dropped_off': ('back_line_coordination',),
          'stepped_up_together': ('back_line_coordination',),
          'free_between_lines': ('back_line_coordination', 'far_side_protection'),
          'double_press_free': ('pressure_and_cover',), 'press_no_cover': ('pressure_and_cover',),
          'press_and_cover': ('pressure_and_cover',),
          'slow_reorganisation': ('someone_back_when_attacking', 'pressure_and_cover'),
          'recovery_run': ('someone_back_when_attacking', 'pressure_and_cover'),
          'carrier_isolated': ('spread_when_attacking',), 'offered_support': ('spread_when_attacking',),
          'run_in_behind': ('spread_when_attacking',), 'created_separation': ('spread_when_attacking',),
          # Goal Analysis V4's pointers (goal_sequence.POINTERS) that the library has a skill for: support and width in
          # the attack, and the defending of runs; a run's timing, a through ball or a third-man run have no exercise in it
          'support_run': ('spread_when_attacking',), 'overlap': ('spread_when_attacking', 'wide_defender_support'),
          'track_runner': ('back_line_coordination', 'pressure_and_cover'), 'line_step': ('back_line_coordination',),
          'cover': ('pressure_and_cover', 'far_side_protection'), 'recover': ('someone_back_when_attacking', 'pressure_and_cover'),
          'rest_defence': ('someone_back_when_attacking',), 'press_carrier': ('pressure_and_cover',),
          # Coaching Intelligence V5's action moments: the library's nearest skills (it has no exercise for off-ball runs
          # or for recognising them; support and width is the closest)
          'run_found': ('spread_when_attacking',), 'run_unrewarded': ('spread_when_attacking',),
          'run_not_found': ('spread_when_attacking',), 'support_found': ('spread_when_attacking',),
          'support_unused': ('spread_when_attacking', 'pressure_and_cover'), 'press_won': ('pressure_and_cover',),
          'press_forced_back': ('pressure_and_cover',), 'press_delayed': ('pressure_and_cover',),
          'press_exposed': ('pressure_and_cover', 'back_line_coordination'), 'press_overcommit': ('pressure_and_cover',),
          'interception': ('pressure_and_cover',), 'tackle_won': ('pressure_and_cover',),
          'recovery_sprint': ('pressure_and_cover', 'someone_back_when_attacking'),
          'slow_recovery': ('someone_back_when_attacking', 'pressure_and_cover'), 'quick_attack': ('spread_when_attacking',),
          'lost_again': ('spread_when_attacking', 'someone_back_when_attacking')}


# ---------------------------------------------------------------- stages
def _sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode('utf-8'))
    return h.hexdigest()


def _code_sha():
    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    for p in sorted(list(here.glob('*.py'))+list((here/'detectors').glob('*.py'))):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _corrections(folder):
    """(key items, aliases, excluded, teams, intel snapshot): the match's people when they are built (fullmatch/intel.py:
    their fingerprint, the halftime's and the masks' join the key), else the coach's corrections."""
    try:
        from fullmatch import corrections as fc
        items = fc.load(folder)
    except Exception:   # noqa: BLE001 - a match without the module or the file has no corrections
        return [], {}, set(), {}, None
    try:
        from fullmatch import halftime as ht, intel
        snap = intel.snapshot(folder)
    except Exception:   # noqa: BLE001 - without the match's state the corrections alone apply
        snap = None
    if snap is not None and snap.get('state') is not None:
        aliases, excluded, teams = intel.aliases_of(snap['people'])
        key = {'corrections': items, 'people': snap['auto'].get('fingerprint'), 'halftime': ht.fingerprint(snap['halftime']),
               'masks': intel.masks_fingerprint(snap)}
        rec = possession_v2(folder, snap)
        if rec is not None:
            key['possession2'] = rec.get('fingerprint')
        key['goals'] = gl.signature(snap['state'])
        return key, aliases, excluded, teams, snap
    aliases, excluded, teams = fc.resolve_aliases(items)
    return items, aliases, excluded, teams, None


def possession_v2(folder, snap):
    """The match's possession v2 record for this snapshot (fullmatch/possession_match.py: controlled in-play
    possession over the whole match, through hidden-ball gaps), or None: then the segments' possession record stays the
    phase source."""
    try:
        from fullmatch import possession_match as pm
        return pm.latest(folder, snap)
    except Exception:   # noqa: BLE001 - without it the old record applies
        return None


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating,)):
        return None if not math.isfinite(float(x)) else float(x)
    if isinstance(x, float):
        return None if not math.isfinite(x) else x
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.bool_,)):
        return bool(x)
    return x


def _episode_ids(ep, data):
    """The episode with person indices replaced by match ids (so a cached episode survives a re-indexing)."""
    out = dict(ep)
    out['players'] = {g: [data.people[int(p)]['id'] for p in v] for g, v in ep['players'].items()}
    out['roles'] = {data.people[int(p)]['id']: v for p, v in ep['roles'].items()}
    out['id'] = 'mo-'+hashlib.sha256(f"{ep['detector']}|{ep['kind']}|{ep['team']}|{ep['tKey']:.2f}|{out['players']}".encode()).hexdigest()[:12]
    return _jsonable(out)


def analyse(folder, progress=None, cache=True, rec2=None, stage=None):
    """(data, engine, episodes with match ids, timings): the match's data and every detector's episodes (cached). rec2:
    the possession v2 record to use (possession_record), else the stored one. stage(name): told STAGES[0] and [1]."""
    folder = Path(folder)
    say = stage or (lambda name: None)
    timings = {}
    say(STAGES[0])
    started = time.perf_counter()
    data = md.match_data(folder, progress=progress)
    data.folder = folder               # the goal review reads the goal windows' frames again from the views (goal_sequence.py)
    timings['data'] = round(time.perf_counter()-started, 2)
    items, aliases, excluded, teams, snap = _corrections(folder)
    md.apply_corrections(data, aliases, excluded, teams)
    if snap is not None:
        # the report names people as the page shows them: the match's slots (fullmatch/intel.py), not the assembly's labels
        shown = (snap.get('people') or {}).get('people') or {}
        for p in data.people:
            # a person without a place shows no label (never the assembly's 'A-117', which read as 'Player 117', nor its
            # internal id 'A-P240' or an anonymous track's key: audit UIX-03)
            p['display'] = (shown.get(p['id']) or {}).get('display') or ''
        # the coach's halftime gives the directions; the stoppages, set pieces and halftime are no open play
        from fullmatch import gamestate as gs, halftime as ht
        ht.apply_to_data(data, snap['index'], snap['halftime'])
        data.open_play = gs.eligible(gs.mask_at(snap['masks'], data.t), 'open_play')
        gl.stop_late_whistles(data, snap['state'])     # play stopped at the whistle, not when the match state saw it
        data.match_state = snap['state']     # its restarts: a counter-attack after the opponents' set piece (counter.py)
        rec = rec2 if rec2 is not None else possession_v2(folder, snap)
        if rec is not None:
            md.apply_possession_v2(data, rec)
    say(STAGES[1])
    started = time.perf_counter()
    engine = en.Engine(data)
    timings['context'] = round(time.perf_counter()-started, 2)
    key = _sha(data.meta['fingerprint'], items, ENGINE_VERSION, _code_sha())[:16]
    path = folder/'assembly'/'coaching'/'moments'/f'episodes-{key}.json'
    if cache and path.is_file():
        try:
            stored = json.loads(path.read_text(encoding='utf-8'))
            timings['detect'] = 0.0
            timings['detectCached'] = stored.get('seconds')
            return data, engine, stored['episodes'], timings, key
        except (OSError, ValueError, KeyError):
            pass
    started = time.perf_counter()
    raw = detect_all(engine)
    eps = [_episode_ids(e, data) for e in raw]
    timings['detect'] = round(time.perf_counter()-started, 2)
    if cache:
        _write(path, {'version': 1, 'key': key, 'seconds': timings['detect'], 'episodes': eps})
    return data, engine, eps, timings, key


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{hashlib.sha256(str(time.time()).encode()).hexdigest()[:8]}.tmp')
    tmp.write_text(json.dumps(value, separators=(',', ':')), encoding='utf-8')
    for attempt in range(20):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(.05*(attempt+1))


# ---------------------------------------------------------------- selection
def _dedup(eps):
    """One entry per situation: an episode whose key time is within DEDUP_S of a better one sharing a person, or within
    SEQUENCE_S of a better one of the same kind (one pressing sequence, one spell of the line stepping up), is kept only
    as that one's 'related' moment. CAN-ISL had three 'pressure with cover' strengths in 15 s of one sequence."""
    keep = []
    for e in sorted(eps, key=lambda e: -e['score']):
        people = {p for g in ('focus', 'support') for p in e['players'][g]}
        clash = False
        for k in keep:
            near = abs(k['tKey']-e['tKey'])
            shared = people & {p for g in ('focus', 'support') for p in k['players'][g]}
            if (near <= DEDUP_S and shared) or (near <= SEQUENCE_S and k['kind'] == e['kind']):
                clash = True
                k.setdefault('related', []).append(e['id'])
                break
        if not clash:
            keep.append(e)
    return sorted(keep, key=lambda e: e['tKey'])


def _patterns(eps):
    """{kind: [episode ids]} for kinds that happened PATTERN_MIN+ times PATTERN_SPACING_S apart."""
    by_kind = defaultdict(list)
    for e in sorted(eps, key=lambda e: e['tKey']):
        if by_kind[e['kind']] and e['tKey']-by_kind[e['kind']][-1]['tKey'] < PATTERN_SPACING_S:
            continue
        by_kind[e['kind']].append(e)
    return {k: v for k, v in by_kind.items() if len(v) >= PATTERN_MIN}


def _pick(eps, limit, pattern_of):
    out, kinds, pats = [], Counter(), Counter()
    for e in sorted(eps, key=lambda e: -e['score']):
        if kinds[e['kind']] >= MAX_PER_KIND:
            continue
        p = pattern_of.get(e['id'])
        if p and pats[p] >= MAX_PER_PATTERN:
            continue
        out.append(e)
        kinds[e['kind']] += 1
        if p:
            pats[p] += 1
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- evidence
# the drawing helpers live in overlay.py (the goal phases draw with them too)
_norm, _frame_facts, _project, _tier, _trail = ov.norm, ov.frame_facts, ov.project, ov.tier, ov.trail


def _draw_elements(data, e, draw, convert, size=None):
    """The page's elements for a V5 moment's drawing intents (v5base.py), converted by `convert` (pitch metres -> the
    diagram's normalized coordinates, or the frame's pixels; None when a projection fails): the observed run or recovery
    as an arrow, the space it attacked or protected as a channel ('space' green; 'exposed' amber for a space left open),
    the ball's observed path, the defenders' line, and a passing option that was not played as a DASHED pass line
    labelled 'option' (never drawn as a ball that travelled). On the video, an element whose points fall off the frame
    is left out."""
    out = []

    def ok(pts):
        if pts is None or size is None:
            return pts is not None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return 0 <= sum(xs)/len(xs) <= size[0] and 0 <= sum(ys)/len(ys) <= size[1]
    for d in draw:
        kind = d.get('type')
        if kind == 'trail':
            g, i = (d.get('who') or ['focus', 0])
            group = e['players'].get(g) or []
            known = _known(d.get('points'))
            pts = convert(known) if len(known) >= 2 else None
            if i < len(group) and ok(pts):
                out.append({'type': 'arrow', 'id': group[i], 'points': pts})
        elif kind in ('space', 'area'):
            known = _known(d.get('polygon'))
            pts = convert(known) if len(known) >= 3 else None
            if ok(pts):
                exposed = bool(d.get('exposed')) or (kind == 'space' and e['category'] == 'improvement')
                out.append({'type': 'channel', 'semantic': 'exposed' if exposed else 'space', 'polygon': pts})
        elif kind == 'lane':
            known = _known([d.get('from'), d.get('to')])
            pts = convert(known) if len(known) == 2 else None
            if ok(pts):
                el = {'type': 'passLine', 'from': pts[0], 'to': pts[1]}
                if d.get('suggested'):
                    el.update(suggested=True, label=d.get('label') or 'option')     # 'through ball' (passing.best_target)
                out.append(el)
        elif kind in ('ballPath', 'defLine'):
            known = _known(d.get('points'))
            pts = convert(known) if len(known) >= 2 else None
            if ok(pts):
                out.append({'type': kind, 'points': pts})
    return out


def _known(points):
    """The points of a drawing intent that have a position (two finite numbers): a ball sample whose pitch position
    could not be computed is stored as [NaN, NaN] (null in a cached report) and is left out rather than drawn (the
    amateur re-run of 2026-11-23: one such sample at the end of a pressing moment's ball path stopped team B's whole
    key-moments report)."""
    out = []
    for p in points or ():
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            out.append([x, y])
    return out


def evidence(data, team, e, suggestion, caption):
    """The moment's evidence record for the page (see the module doc)."""
    s = int(e['sKey'])
    idx = data.index_of
    ids = {p for g in e['players'].values() for p in g}
    diagram, overlay = [], []
    r = data.rows(s)
    for i in range(r.start, r.stop):
        p = data.people[int(data.pid[i])]
        if p['id'] in ids and p['id'] not in e['players']['opponents']:
            continue
        diagram.append({'type': 'player', 'id': p['id'], 'team': p.get('team'), 'x': _norm(data, data.x[i], data.y[i])[0],
                        'y': _norm(data, data.x[i], data.y[i])[1], 'kind': 'O', 'emphasis': p['id'] in ids})
    tone = 'strength' if e['category'] == 'positive' else 'review'
    pos = {}
    for g in ('focus', 'support', 'opponents'):
        for pid in e['players'][g]:
            p = cm.where(data, s, idx[pid]) if pid in idx else None
            if p:
                pos[pid] = (p[0], p[1])
    for k, pid in enumerate(e['players']['focus'][:2]):
        if pid in pos:
            diagram.append({'type': 'focus', 'id': pid, 'team': team, 'x': _norm(data, *pos[pid])[0],
                            'y': _norm(data, *pos[pid])[1], 'tone': tone, 'secondary': k > 0})
    for pid in e['players']['support'][:3]:
        if pid in pos:
            diagram.append({'type': 'support', 'id': pid, 'team': team, 'x': _norm(data, *pos[pid])[0],
                            'y': _norm(data, *pos[pid])[1]})
    rel = []
    f0 = e['players']['focus'][0] if e['players']['focus'] else None
    if f0:
        for pid in e['players']['support'][:1]:
            rel.append({'type': 'relation', 'a': f0, 'b': pid, 'kind': 'support', 'ok': e['category'] == 'positive'})
        for pid in e['players']['opponents'][:2]:
            rel.append({'type': 'relation', 'a': f0, 'b': pid, 'kind': 'opponent', 'ok': e['category'] == 'positive'})
    diagram.extend(rel[:3])
    zones = e.get('zones') or {}
    if isinstance(zones.get('channel'), list) and len(zones['channel']) >= 3 and e['category'] == 'improvement':
        diagram.append({'type': 'channel', 'polygon': [_norm(data, x, y) for x, y in zones['channel']]})
    draw = e.get('draw') or []                 # V5: the action's own geometry (v5base.py), pitch metres
    for pid in e['players']['focus'][:1]:
        if pid in idx and not any(d.get('type') == 'trail' for d in draw):
            tr = _trail(data, idx[pid], s)
            if tr:
                diagram.append({'type': 'arrow', 'id': pid, 'points': [_norm(data, x, y) for x, y in tr]})
    diagram.extend(_draw_elements(data, e, draw, lambda pts: [_norm(data, x, y) for x, y in pts]))
    if suggestion:
        diagram.append({'type': 'suggestedZone', 'polygon': [_norm(data, x, y) for x, y in suggestion['zone']],
                        'kind': 'zone', 'label': 'suggested area'})
        if suggestion.get('from'):
            diagram.append({'type': 'moveArrow', 'from': _norm(data, *suggestion['from']), 'to': _norm(data, *suggestion['point'])})
    diagram.append({'type': 'caption', 'text': caption})
    ctx_dir = data.direction(team, s)
    # the key frame's video overlay
    H, size, people = _frame_facts(data, s, ids)
    tier, err = _tier(data, s, H, size, people)
    for k, pid in enumerate(e['players']['focus'][:2]):
        if pid in people:
            overlay.append({'type': 'focus', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0],
                            'tone': tone, 'secondary': k > 0})
    for pid in e['players']['support'][:3]:
        if pid in people:
            overlay.append({'type': 'support', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0]})
    for pid in e['players']['opponents'][:2]:
        if pid in people:
            overlay.append({'type': 'player', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0],
                            'kind': 'O', 'emphasis': True})
    if tier in ('world', 'pinned'):
        overlay.extend(r_ for r_ in rel[:3] if r_['a'] in people and r_['b'] in people)
    if tier == 'world':
        polys = []
        if any(d['type'] == 'channel' and not d.get('semantic') for d in diagram) and zones.get('channel'):
            polys.append(('channel', zones['channel']))
        if suggestion:
            polys.append(('suggestedZone', suggestion['zone']))
        for kind_, poly in polys:
            q = _project(H, poly)
            if q is not None and 0 <= q[:, 0].mean() <= size[0] and 0 <= q[:, 1].mean() <= size[1]:
                el = {'type': kind_, 'polygon': [[round(float(a), 1), round(float(b), 1)] for a, b in q]}
                if kind_ == 'suggestedZone':
                    el.update(kind='zone', label='suggested area')
                overlay.append(el)
        if suggestion and suggestion.get('from'):
            q = _project(H, [suggestion['from'], suggestion['point']])
            if q is not None:
                overlay.append({'type': 'moveArrow', 'from': [round(float(q[0][0]), 1), round(float(q[0][1]), 1)],
                                'to': [round(float(q[1][0]), 1), round(float(q[1][1]), 1)]})

        def to_px(pts):
            q = _project(H, pts)
            return None if q is None else [[round(float(a), 1), round(float(b), 1)] for a, b in q]
        overlay.extend(_draw_elements(data, e, draw, to_px, size=size))
    overlay.append({'type': 'caption', 'text': caption})
    t_key = float(e['tKey'])
    fps = data.fps
    frame = int(data.frame[s])
    follow = {'focus': [{'id': p, 'tone': tone, 'secondary': k > 0} for k, p in enumerate(e['players']['focus'][:2])],
              'support': [{'id': p, 'team': team} for p in e['players']['support'][:3]],
              'relations': [{'a': r_['a'], 'b': r_['b'], 'kind': r_['kind'], 'ok': r_['ok']} for r_ in rel[:3]]}
    return {'id': 'ev-'+e['id'][3:], 'time': round(t_key, 3), 'frame': frame, 'seek': round((frame+.5)/fps, 4), 'fps': fps,
            'tier': tier, 'projectionErrorPx': err,
            'window': {'t0': round(max(0.0, t_key-float(e['before'])), 3), 't1': round(t_key+float(e['after']), 3),
                       'key': round(t_key, 3)},
            'players': [p for g in ('focus', 'support', 'opponents') for p in e['players'][g]],
            'follow': follow,
            'diagram': {'preset': e['kind'], 'title': caption, 't': round(t_key, 3), 'frame': frame, 'team': team,
                        'attack': 'right' if ctx_dir > 0 else 'left', 'metresEstimated': False,
                        'pitch': {'length': data.length, 'width': data.width}, 'elements': diagram},
            'videoOverlay': {'width': size[0], 'height': size[1], 'tier': tier, 'elements': overlay}}


# ---------------------------------------------------------------- report pieces
def _profile(profile):
    level = int((profile or {}).get('level') or 5)
    return {'level': max(1, min(7, level)), 'band': lg.band(level), 'ageGroup': (profile or {}).get('ageGroup'),
            'format': (profile or {}).get('format') or '11v11', 'source': (profile or {}).get('source', 'default')}


def _drill(kind, prof):
    try:
        from soccer.coaching import drills as dr  # noqa: F401 - the library's own loader when present
    except Exception:   # noqa: BLE001
        pass
    path = Path(__file__).resolve().parent.parent/'coaching'/'drills.json'
    try:
        library = json.loads(path.read_text(encoding='utf-8'))['drills']
    except (OSError, ValueError, KeyError):
        return None, 'The drill library could not be read.'
    skills = SKILLS.get(kind, ())
    level, fmt = prof['level'], prof['format']
    best = None
    for d in library:
        prim = d.get('primary_skill')
        sec = d.get('secondary_skills') or []
        rank = next((k for k, sk in enumerate(skills) if sk == prim), None)
        rank2 = next((k for k, sk in enumerate(skills) if sk in sec), None)
        if rank is None and rank2 is None:
            continue
        levels = d.get('development_level') or []
        dist = min(abs(level-v) for v in levels) if levels else 9
        if dist > 1:
            continue
        fmt_ok = fmt in (d.get('recommended_format') or [])
        key = (dist, 0 if rank is not None else 1, rank if rank is not None else rank2, 0 if fmt_ok else 1)
        if best is None or key < best[0]:
            best = (key, d)
    if not best:
        return None, f'The drill library has no exercise for this at level {level}.'
    d = best[1]
    return {'id': d['drill_id'], 'name': d['name'], 'levels': d.get('development_level'),
            'minutes': (d.get('duration') or {}).get('minutes'), 'setup': (d.get('field_setup') or {}).get('notes'),
            'coachingPoints': (d.get('coaching_points') or [])[:3], 'source': d.get('source_reference'),
            'levelMatch': 'exact' if best[0][0] == 0 else 'nearest'}, None


def metrics(engine, team):
    """Team-shape numbers as SUPPORTING context (medians over settled possession spells with 8+ outfield players in
    view): width, length, back-line height, back line to midfield; the shapes by lines; the possession estimate."""
    data, ctx, roles = engine.data, engine.ctx[team], engine.roles[team]
    out = []
    for phase, code, name in (('own', 1, 'with the ball'), ('opp', 2, 'without the ball')):
        samples = np.flatnonzero(ctx.settled & (ctx.phase == code) & data.calibrated)
        wid, lng, line, gap = [], [], [], []
        for s in samples[::2]:
            idx, pids = ctx.players(int(s))
            if len(idx) < 8:
                continue
            d = ctx.depth(data.x[idx], int(s))
            lat = ctx.lateral(data.y[idx], int(s))
            wid.append(float(lat.max()-lat.min()))
            lng.append(float(d.max()-d.min()))
            recs = [engine.role(team, p, int(s)) for p in pids]
            dd = [d[k] for k, r_ in enumerate(recs) if r_ and r_['line'] == 'D']
            mm = [d[k] for k, r_ in enumerate(recs) if r_ and r_['role'] in ('DM', 'CM')]
            if len(dd) >= 3:
                line.append(float(np.median(dd)))
                if len(mm) >= 2:
                    gap.append(float(np.median(mm)-np.median(dd)))
        n = len(wid)
        for key, vals, label in (('width', wid, 'Team width'), ('length', lng, 'Team length'),
                                 ('lineHeight', line, 'Back-line height (from own goal)'),
                                 ('gapDM', gap, 'Back line to midfield')):
            if len(vals) >= 25:
                out.append({'key': key, 'phase': phase, 'label': f'{label} {name}', 'value': round(float(np.median(vals)), 1),
                            'unit': 'm', 'samples': len(vals)})
    shapes = sorted(roles.shapes().items(), key=lambda kv: -kv[1])[:3]
    total = sum(roles.shapes().values()) or 1
    return {'items': out, 'shapes': [{'shape': k, 'share': round(v/total, 2)} for k, v in shapes],
            'possession': (data.meta.get('possession') or {}).get('shares'),
            'note': ('Medians over the settled possession spells (as PitchIQ estimates who had the ball) with 8 or more outfield '
                     'players in view. Shapes by lines are counted in 60 s windows that saw 10 outfield players; '
                     'identities split by the camera can make a line look bigger.')}


def coverage(engine, team, eps_team):
    data, ctx = engine.data, engine.ctx[team]
    live = (ctx.phase != 3)
    named = (ctx.phase == 1) | (ctx.phase == 2)
    shares = {'calibrated': float(data.calibrated.mean()), 'deadBall': float((ctx.phase == 3).mean()),
              'possessionNamedOfLive': float(named.sum()/max(1, live.sum())),
              'settledOfLive': float(ctx.settled.sum()/max(1, live.sum())),
              'ballPlaced': float((data.ballState == 1).mean()), 'people': len(data.people)}
    views = [md.view_share(data.view[s], data.length, data.width, step=6.0) for s in range(0, data.samples, 50)]
    shares['viewMedian'] = float(np.median(views)) if views else 0.0
    items = [
        f"Calibrated frames: {shares['calibrated']*100:.0f}%. The camera showed a median {shares['viewMedian']*100:.0f}% of the "
        'pitch; areas it did not show were never judged (a moment needs the relevant area in view).',
        f"Who had the ball is PitchIQ\u2019s estimate from the tracking: named on {shares['possessionNamedOfLive']*100:.0f}% of "
        f"live play, settled (well inside one team\u2019s spell) on {shares['settledOfLive']*100:.0f}%. Checks that depend on "
        'it only use those stretches.',
        f"The ball was placed on the pitch in {shares['ballPlaced']*100:.0f}% of the frames; defensive judgements need it (or "
        'the named carrier) nearby.',
        f"Dead-ball time ({shares['deadBall']*100:.0f}% of the frames, as estimated) is not reviewed: set pieces are not "
        'assessed.',
        f"Players are named by their match label; the camera split identities into {shares['people']} labels, so one player "
        'can appear under several labels over the match (merge them in the roster to follow one player).',
        'Not assessed: passes and passing decisions, body orientation and scanning, cover shadows, pressing triggers, effort '
        'or intent. Roles are inferred from positions (not confirmed by the coach).']
    counts = Counter((e['category'], e['interpretation']) for e in eps_team)
    return {'shares': {k: (round(v, 3) if isinstance(v, float) else v) for k, v in shares.items()}, 'items': items,
            'candidates': {f'{a}|{b}': n for (a, b), n in sorted(counts.items())}}


def _summary(team_word, strengths, improvements, patterns, level, minutes):
    """The coach's summary in two or three sentences: what the team did best (the strengths' most common kinds), the
    main thing to work on (the repeated improvement patterns, how often in words; none at level 1) or what is worth a
    look when nothing repeated, and an honest line when nothing came through. The minutes stay in the match periods."""
    parts = []
    if strengths:
        tops = [k for k, _ in Counter(e['kind'] for e in strengths).most_common(2)]
        good = [cw.SUMMARY_GOOD.get(k) or lg.SUMMARY_GOOD.get(k, lg.PATTERN_TITLES.get(k, k).lower()) for k in tops]
        good = list(dict.fromkeys(good))
        parts.append(f"Across the match, what {team_word} did best was {lg.join(good)}.")
    else:
        parts.append(f"Across the match, no strength of {team_word} came through clearly enough on the video to report.")
    imp = [p for p in patterns if p['category'] == 'improvement'][:2]
    work = lambda k: cw.SUMMARY_WORK.get(k) or lg.SUMMARY_WORK.get(k, lg.PATTERN_TITLES.get(k, k).lower())   # noqa: E731
    if imp:
        items = [work(p['kind']) + ('' if level <= 1 else f" ({lg.times(p['count'])} in the match)") for p in imp]
        parts.append(f"The main {'thing' if len(items) == 1 else 'things'} to work on: {lg.join(items)}.")
    elif improvements:
        tops = [k for k, _ in Counter(e['kind'] for e in improvements).most_common(2)]
        parts.append(f"No problem kept coming back. Worth a look: {lg.join([work(k) for k in tops])}.")
    else:
        parts.append('Nothing to improve came through clearly enough to report, which is not proof that everything went well.')
    return ' '.join(parts)


# ---------------------------------------------------------------- build
def report_key(analysis_key, team, prof):
    return _sha(analysis_key, team, prof['level'], prof['ageGroup'], prof['format'], ENGINE_VERSION)[:16]


def expected_path(folder, team, profile=None):
    """Where the report for this match state, team and profile is (or would be) stored: computed without loading the
    match (the data fingerprint hashes the index, the views' sizes and the possession record)."""
    items = _corrections(folder)[0]
    akey = _sha(md.source_fingerprint(folder), items, ENGINE_VERSION, _code_sha())[:16]
    return report_path(folder, team, report_key(akey, team, _profile(profile)))


def cached(folder, team, profile=None):
    """The stored report for the match as it is now, or None."""
    path = expected_path(folder, team, profile)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
    return None


def profile_from_settings(settings, team):
    """{level, ageGroup, format, source} from coaching settings (schema 'settings': teams.<letter>.playingLevel /
    ageGroup / format.players); a team without a block takes the other team's (a match is usually one level), else the
    defaults (level 5), and says so."""
    teams = (settings or {}).get('teams') or {}
    block, source = teams.get(team), 'team'
    if not isinstance(block, dict):
        block, source = teams.get('B' if team == 'A' else 'A'), 'other team'
    if not isinstance(block, dict):
        return {'level': 5, 'ageGroup': None, 'format': '11v11', 'source': 'default'}
    players = (block.get('format') or {}).get('players') if isinstance(block.get('format'), dict) else None
    return {'level': block.get('playingLevel') or 5, 'ageGroup': block.get('ageGroup'),
            'format': f'{players}v{players}' if players else '11v11', 'source': source}


def report_path(folder, team, key):
    return Path(folder)/'assembly'/'coaching'/'moments'/f'report-{team}-{key}.json'


def possession_record(folder):
    """The possession v2 record for the match as it is now: the stored one, else worked out in memory from the cached
    frame table when its state or people changed since it was stored (seconds; NOT saved, so nothing else that reads the
    stored record changes), else None (no state, or no frame table yet: 'Work out possession' builds and saves both)."""
    snap = _corrections(folder)[4]
    if snap is None or snap.get('state') is None:
        return None
    rec = possession_v2(folder, snap)
    if rec is not None:
        return rec
    try:
        from fullmatch import halftime as ht, intel, possession_match as pm
        index = snap['index']
        if not (Path(folder)/'assembly'/'intel'/f'possession2-table-{pm.table_fingerprint(index)}.npz').exists():
            return None
        T, tfp = pm.frame_table(folder, index)          # the cached table: read, never written here
        rec = pm.decode_match(T, people=snap['people'], state=snap['state'], periods=snap['directionPeriods'])[0]
        rec['fingerprint'] = pm.record_fingerprint(tfp, intel.people_fingerprint(snap['auto'], snap['items']), snap['state'],
                                                   ht.fingerprint(snap['halftime']))
        rec['source'] = {'kind': 'match', 'note': 'worked out for the coaching report, not saved'}
        return rec
    except Exception:   # noqa: BLE001 - the report then uses the segments' possession record, and says so
        return None


def performance_scan(folder, engine, rec2, akey, cache=True):
    """The full match analysis's measurements (performance.scan), cached per analysis key."""
    path = Path(folder)/'assembly'/'coaching'/'moments'/f'performance-{akey}-{pf.SCAN_VERSION}.json'
    if cache and path.is_file():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    out = _jsonable(pf.scan(engine, rec2))
    if cache:
        _write(path, out)
    return out


def build(folder, team, profile=None, progress=None, cache=True, match_index=None, stage=None):
    """The team's key-moments report (see the module doc). progress(i, n): the match's segments read; stage(name): each
    step of STAGES as the build reaches it."""
    started = time.perf_counter()
    folder = Path(folder)
    say = stage or (lambda name: None)
    say(STAGES[0])
    prof = _profile(profile)
    live_rec = possession_record(folder)
    data, engine, eps_all, timings, akey = analyse(folder, progress=progress, cache=cache, rec2=live_rec, stage=say)
    path = report_path(folder, team, report_key(akey, team, prof))
    if cache and path.is_file():
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    index = match_index or json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
    kits = kt.team_kits(index)
    goals_section = None
    snap = _corrections(folder)[4]
    rec2 = live_rec
    # the goal analysis and the full match analysis read the V2 detectors' episodes as before (V5's action moments are
    # the key-moments report's): their results do not change with V5
    legacy = [e for e in eps_all if e['detector'] in LEGACY]
    if snap is not None and snap.get('state') is not None:
        # every goal of the match state: what the team did well before the goals it scored, what went wrong before those
        # it conceded (soccer/moments/goals.py, goal_story.py)
        say(STAGES[2])
        found = gl.analyse(data, engine, legacy, snap['state'], rec2)
        goals_section = gl.for_team(found, team, lg.Names(data, team, kits, {}, engine), lg.clock, prof['band'], prof['level'])
        attach_drills(goals_section, prof)
        for group in ('scored', 'conceded'):          # what each goal review was built from (its cache key's parts)
            for g in goals_section.get(group) or []:
                if isinstance(g.get('review'), dict):
                    g['review']['cache'] = {'match': data.meta.get('matchId'), 'analysisKey': akey, 'team': team,
                                            'profile': {k: prof[k] for k in ('level', 'band', 'ageGroup', 'format')},
                                            'events': _sha(gl.signature(snap['state']))[:12], 'review': goal_review_version()}
    say(STAGES[3])
    t_perf = time.perf_counter()
    match_analysis = None
    try:
        sc = performance_scan(folder, engine, rec2, akey, cache=cache)
        match_analysis = pf.analyse(engine, sc, team, prof, legacy, goals_section, lg.Names(data, team, kits, {}, engine), lg.clock,
                                    drill=lambda kind: _drill(kind, prof))
        match_analysis = _jsonable(match_analysis)
    except Exception as error:   # noqa: BLE001 - the rest of the report stands; the section says what failed
        match_analysis = {'kind': 'full-match-analysis', 'version': 1, 'error': f'The full match analysis could not be built: {error}'}
    timings['performance'] = round(time.perf_counter()-t_perf, 2)
    say(STAGES[4])
    report = assemble(data, engine, eps_all, team, prof, kits, timings, akey, started, goals_section=goals_section,
                      match_analysis=match_analysis)
    from . import voice as vc
    report['writingCheck'] = vc.report_check(report)   # raw labels, measurements, robotic or generic sentences left in the words
    if cache:
        _write(path, report)
    return report


def goal_review_version():
    from . import goal_review
    return goal_review.VERSION


def attach_drills(goals_section, prof):
    """Each goal breakdown's coaching pointers with the drill the library has for them at this level (or why none), and
    the goal review's pointers (Goal Analysis V3/V4: summary.pointers with their kind) the same way."""
    for group in ('scored', 'conceded'):
        for g in (goals_section or {}).get(group) or []:
            for ptr in ((g.get('breakdown') or {}).get('pointers') or {}).values():
                drill, note = _drill(ptr.get('kind'), prof)
                ptr['drill'], ptr['drillNote'] = drill, note
            for ptr in ((g.get('review') or {}).get('summary') or {}).get('pointers') or []:
                if not isinstance(ptr, dict) or not ptr.get('kind'):
                    continue
                if ptr['kind'] in SKILLS:
                    ptr['drill'], ptr['drillNote'] = _drill(ptr['kind'], prof)
                else:
                    ptr['drill'], ptr['drillNote'] = None, 'The drill library has no exercise for this yet.'
    return goals_section


def evidence_frames(folder):
    """{frame: source time} of every evidence record in the match's stored key-moments reports (goal phases, full match
    analysis examples, moments): the frames the page may ask screenshots of."""
    out = {}

    def take(ev):
        if isinstance(ev, dict) and isinstance(ev.get('frame'), int) and isinstance(ev.get('time'), (int, float)):
            out[int(ev['frame'])] = float(ev['time'])
    for path in (Path(folder)/'assembly'/'coaching'/'moments').glob('report-*.json'):
        try:
            r = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for m in (r.get('moments') or {}).values():
            take(m.get('evidence'))
        for group in ('scored', 'conceded'):
            for g in (r.get('goals') or {}).get(group) or []:
                for ph in (g.get('breakdown') or {}).get('phases') or []:
                    take(ph.get('evidence'))
                for km in (g.get('review') or {}).get('keyMoments') or []:
                    take(km.get('annotation'))
        for c in (r.get('matchAnalysis') or {}).get('categories') or []:
            for ex in c.get('examples') or []:
                take(ex.get('evidence'))
    return out


def _people_named(value, out):
    """Every person id ('A-P281', 'B-07') a nested report piece names: ids of evidence elements and follow lists, the
    players lists, a breakdown's players."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ('id', 'a', 'b', 'mover') and isinstance(v, str):
                out.add(v)
            elif k in ('players', 'focus', 'support', 'opponents') and isinstance(v, list):
                for x in v:
                    if isinstance(x, str):
                        out.add(x)
                    else:
                        _people_named(x, out)
            else:
                _people_named(v, out)
    elif isinstance(value, list):
        for v in value:
            _people_named(v, out)
    return out


def unnamed(person):
    """The label of a person the match gave no place: 'A-?' (the page reads it 'Team A \u00b7 unidentified player'), never an
    internal id."""
    team = person.get('team')
    return f'{team}-?' if team in ('A', 'B') else '?'


def _labels(data, moments):
    """{person id: the label the report gives that person} for everyone its moments involve: a full match's ids
    ('A-P281') are no labels; the page shows its own label for an id first (the roster as it is now) and these when it
    has none."""
    out = {}
    for m in moments.values():
        for ids in (m.get('players') or {}).values():
            for pid in ids if isinstance(ids, list) else []:
                i = data.index_of.get(pid)
                if i is not None and pid not in out:
                    out[pid] = data.people[i].get('display') or unnamed(data.people[i])
    return out


def assemble(data, engine, eps_all, team, prof, kits, timings=None, akey='', started=None, goals_section=None,
             match_analysis=None):
    """The report of one team from the analysed match (data, engine, every episode with match ids): selection,
    suggestions, words, evidence, patterns, training, metrics, coverage. No file is read or written here."""
    started = started or time.perf_counter()
    timings = dict(timings or {})
    rkey = report_key(akey, team, prof)
    t_report = time.perf_counter()
    roles_now = {}
    eps = [dict(e) for e in eps_all if e['team'] == team and e['category'] in ('positive', 'improvement')]
    # a ball this team won in the WON_VETO_S before it conceded: the goal says the win did not stand (BAR-RMA 40:56,
    # Barcelona 'pressed and won it back' on Real Madrid's goal build-up; audit CVP-04)
    conceded = [float(g['t']) for g in ((goals_section or {}).get('conceded') or []) if isinstance(g.get('t'), (int, float))]
    eps = [e for e in eps if not (e['kind'] in WON_KINDS and any(0.0 <= t-float(e['tKey']) <= WON_VETO_S for t in conceded))]
    # Coaching Intelligence V5 (value.py): only moments with an action, its context, a consequence, words, a lesson and a
    # clear video example are featured; the rest is supporting data
    strengths, improvements, supporting, vcounts = vl.select(
        eps, data, prof['band'], lambda k: k in cw.KINDS or k in lg.WRITERS,
        lambda k: bool(cw.POINTERS.get(k) or lg.POINTERS.get(k)))
    if improvements:            # the ratings' 'no clear weakness' never stands alone next to featured improvements
        match_analysis = pf.with_moments(match_analysis)
    pats = vl.patterns(eps)
    pattern_of = {}
    for kind, items in pats.items():
        for e in items:
            pattern_of[e['id']] = f'pt-{kind}'
    shown = {e['id'] for e in strengths+improvements}
    for items in pats.values():
        for e in sorted(items, key=lambda e: -e['value']['score'])[:3]:
            shown.add(e['id'])
    by_id = {e['id']: e for e in eps}
    featured_ids = {e['id'] for e in strengths+improvements}
    good = [e for e in eps if e['reliability'] in MAIN_RELIABILITY]
    # supporting data: the action moments that passed the gate but were not chosen, then the V2 situations seen well
    # only moments that passed the gate: the V2 situations that failed it (no action, no consequence) were listed too, and
    # the report's only suggested positions came from them - one of them would have freed the attacker being marked
    # (amateur 80:58; audit CVP-06, CVA-18)
    more = [e for e in supporting if e['id'] not in shown]
    more = more[:MAX_MORE]
    moments = {}
    for e in [by_id[i] for i in sorted(shown, key=lambda i: by_id[i]['tKey'])]+more:
        ep = dict(e)
        for p, v in (ep.get('roles') or {}).items():
            if p in data.index_of:
                roles_now[data.index_of[p]] = v
        names = lg.Names(data, team, kits, roles_now, engine)
        ep_idx = dict(ep, players={g: [data.index_of[p] for p in v if p in data.index_of] for g, v in ep['players'].items()})
        suggestion, alternatives = None, []
        if ep['category'] == 'improvement' and not ep.get('v5'):
            ep_eng = dict(ep_idx, zones={k: (tuple(v) if isinstance(v, list) and len(v) == 2 and not isinstance(v[0], list) else v)
                                         for k, v in (ep.get('zones') or {}).items()})
            try:
                opts = sg.options(engine, ep_eng)
            except Exception:   # noqa: BLE001 - a suggestion that cannot be computed is left out, never guessed
                opts = []
            suggestion, alternatives = sg.choose(opts, prof['level'])
        if ep.get('v5'):
            words = cw.moment_text(ep_idx, names, prof['level'])
        else:
            words = lg.moment_text(ep_idx, names, prof['level'], suggestion, alternatives)
        sug_out = None
        if suggestion:
            sug_out = {'text': words['suggestion'], 'mover': data.people[suggestion['mover']]['id'],
                       'zone': [_norm(data, x, y) for x, y in suggestion['zone']], 'label': suggestion['label'],
                       'reachS': suggestion['reachS'], 'budgetS': suggestion['budgetS'],
                       'alternatives': [{'text': t, 'mover': data.people[a['mover']]['id'], 'label': a['label'],
                                         'zone': [_norm(data, x, y) for x, y in a['zone']]} for t, a in zip(words['alternatives'], alternatives)]}
        caption = words['finding'] if len(words['finding']) <= 90 else words['title']
        ev = evidence(data, team, ep, suggestion, caption)
        moments[ep['id']] = _jsonable({
            'id': ep['id'], 'detector': ep['detector'], 'kind': ep['kind'], 'category': ep['category'], 'team': team,
            'title': words['title'], 'finding': words['finding'], 'what': words['what'], 'why': words['why'],
            'assessment': words['assessment'], 'after': words.get('after'), 'details': words.get('details') or [],
            'suggestion': sug_out,
            'noSuggestion': (ep['category'] == 'improvement' and not sug_out) or None,
            'pointer': words['pointer'], 'players': ep['players'],
            'roles': {p: rl.role_word(v['role']) for p, v in (ep.get('roles') or {}).items()},
            'time': round(float(ep['tKey']), 3), 'clock': lg.clock(ep['tKey']),
            'half': next((p.get('name') for p in data.periods if p['start']-1 <= ep['tKey'] <= p['end']+1), None),
            'window': ev['window'], 'phase': ep['phase'], 'measures': ep['measures'], 'outcome': ep.get('outcome'),
            'reliability': {'observation': ep['reliability'], 'interpretation': ep['interpretation'],
                            'text': words['reliability'], 'reasons': ep.get('reasons') or []},
            'pattern': pattern_of.get(ep['id']), 'related': ep.get('related') or [], 'score': ep['score'],
            'uncertainContext': ep['interpretation'] not in MAIN_INTERPRETATION, 'evidence': ev,
            # V5: the coaching class, the decision kept apart from the outcome, what the action changed, and the gate
            'v5': bool(ep.get('v5')) or None, 'taxonomy': vl.taxonomy_of(ep), 'dimension': vl.dimension_of(ep),
            'decision': ep.get('decision'), 'consequence': ep.get('consequence'),
            'value': ep.get('value'), 'featured': ep['id'] in featured_ids or None,
            'supporting': (ep['id'] not in featured_ids and not (ep.get('value') or {}).get('gate')) or None})
    names = lg.Names(data, team, kits, roles_now, engine)
    team_word = names.team_word()
    def pointer(kind):
        return (cw.POINTERS.get(kind) or lg.POINTERS.get(kind) or {}).get(prof['band'], '')

    def ptitle(kind):
        return cw.PATTERN_TITLES.get(kind) or lg.PATTERN_TITLES.get(kind, kind)
    patterns = []
    for kind, items in sorted(pats.items(), key=lambda kv: -sum(e['value']['score'] for e in kv[1])):
        cat = items[0]['category']
        halves = (sum(1 for e in items if (data.periods[0]['end'] >= e['tKey'])),
                  sum(1 for e in items if (data.periods[0]['end'] < e['tKey'])))
        halves = halves if len(data.periods) >= 2 else (0, 0)
        # how often, in words ("Five times in the match, twice in the first half and three times in the second."), then
        # the coaching point; the halves are named only when the match has two periods
        if kind in cw.KINDS:
            title, count_text = cw.pattern_text(kind, names.team_name(), len(items), halves, prof['level'])
        else:
            title, count_text = lg.pattern_text(kind, names.team_name(), len(items), halves, prof['level'])
        examples = [e['id'] for e in sorted(items, key=lambda e: -e['value']['score'])[:3] if e['id'] in moments]
        drill, note = _drill(kind, prof) if cat == 'improvement' else (None, None)
        patterns.append({'id': f'pt-{kind}', 'kind': kind, 'category': cat, 'title': title,
                         'text': f"{count_text} {pointer(kind)}".strip(), 'count': len(items),
                         'halves': list(halves), 'examples': examples, 'drill': drill, 'drillNote': note})
    patterns = patterns[:MAX_PATTERNS]
    # training: from what kept happening (improvement patterns), then the most valuable improvement moments, then what
    # the team did well often enough to build on (a positive pattern); never from a low category score alone
    training = []
    sources = [p for p in patterns if p['category'] == 'improvement']
    seen_kinds = {p['kind'] for p in sources}
    for e in improvements:
        if e['kind'] not in seen_kinds:
            sources.append({'kind': e['kind'], 'title': ptitle(e['kind']), 'id': None})
            seen_kinds.add(e['kind'])
    for p in patterns:
        if p['category'] == 'positive' and p['kind'] not in seen_kinds:
            sources.append({'kind': p['kind'], 'title': p['title'], 'id': p['id'], 'buildOn': True})
            seen_kinds.add(p['kind'])
    for p in sources[:MAX_TRAINING]:
        drill, note = _drill(p['kind'], prof)
        training.append({'id': f"tr-{p['kind']}", 'title': p['title'], 'pattern': p.get('id'),
                         'objective': pointer(p['kind']), 'drill': drill, 'drillNote': note,
                         'buildOn': p.get('buildOn') or None})
    key_moments = sorted([e['id'] for e in strengths[:MAX_KEY//2]+improvements[:MAX_KEY//2]],
                         key=lambda i: moments[i]['time'])
    minutes = sum(float(p['end'])-float(p['start']) for p in data.periods)/60
    report = {
        'kind': KIND, 'version': 1, 'engine': {'version': ENGINE_VERSION, 'code': _code_sha(), 'analysis': akey, 'report': rkey},
        'match': {'matchId': data.meta.get('matchId'), 'video': data.meta.get('videoName'),
                  'periods': [{k: p.get(k) for k in ('index', 'name', 'start', 'end', 'attacksRight')} for p in data.periods],
                  'teams': {t: {'kit': kits.get(t), 'label': names.team_word(t)} for t in 'AB'}},
        'team': team, 'teamLabel': team_word, 'profile': prof,
        'summary': {'text': _summary(team_word, strengths, improvements, patterns, prof['level'], minutes)},
        'strengths': [e['id'] for e in strengths], 'improvements': [e['id'] for e in improvements],
        'keyMoments': key_moments, 'patterns': patterns, 'training': training,
        'moreMoments': [e['id'] for e in more if e['id'] in moments], 'moments': moments,
        'metrics': metrics(engine, team), 'coverage': coverage(engine, team, eps), 'goals': goals_section,
        'matchAnalysis': match_analysis,
        'labels': dict(_labels(data, moments), **{p: data.people[data.index_of[p]].get('display') or unnamed(data.people[data.index_of[p]])
                                                  for p in sorted(_people_named([goals_section, match_analysis], set()))
                                                  if p in data.index_of}),
        'counts': {'episodesAllTeams': len(eps_all), 'episodesTeam': len(eps), 'main': vcounts['passedGate'], 'more': len(more),
                   'strengths': len(strengths), 'improvements': len(improvements), 'patterns': len(patterns),
                   'coachingValue': vcounts},
        'runtime': timings | {'report': round(time.perf_counter()-t_report, 2), 'total': round(time.perf_counter()-started, 2)},
        'generated': time.strftime('%Y-%m-%dT%H:%M:%S')}
    return _jsonable(report)
