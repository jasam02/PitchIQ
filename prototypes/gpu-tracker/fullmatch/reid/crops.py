"""Player crops of an assembled match, read selectively from the source video (Player Identity V2).

Nothing is tracked or detected again: the boxes are the segment runs' own (result.json of every segment), the frames
are read in one sequential pass over the video (OpenCV grab/read: 1,600-2,200 frames a second on the user's 1080p
matches, about 2 minutes for a 96-minute match).

What is sampled: every STEP_S of the frames each segment OWNS, every person box of a player or goalkeeper (officials
and rejected boxes are left out but still count as neighbours). Each sample keeps its segment, its segment identity
(or none), its local track, its match team, its state, how isolated it is (the largest IoU with any other box in the
frame) and whether the frame edge cuts it.

What is kept as a crop (CLEAN): isolated (IoU with every other box under ISOLATION_IOU: a crop of two overlapping
players is never a reference), not cut by the frame edge, at least MIN_PX tall (scaled with the video height). Crops
are cut around the box centre to the 2:1 shape of CROP_H x CROP_W with a small margin, area-averaged when shrinking.
At most MAX_CROPS are kept (spread evenly when there are more): about 14 KB each in memory.

Also made in the same pass: per fragment, up to THUMBS reference images for the review (the largest clean crops,
at least THUMB_SPACING_S apart, preferring frames where the run had confirmed the identity), JPEG at THUMB_H pixels.
"""
import math
import time
from collections import defaultdict

import numpy as np

STEP_S = 1.0             # seconds between sampled owned frames
MIN_PX = 24.0            # smallest box height kept as a crop, at 1080 rows (scaled with the video's height)
ISOLATION_IOU = .02      # a box overlapping any other box more than this is not a clean crop
CROP_H, CROP_W = 96, 48
MAX_CROPS = 140000
THUMBS = 6
THUMB_H = 112
THUMB_SPACING_S = 4.0
STATES = {'confirmed': 0, 'uncertain': 1, 'candidate': 2}
# sample columns
COLS = ('frame', 'segment', 'code', 'track', 'team', 'state', 'keeper', 'x', 'y', 'w', 'h', 'iou', 'edge', 'time')
C = {k: i for i, k in enumerate(COLS)}


def _max_iou(boxes, k):
    x, y, w, h = boxes[k]
    others = np.delete(boxes, k, axis=0)
    if not len(others):
        return 0.0
    ix = np.clip(np.minimum(x+w, others[:, 0]+others[:, 2])-np.maximum(x, others[:, 0]), 0, None)
    iy = np.clip(np.minimum(y+h, others[:, 1]+others[:, 3])-np.maximum(y, others[:, 1]), 0, None)
    inter = ix*iy
    union = w*h+others[:, 2]*others[:, 3]-inter
    return float((inter/np.maximum(union, 1e-9)).max())


def sample(index, read_result, folders, step_s=STEP_S, progress=None):
    """(rows [N x len(COLS)] float64, identity keys ['segment|local id', ...] indexed by the 'code' column, video size).
    read_result(folder) -> a segment's result; folders: {segment index: artifact folder}."""
    team_of = {}
    for r in index.get('roster') or []:
        for seg, local in r.get('members') or []:
            team_of[(int(seg), local)] = r.get('team')
    fps = float((index.get('video') or {}).get('fps') or 25.0)
    every = max(1, int(round(step_s*fps)))
    rows, codes = [], {}
    size = None
    segments = index.get('segments') or []
    for n, s in enumerate(segments):
        result = read_result(folders[s['index']])
        W, H = int(result['video']['width']), int(result['video']['height'])
        size = (W, H)
        min_px = MIN_PX*H/1080.0
        swap = bool((s.get('teams') or {}).get('swap'))
        for f in result.get('frames') or []:
            fr = int(f['frame'])
            if not (s['own0'] <= fr < s['own1']) or (fr-s['own0']) % every:
                continue
            people = f.get('people') or []
            if not people:
                continue
            boxes = np.array([[q['box'][0]*W, q['box'][1]*H, q['box'][2]*W, q['box'][3]*H] for q in people], float)
            for k, q in enumerate(people):
                if q.get('state') in ('nontarget', 'rejected') or q.get('role') not in ('PLAYER', 'GOALKEEPER'):
                    continue
                x, y, w, h = boxes[k]
                if h < min_px:
                    continue
                pid = q.get('id')
                code = -1 if pid is None else codes.setdefault((int(s['index']), pid), len(codes))
                team = team_of.get((int(s['index']), pid)) if pid is not None else None
                if team is None and q.get('team') in ('A', 'B'):
                    team = ('B' if q['team'] == 'A' else 'A') if swap else q['team']
                edge = x < 2 or y < 2 or x+w > W-2 or y+h > H-2
                rows.append((fr, s['index'], code, int(q['track']) if q.get('track') is not None else -1,
                             {'A': 0, 'B': 1}.get(team, -1), STATES.get(q.get('state'), 3),
                             1 if q.get('role') == 'GOALKEEPER' else 0, x, y, w, h, _max_iou(boxes, k), float(edge),
                             float(f['time'])))
        del result
        if progress:
            progress((n+1)/max(1, len(segments)), 'Reading the players of every segment')
    keys = [f'{a}|{b}' for (a, b), _ in sorted(codes.items(), key=lambda kv: kv[1])]
    return (np.array(rows, dtype=np.float64) if rows else np.zeros((0, len(COLS)))), keys, size


