"""The match report's pages: A4 portrait, white, quiet green accents, written with soccer/coaching/pdf.py's writer (no
new dependency).

Page 1 is the overview (no cover): the match line and the team's profile, a row of stat tiles (only the figures that
were determined: an unknown is left out, never shown as 0), the match summary, 'What went well' and 'Main priorities',
and the team's shape with and without the ball when the formation is clear or likely. The other pages tell findings:
a large picture (the exact video frame with the annotation drawn into it, or a vector figure: a 2D diagram, the shot
map, the side the attacks went down) beside its paragraph, the caption under the picture with the match minute and the
video time. The last page ends with the training priorities and a short note on the data.

The page limit is kept by SELECTION: each page is a list of blocks with a priority; while a page's blocks are taller
than the page, the lowest-priority optional block is dropped (a section's best finding, the training priorities and the
data note are never dropped). Text sizes are constants: nothing is shrunk to fit.
"""
import math

from soccer.coaching import pdf as P

from . import figures as fg, words as wd

PAGE_W, PAGE_H = P.A4
ML = MR = 40.0
CW = PAGE_W-ML-MR
TOP, BOTTOM = 60.0, 790.0
HEAD_Y, FOOT_Y = 30.0, 812.0

INK, INK2, MUTED, RULE = '#16201b', '#3e4c44', '#6b7a71', '#dbe4de'
GREEN, GREEN_D, TINT = '#19b96b', '#0f7a47', '#edf7f1'
AMBER, AMBER_T = '#b56500', '#fff3de'
GREY_T = '#f1f4f2'
PITCH_FILL, PITCH_LINE = '#f2f8f4', '#c3d8cb'
D_GOOD, D_IMPROVE, D_EXPOSED, D_SUGGEST, D_BALL, D_OWN, D_OPP = ('#139a62', '#d07a00', '#e0552d', '#0c7d55', '#3478c4',
                                                                 '#1d9e64', '#9aa6a0')

BODY, LEAD = 9.2, 12.6          # the body text (never smaller: the page limit is kept by choosing, not shrinking)
SMALL, SMALL_LEAD = 8.2, 10.9
CAPTION, CAP_LEAD = 7.2, 9.1
TITLE, TITLE_LEAD = 11.2, 13.6

IMG_W = 292.0
IMG_H = round(IMG_W*9/16, 2)
GAP = 14.0
TXT_W = CW-IMG_W-GAP
BLOCK_AFTER = 15.0


# ---------------------------------------------------------------- primitives
def lines(text, size, width, font='regular'):
    return P.wrap(text, size, width, font) if text else []


def text_ops(x, y, ls, size, lead, colour=INK, font='regular', align='left'):
    """Text lines from the top y (the first baseline a cap height below)."""
    return [{'op': 'text', 'x': x, 'y': y+size*.93+k*lead, 'text': s, 'size': size, 'colour': colour, 'font': font,
             'align': align} for k, s in enumerate(ls)]


def text_h(n, size, lead):
    return 0.0 if n <= 0 else (n-1)*lead+size*1.18


def path(points, **style):
    return dict({'op': 'path', 'points': [(float(a), float(b)) for a, b in points]}, **style)


def rrect(x, y, w, h, r, **style):
    r = max(0.0, min(r, w/2, h/2))
    pts = []
    for cx, cy, a0 in ((x+w-r, y+r, -90), (x+w-r, y+h-r, 0), (x+r, y+h-r, 90), (x+r, y+r, 180)):
        for k in range(7):
            a = math.radians(a0+15*k)
            pts.append((cx+r*math.cos(a), cy+r*math.sin(a)))
    return path(pts, closed=True, **style)


def pill(x, y, text, size=6.6, fg_colour=GREEN_D, bg=TINT, font='bold', pad=4.0):
    """(ops, width) of a small label pill whose left top is (x, y)."""
    w = P.text_width(text, size, font)+2*pad
    h = size+5.0
    return [rrect(x, y, w, h, h/2, fill=bg), {'op': 'text', 'x': x+pad, 'y': y+h/2+size*.35, 'text': text, 'size': size,
                                              'colour': fg_colour, 'font': font}], w


def arrow_ops(points, colour, width=1.2, dash=None, head=4.2, alpha=1.0):
    pts = [(float(a), float(b)) for a, b in points]
    if len(pts) < 2:
        return []
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    d = math.hypot(x1-x0, y1-y0) or 1.0
    ux, uy = (x1-x0)/d, (y1-y0)/d
    bx, by = x1-ux*head, y1-uy*head
    body = pts[:-1]+[(x1-ux*head*.6, y1-uy*head*.6)]
    ops = [path(body, stroke=colour, width=width, dash=dash, alpha=alpha)]
    ops.append(path([(x1, y1), (bx-uy*head*.55, by+ux*head*.55), (bx+uy*head*.55, by-ux*head*.55)], closed=True,
                    fill=colour, alpha=alpha))
    return ops


# ---------------------------------------------------------------- pitches
def pitch_h(x, y, w, L=105.0, Wd=68.0, fill=PITCH_FILL, line=PITCH_LINE, lw=.6):
    """(ops, to(X, Y) -> pt, height): a whole pitch, length across, X in [0, L] towards the right, Y in [0, Wd] down."""
    k = w/L
    h = Wd*k

    def to(X, Y):
        return (x+X*k, y+Y*k)
    st = {'stroke': line, 'width': lw}
    ops = [{'op': 'rect', 'x': x, 'y': y, 'w': w, 'h': h, 'fill': fill, **st}]
    ops.append(path([to(L/2, 0), to(L/2, Wd)], **st))
    cx, cy = to(L/2, Wd/2)
    ops.append(dict({'op': 'circle', 'cx': cx, 'cy': cy, 'r': 9.15*k}, **st))
    for X0, s in ((0.0, 1), (L, -1)):
        for depth, half in ((16.5, 20.16), (5.5, 9.16)):
            ops.append(path([to(X0, Wd/2-half), to(X0+s*depth, Wd/2-half), to(X0+s*depth, Wd/2+half), to(X0, Wd/2+half)], **st))
    return ops, to, h


