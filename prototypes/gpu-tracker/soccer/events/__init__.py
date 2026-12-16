"""The event layer: a whole match's shots (each with its outcome and PitchIQ's estimated xG), corners (taken and
awarded; short, quick, consecutive), key passes and assists, important passes and offsides, as unified event records
(model.py) and as the lists and statistics the Attacking page shows (soccer/attacking.analyse merges them).

Nothing is detected or tracked again: everything is read from the frame table (the ball at the full frame rate and the
people near it), the MatchData, the key-moments engine's action layer and the match state, as soccer/attacking.py.

Modules: frames (the seen ball, its fitted velocity, touches, the people near it), restarts (the ball placed still and
kicked), shots (attempts and their outcome: shots.RULES), chance (the place, the situation, the xG), corners, passes
(key passes, assists, important passes), offside, model (the record, the clock).

Robust to: gaps in the tracking (an unseen strike is traced back from where the ball reappeared; a pass needs its
reception seen or inferred from two team-mates' tracks), false balls (frames.ball_islands and the tracker-jump guard),
identity switches (the striker or passer is the person nearest the ball at that frame, whatever track they are on;
named only when the track is one of the match's people), camera cuts and replays (the state's NON_MATCH_FOOTAGE, and
shots.replays drops a repeat of the same attempt the state missed), halftime (each period's directions), segments
(the frame table is the stitched match).

Counting. A shot is counted when the detector accepted it ('likely' or 'goal' tier); 'possible' shots are listed for
the coach to check (fullmatch/attacking.py keeps the checks) and counted only once marked a shot. Every counted shot
has one outcome: goal, saved (on target), off target, blocked, or unclassified when nothing showed which, so
total = on target + off target + blocked + unclassified (goals are on target). Shot accuracy is shown as on target /
all shots (ACCURACY); on target / (all shots - blocked) is given beside it ('accuracyExBlocked').
"""
import math
import re

import numpy as np

from soccer import xg as xgm
from . import chance as ch, corners as co, frames as fr, model as md, offside as of, passes as ps, restarts as rs
from . import shots as sh

VERSION = '2'
TEAMS = ('A', 'B')
BOX_DEPTH, BOX_HALF = 16.5, 20.16
CORNER_SHOT_S = 10.0          # a shot of the corner's team this soon after its kick came from the corner
OUTCOME_PAGE = {'goal': 'goal', 'saved': 'saved', 'off_target': 'off_target', 'blocked': 'blocked',
                'unclassified': 'unclear'}
ACCURACY = 'onTarget / shots'
PEN_MARK_M = 11.0             # law 1: the penalty mark, 11 m from the goal line
GOAL_END = re.compile(r'(?:in the|a penalty at the) (left|right) goal')
PENALTY_AT = re.compile(r'a penalty at the (left|right) goal')
EVIDENCE_TEXT = {'goal': 'the match state has the goal',
                 'keeper': 'the defending keeper reached the ball right after it',
                 'goal_line': 'the ball went on to the goal line',
                 'restart': 'a goal kick or a corner followed at that end',
                 'block': 'a defender stopped it straight after the strike'}


def evidence_text(codes):
    bits = [EVIDENCE_TEXT[c] for c in codes or [] if c in EVIDENCE_TEXT]
    text = '; '.join(bits)
    return (text[:1].upper()+text[1:]+'.') if text else ''


def _r(v, nd=2):
    return md.num(v, nd)


def _clean(v):
    """The value with every non-finite float replaced by None (the cache is strict JSON)."""
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (np.floating,)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def _depth_lat(engine, data, team, x, y, t, gx):
    s = data.sample_at(t)
    ctx = engine.ctx.get(team)
    if ctx is not None and ctx.dir[s] != 0:
        return float(ctx.depth(x, s)), float(ctx.lateral(y, s))
    return float(data.length)-abs(gx-x), None


def _frames(F, t0, t1):
    """[first, last] frame numbers of the source video between t0 and t1 (the table's 'frame' column)."""
    fr_col = F.T.get('frame')
    if fr_col is None:
        return None
    a, b = F.frame(t0), F.frame(t1)
    try:
        return [int(fr_col[a]), int(fr_col[b])]
    except (IndexError, TypeError, ValueError):
        return None


def _struck(F, r):
    """Shot row r placed where it was struck: an unseen strike (shots.strike_place) moves back along the ball's line;
    one whose place is not known keeps the seen place with 'placeUnknown' (no place, distance or xG shown)."""
    s = r.get('strike')
    if not s:
        return r
    if s.get('x') is None:
        return dict(r, placeUnknown=True)
    return dict(r, x=round(float(s['x']), 2), y=round(float(s['y']), 2), i=F.frame(float(s['t'])))