def clean(rows):
    """The rows whose crop can be a reference (see the module doc)."""
    if not len(rows):
        return np.zeros(0, bool)
    return (rows[:, C['iou']] < ISOLATION_IOU) & (rows[:, C['edge']] == 0)


def thin(idx, cap=MAX_CROPS):
    """At most cap of the indices, spread evenly over them."""
    if len(idx) <= cap:
        return idx
    return idx[np.linspace(0, len(idx)-1, cap).round().astype(np.int64)]


def choose_thumbs(rows, keep, frag_of, k=THUMBS, spacing=THUMB_SPACING_S):
    """{fragment: [row indices]}: per fragment its largest clean crops, spacing seconds apart, confirmed frames first.
    frag_of: row index -> fragment id (or None)."""
    by = defaultdict(list)
    for i in np.flatnonzero(keep):
        f = frag_of.get(int(i))
        if f is not None:
            by[f].append(int(i))
    out = {}
    for f, idx in by.items():
        idx.sort(key=lambda i: (rows[i, C['state']] != 0, -rows[i, C['h']]))
        chosen = []
        for i in idx:
            if all(abs(rows[i, C['time']]-rows[j, C['time']]) >= spacing for j in chosen):
                chosen.append(i)
            if len(chosen) >= k:
                break
        out[f] = sorted(chosen, key=lambda i: rows[i, C['time']])
    return out


def _cut(img, x, y, w, h, out_h, out_w, margin_w=1.15, margin_h=1.06):
    import cv2
    H, W = img.shape[:2]
    cx, cy = x+w/2, y+h/2
    hh = h*margin_h
    ww = max(w*margin_w, hh*out_w/out_h)
    x0, y0 = int(round(cx-ww/2)), int(round(cy-hh/2))
    x1, y1 = int(round(cx+ww/2)), int(round(cy+hh/2))
    pad = [max(0, -y0), max(0, y1-H), max(0, -x0), max(0, x1-W)]
    c = img[max(0, y0):min(H, y1), max(0, x0):min(W, x1)]
    if c.size == 0:
        return np.zeros((out_h, out_w, 3), np.uint8)
    if any(pad):
        c = cv2.copyMakeBorder(c, pad[0], pad[1], pad[2], pad[3], cv2.BORDER_REPLICATE)
    return cv2.resize(c, (out_w, out_h), interpolation=cv2.INTER_AREA if hh > out_h else cv2.INTER_CUBIC)


def extract(video, rows, crop_idx, thumbs=None, progress=None):
    """One sequential pass over the video: crops (len(crop_idx) x CROP_H x CROP_W x 3 uint8, BGR) for the rows in
    crop_idx, and {fragment: JPEG bytes of a strip of its thumbnails} for thumbs ({fragment: [row indices]})."""
    import cv2
    need = defaultdict(list)
    for j, i in enumerate(crop_idx):
        need[int(rows[i, C['frame']])].append(('crop', j, int(i)))
    for f, idx in (thumbs or {}).items():
        for i in idx:
            need[int(rows[i, C['frame']])].append(('thumb', f, int(i)))
    crops = np.zeros((len(crop_idx), CROP_H, CROP_W, 3), np.uint8)
    got = np.zeros(len(crop_idx), bool)
    parts = defaultdict(dict)
    if not need:
        return crops, got, {}
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f'cannot open the video {video}')
    last = max(need)
    frame = 0
    started = time.time()
    try:
        while frame <= last:
            if frame in need:
                ok, img = cap.read()
                if not ok:
                    break
                for kind, key, i in need[frame]:
                    x, y, w, h = rows[i, C['x']:C['h']+1]
                    if kind == 'crop':
                        crops[key] = _cut(img, x, y, w, h, CROP_H, CROP_W)
                        got[key] = True
                    else:
                        th = THUMB_H
                        parts[key][i] = _cut(img, x, y, w, h, th, int(round(th/2)), margin_w=1.3, margin_h=1.1)
            elif not cap.grab():
                break
            frame += 1
            if progress and frame % 5000 == 0:
                progress(frame/max(1, last), 'Reading the players from the video')
    finally:
        cap.release()
    strips = {}
    for f, by_row in parts.items():
        order = [by_row[i] for i in sorted(by_row, key=lambda i: rows[i, C['time']])]
        ok, buf = cv2.imencode('.jpg', np.hstack(order), [cv2.IMWRITE_JPEG_QUALITY, 85])
        if ok:
            strips[f] = buf.tobytes()
    if progress:
        progress(1.0, f'Read the players from the video in {time.time()-started:.0f} s')
    return crops, got, strips


def fragment_of_rows(rows, keys, index):
    """{row index: fragment id} for the rows with a segment identity that belongs to a fragment of the match roster,
    inside that fragment's own time."""
    member = {}
    for r in index.get('roster') or []:
        for seg, local in r.get('members') or []:
            member[f'{int(seg)}|{local}'] = r['matchId']
    out = {}
    code = rows[:, C['code']].astype(np.int64) if len(rows) else np.zeros(0, np.int64)
    for i in np.flatnonzero(code >= 0):
        f = member.get(keys[code[i]])
        if f is not None:
            out[int(i)] = f
    return out


def fps_of(index):
    v = float((index.get('video') or {}).get('fps') or 25.0)
    return v if math.isfinite(v) and v > 0 else 25.0
