"""Hand labelling of the ball for the ball model (Claude labels by eye from rendered sheets).

    python tools/ballnet_label.py pool   VIDEO RUN_OR_MATCH OUT_POOL.json --frames F0:F1:STEP [--blobs 6]
    python tools/ballnet_label.py sheets OUT_POOL.json VIDEO RUN_OR_MATCH SHEET_DIR [--per 40]
    python tools/ballnet_label.py apply  OUT_POOL.json SHEET_DIR DECISIONS.json LABELS.json [--split test]
    python tools/ballnet_label.py search LABELS.json VIDEO RUN_OR_MATCH SHEET_DIR [--frames ...]

pool: the candidates of every chosen frame from two independent sources: the run's stored ball candidates (the old
detector, at its low threshold, with its tiles, search crops and proposals) and moving bright blobs (the double
difference of the camera-aligned frames two before and two after, tools/ballnet_frames.moving_blobs).
sheets: each candidate drawn as three camera-aligned crops (frame -2, the frame, frame +2: a moving ball changes place
against a still background, a painted spot does not), numbered cells, 40 to a sheet; an index maps cells to candidates.
apply: the decisions (JSON {"sheet name": {"ball": [cell, ...], "hidden": [frame, ...], "unsure": [cell, ...], "other":
[cell, ...]}}, every other cell of a sheet not the ball; 'other' is a ball that is not the match ball: neither right nor
wrong for a detector to find) become labels: a frame with a ball cell is 'visible' at that candidate's centre; a
frame listed under hidden is 'hidden'; a frame whose candidates were all ruled out is 'searched' (no candidate was the
ball: the search sheet decides it).
search: for frames still 'searched', a zoomed view of the region where the ball should be (between the nearest labelled
frames, else the frame's centre) with a pixel grid, to mark by eye.

Labels (tools/annotations/ball/<video key>.json): {"video", "fps", "width", "height", "frames": {index: {"state":
"visible"|"hidden"|"searched"|"unsure", "x", "y", "d", "src"}}}. Coordinates are source pixels."""
import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402

GAP = 2           # frames before/after shown with each candidate
CROP = 56         # source px of each crop (square)
ZOOM = 2          # display scale of the crops
COLS = 4          # candidates per sheet row (each 3 crops wide)


def _segments(path):
    path = Path(path)
    if (path/'segments').exists():
        return bf.match_segments(path)
    return [path]


def stored_candidates(run, frames, people=None):
    """{frame index: [(x, y, d, det, status)]} from the run's (or match segments') stored ball candidates; `people`, a
    dict, receives {frame index: [person boxes (x, y, w, h) in source px]}."""
    want = set(frames)
    out = {}
    for seg in _segments(run):
        lo, hi = 0, 10**12
        parts = seg.name.split('-')   # a match segment 'sNNN-fA-B' owns frames [A, B) (its pre-roll belongs to the one before)
        if len(parts) == 3 and parts[1].startswith('f'):
            lo, hi = int(parts[1][1:]), int(parts[2])
            if not any(lo <= f < hi for f in want):
                continue
        r = bf.load_result(seg)
        W, H = r['video']['width'], r['video']['height']
        for f in r['frames']:
            if f['frame'] in want and lo <= f['frame'] < hi and f['frame'] not in out:
                out[f['frame']] = [((c['box'][0]+c['box'][2]/2)*W, (c['box'][1]+c['box'][3]/2)*H, max(c['box'][2]*W, c['box'][3]*H),
                                    float(c.get('det', 0)), c.get('status')) for c in f.get('ballCandidates') or []]
                if people is not None:
                    people[f['frame']] = [(p['box'][0]*W, p['box'][1]*H, p['box'][2]*W, p['box'][3]*H) for p in f.get('people') or []]
    return out


