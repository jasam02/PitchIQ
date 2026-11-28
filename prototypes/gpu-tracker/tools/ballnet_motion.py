"""A light run of a video that has no run: the people (the pipeline's detector, whole frames) and the camera motion
(soccer.camera.CameraMotion with the people masked, as the pipeline measures it) over frame ranges, stored the way a
match stores its segments (OUT/segments/sNNN-fA-B/ with registration.json and result.json.gz, the segment owning
frames [A, B)), so that every ball tool reads it as it reads a run.

    python tools/ballnet_motion.py VIDEO OUT --windows WINDOWS.json      [[first, last], ...] (inclusive)
    python tools/ballnet_motion.py VIDEO OUT --range A:B
    python tools/ballnet_motion.py VIDEO OUT --windows WINDOWS.json --compare RUN_OR_MATCH

No tracking, no pitch, no ball: ~30 frames a second instead of the pipeline's ~6, for mining training windows from
whole matches. --compare measures the motion against a run's stored one: how far points of the pitch land apart when a
frame 4 frames away is carried into a frame (what BallNet's input uses), and which lines the pictures up better.
Measured on the Veo match (5 windows): without the people mask the fit is worse on 88% of frames (players' feature
points bias it: median .6 px, 10% of frames over 2 px), hence the detector pass."""
import argparse
import gzip
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer.camera import CameraMotion   # noqa: E402
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402

MODEL = ROOT/'models'/'football-yolov8x.pt'
PEOPLE = {1: 'goalkeeper', 2: 'player', 3: 'referee'}


class People:
    """The pipeline's detector on whole frames: normalized [x, y, w, h] boxes of goalkeepers, players and referees."""

    def __init__(self, size=1280, conf=.15, batch=8):
        from ultralytics import YOLO
        self.model = YOLO(str(MODEL))
        self.size, self.conf, self.batch = size, conf, batch

    def boxes(self, frames):
        out = []
        for k in range(0, len(frames), self.batch):
            part = frames[k:k+self.batch]
            for img, r in zip(part, self.model.predict(part, imgsz=self.size, conf=self.conf, iou=.45, classes=list(PEOPLE), device=0, half=True, verbose=False)):
                h, w = img.shape[:2]
                rows = r.boxes.data.cpu().numpy() if r.boxes is not None else np.zeros((0, 6))
                out.append([{'box': [round(float(x0/w), 5), round(float(y0/h), 5), round(float((x1-x0)/w), 5), round(float((y1-y0)/h), 5)],
                             'score': round(float(s), 3), 'cls': PEOPLE.get(int(c), 'player')} for x0, y0, x1, y1, s, c in rows])
        return out


def light_range(video, first, last, people=None, chunk=64):
    """(registration frames, result frames, fps, (W, H)) of frames first..last, read and detected `chunk` frames at a
    time (a 30 s range of full-HD frames would not fit in memory at once)."""
    start = max(0, first-1)
    cap = cv2.VideoCapture(str(video))
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    cam = CameraMotion()
    reg, res = [], []
    previous = []
    W = H = 0
    i = start
    while i <= last:
        imgs = []
        while len(imgs) < chunk and i+len(imgs) <= last:
            ok, img = cap.read()
            if not ok:
                break
            imgs.append(img)
        if not imgs:
            break
        H, W = imgs[0].shape[:2]
        boxes = people.boxes(imgs) if people is not None else [[] for _ in imgs]
        for img, ppl in zip(imgs, boxes):
            M, reliable, cut = cam.estimate(img, previous)
            previous = [p['box'] for p in ppl]
            if i >= first:   # the frame before the range only gives the first motion its previous frame
                carried = cam.homography if cam.homography is not None and reliable else M
                known = bool(reliable) and i > start
                reg.append({'t': round(i/fps, 6), 'dt': round(1/fps, 6), 'M': np.asarray(carried, np.float64).ravel().tolist() if known else None,
                            'reliable': known, 'cut': bool(cut), 'quality': cam.quality})
                res.append({'frame': i, 'time': round(i/fps, 6), 'people': [dict(p, state='detected') for p in ppl], 'ball': {'state': 'UNKNOWN'}})
            i += 1
        if len(imgs) < chunk:
            break
    cap.release()
    return reg, res, fps, (W, H)


