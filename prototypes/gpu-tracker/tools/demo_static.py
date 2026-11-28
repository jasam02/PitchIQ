"""The static demo (a prototype): a website that looks and plays like the app on a stretch of each demo match, with
nothing behind it (no server, no GPU): any static web host can serve the folder it writes, and it also opens from disk.

    python tools/demo_static.py receive --work WORK_DIR [--port 8797]
    python tools/demo_static.py build --demo DEMO_DIR --out SITE_DIR [--work WORK_DIR] --clip pro@5335-5920 --clip amateur@570-1175

The site is the app's own page (its stylesheet and its markup as the running demo drew them) with:
- Tracking: the clip (H.264, 960 px, no sound) and the run's own boxes, labels, ball and pitch outline for its frames,
  drawn as the app draws them; a key moment plays as the app's moment player plays it (coaching.js draws the
  annotation from the moment's own overlay data);
- 2D match: the app's tactical.js on the same frames (the stabilized positions, the camera footprint);
- Analytics and Coaching report: snapshots of the app's views (their canvases kept as pictures), switched by their
  own tabs and team choices.

build reads DEMO_DIR (tools/demo_setup.py's folder: demo.json, app/runs with the copied matches) and asks each match's
running demo server for its corrected match index (/api/match/index: the names the page shows), its possession record
and both teams' key moments, cuts the clips with ffmpeg, and writes SITE_DIR/data/<id>/{clip.mp4, poster.jpg, clip.js,
snaps.js} next to the page (tools/static_demo: index.html, site.js, site.css; the app's tactical.js, coaching.js and
stylesheet are copied from this folder). The data are scripts, not JSON files, so that the folder also works opened
from disk (file://).

WORK_DIR (default: the site folder's name + '-work', beside it) keeps what the site is built from, so that SITE_DIR
holds only what is served:
- <id>/snap/<name>.html: the snapshots `receive` stores from tools/static_demo/capture.js (run in the browser on the
  running demo); build packs them into snaps.js;
- polish.json: the hand-made presentation of each match for the prototype (site.js applies it; nothing here changes
  the app or its results): {"<id>": {"teams": {"A": name, "B": name}, "possession": {"A": %, "B": %, "contested": %},
  "moments": {"A": [moment ids], "B": [...]}, "more": {"A": [...], "B": [...]}, "hideGoals": bool,
  "hideProfile": bool, "hideAnonymous": bool (the 2D board's '?' markers; their boxes stay, unlabelled)}}.
  "moments" are the headline moments kept in the report (their cards
  as the app drew them), "more" the compact ones kept under them; without "moments" every moment inside the clip is
  kept. Labels lose the app's provisional '?' ('A-07?' -> 'A-07'); people without a slot ('A-?') go unlabelled.

A clip may span segments of its match; the frames of each segment are its own (cut) range. Times are the source
video's; clip time 0 is the first frame the cut keeps.
"""
import argparse
import gzip
import json
import math
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT/'tools'/'static_demo'
STATE = {'confirmed': 0, 'candidate': 1, 'uncertain': 2, 'unknown': 3}   # nontarget, rejected and referees are left out
# the snapshots the page shows: the app's markup, the possession row and dashboard, the coaching report by team (the
# analytics are live: analytics.js and teamshape.js on analytics.js data)
SNAPS = ['header', 'main', 'possession', 'an_possession', 'coach_A', 'coach_A_more', 'coach_B', 'coach_B_more']
SOURCE = {'model': 'm', 'calibration': 'c'}
LEVEL = {'LOW': 'L', 'MEDIUM': 'M', 'HIGH': 'H'}
VIDEO = {'width': 960, 'crf': 30}


def q(v, scale=1000):
    """A normalized number as an integer (thousandths by default): the compact form of the clip data."""
    return int(round(float(v)*scale))


def valid_xy(p):
    return isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p)


def get_json(url):
    with urllib.request.urlopen(url, timeout=120) as r:
        return json.loads(r.read().decode('utf-8'))


def get_answer(url):
    """A recorded answer, or the server's refusal as the page would show it ({'error': message}; the page's api
    rejects with it, as the app's does)."""
    try:
        return get_json(url)
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read().decode('utf-8')).get('error')
        except (ValueError, AttributeError):
            message = None
        print(f'  {e.code} {url.split("?")[0]}: {message}', flush=True)
        return {'error': message or f'Not available ({e.code}).'}


def resolve(aliases, a):
    """A fragment's person (the corrected index's aliases, followed as match.js follows them)."""
    f = a
    for _ in range(32):
        nxt = aliases.get(f)
        if nxt is None or nxt == f:
            break
        f = nxt
    return f


def clean_label(d):
    """The prototype's label: the slot without the app's provisional mark ('A-07?' -> 'A-07', 'GK-A?' -> 'GK-A'); a
    person without a slot ('A-?', '?') goes unlabelled (empty)."""
    if not isinstance(d, str):
        return d
    m = re.fullmatch(r'((?:[AB]-\d{1,3})|(?:GK-[AB]))\?', d)
    if m:
        return m.group(1)
    if re.fullmatch(r'(?:[AB]-)?\?', d):
        return ''
    return d


def parse_clip(spec):
    m = re.fullmatch(r'([a-z0-9_-]{1,32})@(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)', spec)
    if not m or float(m.group(3)) <= float(m.group(2)):
        raise ValueError(f'clip {spec!r}: expected id@START-END in seconds, END after START')
    return m.group(1), float(m.group(2)), float(m.group(3))


def rank(kind):
    return {'O': 3, 'I': 2, 'P': 1}.get(kind, 0)


class Names:
    """The corrected index's people: who a fragment is, whether it is out, its team and its (clean) label."""

    def __init__(self, index):
        self.aliases = index.get('aliases') or {}
        self.roster = {p['matchId']: p for p in index.get('roster') or [] if isinstance(p.get('matchId'), str)}
        self.excluded = set(index.get('excluded') or []) | {k for k, p in self.roster.items() if p.get('excluded')}
        self.overrides = {k: v for k, v in (index.get('teamOverrides') or {}).items() if v in ('A', 'B')}

    def person(self, a):
        return resolve(self.aliases, a)

    def out(self, a, f):
        return a in self.excluded or f in self.excluded

    def label(self, pid):
        if not isinstance(pid, str) or not pid:
            return None
        r = self.roster.get(self.person(pid)) or {}
        return clean_label(r.get('display') or pid)

    def team(self, f, fallback=None):
        r = self.roster.get(f) or {}
        return self.overrides.get(f) or (r.get('team') if r.get('team') in ('A', 'B') else fallback)


def segment_spans(index, t0, t1):
    """The segments of the match that own part of [t0, t1], with the part each owns: [(segment, lo, hi, last)]."""
    spans = []
    for s in sorted(index['segments'], key=lambda s: s['start']):
        lo, hi = max(t0, s['start']), min(t1, s['end'])
        if hi > lo:
            spans.append((s, lo, hi))
    if not spans:
        raise SystemExit(f'no segment of the match owns {t0}-{t1}')
    return [(s, lo, hi, k == len(spans) - 1) for k, (s, lo, hi) in enumerate(spans)]


