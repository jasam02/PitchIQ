"""The event record shared by every detector of the event layer (soccer/events/__init__.py), and the match clock.

An event is a plain dict (it goes to the page as JSON):
    id          '<type>-<n>': unique in the analysis, numbered in time order per type (stable while the input is)
    type        'shot' | 'corner' | 'pass' | 'offside' (a key pass, an assist or an important pass is a pass with
                that role in 'roles')
    t           source-video seconds of the moment (the strike, the corner kick, the pass, the offside pass)
    clock       the match clock at t: {'period': 0 / 1 / ..., 'minute': the Opta-style minute (an event 12:34 into the
                match is in the 13th), 'text': 'mm:ss', 'added': minutes of stoppage time or 0}, None when the halves are
                not known
    team        'A' | 'B' (whose event: the shooter's team, the corner's attacking team, the passer's team, the team
                caught offside)
    players     {'role': {'pid', 'id', 'label'}} (shooter, passer, receiver, keeper, taker, offside player) where known
    x, y        pitch metres of the place (x along the length, y across), None when not placed
    confidence  0..1, how sure the detector is that the event happened as described; 'level' says it in words
    outcome     the type's own outcome (a shot: goal / saved / off_target / blocked / unclassified)
    related     ids of linked events (a shot's key pass or assist, a corner's shots, a shot's corner, a rebound's first
                shot)
    frames      [first, last] frame numbers of the source video the event spans
    window      the clip to watch it: {'t0', 't1', 'key'}
    evidence    plain-language reasons it was accepted; 'debug' the measured values (for the debug output, not the page)
"""
import math

LEVELS = ((.75, 'high'), (.5, 'medium'), (0.0, 'low'))


def level(conf):
    for lo, name in LEVELS:
        if conf >= lo:
            return name
    return 'low'


def num(v, nd=2):
    return None if v is None or not isinstance(v, (int, float)) or not math.isfinite(float(v)) else round(float(v), nd)


def kickoffs(data, state=None):
    """{period index: source-video second the period's play started}: the coach's match clock where set
    (fullmatch/halftime clock_kick, data.clock_kicks), else the match state's period-start kick-off when it is within
    120 s of the period's start, else the period's start; None for a period the recording joined in progress (the
    state's 'recording'): its minutes are not known."""
    out = {}
    coach = getattr(data, 'clock_kicks', None) or {}
    joined = set(((state or {}).get('recording') or {}).get('joinedInProgress') or [])
    evs = [e for e in ((state or {}).get('events') or []) if e.get('type') == 'KICK_OFF' and e.get('status') != 'removed']
    for k, p in enumerate(data.periods or []):
        try:
            s = float(p['start'])
        except (KeyError, TypeError, ValueError):
            continue
        ko = [float(e['t']) for e in evs if e.get('periodStart') and abs(float(e['t'])-s) <= 120.0]
        out[k] = coach[k] if k in coach else (min(ko, key=lambda v: abs(v-s)) if ko else None if k in joined else s)
    return out


def clock(t, data, kick):
    """The match clock at source-video second t (see the module doc), or None outside the halves."""
    for k, p in enumerate(data.periods or []):
        try:
            s, e = float(p['start']), float(p['end'])
        except (KeyError, TypeError, ValueError):
            continue
        if not s <= t < e:
            continue
        if k in kick and kick[k] is None:
            return None                   # joined in progress, no match clock set: the minute is not known
        base, nominal = (45*k, 45) if k < 2 else (90+15*(k-2), 15)
        el = max(0.0, t-kick.get(k, s))
        minute_in = int(el//60)
        added = max(0, minute_in-nominal+1) if minute_in >= nominal else 0
        minute = base+min(minute_in+1, nominal)
        total = base*60+el
        return {'period': k, 'minute': minute, 'added': added, 'text': f'{int(total//60):02d}:{int(total % 60):02d}'}
    return None


def window(t, before=6.0, after=4.0, key=None):
    k = float(t if key is None else key)
    return {'t0': round(max(0.0, k-before), 2), 't1': round(k+after, 2), 'key': round(k, 2)}


def person(data, pid):
    """{'pid', 'id', 'label'} of person pid of the MatchData, or None."""
    if pid is None:
        return None
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    if not 0 <= pid < len(data.people):
        return None
    p = data.people[pid]
    return {'pid': pid, 'id': p.get('id'), 'label': p.get('display') or None}


def number(events):
    """Give every event its id, '<type>-<n>' in time order per type (in place); returns the list."""
    counters = {}
    for e in sorted(events, key=lambda e: (e['t'], e['type'])):
        n = counters.get(e['type'], 0)+1
        counters[e['type']] = n
        e['id'] = f"{e['type']}-{n:03d}"
    return events