def pitch_half_v(x, y, w, L=105.0, Wd=68.0, fill=PITCH_FILL, line=PITCH_LINE, lw=.6):
    """(ops, to(lateral from the left touchline, depth from the attacked goal line) -> pt, height): the attacked half,
    attacking up."""
    k = w/Wd
    h = (L/2)*k

    def to(X, D):
        return (x+X*k, y+D*k)
    st = {'stroke': line, 'width': lw}
    ops = [{'op': 'rect', 'x': x, 'y': y, 'w': w, 'h': h, 'fill': fill, **st}]
    for depth, half in ((16.5, 20.16), (5.5, 9.16)):
        ops.append(path([to(Wd/2-half, 0), to(Wd/2-half, depth), to(Wd/2+half, depth), to(Wd/2+half, 0)], **st))
    # the penalty arc and the centre circle's half
    arc = [to(Wd/2+9.15*math.cos(a), 11+9.15*math.sin(a)) for a in [math.radians(v) for v in range(37, 144, 6)]]
    ops.append(path(arc, **st))
    ccx, ccy = to(Wd/2, L/2)
    circ = [(ccx+9.15*k*math.cos(math.radians(v)), ccy+9.15*k*math.sin(math.radians(v))) for v in range(180, 361, 10)]
    ops.append(path(circ, **st))
    gx0, gy = to(Wd/2-3.66, 0)
    gx1, _ = to(Wd/2+3.66, 0)
    ops.append({'op': 'rect', 'x': gx0, 'y': gy-2.2, 'w': gx1-gx0, 'h': 2.2, 'fill': PITCH_LINE})
    return ops, to, h


SHOT_DEPTH = 40.0


def pitch_part_v(x, y, w, depth, L=105.0, Wd=68.0, fill=PITCH_FILL, line=PITCH_LINE, lw=.6):
    """(ops, to(lateral from the left touchline, depth from the attacked goal line) -> pt, height): the attacking
    `depth` metres, attacking up."""
    k = w/Wd
    h = depth*k

    def to(X, D):
        return (x+X*k, y+D*k)
    st = {'stroke': line, 'width': lw}
    ops = [{'op': 'rect', 'x': x, 'y': y, 'w': w, 'h': h, 'fill': fill, **st}]
    for d, half in ((16.5, 20.16), (5.5, 9.16)):
        ops.append(path([to(Wd/2-half, 0), to(Wd/2-half, d), to(Wd/2+half, d), to(Wd/2+half, 0)], **st))
    arc = [to(Wd/2+9.15*math.cos(a), 11+9.15*math.sin(a)) for a in [math.radians(v) for v in range(37, 144, 6)]]
    ops.append(path(arc, **st))
    gx0, gy = to(Wd/2-3.66, 0)
    gx1, _ = to(Wd/2+3.66, 0)
    ops.append({'op': 'rect', 'x': gx0, 'y': gy-2.2, 'w': gx1-gx0, 'h': 2.2, 'fill': PITCH_LINE})
    return ops, to, h


# ---------------------------------------------------------------- vector figures
def shots_height(w, h):
    """The height the shot map needs in a w x h box (the pitch part or its legend, whichever is taller)."""
    pw = min(w-96, (h-16)*68/SHOT_DEPTH)
    return max(pw*SHOT_DEPTH/68, 124.0)


def shots_figure(fig, x, y, w, h, tone_colour):
    """The counted shots of the team, attacking up (matchstats.js: x = W/2 - lateral, y = L - depth), sized by xG; the
    attacking SHOT_DEPTH metres are drawn (a shot from further out sits on the edge)."""
    ph = h-16
    pw = min(w-96, ph*68/SHOT_DEPTH)
    ph = pw*SHOT_DEPTH/68
    px = x+6
    ops, to, _ = pitch_part_v(px, y, pw, SHOT_DEPTH)
    shown = 0
    for s in fig.get('shots') or []:
        if not (fg.finite(s.get('depth')) and fg.finite(s.get('lateral'))):
            continue
        X = min(68.0, max(0.0, 34.0-float(s['lateral'])))
        D = min(SHOT_DEPTH, max(0.0, 105.0-float(s['depth'])))
        cx, cy = to(X, D)
        r = 2.2+6.5*math.sqrt(max(0.0, min(.8, float(s['xg'])))) if fg.finite(s.get('xg')) else 2.6
        out = s.get('outcome')
        if out == 'goal':
            ops += [{'op': 'circle', 'cx': cx, 'cy': cy, 'r': r+1.4, 'stroke': D_GOOD, 'width': .9},
                    {'op': 'circle', 'cx': cx, 'cy': cy, 'r': r, 'fill': D_GOOD}]
        elif out == 'saved':
            ops.append({'op': 'circle', 'cx': cx, 'cy': cy, 'r': r, 'fill': '#2f6f52', 'alpha': .85})
        elif out == 'blocked':
            ops += [path([(cx-r*.8, cy-r*.8), (cx+r*.8, cy+r*.8)], stroke=INK2, width=1.0),
                    path([(cx+r*.8, cy-r*.8), (cx-r*.8, cy+r*.8)], stroke=INK2, width=1.0)]
        else:
            ops.append({'op': 'circle', 'cx': cx, 'cy': cy, 'r': r, 'stroke': INK2, 'width': .9, 'fill': '#ffffff'})
        shown += 1
    lx = px+pw+14
    ly = y+6
    keys = (('goal', 'Goal'), ('saved', 'Saved'), ('off', 'Off target'), ('blocked', 'Blocked'))
    for k, (key, name) in enumerate(keys):
        cy = ly+k*14+4
        if key == 'goal':
            ops += [{'op': 'circle', 'cx': lx+4, 'cy': cy, 'r': 4.2, 'stroke': D_GOOD, 'width': .9},
                    {'op': 'circle', 'cx': lx+4, 'cy': cy, 'r': 3, 'fill': D_GOOD}]
        elif key == 'saved':
            ops.append({'op': 'circle', 'cx': lx+4, 'cy': cy, 'r': 3, 'fill': '#2f6f52', 'alpha': .85})
        elif key == 'blocked':
            ops += [path([(lx+1.6, cy-2.4), (lx+6.4, cy+2.4)], stroke=INK2, width=1.0),
                    path([(lx+6.4, cy-2.4), (lx+1.6, cy+2.4)], stroke=INK2, width=1.0)]
        else:
            ops.append({'op': 'circle', 'cx': lx+4, 'cy': cy, 'r': 3, 'stroke': INK2, 'width': .9, 'fill': '#ffffff'})
        ops += text_ops(lx+12, cy-4.2, [name], 7.0, 8.6, INK2)
    ops += text_ops(lx, ly+62, ['Bigger dot:', 'better chance', '(estimated xG)'], 6.8, 8.4, MUTED)
    ops += text_ops(lx, ly+100, ["The opponents' shots," if fig.get('against') else 'Where each shot', 'attacking up' if fig.get('against')
                                 else 'was taken, attacking up'], 6.8, 8.4, MUTED)
    return ops


