"""Annotations drawn into an exact source frame for the match report, in the Coaching page's broadcast style
(coaching.js paint and TELE: the Dec 2 telestration), so the PDF's pictures look like the page's.

What is drawn, from a moment's evidence record (soccer/moments/report.evidence: its videoOverlay elements in source
pixels) and the frame's homography (pitch metres -> source pixels, MatchData.H through overlay.frame_facts):
- a player is a thin ring ON the pitch around the feet: a circle of RING_M metres through the homography, sized as the
  page sizes it (the geometric mean of the homography's and the detection box's sizes when they agree within a factor of
  two, else an ellipse from the box alone, so a drifted registration cannot draw a huge or flat ring);
- runs, passes and lines are ribbons on the pitch, RIBBON_M wide and narrowing with distance, solid where the movement
  was observed and dashed where it is a suggestion (a pass that was on, a place to move to), ending in a small notched
  arrowhead; an observed run fades in from where it started, so its direction reads at a glance;
- areas are soft translucent shapes: a space the team attacked or protected (green), a space left open (amber-red), a
  suggested area (dashed edge);
- everything on the pitch is a ground layer, and every person standing on it is cut out of that layer by a key of the
  grass inside the person's box (the page's cutPeople rule: a pixel is grass when its greenness is at least KEY_SHARE of
  the grass sampled beside the person); where the grass is not green enough to key, a band down the middle of the box
  is cut instead. So a ring passes behind the legs and a line runs under the players it crosses.
Labels are not drawn into the picture: their places are returned and the PDF writes them as vector text, so they stay
sharp in print. The picture is cropped to the action (CROP_MIN_SHARE of the frame's width at least, the page's aspect,
never enlarged), at the source's own resolution.

Colours: green/teal for good play, amber for what to improve, red-orange for a space left open, mint for suggestions,
light blue for observed passes and the ball's path, white for relations and support. The meaning never rests on colour
alone: suggestions are dashed and the PDF's caption names what is drawn.
"""
import math

import cv2
import numpy as np

RING_M, PERSON_M = .85, 1.8
RIBBON_M, HEAD_M = .30, 1.25
DASH_M = (1.5, 1.0)
PRINT = 1.55               # lines a little heavier than on the screen: the picture is printed at about a third of its size
LINE_PX = (1.6, 7.5)       # a ribbon's width at 1080 lines (min, max)
KEY_SHARE, KEY_GREEN_MIN, KEY_BAND = .45, .02, .38
CROP_MIN_SHARE = .56
MIN_LINE_SHARE = .03            # lines shorter than 3% of the frame's width are not drawn
CROP_TIGHTEST = .36             # a far-away scene may be cropped to 36% of the frame's width (about 190 dpi printed)
PLAYER_SHARE = .10              # ... so that its players stand about a tenth of the picture's height
ASPECT = 16/9
JPEG_QUALITY = 88
MAX_WIDTH = 1600

COLOURS = {'good': '#2fe0a8', 'improve': '#ffb020', 'exposed': '#ff6a3d', 'suggest': '#8dffbf', 'lane': '#a6dcff',
           'white': '#ffffff', 'opponent': '#ffffff', 'dark': '#0b1a14'}


def bgr(hex_colour):
    h = hex_colour.lstrip('#')
    return np.array([int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)], np.float32)


# ---------------------------------------------------------------- the homography
class Ground:
    """pitch metres <-> source pixels through H (3x3); None when H cannot be inverted."""

    def __init__(self, H):
        self.H = np.asarray(H, float).reshape(3, 3)
        self.inv = np.linalg.inv(self.H)

    @staticmethod
    def make(H):
        try:
            if H is None or not np.all(np.isfinite(np.asarray(H, float))):
                return None
            g = Ground(H)
            return g if np.all(np.isfinite(g.inv)) else None
        except (np.linalg.LinAlgError, ValueError, TypeError):
            return None

    def project(self, X, Y):
        v = self.H@np.array([X, Y, 1.0])
        if abs(v[2]) < 1e-12:
            return None
        return np.array([v[0]/v[2], v[1]/v[2]]), v[2]

    def ground(self, x, y):
        v = self.inv@np.array([x, y, 1.0])
        if abs(v[2]) < 1e-12:
            return None
        return np.array([v[0]/v[2], v[1]/v[2]])

    def px_per_m(self, x, y):
        """Pixels per metre on the ground near the source pixel (x, y) (the mean of the two axes), or None."""
        c = self.ground(x, y)
        if c is None:
            return None
        p0 = self.project(c[0], c[1])
        px = self.project(c[0]+1, c[1])
        py = self.project(c[0], c[1]+1)
        if p0 is None or px is None or py is None or p0[1]*px[1] <= 0 or p0[1]*py[1] <= 0:
            return None
        return float((np.linalg.norm(px[0]-p0[0])+np.linalg.norm(py[0]-p0[0]))/2)


