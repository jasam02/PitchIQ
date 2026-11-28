"""Mine training material for the ball model from a video without a run: sample windows, give them a light run
(tools/ballnet_motion.py: people + camera motion), run the current BallNet over them, decode its path and turn what it
found - and what it was unsure about - into proposals for review on numbered grids.

    python tools/ballnet_mine.py windows VIDEO DIR --count 60 --seconds 6 [--range A:B] [--seed 1] [--avoid LABELS.json ...]
    python tools/ballnet_mine.py peaks   MODEL VIDEO DIR [--tag v3]
    python tools/ballnet_mine.py propose DIR [--tag v3] [--every 5]
    python tools/ballnet_mine.py grids   DIR VIDEO --kind path|weak|off [--tag v3]
    python tools/ballnet_mine.py apply   DIR DECISIONS.json --kind path|weak|off --key KEY [--tag v3]
    python tools/ballnet_mine.py finish  DIR LABELS.json NEGATIVES.json LOCAL.json IGNORE.json --key KEY [--tag v3]
    python tools/ballnet_mine.py ignore  DIR LABELS.json IGNORE.json [--tag v3]     (labels made another way, e.g. by eye)

DIR holds windows.json, light/ (the light run), peaks_<tag>.json, props_<tag>.json and grids_<tag>_<kind>/:
  path   every Nth sighting on the decoded path (plus each stretch's first and last): almost all of them the ball; the
         reviewer names the tiles that are NOT (or cannot be told);
  weak   peaks the path did not take (score >= WEAK_FLOOR) close to where the path is or was going, and the better peaks
         of windows without any path: the ball the model half-saw (a hard positive) or what it half-took for it (a hard
         negative);
  off    confident peaks (>= OFF_FLOOR) away from the path, and stretches the still-and-unattended rule dropped: a ball
         at rest, a spare ball, a speck, a sock.
weak and off peaks that are the same thing from frame to frame form a chain. Weak chains shorter than WEAK_CHAIN are
left out, and when a video has more chains than can be reviewed a random share of them is kept; of each chain the first
and last member are shown (and the middle one of long chains), next to each other on the sheet; a verdict two
neighbouring shown members share is given to the members between them (every 5th member of an 'off' chain).
What review makes of them (apply -> verdicts_<tag>.json, finish -> the four files training reads):
  LABELS     'path' tiles left standing: the ball of that frame (the frame is supervised everywhere);
  LOCAL      'weak' / 'off' tiles named 'yes': a ball at that place (only the place is supervised: whether it is the
             match ball, and where the match ball is if not, is not known);
  NEGATIVES  tiles named 'no': not a ball (only the place is supervised);
  IGNORE     tiles named 'other', and every confident peak of a labelled frame that nobody reviewed: left out of the loss."""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ball_track   # noqa: E402
from soccer.ball_path import _pixels_per_metre   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl, ballnet_motion as bm   # noqa: E402
from tools.ballnet_track_eval import stored   # noqa: E402

WEAK_FLOOR = .05     # peaks below this are not proposed at all
WEAK_REACH_PX = 70   # a weak peak is proposed when the path passes within this of it (camera-compensated) within WEAK_FRAMES
WEAK_FRAMES = 20
OFF_FLOOR = .3
LONE_FLOOR = .1      # in a window without any path: peaks from this score
WEAK_CHAIN = 5       # weak peaks are proposed when the same thing shows in at least this many frames
CHAIN = {'weak': (25.0, 6, 6), 'off': (10.0, 45, 30)}   # per group: reach px, frames a chain may skip, members between two shown ones
IGNORE_FLOOR = .2    # an unreviewed peak of a labelled frame from this score is left out of the loss
SAME_PX = 12.0


def choose_windows(video, count, seconds, lo=None, hi=None, seed=1, avoid=(), margin=150):
    """`count` windows of `seconds`, one at a random place of each of `count` equal parts of [lo, hi) (the middle 94%
    of the video by default), none within `margin` frames of an `avoid` frame (labelled test or validation frames)."""
    cap = cv2.VideoCapture(str(video))
    n, fps = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), float(cap.get(cv2.CAP_PROP_FPS))
    cap.release()
    lo = int(n*.03) if lo is None else lo
    hi = int(n*.97) if hi is None else hi
    length = int(round(seconds*fps))
    rng = random.Random(seed)
    avoid = sorted(avoid)
    out = []
    part = (hi-lo)/count
    for k in range(count):
        a0, a1 = int(lo+k*part), int(lo+(k+1)*part)-length
        for _ in range(40):
            a = rng.randint(a0, max(a0, a1))
            if not any(a-margin <= f <= a+length+margin for f in avoid):
                out.append([a, a+length-1])
                break
    return out, fps, n


