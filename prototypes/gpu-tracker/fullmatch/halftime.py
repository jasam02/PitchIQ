"""The halftime of a full match: where the first half ends, where the second begins, and which way team A attacks in the
first half. Everything that depends on the attacking direction reads it from here; nothing else changes.

The coach sets it on the match timeline (a marker, or two handles when the recording includes the break) and says which
way team A attacks in the first half; until then it is the match plan's break (the periods the match was processed in:
one marker at the first half's end when the gap between them is shorter than BREAK_MIN_S, as when the recording left
the break out; the break's two times when it is longer) and the direction the segments' goal ends voted for
(fullmatch/identities.attacking_directions). Source-video seconds throughout: the match clock is not the video's.

Saved per match in assembly/halftime.json:
    mode             'marker' (one transition time) or 'break' (first half end .. second half start, the interval between
                     them is HALFTIME)
    firstHalfEnd     s
    secondHalfStart  s (= firstHalfEnd in marker mode)
    teamAFirstHalf   'right' | 'left': where team A attacks in the first half (the second half is the opposite)
    confirmed        the coach saved it (False: the defaults)

What it changes: the periods used for directions (periods()), the HALFTIME interval (interval()), the per-sample period
of the key-moments data (apply_to_data()). What it never changes: positions (no coordinate is flipped; views that want
'attacking to the right' turn their own copy), identities, detections, the segments and the periods they were processed
in (index['periods'] stays the processing plan; the direction periods are a separate list). A halftime inside a
segment is fine: everything here is by time.

Hydration breaks (the drinks or cooling breaks of the newer competition rules: up to HYDRATION_MAX, each inside a half)
are saved with it:
    hydration        [[start, end], ...] source-video seconds, sorted, apart from each other and from the halftime
They come from the match's setup (the plan keeps them in the manifest, the assembly copies them into
index['hydration']) until the coach saves others on the halftime editor. Unlike the halftime break they are processed
like the rest of the match (the players keep their identities across the few minutes) and left out of every analysis:
the match state is HYDRATION_BREAK there (fullmatch/gamestate.py), the samples have no period (apply_to_data), trails
break at them. They never change the directions: the teams do not change ends.

The match clock (optional, the coach's):
    clock            {'t': s, 'minute': m}: at source-video second t it was the match's minute m (as a report gives it:
                     1-45 in the first half, 46-90 in the second). For a recording that joins a half in progress
                     (fullmatch/gamestate 'recording'), where the half's kick-off is not in the video; it anchors that
                     half's clock (clock_kick). The other half keeps its own kick-off. It changes no state, direction or
                     mask (not in fingerprint()): only the minutes shown.
"""
import hashlib
import json
import math
from pathlib import Path

FILE = 'halftime.json'
BREAK_MIN_S = 120.0       # a gap between the plan's halves this long is a recorded break; shorter, one marker
MODES = ('marker', 'break')
SIDES = ('left', 'right')
HYDRATION_MAX = 2         # hydration breaks a match can have (one in each half is usual)
HYDRATION_MIN_S = 30.0    # shorter is no break
HYDRATION_MAX_S = 600.0   # a drinks break is about three minutes; ten is the most this setting takes


def _clock(s):
    s = int(round(float(s)))
    return f'{s//3600}:{s//60 % 60:02d}:{s % 60:02d}' if s >= 3600 else f'{s//60}:{s % 60:02d}'