def channels_figure(fig, x, y, w, h):
    """Entries into the final third by channel (left / centre / right as the team attacked, attacking up)."""
    ph = h-16
    pw = ph*68/52.5
    px = x+(w-pw)/2-30
    ops, to, _ = pitch_half_v(px, y, pw)
    third = fig.get('third') or {}
    total = max(1, int(third.get('total') or 0))
    bounds = {'left': (0, 68/3), 'centre': (68/3, 2*68/3), 'right': (2*68/3, 68)}
    best = max(('left', 'centre', 'right'), key=lambda k: third.get(k) or 0)
    for ch, (a, b) in bounds.items():
        n = int(third.get(ch) or 0)
        share = n/total
        x0, y0 = to(a, 0)
        x1, y1 = to(b, 35.0)
        ops.append({'op': 'rect', 'x': x0, 'y': y0, 'w': x1-x0, 'h': y1-y0, 'fill': D_GOOD,
                    'alpha': .10+.5*share if ch == best else .06+.3*share})
        cx = (x0+x1)/2
        ops += arrow_ops([(cx, to(0, 47)[1]), (cx, to(0, 37)[1])], D_GOOD if ch == best else '#7fbf9f',
                         width=1.2+5.5*share, head=5+5*share)
        ops += text_ops(cx, to(0, 22)[1]-12, [str(n)], 15.0, 16, INK if ch == best else INK2, 'bold', 'center')
        ops += text_ops(cx, to(0, 22)[1]+6, [f'{round(100*share)}%'], 7.2, 8.6, MUTED, 'regular', 'center')
    for k in (1, 2):
        xa, ya = to(68*k/3, 0)
        _, yb = to(68*k/3, 35)
        ops.append(path([(xa, ya), (xa, yb)], stroke='#ffffff', width=1.0))
    lx = px+pw+12
    box = fig.get('box') or {}
    ops += text_ops(lx, y+8, ['Entries into the', 'final third,', 'by channel'], 7.2, 9.0, INK2, 'bold')
    if box.get('total'):
        ops += text_ops(lx, y+46, [f"Into the box: {box['total']}", f"left {box.get('left', 0)} · centre {box.get('centre', 0)}",
                                   f"right {box.get('right', 0)}"], 7.0, 8.8, MUTED)
    ops += text_ops(px, y+ph+3, ['Attacking up: left and right as the team attacked'], 6.8, 8.4, MUTED)
    return ops


