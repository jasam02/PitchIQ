"""Run a trained BallNet over frames of a video and write its peaks (for tools/ballnet_eval.py --pred).

    python tools/ballnet_predict.py MODEL.pt VIDEO RUN_OR_MATCH OUT.json --labels LABELS.json
    python tools/ballnet_predict.py MODEL.pt VIDEO RUN_OR_MATCH OUT.json --frames F0:F1[:STEP][,...]

The neighbouring frames are carried into each frame with the run's stored camera motion (registration.json); where it
is missing (a cut, the first frames) the neighbour is used as it is. Output: {"model", "frames": {index: [[x, y, score],
...]}}, the top 10 peaks above .02, best first."""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ballnet as bn   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402


def predict(model_path, video, run, frames, k=10, floor=.02, device='cuda'):
    net = bn.load(model_path, device).to(memory_format=torch.channels_last)
    offsets = net.offsets
    motion = bf.StoredMotion(bl._segments(run))
    frames = sorted(set(int(f) for f in frames))
    out = {}
    missing = 0
    t0 = time.time()
    for c in range(0, len(frames), 64):
        part = frames[c:c+64]
        imgs = bf.read_frames(video, sorted({f+o for f in part for o in offsets if f+o >= 0}))
        for f in part:
            if f not in imgs:
                continue
            stack_imgs, Ts = [], []
            for o in offsets:
                g = f+o
                img = imgs.get(g, imgs[f])
                T = None if o == 0 else motion.to_frame(g, f)
                if o != 0 and T is None:
                    missing += 1
                stack_imgs.append(img)
                Ts.append(T)
            x = torch.from_numpy(bn.stack(stack_imgs, Ts))[None].to(device).to(memory_format=torch.channels_last)
            with torch.no_grad(), torch.autocast('cuda', dtype=torch.bfloat16):
                logits = net(x)
            h, w = imgs[f].shape[:2]
            pk = [p for p in bn.peaks(logits[0, 0].float(), k=k, floor=floor) if p[0] < w and p[1] < h]
            out[str(f)] = [[round(px, 1), round(py, 1), round(sc, 4)] for px, py, sc in pk]
    return {'model': str(model_path), 'offsets': list(offsets), 'seconds': round(time.time()-t0, 1),
            'unalignedNeighbours': missing, 'frames': out}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('model'), ap.add_argument('video'), ap.add_argument('run'), ap.add_argument('out')
    ap.add_argument('--labels'), ap.add_argument('--frames')
    args = ap.parse_args(argv)
    if args.labels:
        labels = json.loads(Path(args.labels).read_text(encoding='utf-8'))
        frames = [int(f) for f in labels['frames']]
    else:
        frames = bl._frames_arg(args.frames)
    res = predict(args.model, args.video, args.run, frames)
    Path(args.out).write_text(json.dumps(res), encoding='utf-8')
    print(len(res['frames']), 'frames in', res['seconds'], 's; neighbours without camera motion:', res['unalignedNeighbours'])


if __name__ == '__main__':
    main()