def overlay_mask(video, cache_dir):
    """The video's static overlay mask (tools/ballnet_frames.static_overlay_mask), cached as a PNG next to the pool."""
    path = Path(cache_dir)/f'overlay_{Path(video).stem}.png'
    if path.exists():
        return (cv2.imread(str(path), cv2.IMREAD_GRAYSCALE) > 0).astype(np.uint8)
    mask = bf.static_overlay_mask(video)
    cv2.imwrite(str(path), mask*255)
    return mask


def build_pool(video, run, frames, blobs=4, cache_dir=None):
    motion = bf.StoredMotion(_segments(run))
    people = {}
    stored = stored_candidates(run, frames, people)
    exclude = overlay_mask(video, cache_dir) if cache_dir else None
    pool = {}
    chunk = sorted(frames)
    for start in range(0, len(chunk), 40):   # read in runs of nearby frames so memory stays small
        part = chunk[start:start+40]
        imgs = bf.read_frames(video, [g for f in part for g in (f-GAP, f, f+GAP)])
        for f in part:
            cands = [{'x': round(x, 1), 'y': round(y, 1), 'd': round(d, 1), 'src': 'old', 'det': round(det, 3), 'status': st}
                     for x, y, d, det, st in stored.get(f, [])
                     if exclude is None or not exclude[min(exclude.shape[0]-1, int(y)), min(exclude.shape[1]-1, int(x))]]
            found = bf.moving_blobs(imgs, motion, f, GAP, exclude=exclude, people=people.get(f, ())) if f in imgs else []
            for x, y, area, strength, white in found[:blobs]:
                if all(math.hypot(x-c['x'], y-c['y']) > 6 for c in cands):
                    cands.append({'x': round(x, 1), 'y': round(y, 1), 'd': round(2*math.sqrt(area/math.pi), 1), 'src': 'blob',
                                  'det': round(strength/100, 3), 'white': round(white, 2)})
            pool[str(f)] = cands
    return pool


def static_duplicates(items, motion, radius=3.0, within=30):
    """{(frame, cand): (frame, cand)} of candidates that sit where a candidate of an earlier frame (within `within`
    frames) stood, camera-compensated, within `radius` px and of a similar size: the same still thing, shown once."""
    reps, dup = [], {}
    for f, k, c in items:
        same = None
        for g, rk, rx, ry, rd in reversed(reps):
            if f-g > within:
                break
            if g == f:
                continue
            T = motion.to_frame(f, g)
            if T is None:
                continue
            p = T @ np.array([c['x'], c['y'], 1.0])
            if math.hypot(p[0]/p[2]-rx, p[1]/p[2]-ry) <= radius and abs(c['d']-rd) <= max(3.0, .5*rd):
                same = (g, rk)
                break
        if same is None:
            reps.append((f, k, c['x'], c['y'], c['d']))
        else:
            dup[(f, k)] = same
    return dup


def _aligned_crop(imgs, motion, f, other, x, y):
    """The crop around (x, y) of frame f, taken from frame `other` aligned into f's pixels."""
    h = CROP//2
    if other == f:
        src = imgs[f]
    else:
        T = motion.to_frame(other, f) if other in imgs else None
        if T is None:
            return np.zeros((CROP, CROP, 3), np.uint8)
        # warp only the needed region: shift the transform so the crop's corner is the origin
        S = np.array([[1, 0, -(x-h)], [0, 1, -(y-h)], [0, 0, 1]], np.float64)
        return cv2.warpPerspective(imgs[other], S @ T, (CROP, CROP), flags=cv2.INTER_LINEAR)
    pad = cv2.copyMakeBorder(src, h, h, h, h, cv2.BORDER_CONSTANT)
    xi, yi = int(round(x)), int(round(y))
    return pad[yi:yi+CROP, xi:xi+CROP].copy()