def diagram_figure(spec, x, y, w, h, tone):
    """The moment's 2D diagram (report.evidence's diagram: pitch coordinates normalised to [0, 1], the team attacking
    spec['attack']), turned so the team attacks to the right."""
    pw = min(w, (h-14)*105/68)           # room under the pitch for its one-line note
    px = x+(w-pw)/2
    ops, to, ph = pitch_h(px, y, pw)
    flip = spec.get('attack') == 'left'

    def at(p):
        u, v = float(p[0]), float(p[1])
        if flip:
            u, v = 1-u, 1-v
        return to(u*105.0, v*68.0)
    els = [e for e in spec.get('elements') or [] if isinstance(e, dict)]
    team = spec.get('team')
    tone_c = D_GOOD if tone in ('strength', 'good') else D_IMPROVE
    where = {}
    for e in els:
        if e.get('type') in ('player', 'focus', 'support') and fg.finite(e.get('x')) and fg.finite(e.get('y')) and e.get('id'):
            where[e['id']] = at((e['x'], e['y']))
    for e in els:
        t = e.get('type')
        if t == 'channel' and isinstance(e.get('polygon'), list) and len(e['polygon']) >= 3:
            exposed = e.get('semantic') == 'exposed' or (e.get('semantic') is None and tone not in ('strength', 'good'))
            ops.append(path([at(p) for p in e['polygon']], closed=True, fill=D_EXPOSED if exposed else D_GOOD,
                            alpha=.18 if exposed else .16))       # as telestrate: space used green, space left orange
        elif t == 'suggestedZone' and isinstance(e.get('polygon'), list) and len(e['polygon']) >= 3:
            ops.append(path([at(p) for p in e['polygon']], closed=True, fill=D_SUGGEST, alpha=.10, stroke=D_SUGGEST,
                            width=.8, dash=[2.4, 1.8]))
    for e in els:
        t = e.get('type')
        if t == 'relation' and e.get('a') in where and e.get('b') in where:
            ops.append(path([where[e['a']], where[e['b']]], stroke=INK2, width=.5, dash=None if e.get('ok', True) else [2, 1.6],
                            alpha=.6))
        elif t == 'arrow' and isinstance(e.get('points'), list) and len(e['points']) >= 2:
            ops += arrow_ops([at(p) for p in e['points']], tone_c, 1.3)
        elif t == 'ballPath' and isinstance(e.get('points'), list) and len(e['points']) >= 2:
            ops += arrow_ops([at(p) for p in e['points']], D_BALL, .9, head=3.4)
        elif t == 'passLine' and isinstance(e.get('from'), list) and isinstance(e.get('to'), list):
            sug = bool(e.get('suggested'))
            ops += arrow_ops([at(e['from']), at(e['to'])], D_SUGGEST if sug else D_BALL, 1.0, dash=[2.6, 1.8] if sug else None)
        elif t == 'moveArrow' and isinstance(e.get('from'), list) and isinstance(e.get('to'), list):
            ops += arrow_ops([at(e['from']), at(e['to'])], D_SUGGEST, 1.0, dash=[2.6, 1.8])
        elif t == 'defLine' and isinstance(e.get('points'), list) and len(e['points']) >= 2:
            ops.append(path([at(p) for p in e['points']], stroke=INK2, width=1.0))
    for e in els:
        t = e.get('type')
        if e.get('id') not in where:
            continue
        cx, cy = where[e['id']]
        if t == 'player':
            own = e.get('team') == team
            ops.append({'op': 'circle', 'cx': cx, 'cy': cy, 'r': 2.3 if not e.get('emphasis') else 2.8,
                        'fill': D_OWN if own else D_OPP, 'alpha': 1.0 if e.get('emphasis') else .75})
        elif t == 'support':
            ops += [{'op': 'circle', 'cx': cx, 'cy': cy, 'r': 2.8, 'fill': D_OWN},
                    {'op': 'circle', 'cx': cx, 'cy': cy, 'r': 4.6, 'stroke': INK2, 'width': .7}]
        elif t == 'focus':
            c = D_GOOD if e.get('tone') == 'strength' else D_IMPROVE
            ops += [{'op': 'circle', 'cx': cx, 'cy': cy, 'r': 3.0, 'fill': D_OWN},
                    {'op': 'circle', 'cx': cx, 'cy': cy, 'r': 5.4, 'stroke': c, 'width': 1.3}]
    arrow_y = y+ph+3
    note = '2D view from the tracking (this moment could not be drawn on the video)'
    if len(lines(note, 6.6, pw-30)) > 1:
        note = '2D view from the tracking'
    ops += arrow_ops([(px, arrow_y+4), (px+22, arrow_y+4)], MUTED, .7, head=3)      # the way the team attacks
    ops += text_ops(px+28, arrow_y, [note], 6.6, 8.2, MUTED)
    return ops


def formation_figure(phase, x, y, w, title, colour=D_OWN, line_m=None):
    """A formation (figures.shape phase: roles with metres [depth from own goal, lateral]) on a whole pitch, attacking
    right, the players of a line joined; the back line's average height dashed when it was measured."""
    ops = text_ops(x, y, [title], 8.6, 10, INK, 'bold')
    py = y+14
    pops, to, ph = pitch_h(x, py, w)
    ops += pops
    roles = [r for r in phase.get('roles') or [] if isinstance(r.get('metres'), list) and len(r['metres']) == 2
             and all(fg.finite(v) for v in r['metres'])]
    if line_m is not None and phase.get('placed'):
        a, b = to(line_m, 0), to(line_m, 68)
        ops.append(path([a, b], stroke=INK2, width=.7, dash=[2.6, 2.0], alpha=.8))
    by_line = {}
    for r in roles:
        by_line.setdefault(r.get('line', 0), []).append(r)
    for members in by_line.values():
        pts = sorted((to(float(r['metres'][0]), float(r['metres'][1])) for r in members), key=lambda p: p[1])
        if len(pts) > 1:
            ops.append(path(pts, stroke=colour, width=1.0, alpha=.55))
    for r in roles:
        cx, cy = to(float(r['metres'][0]), float(r['metres'][1]))
        ops.append({'op': 'circle', 'cx': cx, 'cy': cy, 'r': 5.6, 'fill': colour})
        ops.append({'op': 'text', 'x': cx, 'y': cy+1.9, 'text': str(r.get('role') or ''), 'size': 4.6, 'colour': '#ffffff',
                    'font': 'bold', 'align': 'center'})
    ops += arrow_ops([(x+w-30, py+ph+6), (x+w-4, py+ph+6)], MUTED, .7, head=3)
    ops += text_ops(x+w-34, py+ph+2, ['attacking'], 6.4, 8, MUTED, 'regular', 'right')
    return ops, 14+ph+12


# ---------------------------------------------------------------- picture captions and labels
LEGEND = {'focus': None, 'support': 'white: team-mates', 'opponent': 'grey: opponents',
          'run': 'arrow: the run', 'ballPath': 'blue: the ball', 'pass': 'blue arrow: the pass',
          'suggestedPass': 'dashed: the pass that was on', 'suggestedMove': 'dashed: where to move',
          'suggestedZone': 'dashed area: space to use', 'exposed': 'orange: space left open',
          'space': 'green area: the space', 'defLine': 'white line: the back line',
          'relation': 'thin lines: distances'}
