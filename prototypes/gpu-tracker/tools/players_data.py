"""Training data for an amateur player detector (the pipeline's YOLO person/ball detector fine-tuned on the user's own
footage), built from light runs (tools/ballnet_motion.py: the current detector's boxes and the camera motion) of
sampled windows (tools/ballnet_mine.py windows).

    python tools/players_data.py build OUT --source NAME=MINE_DIR,VIDEO [--source ...] [--every 10] [--val-every 10]
    python tools/players_data.py sheet OUT SHEET_DIR [--sample 300]          gap fills on numbered sheets, for review
    python tools/players_data.py yaml OUT

How a frame is labelled (classes as the pipeline's detector: 0 ball, 1 goalkeeper, 2 player, 3 referee):
  - people are followed through each window: boxes carried by the stored camera motion and matched by overlap (a
    lost person is waited for GAP frames); a chain of CHAIN_MIN sightings whose median score is CHAIN_SCORE or more is
    a person the detector clearly sees;
  - a box is a label when it scores CONFIDENT or more, or belongs to such a chain (however weak the box: the detector
    half-saw a person it sees clearly a moment before and after);
  - where such a chain has a gap of at most GAP frames (the detector lost the person and found them again), the box is
    interpolated across the gap and becomes a label ('gap fill'): the misses the fine-tuned detector should learn to
    catch. Gap fills are logged for review (sheet);
  - boxes on a burned-in overlay (a logo: ballnet_frames.static_overlay_mask) are no person;
  - the ball: the ball path of BallNet's stored peaks (soccer/ball_track) where it was seen, a box of the ball's size.
Every EVERY-th frame of a window is written (JPEG 95, YOLO txt labels); every VAL_EVERY-th window goes to the val split.

    python tools/players_data.py teacher OUT [--workers 6]

teacher: a second opinion from a general person detector (tools/players_teacher.py: YOLOX-Tiny COCO over tiles). The
football detector, trained on broadcast views, misses large close players of amateur cameras and boxes some of them only
from the waist up. A YOLOX person (score TEACHER_SCORE or more) with its feet on grass that no label covers is added as a
player; a label lying inside a much taller confident YOLOX box (a partial box) is replaced by it. Logged in teacher.json."""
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
from soccer.ball_path import _chain   # noqa: E402
from tools import ballnet_frames as bf   # noqa: E402
from tools.ballnet_track_eval import stored   # noqa: E402

CLASSES = {'ball': 0, 'goalkeeper': 1, 'player': 2, 'referee': 3}
CONFIDENT = .35
CHAIN_MIN = 8
CHAIN_SCORE = .5
GAP = 9
MATCH_IOU = .3


def _iou(a, b):
    iw, ih = min(a[2], b[2])-max(a[0], b[0]), min(a[3], b[3])-max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw*ih
    return inter/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-inter)


def _carry(box, A):
    """A box (x0, y0, x1, y1) carried by the 3x3 transform A (its centre and size; the camera zooms little per frame)."""
    cx, cy = (box[0]+box[2])/2, (box[1]+box[3])/2
    p = A @ np.array([cx, cy, 1.0])
    s = math.sqrt(abs(np.linalg.det(A[:2, :2]/A[2, 2]))) if A[2, 2] else 1.0
    w, h = (box[2]-box[0])*s, (box[3]-box[1])*s
    x, y = p[0]/p[2], p[1]/p[2]
    return (x-w/2, y-h/2, x+w/2, y+h/2)


def chains(frames, motions, W, H, overlay=None):
    """People followed through a window: [{'obs': [(i, box px, score, cls)]}] (i: index into frames)."""
    T, breaks, _ = _chain(motions)
    Tinv = [np.linalg.inv(t) for t in T]
    active, done = [], []
    for i, f in enumerate(frames):
        if breaks[i]:
            done += active
            active = []
        dets = []
        for p in f.get('people', []):
            bx, by, bw, bh = p['box']
            box = (bx*W, by*H, (bx+bw)*W, (by+bh)*H)
            if overlay is not None:
                fx, fy = int(min(W-1, max(0, (box[0]+box[2])/2))), int(min(H-1, max(0, box[3]-1)))
                if overlay[fy, fx]:
                    continue
            dets.append((box, float(p.get('score', 0)), p.get('cls', 'player')))
        keep = []
        for c in active:
            if i-c['obs'][-1][0] > GAP+1:
                done.append(c)
            else:
                keep.append(c)
        active = keep
        preds = []
        for c in active:
            j, box, _, _ = c['obs'][-1]
            pred = _carry(box, T[i] @ Tinv[j])
            if len(c['obs']) >= 2:          # the person's own motion, in this frame's pixels
                k, prev, _, _ = c['obs'][-2]
                a = _carry(prev, T[i] @ Tinv[k])
                vx = ((pred[0]+pred[2])-(a[0]+a[2]))/2/max(1, j-k)
                vy = ((pred[1]+pred[3])-(a[1]+a[3]))/2/max(1, j-k)
                d = i-j
                pred = (pred[0]+vx*d, pred[1]+vy*d, pred[2]+vx*d, pred[3]+vy*d)
            preds.append(pred)
        pairs = sorted(((_iou(preds[ci], d[0]), ci, di) for ci in range(len(active)) for di, d in enumerate(dets)), reverse=True)
        used_c, used_d = set(), set()
        for v, ci, di in pairs:
            if v < MATCH_IOU:
                break
            if ci in used_c or di in used_d:
                continue
            used_c.add(ci)
            used_d.add(di)
            active[ci]['obs'].append((i,)+dets[di])
        for di, d in enumerate(dets):
            if di not in used_d:
                active.append({'obs': [(i,)+d]})
    return done+active, T, Tinv