def _place_note(text, r):
    s = r.get('strike')
    if not s:
        return text
    note = ('The strike was not seen and where it was struck is not known.' if r.get('placeUnknown') else
            'The strike was not seen: placed where the ball was on its line back '
            + ('when the shooter was there.' if s.get('how') == 'line' else 'before it was lost.'))
    return f'{text} {note}' if text else note


def _shot_record(F, data, engine, kick, r, c, counted):
    t, team, gx = float(r['t']), r['team'], float(r['gx'])
    L, W = float(data.length), float(data.width)
    depth, lat = _depth_lat(engine, data, team, float(r['x']), float(r['y']), t, gx)
    in_box = abs(gx-float(r['x'])) <= BOX_DEPTH and abs(float(r['y'])-W/2) <= BOX_HALF
    unknown = bool(r.get('placeUnknown'))
    if unknown:
        depth = lat = in_box = None
    att = (r.get('kicker') or {}).get('att') or {}
    shooter = md.person(data, att.get('pid')) if att.get('pid') is not None and att.get('pid') >= 0 else None
    oc = r.get('outcome') or 'unclassified'
    tier = 'goal' if oc == 'goal' else ('likely' if counted else 'possible')
    sp = c.get('how') if c and c.get('how') in ('penalty', 'free_kick') else None
    return {'type': 'shot', 't': round(t, 2), 'clock': md.clock(t, data, kick), 'team': team,
            'goal': 'R' if gx > L/2 else 'L', 'x': None if unknown else _r(r['x'], 1),
            'y': None if unknown else _r(r['y'], 1), 'depth': _r(depth, 1),
            'lateral': _r(lat, 1), 'dist': c.get('dist') if c else None, 'angle': c.get('angle') if c else None,
            'inBox': None if unknown else bool(in_box), 'speed': _r(r.get('speed'), 1), 'tier': tier, 'counted': bool(counted),
            'outcome': OUTCOME_PAGE.get(oc, 'unclear'), 'outcomeWhy': r.get('outcomeWhy'), 'setPiece': sp,
            'shooter': shooter, 'players': {'shooter': shooter} if shooter else {},
            'confidence': _r(r.get('conf'), 2), 'level': md.level(float(r.get('conf') or 0.0)),
            'evidence': _place_note(evidence_text(r.get('evidence')), r), 'evidenceCodes': list(r.get('evidence') or []),
            'xg': c.get('xg') if c else None,
            'xgModel': c.get('xgModel') if c else None, 'how': c.get('how') if c else None,
            'situation': c.get('situation') if c else None, 'kind': r.get('kind'),
            'frames': _frames(F, t-.5, t+1.5), 'window': md.window(t), 'related': [], 'service': None}


def _unseen_goals(F, data, engine, kick, S, acc):
    """Shot records for the match state's goals that no counted shot carries: the strike was not seen (the ball not
    tracked through it, e.g. a penalty filmed close up), yet a goal is a shot on target (the earlier Attacking analysis
    listed these too). A penalty (the state's evidence: the players' law-14 layout) is placed at its mark with the
    penalty xG; any other goal has no place and no xG."""
    covered = {round(float(r['goalOwn']), 2) for r in acc if r.get('goalOwn') is not None}
    L, W = float(data.length), float(data.width)
    out = []
    for e in S.events:
        if e.get('type') != 'GOAL' or e.get('team') not in TEAMS or round(float(e['t']), 2) in covered:
            continue
        tg = float(e['t'])
        t, team = tg-1.0, e['team']
        text = ' '.join(str(x) for x in e.get('evidence') or [])
        end, pen = GOAL_END.search(text), PENALTY_AT.search(text)
        rec = {'type': 'shot', 't': round(t, 2), 'clock': md.clock(t, data, kick), 'team': team,
               'goal': None if end is None else ('L' if end.group(1) == 'left' else 'R'),
               'x': None, 'y': None, 'depth': None, 'lateral': None, 'dist': None, 'angle': None, 'inBox': None,
               'speed': None, 'tier': 'goal', 'counted': True, 'outcome': 'goal',
               'outcomeWhy': 'the match state has the goal; the strike was not seen', 'setPiece': None,
               'shooter': None, 'players': {}, 'confidence': .9, 'level': md.level(.9),
               'evidence': 'The match state has the goal; the strike itself was not seen.', 'evidenceCodes': ['goal'],
               'xg': None, 'xgModel': None, 'xgTier': None, 'xgContext': None, 'how': None, 'situation': None,
               'kind': 'unseen_goal', 'frames': _frames(F, t-7.0, tg+2.0), 'window': md.window(t, before=7.0, after=3.0),
               'related': [], 'service': {'kind': None, 'why': 'the strike was not seen'}, 'goalTime': round(tg, 2)}
        if pen is not None:
            gx = 0.0 if pen.group(1) == 'left' else L
            x, y = (gx+PEN_MARK_M if gx < L/2 else gx-PEN_MARK_M), W/2
            depth, lat = _depth_lat(engine, data, team, x, y, t, gx)
            dist, angle = xgm.geometry(x, y, gx, W)
            pred = xgm.predict({}, penalty=True)
            rec.update(x=_r(x, 1), y=_r(y, 1), depth=_r(depth, 1), lateral=_r(lat, 1), dist=round(dist, 1),
                       angle=round(math.degrees(angle), 1), inBox=True, setPiece='penalty', how='penalty',
                       xg=pred['xg'], xgModel=pred['model'], xgTier=pred['tier'],
                       evidence='The match state has the goal from a penalty; the kick itself was not seen.')
        out.append(rec)
    return out