ORDER = ('run', 'pass', 'suggestedPass', 'suggestedMove', 'suggestedZone', 'exposed', 'space', 'defLine', 'ballPath',
         'support', 'opponent', 'relation')


def caption(minute, video, drawn, tone, focus_names, vector=None, focus_count=1, against=False):
    """The caption under a picture: when (the match minute and the video time) and what is drawn."""
    when = f'{minute}  ·  video {video}' if minute else f'video {video}'
    colour = 'green' if tone == 'strength' else 'amber'
    if vector == 'shots':
        return "Every shot the opponents took in the match" if against else "Every shot the team took in the match"
    if vector == 'channels':
        return 'Every entry into the final third in the match'
    if vector == 'diagram':
        return f'{when}  —  {colour} ring: the player the moment is about'
    bits = []
    if 'focus' in drawn:
        if focus_names and len(focus_names) == focus_count:
            bits.append(f'{colour} ring{"s" if focus_count > 1 else ""}: '+' and '.join(focus_names))
        else:
            bits.append(f'{colour} ring{"s" if focus_count > 1 else ""}: the player{"s" if focus_count > 1 else ""} '
                        f'the moment is about')
    for k in ORDER:
        if k in drawn and LEGEND.get(k):
            bits.append(LEGEND[k])
    out = f'{when}  —  '+'; '.join(bits)
    while len(bits) > 2 and len(lines(out, CAPTION, IMG_W)) > 1:   # one line: the least telling marks go unexplained
        bits.pop()
        out = f'{when}  —  '+'; '.join(bits)
    return out


def label_ops(labels, x, y, scale):
    """Vector pills over a picture for the labels telestrate.picture placed (picture px -> pt by scale)."""
    ops = []
    for lb in labels[:3]:
        text = lb['text']
        size = 6.4
        w = P.text_width(text, size, 'bold')+10
        h = size+5
        cx = x+lb['x']*scale
        top = y+lb['y']*scale-h-3
        left = min(max(x+2, cx-w/2), x+IMG_W-w-2)
        top = max(y+2, top)
        dot = {'strength': '#2fe0a8', 'improve': '#ffb020'}.get(lb.get('tone'), '#ffffff')
        ops += [rrect(left, top, w, h, h/2, fill='#0d1a14', alpha=.82),
                {'op': 'circle', 'cx': left+5.2, 'cy': top+h/2, 'r': 1.9, 'fill': dot},
                {'op': 'text', 'x': left+8.6, 'y': top+h/2+size*.36, 'text': text, 'size': size, 'colour': '#ffffff',
                 'font': 'bold'}]
    return ops


# ---------------------------------------------------------------- blocks
class Block:
    required = True
    priority = 1.0
    name = 'block'

    def height(self):
        raise NotImplementedError

    def draw(self, y):
        raise NotImplementedError


class Spacer(Block):
    def __init__(self, h):
        self.h = h

    def height(self):
        return self.h

    def draw(self, y):
        return []


class SectionHead(Block):
    name = 'section'

    def __init__(self, kicker, title, intro, colour=GREEN_D, small=False):
        self.kicker, self.title, self.intro, self.colour, self.small = kicker, title, intro, colour, small
        self.il = lines(intro, 9.4, CW)

    def height(self):
        top = 22 if self.small else 30
        return top+(text_h(len(self.il), 9.4, 12.8)+6 if self.il else 0)+8

    def draw(self, y):
        ops = text_ops(ML, y, [self.kicker.upper()], 7.2, 9, self.colour, 'bold')
        tsize = 13.0 if self.small else 17.0
        ops += text_ops(ML, y+10, [self.title], tsize, tsize+2, INK, 'bold')
        top = y+(22 if self.small else 30)
        if self.il:
            ops += text_ops(ML, top, self.il, 9.4, 12.8, INK2)
        return ops


class FindingBlock(Block):
    name = 'finding'

    def __init__(self, fid, text, figure, picture, cap, priority=1.0, required=False, count=None):
        self.fid, self.text, self.figure, self.picture, self.cap = fid, text, figure, picture, cap
        self.priority, self.required, self.count = priority, required, count
        self.title_l = lines(text['title'], TITLE, TXT_W, 'bold')
        self.body_l = lines(text['text'], BODY, TXT_W)
        self.cap_l = lines(cap, CAPTION, IMG_W)
        self.fig_h = shots_height(IMG_W-8, IMG_H-8)+10 if (figure or {}).get('kind') == 'shots' else IMG_H

    def height(self):
        left = self.fig_h+5+text_h(len(self.cap_l), CAPTION, CAP_LEAD)
        right = 18+text_h(len(self.title_l), TITLE, TITLE_LEAD)+5+text_h(len(self.body_l), BODY, LEAD)
        return max(left, right)+BLOCK_AFTER

    def draw(self, y):
        ops = []
        x = ML
        tx = ML+IMG_W+GAP
        fig, pic = self.figure or {}, self.picture
        FH = self.fig_h
        ops.append({'op': 'rect', 'x': x, 'y': y, 'w': IMG_W, 'h': FH, 'fill': '#ffffff' if fig.get('kind') != 'frame' else '#0d1a14'})
        if fig.get('kind') == 'frame' and pic:
            ops.append({'op': 'image', 'jpeg': pic['jpeg'], 'x': x, 'y': y, 'w': IMG_W, 'h': IMG_H})
            ops += label_ops(pic.get('labels') or [], x, y, IMG_W/float(pic['size'][0]))
        elif fig.get('kind') == 'shots':
            ops += shots_figure(fig, x+4, y+4, IMG_W-8, IMG_H-8, D_GOOD)
        elif fig.get('kind') == 'channels':
            ops += channels_figure(fig, x+4, y+4, IMG_W-8, IMG_H-8)
        elif fig.get('kind') == 'diagram':
            ops += diagram_figure(fig['diagram'], x+4, y+4, IMG_W-8, IMG_H-14, self.text.get('tone'))
        ops.append({'op': 'rect', 'x': x, 'y': y, 'w': IMG_W, 'h': FH, 'stroke': RULE, 'width': .6})
        ops += text_ops(x, y+FH+5, self.cap_l, CAPTION, CAP_LEAD, MUTED)
        tag = self.text.get('tag') or ''
        style = {'Strength': (GREEN_D, TINT), 'Goal scored': (GREEN_D, TINT), 'To improve': (AMBER, AMBER_T),
                 'Goal conceded': (AMBER, AMBER_T)}.get(tag, (INK2, GREY_T))
        p_ops, pw = pill(tx, y, tag.upper(), 6.4, style[0], style[1])
        ops += p_ops
        if self.count:
            ops += text_ops(tx+pw+6, y+2.2, [self.count], 7.0, 8.6, MUTED)
        ty = y+18
        ops += text_ops(tx, ty, self.title_l, TITLE, TITLE_LEAD, INK, 'bold')
        ty += text_h(len(self.title_l), TITLE, TITLE_LEAD)+5
        ops += text_ops(tx, ty, self.body_l, BODY, LEAD, INK)
        return ops