def render_sheets(pool, video, run, out_dir, per=40):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    motion = bf.StoredMotion(_segments(run))
    items = [(int(f), k, c) for f, cands in pool.items() for k, c in enumerate(cands)]
    items.sort(key=lambda t: (t[0], t[1]))
    dup = static_duplicates(items, motion)
    index = {'_dups': [[f, k, g, rk] for (f, k), (g, rk) in dup.items()]}
    items = [t for t in items if (t[0], t[1]) not in dup]
    for s0 in range(0, len(items), per):
        part = items[s0:s0+per]
        frames = sorted({f for f, _, _ in part})
        imgs = bf.read_frames(video, [g for f in frames for g in (f-GAP, f, f+GAP)])
        name = f'sheet_{s0//per:03d}'
        cells = []
        tiles = []
        for n, (f, k, c) in enumerate(part):
            if f not in imgs:
                continue
            strip = [_aligned_crop(imgs, motion, f, g, c['x'], c['y']) for g in (f-GAP, f, f+GAP)]
            strip = [cv2.resize(t, (CROP*ZOOM, CROP*ZOOM), interpolation=cv2.INTER_NEAREST) for t in strip]
            # a faint centre tick on the middle crop only (top and left edges), so the dot itself stays clean
            m = strip[1]
            cz = CROP*ZOOM//2
            cv2.line(m, (cz, 0), (cz, 6), (0, 0, 255), 1)
            cv2.line(m, (0, cz), (6, cz), (0, 0, 255), 1)
            tile = np.hstack([strip[0], np.full((CROP*ZOOM, 2, 3), 255, np.uint8), strip[1], np.full((CROP*ZOOM, 2, 3), 255, np.uint8), strip[2]])
            label = f"{n} f{f} {c['src']}"
            cv2.rectangle(tile, (0, 0), (len(label)*7+4, 13), (0, 0, 0), -1)
            cv2.putText(tile, label, (2, 10), cv2.FONT_HERSHEY_SIMPLEX, .35, (0, 255, 255), 1)
            tiles.append(np.pad(tile, ((3, 3), (3, 3), (0, 0)), constant_values=40))
            cells.append({'cell': n, 'frame': f, 'cand': k})
        if not tiles:
            continue
        while len(tiles) % COLS:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i+COLS]) for i in range(0, len(tiles), COLS)]
        cv2.imwrite(str(out_dir/f'{name}.png'), np.vstack(rows))
        index[name] = cells
    (out_dir/'index.json').write_text(json.dumps(index), encoding='utf-8')
    return index


def apply(pool, sheet_dir, decisions, labels_path, split=None, meta=None):
    index = json.loads((Path(sheet_dir)/'index.json').read_text(encoding='utf-8'))
    labels = json.loads(Path(labels_path).read_text(encoding='utf-8')) if Path(labels_path).exists() else dict(meta or {}, frames={})
    if split:
        labels.setdefault('splits', {})
    frames = labels['frames']
    seen = set()
    verdict = {}   # (frame, cand) -> 'ball' | 'unsure' | 'no'
    hidden = set()
    for name, cells in index.items():
        if name.startswith('_'):
            continue
        d = decisions.get(name)
        if d is None:
            continue
        ball, unsure, other = set(d.get('ball', [])), set(d.get('unsure', [])), set(d.get('other', []))
        for cell in cells:
            verdict[(cell['frame'], cell['cand'])] = ('ball' if cell['cell'] in ball else 'unsure' if cell['cell'] in unsure
                                                      else 'other' if cell['cell'] in other else 'no')
            seen.add(cell['frame'])
        hidden |= set(d.get('hidden', []))
    for f, k, g, rk in index.get('_dups', []):   # a still thing shown once: its decision holds where it was not shown
        if (g, rk) in verdict:
            verdict[(f, k)] = verdict[(g, rk)]
            seen.add(f)
    others = {}
    for (f, k), v in sorted(verdict.items()):
        c = pool[str(f)][k]
        if v == 'other':   # a ball that is not the match ball (a spare by the touchline): neither right nor wrong to find
            others.setdefault(str(f), []).append([c['x'], c['y'], c['d']])
        if v == 'ball':
            frames[str(f)] = {'state': 'visible', 'x': c['x'], 'y': c['y'], 'd': c['d'], 'src': f"cand-{c['src']}"}
        elif v == 'unsure' and frames.get(str(f), {}).get('state') != 'visible':
            frames[str(f)] = {'state': 'unsure', 'x': c['x'], 'y': c['y'], 'd': c['d'], 'src': f"cand-{c['src']}"}
    for f in hidden:
        if frames.get(str(f), {}).get('state') != 'visible':
            frames[str(f)] = {'state': 'hidden', 'src': 'eye'}
    for f, pts in others.items():
        frames.setdefault(f, {'state': 'searched', 'src': 'no-candidate'})
        frames[f]['others'] = pts
    for f in seen:
        frames.setdefault(str(f), {'state': 'searched', 'src': 'no-candidate'})
    if split:
        for f in seen:
            labels['splits'][str(f)] = split
    Path(labels_path).parent.mkdir(parents=True, exist_ok=True)
    Path(labels_path).write_text(json.dumps(labels, indent=0, sort_keys=True), encoding='utf-8')
    counts = {}
    for v in frames.values():
        counts[v['state']] = counts.get(v['state'], 0)+1
    return counts