def analyse(T, data, engine, state, debug=False):
    """The match's events (see the module doc): {'version', 'shots', 'possibleShots', 'corners', 'keyPasses',
    'importantPasses' {A, B}, 'offsides', 'events' (every record, time order), 'summary' {A, B}, 'players', 'xgModel',
    'accuracy', 'notes'} and, with debug, 'debug' (every shot candidate and corner group with its decision)."""
    F = fr.Frames(T, data)
    S = sh.State(state)
    still = rs.still_spells(F)
    acc, pos, rows = sh.detect(F, S, still)
    W = float(data.width)
    kick = md.kickoffs(data, state)
    p_acc, p_pos = [_struck(F, r) for r in acc], [_struck(F, r) for r in pos]
    c_acc = [ch.chance(F, still, r, W) for r in p_acc]
    c_pos = [ch.chance(F, still, r, W) for r in p_pos]
    shots = [_shot_record(F, data, engine, kick, r, c, True) for r, c in zip(p_acc, c_acc)]
    possible = [_shot_record(F, data, engine, kick, r, c, False) for r, c in zip(p_pos, c_pos)]
    # corners
    corner_rows, corner_rej = co.detect(T, data, engine, state, F, S, still, acc)
    corners = []
    for c in corner_rows:
        corners.append(dict(c, type='corner', clock=md.clock(c['t'], data, kick), evidence=c.get('outcomeWhy'),
                            level=md.level(c['conf']), related=[], frames=_frames(F, c['t']-.5, c['t']+2.0),
                            x=None if not c.get('point') else c['point'][0], y=None if not c.get('point') else c['point'][1],
                            players={}))
    # key passes, assists
    A = engine.actions
    # the possible shots' passes too (a rebound only after a counted shot): one the coach marks a shot brings its pass;
    # the statistics below count a key pass or an assist only with a counted shot, as the page does after the checks
    services = ps.shot_services(A, data, engine, F, acc, c_acc)+ps.shot_services(A, data, engine, F, pos, c_pos, rebound_from=acc)
    # PitchIQ estimated xG again with what was known before each shot: the pass that set it up (above), a rebound, a
    # corner just before (soccer/xg.py tiers; without a trained model the place-only value stays)
    ch.context_xg(A, p_acc, c_acc, services[:len(acc)], corners, W)
    ch.context_xg(A, p_pos, c_pos, services[len(acc):], corners, W, rebound_from=p_acc)
    for rec, c in zip(shots+possible, c_acc+c_pos):
        rec.update(xg=c.get('xg'), xgModel=c.get('xgModel'), xgTier=c.get('xgTier'), xgContext=c.get('xgContext'))
    key_passes = []
    for rec, s in zip(shots+possible, services):
        if s['kind'] is None:
            rec['service'] = {'kind': None, 'why': s['why']}
            continue
        p = s['pass']
        t0 = float(p['t'])
        kp = {'type': 'pass', 'roles': [s['kind']], 't': round(t0, 2), 'tReceive': p['tReceive'],
              'clock': md.clock(t0, data, kick), 'team': rec['team'],
              'players': {k: v for k, v in (('passer', p['passer']), ('receiver', p['receiver'])) if v},
              'x': None if not p['start'] else p['start'][0], 'y': None if not p['start'] else p['start'][1],
              'start': p['start'], 'end': p['end'], 'passType': p['type'], 'firstTime': p['firstTime'],
              'evidence': p['evidence'], 'shotT': rec['t'], 'shotOutcome': rec['outcome'], 'shotCounted': rec['counted'],
              'xg': rec['xg'],
              'confidence': .5 if p['evidence'] == 'inferred' else .7,
              'window': md.window(t0, before=3.0, after=max(3.0, rec['t']-t0+3.0), key=t0),
              'frames': _frames(F, t0, rec['t']), 'related': []}
        kp['level'] = md.level(kp['confidence'])
        key_passes.append(kp)
        rec['service'] = {'kind': s['kind'], 'passType': p['type'], 't': kp['t'], 'passer': p['passer'],
                          'firstTime': p['firstTime']}
    # the match state's goals no counted shot carries (the strike not seen): shots on target all the same
    shots += _unseen_goals(F, data, engine, kick, S, acc)
    imp = ps.important(A, data, engine, F, acc, c_acc)
    important = {}
    for team in TEAMS:
        lst = []
        for x in imp.get(team, []):
            t0 = float(x['t'])
            twin = next((k for k in key_passes if k['team'] == team and abs(k['t']-t0) <= .5), None)
            rec = {'type': 'pass', 'roles': ['important'], 't': round(t0, 2), 'tReceive': x['tReceive'],
                   'clock': md.clock(t0, data, kick), 'team': team,
                   'players': {k: v for k, v in (('passer', x['passer']), ('receiver', x['receiver'])) if v},
                   'x': x['start'][0], 'y': x['start'][1], 'start': x['start'], 'end': x['end'], 'passType': x['type'],
                   'score': x['score'], 'rank': x['rank'], 'parts': x['parts'], 'ledTo': x['ledTo'], 'why': x['why'],
                   'confidence': .6, 'level': md.level(.6),
                   'window': md.window(t0, before=4.0, after=max(4.0, float(x['tReceive'])-t0+3.0), key=t0),
                   'frames': _frames(F, t0, float(x['tReceive'])), 'related': []}
            if twin is not None:
                twin['roles'].append('important')
                for k in ('score', 'rank', 'parts', 'ledTo', 'why'):
                    twin[k] = rec[k]
                rec = twin
            lst.append(rec)
        important[team] = lst
    # offsides
    offsides, off_rej = [], []
    for o in of.detect(F, S, still, rejected=off_rej):
        t0 = float(o['t'])
        who = F.person(o['raw'])
        conf = (.55 if o.get('close') else .7) if o['status'] == 'confirmed' else .35
        offsides.append({'type': 'offside', 't': round(t0, 2), 'clock': md.clock(t0, data, kick), 'team': o['team'],
                         'status': o['status'], 'x': o['x'], 'y': o['y'], 'margin': o['margin'], 'close': bool(o.get('close')),
                         'players': {'offside': {k: who.get(k) for k in ('pid', 'id', 'label')}} if who and who.get('pid') is not None else {},
                         'confirm': o['confirm'], 'how': o['how'], 'confidence': conf, 'level': md.level(conf),
                         'window': md.window(t0, before=4.0, after=6.0), 'frames': _frames(F, t0-.5, t0+2.0),
                         'related': [], 'evidence': (['play stopped and the other team restarted near the place']
                                                     + (['within a metre of the second-last defender: too close for the '
                                                         'camera to measure; counted on that restart'] if o.get('close') else [])
                                                     if o['status'] == 'confirmed' else
                                                     ['an attacker clearly beyond the second-last defender received it; '
                                                      'no stoppage confirmed it'])})
    # ids, then the links
    events = shots+possible+corners+key_passes+[x for team in TEAMS for x in important[team] if 'key_pass' not in x['roles']
                                                and 'assist' not in x['roles']]+offsides
    md.number(events)
    for c in corners:
        for s in shots:
            if s['team'] == c['team'] and 0 < s['t']-c['t'] <= CORNER_SHOT_S:
                s['related'].append(c['id'])
                c['related'].append(s['id'])
                if s['setPiece'] is None:
                    s['setPiece'] = 'corner'
        aw = c.get('awarded')
        if aw and aw.get('shot_t') is not None:
            s = next((s for s in shots if abs(s['t']-float(aw['shot_t'])) <= .05), None)
            if s is not None:
                c['related'].append(s['id'])
                s['related'].append(c['id'])
    for kp in key_passes:
        s = next((s for s in shots+possible if s['team'] == kp['team'] and abs(s['t']-kp['shotT']) <= .01), None)
        if s is not None:
            kp['related'].append(s['id'])
            s['related'].append(kp['id'])
            s['service']['id'] = kp['id']
    # statistics
    summary = {}
    for team in TEAMS:
        mine = [s for s in shots if s['team'] == team]
        n = len(mine)
        on = sum(1 for s in mine if s['outcome'] in ('goal', 'saved'))
        bl = sum(1 for s in mine if s['outcome'] == 'blocked')
        xgs = [s['xg'] for s in mine if s['xg'] is not None]
        cs = [c for c in corners if c['team'] == team]
        summary[team] = {'goals': sum(1 for s in mine if s['outcome'] == 'goal'), 'shots': n, 'onTarget': on,
                         'offTarget': sum(1 for s in mine if s['outcome'] == 'off_target'), 'blocked': bl,
                         'unclassified': sum(1 for s in mine if s['outcome'] == 'unclear'),
                         'possible': sum(1 for s in possible if s['team'] == team),
                         'xg': round(sum(xgs), 2) if xgs else None, 'xgShots': len(xgs),
                         'accuracy': round(on/n, 3) if n else None,
                         'accuracyExBlocked': round(on/(n-bl), 3) if n-bl > 0 else None,
                         'keyPasses': sum(1 for k in key_passes if k['team'] == team and k['shotCounted'] and 'key_pass' in k['roles']),
                         'assists': sum(1 for k in key_passes if k['team'] == team and k['shotCounted'] and 'assist' in k['roles']),
                         'corners': len(cs), 'cornersShort': sum(1 for c in cs if c['short']),
                         'cornersQuick': sum(1 for c in cs if c['quick']),
                         'cornersConsecutive': sum(1 for c in cs if c['consecutive']),
                         'offsides': sum(1 for o in offsides if o['team'] == team and o['status'] == 'confirmed'),
                         'offsidesPossible': sum(1 for o in offsides if o['team'] == team and o['status'] == 'possible')}
    players = {}

    def _p(team, who):
        if not who or who.get('pid') is None:
            return None
        k = f"{team}:{who['pid']}"
        if k not in players:
            players[k] = {'team': team, 'pid': who['pid'], 'id': who.get('id'), 'label': who.get('label'), 'shots': 0,
                          'goals': 0, 'onTarget': 0, 'xg': 0.0, 'keyPasses': 0, 'assists': 0, 'xa': 0.0}
        return players[k]
    for s in shots:
        p = _p(s['team'], s['shooter'])
        if p is not None:
            p['shots'] += 1
            p['goals'] += s['outcome'] == 'goal'
            p['onTarget'] += s['outcome'] in ('goal', 'saved')
            p['xg'] += s['xg'] or 0.0
    for k in key_passes:
        if not k['shotCounted']:
            continue
        p = _p(k['team'], k['players'].get('passer'))
        if p is not None:
            p['keyPasses'] += 'key_pass' in k['roles']
            p['assists'] += 'assist' in k['roles']
            p['xa'] += k['xg'] or 0.0
    plist = sorted(players.values(), key=lambda p: (-p['xg']-p['xa'], p['team'], str(p['label'])))
    for p in plist:
        p['xg'], p['xa'] = round(p['xg'], 2), round(p['xa'], 2)
    about = xgm.about()
    notes = []
    if about and about.get('model') == 'fallback':
        notes.append('PitchIQ estimated xG comes from a published model of the place of the shot only (no body part, '
                     'defenders or keeper): read it as a rough guide, not as a provider\'s (Opta / StatsBomb) value.')
    notes.append('Shot accuracy is shots on target (goals included) of all shots; excluding blocked shots it is shown '
                 'beside it. Every shot has one outcome, so the shots add up: on + off target + blocked + unclassified.')
    notes.append('Offsides are estimates from the tracked positions at the pass, not the referee\'s or VAR\'s decision: '
                 '"confirmed" when play stopped and the other team restarted near the place, else "possible" when the '
                 'attacker was clearly beyond; within a metre of the line (too close to measure) only on that restart.')
    out = {'version': VERSION, 'shots': shots, 'possibleShots': possible, 'corners': corners, 'keyPasses': key_passes,
           'importantPasses': important, 'offsides': offsides,
           'events': sorted(events, key=lambda e: (e['t'], e['id'])), 'summary': summary, 'players': plist,
           'xgModel': about, 'accuracy': ACCURACY, 'notes': notes}
    if debug:
        keep = ('t', 'kind', 'team', 'speed', 'dist', 'miss', 'off', 'state', 'holder', 'decision', 'why', 'evidence',
                'outcome', 'outcomeWhy', 'conf', 'gate')
        out['debug'] = {'shotCandidates': [{k: r.get(k) for k in keep if k in r} for r in rows],
                        'cornerGroupsRejected': corner_rej, 'offsideCandidatesRejected': off_rej,
                        'stillSpells': len(still)}
    return _clean(out)