# ---------------------------------------------------------------- geometry
def ring_points(foot, box, G, metres=RING_M, n=56):
    """The ring around the feet (coaching.js ringGeometry): (points px, rx, ry, on the ground or not)."""
    want = 2*metres*box[3]/PERSON_M if box is not None and box[3] > 0 else None
    if G is not None:
        c = G.ground(foot[0], foot[1])
        w0 = G.project(c[0], c[1]) if c is not None else None
        if c is not None and w0 is not None:
            pts = []
            for k in range(n):
                a = 2*math.pi*k/n
                p = G.project(c[0]+metres*math.cos(a), c[1]+metres*math.sin(a))
                if p is None or p[1]*w0[1] <= 0:
                    break
                pts.append(p[0])
            if len(pts) == n:
                P = np.array(pts)
                width = float(np.ptp(P[:, 0]))
                height = float(np.ptp(P[:, 1]))
                aspect = height/max(width, 1e-6)
                ratio = width/want if want else 1.0
                if width > 2 and .06 < aspect < 1.25 and .5 < ratio < 2:
                    k = math.sqrt(want/width) if want else 1.0
                    P = np.asarray(foot)+(P-np.asarray(foot))*k
                    return P, width*k/2, height*k/2, True
    rx = max(want/2 if want else 16.0, 4.0)
    ry = rx*.3
    a = np.linspace(0, 2*math.pi, n, endpoint=False)
    P = np.stack([foot[0]+rx*np.cos(a), foot[1]+ry*np.sin(a)], axis=1)
    return P, rx, ry, False


def smooth(points, passes=2):
    p = np.asarray(points, float)
    for _ in range(passes):
        if len(p) < 3:
            break
        q = p.copy()
        q[1:-1] = .25*p[:-2]+.5*p[1:-1]+.25*p[2:]
        p = q
    return p


def resample(points, step):
    p = np.asarray(points, float)
    if len(p) < 2:
        return p
    seg = np.hypot(*np.diff(p, axis=0).T)
    total = float(seg.sum())
    if total < 1e-6:
        return p[:1]
    n = max(2, int(math.ceil(total/max(step, .5)))+1)
    s = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, total, n)
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], axis=1)


def chaikin(points, iterations=2):
    p = np.asarray(points, float)
    for _ in range(iterations):
        q = np.roll(p, -1, axis=0)
        p = np.concatenate([.75*p+.25*q, .25*p+.75*q], axis=1).reshape(-1, 2)
    return p


def ribbon(S, half):
    """The closed polygon of a ribbon along S with half widths `half`."""
    S = np.asarray(S, float)
    n = len(S)
    L, R = [], []
    for i in range(n):
        a, b = S[max(0, i-1)], S[min(n-1, i+1)]
        d = b-a
        ln = float(np.hypot(*d)) or 1.0
        nx, ny = -d[1]/ln, d[0]/ln
        L.append(S[i]+np.array([nx, ny])*half[i])
        R.append(S[i]-np.array([nx, ny])*half[i])
    return np.array(L+R[::-1])