class Box(Block):
    """A tinted box: kicker and paragraph (set pieces, the data note)."""
    name = 'box'

    def __init__(self, kicker, text, size=8.4, lead=11.2, fill=GREY_T, colour=INK2, priority=.5, required=False, name='box'):
        self.kicker, self.text, self.size, self.lead, self.fill, self.colour = kicker, text, size, lead, fill, colour
        self.priority, self.required, self.name = priority, required, name
        self.tl = lines(text, size, CW-20)

    def height(self):
        return 10+11+text_h(len(self.tl), self.size, self.lead)+10+10

    def draw(self, y):
        h = self.height()-10
        ops = [rrect(ML, y, CW, h, 5, fill=self.fill)]
        ops += text_ops(ML+10, y+9, [self.kicker.upper()], 7.0, 8.6, GREEN_D, 'bold')
        ops += text_ops(ML+10, y+21, self.tl, self.size, self.lead, self.colour)
        return ops


class Training(Block):
    """WHAT TO WORK ON NEXT: two or three cards side by side."""
    name = 'training'

    def __init__(self, cards):
        self.all = list(cards)
        self.keep = len(self.all)
        self.points = 1

    @property
    def cards(self):
        return self.all[:self.keep]

    @property
    def n(self):
        return len(self.cards)

    @property
    def cw(self):
        return (CW-(self.n-1)*10)/max(1, self.n)

    def card_lines(self, c):
        w = self.cw-16
        out = [('title', lines(c['title'], 10.0, w-18, 'bold'))]
        out.append(('why', lines(c['why'], SMALL, w)))
        if c.get('focus'):
            out.append(('focus', lines('Focus: '+c['focus'], SMALL, w)))
        if c.get('exercise'):
            out.append(('exercise', lines('Exercise: '+c['exercise'], SMALL, w, 'bold')))
        if c.get('setup'):
            out.append(('point', lines(c['setup'], 7.8, w)))
        for p in (c.get('points') or [])[:self.points]:
            out.append(('point', lines('- '+p, 7.8, w)))
        return out

    def card_h(self, c):
        h = 12
        for kind, ls in self.card_lines(c):
            size, lead = (10.0, 12.4) if kind == 'title' else ((7.8, 10.2) if kind == 'point' else (SMALL, SMALL_LEAD))
            h += text_h(len(ls), size, lead)+5
        return h+8

    def height(self):
        return 16+max([self.card_h(c) for c in self.cards] or [0])+12

    def draw(self, y):
        ops = text_ops(ML, y, ['WHAT TO WORK ON NEXT'], 7.6, 9, GREEN_D, 'bold')
        top = y+16
        h = max([self.card_h(c) for c in self.cards] or [0])
        for k, c in enumerate(self.cards):
            x = ML+k*(self.cw+10)
            ops.append(rrect(x, top, self.cw, h, 6, fill=TINT))
            ops.append({'op': 'circle', 'cx': x+14, 'cy': top+16, 'r': 7.0, 'fill': GREEN})
            ops.append({'op': 'text', 'x': x+14, 'y': top+18.6, 'text': str(k+1), 'size': 8.0, 'colour': '#ffffff',
                        'font': 'bold', 'align': 'center'})
            cy = top+12
            for kind, ls in self.card_lines(c):
                if kind == 'title':
                    ops += text_ops(x+26, cy-2, ls, 10.0, 12.4, INK, 'bold')
                    cy += max(text_h(len(ls), 10.0, 12.4), 14)+5
                    continue
                size, lead = ((7.8, 10.2) if kind == 'point' else (SMALL, SMALL_LEAD))
                colour = INK if kind in ('exercise',) else (MUTED if kind == 'point' else INK2)
                ops += text_ops(x+8, cy, ls, size, lead, colour, 'bold' if kind == 'exercise' else 'regular')
                cy += text_h(len(ls), size, lead)+5
        return ops

    def trim(self):
        if self.points > 0:
            self.points -= 1
            return True
        return False

    def fewer(self):
        """One card less (the last, the least supported priority), never under two."""
        if self.keep > 2:
            self.keep -= 1
            return True
        return False


NO_ITEMS = {0: 'Nothing stood out clearly enough in what was seen to name it here.',
            1: 'Nothing came up often or clearly enough in what was seen to name a priority.'}


