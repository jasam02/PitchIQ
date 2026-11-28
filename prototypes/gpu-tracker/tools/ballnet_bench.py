"""The ball tracker on every labelled evaluation set at once: BallNet's peaks cached per model, the path decoded and
scored without the GPU (so tracker constants can be compared in seconds).

    python tools/ballnet_bench.py peaks MODEL.pt TAG [--sets NAME,...]         run BallNet over every set's stretches
    python tools/ballnet_bench.py score TAG [--sets NAME,...] [--role val|test] [--old]

The sets live in a registry (--registry, default <balldata>/r2/bench.json):
    {"cache": DIR, "margin": FRAMES, "sets": {NAME: {"video": PATH, "run": RUN_OR_MATCH_OR_LIGHT_RUN, "labels": PATH, "role": "val"|"test"}}}
A set's `run` gives the camera motion and the people of its frames: a stored pipeline run or match (then --old also
scores the path that run stored) or a light run (tools/ballnet_motion.py --pad MARGIN). The path is decoded over each
labelled stretch with `margin` frames before and after it (default 90; the pipeline decodes whole 180 s segments, and a
ball at rest is judged by what happens around it, so a margin of ~15 s is closer to what a real run shows).

Per labelled frame (state 'unsure' and 'todo' are not scored):
  visible  shown within 8 / 15 px (on the ball), shown elsewhere, or not shown;
  hidden   (in the picture but covered) with a place: shown within 30 px of it, shown elsewhere, or not shown;
           without a place: shown or not shown;
  out      (not in the picture / no ball in play): shown or not shown.
Also the median error of what was shown on visible frames, how many were over 50 px off, and 'snaps': how often the
shown ball leaves the labelled ball by more than 50 px and comes back."""
import argparse
import copy
import json
import math
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ball_track   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402
from tools.ballnet_track_eval import stored, stretches   # noqa: E402

REGISTRY = ROOT.parents[2]/'balldata'/'r2'/'bench.json'
MARGIN = 90
SCORED = ('visible', 'hidden', 'out')


def load_registry(path=None):
    reg = json.loads(Path(path or REGISTRY).read_text(encoding='utf-8'))
    reg.setdefault('margin', MARGIN)
    Path(reg['cache']).mkdir(parents=True, exist_ok=True)
    return reg


def set_stretches(labels):
    frames = [int(f) for f, v in labels['frames'].items() if v['state'] in SCORED]
    return stretches(frames) if frames else []


def context(reg, name):
    """Per stretch of a set: the frames (index, time, people, stored ball), motions and picture size. Cached."""
    cfg = reg['sets'][name]
    path = Path(reg['cache'])/f"{name}.m{reg['margin']}.context.pkl"
    labels = json.loads(Path(cfg['labels']).read_text(encoding='utf-8'))
    want = set_stretches(labels)
    if path.exists():
        data = pickle.loads(path.read_bytes())
        if data['stretches'] == want and data['run'] == cfg['run']:
            return data, labels
    data = {'stretches': want, 'run': cfg['run'], 'items': {}}
    for a, b in want:
        frames, motions, W, H = stored(cfg['run'], a-reg['margin'], b+reg['margin'])
        light = [{'frame': f['frame'], 'time': f['time'], 'ball': f.get('ball') or {},
                  'people': [{'box': p['box'], 'state': p.get('state'), 'id': p.get('id'), 'track': p.get('track'), 'role': p.get('role')} for p in f.get('people', [])]} for f in frames]
        data['items'][(a, b)] = {'frames': light, 'motions': motions, 'W': W, 'H': H}
    path.write_bytes(pickle.dumps(data))
    return data, labels


def run_peaks(reg, model, tag, names):
    from soccer.ballnet_runner import BallRunner
    runner = BallRunner(model)
    for name in names:
        cfg = reg['sets'][name]
        path = Path(reg['cache'])/f"{name}.m{reg['margin']}.peaks.{tag}.json"
        if path.exists():
            continue
        data, _ = context(reg, name)
        motion = bf.StoredMotion(bl._segments(cfg['run']))
        out = {}
        for (a, b), item in data['items'].items():
            idx = [f['frame'] for f in item['frames']]
            if not idx:
                continue
            peaks = runner.run(cfg['video'], idx[0], idx[-1], motion.to_frame)
            out[f'{a}-{b}'] = {str(k): [list(p) for p in v] for k, v in peaks.items()}
        path.write_text(json.dumps(out), encoding='utf-8')
        print('peaks', name, tag, sum(len(v) for v in out.values()), 'frames', flush=True)


def shown_of(frames, W, H):
    out = {}
    for f in frames:
        b = f.get('ball') or {}
        if b.get('state') in ('TRACKED', 'MISSING') and b.get('center'):
            out[f['frame']] = (b['center'][0]*W, b['center'][1]*H)
    return out


