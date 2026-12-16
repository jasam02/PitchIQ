"""The match figures the PDF prints, worked out exactly as the Match stats board works them out (matchstats.js and
attacking.js tally(), possession_stats.js), so a number in the report is the number on the page.

A figure that could not be determined is None and is not printed: an unknown is never shown as 0. The rules copied:
- shots: a goal always counts, a likely shot unless the coach marked it 'not', a possible shot only when marked 'shot'
  (attacking.js counted); on target = goal or saved; xG is the sum over the counted shots that have one;
- possession: the estimate's whole-number shares of the match, only when the estimate is not 'insufficient';
- formations by phase: the label, with its confidence (clear / likely / rough / ambiguous) and whether its place on the
  pitch was measured; the report draws one only when it is clear or likely (a rough or ambiguous one is named, not drawn);
- the back line's median height, flagged when it was measured less than half of the time (LINE_LOW);
- the average width and length only with enough of the team in view (teamshape.js avgEnough: 10% of the range and five
  minutes of reliable time, half the range when shorter);
- a goal's minute as the board writes it (minuteText, with the coach's match clock and the halves the recording joined
  in progress).
"""
import math

ON_TARGET = ('goal', 'saved')
CHANNELS = ('left', 'centre', 'right')
AVG_MIN_SHARE, AVG_MIN_S = .10, 300.0
LINE_LOW = .5
LEVEL_TEXT = {'solid': 'solid estimate', 'rough': 'rough estimate', 'very rough': 'very rough estimate'}


def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ---------------------------------------------------------------- attacking (attacking.js)
def shot_key(shot):
    return f"{float(shot['t']):.2f}|{shot['team']}"


def read_checks(raw):
    """The coach's shot checks of an answer: {key: 'shot' | 'not'}, anything else dropped."""
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if v in ('shot', 'not')}


def counted(shot, checks):
    c = (checks or {}).get(shot_key(shot))
    if shot.get('tier') == 'goal':
        return True
    if shot.get('tier') == 'likely':
        return c != 'not'
    return c == 'shot'


def in_range(item, rng):
    return rng is None or (finite(item.get('t')) and rng[0] <= item['t'] < rng[1])


def tally(analysis, rng=None, checks=None):
    """{A: {...}, B: {...}}: attacking.js tally() of the items in the range (seconds [t0, t1)) with the checks."""
    a = analysis or {}
    shots_all = [s for s in (a.get('shots') or []) if isinstance(s, dict) and finite(s.get('t'))]
    counted_keys = {shot_key(s) for s in shots_all if in_range(s, rng) and counted(s, checks)}
    out = {}
    for team in ('A', 'B'):
        mine = [s for s in shots_all if s.get('team') == team and in_range(s, rng)]
        shots = [s for s in mine if counted(s, checks)]
        corners = [c for c in (a.get('corners') or []) if isinstance(c, dict) and c.get('team') == team and in_range(c, rng)]
        entries = [e for e in (a.get('entries') or []) if isinstance(e, dict) and e.get('team') == team and in_range(e, rng)]

        def zone(z):
            sel = [e for e in entries if e.get('zone') == z]
            row = {'total': len(sel), 'kept': sum(1 for e in sel if e.get('kept'))}
            for ch in CHANNELS:
                row[ch] = sum(1 for e in sel if e.get('channel') == ch)
            return row
        on = sum(1 for s in shots if s.get('outcome') in ON_TARGET)
        off = sum(1 for s in shots if s.get('outcome') == 'off_target')
        blocked = sum(1 for s in shots if s.get('outcome') == 'blocked')
        xgs = [float(s['xg']) for s in shots if finite(s.get('xg'))]
        passes = [p for p in (a.get('keyPasses') or []) if isinstance(p, dict) and p.get('team') == team
                  and finite(p.get('shotT')) and f"{float(p['shotT']):.2f}|{team}" in counted_keys]
        outcomes = {}
        for c in corners:
            outcomes[c.get('outcome')] = outcomes.get(c.get('outcome'), 0)+1
        offs = [o for o in (a.get('offsides') or []) if isinstance(o, dict) and o.get('team') == team and in_range(o, rng)]
        out[team] = {
            'toCheck': sum(1 for s in mine if s.get('tier') == 'possible' and not (checks or {}).get(shot_key(s))),
            'shots': len(shots), 'goals': sum(1 for s in shots if s.get('outcome') == 'goal'),
            'onTarget': on, 'offTarget': off, 'blocked': blocked, 'unclear': len(shots)-on-off-blocked,
            'xg': sum(xgs) if xgs else None, 'xgShots': len(xgs),
            'accuracy': on/len(shots) if shots else None,
            'keyPasses': sum(1 for p in passes if 'key_pass' in (p.get('roles') or [])),
            'assists': sum(1 for p in passes if 'assist' in (p.get('roles') or [])),
            'inBox': sum(1 for s in shots if s.get('inBox')), 'setPieces': sum(1 for s in shots if s.get('setPiece')),
            'corners': len(corners), 'cornerOutcomes': outcomes,
            'offsides': sum(1 for o in offs if o.get('status') == 'confirmed'),
            'third': zone('third'), 'box': zone('box'),
            'shotList': sorted(shots, key=lambda s: s['t'])}
    return out