class Overview(Block):
    """Page 1's title block, stat tiles, summary and the two lists (always together)."""
    name = 'overview'

    def __init__(self, head, tiles, summary, well, work, missing=''):
        self.head, self.tiles, self.summary, self.well, self.work = head, tiles, summary, well, work
        self.sl = lines(summary, 9.6, CW)
        self.ml = lines(missing, 7.8, CW) if missing else []
        self.colw = (CW-22)/2
        self.none = {k: lines(NO_ITEMS[k], SMALL, self.colw-14) for k, items in ((0, well), (1, work)) if not items}

    def item_lines(self, item):
        return lines(item[0], 9.2, self.colw-14, 'bold'), lines(item[1], SMALL, self.colw-14)

    def list_h(self, items, k=None):
        h = 16
        if k in self.none:
            h += text_h(len(self.none[k]), SMALL, SMALL_LEAD)+8
        for it in items:
            a, b = self.item_lines(it)
            h += text_h(len(a), 9.2, 11.6)+2+text_h(len(b), SMALL, SMALL_LEAD)+8
        return h

    def height(self):
        h = 96
        if self.tiles:
            h += 64
        if self.ml:
            h += text_h(len(self.ml), 7.8, 10.2)+10
        h += 18+text_h(len(self.sl), 9.6, 13.4)+14
        h += max(self.list_h(self.well, 0), self.list_h(self.work, 1))+6
        return h

    def draw(self, y):
        H = self.head
        ops = text_ops(ML, y, ['POST-MATCH COACHING REPORT'], 7.6, 9, GREEN_D, 'bold')
        ops += text_ops(ML, y+13, [H['title']], 21.0, 24, INK, 'bold')
        if H.get('score'):
            ops += text_ops(ML+CW, y+11, [H['score']], 24.0, 26, INK, 'bold', 'right')
            ops += text_ops(ML+CW, y+40, ['final score'], 7.0, 8.6, MUTED, 'regular', 'right')
        ops += text_ops(ML, y+44, [H['for']], 10.0, 12, INK2, 'bold')
        ops += text_ops(ML, y+59, [H['meta']], 8.6, 11, MUTED)
        if H.get('note'):
            ops += text_ops(ML, y+72, [H['note']], 7.8, 10, MUTED)
        ops.append(path([(ML, y+88), (ML+CW, y+88)], stroke=RULE, width=.8))
        top = y+96
        if self.tiles:
            n = len(self.tiles)
            gap = 8.0
            tw = (CW-(n-1)*gap)/n
            for k, t in enumerate(self.tiles):
                x = ML+k*(tw+gap)
                ops.append(rrect(x, top, tw, 54, 5, fill=TINT))
                ops += text_ops(x+8, top+7, [t['label'].upper()], 6.4, 8, GREEN_D, 'bold')
                ops += text_ops(x+8, top+19, [t['value']], 17.0, 19, INK, 'bold')
                if t.get('other'):
                    ops += text_ops(x+8+P.text_width(t['value'], 17.0, 'bold')+5, top+26.5, [t['other']], 7.6, 9, MUTED)
                if t.get('note'):
                    ops += text_ops(x+8, top+41, [t['note']], 6.4, 8, MUTED)
            top += 64
        if self.ml:
            ops += text_ops(ML, top-2, self.ml, 7.8, 10.2, MUTED)
            top += text_h(len(self.ml), 7.8, 10.2)+10
        ops += text_ops(ML, top, ['MATCH SUMMARY'], 7.6, 9, GREEN_D, 'bold')
        top += 14
        ops += text_ops(ML, top, self.sl, 9.6, 13.4, INK)
        top += text_h(len(self.sl), 9.6, 13.4)+18
        for k, (title, items, colour) in enumerate((('WHAT WENT WELL', self.well, GREEN), ('MAIN IMPROVEMENT PRIORITIES', self.work, '#e39a2d'))):
            x = ML+k*(self.colw+22)
            ops += text_ops(x, top, [title], 7.6, 9, GREEN_D if k == 0 else AMBER, 'bold')
            cy = top+16
            if k in self.none:
                ops += text_ops(x, cy, self.none[k], SMALL, SMALL_LEAD, MUTED)
            for it in items:
                a, b = self.item_lines(it)
                ops.append({'op': 'rect', 'x': x, 'y': cy+2.2, 'w': 6, 'h': 6, 'fill': colour})
                ops += text_ops(x+14, cy, a, 9.2, 11.6, INK, 'bold')
                cy += text_h(len(a), 9.2, 11.6)+2
                ops += text_ops(x+14, cy, b, SMALL, SMALL_LEAD, INK2)
                cy += text_h(len(b), SMALL, SMALL_LEAD)+8
        return ops


class Shapes(Block):
    """The team's shape with and without the ball (page 1), when the formations are clear or likely."""
    name = 'shapes'
    required = False
    priority = .6

    def __init__(self, items, note, facts=()):
        self.items, self.note, self.facts = items, note, list(facts)
        self.nl = lines(note, 7.4, CW)

    def height(self):
        w = (CW-20)/2
        return 16+14+w*68/105+12+text_h(len(self.nl), 7.4, 9.4)+10

    def draw(self, y):
        ops = text_ops(ML, y, ['TEAM SHAPE'], 7.6, 9, GREEN_D, 'bold')
        w = (CW-20)/2
        h = 0
        for k, it in enumerate(self.items[:2]):
            o, hh = formation_figure(it['phase'], ML+k*(w+20), y+16, w, it['title'], line_m=it.get('line'))
            ops += o
            h = max(h, hh)
        if len(self.items) == 1 and self.facts:
            fx, fy = ML+w+20, y+30
            for label, value in self.facts:
                ops += text_ops(fx, fy, [label.upper()], 6.6, 8, GREEN_D, 'bold')
                ops += text_ops(fx, fy+10, [value], 11.0, 13, INK, 'bold')
                fy += 34
        ops += text_ops(ML, y+16+h+2, self.nl, 7.4, 9.4, MUTED)
        return ops