def frame_labels(frames, motions, W, H, overlay=None):
    """{index: [(cls id, box px, kind)]} for every frame of the window; kind: 'det' | 'weak' | 'gap'."""
    cs, T, Tinv = chains(frames, motions, W, H, overlay)
    out = {i: [] for i in range(len(frames))}
    gaps = []
    for c in cs:
        obs = c['obs']
        good = len(obs) >= CHAIN_MIN and float(np.median([o[2] for o in obs])) >= CHAIN_SCORE
        clsname = max(set(o[3] for o in obs), key=[o[3] for o in obs].count)
        for i, box, score, cls in obs:
            if score >= CONFIDENT:
                out[i].append((CLASSES.get(cls, 2), box, 'det'))
            elif good:
                out[i].append((CLASSES.get(clsname, 2), box, 'weak'))
        if not good:
            continue
        for (ia, ba, _, _), (ib, bb, _, _) in zip(obs, obs[1:]):
            if not 1 < ib-ia <= GAP+1:
                continue
            for m in range(ia+1, ib):
                u = (m-ia)/(ib-ia)
                pa = _carry(ba, T[m] @ Tinv[ia])
                pb = _carry(bb, T[m] @ Tinv[ib])
                box = tuple((1-u)*x+u*y for x, y in zip(pa, pb))
                gaps.append((m, box, CLASSES.get(clsname, 2)))
    for m, box, cid in gaps:
        if any(_iou(box, b) >= MATCH_IOU for _, b, _ in out[m]):
            continue                      # the person is there after all (in another chain)
        out[m].append((cid, box, 'gap'))
    return out


def ball_labels(frames, motions, W, H, peaks):
    """{index: box px} where the ball path (BallNet's peaks decoded by soccer/ball_track) saw the ball."""
    fr = [{'frame': f['frame'], 'time': f['time'], 'people': f.get('people', []), 'ball': {}} for f in frames]
    pk = [[tuple(p) for p in peaks.get(str(f['frame']), [])] for f in frames]
    ball_track.finalize(fr, pk, motions, W, H)
    out = {}
    for i, f in enumerate(fr):
        b = f['ball']
        if b.get('state') == 'TRACKED' and b.get('box'):
            x, y, w, h = b['box']
            out[i] = (x*W, y*H, (x+w)*W, (y+h)*H)
    return out