def merge(windows, pad=10):
    """Windows padded by `pad` frames each side (BallNet's neighbours) and merged where they touch."""
    spans = sorted((max(0, int(a)-pad), int(b)+pad) for a, b in windows)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1]+1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def run(video, out, windows, with_people=True, progress=None, pad=10):
    seg_root = Path(out)/'segments'
    seg_root.mkdir(parents=True, exist_ok=True)
    done = {}
    for p in seg_root.glob('s*'):
        parts = p.name.split('-')
        if (p/'registration.json').exists():
            done[(int(parts[1][1:]), int(parts[2])-1)] = p
    todo = [s for s in merge(windows, pad) if tuple(s) not in done]
    people = People() if with_people and todo else None
    n0 = len(list(seg_root.glob('s*')))
    total = 0
    for n, (a, b) in enumerate(todo):
        reg, res, fps, (W, H) = light_range(video, a, b, people)
        folder = seg_root/f's{n0+n:03d}-f{a}-{b+1}'
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(folder/'result.json.gz', 'wt', encoding='utf-8') as fh:
            json.dump({'video': {'width': W, 'height': H, 'fps': fps, 'path': str(video)}, 'light': True, 'frames': res}, fh, separators=(',', ':'))
        (folder/'registration.json').write_text(json.dumps({'fps': fps, 'source': 'tools/ballnet_motion.py', 'peopleMask': bool(people), 'frames': reg},
                                                           separators=(',', ':')), encoding='utf-8')
        total += len(reg)
        if progress:
            progress(n+1, len(todo))
    return total, len(todo)


def compare(video, windows, run_dir, with_people=True, step=4):
    stored = bf.StoredMotion(bl._segments(run_dir))
    people = People() if with_people else None
    disp, res = [], {'stored': [], 'own': []}
    for a, b in windows:
        reg, _, fps, (W, H) = light_range(video, a, b, people)
        own = bf.StoredMotion([])
        for e in reg:
            if e['M'] is not None and not e['cut']:
                own.M[int(round(e['t']*fps))] = np.asarray(e['M'], np.float64).reshape(3, 3)
        imgs = dict(bf.read_range(video, a, b))
        grid = np.array([[x, y, 1.0] for y in np.linspace(.4*H, .95*H, 5) for x in np.linspace(.05*W, .95*W, 9)])
        for f in range(a+step, b+1, 6):
            A, B = stored.to_frame(f-step, f), own.to_frame(f-step, f)
            if A is None or B is None:
                continue
            pa, pb = grid @ A.T, grid @ B.T
            disp.append(np.hypot(*(pa[:, :2]/pa[:, 2:3]-pb[:, :2]/pb[:, 2:3]).T))
            g = cv2.cvtColor(imgs[f], cv2.COLOR_BGR2GRAY).astype(np.float32)
            for name, T in (('stored', A), ('own', B)):
                w = cv2.warpPerspective(cv2.cvtColor(imgs[f-step], cv2.COLOR_BGR2GRAY), T, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                res[name].append(float(np.mean(np.abs(g-w.astype(np.float32))[int(.4*H):int(.95*H), 40:-40])))
    d = np.concatenate(disp) if disp else np.zeros(1)
    return {'frames': len(res['own']), 'pitchPointsApartPx': {'median': round(float(np.median(d)), 2), 'p90': round(float(np.percentile(d, 90)), 2),
                                                               'p99': round(float(np.percentile(d, 99)), 2), 'max': round(float(d.max()), 2)},
            'residualStored': round(float(np.mean(res['stored'])), 3), 'residualOwn': round(float(np.mean(res['own'])), 3),
            'ownBetterShare': round(float(np.mean(np.array(res['own']) < np.array(res['stored']))), 2)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('video'), ap.add_argument('out')
    ap.add_argument('--windows'), ap.add_argument('--range')
    ap.add_argument('--no-people', action='store_true', help='no detector pass: nothing is masked (faster, less exact)')
    ap.add_argument('--compare')
    ap.add_argument('--pad', type=int, default=10, help='frames added each side of every window (BallNet needs 4; a tracker evaluation needs ~90)')
    a = ap.parse_args(argv)
    if a.windows:
        windows = [tuple(w[:2]) if isinstance(w, (list, tuple)) else (w['first'], w['last']) for w in json.loads(Path(a.windows).read_text(encoding='utf-8'))]
    else:
        lo, hi = (int(v) for v in a.range.split(':'))
        windows = [(lo, hi)]
    if a.compare:
        print(compare(a.video, windows, a.compare, not a.no_people))
        return
    print('frames, segments:', run(a.video, a.out, windows, not a.no_people,
                                   progress=lambda k, n: print(f'  {k}/{n}', flush=True) if k % 10 == 0 or k == n else None, pad=a.pad))


if __name__ == '__main__':
    main()