def search_views(labels, video, run, out_dir, frames=None, half=128, zoom=3):
    """Zoomed views (with a 16 px grid, coordinates in source px) where the ball should be on frames still 'searched'."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fr = labels['frames']
    todo = sorted(int(f) for f, v in fr.items() if v['state'] == 'searched' and (frames is None or int(f) in frames))
    vis = sorted((int(f), v) for f, v in fr.items() if v['state'] == 'visible')
    W, H = labels['width'], labels['height']
    imgs = bf.read_frames(video, todo)
    index = {}
    tiles = []
    for f in todo:
        before = [v for g, v in vis if g < f and f-g <= 60]
        after = [v for g, v in vis if g > f and g-f <= 60]
        if before and after:
            cx, cy = (before[-1]['x']+after[0]['x'])/2, (before[-1]['y']+after[0]['y'])/2
        elif before or after:
            v = (before or after)[-1 if before else 0]
            cx, cy = v['x'], v['y']
        else:
            cx, cy = W/2, H*.55
        x0, y0 = int(np.clip(cx-half, 0, W-2*half)), int(np.clip(cy-half, 0, H-2*half))
        crop = cv2.resize(imgs[f][y0:y0+2*half, x0:x0+2*half], (2*half*zoom, 2*half*zoom), interpolation=cv2.INTER_NEAREST)
        for g in range(0, 2*half+1, 16):
            cv2.line(crop, (g*zoom, 0), (g*zoom, 4), (0, 255, 255), 1)
            cv2.line(crop, (0, g*zoom), (4, g*zoom), (0, 255, 255), 1)
            if g % 64 == 0:
                cv2.putText(crop, str(x0+g), (g*zoom+2, 14), cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 255, 255), 1)
                cv2.putText(crop, str(y0+g), (6, g*zoom+12), cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 255, 255), 1)
        cv2.putText(crop, f'f{f}', (2*half*zoom-70, 14), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 255), 1)
        cv2.imwrite(str(out_dir/f'search_{f}.png'), crop)
        index[str(f)] = {'x0': x0, 'y0': y0, 'zoom': zoom}
    (out_dir/'search_index.json').write_text(json.dumps(index), encoding='utf-8')
    return index


def overviews(pool, video, out_dir, per_window=1, gap_frames=30, scale=.5):
    """One view per window of pool frames (a window: frames no more than gap_frames apart), its middle frame at `scale`
    with every candidate circled and numbered as on the sheets' first column (old: yellow, blob: cyan)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = sorted(int(f) for f in pool)
    windows, cur = [], [frames[0]]
    for f in frames[1:]:
        if f-cur[-1] > gap_frames:
            windows.append(cur)
            cur = []
        cur.append(f)
    windows.append(cur)
    mids = [w[len(w)//2] for w in windows]
    imgs = bf.read_frames(video, mids)
    for w, m in zip(windows, mids):
        img = imgs[m].copy()
        for k, c in enumerate(pool[str(m)]):
            col = (0, 255, 255) if c['src'] == 'old' else (255, 255, 0)
            cv2.circle(img, (int(c['x']), int(c['y'])), 14, col, 2)
            cv2.putText(img, str(k), (int(c['x'])+14, int(c['y'])-8), cv2.FONT_HERSHEY_SIMPLEX, .8, col, 2)
        small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        cv2.putText(small, f'window {w[0]}-{w[-1]} shown f{m}', (8, 22), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 0, 255), 2)
        cv2.imwrite(str(out_dir/f'overview_{w[0]}.jpg'), small, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return windows


def zoom_view(video, frame, cx, cy, out, half_w=160, half_h=96, zoom=3, others=()):
    """A region of one frame magnified with a 16 px tick grid labelled in source pixels (to mark the ball by eye); also
    frame-2 and frame+2 of the same region side by side when `others` is given as a motion source (StoredMotion)."""
    W, H = 1920, 1080
    x0, y0 = int(np.clip(cx-half_w, 0, W-2*half_w)), int(np.clip(cy-half_h, 0, H-2*half_h))
    imgs = bf.read_frames(video, [frame])
    crop = cv2.resize(imgs[frame][y0:y0+2*half_h, x0:x0+2*half_w], (2*half_w*zoom, 2*half_h*zoom), interpolation=cv2.INTER_NEAREST)
    for g in range(0, 2*max(half_w, half_h)+1, 16):
        if g <= 2*half_w:
            cv2.line(crop, (g*zoom, 0), (g*zoom, 5 if g % 64 else 10), (0, 255, 255), 1)
            if g % 64 == 0:
                cv2.putText(crop, str(x0+g), (g*zoom+2, 22), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 255, 255), 1)
        if g <= 2*half_h:
            cv2.line(crop, (0, g*zoom), (5 if g % 64 else 10, g*zoom), (0, 255, 255), 1)
            if g % 64 == 0 and g:
                cv2.putText(crop, str(y0+g), (12, g*zoom+5), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 255, 255), 1)
    cv2.putText(crop, f'f{frame}', (2*half_w*zoom-80, 22), cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 0, 255), 2)
    cv2.imwrite(str(out), crop)
    return x0, y0