def build(out, sources, every=10, val_every=10):
    out = Path(out)
    stats = {}
    log = []
    for name, (mine, video) in sources.items():
        mine = Path(mine)
        windows = json.loads((mine/'windows.json').read_text(encoding='utf-8'))
        peaks_file = next((p for p in (mine/'peaks_v3.json', mine/'peaks_v5a.json') if p.exists()), None)
        peaks = json.loads(peaks_file.read_text(encoding='utf-8'))['frames'] if peaks_file else {}
        overlay = bf.static_overlay_mask(video)
        st = {'images': 0, 'det': 0, 'weak': 0, 'gap': 0, 'ball': 0}
        for w, (a, b) in enumerate(windows):
            split = 'val' if w % val_every == val_every-1 else 'train'
            frames, motions, W, H = stored(mine/'light', a, b)
            if len(frames) < 30:
                continue
            labels = frame_labels(frames, motions, W, H, overlay)
            balls = ball_labels(frames, motions, W, H, peaks) if peaks else {}
            want = [i for i in range(0, len(frames), every)]
            imgs = bf.read_frames(video, [frames[i]['frame'] for i in want])
            for i in want:
                f = frames[i]['frame']
                if f not in imgs:
                    continue
                stem = f'{name}_{f}'
                (out/'images'/split).mkdir(parents=True, exist_ok=True)
                (out/'labels'/split).mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(out/'images'/split/f'{stem}.jpg'), imgs[f], [cv2.IMWRITE_JPEG_QUALITY, 95])
                lines = []
                for cid, box, kind in labels[i]:
                    x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(W, box[2]), min(H, box[3])
                    if x1-x0 < 2 or y1-y0 < 4:
                        continue
                    lines.append(f'{cid} {(x0+x1)/2/W:.6f} {(y0+y1)/2/H:.6f} {(x1-x0)/W:.6f} {(y1-y0)/H:.6f}')
                    st[kind] += 1
                    if kind == 'gap':
                        log.append({'image': f'{split}/{stem}.jpg', 'video': str(video), 'frame': f, 'box': [round(v, 1) for v in (x0, y0, x1, y1)]})
                if i in balls:
                    x0, y0, x1, y1 = balls[i]
                    lines.append(f'0 {(x0+x1)/2/W:.6f} {(y0+y1)/2/H:.6f} {max(2, x1-x0)/W:.6f} {max(2, y1-y0)/H:.6f}')
                    st['ball'] += 1
                (out/'labels'/split/f'{stem}.txt').write_text('\n'.join(lines)+('\n' if lines else ''), encoding='utf-8')
                st['images'] += 1
        stats[name] = st
        print(name, st, flush=True)
    (out/'gapfills.json').write_text(json.dumps(log), encoding='utf-8')
    (out/'stats.json').write_text(json.dumps(stats, indent=1), encoding='utf-8')
    return stats