# ---------------------------------------------------------------- the layer
class Layer:
    """A premultiplied colour layer with its alpha over the whole frame; shapes are composited one by one."""

    def __init__(self, h, w, scale=1.0):
        self.h, self.w = h, w
        self.pm = np.zeros((h, w, 3), np.float32)
        self.a = np.zeros((h, w), np.float32)

    def _blend(self, mask, x0, y0, colour, alpha):
        if mask is None:
            return
        hh, ww = mask.shape
        a = mask.astype(np.float32)*(alpha/255.0)
        sl = (slice(y0, y0+hh), slice(x0, x0+ww))
        self.pm[sl] = self.pm[sl]*(1-a[..., None])+colour[None, None, :]*a[..., None]
        self.a[sl] = self.a[sl]*(1-a)+a

    def _mask(self, polys, closed=True, fill=True, thickness=1):
        allp = np.concatenate([np.asarray(p, float).reshape(-1, 2) for p in polys])
        pad = int(math.ceil(thickness))+3
        x0 = max(0, int(math.floor(allp[:, 0].min()))-pad)
        y0 = max(0, int(math.floor(allp[:, 1].min()))-pad)
        x1 = min(self.w, int(math.ceil(allp[:, 0].max()))+pad)
        y1 = min(self.h, int(math.ceil(allp[:, 1].max()))+pad)
        if x1 <= x0 or y1 <= y0:
            return None, 0, 0
        m = np.zeros((y1-y0, x1-x0), np.uint8)
        shift = 4
        pts = [np.round((np.asarray(p, float).reshape(-1, 2)-[x0, y0])*(1 << shift)).astype(np.int32) for p in polys]
        if fill:
            cv2.fillPoly(m, pts, 255, cv2.LINE_AA, shift)
        else:
            cv2.polylines(m, pts, closed, 255, max(1, int(round(thickness))), cv2.LINE_AA, shift)
        return m, x0, y0

    def fill(self, poly, colour, alpha):
        m, x0, y0 = self._mask([poly], fill=True)
        self._blend(m, x0, y0, colour, alpha)

    def stroke(self, pts, colour, alpha, thickness, closed=False):
        m, x0, y0 = self._mask([pts], closed=closed, fill=False, thickness=thickness)
        self._blend(m, x0, y0, colour, alpha)

    def composite(self, image, cut=None):
        a = self.a if cut is None else self.a*(1-cut)
        pm = self.pm if cut is None else self.pm*(1-cut)[..., None]
        out = image.astype(np.float32)*(1-a[..., None])+pm
        return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- occlusion (the page's grass key)
def people_mask(image, boxes):
    """0..1 per pixel: the people standing on the ground layer (see the module doc)."""
    h, w = image.shape[:2]
    cut = np.zeros((h, w), np.float32)
    img = image.astype(np.float32)
    for b in boxes:
        x, y, bw, bh = (float(v) for v in b)
        if bw <= 1 or bh <= 1:
            continue
        px = bw*.12+3
        x0, x1 = max(0, int(x-px)), min(w, int(math.ceil(x+bw+px)))
        y0, y1 = max(0, int(y-bh*.05)), min(h, int(math.ceil(y+bh*1.07+3)))
        if x1 <= x0 or y1 <= y0:
            continue
        reg = img[y0:y1, x0:x1]
        g = (reg[..., 1]-np.maximum(reg[..., 0], reg[..., 2]))/(reg.sum(axis=2)+1)
        # the grass beside the person: the columns outside the box in the lower half, and the rows under the feet
        cols = np.ones(x1-x0, bool)
        cols[max(0, int(x)-x0):max(0, int(math.ceil(x+bw))-x0)] = False
        lower = slice(max(0, int(y+bh*.5)-y0), y1-y0)
        sample = g[lower][:, cols].ravel()
        under = g[max(0, int(y+bh)-y0+1):, :].ravel()
        sample = np.concatenate([sample, under])
        grass = float(np.median(sample)) if sample.size >= 12 else 0.0
        if grass < KEY_GREEN_MIN:
            cx = x+bw/2
            band = bw*KEY_BAND/2
            cut[max(0, int(y)):min(h, int(y+bh)), max(0, int(cx-band)):min(w, int(cx+band))] = 1.0
            continue
        person = (g < KEY_SHARE*grass).astype(np.uint8)
        inside = np.zeros_like(person)
        bx0, bx1 = max(0, int(x)-x0-1), min(x1-x0, int(math.ceil(x+bw))-x0+1)
        inside[:, bx0:bx1] = 1
        person = cv2.dilate(person*inside, np.ones((3, 3), np.uint8))
        cut[y0:y1, x0:x1] = np.maximum(cut[y0:y1, x0:x1], person.astype(np.float32))
    return cv2.GaussianBlur(cut, (3, 3), 0)


# ---------------------------------------------------------------- drawing
class Pen:
    def __init__(self, image, G, scale):
        h, w = image.shape[:2]
        self.layer = Layer(h, w)
        self.G = G
        self.k = h/1080.0*PRINT          # px of a 1080-line picture -> px of this one, heavier for print
        self.h, self.w = h, w

    def width_at(self, x, y, metres=RIBBON_M):
        lo, hi = LINE_PX[0]*self.k, LINE_PX[1]*self.k
        ppm = self.G.px_per_m(x, y) if self.G is not None else None
        if ppm is None:
            return (lo+hi)/2.4
        return float(min(hi, max(lo, metres*ppm*PRINT*.9)))

    def path(self, pts, colour, alpha=1.0, dashed=False, arrow=True, fade=False, metres=RIBBON_M, shadow=True):
        P = resample(smooth(pts), 3.0*self.k)
        if len(P) < 2:
            return
        half = np.array([self.width_at(x, y, metres)/2 for x, y in P])
        head_len = 0.0
        if arrow:
            ppm = self.G.px_per_m(*P[-1]) if self.G is not None else None
            head_len = min(26*self.k, max(9*self.k, (HEAD_M*ppm*PRINT*.8) if ppm else 13*self.k))
            # the line stops where the arrowhead starts
            s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
            keep = s <= s[-1]-head_len*.7
            if keep.sum() >= 2:
                tip, P, half = P[-1].copy(), P[keep], half[keep]
            else:
                tip = P[-1].copy()
        pieces = []
        if dashed:
            s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
            ppm = self.G.px_per_m(*P[len(P)//2]) if self.G is not None else None
            on, off = ((DASH_M[0]*ppm, DASH_M[1]*ppm) if ppm else (13*self.k, 9*self.k))
            on, off = max(on, 6*self.k), max(off, 4*self.k)
            pos = 0.0
            while pos < s[-1]:
                sel = (s >= pos) & (s <= pos+on)
                if sel.sum() >= 2:
                    pieces.append((P[sel], half[sel]))
                pos += on+off
        else:
            pieces.append((P, half))
        dark = bgr(COLOURS['dark'])
        for S, hw in pieces:
            if shadow:
                self.layer.fill(ribbon(S, hw+1.2*self.k), dark, .38*alpha)
        n = len(pieces)
        for i, (S, hw) in enumerate(pieces):
            if fade and not dashed and len(S) >= 4:
                m = len(S)
                for j in range(4):
                    a0, a1 = j*(m-1)//4, (j+1)*(m-1)//4+1
                    self.layer.fill(ribbon(S[a0:a1+1], hw[a0:a1+1]), colour, alpha*(.35+.65*(j+1)/4))
            else:
                self.layer.fill(ribbon(S, hw), colour, alpha)
        if arrow and len(P) >= 1:
            d = tip-P[-1] if np.hypot(*(tip-P[-1])) > 1e-3 else (P[-1]-P[max(0, len(P)-2)])
            ln = float(np.hypot(*d)) or 1.0
            u = d/ln
            nrm = np.array([-u[1], u[0]])
            base = tip-u*head_len
            wing = head_len*.55
            tri = np.array([tip, base+nrm*wing, base+u*head_len*.28, base-nrm*wing])
            self.layer.fill(chaikin(tri, 1) if False else tri, dark, .38*alpha) if shadow else None
            self.layer.fill(tri, colour, alpha)

    def ring(self, foot, box, colour, width, alpha=1.0, fill=.10, glow=True):
        P, rx, ry, on = ring_points(foot, box, self.G)
        t = max(1.2, width*self.k)
        if glow:
            self.layer.stroke(P, bgr(COLOURS['dark']), .35*alpha, t+2.2*self.k, closed=True)
        if fill:
            self.layer.fill(P, colour, fill*alpha)
        self.layer.stroke(P, colour, alpha, t, closed=True)
        return P

    def area(self, poly, colour, alpha, edge_alpha=.85, dashed=False):
        P = np.asarray(poly, float)
        if len(P) < 3:
            return
        P = chaikin(P, 2)
        self.layer.fill(P, colour, alpha)
        edge = np.concatenate([P, P[:1]])
        if dashed:
            self.path(edge, colour, edge_alpha, dashed=True, arrow=False, metres=RIBBON_M*.55, shadow=False)
        else:
            self.layer.stroke(edge, colour, edge_alpha, max(1.2, 1.5*self.k), closed=False)


# ---------------------------------------------------------------- one picture
def tone_colour(tone):
    return bgr(COLOURS['good'] if tone in ('strength', 'good', 'positive') else COLOURS['improve'])


def clip_segment(a, b, rect):
    """The part of the segment a-b inside rect (x0, y0, x1, y1) as (a', b'), or None (Liang-Barsky)."""
    x0, y0, x1, y1 = rect
    dx, dy = float(b[0]-a[0]), float(b[1]-a[1])
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0]-x0), (dx, x1-a[0]), (-dy, a[1]-y0), (dy, y1-a[1])):
        if p == 0:
            if q < 0:
                return None
            continue
        r = float(q)/p
        if p < 0:
            if r > t1:
                return None
            t0 = max(t0, r)
        else:
            if r < t0:
                return None
            t1 = min(t1, r)
    return np.array([a[0]+t0*dx, a[1]+t0*dy]), np.array([a[0]+t1*dx, a[1]+t1*dy])