# ---------------------------------------------------------------- possession (possession_stats.js / matchstats.js)
def possession(answer, rng=None):
    """{A, B, neither (whole percent), level, resolved, live} of the match (or of one half when rng names its t0), or None
    when there is no usable estimate."""
    if not isinstance(answer, dict) or answer.get('state') != 'ready':
        return None
    est = answer.get('estimate') or {}
    block = est.get('match')
    if rng is not None:
        block = next((h for h in (est.get('halves') or []) if finite(h.get('t0')) and abs(h['t0']-rng[0]) < 1), None)
    s = (block or {}).get('shares') or {}
    whole, pct = s.get('whole') or {}, s.get('percent') or {}
    if s.get('insufficient') is not False and s.get('insufficient') is not None:
        return None
    if not all(finite(whole.get(k)) and finite(pct.get(k)) for k in ('A', 'B', 'neither')):
        return None
    return {'A': int(whole['A']), 'B': int(whole['B']), 'neither': int(whole['neither']), 'percent': dict(pct),
            'level': s.get('level'), 'levelText': LEVEL_TEXT.get(s.get('level'), 'estimate'),
            'resolved': s.get('resolved'), 'live': s.get('live')}


def territory(answer):
    """{team: {'defensive', 'middle', 'attacking'} shares of the team's own possession time} when the estimate has it."""
    if not isinstance(answer, dict) or answer.get('state') != 'ready':
        return None
    terr = ((answer.get('estimate') or {}).get('match') or {}).get('territory')
    if not isinstance(terr, dict):
        return None
    out = {}
    for team in ('A', 'B'):
        secs = (terr.get(team) or {}).get('seconds') or {}
        total = sum(v for v in secs.values() if finite(v))
        if total > 0:
            out[team] = {k: float(v)/total for k, v in secs.items() if finite(v)}
    return out or None


def turnovers(answer):
    """{team: {'total', 'attacking'}} of the balls each team won, when the estimate has them and its directions."""
    if not isinstance(answer, dict) or answer.get('state') != 'ready':
        return None
    est = answer.get('estimate') or {}
    won = (((est.get('match') or {}).get('turnovers') or {}).get('won')) or {}
    if est.get('directions') is False or not (won.get('A') and won.get('B')):
        return None
    return {t: {'total': int(won[t].get('total') or 0), 'attacking': int(won[t].get('attacking') or 0)} for t in ('A', 'B')}


# ---------------------------------------------------------------- team shape (matchstats.js renderShape)
def avg_enough(agg, rng):
    if not isinstance(agg, dict) or not finite(agg.get('mean')):
        return False
    length = max(0.0, float(rng['t1'])-float(rng['t0'])) if isinstance(rng, dict) and finite(rng.get('t0')) and finite(rng.get('t1')) else 0.0
    secs = agg['reliableSeconds'] if finite(agg.get('reliableSeconds')) else (agg.get('reliableShare') or 0)*length
    return (agg.get('reliableShare') or 0) >= AVG_MIN_SHARE and secs >= min(AVG_MIN_S, length/2)


def shape(report):
    """The team-shape figures of one team: {'phases': {'attack'|'defence': phase}, 'line': {median, low, share},
    'width', 'length'} with None for what is unknown, or None when there is no report."""
    if not isinstance(report, dict) or report.get('error'):
        return None
    ph = ((report.get('formation') or {}).get('phases')) or {}
    phases = {}
    for key in ('attack', 'defence'):
        x = ph.get(key) if ph.get('available') else None
        if isinstance(x, dict) and x.get('formation'):
            phases[key] = {'formation': x['formation'], 'confidence': x.get('confidence'), 'alternative': x.get('alternative'),
                           'placed': bool(x.get('placed')), 'roles': x.get('roles') or [], 'lines': x.get('lines') or [],
                           'numbers': x.get('numbers') or {}, 'seconds': x.get('seconds'), 'fullViewShare': x.get('fullViewShare'),
                           'drawable': x.get('confidence') in ('clear', 'likely') and bool(x.get('roles'))}
    ls = (report.get('line') or {}).get('summary') or {}
    line = None
    if isinstance(ls.get('height'), dict) and finite(ls['height'].get('median')):
        share = ls.get('measuredShare')
        line = {'median': float(ls['height']['median']), 'share': share if finite(share) else None,
                'low': finite(share) and share < LINE_LOW}
    wd = report.get('widthDepth') or {}
    rng = report.get('range') or {}
    width = wd['width']['mean'] if avg_enough(wd.get('width'), rng) else None
    length = wd['depth']['mean'] if avg_enough(wd.get('depth'), rng) else None
    return {'phases': phases, 'line': line, 'width': width, 'length': length,
            'reliableShare': (report.get('coverage') or {}).get('reliableShare')}