def _pairs(value):
    """[(start, end)] of the well-formed pairs in a stored list (finite, end after start), as stored."""
    out = []
    for item in value if isinstance(value, (list, tuple)) else []:
        try:
            a, b = float(item[0]), float(item[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if math.isfinite(a) and math.isfinite(b) and b > a:
            out.append((a, b))
    return out


def clean_hydration(value, spans, halftime=None):
    """[[start, end], ...] from a request's hydration breaks (None or [] for none), or ValueError with the reason: at most
    HYDRATION_MAX, each HYDRATION_MIN_S to HYDRATION_MAX_S long and inside one of the spans ([(start, end)]: the plan's
    periods, or the match range), none overlapping another or the halftime (t0, t1) (a marker's one time included)."""
    if value is None or value == '':
        return []
    if not isinstance(value, (list, tuple)):
        raise ValueError('hydration must be a list of [start, end] times in seconds.')
    if len(value) > HYDRATION_MAX:
        raise ValueError(f'A match can have at most {HYDRATION_MAX} hydration breaks.')
    out = []
    for item in value:
        try:
            a, b = (float(x) for x in item)
        except (TypeError, ValueError):
            raise ValueError('Each hydration break needs a start and an end in seconds.') from None
        if not (math.isfinite(a) and math.isfinite(b)) or b <= a:
            raise ValueError('A hydration break must end after it starts.')
        if not HYDRATION_MIN_S <= b-a <= HYDRATION_MAX_S:
            raise ValueError(f'A hydration break lasts {HYDRATION_MIN_S:.0f} seconds to {HYDRATION_MAX_S/60:.0f} minutes: '
                             f'{_clock(a)}-{_clock(b)} is {b-a:.0f} s.')
        if not any(float(lo) < a and b < float(hi) for lo, hi in spans):
            raise ValueError(f'The hydration break {_clock(a)}-{_clock(b)} must lie inside a half of the match.')
        if halftime is not None and a <= float(halftime[1]) and b >= float(halftime[0]):
            raise ValueError(f'The hydration break {_clock(a)}-{_clock(b)} cannot overlap the halftime.')
        out.append([round(a, 3), round(b, 3)])
    out.sort()
    for p, q in zip(out, out[1:]):
        if q[0] <= p[1]:
            raise ValueError(f'The hydration breaks {_clock(p[0])}-{_clock(p[1])} and {_clock(q[0])}-{_clock(q[1])} overlap.')
    return out


def match_range(index):
    periods = index.get('periods') or []
    if not periods:
        return None
    return float(periods[0]['start']), float(periods[-1]['end'])


def defaults(index):
    """The plan's halftime and the inferred first-half direction (see the module doc)."""
    periods = index.get('periods') or []
    rng = match_range(index)
    first_attacker = periods[0].get('attacksRight') if periods else None
    side = None if first_attacker not in ('A', 'B') else ('right' if first_attacker == 'A' else 'left')
    if len(periods) >= 2:
        end, start = float(periods[0]['end']), float(periods[1]['start'])
    elif rng:
        end = start = None
    else:
        end = start = None
    second = periods[1].get('attacksRight') if len(periods) >= 2 else None
    inferred = {'firstHalf': first_attacker, 'secondHalf': second,
                'agreement': [p.get('directionAgreement') for p in periods[:2]],
                'consistent': first_attacker in ('A', 'B') and second in ('A', 'B') and first_attacker != second}
    mode = 'break' if end is not None and start is not None and start-end >= BREAK_MIN_S else 'marker'
    if mode == 'marker' and end is not None:
        start = end           # a gap the recording left out (no frames in it): one transition time
    return {'mode': mode, 'firstHalfEnd': end, 'secondHalfStart': start, 'teamAFirstHalf': side, 'confirmed': False,
            'inferred': inferred, 'range': list(rng) if rng else None,
            'hydration': [list(p) for p in sorted(_pairs(index.get('hydration')))][:HYDRATION_MAX]}


def load(folder, index):
    """The match's halftime: the saved one over the defaults."""
    out = defaults(index)
    try:
        saved = json.loads((Path(folder)/'assembly'/FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, dict):
        for k in ('mode', 'firstHalfEnd', 'secondHalfStart', 'teamAFirstHalf', 'confirmed', 'at', 'hydration', 'clock'):
            if k in saved:
                out[k] = saved[k]
    return out


def clean(index, body):
    """Validated settings from a request body, or ValueError with the reason."""
    rng = match_range(index)
    if rng is None:
        raise ValueError('This match has no periods.')
    mode = body.get('mode', 'marker')
    if mode not in MODES:
        raise ValueError('mode must be marker or break.')
    try:
        end = float(body['firstHalfEnd'])
        start = float(body['secondHalfStart']) if mode == 'break' else end
    except (KeyError, TypeError, ValueError):
        raise ValueError('firstHalfEnd (and secondHalfStart for a break) must be times in seconds.') from None
    lo, hi = rng
    if not (lo < end < hi) or not (lo < start < hi):
        raise ValueError(f'Halftime must lie inside the match ({lo:.0f}-{hi:.0f} s of the video).')
    if start < end:
        raise ValueError('The second half cannot start before the first half ends.')
    side = body.get('teamAFirstHalf')
    if side not in SIDES:
        raise ValueError('teamAFirstHalf must be left or right.')
    out = {'mode': mode, 'firstHalfEnd': round(end, 3), 'secondHalfStart': round(start, 3), 'teamAFirstHalf': side,
           'confirmed': True}
    if 'hydration' in body:            # the editor's; a request without them keeps the plan's (load)
        out['hydration'] = clean_hydration(body.get('hydration'), [rng], (end, start))
    clock = clean_clock(body.get('clock'), rng, (end, start))
    if clock is not None:
        out['clock'] = clock
    return out


def clean_clock(value, rng, half):
    """The coach's match clock {'t', 'minute'} (see the module doc) validated, None when not given; ValueError with the
    reason."""
    if value in (None, {}, ''):
        return None
    try:
        t, minute = float(value['t']), int(value['minute'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('The match clock needs a time and a minute.') from None
    if not (math.isfinite(t) and rng[0] <= t <= rng[1]):
        raise ValueError(f'The match clock time must lie inside the match ({_clock(rng[0])}-{_clock(rng[1])} of the video).')
    second = t >= half[1]
    lo, hi = (46, 150) if second else (1, 75)
    if not lo <= minute <= hi:
        raise ValueError(f"The match minute at {_clock(t)} must be {lo}-{hi} ({'second' if second else 'first'} half).")
    if half[0] < t < half[1]:
        raise ValueError('The match clock cannot be set inside the halftime break.')
    return {'t': round(t, 3), 'minute': minute}


def clock_kick(settings, period, start, end):
    """Where period `period` (0 first half, 1 second) [start, end] would have kicked off by the coach's clock: the
    clock's time less the minutes played by then (the middle of its minute), or None when the clock is not set in it."""
    c = (settings or {}).get('clock')
    if not isinstance(c, dict) or period > 1:
        return None
    try:
        t, minute = float(c['t']), int(c['minute'])
    except (KeyError, TypeError, ValueError):
        return None
    if not start-1e-6 <= t <= end+1e-6:
        return None
    return t-((minute-1-45*period)*60+30)


def save(folder, settings):
    from . import manifest as mf
    mf.write_json(Path(folder)/'assembly'/FILE, dict(settings, at=mf.now()))


def reset(folder):
    try:
        (Path(folder)/'assembly'/FILE).unlink()
    except OSError:
        pass


def interval(settings):
    """(t0, t1) of HALFTIME (empty in marker mode: t0 == t1), or None when the match has no halftime."""
    end, start = settings.get('firstHalfEnd'), settings.get('secondHalfStart')
    if end is None or start is None:
        return None
    return float(end), float(start)


def hydration(settings):
    """The hydration breaks in force, [(t0, t1)]: sorted, apart from each other and from the halftime (a break the
    halftime was moved onto is left out), at most HYDRATION_MAX."""
    half = interval(settings)
    out = []
    for a, b in sorted(_pairs(settings.get('hydration'))):
        if half is not None and a <= half[1] and b >= half[0]:
            continue
        if out and a <= out[-1][1]:
            continue
        out.append((a, b))
    return out[:HYDRATION_MAX]


def periods(index, settings):
    """The periods for directions: [{'index', 'name', 'start', 'end', 'attacksRight', 'defendsLeft'}] - the first half
    from the match's start to firstHalfEnd, the second from secondHalfStart to the end (later periods of the plan, extra
    time, kept with their own directions). Without a halftime, the plan's periods with the first-half direction."""
    plan = index.get('periods') or []
    rng = match_range(index)
    if rng is None:
        return []
    side = settings.get('teamAFirstHalf')
    first = None if side not in SIDES else ('A' if side == 'right' else 'B')
    second = None if first is None else ('B' if first == 'A' else 'A')
    half = interval(settings)
    if half is None:
        return [dict(p, attacksRight=first, defendsLeft=first) for p in plan]
    end_regular = float(plan[1]['end']) if len(plan) >= 2 else rng[1]
    out = [{'index': 0, 'name': 'first half', 'start': rng[0], 'end': half[0], 'attacksRight': first, 'defendsLeft': first},
           {'index': 1, 'name': 'second half', 'start': half[1], 'end': end_regular, 'attacksRight': second,
            'defendsLeft': second}]
    for p in plan[2:]:
        out.append(dict(p, index=len(out)))
    return out


def direction_settings(index, settings):
    """team_shape's direction setting: {'A': side team A attacks in the first half... as team_shape names it (the side it
    DEFENDS: team_shape.clean_settings 'A' = left|right goal), 'switchAt': second half start}."""
    side = settings.get('teamAFirstHalf')
    half = interval(settings)
    if side not in SIDES:
        return {'A': None, 'switchAt': None}
    defends = 'left' if side == 'right' else 'right'
    return {'A': defends, 'switchAt': None if half is None else float(half[1])}


def fingerprint(settings):
    keys = ('mode', 'firstHalfEnd', 'secondHalfStart', 'teamAFirstHalf')
    key = {k: settings.get(k) for k in keys}
    breaks = hydration(settings)
    if breaks:                   # only then: a match without hydration breaks keeps every cache it had
        key['hydration'] = [[round(a, 3), round(b, 3)] for a, b in breaks]
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def apply_to_data(data, index, settings):
    """In place: a MatchData's per-sample period and its periods from the halftime (the key-moments engine reads the
    attacking direction from them): samples inside the HALFTIME interval and the hydration breaks get period -1 (no
    direction)."""
    import numpy as np
    plist = periods(index, settings)
    if not plist:
        return data
    t = data.t
    period = np.full(len(t), -1, np.int8)
    for p in plist:
        period[(t >= float(p['start'])-1e-6) & (t <= float(p['end'])+1e-6)] = int(p['index'])
    half = interval(settings)
    if half is not None and half[1] > half[0]:
        period[(t > half[0]) & (t < half[1])] = -1
    for a, b in hydration(settings):
        period[(t > a) & (t < b)] = -1
    data.period = period
    data.periods = [{'index': p['index'], 'start': p['start'], 'end': p['end'], 'name': p.get('name'),
                     'attacksRight': p.get('attacksRight')} for p in plist]
    data.meta = dict(data.meta, periods=data.periods, halftime=fingerprint(settings))
    data.clock_kicks = {k: q for k, p in enumerate(plist)
                        if (q := clock_kick(settings, k, float(p['start']), float(p['end']))) is not None}
    return data