def _length(pts):
    return sum(float(np.hypot(*(np.asarray(b, float)-np.asarray(a, float)))) for a, b in zip(pts, pts[1:]))


def clip_polyline(pts, rect):
    """The longest run of a polyline inside rect, cut at its edges."""
    best, cur = [], []
    for a, b in zip(pts, pts[1:]):
        seg = clip_segment(a, b, rect)
        if seg is None:
            best, cur = max(best, cur, key=_length), []
            continue
        s0, s1 = seg
        if cur and np.allclose(cur[-1], s0):
            cur.append(s1)
        else:
            best, cur = max(best, cur, key=_length), [s0, s1]
    return max(best, cur, key=_length)


def draw(image, overlay, H=None, boxes=(), names=None, tone='strength', occlusion=True, view=None):
    """(annotated image, labels [{text, x, y, tone}], drawn kinds) from a videoOverlay record (source px). view: the
    shown part of the frame (x0, y0, x1, y1); a line leaving it is cut at its edge, so its arrowhead stays in the picture."""
    names = names or {}
    h, w = image.shape[:2]
    ow, oh = float(overlay.get('width') or w), float(overlay.get('height') or h)
    sx, sy = w/ow, h/oh

    def P(p):
        return np.array([float(p[0])*sx, float(p[1])*sy])

    def poly(q):
        return np.array([[float(a)*sx, float(b)*sy] for a, b in q])
    G = Ground.make(H)
    pen = Pen(image, G, 1.0)
    els = [e for e in overlay.get('elements') or [] if isinstance(e, dict)]
    feet, boxes_of, labels, drawn = {}, {}, [], []
    for e in els:
        if e.get('type') in ('focus', 'support', 'player') and e.get('id') is not None:
            feet[e['id']] = P((e['x'], e['y']))
            b = e.get('box')
            boxes_of[e['id']] = [b[0]*sx, b[1]*sy, b[2]*sx, b[3]*sy] if isinstance(b, list) and len(b) == 4 else None
    good, warn, white = tone_colour('strength'), tone_colour('improve'), bgr(COLOURS['white'])
    main = good if tone in ('strength', 'good') else warn
    shortest = MIN_LINE_SHARE*w

    def line_pts(e):
        """The points of a line element in image px, cut to the view; None when nothing readable is left."""
        if e.get('type') in ('passLine', 'moveArrow'):
            if not (isinstance(e.get('from'), list) and isinstance(e.get('to'), list)):
                return None
            pts = [P(e['from']), P(e['to'])]
            if view is not None:
                seg = clip_segment(pts[0], pts[1], view)
                if seg is None:
                    return None
                pts = list(seg)
        else:
            if not (isinstance(e.get('points'), list) and len(e['points']) >= 2):
                return None
            pts = list(poly(e['points']))
            if view is not None:
                pts = clip_polyline(pts, view)
        return pts if len(pts) >= 2 and _length(pts) >= shortest else None   # a line too short to read is clutter
    # areas first (under everything), then lines, then rings
    for e in els:
        t = e.get('type')
        if t == 'channel' and isinstance(e.get('polygon'), list) and len(e['polygon']) >= 3:
            exposed = e.get('semantic') == 'exposed' or (e.get('semantic') is None and tone not in ('strength', 'good'))
            pen.area(poly(e['polygon']), bgr(COLOURS['exposed']) if exposed else good, .24 if exposed else .20)
            drawn.append('exposed' if exposed else 'space')
        elif t == 'suggestedZone' and isinstance(e.get('polygon'), list) and len(e['polygon']) >= 3:
            pen.area(poly(e['polygon']), bgr(COLOURS['suggest']), .16, .95, dashed=True)
            drawn.append('suggestedZone')
    for e in els:
        t = e.get('type')
        if t == 'relation' and e.get('a') in feet and e.get('b') in feet:
            a, b = feet[e['a']], feet[e['b']]
            pen.path([a, (a+b)/2, b], white, .5, dashed=not e.get('ok', True), arrow=False, metres=RIBBON_M*.3, shadow=False)
            drawn.append('relation')
        elif t in ('defLine', 'ballPath', 'passLine', 'moveArrow', 'arrow'):
            pts = line_pts(e)
            if pts is None:
                continue
            if t == 'defLine':
                pen.path(pts, white, .85, arrow=False, metres=RIBBON_M*.7)
                drawn.append('defLine')
            elif t == 'ballPath':
                pen.path(pts, bgr(COLOURS['lane']), .9, arrow=True, metres=RIBBON_M*.6)
                drawn.append('ballPath')
            elif t == 'passLine' and e.get('suggested'):
                pen.path(pts, bgr(COLOURS['suggest']), .95, dashed=True, arrow=True, metres=RIBBON_M*.7)
                drawn.append('suggestedPass')
            elif t == 'passLine':
                pen.path(pts, bgr(COLOURS['lane']), .9, arrow=True, metres=RIBBON_M*.6)
                drawn.append('pass')
            elif t == 'moveArrow':
                pen.path(pts, bgr(COLOURS['suggest']), .95, dashed=True, arrow=True)
                drawn.append('suggestedMove')
            else:
                pen.path(pts, main, .95, arrow=True, fade=True)
                drawn.append('run')
    order = {'player': 0, 'support': 1, 'focus': 2}
    for e in sorted((e for e in els if e.get('type') in order), key=lambda e: order[e['type']]):
        pid = e.get('id')
        if pid not in feet:
            continue
        box = boxes_of.get(pid)
        if e['type'] == 'focus':
            col = good if e.get('tone') == 'strength' else warn
            pen.ring(feet[pid], box, col, 3.0 if not e.get('secondary') else 2.3, 1.0, fill=.12)
            drawn.append('focus')
            if pid in names and len(labels) < 3:
                labels.append({'id': pid, 'text': names[pid], 'tone': 'strength' if e.get('tone') == 'strength' else 'improve',
                               'x': feet[pid][0], 'y': (box[1] if box else feet[pid][1]-40*pen.k/PRINT), 'kind': 'focus'})
        elif e['type'] == 'support':
            pen.ring(feet[pid], box, white, 1.9, .85, fill=.05)
            drawn.append('support')
            if pid in names and len(labels) < 3:
                labels.append({'id': pid, 'text': names[pid], 'tone': 'support', 'x': feet[pid][0],
                               'y': (box[1] if box else feet[pid][1]-40*pen.k/PRINT), 'kind': 'support'})
        else:
            pen.ring(feet[pid], box, bgr(COLOURS['opponent']), 1.7, .7, fill=0.0, glow=True)
            drawn.append('opponent')
    cut = people_mask(image, boxes) if occlusion and boxes else None
    out = pen.layer.composite(image, cut)
    return out, labels, drawn


