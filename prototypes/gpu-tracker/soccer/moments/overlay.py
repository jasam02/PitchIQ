"""Drawing records for the page's annotations (coaching.js paint / drawFollow, index.html's moment player): the 2D
diagram in normalized pitch coordinates and the overlay of a key frame in source pixels, with the tier that says how far
the frame's calibration can be trusted.

The key moments (report.evidence) and the goal phases (goals.py) build their records from these helpers, so both draw
the same way. Observed things are solid (players, their runs, the ball's path); a suggestion is dashed and only ever an
AREA a teammate could have reached (soccer/moments/suggest.py), never an exact place.

Tiers of a key frame: 'world' when it is calibrated with confidence .8 or more and the involved people's pitch positions
project within PROJECT_MAX_PX of their feet (areas and lines are then drawn on the video), 'pinned' when the people can
be marked on the video but areas cannot be trusted there, 'image' when the frame's calibration is too weak to draw on
the video at all: the 2D diagram carries the annotation.
"""
import math

import numpy as np

from .detectors import common as cm

PROJECT_MAX_PX = 20.0          # at 1920 px wide (soccer/coaching/evidence.py's disagreement rule)
TRAIL_S = 4.0


def norm(data, x, y):
    return [round(float(x)/data.length, 4), round(float(y)/data.width, 4)]


def frame_facts(data, s, ids):
    """Oriented homography, frame size, and {id: (box px, feet px, pitch xy)} of the people `ids` at sample s."""
    from soccer import field
    W, Hh = data.meta.get('videoSize') or [1920, 1080]
    h = data.H[s]
    H = field.orient(np.asarray(h, float).reshape(3, 3), W, Hh) if np.all(np.isfinite(h)) else None
    people = {}
    r = data.rows(s)
    for i in range(r.start, r.stop):
        pid = data.people[int(data.pid[i])]['id']
        if pid not in ids:
            continue
        b = data.box[i]
        if not np.all(np.isfinite(b)):
            continue
        px = [float(b[0]*W), float(b[1]*Hh), float(b[2]*W), float(b[3]*Hh)]
        people[pid] = (px, (px[0]+px[2]/2, px[1]+px[3]), (float(data.x[i]), float(data.y[i])))
    return H, (W, Hh), people


def project(H, pts):
    if H is None:
        return None
    from soccer import field
    p = np.asarray(pts, float).reshape(-1, 2)
    if not (field.depth(H, p) > 1e-9).all():
        return None
    return field.project(H, p)


def tier(data, s, H, size, people):
    """('world' / 'pinned' / 'image', projection error px at 1920): see the module doc."""
    if not data.calibrated[s] or float(data.calibConf[s]) < .5 or H is None:
        return 'image', None
    errs = []
    for box, feet, xy in people.values():
        q = project(H, [xy])
        if q is not None:
            errs.append(float(np.hypot(q[0][0]-feet[0], q[0][1]-feet[1])))
    err = float(np.median(errs))*1920/size[0] if errs else None
    if float(data.calibConf[s]) >= .8 and err is not None and err <= PROJECT_MAX_PX:
        return 'world', round(err, 1)
    return 'pinned', None if err is None else round(err, 1)


def trail(data, pid_index, s, seconds=TRAIL_S, s0=None, min_m=3.0):
    """[(x, y)] of a person's observed path up to sample s (from s0, else `seconds` before), every second sample, or None
    when it is shorter than three points or than min_m metres end to end."""
    pts = []
    s0 = data.sample_at(float(data.t[s])-seconds) if s0 is None else max(0, int(s0))
    for k in range(s0, s+1, 2):
        p = cm.where(data, k, pid_index)
        if p:
            pts.append((p[0], p[1]))
    return pts if len(pts) >= 3 and math.hypot(pts[-1][0]-pts[0][0], pts[-1][1]-pts[0][1]) >= min_m else None


def ball_path(data, s0, s1, step=2):
    """[(x, y)] of the ball where it was placed between samples s0 and s1 (every `step`-th sample), or None."""
    pts = []
    for k in range(max(0, s0), min(data.samples-1, s1)+1, step):
        b = data.ball[k]
        if np.all(np.isfinite(b)):
            pts.append((float(b[0]), float(b[1])))
    return pts if len(pts) >= 2 else None


def _rnd(q):
    return [round(float(q[0]), 1), round(float(q[1]), 1)]


