"""Label the ball by eye, without any model: short windows of a video, every Nth frame. The honest test sets.

    python tools/ballnet_eye.py init     LABELS.json VIDEO RUN --windows WINDOWS.json --step 6 --key KEY [--split test]
    python tools/ballnet_eye.py overview LABELS.json W OUT.jpg                  first / middle / last labelled frame of window W, half size
    python tools/ballnet_eye.py zoom     LABELS.json FRAME CX CY OUT.png [--half 160x96] [--zoom 3]
    python tools/ballnet_eye.py strip    LABELS.json W CX CY OUT.png [--ref FRAME] [--half 110x70] [--zoom 2] [--frames a,b,..]
    python tools/ballnet_eye.py mark     LABELS.json FRAME visible X Y [D] [--raw]  |  FRAME hidden [X Y]  |  FRAME out  |  FRAME unsure
    python tools/ballnet_eye.py verify   LABELS.json W OUT.png                  a crop centred on every mark of the window (4x)
    python tools/ballnet_eye.py nudge    LABELS.json FRAME DX DY                move a mark by source pixels
    python tools/ballnet_eye.py status   LABELS.json
    python tools/ballnet_eye.py densify  LABELS.json OUT.json [--reach 5] [--shift 2]   training labels: the marks plus the frames between them

RUN is a run, a match or a light run (tools/ballnet_motion.py): its stored camera motion carries a place from one frame
to the next, so `strip` shows the same patch of grass in every labelled frame of the window. All coordinates are source
pixels of the full frame; every picture has ticks labelled in source pixels.

States: visible (the ball is seen: its centre x, y and diameter d in px); hidden (it is in the picture but covered by a
player or too blurred to see; give x y when the place is certain to ~20 px, e.g. at the dribbler's feet); out (it has
left the picture); unsure (cannot tell: not scored)."""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf, ballnet_label as bl   # noqa: E402


def _load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _save(path, labels):
    Path(path).write_text(json.dumps(labels, indent=0, sort_keys=True), encoding='utf-8')


def window_frames(labels, w):
    a, b = labels['windows'][w]
    return list(range(a, b+1, labels['step']))


def init(path, video, run, windows, step, key, split):
    cap = cv2.VideoCapture(str(video))
    fps, W, H = float(cap.get(cv2.CAP_PROP_FPS)), int(cap.get(3)), int(cap.get(4))
    cap.release()
    labels = {'video': key, 'videoPath': str(video), 'run': str(run), 'fps': fps, 'width': W, 'height': H, 'split': split, 'step': step,
              'windows': [list(w[:2]) for w in windows], 'frames': {},
              'note': 'Labelled by eye without a model (tools/ballnet_eye.py): the ball looked for in the picture, followed through the window, every mark checked on a centred crop.'}
    for w in range(len(windows)):
        for f in window_frames(labels, w):
            labels['frames'][str(f)] = {'state': 'todo'}
    _save(path, labels)
    return len(labels['frames'])