def formation_text(phase):
    """'4-3-3', '4-3-3 (likely)', '4-4-2 or 4-3-3' (ambiguous), or None."""
    if not phase:
        return None
    if phase.get('confidence') == 'ambiguous' and phase.get('alternative'):
        return f"{phase['formation']} or {phase['alternative']}"
    if phase.get('confidence') in ('clear', None):
        return phase['formation']
    return f"{phase['formation']} ({phase['confidence']})"


# ---------------------------------------------------------------- the match clock (matchstats.js)
def clock_halves(halves, clock=None, recording=None):
    joined = (recording or {}).get('joinedInProgress') or []
    out = []
    for k, h in enumerate(halves or []):
        q = dict(h)
        if k < 2 and isinstance(clock, dict) and finite(clock.get('t')) and finite(clock.get('minute')) \
                and h['t0']-1e-6 <= clock['t'] <= h['t1']+1e-6:
            q['kick'] = clock['t']-((clock['minute']-1-45*k)*60+30)
        elif k in joined:
            q['unknown'] = True
        out.append(q)
    return out


def halves_of(possession_answer=None, attacking_answer=None, intel=None):
    """The match's halves as the board takes them: the possession estimate's, else attacking play's, else the match
    state's halftime; with the coach's match clock."""
    def pick(lst):
        return [{'name': str(h.get('name') or ('second half' if k else 'first half')), 't0': float(h['t0']), 't1': float(h['t1'])}
                for k, h in enumerate(lst or []) if isinstance(h, dict) and finite(h.get('t0')) and finite(h.get('t1')) and h['t1'] > h['t0']]
    out = []
    if isinstance(possession_answer, dict) and possession_answer.get('state') == 'ready':
        out = pick((possession_answer.get('estimate') or {}).get('halves'))
    if not out and isinstance(attacking_answer, dict) and attacking_answer.get('state') == 'ready':
        out = pick((attacking_answer.get('analysis') or {}).get('halves'))
    ht = (intel or {}).get('halftime') or {}
    if not out and finite(ht.get('firstHalfEnd')) and finite(ht.get('secondHalfStart')) and isinstance(ht.get('range'), list) \
            and len(ht['range']) == 2 and all(finite(v) for v in ht['range']):
        out = [{'name': 'first half', 't0': float(ht['range'][0]), 't1': float(ht['firstHalfEnd'])},
               {'name': 'second half', 't0': float(ht['secondHalfStart']), 't1': float(ht['range'][1])}]
    return clock_halves(out, ht.get('clock'), (intel or {}).get('recording'))


def minute_text(t, halves, start=None):
    """17' in the first half, 59' in the second (from 45'), 45+2' after a half's 45 minutes; '25:39 (video)' in a half the
    recording joined in progress without a match clock (matchstats.js minuteText)."""
    if not finite(t):
        return ''
    k = -1
    for i, h in enumerate(halves or []):
        if t >= h['t0']-1:
            k = i
    if k >= 0 and halves[k].get('unknown') and not finite(halves[k].get('kick')):
        s = max(0, int(math.floor(t)))
        h, m, sec = s//3600, (s//60) % 60, s % 60
        return f"{h}:{m:02d}:{sec:02d} (video)" if h else f"{m}:{sec:02d} (video)"
    base = (halves[k]['kick'] if finite(halves[k].get('kick')) else halves[k]['t0']) if k >= 0 else (start if finite(start) else 0.0)
    first = 45*k if k > 0 else 0
    m = int(math.floor(max(0.0, t-base)/60))+1
    if k >= 0 and len(halves) == 2 and m > 45:
        return f"{first+45}+{m-45}'"
    return f"{first+m}'"


def video_clock(t):
    """mm:ss of source time, the minutes running past 59 (the transport's clock)."""
    t = max(0, int(round(float(t))))
    return f'{t//60:02d}:{t % 60:02d}'


def goals_of(intel):
    """The match state's goals that have a team, in time order: [{t, team, id, confidence, source}]."""
    events = (intel or {}).get('events') or []
    out = [{'t': float(e['t']), 'team': e['team'], 'id': str(e.get('id')), 'confidence': e.get('confidence'),
            'source': e.get('source')}
           for e in events if isinstance(e, dict) and e.get('type') == 'GOAL' and e.get('team') in ('A', 'B')
           and finite(e.get('t')) and e.get('status') != 'removed']
    return sorted(out, key=lambda g: g['t'])