def propagate(marks, frames, motion):
    """Positions for `frames` from keyframe marks {frame: {'state': 'visible'|'hidden'|'out'|'unsure', 'x', 'y', 'd'}}:
    between two visible marks, linear in time in the first mark's camera-compensated pixels (a pass rolls straight;
    a lofted ball is marked more densely); before the first / after the last visible mark, held still (camera motion
    only); next to a mark that is not visible, that mark's state until halfway to the neighbouring mark.
    Returns {frame: {'state', 'x', 'y', 'd', 'src'}}."""
    keys = sorted(marks)
    out = {}

    def moved(x, y, a, b):
        T = motion.to_frame(a, b)
        if T is None:
            return None
        q = T @ np.array([x, y, 1.0])
        return q[0]/q[2], q[1]/q[2]
    for f in frames:
        if f in marks:
            out[f] = dict(marks[f], src='eye')
            continue
        a = max((k for k in keys if k < f), default=None)
        b = min((k for k in keys if k > f), default=None)
        va = a is not None and marks[a]['state'] == 'visible'
        vb = b is not None and marks[b]['state'] == 'visible'
        q, d = None, 8.0
        if va and vb:
            pb = moved(marks[b]['x'], marks[b]['y'], b, a)
            if pb is not None:
                u = (f-a)/(b-a)
                x, y = marks[a]['x']+u*(pb[0]-marks[a]['x']), marks[a]['y']+u*(pb[1]-marks[a]['y'])
                q = moved(x, y, a, f)
                d = marks[a].get('d', 8)+u*(marks[b].get('d', 8)-marks[a].get('d', 8))
        else:
            near = a if b is None or (a is not None and f-a <= b-f) else b
            if marks[near]['state'] != 'visible':
                out[f] = {'state': marks[near]['state'], 'src': 'interp'}
                continue
            q = moved(marks[near]['x'], marks[near]['y'], near, f)
            d = marks[near].get('d', 8)
        if q is None:
            out[f] = {'state': 'unsure', 'src': 'interp'}
        else:
            out[f] = {'state': 'visible', 'x': round(q[0], 1), 'y': round(q[1], 1), 'd': round(d, 1), 'src': 'interp'}
    return out