def overview(labels, w, out, scale=.5):
    fr = window_frames(labels, w)
    pick = [fr[0], fr[len(fr)//2], fr[-1]]
    imgs = bf.read_frames(labels['videoPath'], pick)
    tiles = []
    for f in pick:
        img = imgs[f].copy()
        H, W = img.shape[:2]
        for x in range(0, W, 120):
            cv2.line(img, (x, 0), (x, 16 if x % 240 else 30), (0, 255, 255), 2)
            if x % 240 == 0:
                cv2.putText(img, str(x), (x+4, 56), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
        for y in range(0, H, 120):
            cv2.line(img, (0, y), (16 if y % 240 else 30, y), (0, 255, 255), 2)
            if y % 240 == 0 and y:
                cv2.putText(img, str(y), (34, y+10), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
        cv2.putText(img, f'window {w} frame {f}', (W-520, H-24), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
        tiles.append(cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA))
    cv2.imwrite(str(out), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 90])
    return pick


def zoom(labels, frame, cx, cy, out, half=(160, 96), z=3):
    W, H = labels['width'], labels['height']
    hw, hh = half
    x0, y0 = int(np.clip(cx-hw, 0, W-2*hw)), int(np.clip(cy-hh, 0, H-2*hh))
    img = bf.read_frames(labels['videoPath'], [frame])[frame]
    crop = _ticks(cv2.resize(img[y0:y0+2*hh, x0:x0+2*hw], (2*hw*z, 2*hh*z), interpolation=cv2.INTER_CUBIC), x0, y0, z)
    cv2.putText(crop, f'f{frame}', (2*hw*z-90, 2*hh*z-8), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 0, 255), 2)
    cv2.imwrite(str(out), crop)
    return x0, y0


def _ticks(crop, x0, y0, z):
    """Ticks every 8 source px along the top and left edges (long every 32, labelled every 32)."""
    h, w = crop.shape[:2]
    first = (-x0) % 8
    for g in range(first, w//z+1, 8):
        sx = x0+g
        cv2.line(crop, (g*z, 0), (g*z, 10 if sx % 32 == 0 else 4), (0, 255, 255), 1)
        if sx % 32 == 0 and g*z < w-30:
            cv2.putText(crop, str(sx), (g*z+2, 21), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
    first = (-y0) % 8
    for g in range(first, h//z+1, 8):
        sy = y0+g
        cv2.line(crop, (0, g*z), (10 if sy % 32 == 0 else 4, g*z), (0, 255, 255), 1)
        if sy % 32 == 0 and 24 < g*z < h-6:
            cv2.putText(crop, str(sy), (12, g*z+4), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
    return crop


def strip(labels, w, cx, cy, out, ref=None, half=(110, 70), z=2, frames=None, cols=3):
    fr = frames or window_frames(labels, w)
    ref = fr[0] if ref is None else ref
    motion = bf.StoredMotion(bl._segments(labels['run']))
    W, H = labels['width'], labels['height']
    hw, hh = half
    imgs = bf.read_frames(labels['videoPath'], fr)
    tiles, origin = [], []
    for f in fr:
        T = motion.to_frame(ref, f)
        q = T @ np.array([cx, cy, 1.0]) if T is not None else np.array([cx, cy, 1.0])
        x0, y0 = int(np.clip(q[0]/q[2]-hw, 0, W-2*hw)), int(np.clip(q[1]/q[2]-hh, 0, H-2*hh))
        crop = _ticks(cv2.resize(imgs[f][y0:y0+2*hh, x0:x0+2*hw], (2*hw*z, 2*hh*z), interpolation=cv2.INTER_CUBIC), x0, y0, z)
        cv2.putText(crop, f'f{f}', (2*hw*z-76, 2*hh*z-6), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 0, 255), 2)
        tiles.append(np.pad(crop, ((2, 2), (2, 2), (0, 0)), constant_values=255))
        origin.append((f, x0, y0, x0+2*hw, y0+2*hh))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]))
    return origin


def snap(img, x, y, reach=11.0):
    """The centre and diameter of the compact bright blob nearest to (x, y) within `reach` px (the ball is lighter than
    the grass around it), or None: no learned model, only local contrast, so a mark read off the ticks to ~10 px lands on
    the ball's centre. Returns (x, y, d, moved px)."""
    H, W = img.shape[:2]
    r = 24
    x0, y0 = int(round(x))-r, int(round(y))-r
    if x0 < 0 or y0 < 0 or x0+2*r+1 > W or y0+2*r+1 > H:
        return None
    g = cv2.cvtColor(img[y0:y0+2*r+1, x0:x0+2*r+1], cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = g-cv2.medianBlur(g.astype(np.uint8), 21).astype(np.float32)
    yy, xx = np.mgrid[0:2*r+1, 0:2*r+1]
    near = np.hypot(xx-(x-x0), yy-(y-y0)) <= reach
    if not near.any() or diff[near].max() < 14:
        return None
    mask = (diff >= max(10.0, .45*float(diff[near].max()))).astype(np.uint8)
    n, lab, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
    best = None
    for k in range(1, n):
        area = stats[k, cv2.CC_STAT_AREA]
        bw, bh = stats[k, cv2.CC_STAT_WIDTH], stats[k, cv2.CC_STAT_HEIGHT]
        if area < 3 or area > 260 or max(bw, bh) > 2.2*min(bw, bh)+3:
            continue
        sel = lab == k
        wgt = diff*sel
        cx, cy = float((xx*wgt).sum()/wgt.sum()), float((yy*wgt).sum()/wgt.sum())
        dist = float(np.hypot(cx-(x-x0), cy-(y-y0)))
        if dist <= reach and (best is None or dist < best[3]):
            best = (cx+x0, cy+y0, float(np.clip(2*np.sqrt(area/np.pi), 3, 16)), dist)
    return best


def densify(labels, reach=5.0, shift=None):
    """Training labels from by-eye marks: every visible mark, and for two neighbouring marks that are both visible the
    frames between them, placed on the straight line between the marks (in the first mark's camera-compensated pixels)
    and kept only where a compact bright blob lies within `reach` px of that place (the label is then the blob's centre).
    `shift` (px, optional) also drops a between frame whose blob lies farther than that from the straight-line place:
    on professional footage (2026-11-17) the blobs 2-5 px away were mostly a boot, a white shirt patch, the thrower's
    hands or a pitch line next to a ball at rest, while those within 2 px were on the ball in every frame checked.
    Returns ({frame: {'state': 'visible', x, y, d, src}}, counts)."""
    motion = bf.StoredMotion(bl._segments(labels['run']))
    out, count = {}, {'marks': 0, 'between': 0, 'betweenNoBlob': 0, 'betweenShifted': 0}
    for w in range(len(labels['windows'])):
        fr = window_frames(labels, w)
        for f in fr:
            v = labels['frames'][str(f)]
            if v['state'] == 'visible':
                out[f] = {'state': 'visible', 'x': v['x'], 'y': v['y'], 'd': v.get('d', 8.0), 'src': 'eye'}
                count['marks'] += 1
        for a, b in zip(fr, fr[1:]):
            va, vb = labels['frames'][str(a)], labels['frames'][str(b)]
            if va['state'] != 'visible' or vb['state'] != 'visible' or b-a < 2:
                continue
            Tba = motion.to_frame(b, a)
            if Tba is None:
                continue
            q = Tba @ np.array([vb['x'], vb['y'], 1.0])
            bx, by = q[0]/q[2], q[1]/q[2]
            between = list(range(a+1, b))
            imgs = bf.read_frames(labels['videoPath'], between)
            for f in between:
                u = (f-a)/(b-a)
                T = motion.to_frame(a, f)
                if T is None or f not in imgs:
                    continue
                q = T @ np.array([va['x']+u*(bx-va['x']), va['y']+u*(by-va['y']), 1.0])
                s2 = snap(imgs[f], q[0]/q[2], q[1]/q[2], reach)
                if s2 is None:
                    count['betweenNoBlob'] += 1
                    continue
                if shift is not None and np.hypot(s2[0]-q[0]/q[2], s2[1]-q[1]/q[2]) > shift:
                    count['betweenShifted'] += 1
                    continue
                d = va.get('d', 8.0)+u*(vb.get('d', 8.0)-va.get('d', 8.0))
                out[f] = {'state': 'visible', 'x': round(s2[0], 1), 'y': round(s2[1], 1), 'd': round(d, 1), 'src': 'eye-between'}
                count['between'] += 1
    return out, count


def verify(labels, w, out, half=24, z=4, cols=5):
    fr = window_frames(labels, w)
    imgs = bf.read_frames(labels['videoPath'], fr)
    marks = [(f, labels['frames'][str(f)]) for f in fr]
    known = [(f, v) for f, v in marks if 'x' in v]
    tiles = []
    for f, v in marks:
        if 'x' in v:
            x, y = v['x'], v['y']
        elif known:
            x, y = min(known, key=lambda t: abs(t[0]-f))[1]['x'], min(known, key=lambda t: abs(t[0]-f))[1]['y']
        else:
            x, y = labels['width']/2, labels['height']/2
        S = np.array([[z, 0, z*(half-x)], [0, z, z*(half-y)]], np.float64)
        crop = cv2.warpAffine(imgs[f], S, (2*half*z, 2*half*z), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
        c = half*z
        if 'x' in v:
            col = (0, 0, 255) if v['state'] == 'visible' else (255, 128, 0)
            for p0, p1 in (((c, 0), (c, 14)), ((c, 2*c-14), (c, 2*c)), ((0, c), (14, c)), ((2*c-14, c), (2*c, c))):
                cv2.line(crop, p0, p1, col, 1)
        txt = f"f{f} {v['state']}" + (f" d{v['d']:g}" if 'd' in v else '')
        cv2.rectangle(crop, (0, 2*c-15), (len(txt)*7+4, 2*c), (0, 0, 0), -1)
        cv2.putText(crop, txt, (2, 2*c-4), cv2.FONT_HERSHEY_SIMPLEX, .38, (0, 255, 255), 1)
        tiles.append(np.pad(crop, ((2, 2), (2, 2), (0, 0)), constant_values=255))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i:i+cols]) for i in range(0, len(tiles), cols)]))
    return len(marks)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('init')
    i.add_argument('labels'), i.add_argument('video'), i.add_argument('run'), i.add_argument('--windows', required=True)
    i.add_argument('--step', type=int, default=6), i.add_argument('--key', required=True), i.add_argument('--split', default='test')
    o = sub.add_parser('overview')
    o.add_argument('labels'), o.add_argument('w', type=int), o.add_argument('out')
    z = sub.add_parser('zoom')
    z.add_argument('labels'), z.add_argument('frame', type=int), z.add_argument('cx', type=float), z.add_argument('cy', type=float), z.add_argument('out')
    z.add_argument('--half', default='160x96'), z.add_argument('--zoom', type=int, default=3)
    s = sub.add_parser('strip')
    s.add_argument('labels'), s.add_argument('w', type=int), s.add_argument('cx', type=float), s.add_argument('cy', type=float), s.add_argument('out')
    s.add_argument('--ref', type=int), s.add_argument('--half', default='110x70'), s.add_argument('--zoom', type=int, default=2), s.add_argument('--frames')
    m = sub.add_parser('mark')
    m.add_argument('labels'), m.add_argument('frame', type=int), m.add_argument('state', choices=['visible', 'hidden', 'out', 'unsure'])
    m.add_argument('xyd', nargs='*', type=float)
    m.add_argument('--raw', action='store_true', help='keep X Y exactly as given (no snap to the nearest bright blob)')
    v = sub.add_parser('verify')
    v.add_argument('labels'), v.add_argument('w', type=int), v.add_argument('out')
    n = sub.add_parser('nudge')
    n.add_argument('labels'), n.add_argument('frame', type=int), n.add_argument('dx', type=float), n.add_argument('dy', type=float)
    t = sub.add_parser('status')
    t.add_argument('labels')
    de = sub.add_parser('densify')
    de.add_argument('labels'), de.add_argument('out'), de.add_argument('--reach', type=float, default=5.0)
    de.add_argument('--shift', type=float, default=None, help='drop a between frame whose blob is farther than this from the straight-line place')
    a = ap.parse_args(argv)
    if a.cmd == 'init':
        print(init(a.labels, a.video, a.run, json.loads(Path(a.windows).read_text(encoding='utf-8')), a.step, a.key, a.split), 'frames to label')
        return
    labels = _load(a.labels)
    if a.cmd == 'overview':
        print('frames shown (top to bottom):', overview(labels, a.w, a.out), '| labelled frames of the window:', window_frames(labels, a.w))
    elif a.cmd == 'zoom':
        hw, hh = (int(x) for x in a.half.split('x'))
        print('top-left source px:', zoom(labels, a.frame, a.cx, a.cy, a.out, (hw, hh), a.zoom))
    elif a.cmd == 'strip':
        hw, hh = (int(x) for x in a.half.split('x'))
        print(f'tiles row by row, {3} to a row; each shows source px x0..x1, y0..y1 ({a.zoom} picture px per source px):')
        for f, x0, y0, x1, y1 in strip(labels, a.w, a.cx, a.cy, a.out, a.ref, (hw, hh), a.zoom, [int(x) for x in a.frames.split(',')] if a.frames else None):
            print(f'  f{f}: x {x0}..{x1}, y {y0}..{y1}')
    elif a.cmd == 'mark':
        if str(a.frame) not in labels['frames']:
            raise SystemExit(f'frame {a.frame} is not one of the frames to label')
        mark = {'state': a.state, 'src': 'eye'}
        if a.state == 'visible':
            if len(a.xyd) < 2:
                raise SystemExit('visible needs X Y [D]')
            mark.update(x=round(a.xyd[0], 1), y=round(a.xyd[1], 1), d=round(a.xyd[2], 1) if len(a.xyd) > 2 else 8.0)
            if not a.raw:
                s2 = snap(bf.read_frames(labels['videoPath'], [a.frame])[a.frame], a.xyd[0], a.xyd[1])
                if s2 is None:
                    print('  no compact bright blob within 11 px: the mark is kept as given (check it on the verify crop)')
                else:
                    mark.update(x=round(s2[0], 1), y=round(s2[1], 1), snapped=round(s2[3], 1))
                    if len(a.xyd) < 3:
                        mark['d'] = round(s2[2], 1)
                    print(f'  snapped {s2[3]:.1f} px to the bright blob at {s2[0]:.1f}, {s2[1]:.1f} (about {s2[2]:.0f} px across)')
        elif a.state == 'hidden' and len(a.xyd) >= 2:
            mark.update(x=round(a.xyd[0], 1), y=round(a.xyd[1], 1))
        labels['frames'][str(a.frame)] = mark
        _save(a.labels, labels)
        print('ok', a.frame, mark)
    elif a.cmd == 'verify':
        print(verify(labels, a.w, a.out), 'tiles, row by row:', window_frames(labels, a.w))
    elif a.cmd == 'nudge':
        v2 = labels['frames'][str(a.frame)]
        if 'x' not in v2:
            raise SystemExit('that frame has no position')
        v2['x'], v2['y'] = round(v2['x']+a.dx, 1), round(v2['y']+a.dy, 1)
        _save(a.labels, labels)
        print('ok', a.frame, v2)
    elif a.cmd == 'densify':
        frames, count = densify(labels, a.reach, a.shift)
        out = Path(a.out)
        data = json.loads(out.read_text(encoding='utf-8')) if out.exists() else {
            'video': labels['video'], 'fps': labels['fps'], 'width': labels['width'], 'height': labels['height'], 'split': 'train', 'frames': {},
            'note': 'Training labels by eye (tools/ballnet_eye.py): marks every few frames and the frames between two visible marks where a bright blob lies on the line between them.'}
        data['frames'].update({str(f): v for f, v in frames.items()})
        out.write_text(json.dumps(data, indent=0, sort_keys=True), encoding='utf-8')
        print(count, '| labels in the file:', len(data['frames']))
    elif a.cmd == 'status':
        count = {}
        for v2 in labels['frames'].values():
            count[v2['state']] = count.get(v2['state'], 0)+1
        print(count, '| windows:', len(labels['windows']))


if __name__ == '__main__':
    main()