def run_peaks(model, video, folder, tag, batch=6):
    from soccer.ballnet_runner import BallRunner
    folder = Path(folder)
    windows = json.loads((folder/'windows.json').read_text(encoding='utf-8'))
    total, made = bm.run(video, folder/'light', windows, progress=lambda k, n: print(f'  light run {k}/{n}', flush=True) if k % 10 == 0 or k == n else None)
    print('light run:', total, 'frames in', made, 'new segments', flush=True)
    motion = bf.StoredMotion(bl._segments(folder/'light'))
    path = folder/f'peaks_{tag}.json'
    data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'model': str(model), 'frames': {}}
    runner = BallRunner(model, batch=batch)
    for k, (a, b) in enumerate(windows):
        if str(a) in data['frames'] and str(b) in data['frames']:
            continue
        peaks = runner.run(video, a, b, motion.to_frame)
        for f, pk in peaks.items():
            data['frames'][str(f)] = [list(p) for p in pk]
        if (k+1) % 10 == 0 or k+1 == len(windows):
            print(f'  peaks {k+1}/{len(windows)}', flush=True)
            path.write_text(json.dumps(data), encoding='utf-8')
    path.write_text(json.dumps(data), encoding='utf-8')
    return len(data['frames'])


def decode_window(folder, peaks, a, b):
    """The decoded path of one window: frame indices, peaks, path (per frame None or ((x, y, p), link)), dropped
    (positions of still-and-unattended stretches), T, Tinv, people, (W, H)."""
    frames, motions, W, H = stored(Path(folder)/'light', a, b)
    idx = [f['frame'] for f in frames]
    times = [f['time'] for f in frames]
    people = [[p for p in f.get('people', [])] for f in frames]
    pk = [[tuple(p) for p in peaks.get(str(i), [])] for i in idx]
    path, T, Tinv = ball_track.decode(pk, times, motions, people, W, H)
    dropped = set(ball_track.still_unattended(path, T, Tinv, people, W, H)[0]) if ball_track.APPEAR_RULE else set()
    return idx, pk, path, dropped, T, Tinv, people, (W, H)