def sheet(out, sheet_dir, sample=300, seed=3):
    """Gap fills on numbered sheets (two crops per tile: the frame around the box, the box magnified)."""
    out, sheet_dir = Path(out), Path(sheet_dir)
    sheet_dir.mkdir(parents=True, exist_ok=True)
    log = json.loads((out/'gapfills.json').read_text(encoding='utf-8'))
    rng = random.Random(seed)
    pick = sorted(rng.sample(range(len(log)), min(sample, len(log))))
    (sheet_dir/'picked.json').write_text(json.dumps([log[k] for k in pick]), encoding='utf-8')
    tiles = []
    for k in pick:
        e = log[k]
        img = cv2.imread(str(out/'images'/e['image']))
        x0, y0, x1, y1 = e['box']
        cx, cy, h = (x0+x1)/2, (y0+y1)/2, max(20.0, y1-y0)
        half = 1.6*h
        S = np.array([[96/half, 0, 96-96/half*cx], [0, 96/half, 96-96/half*cy]])
        wide = cv2.warpAffine(img, S, (192, 192), flags=cv2.INTER_CUBIC)
        p0 = (int(96+96/half*(x0-cx)), int(96+96/half*(y0-cy)))
        p1 = (int(96+96/half*(x1-cx)), int(96+96/half*(y1-cy)))
        cv2.rectangle(wide, p0, p1, (0, 255, 255), 1)
        tiles.append(np.pad(wide, ((2, 2), (2, 2), (0, 0)), constant_values=90))
    per, cols = 40, 8
    index = {}
    for g in range(0, len(tiles), per):
        part = tiles[g:g+per]
        for n, t in enumerate(part):
            cv2.rectangle(t, (0, 0), (20, 13), (0, 0, 0), -1)
            cv2.putText(t, str(n), (1, 11), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
        while len(part) % cols:
            part.append(np.zeros_like(tiles[0]))
        name = f'grid_{g//per:03d}'
        cv2.imwrite(str(sheet_dir/f'{name}.png'), np.vstack([np.hstack(part[i:i+cols]) for i in range(0, len(part), cols)]))
        index[name] = list(range(g, min(g+per, len(tiles))))
    (sheet_dir/'index.json').write_text(json.dumps(index), encoding='utf-8')
    return len(index)


TEACHER_SCORE = .5
TEACHER_FULL = .7


def _grass_under(img, box):
    """Share of grass-green pixels in a strip just under and around the box's feet."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = box
    h = y1-y0
    a, b = int(max(0, y1-.08*h)), int(min(H, y1+.12*h+2))
    c, d = int(max(0, x0-.3*(x1-x0))), int(min(W, x1+.3*(x1-x0)))
    if b <= a or d <= c:
        return 0.0
    hsv = cv2.cvtColor(img[a:b, c:d], cv2.COLOR_BGR2HSV)
    return float(np.mean((hsv[..., 0] >= 30) & (hsv[..., 0] <= 90) & (hsv[..., 1] >= 40) & (hsv[..., 2] >= 40)))


def _teach_one(job):
    from tools import players_teacher as pt
    img_path, lab_path = job
    img = cv2.imread(img_path)
    H, W = img.shape[:2]
    lines = Path(lab_path).read_text(encoding='utf-8').splitlines()
    labels = []
    for ln in lines:
        c, cx, cy, w, h = ln.split()
        cx, cy, w, h = float(cx)*W, float(cy)*H, float(w)*W, float(h)*H
        labels.append([int(c), cx-w/2, cy-h/2, cx+w/2, cy+h/2])
    added, replaced = 0, 0
    for x0, y0, x1, y1, sc in pt.yolox_people(img):
        if sc < TEACHER_SCORE:
            continue
        yb = (x0, y0, x1, y1)
        inside = [k for k, l in enumerate(labels) if l[0] != 0 and _iou(yb, l[1:]) >= MATCH_IOU]
        partial = [k for k, l in enumerate(labels) if l[0] != 0 and k not in inside and
                   max(0, min(x1, l[3])-max(x0, l[1]))*max(0, min(y1, l[4])-max(y0, l[2])) >= .7*(l[3]-l[1])*(l[4]-l[2]) and (y1-y0) > 1.3*(l[4]-l[2])]
        if inside:
            continue
        if partial and sc >= TEACHER_FULL:
            k = partial[0]
            labels[k] = [labels[k][0], x0, y0, x1, y1]
            replaced += 1
            continue
        if partial:
            continue
        if _grass_under(img, yb) < .3:
            continue                     # not standing on the field (the stands, a track, a bench)
        labels.append([2, x0, y0, x1, y1])
        added += 1
    out = []
    for c, x0, y0, x1, y1 in labels:
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
        if x1-x0 < 2 or y1-y0 < 2:
            continue
        out.append(f'{c} {(x0+x1)/2/W:.6f} {(y0+y1)/2/H:.6f} {(x1-x0)/W:.6f} {(y1-y0)/H:.6f}')
    Path(lab_path).write_text(''.join(line+chr(10) for line in out), encoding='utf-8')
    return Path(img_path).name, added, replaced


def teacher(out, workers=6):
    from multiprocessing import Pool
    out = Path(out)
    jobs = []
    for split in ('train', 'val'):
        for img in sorted((out/'images'/split).glob('*.jpg')):
            jobs.append((str(img), str(out/'labels'/split/(img.stem+'.txt'))))
    done = json.loads((out/'teacher.json').read_text(encoding='utf-8')) if (out/'teacher.json').exists() else {}
    jobs = [j for j in jobs if Path(j[0]).name not in done]
    with Pool(workers) as pool:
        for k, (name, added, replaced) in enumerate(pool.imap_unordered(_teach_one, jobs, chunksize=8)):
            done[name] = [added, replaced]
            if (k+1) % 500 == 0:
                print(f'  {k+1}/{len(jobs)}', flush=True)
                (out/'teacher.json').write_text(json.dumps(done), encoding='utf-8')
    (out/'teacher.json').write_text(json.dumps(done), encoding='utf-8')
    return sum(v[0] for v in done.values()), sum(v[1] for v in done.values()), len(done)


def write_yaml(out):
    out = Path(out)
    text = f"path: {out.as_posix()}\ntrain: images/train\nval: images/val\nnames:\n  0: ball\n  1: goalkeeper\n  2: player\n  3: referee\n"
    (out/'data.yaml').write_text(text, encoding='utf-8')
    return out/'data.yaml'


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build')
    b.add_argument('out'), b.add_argument('--source', action='append', required=True)
    b.add_argument('--every', type=int, default=10), b.add_argument('--val-every', type=int, default=10)
    s = sub.add_parser('sheet')
    s.add_argument('out'), s.add_argument('sheets'), s.add_argument('--sample', type=int, default=300)
    t = sub.add_parser('teacher')
    t.add_argument('out'), t.add_argument('--workers', type=int, default=6)
    y = sub.add_parser('yaml')
    y.add_argument('out')
    a = ap.parse_args(argv)
    if a.cmd == 'build':
        sources = {}
        for spec in a.source:
            name, rest = spec.split('=', 1)
            mine, video = rest.split(',', 1)
            sources[name] = (mine, video)
        build(a.out, sources, a.every, a.val_every)
        print(write_yaml(a.out))
    elif a.cmd == 'teacher':
        print('added, replaced, images:', teacher(a.out, a.workers))
    elif a.cmd == 'sheet':
        print(sheet(a.out, a.sheets, a.sample), 'sheets')
    else:
        print(write_yaml(a.out))


if __name__ == '__main__':
    main()