def verify_grid(video, labels, out, half=28, zoom=2, cols=6):
    """Every labelled frame's crop around its label (visible) or around the nearest visible label (others), with the
    state written on it and edge ticks at the label (the ball itself stays uncovered)."""
    frames = sorted(labels)
    imgs = bf.read_frames(video, frames)
    vis = [(f, v) for f, v in sorted(labels.items()) if v.get('state') == 'visible']
    tiles = []
    for f in frames:
        v = labels[f]
        if v.get('state') == 'visible':
            x, y = v['x'], v['y']
        elif vis:
            g, w = min(vis, key=lambda t: abs(t[0]-f))
            x, y = w['x'], w['y']
        else:
            x, y = 960, 540
        pad = cv2.copyMakeBorder(imgs[f], half, half, half, half, cv2.BORDER_CONSTANT)
        xi, yi = int(round(x)), int(round(y))
        crop = cv2.resize(pad[yi:yi+2*half, xi:xi+2*half], (2*half*zoom, 2*half*zoom), interpolation=cv2.INTER_NEAREST)
        c = half*zoom
        if v.get('state') == 'visible':
            for (p0, p1) in (((c, 0), (c, 8)), ((c, 2*c-8), (c, 2*c)), ((0, c), (8, c)), ((2*c-8, c), (2*c, c))):
                cv2.line(crop, p0, p1, (0, 0, 255), 1)
        txt = f"f{f} {v.get('state', '?')[:3]}{'' if v.get('src') == 'interp' else '*'}"
        cv2.rectangle(crop, (0, 2*c-12), (len(txt)*6+2, 2*c), (0, 0, 0), -1)
        cv2.putText(crop, txt, (1, 2*c-2), cv2.FONT_HERSHEY_SIMPLEX, .32, (0, 255, 255), 1)
        tiles.append(np.pad(crop, ((1, 1), (1, 1), (0, 0)), constant_values=255))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out), np.vstack(rows))


def zoom_strip(video, motion, frames, ref, x, y, out, half_w=110, half_h=70, zoom=2, cols=3):
    """One magnified region per frame, centred on (x, y) of frame `ref` carried by the camera motion, ticks every 16 source
    px labelled every 64 (source pixels), the frame number on each tile: to read the ball's position by eye."""
    W, H = 1920, 1080
    imgs = bf.read_frames(video, frames)
    tiles, origin = [], {}
    for f in frames:
        T = motion.to_frame(ref, f)
        q = T @ np.array([x, y, 1.0]) if T is not None else np.array([x, y, 1.0])
        cx, cy = q[0]/q[2], q[1]/q[2]
        x0, y0 = int(np.clip(cx-half_w, 0, W-2*half_w)), int(np.clip(cy-half_h, 0, H-2*half_h))
        crop = cv2.resize(imgs[f][y0:y0+2*half_h, x0:x0+2*half_w], (2*half_w*zoom, 2*half_h*zoom), interpolation=cv2.INTER_NEAREST)
        for g in range(0, 2*half_w+1, 16):
            cv2.line(crop, (g*zoom, 0), (g*zoom, 4 if (x0+g) % 64 else 9), (0, 255, 255), 1)
            if (x0+g) % 64 < 16 and g % 16 == 0 and g < 2*half_w-20:
                cv2.putText(crop, str(x0+g), (g*zoom+2, 18), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
        for g in range(0, 2*half_h+1, 16):
            cv2.line(crop, (0, g*zoom), (4 if (y0+g) % 64 else 9, g*zoom), (0, 255, 255), 1)
            if (y0+g) % 64 < 16 and 0 < g < 2*half_h-10:
                cv2.putText(crop, str(y0+g), (11, g*zoom+4), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
        cv2.putText(crop, f'f{f}', (2*half_w*zoom-62, 2*half_h*zoom-6), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 255), 1)
        tiles.append(np.pad(crop, ((2, 2), (2, 2), (0, 0)), constant_values=255))
        origin[f] = (x0, y0)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out), np.vstack(rows))
    return origin


