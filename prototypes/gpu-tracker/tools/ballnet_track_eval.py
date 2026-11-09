"""The shown ball, old path vs BallNet + soccer/ball_track.py, on hand-labelled windows of a stored run.

    python tools/ballnet_track_eval.py MODEL.pt VIDEO RUN_OR_MATCH LABELS.json [--margin 90] [--save OUT.json]

For every stretch of labelled frames (gaps under 60 frames joined) it takes the run's stored frames from MARGIN frames
before to MARGIN after (people, times, camera motion from registration.json), runs BallNet on every one of them, decodes
the path, and scores the labelled frames: TP (visible, shown within 8 / 15 px), FP1 (visible, shown elsewhere), FN
(visible, nothing shown), FP2 (hidden, something shown), TN, the error of what was shown, and 'snaps': how often the
shown ball leaves the labelled ball by more than 50 px and comes back (the bouncing users see)."""
import argparse
import copy
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ball_track   # noqa: E402
from soccer.ballnet_runner import BallRunner   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402


def stretches(frames, join=60):
    frames = sorted(frames)
    out, cur = [], [frames[0]]
    for f in frames[1:]:
        if f-cur[-1] > join:
            out.append((cur[0], cur[-1]))
            cur = []
        cur.append(f)
    out.append((cur[0], cur[-1]))
    return out


def stored(run, lo, hi):
    """The run's frames lo..hi (dicts) and their logged motions (M, reliable, cut)."""
    path = Path(run)
    segs = bf.match_segments(path) if (path/'segments').exists() else [path]
    frames, motions = {}, {}
    for seg in segs:
        s0, s1 = 0, 10**12
        parts = seg.name.split('-')
        if len(parts) == 3 and parts[1].startswith('f'):
            s0, s1 = int(parts[1][1:]), int(parts[2])
            if s1 <= lo or s0 > hi:
                continue
        r = bf.load_result(seg)
        reg = json.loads((seg/'registration.json').read_text(encoding='utf-8')) if (seg/'registration.json').exists() else {'frames': [], 'fps': r['video']['fps']}
        fps = float(reg.get('fps') or r['video']['fps'])
        for e in reg['frames']:
            k = int(round(float(e['t'])*fps))
            if lo <= k <= hi and s0 <= k < s1:
                M = None if e.get('M') is None else [e['M'][0:3], e['M'][3:6], e['M'][6:9]]
                motions[k] = (M, bool(e.get('reliable')), bool(e.get('cut')))
        for f in r['frames']:
            if lo <= f['frame'] <= hi and s0 <= f['frame'] < s1:
                frames[f['frame']] = f
        W, H = r['video']['width'], r['video']['height']
    keys = sorted(frames)
    return [frames[k] for k in keys], [motions.get(k, (None, False, False)) for k in keys], W, H


def score(shown, labels, frames):
    rows = {'TP8': 0, 'TP15': 0, 'FP1': 0, 'FN': 0, 'FP2': 0, 'TN': 0}
    errors, track = [], []
    for f in frames:
        lab = labels['frames'].get(str(f))
        if not lab or lab['state'] not in ('visible', 'hidden'):
            continue
        s = shown.get(f)
        if lab['state'] == 'visible':
            if s is None:
                rows['FN'] += 1
                track.append(None)
            else:
                e = math.hypot(s[0]-lab['x'], s[1]-lab['y'])
                errors.append(e)
                rows['TP8'] += e <= 8
                rows['TP15'] += e <= 15
                rows['FP1'] += e > 15
                track.append(e)
        else:
            rows['FP2' if s is not None else 'TN'] += 1
    snaps, off = 0, False
    for e in track:
        if e is None:
            continue
        if e > 50 and not off:
            off = True
        elif e <= 15 and off:
            snaps += 1
            off = False
    return rows, errors, snaps


def shown_of(frames, W, H):
    out = {}
    for f in frames:
        b = f.get('ball') or {}
        if b.get('state') in ('TRACKED', 'MISSING') and b.get('center'):
            out[f['frame']] = (b['center'][0]*W, b['center'][1]*H, b.get('observed'))
    return out


def summary(name, rows, errors, snaps):
    vis = rows['TP15']+rows['FP1']+rows['FN']
    es = sorted(errors)
    med = es[len(es)//2] if es else float('nan')
    print(f"  {name:8} within 8 px {rows['TP8']}/{vis} ({rows['TP8']/max(1, vis):.0%}), within 15 px {rows['TP15']}/{vis} ({rows['TP15']/max(1, vis):.0%}); "
          f"shown elsewhere {rows['FP1']}, nothing shown {rows['FN']} | hidden: shown {rows['FP2']}, not shown {rows['TN']} | "
          f"error median {med:.1f} px, over 50 px {sum(e > 50 for e in es)} | snaps away-and-back {snaps}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('model'), ap.add_argument('video'), ap.add_argument('run'), ap.add_argument('labels')
    ap.add_argument('--margin', type=int, default=90)
    ap.add_argument('--save')
    args = ap.parse_args(argv)
    labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
    labelled = [int(f) for f, v in labels['frames'].items() if v['state'] in ('visible', 'hidden')]
    runner = BallRunner(args.model)
    total = {'old': [{'TP8': 0, 'TP15': 0, 'FP1': 0, 'FN': 0, 'FP2': 0, 'TN': 0}, [], 0], 'new': [{'TP8': 0, 'TP15': 0, 'FP1': 0, 'FN': 0, 'FP2': 0, 'TN': 0}, [], 0]}
    saved = {}
    for a, b in stretches(labelled):
        lo, hi = a-args.margin, b+args.margin
        frames, motions, W, H = stored(args.run, lo, hi)
        if not frames:
            continue
        idx = [f['frame'] for f in frames]
        motion = bf.StoredMotion(bl._segments(args.run))
        peaks = runner.run(args.video, idx[0], idx[-1], motion.to_frame)
        new_frames = copy.deepcopy(frames)
        rep = ball_track.finalize(new_frames, [peaks.get(k, []) for k in idx], motions, W, H)
        win = [f for f in labelled if a <= f <= b]
        print(f'stretch {a}-{b} ({len(win)} labelled frames; decoded {len(idx)} frames: {rep["states"]})')
        for name, fr in (('old', frames), ('new', new_frames)):
            rows, errors, snaps = score(shown_of(fr, W, H), labels, win)
            summary(name, rows, errors, snaps)
            for k in rows:
                total[name][0][k] += rows[k]
            total[name][1] += errors
            total[name][2] += snaps
        saved[f'{a}-{b}'] = {'peaks': {str(k): v for k, v in peaks.items()},
                             'ball': {str(f['frame']): f['ball'] for f in new_frames}}
    print('== all stretches')
    for name in ('old', 'new'):
        summary(name, *total[name])
    if args.save:
        Path(args.save).write_text(json.dumps(saved), encoding='utf-8')


if __name__ == '__main__':
    main()