def stabilized_cols(view, keep, names):
    """A view's stabilized positions for the kept frames, by person (joined fragments merged frame by frame: observed
    over interpolated over predicted, as match.js merges them), and its anonymous tracks."""
    block = view.get('stabilized') or {}
    ids = block.get('ids') or {}
    if not ids or len(block.get('frameTimes') or []) != len(view['frames']):
        return {}, {}, ''
    merged = {}
    for a, col in ids.items():
        f = names.person(a)
        if names.out(a, f) or f not in names.roster:
            continue
        xs, ys, kinds, sig = col.get('x') or [], col.get('y') or [], col.get('kind') or [], col.get('sigma') or []
        sl = {'x': [xs[i] for i in keep], 'y': [ys[i] for i in keep], 'kind': [kinds[i] if i < len(kinds) else 'U' for i in keep],
              'sigma': [sig[i] if i < len(sig) else None for i in keep]}
        own = a == f
        if f not in merged:
            merged[f] = (own, sl)
            continue
        base_own, base = merged[f]
        first, second = (sl, base) if own and not base_own else (base, sl)
        for i in range(len(keep)):
            if rank(second['kind'][i]) > rank(first['kind'][i]):
                for k in ('x', 'y', 'kind', 'sigma'):
                    first[k][i] = second[k][i]
        merged[f] = (base_own or own, first)
    anon = {}
    for key, col in (block.get('anonymous') or {}).items():
        if col.get('team') not in ('A', 'B'):
            continue
        kinds = col.get('kind') or []
        anon[key] = {'team': col['team'], 'x': [col['x'][i] for i in keep], 'y': [col['y'][i] for i in keep],
                     'kind': [kinds[i] if i < len(kinds) else 'U' for i in keep], 'sigma': [None]*len(keep)}
    return {f: sl for f, (_, sl) in merged.items()}, anon, str(block.get('method') or '')


def runs_of(col, scale=1000):
    """A column as runs of frames with a position: [[first frame, kinds, xs, ys]] (compact: no 'U' frames)."""
    runs, cur = [], None
    for i, (k, x, y) in enumerate(zip(col['kind'], col['x'], col['y'])):
        if k in ('O', 'I', 'P') and isinstance(x, (int, float)) and isinstance(y, (int, float)):
            if cur is None or cur[0] + len(cur[1]) != i:
                cur = [i, '', [], []]
                runs.append(cur)
            cur[1] += k
            cur[2].append(q(x, scale))
            cur[3].append(q(y, scale))
    return runs


# the side of a detected boundary line the pitch lies on (an offset from the line's middle, normalized frame units)
FIELD_KEEP = {'far': (0.0, .2), 'near': (0.0, -.2), 'left': (.2, 0.0), 'right': (-.2, 0.0)}


def _clip_half(poly, a, b, keep):
    """The part of a polygon on the side of the line through a and b where `keep` lies (Sutherland-Hodgman)."""
    side = lambda p: (b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])
    want = side(keep)
    if abs(want) < 1e-12:
        return poly
    out = []
    for k, cur in enumerate(poly):
        prev = poly[k-1]
        sc, sp = side(cur)*want, side(prev)*want
        if (sc >= 0) != (sp >= 0):
            u = sp/(sp - sc)
            out.append((prev[0] + u*(cur[0]-prev[0]), prev[1] + u*(cur[1]-prev[1])))
        if sc >= 0:
            out.append(cur)
    return out


FIELD_MAX_AGE = .5     # s: a line the detector carried longer than this is not used
# measurements (about 0.2 s apart) a side's line is still used after the detector last found it: the touchlines
# hardly move in the picture while the camera pans (it is high and wide), and the far one keeps the outline off
# advertising boards whose LEDs show green; a goal line moves with every pan, so it is only bridged over a miss
FIELD_HOLD = {'far': 15, 'near': 5, 'left': 2, 'right': 2}


def fresh_lines(pitch, max_age=FIELD_MAX_AGE):
    """The boundary lines the detector found in this measurement (carried ones only while fresh), by side."""
    return {l['side']: l for l in pitch.get('lines') or []
            if l.get('side') in FIELD_KEEP and (l.get('age') or 0) <= max_age and valid_xy(l.get('a')) and valid_xy(l.get('b'))}


def field_outline(pitch, lines=None):
    """The prototype's pitch boundary (polish.json 'fieldOutline': 'grass'): the grass the detector saw in the frame
    (its hull: below the boards, out to the frame's edges) cut by the boundary lines it found (the far and near
    touchlines, the goal lines: `lines`, default this measurement's fresh ones). It never takes the registration's
    outline, which a wrong camera model draws straight through the pitch. None when there is no grass to show."""
    poly = [(float(p[0]), float(p[1])) for p in pitch.get('grass') or [] if valid_xy(p)]
    if len(poly) < 3:
        return None
    for line in (fresh_lines(pitch).values() if lines is None else lines):
        off = FIELD_KEEP.get(line.get('side'))
        if not off:
            continue
        a, b = line['a'], line['b']
        poly = _clip_half(poly, a, b, ((a[0]+b[0])/2 + off[0], (a[1]+b[1])/2 + off[1]))
        if len(poly) < 3:
            return None
    return [[min(1.0, max(0.0, x)), min(1.0, max(0.0, y))] for x, y in poly]


FIELD_COLUMNS = 97     # the field outline's edges are smoothed on this many columns across the frame
FIELD_WINDOW = 2       # measurements on each side whose median a column takes


def _span_at(poly, x):
    """Where the vertical line at x enters and leaves a polygon (top, bottom), or None."""
    ys = []
    for k in range(len(poly)):
        (x1, y1), (x2, y2) = poly[k-1], poly[k]
        if x1 != x2 and (x1 - x)*(x2 - x) <= 0:
            ys.append(y1 + (x - x1)*(y2 - y1)/(x2 - x1))
    return (min(ys), max(ys)) if len(ys) >= 2 else None