def _frames_arg(text):
    out = []
    for part in text.split(','):
        a = [int(v) for v in part.split(':')]
        out += list(range(a[0], a[1]+1, a[2] if len(a) > 2 else 1)) if len(a) > 1 else [a[0]]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('pool')
    p.add_argument('video'), p.add_argument('run'), p.add_argument('out')
    p.add_argument('--frames', required=True), p.add_argument('--blobs', type=int, default=4)
    p.add_argument('--cache', help='folder for the cached overlay mask (default: next to the pool file)')
    s = sub.add_parser('sheets')
    s.add_argument('pool'), s.add_argument('video'), s.add_argument('run'), s.add_argument('out')
    s.add_argument('--per', type=int, default=40)
    a = sub.add_parser('apply')
    a.add_argument('pool'), a.add_argument('sheets'), a.add_argument('decisions'), a.add_argument('labels')
    a.add_argument('--split'), a.add_argument('--key'), a.add_argument('--fps', type=float), a.add_argument('--size', default='1920x1080')
    z = sub.add_parser('zoom')
    z.add_argument('video'), z.add_argument('frame', type=int), z.add_argument('cx', type=float), z.add_argument('cy', type=float)
    z.add_argument('out'), z.add_argument('--half', default='160x96'), z.add_argument('--zoom', type=int, default=3)
    o = sub.add_parser('overview')
    o.add_argument('pool'), o.add_argument('video'), o.add_argument('out')
    q = sub.add_parser('search')
    q.add_argument('labels'), q.add_argument('video'), q.add_argument('run'), q.add_argument('out')
    q.add_argument('--frames')
    args = ap.parse_args(argv)
    if args.cmd == 'pool':
        pool = build_pool(args.video, args.run, _frames_arg(args.frames), args.blobs, args.cache or str(Path(args.out).parent))
        Path(args.out).write_text(json.dumps(pool), encoding='utf-8')
        print(len(pool), 'frames,', sum(len(v) for v in pool.values()), 'candidates')
    elif args.cmd == 'sheets':
        pool = json.loads(Path(args.pool).read_text(encoding='utf-8'))
        index = render_sheets(pool, args.video, args.run, args.out, args.per)
        print(len(index), 'sheets in', args.out)
    elif args.cmd == 'apply':
        pool = json.loads(Path(args.pool).read_text(encoding='utf-8'))
        w, h = (int(v) for v in args.size.split('x'))
        meta = {'video': args.key, 'fps': args.fps, 'width': w, 'height': h}
        print(apply(pool, args.sheets, json.loads(Path(args.decisions).read_text(encoding='utf-8')), args.labels, args.split, meta))
    elif args.cmd == 'zoom':
        hw, hh = (int(v) for v in args.half.split('x'))
        print(zoom_view(args.video, args.frame, args.cx, args.cy, args.out, hw, hh, args.zoom))
    elif args.cmd == 'overview':
        pool = json.loads(Path(args.pool).read_text(encoding='utf-8'))
        print(len(overviews(pool, args.video, args.out)), 'windows')
    elif args.cmd == 'search':
        labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
        idx = search_views(labels, args.video, args.run, args.out, set(_frames_arg(args.frames)) if args.frames else None)
        print(len(idx), 'search views in', args.out)


if __name__ == '__main__':
    main()