def crop_box(image_size, overlay, boxes_of_interest=(), min_share=CROP_MIN_SHARE, aspect=ASPECT):
    """[x0, y0, w, h] of the frame to show: the people and drawings of the annotation with a margin, at the page's aspect,
    at least min_share of the frame's width, inside the frame (see the module doc)."""
    W, Hh = image_size
    ow, oh = float(overlay.get('width') or W), float(overlay.get('height') or Hh)
    sx, sy = W/ow, Hh/oh
    pts = []
    for e in overlay.get('elements') or []:
        if not isinstance(e, dict):
            continue
        for key in ('points', 'polygon'):
            for p in e.get(key) or []:
                if isinstance(p, list) and len(p) == 2:
                    pts.append((float(p[0])*sx, float(p[1])*sy))
        for key in ('from', 'to'):
            p = e.get(key)
            if isinstance(p, list) and len(p) == 2:
                pts.append((float(p[0])*sx, float(p[1])*sy))
        if e.get('type') in ('focus', 'support', 'player') and isinstance(e.get('box'), list) and len(e['box']) == 4:
            b = e['box']
            pts += [(b[0]*sx, b[1]*sy), ((b[0]+b[2])*sx, (b[1]+b[3])*sy)]
    for b in boxes_of_interest:
        pts += [(b[0], b[1]), (b[0]+b[2], b[1]+b[3])]
    pts = [(min(max(x, 0), W), min(max(y, 0), Hh)) for x, y in pts      # a point well outside the frame (a pass
           if -.02*W <= x <= 1.02*W and -.02*Hh <= y <= 1.02*Hh]         # into space beyond it) does not widen the crop
    if not pts:
        return [0, 0, W, Hh]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    mx, my = max(60.0, (x1-x0)*.14), max(50.0, (y1-y0)*.22)
    x0, x1, y0, y1 = x0-mx, x1+mx, y0-my*1.4, y1+my
    w, h = x1-x0, y1-y0
    w = max(w, min_share*W, h*aspect)
    h = w/aspect
    if h > Hh:
        h = Hh
        w = min(W, h*aspect)
    if w > W:
        w, h = W, W/aspect
    cx, cy = (x0+x1)/2, (y0+y1)/2
    left = min(max(0.0, cx-w/2), W-w)
    top = min(max(0.0, cy-h/2), Hh-h)
    return [int(round(left)), int(round(top)), int(round(w)), int(round(h))]


