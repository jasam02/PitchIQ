"""Training data for the ball model: proposals, verification grids, accepted labels, frame extraction.

    python tools/ballnet_data.py propose RUN_OR_MATCH OUT.json --range F0:F1 --every N [--source observed|model PRED.json]
    python tools/ballnet_data.py grid    OUT.json VIDEO GRID_DIR [--per 60]
    python tools/ballnet_data.py accept  OUT.json GRID_DIR REJECTED.json LABELS.json --key KEY --fps FPS
    python tools/ballnet_data.py extract LABELS.json VIDEO RUN_OR_MATCH DATA_DIR [--offsets -4,-2,0,2,4]

propose: frames inside [F0, F1) (keep the test windows out: the Veo match trains on its first half only) where the
old run's final path OBSERVED the ball (with --moving: only while ROLLING or FAST; on the Veo match 55% of the observed
frames are STATIONARY, mostly the old path parked on a white speck of the turf) or a model predicted one, every Nth.
grid: the proposals as numbered tiles (48 px crops at 2x, the proposal at the centre between red edge ticks), 60 to an
image, for Claude to say which are NOT the ball (one decision per tile).
accept: REJECTED.json {"grid_000": [tile, ...], ...} or {"grid_000": {"no": [...], "skip": [...]}} (every other tile of
a reviewed grid is the ball at the centre; skipped tiles are undecided: neither a label nor a negative)
-> labels (state visible, src 'verified-<source>') merged into LABELS.json (split 'train').
extract: every labelled frame's neighbours (offsets) as JPEG (quality 95) under DATA_DIR/<key>/frames/, and per labelled
frame the camera transforms that carry each neighbour into it (from the run's stored registration), DATA_DIR/<key>/
samples.json: [{frame, x, y, d, state, files: {offset: path}, T: {offset: 3x3}}] plus, where known, notball [[x, y]]
(places verified not to be a ball), balls [[x, y, d]] (a ball known at that place only) and ignore [[x, y]] (left out of
the loss: another real ball, an unreviewed confident peak)."""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402
from tools import ballnet_label as bl    # noqa: E402


def propose(run, lo, hi, every, source='observed', pred=None, moving=False):
    out = []
    if source == 'observed':
        for seg in bl._segments(run):
            s0, s1 = 0, 10**12
            parts = seg.name.split('-')
            if len(parts) == 3 and parts[1].startswith('f'):
                s0, s1 = int(parts[1][1:]), int(parts[2])
                if s1 <= lo or s0 >= hi:
                    continue
            r = bf.load_result(seg)
            W, H = r['video']['width'], r['video']['height']
            for f in r['frames']:
                b = f.get('ball') or {}
                i = f['frame']
                still_ok = moving != 'still' or b.get('motion') == 'STATIONARY'
                moving_ok = moving is not True or b.get('motion') in ('ROLLING', 'FAST')
                if s0 <= i < s1 and lo <= i < hi and b.get('observed') and b.get('center') and still_ok and moving_ok:
                    out.append({'frame': i, 'x': round(b['center'][0]*W, 1), 'y': round(b['center'][1]*H, 1),
                                'd': round(max(b['box'][2]*W, b['box'][3]*H), 1), 'src': 'observed'})
    else:
        data = json.loads(Path(pred).read_text(encoding='utf-8'))
        for k, peaks in data['frames'].items():
            i = int(k)
            if lo <= i < hi and peaks:
                x, y, s = peaks[0][:3]
                out.append({'frame': i, 'x': round(x, 1), 'y': round(y, 1), 'd': 8.0, 'src': 'model', 'score': round(s, 3)})
    out.sort(key=lambda p: p['frame'])
    return out[::max(1, every)]


