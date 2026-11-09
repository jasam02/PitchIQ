"""Tune soccer/ball_track.py's constants on VALIDATION labels only (never the test windows).

    python tools/ballnet_track_tune.py MODEL.pt VIDEO RUN LABELS.json CACHE.json [--margin 150]

Runs BallNet once over every labelled stretch (+- margin frames; cached in CACHE.json), then decodes with a grid of
decoder settings and prints, per setting, the shown-ball scores (within 8 / 15 px, shown elsewhere, nothing shown,
hidden-but-shown, snaps away and back). The settings are module constants, set per run."""
import argparse
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ball_track   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402
from tools.ballnet_track_eval import score, shown_of, stored, stretches   # noqa: E402

GRID = {'NODE_FLOOR': [.1, .15, .25], 'VISIBLE_PRIOR': [.4, 1.0, 1.6], 'START': [1.0, 2.0], 'SKIP_S': [3.0, 10.5],
        'MAX_GAP_S': [1.0, 2.0]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('model'), ap.add_argument('video'), ap.add_argument('run'), ap.add_argument('labels'), ap.add_argument('cache')
    ap.add_argument('--margin', type=int, default=150)
    ap.add_argument('--grid', help='JSON {constant: [values]} replacing the default grid')
    args = ap.parse_args(argv)
    grid = json.loads(args.grid) if args.grid else GRID
    labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
    labelled = [int(f) for f, v in labels['frames'].items() if v['state'] in ('visible', 'hidden')]
    cache = Path(args.cache)
    data = json.loads(cache.read_text()) if cache.exists() else {}
    runner = None
    blocks = []
    import pickle
    frame_cache = Path(str(cache)+'.frames.pkl')
    stored_cache = pickle.loads(frame_cache.read_bytes()) if frame_cache.exists() else {}
    for a, b in stretches(labelled):
        lo, hi = a-args.margin, b+args.margin
        if f'{lo}-{hi}' not in stored_cache:
            frames, motions, W, H = stored(args.run, lo, hi)
            light = [{'frame': f['frame'], 'time': f['time'],
                      'people': [{'box': q['box'], 'track': q.get('track'), 'state': q.get('state')} for q in f.get('people') or []]} for f in frames]
            stored_cache[f'{lo}-{hi}'] = (light, motions, W, H)
            frame_cache.write_bytes(pickle.dumps(stored_cache))
        frames, motions, W, H = stored_cache[f'{lo}-{hi}']
        idx = [f['frame'] for f in frames]
        key = f'{a}-{b}'
        if key not in data:
            if runner is None:
                from soccer.ballnet_runner import BallRunner
                runner = BallRunner(args.model)
            motion = bf.StoredMotion(bl._segments(args.run))
            pk = runner.run(args.video, idx[0], idx[-1], motion.to_frame)
            data[key] = {str(k): v for k, v in pk.items()}
            cache.write_text(json.dumps(data))
        peaks = [data[key].get(str(k), []) for k in idx]
        blocks.append((a, b, frames, motions, W, H, peaks))
        print('stretch', key, len(frames), 'frames', flush=True)
    keys = list(grid)
    results = []
    for combo in itertools.product(*[grid[k] for k in keys]):
        for k, v in zip(keys, combo):
            setattr(ball_track, k, v)
        tot = {'TP8': 0, 'TP15': 0, 'FP1': 0, 'FN': 0, 'FP2': 0, 'TN': 0}
        snaps = 0
        for a, b, frames, motions, W, H, peaks in blocks:
            fr = [dict(f) for f in frames]
            ball_track.finalize(fr, peaks, motions, W, H)
            win = [f for f in labelled if a <= f <= b]
            rows, errors, s = score(shown_of(fr, W, H), labels, win)
            for k in rows:
                tot[k] += rows[k]
            snaps += s
        vis = tot['TP15']+tot['FP1']+tot['FN']
        results.append((tot['TP15']/max(1, vis)-.02*tot['FP2']-.03*snaps, dict(zip(keys, combo)), tot, snaps, vis))
        print(len(results), 'settings done', flush=True)
    results.sort(key=lambda r: -r[0])
    for sc, combo, tot, snaps, vis in results[:12]:
        print(f"{sc:.3f} {combo} | within 15 px {tot['TP15']}/{vis} within 8 {tot['TP8']} elsewhere {tot['FP1']} nothing {tot['FN']} hidden-shown {tot['FP2']} snaps {snaps}")
    print('... worst:')
    for sc, combo, tot, snaps, vis in results[-3:]:
        print(f"{sc:.3f} {combo} | within 15 px {tot['TP15']}/{vis} elsewhere {tot['FP1']} nothing {tot['FN']} snaps {snaps}")


if __name__ == '__main__':
    main()