def crop_share(overlay, image_size):
    """The smallest share of the frame's width a crop may have: CROP_MIN_SHARE, less when the players of the moment are
    small in the frame (a far-away scene), so that they stand about PLAYER_SHARE of the picture's height."""
    W, Hh = image_size
    oh = float(overlay.get('height') or Hh)
    hs = sorted(float(e['box'][3])*Hh/oh for e in overlay.get('elements') or []
                if isinstance(e, dict) and e.get('type') in ('focus', 'support') and isinstance(e.get('box'), list)
                and len(e['box']) == 4 and float(e['box'][3]) > 0)
    if not hs:
        return CROP_MIN_SHARE
    bh = hs[len(hs)//2]
    return max(CROP_TIGHTEST, min(CROP_MIN_SHARE, bh/(PLAYER_SHARE*Hh)))


def picture(image, overlay, H=None, boxes=(), names=None, tone='strength', crop=True, max_width=MAX_WIDTH,
            quality=JPEG_QUALITY, aspect=ASPECT):
    """The figure's JPEG: {'jpeg', 'size' [w, h], 'crop' [x0, y0, w, h] source px, 'labels' (picture px), 'drawn'}."""
    h, w = image.shape[:2]
    box = crop_box((w, h), overlay, aspect=aspect, min_share=crop_share(overlay, (w, h))) if crop else [0, 0, w, h]
    x0, y0, cw, ch = box
    m = .025*cw
    view = (x0+m, y0+m, x0+cw-m, y0+ch-m) if crop else None
    drawn_img, labels, drawn = draw(image, overlay, H, boxes, names, tone, view=view)
    part = drawn_img[y0:y0+ch, x0:x0+cw]
    scale = 1.0
    if cw > max_width:
        scale = max_width/float(cw)
        part = cv2.resize(part, (max_width, int(round(ch*scale))), interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode('.jpg', part, [cv2.IMWRITE_JPEG_QUALITY, int(quality), cv2.IMWRITE_JPEG_PROGRESSIVE, 0])
    if not ok:
        raise ValueError('JPEG encoding failed')
    out_labels = []
    for lb in labels:
        x, y = (lb['x']-x0)*scale, (lb['y']-y0)*scale
        if 0 <= x <= part.shape[1] and 0 <= y <= part.shape[0]:
            out_labels.append(dict(lb, x=round(float(x), 1), y=round(float(y), 1)))
    return {'jpeg': data.tobytes(), 'size': [int(part.shape[1]), int(part.shape[0])], 'crop': box, 'labels': out_labels,
            'drawn': sorted(set(drawn)), 'scale': scale}
