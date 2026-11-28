"""Score player detection and tracking against by-eye truth (tools/players_eye.py).

    python tools/players_eval.py detect WEIGHTS.pt TRUTH.json [TRUTH.json ...]     the detector alone on the marked frames
    python tools/players_eval.py track  TRUTH.json RUN_DIR [RUN_DIR ...]            pipeline runs (tools/run_segment.py) that
                                                                                    cover the truth's pairs

A box finds a marked person when the mark (the point between the feet) lies under the box: horizontally inside it (with
15% of its width to spare) and vertically within the box's lowest 35% or up to 25% of its height below it; one box per
mark, nearest first. detect: per threshold (.10, .30 = the tracker's first-stage score, .40 = what starts a track) the
share of marks found, and the boxes scoring .40 or more that find no mark although their feet are on the marked area
(between the marks' extremes, widened by a tenth of the frame): a spectator, a double box, or a person the marker
missed. track: per truth link (the same person in both frames of a pair) whether the pipeline shows that person with
the same identity in both frames (kept), with two different identities (switched), or without an identity in one of
them (unidentified), and whether the person was in the run's output at all (missed); also the same local track."""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402

PERSON_CLASSES = (1, 2, 3)


def covers(box, x, y):
    """How well box (x0, y0, x1, y1) sits over the feet point (x, y): a distance in box heights, or None."""
    x0, y0, x1, y1 = box
    w, h = x1-x0, y1-y0
    if not (x0-.15*w <= x <= x1+.15*w and y1-.35*h <= y <= y1+.25*h):
        return None
    return math.hypot(x-(x0+x1)/2, y-y1)/max(1.0, h)


def match(marks, boxes):
    """Greedy one-to-one: {mark index: box index}."""
    pairs = []
    for mi, m in enumerate(marks):
        for bi, b in enumerate(boxes):
            d = covers(b, m['x'], m['y'])
            if d is not None:
                pairs.append((d, mi, bi))
    pairs.sort()
    out, used = {}, set()
    for d, mi, bi in pairs:
        if mi in out or bi in used:
            continue
        out[mi] = bi
        used.add(bi)
    return out


def detect(weights, truths, imgsz=1280):
    from ultralytics import YOLO
    model = YOLO(str(weights))
    tot = {'marks': 0, 'found10': 0, 'found30': 0, 'found40': 0, 'extra40': 0, 'frames': 0}
    per = {}
    for path in truths:
        t = json.loads(Path(path).read_text(encoding='utf-8'))
        frames = [int(f) for f, v in t['frames'].items() if v.get('done') and v['marks']]
        imgs = bf.read_frames(t['videoPath'], frames)
        W, H = t['width'], t['height']
        c = {k: 0 for k in tot}
        for f in frames:
            res = model.predict(imgs[f], imgsz=imgsz, conf=.10, iou=.45, classes=list(PERSON_CLASSES), verbose=False)[0]
            rows = res.boxes.data.cpu().numpy() if res.boxes is not None else []
            boxes = [tuple(float(v) for v in r[:4]) for r in rows]
            scores = [float(r[4]) for r in rows]
            marks = t['frames'][str(f)]['marks']
            c['marks'] += len(marks)
            c['frames'] += 1
            for thr, key in ((.10, 'found10'), (.30, 'found30'), (.40, 'found40')):
                keep = [i for i, s in enumerate(scores) if s >= thr]
                m = match(marks, [boxes[i] for i in keep])
                c[key] += len(m)
                if thr == .40:
                    used = {keep[bi] for bi in m.values()}
                    xs, ys = [mk['x'] for mk in marks], [mk['y'] for mk in marks]
                    xa, xb, ya, yb = min(xs)-.1*W, max(xs)+.1*W, min(ys)-.1*H, max(ys)+.1*H
                    for i in keep:
                        if i in used:
                            continue
                        fx, fy = (boxes[i][0]+boxes[i][2])/2, boxes[i][3]
                        if xa <= fx <= xb and ya <= fy <= yb:
                            c['extra40'] += 1
        per[Path(path).stem] = c
        for k in tot:
            tot[k] += c[k]
    return per, tot


