"""Frame access and camera alignment for the ball model's tools (labelling, dataset building, evaluation).

Frames are read in order (a seek, then sequential grabs), which is far faster than one seek per frame on H.264.
Neighbouring frames are aligned to a frame with the stored frame-to-frame camera motion of a run (registration.json:
per frame 'M', the 3x3 pixel transform from the previous frame to this one) or, when none is stored, with
soccer.camera.CameraMotion run over the frames."""
import gzip
import json
from pathlib import Path

import cv2
import numpy as np


def read_frames(video, indices):
    """{index: BGR frame} for the requested frame indices (sorted, de-duplicated), read with one seek."""
    want = sorted(set(int(i) for i in indices))
    out = {}
    if not want:
        return out
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_FRAMES, want[0])
    pos = want[0]
    k = 0
    while k < len(want):
        if pos == want[k]:
            ok, img = cap.read()
            if not ok:
                break
            out[pos] = img
            k += 1
        elif want[k]-pos > 150:
            cap.set(cv2.CAP_PROP_POS_FRAMES, want[k])   # far ahead: a seek is cheaper than decoding everything between
            pos = want[k]
            continue
        else:
            if not cap.grab():
                break
        pos += 1
    cap.release()
    return out


def read_range(video, first, last):
    """Frames first..last inclusive, in order: [(index, BGR frame)]."""
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    out = []
    for i in range(first, last+1):
        ok, img = cap.read()
        if not ok:
            break
        out.append((i, img))
    cap.release()
    return out


class StoredMotion:
    """Frame-to-frame camera motion stored by a run: the segments' registration.json (frame index -> M from the previous
    frame), for every segment of a full match folder or for one run folder."""

    def __init__(self, folders):
        self.M = {}
        self.reliable = {}
        for folder in folders:
            path = Path(folder)/'registration.json'
            if not path.exists():
                continue
            reg = json.loads(path.read_text(encoding='utf-8'))
            fps = float(reg['fps'])
            for f in reg['frames']:
                index = int(round(float(f['t'])*fps))
                if f.get('M') is not None and not f.get('cut'):
                    self.M[index] = np.asarray(f['M'], np.float64).reshape(3, 3)
                    self.reliable[index] = bool(f.get('reliable'))

    def to_frame(self, source, target):
        """3x3 transform taking pixels of frame `source` to frame `target` (chained), or None across a gap/cut."""
        T = np.eye(3)
        if source == target:
            return T
        if source < target:
            for i in range(source+1, target+1):
                M = self.M.get(i)
                if M is None:
                    return None
                T = M @ T
        else:
            for i in range(source, target, -1):
                M = self.M.get(i)
                if M is None:
                    return None
                T = np.linalg.inv(M) @ T
        return T/T[2, 2]


def match_segments(match_dir):
    """The segment folders of a full match, in order."""
    return sorted(p for p in (Path(match_dir)/'segments').iterdir() if p.is_dir())


def load_result(folder):
    """A run's result.json(.gz)."""
    folder = Path(folder)
    gz = folder/'result.json.gz'
    if gz.exists():
        return json.load(gzip.open(gz, 'rt', encoding='utf-8'))
    return json.loads((folder/'result.json').read_text(encoding='utf-8'))


def warp_to(img, T, shape):
    """img warped into the target frame's pixels by T (source -> target)."""
    h, w = shape[:2]
    return cv2.warpPerspective(img, T, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)