class HalfTable(Block):
    """Page 1's match by half: a compact table, the team's figure first and the opponents' after 'v'."""
    name = 'halves'
    required = False
    priority = .3

    def __init__(self, heads, rows, team, opp):
        self.heads, self.rows, self.team, self.opp = heads, rows, team, opp

    def height(self):
        return 16+16+len(self.rows)*15+10

    def draw(self, y):
        ops = text_ops(ML, y, ['BY HALF'], 7.6, 9, GREEN_D, 'bold')
        ops += text_ops(ML+110, y, [f'{self.team} first, {self.opp} after v'], 7.0, 9, MUTED)
        top = y+16
        cols = [ML+150, ML+330]
        for k, h in enumerate(self.heads):
            ops += text_ops(cols[k], top, [h.upper()], 6.8, 8, INK2, 'bold')
        ops.append(path([(ML, top+12), (ML+CW, top+12)], stroke=RULE, width=.6))
        ry = top+16
        for label, vals in self.rows:
            ops += text_ops(ML, ry+1, [label], 8.4, 10, INK2)
            for k, (a, b) in enumerate(vals):
                ops += text_ops(cols[k], ry, [a], 9.4, 11, INK, 'bold')
                ops += text_ops(cols[k]+P.text_width(a, 9.4, 'bold')+5, ry+1.2, [f'v {b}'], 8.0, 10, MUTED)
            ry += 15
        return ops


# ---------------------------------------------------------------- pages
def fit(blocks, room):
    """(kept, dropped): the blocks that fit the room. Losses in order of cost until they fit: a low-priority box (set
    pieces), then the training cards' coaching point, then a third training card, then optional findings, the
    lowest-ranked first. Then every loss that is no longer needed is undone, the most valuable first. Text is never made
    smaller."""
    kept = list(blocks)
    order = {id(b): k for k, b in enumerate(blocks)}
    steps = []

    def total():
        return sum(b.height() for b in kept)

    def drop(pred):
        cands = [b for b in kept if not b.required and pred(b)]
        if not cands:
            return False
        v = min(cands, key=lambda b: b.priority)
        kept.remove(v)
        steps.append(('drop', v))
        return True
    while total() > room:
        if drop(lambda b: not isinstance(b, (FindingBlock, Training)) and b.priority < .4):
            continue
        trainer = next((b for b in kept if isinstance(b, Training)), None)
        if trainer is not None and trainer.trim():
            steps.append(('trim', trainer))
            continue
        if trainer is not None and trainer.fewer():
            steps.append(('fewer', trainer))
            continue
        if drop(lambda b: True):
            continue
        break

    def value(step):
        kind, b = step
        if kind == 'trim':
            return 2.0
        if kind == 'fewer':
            return 2.5
        return (3.0 if isinstance(b, FindingBlock) else 1.0)+float(b.priority)
    for kind, b in sorted(steps, key=lambda s: -value(s)):
        if kind == 'drop':
            kept.append(b)
            kept.sort(key=lambda x: order[id(x)])
            if total() > room:
                kept.remove(b)
        elif kind == 'fewer':
            b.keep += 1
            if total() > room:
                b.keep -= 1
        else:
            b.points += 1
            if total() > room:
                b.points -= 1
    ids = {id(b) for b in kept}
    return kept, [b for b in blocks if id(b) not in ids]


def header_ops(match_line):
    ops = text_ops(ML, HEAD_Y-8, ['PITCHIQ  ·  POST-MATCH REPORT'], 6.8, 8, GREEN_D, 'bold')
    ops += text_ops(ML+CW, HEAD_Y-8, [match_line], 6.8, 8, MUTED, 'regular', 'right')
    ops.append(path([(ML, HEAD_Y+4), (ML+CW, HEAD_Y+4)], stroke=RULE, width=.6))
    return ops


def footer_ops(page, total, left):
    ops = [path([(ML, FOOT_Y-10), (ML+CW, FOOT_Y-10)], stroke=RULE, width=.6)]
    ops += text_ops(ML, FOOT_Y-6, [left], 6.6, 8, MUTED)
    ops += text_ops(ML+CW, FOOT_Y-6, [f'Page {page} of {total}'], 6.6, 8, MUTED, 'regular', 'right')
    return ops


def render(pages, meta):
    """The PDF's bytes and what was placed: pages is a list of block lists (page 1 first)."""
    room = BOTTOM-TOP
    placed, dropped_all = [], []
    fitted = []
    for blocks in pages:
        kept, dropped = fit(blocks, room)
        fitted.append(kept)
        dropped_all += dropped
    doc = P.Document(title=meta.get('title'), subject=meta.get('subject'), author='PitchIQ', created=meta.get('created'))
    total = len(fitted)
    for k, kept in enumerate(fitted):
        page = doc.add_page()
        ops = header_ops(meta.get('matchLine', ''))
        y = TOP
        names = []
        for b in kept:
            ops += b.draw(y)
            y += b.height()
            names.append(getattr(b, 'fid', None) or b.name)
        ops += footer_ops(k+1, total, meta.get('footer', ''))
        doc.add(page, ops)
        placed.append({'blocks': names, 'used': round(y-TOP, 1), 'room': round(room, 1)})
    data = doc.build()
    texts = [op['text'] for blocks in doc.pages for op in blocks if op.get('op') == 'text']
    return data, {'pages': placed, 'dropped': [getattr(b, 'fid', None) or b.name for b in dropped_all],
                  'stats': dict(doc.stats), 'texts': texts}