def smooth_fields(polys, window=FIELD_WINDOW, columns=FIELD_COLUMNS, tolerance=2.0):
    """Field outlines of consecutive measurements made steady: each one's top and bottom edge on fixed columns, each
    column the median of the measurements around it (centred: no lag while the camera pans, and a blip of one or two
    measurements - a board whose LEDs show green, a line found once - is gone), drawn back as a polygon simplified to
    `tolerance` thousandths of the frame. A measurement without an outline stays without one."""
    import cv2
    import numpy as np
    xs = [min(max(j/(columns - 1), 1e-4), 1 - 1e-4) for j in range(columns)]
    spans = []
    for poly in polys:
        if not poly or len(poly) < 3:
            spans.append(None)
            continue
        s = np.full((columns, 2), np.nan)
        for j, x in enumerate(xs):
            r = _span_at(poly, x)
            if r:
                s[j] = r
        spans.append(s)
    out = []
    for k, s in enumerate(spans):
        if s is None:
            out.append(None)
            continue
        near = np.stack([spans[j] for j in range(max(0, k - window), min(len(spans), k + window + 1)) if spans[j] is not None])
        with np.errstate(all='ignore'):
            med = np.where(np.isnan(near), np.inf, near)
            counts = (~np.isnan(near[:, :, 0])).sum(axis=0)
            med = np.sort(med, axis=0)
            mid = np.take_along_axis(med, ((counts - 1)//2)[None, :, None].repeat(2, axis=2), axis=0)[0]
        mid[np.isnan(s[:, 0])] = np.nan          # a column outside this measurement's field stays out
        inside = ~np.isnan(mid[:, 0]) & np.isfinite(mid[:, 0])
        runs, start = [], None
        for j in range(columns + 1):
            if j < columns and inside[j]:
                start = j if start is None else start
            elif start is not None:
                runs.append((start, j))
                start = None
        if not runs:
            out.append(None)
            continue
        a, b = max(runs, key=lambda r: r[1] - r[0])
        if b - a < 2:
            out.append(None)
            continue
        edge = lambda j: 0.0 if j == 0 else 1.0 if j == columns - 1 else xs[j]
        ring = [(edge(j), mid[j, 0]) for j in range(a, b)] + [(edge(j), mid[j, 1]) for j in range(b - 1, a - 1, -1)]
        pts = np.array([[x*1000, y*1000] for x, y in ring], np.float32).reshape(-1, 1, 2)
        simple = cv2.approxPolyDP(pts, tolerance, True).reshape(-1, 2)/1000.0
        out.append([[float(min(1.0, max(0.0, x))), float(min(1.0, max(0.0, y)))] for x, y in simple])
    return out


def clip_data(views, index, t0, t1, polish=None):
    """The frames of [t0, t1] (several segments' views, each over its own range) as the page draws them, compact:
    per frame its time (ms from t0), its people [person, x, y, w, h, state] (renamed as the page renames them), the
    ball, the camera footprint, the pitch outline where it was measured; the stabilized positions and the 2D roster."""
    polish = polish or {}
    names = Names(index)
    people, at = [], {}

    def ref(p):
        a = p.get('id')
        if a is None:
            key = (None, clean_label(p.get('display') or '?'), p.get('team'), p.get('role'))
        else:
            f = names.person(a)
            if names.out(a, f):
                return None
            r = names.roster.get(f) or {}
            key = (f, clean_label(r.get('display') or p.get('display') or f), names.overrides.get(f) or p.get('team'), p.get('role'))
        if key not in at:
            at[key] = len(people)
            people.append({'id': key[0], 'display': key[1], 'team': key[2], 'role': key[3]})
        return at[key]

    times, cal, rows_all, balls, views_out, outlines = [], [], [], [], [], []
    held = {}   # the field outline's boundary lines by side: [line, measurements since it was seen]
    fields = []   # (place in outlines, field outline) of the measurements with one
    stab, anon_all, method, total = {}, {}, '', 0
    for view, lo, hi, last in views:
        keep = [i for i, f in enumerate(view['frames']) if lo - 1e-6 <= f['time'] and (f['time'] < hi - 1e-6 or (last and f['time'] <= hi + 1e-6))]
        for i in keep:
            f = view['frames'][i]
            n = len(times)
            times.append(int(round((f['time'] - t0)*1000)))
            cal.append('1' if f.get('calibrated') else '0')
            rows = []
            for p in f.get('people') or []:
                state = p.get('state')
                if state not in STATE or p.get('role') == 'REFEREE' or not isinstance(p.get('box'), list):
                    continue
                k = ref(p)
                if k is not None:
                    rows += [k, *[q(v) for v in p['box']], STATE[state]]
            rows_all.append(rows)
            b, ball = 0, f.get('ball') or {}
            if ball.get('state') in ('TRACKED', 'MISSING') and valid_xy(ball.get('center')) and isinstance(ball.get('box'), list):
                pp = ball.get('pitch') if valid_xy(ball.get('pitch')) else None
                b = [1 if ball['state'] == 'TRACKED' else 2, q(ball['center'][0]), q(ball['center'][1]), q(ball['box'][2]),
                     q(ball.get('confidence') or 0, 100), q(pp[0]) if pp else -1, q(pp[1]) if pp else -1, q(ball.get('pitchConfidence') or 0, 100)]
            balls.append(b)
            v = f.get('view')
            views_out.append([q(c) for xy in v for c in xy] if isinstance(v, list) and len(v) >= 3 else 0)
            pitch = f.get('pitch')
            if isinstance(pitch, dict):   # measured here: the outline, or none (an unreliable one hides the earlier)
                field = None
                if polish.get('fieldOutline') == 'grass' and pitch.get('reliable'):
                    seen = fresh_lines(pitch)
                    for side in [s for s in held if s not in seen]:
                        held[side][1] += 1
                        if held[side][1] > FIELD_HOLD.get(side, 2):
                            del held[side]
                    held.update({side: [line, 0] for side, line in seen.items()})
                    field = field_outline(pitch, [h[0] for h in held.values()])
                if field:   # smoothed with its neighbours once all are known (below)
                    fields.append((len(outlines), field))
                    outlines.append([n])
                    continue
                pts = pitch.get('polygon') or []
                if pitch.get('reliable') and len(pts) >= 3:
                    step = 2 if len(pts) > 30 else 1
                    pts = pts[::step] + ([pts[-1]] if (len(pts)-1) % step else [])
                    outlines.append([n, SOURCE.get(pitch.get('source'), 'o'), LEVEL.get(pitch.get('level'), 'M'), [q(c) for xy in pts for c in xy]])
                else:
                    outlines.append([n])
        cols, anon, m = stabilized_cols(view, keep, names)
        method = method or m
        for f, col in cols.items():
            if f not in stab:
                stab[f] = {'kind': ['U']*total, 'x': [None]*total, 'y': [None]*total, 'sigma': [None]*total}
            for k in ('kind', 'x', 'y', 'sigma'):
                stab[f][k] += col[k]
        for f in stab:
            if f not in cols:
                for k, fill in (('kind', 'U'), ('x', None), ('y', None), ('sigma', None)):
                    stab[f][k] += [fill]*len(keep)
        if not polish.get('hideAnonymous'):
            for key, col in anon.items():
                anon_all[f'{total}:{key}'] = {'team': col['team'], 'runs': [[r[0] + total, *r[1:]] for r in runs_of(col)]}
        total += len(keep)
    # the field outlines made steady with their neighbours, drawn as the detector's own (solid, the legend's colour)
    for (slot, _), poly in zip(fields, smooth_fields([p for _, p in fields])):
        if poly and len(poly) >= 3:
            outlines[slot] = [outlines[slot][0], 'o', 'H', [q(c) for xy in poly for c in xy]]
    if len(times) < 2:
        raise SystemExit(f'no frames between {t0} and {t1}')
    ids = {}
    for f, col in stab.items():
        sig = [[i, round(max(s), 1)] for i, (k, s) in enumerate(zip(col['kind'], col['sigma'])) if k in ('P', 'I') and isinstance(s, list) and s]
        ids[f] = {'team': names.team(f), 'runs': runs_of(col), 'sig': sig}
    shown = {p['id'] for p in people if p['id']} | set(ids)
    match = {'players': [], 'goalkeepers': []}
    for f in sorted(shown):
        r = names.roster.get(f) or {}
        # tactical.js labels a marker `display || id`: a person without a slot gets an invisible label, not the id
        entry = {'id': f, 'display': clean_label(r.get('display') or f) or '\u200b', 'team': names.team(f)}
        (match['goalkeepers'] if r.get('role') == 'GOALKEEPER' else match['players']).append(entry)
    return {'people': people, 't': times, 'cal': ''.join(cal), 'p': rows_all, 'b': balls, 'v': views_out, 'pg': outlines,
            'stab': {'method': method, 'ids': ids, 'anonymous': anon_all}, 'match': match}


def fit_outline(Hm, size, width, height, margin=.02, tolerance=2.0):
    """The painted pitch's outline in the frame from a camera fit (soccer.field.outline: the part of the pitch
    rectangle in front of the camera), cut to the frame (a `margin` beyond its edges) and simplified to `tolerance`
    thousandths: normalized points, or None when the pitch is not in view."""
    import cv2
    import numpy as np
    from soccer import field
    poly = field.outline(Hm, size, width, height, samples=48)
    if not poly or len(poly) < 3:
        return None
    lo, hi = -margin, 1 + margin
    for a, b, keep in (((lo, 0), (lo, 1), (.5, .5)), ((hi, 0), (hi, 1), (.5, .5)), ((0, lo), (1, lo), (.5, .5)), ((0, hi), (1, hi), (.5, .5))):
        poly = _clip_half(poly, a, b, keep)
        if len(poly) < 3:
            return None
    pts = np.array([[x*1000, y*1000] for x, y in poly], np.float32).reshape(-1, 1, 2)
    simple = cv2.approxPolyDP(pts, tolerance, True).reshape(-1, 2)/1000.0
    return [[float(x), float(y)] for x, y in simple] if len(simple) >= 3 else None


def reregister(data, homs, width, height, ends=None, smooth=3, bridge=25, sigma=3.0, keeper_reach=40.0, outline=None, outline_step=5):
    """The clip's 2D from corrected camera fits (WORK/<id>/registration.npz, polish.json 'registration': per clip frame
    the homography, world metres -> pixels, NaN where there is none) instead of the run's, whose wrong camera model
    put the players in the wrong places: the calibrated flags, the camera footprint, the ball's pitch position and
    every identity's 2D position (its foot point through the fit, smoothed over +-`smooth` frames, a gap of up to
    `bridge` frames bridged as an estimate with `sigma` metres). A goalkeeper seen more than `keeper_reach` metres
    from the goal its team defends (ends: {'left': team, 'right': team}) is someone else the tracker took for him
    (an assistant referee on the touchline): those sightings are left out. With outline 'fit' the pitch boundary is
    drawn from the fits too (every `outline_step` frames, as the run measured it). The image (boxes, ball) is not
    touched."""
    import numpy as np
    sys.path.insert(0, str(ROOT))
    from soccer import field, geometry, visibility
    size = field.PitchSize()
    n = len(data['t'])
    fits = [None if i >= len(homs) or not np.isfinite(homs[i]).all() else
            field.orient(np.asarray(homs[i], np.float64).reshape(3, 3), width, height) for i in range(n)]
    data['cal'] = ''.join('1' if Hm is not None else '0' for Hm in fits)
    views = []
    for Hm in fits:
        v = visibility.view_polygon(Hm, width, height, size) if Hm is not None else None
        views.append([q(c) for xy in v for c in xy] if v and len(v) >= 3 else 0)
    data['v'] = views
    if outline == 'fit':
        pg = []
        for i in range(0, n, outline_step):
            poly = fit_outline(fits[i], size, width, height) if fits[i] is not None else None
            pg.append([i, 'o', 'H', [q(c) for xy in poly for c in xy]] if poly else [i])
        data['pg'] = pg
    to_pitch = lambda Hm, x, y: field.to_pitch(Hm, size, (x*width, y*height))
    for i, b in enumerate(data['b']):
        if not b:
            continue
        p = to_pitch(fits[i], b[1]/1000, b[2]/1000) if fits[i] is not None else None
        b[5], b[6], b[7] = (q(p[0]), q(p[1]), 80) if p else (-1, -1, 0)
    people = data['people']
    own_goal = {team: (0.0 if side == 'left' else 1.0) for side, team in (ends or {}).items() if team in ('A', 'B')}
    xs, ys = {}, {}
    for i, rows in enumerate(data['p']):
        if fits[i] is None:
            continue
        seen = {}
        for k in range(0, len(rows) - 5, 6):
            person = people[rows[k]]
            if not person['id'] or rows[k+5] not in (STATE['confirmed'], STATE['uncertain']):
                continue
            fx, fy = geometry.foot_point([v/1000 for v in rows[k+1:k+5]])
            p = to_pitch(fits[i], fx, fy)
            if p and person['role'] == 'GOALKEEPER' and person['team'] in own_goal and \
                    abs(p[0] - own_goal[person['team']])*size.length > keeper_reach:
                continue
            if p:
                seen.setdefault(person['id'], []).append(p)
        for f, ps in seen.items():
            if f not in xs:
                xs[f], ys[f] = np.full(n, np.nan), np.full(n, np.nan)
            xs[f][i], ys[f][i] = float(np.mean([p[0] for p in ps])), float(np.mean([p[1] for p in ps]))
    teams = {p['id']: p['team'] for p in people if p['id']}
    old = (data.get('stab') or {}).get('ids') or {}
    ids = {}
    kernel = np.ones(2*smooth + 1)
    for f in xs:
        x, y = xs[f], ys[f]
        seen = np.isfinite(x)
        kind = np.where(seen, 'O', 'U').astype(object)
        idx = np.nonzero(seen)[0]
        for a, b in zip(idx[:-1], idx[1:]):      # a short gap: the straight way between the two sightings
            if 1 < b - a <= bridge + 1:
                u = (np.arange(a + 1, b) - a)/(b - a)
                x[a+1:b], y[a+1:b] = x[a] + u*(x[b] - x[a]), y[a] + u*(y[b] - y[a])
                kind[a+1:b] = 'I'
        valid = np.isfinite(x)
        count = np.convolve(valid.astype(float), kernel, 'same')
        sx = np.convolve(np.where(valid, x, 0.0), kernel, 'same')/np.maximum(count, 1)
        sy = np.convolve(np.where(valid, y, 0.0), kernel, 'same')/np.maximum(count, 1)
        col = {'kind': [str(k) for k in kind], 'x': [float(v) if ok else None for v, ok in zip(sx, valid)],
               'y': [float(v) if ok else None for v, ok in zip(sy, valid)]}
        ids[f] = {'team': (old.get(f) or {}).get('team') or teams.get(f), 'runs': runs_of(col),
                  'sig': [[i, sigma] for i, k in enumerate(col['kind']) if k == 'I']}
    data['stab'] = {'method': 'prototype (camera fit corrected)', 'ids': ids, 'anonymous': {}}
    return data


def possession_near(record, index, t0, t1):
    """The possession record's runs, won-ball changes and dead spells around [t0, t1] for the live line and the strip
    under the board (possession.js's rules), the players named by their clean labels."""
    if not isinstance(record, dict) or not record.get('available'):
        return None
    names = Names(index)
    lo, hi = t0 - 3, t1 + 3
    runs = [{'t0': r['t0'], 't1': r['t1'], 'team': r.get('team'), 'state': r.get('state'), 'carrier': names.label(r.get('carrier')) or None,
             'estimated': bool(r.get('estimated')), 'confidence': r.get('confidence')}
            for r in record.get('timeline') or [] if r['t1'] >= lo and r['t0'] <= hi]
    changes = [{'at': c['wonAt'], 'toTeam': c.get('toTeam'), 'wonBy': names.label(c.get('wonBy')) or None, 'lostBy': names.label(c.get('lostBy')) or None,
                'confidence': c.get('confidence'), 'cause': c.get('cause')}
               for c in record.get('changes') or [] if isinstance(c.get('wonAt'), (int, float)) and lo <= c['wonAt'] <= hi]
    spells = [{'t0': s['t0'], 't1': s['t1'], 'restartTeam': s.get('restartTeam')}
              for s in record.get('deadSpells') or [] if s['t1'] >= lo and s['t0'] <= hi]
    return {'span': [record.get('t0'), record.get('t1')], 'fps': record.get('fps'), 'runs': runs,
            'changes': sorted(changes, key=lambda c: c['at']), 'spells': spells}


def moment_payloads(reports, t0, t1, polish):
    """The key moments the prototype keeps, as the app's moment player plays them (coaching.js momentPayload): their
    window, key frame, overlay, follow list and diagram, and the chip's words. A team without a list in polish.json
    keeps every moment inside the clip."""
    out = []
    for team, r in reports.items():
        if not r:
            continue
        chosen = (polish.get('moments') or {}).get(team), (polish.get('more') or {}).get(team)
        featured = set(r.get('strengths') or []) | set(r.get('improvements') or []) | set(r.get('keyMoments') or [])
        for mid, m in r.get('moments', {}).items():
            ev = m.get('evidence') or {}
            w = ev.get('window') if isinstance((ev.get('window') or {}).get('t0'), (int, float)) else (m.get('window') or {})
            if not isinstance(w.get('t0'), (int, float)) or not (t0 <= m['time'] <= t1):
                continue
            listed = chosen[0] is None or mid in chosen[0] or mid in (chosen[1] or [])
            if not listed:
                continue
            fps = ev.get('fps') if isinstance(ev.get('fps'), (int, float)) and ev.get('fps') > 0 else 25.0
            seek = ev['seek'] if isinstance(ev.get('seek'), (int, float)) else (ev['frame'] + .5)/fps if isinstance(ev.get('frame'), int) else m['time']
            key = w.get('key') if isinstance(w.get('key'), (int, float)) else ev.get('time', m['time'])
            out.append({'id': mid, 'team': team, 'category': m.get('category'), 'kind': m.get('kind'), 'title': m.get('title'),
                        'finding': m.get('finding'), 'clock': m.get('clock'), 'half': m.get('half'), 'time': m['time'],
                        'featured': mid in featured, 'more': chosen[1] is not None and mid in chosen[1],
                        'window': {'t0': max(t0, w['t0']), 't1': min(t1, w['t1']), 'key': key}, 'seek': seek,
                        'overlay': ev.get('videoOverlay'), 'follow': ev.get('follow'), 'diagram': ev.get('diagram'), 'tier': ev.get('tier'),
                        'pointer': m.get('pointer'), 'what': m.get('what'), 'why': m.get('why')})
    return sorted(out, key=lambda m: m['time'])


def goal_replays(reports, t0, t1):
    """The goals of the clip whose review is ready, as ANALYZE GOAL plays them (coaching.js goalPlan / GoalReplay): the
    replay's start, end and goal, and per key moment its time, key frame, popup words (category, title, what, why,
    better, pointer) and what to draw (video overlay, 2D diagram, people followed, window). One per goal: the scoring
    and the conceding team's reports carry the same review."""
    out, seen = [], set()
    for team in ('A', 'B'):
        goals = ((reports.get(team) or {}).get('goals') or {})
        for group in ('scored', 'conceded'):
            for g in goals.get(group) or []:
                rv = g.get('review') or {}
                if g.get('id') in seen or rv.get('state') != 'ready' or not isinstance(g.get('t'), (int, float)):
                    continue
                if not (t0 - 1 <= g['t'] <= t1 + 1):
                    continue
                rc, w = rv.get('replayConfiguration') or {}, rv.get('window') or {}
                start, end = rc.get('start', w.get('t0')), rc.get('end', w.get('t1'))
                if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end <= start:
                    continue
                moments = []
                for m in sorted(rv.get('keyMoments') or [], key=lambda m: m.get('t') or 0):
                    status = (m.get('review') or {}).get('status')
                    if m.get('removed') or status in ('removed', 'incorrect') or not isinstance(m.get('t'), (int, float)):
                        continue
                    a, pop = m.get('annotation') or {}, m.get('popup') or {}
                    moments.append({'id': m['id'], 't': m['t'], 'seek': m.get('seek', m['t']), 'clock': m.get('clock'),
                                    'tone': pop.get('tone') or 'neutral', 'category': pop.get('category') or m.get('categoryLabel'),
                                    'title': pop.get('title') or m.get('title'), 'what': pop.get('what'), 'why': pop.get('why'),
                                    'better': pop.get('better'), 'pointer': pop.get('pointer'), 'other': pop.get('other'),
                                    'overlay': a.get('videoOverlay'), 'diagram': a.get('diagram'), 'follow': a.get('follow'),
                                    'window': a.get('window'), 'tier': a.get('tier')})
                summary = rv.get('summary') or {}
                out.append({'id': g['id'], 't': g['t'], 'team': g.get('team'), 'start': start, 'end': end,
                            'goal': rc.get('goal', w.get('end')), 'windowStart': w.get('t0', start),
                            'developed': summary.get('developed'), 'moments': moments})
                seen.add(g['id'])
    return sorted(out, key=lambda g: g['t'])


def slot_people(snap):
    """The match's players as the prototype lists them: one per slot (the app's people of one slot, 'A-02' over the
    whole match, are one player here), the goalkeepers as GK-A / GK-B. -> (person -> slot id, slot id -> entry)."""
    slot_of, entries = {}, {}
    for pid, p in (snap['people'].get('people') or {}).items():
        label = clean_label(p.get('display') or '')
        if p.get('slot') is None or not label or p.get('team') not in ('A', 'B'):
            continue
        slot_of[pid] = label
        e = entries.setdefault(label, {'id': label, 'display': label, 'team': p['team'], 'role': 'GOALKEEPER' if p.get('keeper') else 'PLAYER',
                                       'fragments': 0})
        e['fragments'] += len(p.get('fragments') or [])
    return slot_of, entries


def slot_samples(folder, snap, kind='movement'):
    """The match's samples (fullmatch.analytics.MatchSamples, as the server builds them for /api/analytics) with every
    fragment of a slot's people answering as the slot: the per-player analytics of the prototype."""
    sys.path.insert(0, str(ROOT))
    from fullmatch import analytics as match_analytics, halftime as ht, intel
    aliases, excluded, _ = intel.aliases_of(snap['people'])
    slot_of, entries = slot_people(snap)
    people = snap['people']
    merged = {f: slot_of[pid] for f, pid in people['person'].items() if pid in slot_of}
    merged.update({pid: slot for pid, slot in slot_of.items()})
    out = set(excluded) | {pid for pid in people['people'] if pid not in slot_of} | \
        {f for f, pid in people['person'].items() if pid not in slot_of}
    names = {s: {'display': e['display'], 'team': e['team'], 'role': e['role'],
                 'identity': {'fragments': e['fragments'], 'how': 'one player', 'state': 'high', 'number': None, 'numberState': None}}
             for s, e in entries.items()}
    periods = [dict(q, defendsLeft=q.get('attacksRight')) for q in snap['directionPeriods']]
    half = ht.interval(snap['halftime'])
    samples = match_analytics.MatchSamples(folder/'assembly'/'samples.npz', periods=periods, orient=None, aliases=merged,
                                           excluded_ids=out - set(entries), teams={s: e['team'] for s, e in entries.items()},
                                           keep=intel.keep_function(snap, kind), breaks_at=sorted(set(half)) if half else (),
                                           people=names)
    return samples, entries


def compact_answer(a, rate):
    """An /api/analytics answer made small: the heatmap as integers (thousandths of its maximum), the trail at `rate`
    samples a second, positions in thousandths; site.js restores the shape analytics.js reads."""
    out = {k: v for k, v in a.items() if k not in ('heatmap', 'trail', 'averages')}
    h = a.get('heatmap')
    if h and h.get('grid'):
        top = max(1e-9, float(h.get('max') or max(max(r) for r in h['grid'])))
        out['heatmap'] = dict({k: v for k, v in h.items() if k != 'grid'}, q=[[int(round(1000*v/top)) for v in row] for row in h['grid']])
    tr = a.get('trail')
    if tr:
        segs = []
        for s in tr.get('segments') or []:
            t, x, y = s.get('t') or [], s.get('x') or [], s.get('y') or []
            if not t:
                continue
            keep, last = [], None
            for i, ti in enumerate(t):
                if last is None or ti - last >= 1/rate - 1e-6 or i == len(t) - 1:
                    keep.append(i)
                    last = ti
            segs.append(dict({k: v for k, v in s.items() if k not in ('t', 'x', 'y')},
                             t=[round(t[i], 2) for i in keep], x=[q(x[i]) for i in keep], y=[q(y[i]) for i in keep]))
        # the gaps are counted on the page (analytics.js reads breaks.length): their number is kept, not the list
        out['trail'] = dict({k: v for k, v in tr.items() if k not in ('segments', 'breaks')}, segments=segs,
                            breaks=len(tr.get('breaks') or []))
    return out


# the keys of the recorded answers (/api/analytics, /api/team-shape and its snapshot) that hold match times: a number
# or a list of numbers
TIME_KEYS = frozenset(('t', 't0', 't1', 'at', 'centre', 'switchAt', 'from', 'to', 'clipped', 'requested', 'segment'))


def shift_times(value, dt, key=None):
    """A recorded answer on the video's clock (the clip's time 0 is match time dt): every time it holds moved by -dt,
    so what the app's modules print and draw (axes, START / END, intervals) reads as the video's time."""
    if isinstance(value, dict):
        return {k: shift_times(v, dt, k) for k, v in value.items()}
    if isinstance(value, list):
        if key in TIME_KEYS and value and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return [round(v - dt, 3) for v in value]
        return [shift_times(v, dt) for v in value]
    if key in TIME_KEYS and isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(value - dt, 3)
    return value


def clip_positions(data, t0):
    """Every identity's observed 2D positions in the clip data (its corrected 2D, reregister): {person: (match times,
    x, y)} in normalized pitch coordinates."""
    import numpy as np
    out = {}
    times = np.asarray(data['t'], np.float64)/1000 + t0
    for pid, c in ((data.get('stab') or {}).get('ids') or {}).items():
        ts, xs, ys = [], [], []
        for i0, kinds, rx, ry in c['runs']:
            for j, kind in enumerate(kinds):
                if kind == 'O':
                    ts.append(times[i0 + j])
                    xs.append(rx[j]/1000)
                    ys.append(ry[j]/1000)
        if ts:
            out[pid] = (np.asarray(ts), np.asarray(xs), np.asarray(ys))
    return out


def corrected_tracks(samples, positions, keep=None, key_of=None):
    """samples (fullmatch.analytics.MatchSamples) with its tracks made from corrected positions ({person: (times, x,
    y)}; key_of: person -> the samples' identity, a slot for the per-player analytics) the way MatchSamples makes
    them (breaks, the centred smoothing, the time weights), every one counted as well identified and well placed."""
    import numpy as np
    from soccer import analytics
    grouped = {}
    for pid, (t, x, y) in positions.items():
        key = key_of(pid) if key_of else pid
        if key is not None and key in samples.people:
            grouped.setdefault(key, []).append((t, x, y))
    tracks = {}
    for key, parts in grouped.items():
        t, x, y = (np.concatenate([p[k] for p in parts]) for k in range(3))
        order = np.argsort(t, kind='stable')
        t, x, y = t[order], x[order], y[order]
        first = np.r_[True, np.diff(t) > 1e-6]      # two people of one slot at one time: the first
        t, x, y = t[first], x[first], y[first]
        if keep is not None:
            m = np.asarray(keep(t), bool)
            t, x, y = t[m], x[m], y[m]
        if not len(t):
            continue
        why = analytics._breaks(t, x, y, samples.length, samples.width)
        run = np.cumsum(why != '')
        sx, sy = x.copy(), y.copy()
        for k in np.unique(run):
            m = run == k
            sx[m], sy[m] = analytics._smooth(t[m], x[m], y[m], analytics.SMOOTH_WINDOW)
        n = len(t)
        tracks[key] = {'t': t, 'x': sx, 'y': sy, 'w': analytics._weights(t, samples.cap, 1/samples.fps), 'run': run, 'why': why,
                       'rawX': x, 'rawY': y, 'identity': np.full(n, .9, np.float32), 'quality': np.full(n, .8, np.float32),
                       'sigma': np.full(n, .3, np.float32)}
    samples.tracks = tracks
    return samples


def analytics_answers(folder, snap, t0, t1, positions=None):
    """The per-player analytics of the prototype, over the clip (the only range the page offers): per player the
    answer of /api/analytics (soccer.analytics.report on the slot samples, scope 'selected'), the average positions of
    every player (scopes A, B and both); on the video's clock (shift_times), the pitch as the camera saw it. With
    `positions` (the clip's corrected 2D, clip_positions) the slots' samples are made from those."""
    sys.path.insert(0, str(ROOT))
    from soccer import analytics
    from fullmatch import intel
    samples, entries = slot_samples(folder, snap)
    if positions is not None:
        slot_of, _ = slot_people(snap)
        corrected_tracks(samples, positions, intel.keep_function(snap, 'movement'), slot_of.get)
    players = sorted(entries.values(), key=lambda e: (e['team'], e['role'] != 'PLAYER', e['display']))
    out = {'players': [{k: e[k] for k in ('id', 'display', 'team', 'role')} for e in players], 'answers': {}, 'averages': {}}
    for name, (a0, a1), rate in (('clip', (t0, t1), 5.0),):
        a, b = analytics.clamp_range(samples, a0, a1)
        dt = t0
        answers = {}
        for e in players:
            answers[e['id']] = shift_times(compact_answer(analytics.report(samples, e['id'], a, b, 'selected'), rate), dt)
        out['answers'][name] = answers
        first = players[0]['id'] if players else ''
        out['averages'][name] = {scope: shift_times({k: analytics.report(samples, first, a, b, scope)[k]
                                                     for k in ('averages', 'averagesQuality')}, dt)
                                 for scope in ('A', 'B', 'both')}
    return out


def clean_names(value):
    """A recorded answer with the prototype's labels: every 'display' without the provisional mark, a person without a
    slot unlabelled (an invisible label: the page code falls back to the internal id when a label is empty)."""
    if isinstance(value, dict):
        out = {k: clean_names(v) for k, v in value.items()}
        if isinstance(out.get('display'), str):
            out['display'] = clean_label(out['display']) or '\u200b'
        return out
    if isinstance(value, list):
        return [clean_names(v) for v in value]
    return value


def team_shape_answers(api, match_id, t0, t1, step=1.0):
    """Team shape over the clip as the page asks for it (/api/team-shape for each team and position mode, and its
    snapshot every `step` seconds: the page answers a snapshot with the nearest one), recorded from the running demo
    server, labels cleaned, on the video's clock (clip time 0 = t0; what lies outside the clip is left out)."""
    out = {'reports': {}, 'snaps': {}, 'step': step, 't0': 0.0}
    n = int((t1 - t0)/step) + 1
    inside = lambda e: not isinstance(e, dict) or (e.get('t1', t1) >= t0 and e.get('t0', t0) <= t1)
    for team in ('A', 'B'):
        for mode in ('observed',):   # a full match has observed team shapes only (the server refuses 'estimated')
            key = f'{team}|{mode}'
            report = clean_names(get_answer(f'{api}/api/team-shape?team={team}&mode={mode}&t0={t0:.3f}&t1={t1:.3f}&match={match_id}'))
            for part, keys in (('direction', ('contradicted', 'windows')), ('formation', ('periods', 'windows', 'corrections'))):
                block = report.get(part)
                for k in keys if isinstance(block, dict) else ():
                    if isinstance(block.get(k), list):
                        block[k] = [e for e in block[k] if inside(e)]
            out['reports'][key] = shift_times(report, t0)
            out['snaps'][key] = [shift_times(clean_names(get_answer(f'{api}/api/team-shape/snapshot?team={team}&mode={mode}'
                                                                    f'&t={t0 + k*step:.1f}&match={match_id}')), t0)
                                 for k in range(n)]
    return out


def team_shape_offline(folder, snap, index, frame_times, views, positions, t0, t1, step=1.0):
    """Team shape over the clip as team_shape_answers records it from the server, computed here instead with the app's
    module (soccer.team_shape.TeamShape, built as fullmatch/routes.match_shape builds it) on the clip's corrected
    positions and camera footprints (views: per frame a normalized polygon or None)."""
    sys.path.insert(0, str(ROOT))
    from fullmatch import analytics as match_analytics, halftime as ht, intel
    from soccer import team_shape
    aliases, excluded, teams = intel.aliases_of(snap['people'])
    names = {pid: {'display': p['display'], 'team': p['team'], 'role': 'GOALKEEPER' if p['keeper'] else 'PLAYER'}
             for pid, p in snap['people']['people'].items()}
    periods = [dict(q, defendsLeft=q.get('attacksRight')) for q in snap['directionPeriods']]
    half = ht.interval(snap['halftime'])
    keep = intel.keep_function(snap, 'open_play')
    samples = match_analytics.MatchSamples(folder/'assembly'/'samples.npz', periods=periods, orient=None, aliases=aliases,
                                           excluded_ids=excluded, teams=teams, keep=keep,
                                           breaks_at=sorted(set(half)) if half else (), people=names)
    corrected_tracks(samples, positions, keep)
    direction = ht.direction_settings(index, snap['halftime'])
    first = None if direction['A'] is None else ('A' if direction['A'] == 'left' else 'B')
    people = [p for p in index['roster'] if not p.get('excluded') and p.get('team') in ('A', 'B') and p.get('confidence') != 'unresolved']
    entries = [{'id': p['matchId'], 'display': p['display'], 'team': p['team'], 'role': p['role'], 'status': 'ACTIVE',
                'firstSeen': p.get('firstSeen'), 'lastSeen': p.get('lastSeen')} for p in people]
    slim = {'frames': [{'time': t, 'view': v} for t, v in zip(frame_times, views)],
            'roster': {'expected': {'A': 11, 'B': 11, 'goalkeepers': 2}, 'slots': [e | {'left': None} for e in entries]},
            'tactical': {'goalEnds': ({'left': first, 'right': 'B' if first == 'A' else 'A'} if first in ('A', 'B') else {}),
                         'pitchSize': index.get('pitchSize') or {'length': 105.0, 'width': 68.0}},
            'match': {'players': [e for e in entries if e['role'] != 'GOALKEEPER'],
                      'goalkeepers': [e for e in entries if e['role'] == 'GOALKEEPER']},
            'timeline': None, 'corrections': None}
    shape = team_shape.TeamShape(slim, samples=samples, mode='observed', settings=team_shape.clean_settings({'direction': direction}))
    out = {'reports': {}, 'snaps': {}, 'step': step, 't0': 0.0}
    n = int((t1 - t0)/step) + 1
    inside = lambda e: not isinstance(e, dict) or (e.get('t1', t1) >= t0 and e.get('t0', t0) <= t1)
    plain = lambda v: json.loads(json.dumps(v, default=float))
    for team in ('A', 'B'):
        key = f'{team}|observed'
        report = clean_names(plain(shape.report(team, t0, t1)))
        for part, keys in (('direction', ('contradicted', 'windows')), ('formation', ('periods', 'windows', 'corrections'))):
            block = report.get(part)
            for k in keys if isinstance(block, dict) else ():
                if isinstance(block.get(k), list):
                    block[k] = [e for e in block[k] if inside(e)]
        out['reports'][key] = shift_times(report, t0)
        out['snaps'][key] = [shift_times(clean_names(plain(shape.snapshot(team, t0 + k*step))), t0) for k in range(n)]
    return out


def goal_ends(index, t):
    """Which team defends which goal at t (the corrected index's attacking directions): the board's goal names."""
    for p in index.get('directionPeriods') or []:
        if p.get('start', 0) - 1e-6 <= t <= p.get('end', 0) + 1e-6 and p.get('attacksRight') in ('A', 'B'):
            right = p['attacksRight']
            return {'left': right, 'right': 'B' if right == 'A' else 'A'}
    return {}


def ffmpeg():
    exe = shutil.which('ffmpeg')
    if not exe:
        raise SystemExit('ffmpeg is needed to cut the clips (not found on PATH)')
    return exe


def cut(video, t0, t1, fps, out_mp4, poster):
    exe = ffmpeg()
    subprocess.run([exe, '-v', 'error', '-y', '-ss', f'{t0:.3f}', '-i', str(video), '-t', f'{t1 - t0:.3f}', '-an',
                    '-vf', f"scale={VIDEO['width']}:-2", '-c:v', 'libx264', '-preset', 'slow', '-crf', str(VIDEO['crf']),
                    '-g', str(int(round(2*fps))), '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(out_mp4)], check=True)
    subprocess.run([exe, '-v', 'error', '-y', '-ss', f'{t0 + 2:.3f}', '-i', str(video), '-frames:v', '1',
                    '-vf', 'scale=960:-2', '-q:v', '4', str(poster)], check=True)


def pack_snaps(snap_dir):
    snaps = {}
    for name in SNAPS:
        p = snap_dir/f'{name}.html'
        if p.is_file():
            snaps[name] = p.read_text(encoding='utf-8')
    missing = [n for n in ('header', 'main', 'coach_A') if n not in snaps]
    if missing:
        raise SystemExit(f'{snap_dir}: missing snapshots {missing} (take them with tools/static_demo/capture.js first)')
    return snaps


def script(path, key, value):
    """Data as a script (window.PITCHIQ_STATIC[key] = ...): loaded by a script tag, so the site also works opened from a
    folder (file://), where a page cannot fetch its own files."""
    body = json.dumps(value, separators=(',', ':')).replace('</', '<\\/')
    path.write_text('window.PITCHIQ_STATIC=window.PITCHIQ_STATIC||{};window.PITCHIQ_STATIC[' + json.dumps(key) + ']=' +
                    body + ';\n', encoding='utf-8')


def patched_tactical():
    """tactical.js as the app has it, the goal names of the board taken from the page (window.PITCHIQ_TEAM_NAMES) when it
    names the teams (the prototype's team names), else 'Team A' as in the app."""
    src = (ROOT/'tactical.js').read_text(encoding='utf-8')
    pairs = [("'use strict';\n", "'use strict';\nconst teamName = (k) => ((global.PITCHIQ_TEAM_NAMES || {})[k]) || ('Team ' + k);   // the static demo's names\n"),
             ('c.fillText(`Team ${ends.left} goal`', 'c.fillText(`${teamName(ends.left)} goal`'),
             ('c.fillText(`Team ${ends.right} goal`', 'c.fillText(`${teamName(ends.right)} goal`')]
    src = src.replace('\r\n', '\n')
    for old, new in pairs:
        if src.count(old) != 1:
            raise SystemExit(f'tactical.js changed: {old!r} is not there once')
        src = src.replace(old, new, 1)
    return src


def work_dir(a, site):
    return Path(a.work) if a.work else site.resolve().with_name(site.resolve().name + '-work')


def build(a):
    demo, site = Path(a.demo), Path(a.out)
    work = work_dir(a, site)
    config = json.loads((demo/'demo.json').read_text(encoding='utf-8'))
    matches = {m['id']: m for m in config['matches']}
    polish_all = json.loads((work/'polish.json').read_text(encoding='utf-8')) if (work/'polish.json').is_file() else {}
    listed = []
    if a.pages_only:   # the page and its code again over the data already built (no server needed)
        text = (site/'matches.js').read_text(encoding='utf-8')
        listed = json.loads(text[text.index(']=') + 2:].strip().rstrip(';'))
    for spec in [] if a.pages_only else a.clip:
        mid, t0, t1 = parse_clip(spec)
        m = matches.get(mid)
        if not m or m.get('pending'):
            raise SystemExit(f'{mid}: not a ready match of {demo/"demo.json"}')
        polish = polish_all.get(mid) or {}
        key16 = Path(m['video']).stem
        folder = demo/'app'/'runs'/key16/'matches'/m['match']/'assembly'
        api = f"http://127.0.0.1:{m['port']}"
        index = get_json(f"{api}/api/match/index?id={m['match']}")
        fps = float(index['video']['fps'])
        start = math.ceil(t0*fps - 1e-6)/fps            # the first frame the cut keeps: clip time 0
        views = [(json.loads(gzip.decompress((folder/s['view']).read_bytes())), lo, hi, last)
                 for s, lo, hi, last in segment_spans(index, start, t1)]
        data = clip_data(views, index, start, t1, polish)
        del views
        if polish.get('registration'):   # the prototype's corrected camera fits (made by hand, kept with the inputs)
            import numpy as np
            homs = np.load(work/mid/polish['registration'])['H']
            data = reregister(data, homs, int(index['video']['width']), int(index['video']['height']), goal_ends(index, t0),
                              outline=polish.get('fieldOutline'))
        out, inputs = site/'data'/mid, work/mid
        out.mkdir(parents=True, exist_ok=True)
        inputs.mkdir(parents=True, exist_ok=True)
        cut_meta = {'video': m['video'], 't0': t0, 't1': t1, 'encoding': VIDEO}
        if a.recut or not (out/'clip.mp4').is_file() or not (inputs/'cut.json').is_file() or \
                json.loads((inputs/'cut.json').read_text(encoding='utf-8')) != cut_meta:
            cut(demo/'app'/m['video'], t0, t1, fps, out/'clip.mp4', out/'poster.jpg')
            (inputs/'cut.json').write_text(json.dumps(cut_meta), encoding='utf-8')
        record = get_json(f"{api}/api/possession?match={m['match']}")
        reports = {}
        for team in ('A', 'B'):
            answer = get_json(f"{api}/api/coaching/moments?match={m['match']}&team={team}")
            reports[team] = answer.get('report') if isinstance(answer, dict) else None
        names = Names(index)
        moments = moment_payloads(reports, start, t1, polish)
        labels = {pid: names.label(pid) for pid in names.roster}
        period = next((p for p in index.get('periods') or [] if p['start'] - 1e-6 <= t0 <= p['end'] + 1e-6), None)
        meta = {'id': mid, 'kind': m.get('kind'), 'title': m.get('title'), 'subtitle': m.get('subtitle'),
                'details': m.get('details') or [], 'start': round(start, 4), 'end': t1, 'fps': fps,
                'width': index['video']['width'], 'height': index['video']['height'],
                'duration': float(index['video'].get('duration') or 0), 'period': (period or {}).get('name'),
                'goalEnds': goal_ends(index, t0), 'polish': polish,
                'length': round(min(t1 - start, data['t'][-1]/1000), 3)}   # the video's length: to its last frame
        clip = dict(meta=meta, possession=possession_near(record, index, start, t1), moments=moments, labels=labels,
                    goals=goal_replays(reports, start, t1), **data)
        script(out/'clip.js', f'{mid}/clip', clip)
        # the analytics tab: per player (one per slot) for the full match and the clip; team shape over the clip
        sys.path.insert(0, str(ROOT))
        from fullmatch import intel
        snap = intel.snapshot(demo/'app'/'runs'/key16/'matches'/m['match'])
        match_folder = demo/'app'/'runs'/key16/'matches'/m['match']
        corrected = clip_positions(data, start) if polish.get('registration') else None
        analytics = analytics_answers(match_folder, snap, start, t1, corrected)
        analytics['goalEnds'] = {'clip': goal_ends(index, start)}
        if corrected is not None:   # the team shape of the corrected 2D (the server's is of the run's)
            views_norm = [[[v[j]/1000, v[j+1]/1000] for j in range(0, len(v) - 1, 2)] if v else None for v in data['v']]
            frame_times = [start + t/1000 for t in data['t']]
            analytics['shape'] = team_shape_offline(match_folder, snap, index, frame_times, views_norm, corrected, start, t1)
        else:
            analytics['shape'] = team_shape_answers(api, m['match'], start, t1)
        script(out/'analytics.js', f'{mid}/analytics', analytics)
        script(out/'snaps.js', f'{mid}/snaps', pack_snaps(inputs/'snap'))
        for stale in ('clip.json', 'snaps.json'):
            if (out/stale).is_file():
                (out/stale).unlink()
        listed.append(meta)
        print(f"{mid}: {len(data['t'])} frames, {len(data['people'])} people, {len(moments)} moments, "
              f"{len(analytics['players'])} players, clip {(out/'clip.mp4').stat().st_size/1e6:.1f} MB, "
              f"data {(out/'clip.js').stat().st_size/1e6:.1f} MB, analytics {(out/'analytics.js').stat().st_size/1e6:.1f} MB, "
              f"snapshots {(out/'snaps.js').stat().st_size/1e6:.1f} MB")
    for name in ('site.js', 'site.css'):
        shutil.copy2(TEMPLATE/name, site/name)
    (site/'tactical.js').write_text(patched_tactical(), encoding='utf-8')
    for name in ('coaching.js', 'analytics.js', 'teamshape.js'):   # the app's own modules, unchanged
        shutil.copy2(ROOT/name, site/name)
    page = (ROOT/'index.html').read_text(encoding='utf-8')
    css = page[page.index('<style>')+7:page.index('</style>')]
    (site/'app.css').write_text(css, encoding='utf-8')
    body = page[page.index('<body'):]
    sprite = re.search(r'<svg[^>]*>\s*<defs>.*?</defs>\s*</svg>', body, re.S)
    if not sprite:
        raise SystemExit('the icon sprite was not found in index.html')
    shell = (TEMPLATE/'index.html').read_text(encoding='utf-8')
    if '<!--ICONS-->' not in shell:
        raise SystemExit('tools/static_demo/index.html has no <!--ICONS--> place for the icon sprite')
    # every file of the site is asked for with the build's stamp: a browser that opened an older build takes the new
    # files, not the ones it cached (site.js adds it to the data it loads: <html data-build>)
    stamp = time.strftime('%Y%m%d%H%M%S')
    page_out = shell.replace('<!--ICONS-->', sprite.group(0)).replace('<html lang="en">', f'<html lang="en" data-build="{stamp}">', 1)
    page_out = re.sub(r'((?:src|href)=")((?:app|site)\.css|(?:tactical|analytics|teamshape|coaching|site)\.js)"', rf'\1\2?v={stamp}"', page_out)
    (site/'index.html').write_text(page_out, encoding='utf-8')
    script(site/'matches.js', 'matches', [{k: m[k] for k in ('id', 'kind', 'title', 'subtitle', 'details', 'start', 'end', 'length')}
                                          for m in listed])
    # shared by link only: kept out of search engines (robots.txt, and the header a static host such as Netlify reads
    # from _headers; index.html carries the meta tag)
    (site/'robots.txt').write_text('User-agent: *\nDisallow: /\n', encoding='utf-8', newline='\n')
    (site/'_headers').write_text('/*\n  X-Robots-Tag: noindex, nofollow\n', encoding='utf-8', newline='\n')
    for stale in ('matches.json', 'icons.svg.html'):
        if (site/stale).is_file():
            (site/stale).unlink()
    (site/'README.txt').write_text('\r\n'.join([
        'PitchIQ prototype (static demo)',
        '',
        'Open:    double-click index.html (Chrome, Edge, Firefox or Safari), or put this whole folder on any static web',
        '         host (Netlify, Cloudflare Pages, ...). It needs no server, no GPU and no PitchIQ install.',
        'Shows:   about ten minutes of each match (its times run from 00:00) with the tracking (boxes, ball, pitch',
        '         outline), the 2D match and the coaching report with its key moments; the analytics over this video:',
        '         per player (one per position), team shape and possession.',
        'Note:    a prototype: its presentation was edited by hand for the demo (team names, a chosen set of key moments,',
        '         the possession figures of the professional match are illustrative).',
        'Private: the clips come from a TV broadcast and a youth match. Share the folder or its link only with the',
        '         people you demo to.',
        'Rebuild: tools/demo_static.py build in the PitchIQ code.',
    ]) + '\r\n', encoding='utf-8')
    print('site:', site.resolve())


class _Receiver:
    @staticmethod
    def serve(work, port):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.parse import parse_qs, urlparse
        name_re = re.compile(r'^[a-z0-9_-]{1,32}/[A-Za-z0-9_.-]{1,64}$')

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                name = parse_qs(urlparse(self.path).query).get('name', [''])[0]
                size = int(self.headers.get('Content-Length') or 0)
                body = self.rfile.read(size)
                if not name_re.match(name) or not 0 < size <= 60_000_000:
                    self.send_response(400)
                    self.end_headers()
                    return
                match, base = name.split('/')
                target = work/match/'snap'/(base+'.html')
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                print('saved', target, len(body), flush=True)
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        print(f'receiving snapshots on http://127.0.0.1:{port} into {work}', flush=True)
        ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build')
    b.add_argument('--demo', required=True, help="tools/demo_setup.py's folder (demo.json, app/)")
    b.add_argument('--out', required=True, help='the site folder')
    b.add_argument('--work', default=None, help="what the site is built from (default: the site folder's name + '-work')")
    b.add_argument('--clip', action='append', default=[], help='id@START-END (seconds of the source video; repeat)')
    b.add_argument('--pages-only', action='store_true', help='only the page, its code and styles (the data as built)')
    b.add_argument('--recut', action='store_true', help='cut the clips again even when the same cut is there')
    r = sub.add_parser('receive')
    r.add_argument('--work', required=True, help='where the snapshots go (WORK_DIR/<id>/snap)')
    r.add_argument('--port', type=int, default=8797)
    a = ap.parse_args(argv)
    if a.cmd == 'build':
        if not a.clip and not a.pages_only:
            ap.error('build needs --clip (or --pages-only)')
        build(a)
    else:
        _Receiver.serve(Path(a.work).resolve(), a.port)


if __name__ == '__main__':
    main()
