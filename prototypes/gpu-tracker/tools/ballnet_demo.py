"""Side-by-side video: the old final ball path (left) and BallNet + soccer/ball_track.py (right) on the same frames.

    python tools/ballnet_demo.py VIDEO RUN_OR_MATCH TRACK_EVAL.json OUT.mp4 [--stretch A-B ...] [--width 960]

TRACK_EVAL.json is what tools/ballnet_track_eval.py --save wrote (per labelled stretch: the new per-frame ball). Each
side is a crop of the frame that follows the new ball (smoothly), scaled to --width; the ball is drawn as a ring:
solid = seen, thin = predicted/interpolated, nothing = unknown; the old side in orange, the new in green, with the
state written in the corner. Nothing in runs/ is written."""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402
from tools.ballnet_track_eval import stored   # noqa: E402

ORANGE, GREEN = (0, 165, 255), (60, 220, 60)


def ring(img, ball, W, H, colour, label):
    if not ball or ball.get('state') not in ('TRACKED', 'MISSING') or not ball.get('center'):
        cv2.putText(img, f'{label}: ball unknown', (12, 30), cv2.FONT_HERSHEY_SIMPLEX, .8, colour, 2)
        return
    x, y = int(ball['center'][0]*W), int(ball['center'][1]*H)
    seen = ball['state'] == 'TRACKED'
    cv2.circle(img, (x, y), 14, colour, 3 if seen else 1)
    if not seen:
        cv2.circle(img, (x, y), 3, colour, -1)
    if ball.get('forecast') is None and ball.get('pitchVelocity') is None:
        pass
    cv2.putText(img, f"{label}: {'seen' if seen else 'predicted'}", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, .8, colour, 2)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('video'), ap.add_argument('run'), ap.add_argument('track'), ap.add_argument('out')
    ap.add_argument('--stretch', action='append', default=[])
    ap.add_argument('--width', type=int, default=960)
    ap.add_argument('--margin', type=int, default=60)
    a = ap.parse_args(argv)
    saved = json.loads(Path(a.track).read_text(encoding='utf-8'))
    keys = a.stretch or list(saved)
    writer = None
    for key in keys:
        s0, s1 = (int(v) for v in key.split('-'))
        new = saved[key]['ball']
        frames, _, W, H = stored(a.run, s0-a.margin, s1+a.margin)
        old = {f['frame']: f.get('ball') for f in frames}
        idx = [f['frame'] for f in frames if str(f['frame']) in new]
        if not idx:
            continue
        cw, ch = W//2, H//2          # the crop: half the frame, following the ball
        cx, cy = W/2, H/2
        imgs = bf.read_range(a.video, idx[0], idx[-1])
        for i, img in imgs:
            nb = new.get(str(i))
            target = None
            if nb and nb.get('center') and nb.get('state') != 'UNKNOWN':
                target = (nb['center'][0]*W, nb['center'][1]*H)
            elif old.get(i) and old[i].get('center'):
                target = (old[i]['center'][0]*W, old[i]['center'][1]*H)
            if target:
                cx, cy = .85*cx+.15*target[0], .85*cy+.15*target[1]
            x0 = int(np.clip(cx-cw/2, 0, W-cw))
            y0 = int(np.clip(cy-ch/2, 0, H-ch))
            sides = []
            for ball, colour, label in ((old.get(i), ORANGE, 'old path'), (nb, GREEN, 'BallNet')):
                view = img.copy()
                ring(view, ball, W, H, colour, label)
                crop = view[y0:y0+ch, x0:x0+cw]
                crop = cv2.resize(crop, (a.width, int(a.width*ch/cw)), interpolation=cv2.INTER_AREA)
                # the label again, inside the crop
                cv2.rectangle(crop, (0, 0), (a.width, 34), (0, 0, 0), -1)
                state = 'unknown' if not ball or ball.get('state') not in ('TRACKED', 'MISSING') else ('seen' if ball['state'] == 'TRACKED' else 'predicted')
                cv2.putText(crop, f'{label}: {state}', (10, 24), cv2.FONT_HERSHEY_SIMPLEX, .75, colour, 2)
                sides.append(crop)
            frame = np.hstack([sides[0], np.full((sides[0].shape[0], 6, 3), 255, np.uint8), sides[1]])
            cv2.putText(frame, f'{i/29.97:7.2f} s', (frame.shape[1]-150, frame.shape[0]-12), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
            if writer is None:
                writer = cv2.VideoWriter(a.out, cv2.VideoWriter_fourcc(*'mp4v'), 29.97, (frame.shape[1], frame.shape[0]))
            writer.write(frame)
        black = np.zeros_like(frame)
        for _ in range(15):
            writer.write(black)
    if writer is not None:
        writer.release()
    print('wrote', a.out)


if __name__ == '__main__':
    main()