def _crop(img, x, y, half, zoom, T=None):
    """A (2 half)^2 crop around (x, y) of frame pixels, from `img` carried into that frame by T (None: img is the frame)."""
    S = np.array([[1, 0, half-x], [0, 1, half-y], [0, 0, 1]], np.float64)
    M = S if T is None else S @ np.asarray(T, np.float64)
    crop = cv2.warpPerspective(img, M, (2*half, 2*half), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    return cv2.resize(crop, (2*half*zoom, 2*half*zoom), interpolation=cv2.INTER_NEAREST)


def grid(props, video, out_dir, per=60, cols=10, half=24, zoom=2, run=None, around=(-8, 8)):
    """Numbered tiles. With `run` (its stored camera motion), each tile is three crops side by side: the proposal's
    place `around` frames before, in the frame, and after, carried into the frame by the camera motion, so a moving
    ball changes place against still grass while a mark on the grass does not."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    motion = bf.StoredMotion(bl._segments(run)) if run else None
    if motion is not None:
        cols = max(1, cols//3)
    index = {}
    for g0 in range(0, len(props), per):
        part = props[g0:g0+per]
        want = [p['frame'] for p in part]
        if motion is not None:
            want = [p['frame']+o for p in part for o in (around[0], 0, around[1])]
        imgs = bf.read_frames(video, want)
        tiles = []
        for n, p in enumerate(part):
            f = p['frame']
            if motion is None:
                crops = [_crop(imgs[f], p['x'], p['y'], half, zoom)]
            else:
                crops = []
                for o in (around[0], 0, around[1]):
                    T = motion.to_frame(f+o, f) if o else None
                    if (o and T is None) or f+o not in imgs:
                        crops.append(np.zeros((2*half*zoom, 2*half*zoom, 3), np.uint8))
                    else:
                        crops.append(_crop(imgs[f+o], p['x'], p['y'], half, zoom, T))
            c = half*zoom
            for k, cr in enumerate(crops):   # edge ticks at the proposal's place on every crop (red: the frame itself)
                col = (0, 0, 255) if k == len(crops)//2 else (0, 200, 255)
                for a, b in (((c, 0), (c, 7)), ((c, 2*c-7), (c, 2*c)), ((0, c), (7, c)), ((2*c-7, c), (2*c, c))):
                    cv2.line(cr, a, b, col, 1)
            sep = np.full((2*c, 2, 3), 255, np.uint8)
            crop = crops[0] if len(crops) == 1 else np.hstack([crops[0], sep, crops[1], sep, crops[2]])
            cv2.rectangle(crop, (0, 0), (17, 11), (0, 0, 0), -1)
            cv2.putText(crop, str(n), (1, 9), cv2.FONT_HERSHEY_SIMPLEX, .32, (0, 255, 255), 1)
            tiles.append(np.pad(crop, ((2, 2), (2, 2), (0, 0)), constant_values=90))
        while len(tiles) % cols:
            tiles.append(np.zeros_like(tiles[0]))
        name = f'grid_{g0//per:03d}'
        cv2.imwrite(str(out_dir/f'{name}.png'), np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]))
        index[name] = [p['frame'] for p in part]
    (out_dir/'index.json').write_text(json.dumps(index), encoding='utf-8')
    return index


def _decision(d):
    """A grid's decision: a list of tiles that are NOT the ball, or {'no': [...], 'skip': [...]} where skipped tiles
    (undecided) are neither labels nor negatives. Returns (no, skip)."""
    if d is None:
        return [], []
    if isinstance(d, dict):
        return list(d.get('no', [])), list(d.get('skip', []))
    return list(d), []


def negatives(props, grid_dir, rejected, path, key):
    """The rejected proposals as hard negatives (a place that is NOT the ball: the old path's white speck, a turf
    mark, a light on the stand) -> {'video', 'frames': {frame: [[x, y], ...]}} at `path`. Only the place is known: the
    ball may be visible elsewhere in that frame, so training uses them with a loss mask around the place."""
    index = json.loads((Path(grid_dir)/'index.json').read_text(encoding='utf-8'))
    by = {p['frame']: p for p in props}
    path = Path(path)
    out = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'video': key, 'frames': {}}
    for name, frames in index.items():
        for n in _decision(rejected.get(name))[0]:
            p = by[frames[n]]
            pts = out['frames'].setdefault(str(p['frame']), [])
            if [p['x'], p['y']] not in pts:
                pts.append([p['x'], p['y']])
    path.write_text(json.dumps(out, indent=0, sort_keys=True), encoding='utf-8')
    return sum(len(v) for v in out['frames'].values())


def accept(props, grid_dir, rejected, labels_path, key, fps, width=1920, height=1080):
    index = json.loads((Path(grid_dir)/'index.json').read_text(encoding='utf-8'))
    by = {p['frame']: p for p in props}
    path = Path(labels_path)
    labels = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'video': key, 'fps': fps, 'width': width, 'height': height, 'split': 'train', 'frames': {},
        'note': 'Training labels: proposals verified by eye by Claude on numbered grids (tools/ballnet_data.py).'}
    kept = dropped = 0
    for name, frames in index.items():
        if name not in rejected:
            continue   # a grid not yet reviewed
        no, skip = _decision(rejected[name])
        bad = set(no) | set(skip)
        for n, f in enumerate(frames):
            if n in bad:
                dropped += 1
                continue
            p = by[f]
            labels['frames'][str(f)] = {'state': 'visible', 'x': p['x'], 'y': p['y'], 'd': p['d'], 'src': f"verified-{p['src']}"}
            kept += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(labels, indent=0, sort_keys=True), encoding='utf-8')
    return kept, dropped, len(labels['frames'])


def extract(labels, video, run, data_dir, offsets=(-4, -2, 0, 2, 4), negs=None, ignore=None, local=None, step=None):
    """... `step`: source frames per unit of offset (default soccer.ballnet.frame_step of the video's frame rate: 2 at
    50/59.94 fps, as the runner reads them); the samples keep the nominal offsets as keys."""
    if step is None:
        from soccer import ballnet as bn
        cap = cv2.VideoCapture(str(video))
        step = bn.frame_step(cap.get(cv2.CAP_PROP_FPS))
        cap.release()
    step = int(step)
    key = labels['video']
    root = Path(data_dir)/key
    (root/'frames').mkdir(parents=True, exist_ok=True)
    motion = bf.StoredMotion(bl._segments(run))
    neg = {int(f): pts for f, pts in ((negs or {}).get('frames') or {}).items()}
    ign = {int(f): pts for f, pts in ((ignore or {}).get('frames') or {}).items()}   # other real balls: not the label, not a negative
    loc = {int(f): pts for f, pts in ((local or {}).get('frames') or {}).items()}    # a ball at a place [x, y, d]; nothing known about the rest
    frames = sorted(set(int(f) for f, v in labels['frames'].items() if v['state'] in ('visible', 'hidden')) | set(neg) | set(loc))
    need = sorted({f+o*step for f in frames for o in offsets})
    have = {int(p.stem) for p in (root/'frames').glob('*.jpg')}
    todo = [f for f in need if f not in have]
    for k in range(0, len(todo), 200):
        imgs = bf.read_frames(video, todo[k:k+200])
        for f, img in imgs.items():
            cv2.imwrite(str(root/'frames'/f'{f}.jpg'), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    samples = []
    for f in frames:
        v = labels['frames'].get(str(f)) or {'state': 'notball'}
        T = {}
        ok = True
        for o in offsets:
            if o == 0:
                continue
            M = motion.to_frame(f+o*step, f)
            if M is None:
                ok = False
                break
            T[str(o)] = np.round(M, 8).tolist()
        if not ok:
            continue
        s = {'frame': f, 'state': v['state'], 'files': {str(o): f'frames/{f+o*step}.jpg' for o in offsets}, 'T': T}
        if v['state'] == 'visible':
            s.update(x=v['x'], y=v['y'], d=v.get('d', 8))
        if f in neg:
            s['notball'] = neg[f]
        if f in ign:
            s['ignore'] = ign[f]
        if f in loc:
            s['balls'] = loc[f]
        samples.append(s)
    (root/'samples.json').write_text(json.dumps({'video': key, 'offsets': list(offsets), 'step': step, 'samples': samples}), encoding='utf-8')
    return len(samples), len(todo)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('propose')
    p.add_argument('run'), p.add_argument('out'), p.add_argument('--range', required=True), p.add_argument('--every', type=int, default=20)
    p.add_argument('--source', default='observed'), p.add_argument('--pred')
    p.add_argument('--moving', action='store_true', help='only sightings the old path saw ROLLING or FAST (a still one is often a white speck on the turf)')
    p.add_argument('--still', action='store_true', help='only sightings the old path saw STATIONARY (to find balls at rest: set pieces, kick-offs)')
    g = sub.add_parser('grid')
    g.add_argument('props'), g.add_argument('video'), g.add_argument('out'), g.add_argument('--per', type=int, default=60)
    g.add_argument('--run', help='a run or match folder: show each tile with its camera-aligned neighbours (motion)')
    g.add_argument('--around', default='-8,8')
    a = sub.add_parser('accept')
    a.add_argument('props'), a.add_argument('grids'), a.add_argument('rejected'), a.add_argument('labels')
    a.add_argument('--key', required=True), a.add_argument('--fps', type=float, required=True)
    e = sub.add_parser('extract')
    e.add_argument('labels'), e.add_argument('video'), e.add_argument('run'), e.add_argument('data')
    e.add_argument('--offsets', default='-4,-2,0,2,4')
    e.add_argument('--negatives', help='hard negatives JSON (the negatives command)')
    e.add_argument('--ignore', help='places of other real balls (not the match ball): left out of the loss')
    e.add_argument('--local', help='balls known only at their place ({frames: {f: [[x, y, d], ...]}}): supervised around the place only')
    n = sub.add_parser('negatives')
    n.add_argument('props'), n.add_argument('grids'), n.add_argument('rejected'), n.add_argument('out'), n.add_argument('--key', required=True)
    args = ap.parse_args(argv)
    if args.cmd == 'propose':
        lo, hi = (int(v) for v in args.range.split(':'))
        props = propose(args.run, lo, hi, args.every, args.source, args.pred, 'still' if args.still else args.moving)
        Path(args.out).write_text(json.dumps(props), encoding='utf-8')
        print(len(props), 'proposals')
    elif args.cmd == 'grid':
        idx = grid(json.loads(Path(args.props).read_text(encoding='utf-8')), args.video, args.out, args.per, run=args.run,
                   around=tuple(int(v) for v in args.around.split(',')))
        print(len(idx), 'grids')
    elif args.cmd == 'accept':
        print(accept(json.loads(Path(args.props).read_text(encoding='utf-8')), args.grids,
                     json.loads(Path(args.rejected).read_text(encoding='utf-8')), args.labels, args.key, args.fps))
    elif args.cmd == 'extract':
        labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
        negs = json.loads(Path(args.negatives).read_text(encoding='utf-8')) if args.negatives else None
        ign = json.loads(Path(args.ignore).read_text(encoding='utf-8')) if args.ignore else None
        loc = json.loads(Path(args.local).read_text(encoding='utf-8')) if args.local else None
        print(extract(labels, args.video, args.run, args.data, tuple(int(v) for v in args.offsets.split(',')), negs, ign, loc))
    elif args.cmd == 'negatives':
        print(negatives(json.loads(Path(args.props).read_text(encoding='utf-8')), args.grids,
                        json.loads(Path(args.rejected).read_text(encoding='utf-8')), args.out, args.key), 'negative places')


if __name__ == '__main__':
    main()