def propose(folder, tag, every=5, limit=None, seed=7):
    """{'path': [...], 'weak': [...], 'off': [...], 'chains': {id: {'group', 'members': [[frame, x, y, score, d], ...]}}}.
    Every proposal: {frame, x, y, d, score, kind, window}; weak / off ones also {chain, pos} (its place in its chain)."""
    folder = Path(folder)
    windows = json.loads((folder/'windows.json').read_text(encoding='utf-8'))
    peaks = json.loads((folder/f'peaks_{tag}.json').read_text(encoding='utf-8'))['frames']
    out = {'path': [], 'weak': [], 'off': [], 'chains': {}}
    stats = {'frames': 0, 'onPath': 0, 'dropped': 0, 'windowsWithPath': 0}
    limit = limit or {'weak': 200, 'off': 80}   # chains reviewed per video
    found = {'weak': [], 'off': []}
    for w, (a, b) in enumerate(windows):
        idx, pk, path, dropped, T, Tinv, people, (W, H) = decode_window(folder, peaks, a, b)
        n = len(idx)
        stats['frames'] += n
        on = [i for i in range(n) if path[i] is not None and i not in dropped]
        stats['onPath'] += len(on)
        stats['dropped'] += len(dropped)
        stats['windowsWithPath'] += bool(on)

        def size(i, y):
            return round(float(np.clip(.22*_pixels_per_metre(people[i] or [], y, H), 4.0, 24.0)), 1)
        # the path: every Nth sighting of each stretch, its first and last
        stretch = []
        for i in range(n+1):
            cont = i < n and path[i] is not None and i not in dropped and (not stretch or (path[i][1] is not None and path[i][1]['from'] == stretch[-1]))
            if cont:
                stretch.append(i)
                continue
            if stretch:
                for i2 in sorted(set(stretch[::every]) | {stretch[0], stretch[-1]}):
                    x, y, p = path[i2][0]
                    out['path'].append({'frame': idx[i2], 'x': round(float(x), 1), 'y': round(float(y), 1), 'd': size(i2, y), 'score': round(float(p), 3),
                                        'kind': 'path', 'window': w})
            stretch = [i] if i < n and path[i] is not None and i not in dropped else []
        # weak peaks near the path, confident peaks away from it, dropped stretches: chained from frame to frame
        chains = {'weak': [], 'off': []}
        for i in range(n):
            for x, y, p in pk[i]:
                if p < WEAK_FLOOR:
                    continue
                taken = path[i] is not None and abs(path[i][0][0]-x) < 1e-6 and abs(path[i][0][1]-y) < 1e-6
                if taken and i not in dropped:
                    continue
                near = None
                if not taken:
                    for j in on:
                        if abs(j-i) > WEAK_FRAMES:
                            continue
                        qx, qy = ball_track._apply(T[i] @ Tinv[j], path[j][0][0], path[j][0][1])
                        dist = math.hypot(qx-x, qy-y)
                        if dist <= WEAK_REACH_PX*(1+abs(j-i)/8.0) and (near is None or dist < near):   # the ball moves on: a wider reach the longer ago
                            near = dist
                on_here = path[i] is not None and i not in dropped
                if taken:
                    group, kind = 'off', 'dropped'
                elif near is not None and not on_here:
                    group, kind = 'weak', 'weak'
                elif near is None and p >= OFF_FLOOR:
                    group, kind = 'off', 'off'
                elif near is None and not on and p >= LONE_FLOOR:
                    group, kind = 'weak', 'lone'
                else:
                    continue
                reach, skip, _ = CHAIN[group]
                best = None
                for c in chains[group]:
                    j, cx, cy = c['last']
                    if j == i or i-j > skip:
                        continue
                    qx, qy = ball_track._apply(T[i] @ Tinv[j], cx, cy)
                    dist = math.hypot(qx-x, qy-y)
                    if dist <= reach and (best is None or dist < best[0]):
                        best = (dist, c)
                if best is None:
                    best = (0.0, {'members': [], 'kind': kind})
                    chains[group].append(best[1])
                best[1]['members'].append([idx[i], round(float(x), 1), round(float(y), 1), round(float(p), 3), size(i, y)])
                best[1]['last'] = (i, x, y)
        for group, cs in chains.items():
            for c in cs:
                if group == 'weak' and len(c['members']) < WEAK_CHAIN:
                    continue               # a blip: too many of them to review, and a one-frame verdict teaches little
                found[group].append((w, c))
    rng = random.Random(seed)
    for group, cs in found.items():
        if len(cs) > limit[group]:         # more than can be reviewed: a random share of the chains
            stats[f'{group}ChainsLeftOut'] = len(cs)-limit[group]
            cs = [cs[k] for k in sorted(rng.sample(range(len(cs)), limit[group]))]
        for w, c in cs:
            m = len(c['members'])
            shown = {0, m-1} | ({m//2} if m >= (16 if group == 'weak' else 60) else set())
            cid = f'{group}{len(out["chains"])}'
            out['chains'][cid] = {'group': group, 'members': c['members']}
            for pos in sorted(shown):      # a chain's shown members stay next to each other on the sheet
                f, x, y, p, d = c['members'][pos]
                out[group].append({'frame': f, 'x': x, 'y': y, 'd': d, 'score': p, 'kind': c['kind'], 'window': w, 'chain': cid, 'pos': pos})
    out['path'].sort(key=lambda p: (p['frame'], p['x']))
    return out, stats


def _crop(img, x, y, half, size, T=None):
    """A (2 half)^2 source-px crop around (x, y) of the frame's pixels, drawn at size x size (img carried in by T)."""
    z = size/(2.0*half)
    S = np.array([[z, 0, z*(half-x)], [0, z, z*(half-y)], [0, 0, 1]], np.float64)
    M = S if T is None else S @ np.asarray(T, np.float64)
    return cv2.warpPerspective(img, M, (size, size), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


def render(props, video, light, out_dir, kind):
    """Numbered tiles. 'path': three small crops (the place 8 frames before, in the frame, 8 after; camera-aligned), 54 to
    a sheet. 'weak' / 'off': the same three with more around them (6 frames apart) and a fourth, the frame's centre
    magnified, 20 to a sheet. The proposal is the centre of every crop (ticks on the edges; red on the frame itself)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    motion = bf.StoredMotion(bl._segments(light))
    per, cols, half, size, around, zoom_half = (54, 3, 24, 96, (-8, 8), None) if kind == 'path' else (20, 2, 40, 160, (-6, 6), 13)
    order = {}
    for g0 in range(0, len(props), per):
        part = props[g0:g0+per]
        imgs = bf.read_frames(video, [p['frame']+o for p in part for o in (around[0], 0, around[1])])
        tiles = []
        for n, p in enumerate(part):
            f = p['frame']
            crops = []
            for o in (around[0], 0, around[1]):
                T = motion.to_frame(f+o, f) if o else None
                if (o and T is None) or f+o not in imgs:
                    crops.append(np.zeros((size, size, 3), np.uint8))
                else:
                    crops.append(_crop(imgs[f+o], p['x'], p['y'], half, size, T))
            if zoom_half:
                crops.append(_crop(imgs[f], p['x'], p['y'], zoom_half, size))
            c = size//2
            for k, cr in enumerate(crops):
                col = (0, 0, 255) if k in (1, 3) else (0, 200, 255)
                for p0, p1 in (((c, 0), (c, 7)), ((c, size-8), (c, size-1)), ((0, c), (7, c)), ((size-8, c), (size-1, c))):
                    cv2.line(cr, p0, p1, col, 1)
            sep = np.full((size, 2, 3), 255, np.uint8)
            row = crops[0]
            for cr in crops[1:]:
                row = np.hstack([row, sep, cr])
            cv2.rectangle(row, (0, 0), (19, 12), (0, 0, 0), -1)
            cv2.putText(row, str(n), (1, 10), cv2.FONT_HERSHEY_SIMPLEX, .36, (0, 255, 255), 1)
            tiles.append(np.pad(row, ((2, 2), (2, 2), (0, 0)), constant_values=90))
        while len(tiles) % cols:
            tiles.append(np.zeros_like(tiles[0]))
        name = f'grid_{g0//per:03d}'
        cv2.imwrite(str(out_dir/f'{name}.png'), np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]))
        order[name] = list(range(g0, g0+len(part)))
    (out_dir/'order.json').write_text(json.dumps(order), encoding='utf-8')
    return len(order)


def apply(folder, tag, kind, decisions):
    """Reviewed grids -> verdicts_<tag>.json (per proposal and, through the chains, per chain member). decisions:
    {grid: {'yes': [...], 'no': [...], 'other': [...], 'skip': [...]}} or, for 'path' grids, {grid: [not the ball]}.
    On 'path' grids an unnamed tile is the ball; on 'weak' / 'off' grids an unnamed tile is undecided."""
    folder = Path(folder)
    props = json.loads((folder/f'props_{tag}.json').read_text(encoding='utf-8'))
    order = json.loads((folder/f'grids_{tag}_{kind}'/'order.json').read_text(encoding='utf-8'))
    vpath = folder/f'verdicts_{tag}.json'
    verdicts = json.loads(vpath.read_text(encoding='utf-8')) if vpath.exists() else {'path': {}, 'weak': {}, 'off': {}}
    count = {'yes': 0, 'no': 0, 'other': 0, 'skip': 0, 'grids': 0}
    for name, items in order.items():
        d = decisions.get(name)
        if d is None:
            continue
        count['grids'] += 1
        if isinstance(d, list):
            d = {'no': d}
        sets = {k: set(int(v) for v in d.get(k, [])) for k in ('yes', 'no', 'other', 'skip')}
        for n, item in enumerate(items):
            verdict = ('other' if n in sets['other'] else 'skip' if n in sets['skip'] else 'no' if n in sets['no']
                       else 'yes' if n in sets['yes'] or kind == 'path' else 'skip')
            verdicts[kind][str(item)] = verdict
            count[verdict] += 1
    vpath.write_text(json.dumps(verdicts), encoding='utf-8')
    return count


def finish(folder, tag, key, labels_path, negatives_path, local_path, ignore_path, fps=None, size=(1920, 1080)):
    """The verdicts of a video -> what training reads (merged into the files if they exist)."""
    folder = Path(folder)
    props = json.loads((folder/f'props_{tag}.json').read_text(encoding='utf-8'))
    verdicts = json.loads((folder/f'verdicts_{tag}.json').read_text(encoding='utf-8'))
    peaks = json.loads((folder/f'peaks_{tag}.json').read_text(encoding='utf-8'))['frames']

    def load(path, empty):
        path = Path(path)
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else empty
    labels = load(labels_path, {'video': key, 'fps': fps, 'width': size[0], 'height': size[1], 'split': 'train', 'frames': {},
                                'note': 'Training labels: BallNet proposals verified by eye on numbered grids (tools/ballnet_mine.py).'})
    negs = load(negatives_path, {'video': key, 'frames': {}})
    local = load(local_path, {'video': key, 'frames': {}})
    ignore = load(ignore_path, {'video': key, 'frames': {}})
    count = {'labels': 0, 'local': 0, 'negatives': 0, 'ignoreReviewed': 0, 'ignoreUnreviewed': 0, 'conflicts': 0}

    def add(store, f, pt):
        pts = store['frames'].setdefault(str(f), [])
        if not any(math.hypot(q[0]-pt[0], q[1]-pt[1]) <= SAME_PX for q in pts):
            pts.append(pt)
            return True
        return False
    for item, verdict in verdicts['path'].items():
        p = props['path'][int(item)]
        f = str(p['frame'])
        if verdict == 'yes':
            old = labels['frames'].get(f)
            if old and old.get('state') == 'visible' and math.hypot(old['x']-p['x'], old['y']-p['y']) > SAME_PX:
                count['conflicts'] += 1
                continue
            labels['frames'][f] = {'state': 'visible', 'x': p['x'], 'y': p['y'], 'd': p['d'], 'src': 'verified-path', 'score': p['score']}
            count['labels'] += 1
        elif verdict == 'no':
            count['negatives'] += add(negs, f, [p['x'], p['y']])
        elif verdict == 'other':
            count['ignoreReviewed'] += add(ignore, f, [p['x'], p['y']])
    for group in ('weak', 'off'):
        by_chain = {}
        for item, verdict in verdicts[group].items():
            p = props[group][int(item)]
            by_chain.setdefault(p['chain'], []).append((p['pos'], verdict))
        for cid, shown in by_chain.items():
            members = props['chains'][cid]['members']
            shown.sort()
            given = {pos: v for pos, v in shown}
            step = 1 if group == 'weak' else 5                 # a still thing's chain is hundreds of near-identical frames
            for (pa, va), (pb, vb) in zip(shown, shown[1:]):   # members between two shown ones that agree
                if va == vb and va in ('yes', 'no', 'other'):
                    every = step if va == 'yes' else max(step, 3)   # every confirmed ball; a third of what is not one
                    for pos in range(pa+every, pb, every):
                        given[pos] = va
            for pos, verdict in given.items():
                f, x, y, p, d = members[pos]
                lab = labels['frames'].get(str(f))
                on_label = lab is not None and lab.get('state') == 'visible' and math.hypot(lab['x']-x, lab['y']-y) <= SAME_PX
                if verdict == 'yes' and not on_label:
                    count['local'] += add(local, f, [x, y, d])
                elif verdict == 'no' and not on_label:
                    count['negatives'] += add(negs, f, [x, y])
                elif verdict == 'other':
                    count['ignoreReviewed'] += add(ignore, f, [x, y])
    # every confident peak of a supervised frame that no verdict covers: not the label, not a negative, not known
    for f, lab in labels['frames'].items():
        if lab.get('state') != 'visible':
            continue
        known = [[lab['x'], lab['y']]]+[q[:2] for q in negs['frames'].get(f, [])]+[q[:2] for q in local['frames'].get(f, [])]
        for x, y, p in peaks.get(f, []):
            if p >= IGNORE_FLOOR and not any(math.hypot(q[0]-x, q[1]-y) <= SAME_PX for q in known):
                count['ignoreUnreviewed'] += add(ignore, f, [x, y])
    for path, data in ((labels_path, labels), (negatives_path, negs), (local_path, local), (ignore_path, ignore)):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, indent=0, sort_keys=True), encoding='utf-8')
    return count


def unreviewed_peaks(labels, peaks, known=(), ignore=None, key=None):
    """{'frames': {f: [[x, y], ...]}}: every peak from IGNORE_FLOOR of a labelled frame that is neither the label nor one
    of the `known` stores' places (negatives, local balls) - to be left out of the loss."""
    ignore = ignore or {'video': key, 'frames': {}}
    added = 0
    for f, lab in labels['frames'].items():
        if lab.get('state') != 'visible':
            continue
        near = [[lab['x'], lab['y']]]
        for store in known:
            near += [q[:2] for q in store['frames'].get(f, [])]
        for x, y, p in peaks.get(f, []):
            if p >= IGNORE_FLOOR and not any(math.hypot(q[0]-x, q[1]-y) <= SAME_PX for q in near):
                pts = ignore['frames'].setdefault(f, [])
                if not any(math.hypot(q[0]-x, q[1]-y) <= SAME_PX for q in pts):
                    pts.append([x, y])
                    added += 1
    return ignore, added


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    w = sub.add_parser('windows')
    w.add_argument('video'), w.add_argument('dir')
    w.add_argument('--count', type=int, default=60), w.add_argument('--seconds', type=float, default=6.0)
    w.add_argument('--range'), w.add_argument('--seed', type=int, default=1), w.add_argument('--avoid', action='append', default=[])
    p = sub.add_parser('peaks')
    p.add_argument('model'), p.add_argument('video'), p.add_argument('dir'), p.add_argument('--tag', default='v3')
    q = sub.add_parser('propose')
    q.add_argument('dir'), q.add_argument('--tag', default='v3'), q.add_argument('--every', type=int, default=5)
    g = sub.add_parser('grids')
    g.add_argument('dir'), g.add_argument('video'), g.add_argument('--kind', required=True), g.add_argument('--tag', default='v3')
    y = sub.add_parser('apply')
    y.add_argument('dir'), y.add_argument('decisions'), y.add_argument('--kind', required=True), y.add_argument('--tag', default='v3')
    u = sub.add_parser('ignore')
    u.add_argument('dir'), u.add_argument('labels'), u.add_argument('ignore'), u.add_argument('--tag', default='v3')
    f = sub.add_parser('finish')
    f.add_argument('dir'), f.add_argument('labels'), f.add_argument('negatives'), f.add_argument('local'), f.add_argument('ignore')
    f.add_argument('--key', required=True), f.add_argument('--tag', default='v3'), f.add_argument('--fps', type=float)
    a = ap.parse_args(argv)
    if a.cmd == 'windows':
        avoid = []
        for path in a.avoid:
            avoid += [int(v) for v in json.loads(Path(path).read_text(encoding='utf-8'))['frames']]
        lo, hi = (int(v) for v in a.range.split(':')) if a.range else (None, None)
        windows, fps, n = choose_windows(a.video, a.count, a.seconds, lo, hi, a.seed, avoid)
        Path(a.dir).mkdir(parents=True, exist_ok=True)
        (Path(a.dir)/'windows.json').write_text(json.dumps(windows), encoding='utf-8')
        print(len(windows), 'windows;', sum(b-a0+1 for a0, b in windows), 'frames of', n, f'({fps:.2f} fps)')
    elif a.cmd == 'peaks':
        print(run_peaks(a.model, a.video, a.dir, a.tag), 'frames with peaks')
    elif a.cmd == 'propose':
        out, stats = propose(a.dir, a.tag, a.every)
        (Path(a.dir)/f'props_{a.tag}.json').write_text(json.dumps(out), encoding='utf-8')
        print(stats, {k: len(v) for k, v in out.items()})
    elif a.cmd == 'grids':
        props = json.loads((Path(a.dir)/f'props_{a.tag}.json').read_text(encoding='utf-8'))
        print(render(props[a.kind], a.video, Path(a.dir)/'light', Path(a.dir)/f'grids_{a.tag}_{a.kind}', a.kind), 'grids')
    elif a.cmd == 'apply':
        print(apply(a.dir, a.tag, a.kind, json.loads(Path(a.decisions).read_text(encoding='utf-8'))))
    elif a.cmd == 'ignore':
        labels = json.loads(Path(a.labels).read_text(encoding='utf-8'))
        peaks = json.loads((Path(a.dir)/f'peaks_{a.tag}.json').read_text(encoding='utf-8'))['frames']
        old = json.loads(Path(a.ignore).read_text(encoding='utf-8')) if Path(a.ignore).exists() else None
        ignore, added = unreviewed_peaks(labels, peaks, ignore=old, key=labels['video'])
        Path(a.ignore).write_text(json.dumps(ignore, indent=0, sort_keys=True), encoding='utf-8')
        print(added, 'unreviewed confident peaks to leave out of the loss')
    elif a.cmd == 'finish':
        print(finish(a.dir, a.tag, a.key, a.labels, a.negatives, a.local, a.ignore, a.fps))


if __name__ == '__main__':
    main()