def static_overlay_mask(video, samples=60, share=.6, close=15, dilate=11, min_area=150):
    """A burned-in overlay (a logo, a score bug), opaque or semi-transparent: its edges stay on the same pixels while the
    picture behind it moves. Canny edges of `samples` frames spread through the video; pixels that are an edge in at
    least `share` of them (the moving background's edges rarely repeat on one pixel), closed and filled into blobs of
    min_area px or more, dilated. uint8 mask, 1 = overlay."""
    cap = cv2.VideoCapture(str(video))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    count, used = None, 0
    for i in np.linspace(n*.03, n*.97, samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, img = cap.read()
        if not ok:
            continue
        e = cv2.Canny(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 40, 120) > 0
        count = e.astype(np.uint16) if count is None else count+e
        used += 1
    cap.release()
    if not used:
        return None
    steady = (count >= share*used).astype(np.uint8)
    steady = cv2.morphologyEx(steady, cv2.MORPH_CLOSE, np.ones((close, close), np.uint8))
    k, lab, stats, _ = cv2.connectedComponentsWithStats(steady, 8)
    mask = np.zeros_like(steady)
    for j in range(1, k):
        if stats[j, cv2.CC_STAT_AREA] >= min_area:
            x, y, w, h = stats[j, :4]
            mask[y:y+h, x:x+w] = 1   # the blob's box: a logo's letters and the holes between them
    return cv2.dilate(mask, np.ones((dilate, dilate), np.uint8))


def grass_share(hsv, x, y, half=15):
    """Share of grass-green pixels (hue 30-85 on OpenCV's 0-180 scale, saturation 50+, not dark) around a point."""
    h, w = hsv.shape[:2]
    x0, x1, y0, y1 = max(0, int(x)-half), min(w, int(x)+half+1), max(0, int(y)-half), min(h, int(y)+half+1)
    win = hsv[y0:y1, x0:x1]
    if win.size == 0:
        return 0.0
    return float(np.mean((win[..., 0] >= 30) & (win[..., 0] <= 85) & (win[..., 1] >= 50) & (win[..., 2] >= 40)))


def moving_blobs(frames, motion, index, gap=2, min_area=3, max_area=260, thresh=18, exclude=None, min_grass=.25, people=()):
    """Small things that moved at frame `index`: bright in |I - aligned I(-gap)| and |I - aligned I(+gap)| both (the
    double difference puts a moving object at its position in this frame, not at its old or new one). Only where both
    aligned frames cover the picture (8 px inside their edges), outside `exclude` (a static overlay mask) and with some
    grass around. Returns [(x, y, area, strength, whiteness)] in source pixels, strongest first. frames: {index: BGR}."""
    img = frames[index]
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.int16)
    diffs = []
    valid = np.ones((h, w), np.uint8)
    for other in (index-gap, index+gap):
        if other not in frames:
            return []
        T = motion.to_frame(other, index)
        if T is None:
            return []
        o = cv2.cvtColor(warp_to(frames[other], T, img.shape), cv2.COLOR_BGR2GRAY).astype(np.int16)
        cover = cv2.warpPerspective(np.ones((h, w), np.uint8), T, (w, h), flags=cv2.INTER_NEAREST)
        valid &= cover
        diffs.append(np.abs(g-o))
    valid = cv2.erode(valid, np.ones((17, 17), np.uint8))
    valid[:8, :] = valid[-8:, :] = 0
    valid[:, :8] = valid[:, -8:] = 0
    if exclude is not None:
        valid &= (1-exclude)
    d = np.minimum(diffs[0], diffs[1]).astype(np.uint8)
    d = cv2.GaussianBlur(d, (3, 3), 0)*valid
    mask = (d >= thresh).astype(np.uint8)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    out = []
    for k in range(1, n):
        area = stats[k, cv2.CC_STAT_AREA]
        bw, bh = stats[k, cv2.CC_STAT_WIDTH], stats[k, cv2.CC_STAT_HEIGHT]
        if not (min_area <= area <= max_area) or max(bw, bh) > 4*max(1, min(bw, bh))+6:
            continue
        cx, cy = float(cents[k][0]), float(cents[k][1])
        if grass_share(hsv, cx, cy) < min_grass:
            continue
        if any(bx <= cx <= bx+bw and by <= cy <= by+.65*bh for bx, by, bw, bh in people):
            continue   # a moving arm, shirt or head (people: boxes in source px); the ball at the feet stays
        sel = labels == k
        strength = float(d[sel].mean())
        white = float(np.mean((hsv[..., 2][sel] > 150) & (hsv[..., 1][sel] < 90)))
        out.append((cx, cy, int(area), strength, white))
    out.sort(key=lambda r: -(r[3]*(0.5+r[4])))
    return out