def record(data, team, s, spec, caption, rid, window):
    """An evidence record (the shape report.evidence gives a key moment) for sample s from a spec of what to draw:

        focus       [(person index, tone 'strength' / 'review')]   ringed, at most two
        support     [person index]                                  dashed rings, at most three
        opponents   [person index]                                  emphasised opponents
        relations   [(a, b, kind 'support' / 'opponent', ok)]       thin lines between people
        arrows      [(person index, s0)]                            the person's observed path from s0 to s (solid)
        ballPath    s0 or None                                      the ball's placed path from s0 to s (solid)
        channel     pitch polygon (metres) or None                  an observed space (a gap, a channel)
        channelSemantic  'space' or None                            the channel is the space a run attacked (Goal Analysis V4)
        suggestion  {'zone': polygon, 'from': (x, y), 'point': (x, y), 'label'} or None (dashed: a reachable area)
        videoArrows True to draw the arrows over the video too (at 'world')
        passLine    ((x, y), (x, y)) metres or None                 an observed pass: the release to the reception (solid)
        defLine     [person index]                                  the defenders of the back line at the moment (a polyline)
        runMarks    [(label, (x, y))] metres                        a run's start, where it was at the pass, the reception
    The run arrows, the pass line and the marks are drawn over the video only at 'world' (projected through the frame's
    registration: a past or later position is then still in its place); the back line also at 'pinned' (through the
    defenders' own feet on the frame).
    window: (t0, t1, key) for the moment player."""
    names = {i: data.people[i]['id'] for i in range(len(data.people))}
    focus = [(names[i], tone) for i, tone in spec.get('focus') or [] if i is not None][:2]
    support = [names[i] for i in spec.get('support') or [] if i is not None][:3]
    opponents = [names[i] for i in spec.get('opponents') or [] if i is not None][:3]
    ids = {p for p, _ in focus} | set(support) | set(opponents)
    diagram, overlay = [], []
    r = data.rows(s)
    for i in range(r.start, r.stop):
        p = data.people[int(data.pid[i])]
        if p['id'] in ids and p['id'] not in opponents:
            continue
        x, y = norm(data, data.x[i], data.y[i])
        diagram.append({'type': 'player', 'id': p['id'], 'team': p.get('team'), 'x': x, 'y': y, 'kind': 'O',
                        'emphasis': p['id'] in ids})
    pos = {}
    for pid in ids:
        i = data.index_of.get(pid)
        q = cm.where(data, s, i) if i is not None else None
        if q:
            pos[pid] = (q[0], q[1])
    for k, (pid, tone) in enumerate(focus):
        if pid in pos:
            x, y = norm(data, *pos[pid])
            diagram.append({'type': 'focus', 'id': pid, 'team': data.people[data.index_of[pid]].get('team'), 'x': x, 'y': y,
                            'tone': tone, 'secondary': k > 0})
    for pid in support:
        if pid in pos:
            x, y = norm(data, *pos[pid])
            diagram.append({'type': 'support', 'id': pid, 'team': data.people[data.index_of[pid]].get('team'), 'x': x, 'y': y})
    rel = [{'type': 'relation', 'a': names[a], 'b': names[b], 'kind': kind, 'ok': bool(ok)}
           for a, b, kind, ok in spec.get('relations') or [] if a is not None and b is not None and names[a] in pos and names[b] in pos][:3]
    diagram.extend(rel)
    sem = {'semantic': spec['channelSemantic']} if spec.get('channelSemantic') else {}
    if spec.get('channel'):
        diagram.append(dict({'type': 'channel', 'polygon': [norm(data, x, y) for x, y in spec['channel']]}, **sem))
    trails = []
    for i, s0 in (spec.get('arrows') or [])[:3]:
        if i is None:
            continue
        tr = trail(data, i, s, s0=s0)
        if tr:
            trails.append((names[i], tr))
            diagram.append({'type': 'arrow', 'id': names[i], 'points': [norm(data, x, y) for x, y in tr]})
    line_ids = [names[i] for i in spec.get('defLine') or [] if i is not None]
    line_pts = []
    for pid in line_ids:
        q = cm.where(data, s, data.index_of.get(pid)) if data.index_of.get(pid) is not None else None
        if q:
            line_pts.append((pid, (q[0], q[1])))
    line_pts.sort(key=lambda kv: kv[1][1])
    if len(line_pts) >= 2:
        diagram.append({'type': 'defLine', 'ids': [k for k, _ in line_pts], 'points': [norm(data, *q) for _, q in line_pts]})
    pl = spec.get('passLine')
    if pl:
        diagram.append({'type': 'passLine', 'from': norm(data, *pl[0]), 'to': norm(data, *pl[1])})
    marks = [(str(lab), q) for lab, q in spec.get('runMarks') or [] if q is not None][:3]
    for lab, q in marks:
        x, y = norm(data, *q)
        diagram.append({'type': 'runMark', 'x': x, 'y': y, 'label': lab})
    bp = ball_path(data, spec['ballPath'], s) if spec.get('ballPath') is not None else None
    if bp:
        diagram.append({'type': 'ballPath', 'points': [norm(data, x, y) for x, y in bp]})
    b = data.ball[s]
    ball = (float(b[0]), float(b[1])) if np.all(np.isfinite(b)) else None
    if ball:
        diagram.append({'type': 'ball', 'x': norm(data, *ball)[0], 'y': norm(data, *ball)[1]})
    sug = spec.get('suggestion')
    if sug:
        diagram.append({'type': 'suggestedZone', 'polygon': [norm(data, x, y) for x, y in sug['zone']], 'kind': 'zone',
                        'label': sug.get('label') or 'suggested area'})
        if sug.get('from') and sug.get('point'):
            diagram.append({'type': 'moveArrow', 'from': norm(data, *sug['from']), 'to': norm(data, *sug['point'])})
    diagram.append({'type': 'caption', 'text': caption})
    # the key frame's video overlay
    H, size, people = frame_facts(data, s, ids)
    tr_, err = tier(data, s, H, size, people)
    for k, (pid, tone) in enumerate(focus):
        if pid in people:
            overlay.append({'type': 'focus', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0],
                            'tone': tone, 'secondary': k > 0})
    for pid in support:
        if pid in people:
            overlay.append({'type': 'support', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0]})
    for pid in opponents:
        if pid in people:
            overlay.append({'type': 'player', 'id': pid, 'x': people[pid][1][0], 'y': people[pid][1][1], 'box': people[pid][0],
                            'kind': 'O', 'emphasis': True})
    if tr_ in ('world', 'pinned'):
        overlay.extend(x for x in rel if x['a'] in people and x['b'] in people)
        if len(line_pts) >= 2:
            # the back line through the defenders' own feet on the frame (no projection needed)
            _, _, feet = frame_facts(data, s, {k for k, _ in line_pts})
            pts = [feet[k][1] for k, _ in line_pts if k in feet]
            if len(pts) >= 2:
                overlay.append({'type': 'defLine', 'ids': [k for k, _ in line_pts if k in feet], 'points': [_rnd(a) for a in pts]})
    if tr_ == 'world':
        for pid, tr in trails if spec.get('videoArrows') else ():     # opt-in: the other records are drawn as before
            q = project(H, tr)
            if q is not None:
                overlay.append({'type': 'arrow', 'id': pid, 'points': [_rnd(a) for a in q]})
        if pl:
            q = project(H, [pl[0], pl[1]])
            if q is not None:
                overlay.append({'type': 'passLine', 'from': _rnd(q[0]), 'to': _rnd(q[1])})
        for lab, q0 in marks:
            q = project(H, [q0])
            if q is not None:
                overlay.append({'type': 'runMark', 'x': round(float(q[0][0]), 1), 'y': round(float(q[0][1]), 1), 'label': lab})
        polys = []
        if spec.get('channel'):
            polys.append(('channel', spec['channel'], sem))
        if sug:
            polys.append(('suggestedZone', sug['zone'], {'kind': 'zone', 'label': sug.get('label') or 'suggested area'}))
        for kind, poly, extra in polys:
            q = project(H, poly)
            if q is not None and 0 <= q[:, 0].mean() <= size[0] and 0 <= q[:, 1].mean() <= size[1]:
                overlay.append(dict({'type': kind, 'polygon': [_rnd(a) for a in q]}, **extra))
        if sug and sug.get('from') and sug.get('point'):
            q = project(H, [sug['from'], sug['point']])
            if q is not None:
                overlay.append({'type': 'moveArrow', 'from': _rnd(q[0]), 'to': _rnd(q[1])})
        if bp:
            q = project(H, bp)
            if q is not None:
                overlay.append({'type': 'ballPath', 'points': [_rnd(a) for a in q]})
        if ball:
            q = project(H, [ball])
            if q is not None:
                overlay.append({'type': 'ball', 'x': round(float(q[0][0]), 1), 'y': round(float(q[0][1]), 1)})
    overlay.append({'type': 'caption', 'text': caption})
    t_key = float(data.t[s])
    frame = int(data.frame[s])
    ctx_dir = data.direction(team, s)
    follow = {'focus': [{'id': p, 'tone': tone, 'secondary': k > 0} for k, (p, tone) in enumerate(focus)],
              'support': [{'id': p, 'team': data.people[data.index_of[p]].get('team')} for p in support],
              'relations': [{'a': x['a'], 'b': x['b'], 'kind': x['kind'], 'ok': x['ok']} for x in rel]}
    t0, t1, _ = window                  # the key is the frame drawn: the sample's own time, never a time between frames
    key = t_key
    t0, t1 = min(float(t0), key), max(float(t1), key)
    return {'id': rid, 'time': round(t_key, 3), 'frame': frame, 'seek': round((frame+.5)/data.fps, 4), 'fps': data.fps,
            'tier': tr_, 'projectionErrorPx': err,
            'window': {'t0': round(max(0.0, float(t0)), 3), 't1': round(float(t1), 3), 'key': round(float(key), 3)},
            'players': [p for p, _ in focus]+support+opponents, 'follow': follow,
            'diagram': {'preset': 'goal', 'title': caption, 't': round(t_key, 3), 'frame': frame, 'team': team,
                        'attack': 'right' if ctx_dir > 0 else 'left', 'metresEstimated': False,
                        'pitch': {'length': data.length, 'width': data.width}, 'elements': diagram},
            'videoOverlay': {'width': size[0], 'height': size[1], 'tier': tr_, 'elements': overlay}}