def blank():
    return {'visible': 0, 'on8': 0, 'on15': 0, 'elsewhere': 0, 'notShown': 0, 'over50': 0, 'errors': [], 'snaps': 0,
            'hiddenPlace': 0, 'hiddenNear': 0, 'hiddenFar': 0, 'hiddenPlaceNotShown': 0, 'hidden': 0, 'hiddenShown': 0, 'out': 0, 'outShown': 0}


def score(shown, labels, frames, into):
    track = []
    for f in frames:
        lab = labels['frames'].get(str(f))
        if not lab or lab['state'] not in SCORED:
            continue
        s = shown.get(f)
        if lab['state'] == 'visible':
            into['visible'] += 1
            if s is None:
                into['notShown'] += 1
                track.append(None)
            else:
                e = math.hypot(s[0]-lab['x'], s[1]-lab['y'])
                into['errors'].append(e)
                into['on8'] += e <= 8
                into['on15'] += e <= 15
                into['elsewhere'] += e > 15
                into['over50'] += e > 50
                track.append(e)
        elif lab['state'] == 'hidden' and 'x' in lab:
            into['hiddenPlace'] += 1
            if s is None:
                into['hiddenPlaceNotShown'] += 1
            elif math.hypot(s[0]-lab['x'], s[1]-lab['y']) <= 30:
                into['hiddenNear'] += 1
            else:
                into['hiddenFar'] += 1
        elif lab['state'] == 'hidden':
            into['hidden'] += 1
            into['hiddenShown'] += s is not None
        else:
            into['out'] += 1
            into['outShown'] += s is not None
    off = False
    for e in track:
        if e is None:
            continue
        if e > 50 and not off:
            off = True
        elif e <= 15 and off:
            into['snaps'] += 1
            off = False


def evaluate(reg, tag, names, old=False):
    """{set: {'new': counts, 'old': counts or None}} with the tracker's current constants."""
    out = {}
    for name in names:
        data, labels = context(reg, name)
        ppath = Path(reg['cache'])/f"{name}.m{reg['margin']}.peaks.{tag}.json"
        peaks = json.loads(ppath.read_text(encoding='utf-8')) if ppath.exists() else None
        res = {'new': blank() if peaks is not None else None, 'old': blank() if old else None}
        for (a, b), item in data['items'].items():
            win = [f for f in sorted(int(k) for k in labels['frames']) if a <= f <= b]
            if old:
                score(shown_of(item['frames'], item['W'], item['H']), labels, win, res['old'])
            if peaks is not None:
                frames = copy.deepcopy(item['frames'])
                pk = peaks.get(f'{a}-{b}', {})
                ball_track.finalize(frames, [[tuple(p) for p in pk.get(str(f['frame']), [])] for f in frames], item['motions'], item['W'], item['H'])
                score(shown_of(frames, item['W'], item['H']), labels, win, res['new'])
        out[name] = res
    return out


def line(name, c):
    if c is None:
        return f'{name:16} -'
    es = sorted(c['errors'])
    med = es[len(es)//2] if es else float('nan')
    v = max(1, c['visible'])
    return (f"{name:16} visible {c['visible']:4d}: on the ball {c['on15']:4d} ({c['on15']/v:4.0%}; within 8 px {c['on8']/v:4.0%}) elsewhere {c['elsewhere']:3d} "
            f"not shown {c['notShown']:3d} | >50 px {c['over50']:2d} snaps {c['snaps']} median {med:4.1f} px | hidden with a place {c['hiddenPlace']:3d}: near {c['hiddenNear']} "
            f"far {c['hiddenFar']} | hidden {c['hidden']}: shown {c['hiddenShown']} | out {c['out']}: shown {c['outShown']}")


def total(parts):
    t = blank()
    for c in parts:
        if c is None:
            continue
        for k, v in c.items():
            t[k] = t[k]+v
    return t


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('peaks')
    p.add_argument('model'), p.add_argument('tag'), p.add_argument('--sets'), p.add_argument('--registry')
    s = sub.add_parser('score')
    s.add_argument('tag'), s.add_argument('--sets'), s.add_argument('--role'), s.add_argument('--old', action='store_true'), s.add_argument('--registry')
    a = ap.parse_args(argv)
    reg = load_registry(a.registry)
    names = a.sets.split(',') if a.sets else [n for n, c in reg['sets'].items() if not getattr(a, 'role', None) or c.get('role') == a.role]
    if a.cmd == 'peaks':
        run_peaks(reg, a.model, a.tag, names)
        return
    res = evaluate(reg, a.tag, names, a.old)
    for role in ('val', 'test'):
        group = [n for n in names if reg['sets'][n].get('role') == role]
        if not group:
            continue
        print(f'== {role}')
        for n in group:
            if a.old:
                print(line(n+' old', res[n]['old']))
            print(line(n, res[n]['new']))
        if len(group) > 1:
            print(line('ALL '+role, total(res[n]['new'] for n in group)))


if __name__ == '__main__':
    main()
