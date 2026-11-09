"""Score ball positions against hand labels (tools/annotations/ball/<video>.json).

    python tools/ballnet_eval.py LABELS.json --run RUN_OR_MATCH_DIR            the stored result of a run (old pipeline)
    python tools/ballnet_eval.py LABELS.json --pred PREDICTIONS.json           a ball model's per-frame peaks

Two questions, per labelled frame (state 'unsure' is skipped):
  detection   is the ball among the candidates at all (recall at any score, and of the top-1 / top-3 by score), how many
              candidates a frame has, and how many of them sit on something else;
  shown ball  the one position the product shows (the final path of a run: TRACKED = seen, MISSING = predicted; a
              model's top peak above a threshold): per frame TP (visible, within the tolerance), FP1 (visible, shown
              elsewhere), FN (visible, nothing shown), FP2 (hidden, something shown), TN (hidden, nothing shown) - the
              TrackNetV3 classes - and the error in pixels of what was shown.
Tolerances 4, 8 and 15 px (the ball is 4-12 px across at 1080p)."""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402

TOLS = (4.0, 8.0, 15.0)


def run_frames(run, frames):
    """{frame: {'cands': [(x, y, score)], 'shown': (x, y, kind) or None}} from a run's stored result(s)."""
    want = set(frames)
    path = Path(run)
    segs = bf.match_segments(path) if (path/'segments').exists() else [path]
    out = {}
    for seg in segs:
        lo, hi = 0, 10**12
        parts = seg.name.split('-')
        if len(parts) == 3 and parts[1].startswith('f'):
            lo, hi = int(parts[1][1:]), int(parts[2])
            if not any(lo <= f < hi for f in want):
                continue
        r = bf.load_result(seg)
        W, H = r['video']['width'], r['video']['height']
        for f in r['frames']:
            i = f['frame']
            if i not in want or not lo <= i < hi or i in out:
                continue
            cands = [((c['box'][0]+c['box'][2]/2)*W, (c['box'][1]+c['box'][3]/2)*H, float(c.get('det', 0))) for c in f.get('ballCandidates') or []]
            b = f.get('ball') or {}
            shown = None
            if b.get('state') in ('TRACKED', 'MISSING') and b.get('center'):
                shown = (b['center'][0]*W, b['center'][1]*H, 'seen' if b.get('observed') else 'predicted')
            out[i] = {'cands': cands, 'shown': shown}
    return out


def pred_frames(path, frames, threshold):
    """{frame: {'cands': [(x, y, score)], 'shown': (x, y, 'seen') or None}} from a model's predictions file
    ({"frames": {index: [[x, y, score], ...]}}, peaks sorted by score)."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    out = {}
    for f in frames:
        peaks = [tuple(p[:3]) for p in data['frames'].get(str(f), [])]
        shown = (peaks[0][0], peaks[0][1], 'seen') if peaks and peaks[0][2] >= threshold else None
        out[f] = {'cands': peaks, 'shown': shown}
    return out


def score(labels, got, tols=TOLS):
    rows = {t: Counter() for t in tols}
    det = {t: Counter() for t in tols}
    errors, ncands, kinds = [], [], Counter()
    for key, lab in labels['frames'].items():
        f = int(key)
        st = lab['state']
        if st not in ('visible', 'hidden') or f not in got:
            continue
        g = got[f]
        cands = sorted(g['cands'], key=lambda c: -c[2])
        ncands.append(len(cands))
        shown = g['shown']
        if shown:
            kinds[(st, shown[2])] += 1
        if st == 'visible':
            dists = [math.hypot(c[0]-lab['x'], c[1]-lab['y']) for c in cands]
            e = math.hypot(shown[0]-lab['x'], shown[1]-lab['y']) if shown else None
            if e is not None:
                errors.append(e)
            for t in tols:
                det[t]['visible'] += 1
                det[t]['any'] += any(d <= t for d in dists)
                det[t]['top1'] += bool(dists[:1]) and dists[0] <= t
                det[t]['top3'] += any(d <= t for d in dists[:3])
                det[t]['others'] += sum(d > max(t, 15) for d in dists)
                rows[t]['TP' if e is not None and e <= t else 'FP1' if e is not None else 'FN'] += 1
        else:
            for t in tols:
                rows[t]['FP2' if shown else 'TN'] += 1
    return rows, det, errors, ncands, kinds


def report(name, labels, got):
    rows, det, errors, ncands, kinds = score(labels, got)
    n_vis = det[TOLS[0]]['visible']
    n_hid = rows[TOLS[0]]['FP2']+rows[TOLS[0]]['TN']
    print(f'== {name}: {n_vis} visible, {n_hid} hidden frames scored; candidates per frame median '
          f'{sorted(ncands)[len(ncands)//2] if ncands else 0}, max {max(ncands) if ncands else 0}')
    for t in TOLS:
        d = det[t]
        print(f'  detection @{t:g}px: ball among candidates {d["any"]}/{n_vis} ({d["any"]/max(1, n_vis):.0%}), top-3 '
              f'{d["top3"]/max(1, n_vis):.0%}, top-1 {d["top1"]/max(1, n_vis):.0%}; candidates elsewhere per visible frame '
              f'{d["others"]/max(1, n_vis):.1f}')
    for t in TOLS:
        r = rows[t]
        acc = (r['TP']+r['TN'])/max(1, sum(r.values()))
        prec = r['TP']/max(1, r['TP']+r['FP1']+r['FP2'])
        rec = r['TP']/max(1, r['TP']+r['FP1']+r['FN'])
        print(f'  shown ball @{t:g}px: TP {r["TP"]} FP1 {r["FP1"]} FN {r["FN"]} | hidden: FP2 {r["FP2"]} TN {r["TN"]} | '
              f'accuracy {acc:.0%} precision {prec:.0%} recall {rec:.0%}')
    if errors:
        es = sorted(errors)
        q = lambda p: es[min(len(es)-1, int(p*len(es)))]
        print(f'  shown-ball error px (visible frames where shown): median {q(.5):.1f} p75 {q(.75):.1f} p90 {q(.9):.1f} max {es[-1]:.0f}; '
              f'over 30 px: {sum(e > 30 for e in es)}, over 100 px: {sum(e > 100 for e in es)}')
    print('  what was shown (label state, kind):', dict(kinds))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('labels')
    ap.add_argument('--run')
    ap.add_argument('--pred')
    ap.add_argument('--threshold', type=float, default=.5)
    args = ap.parse_args(argv)
    labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
    frames = [int(f) for f, v in labels['frames'].items() if v['state'] != 'unsure']
    if args.run:
        report(f'run {Path(args.run).name}', labels, run_frames(args.run, frames))
    if args.pred:
        report(f'model {Path(args.pred).name} (shown above {args.threshold})', labels, pred_frames(args.pred, frames, args.threshold))


if __name__ == '__main__':
    main()