def people_of(run_dirs, frames):
    """{frame: [person dicts with 'px' box]} from the runs' results."""
    out = {}
    for d in run_dirs:
        r = bf.load_result(d)
        W, H = r['video']['width'], r['video']['height']
        for f in r['frames']:
            if f['frame'] in frames and f['frame'] not in out:
                ppl = []
                for p in f.get('people', []):
                    if p.get('state') == 'rejected':
                        continue
                    bx, by, bw, bh = p['box']
                    ppl.append(dict(p, px=(bx*W, by*H, (bx+bw)*W, (by+bh)*H)))
                out[f['frame']] = ppl
    return out


def track(truth, run_dirs):
    t = json.loads(Path(truth).read_text(encoding='utf-8'))
    frames = {f for p in t['pairs'] for f in p}
    people = people_of(run_dirs, frames)
    c = {'links': 0, 'kept': 0, 'switched': 0, 'unidentified': 0, 'missed': 0, 'sameTrack': 0, 'marks': 0, 'marksFound': 0,
         'marksIdentified': 0, 'marksTeam': 0}
    for f in frames:
        if f not in people:
            continue
        marks = t['frames'][str(f)]['marks']
        m = match(marks, [p['px'] for p in people[f]])
        c['marks'] += len(marks)
        c['marksFound'] += len(m)
        c['marksIdentified'] += sum(1 for bi in m.values() if people[f][bi].get('state') == 'confirmed' and people[f][bi].get('id'))
        c['marksTeam'] += sum(1 for bi in m.values() if people[f][bi].get('team'))
    for p, (fa, fb) in enumerate(t['pairs']):
        if fa not in people or fb not in people:
            continue
        ma = match(t['frames'][str(fa)]['marks'], [q['px'] for q in people[fa]])
        mb = match(t['frames'][str(fb)]['marks'], [q['px'] for q in people[fb]])
        for n, mm in t['links'][str(p)].items():
            if mm == '-':
                continue
            c['links'] += 1
            n, mm = int(n), int(mm)
            if n not in ma or mm not in mb:
                c['missed'] += 1
                continue
            qa, qb = people[fa][ma[n]], people[fb][mb[mm]]
            ida = qa.get('id') if qa.get('state') == 'confirmed' else None
            idb = qb.get('id') if qb.get('state') == 'confirmed' else None
            if ida and idb:
                c['kept' if ida == idb else 'switched'] += 1
            else:
                c['unidentified'] += 1
            c['sameTrack'] += qa.get('track') is not None and qa.get('track') == qb.get('track')
    return c


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('detect')
    d.add_argument('weights'), d.add_argument('truths', nargs='+'), d.add_argument('--imgsz', type=int, default=1280)
    k = sub.add_parser('track')
    k.add_argument('truth'), k.add_argument('runs', nargs='+')
    a = ap.parse_args(argv)
    if a.cmd == 'detect':
        per, tot = detect(a.weights, a.truths, a.imgsz)
        for name, c in list(per.items())+[('ALL', tot)]:
            n = max(1, c['marks'])
            print(f"{name:10} frames {c['frames']:2d} marks {c['marks']:4d}: found at .10 {c['found10']/n:5.1%}, at .30 {c['found30']/n:5.1%}, "
                  f"at .40 {c['found40']/n:5.1%}; boxes >= .40 on the field finding no mark: {c['extra40']}")
    else:
        c = track(a.truth, a.runs)
        n, m = max(1, c['links']), max(1, c['marks'])
        print(f"{Path(a.truth).stem:10} marks {c['marks']}: in the run {c['marksFound']/m:.0%}, with a team {c['marksTeam']/m:.0%}, identified "
              f"{c['marksIdentified']/m:.0%} | links {c['links']}: same identity {c['kept']/n:.0%}, switched {c['switched']/n:.0%}, unidentified "
              f"{c['unidentified']/n:.0%}, missed {c['missed']/n:.0%}; same local track {c['sameTrack']/n:.0%}")
        print(json.dumps(c))


if __name__ == '__main__':
    main()
