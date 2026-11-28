"""By-eye truth for player detection and tracking: every person on the pitch marked in pairs of frames a few seconds
apart, and who is who between the two frames of a pair. No model output is shown.

    python tools/players_eye.py init   LABELS.json VIDEO --pairs A:B[,A:B ...] --key KEY
    python tools/players_eye.py view   LABELS.json FRAME OUT.jpg                the frame at half size, a grid labelled in
                                                                              source px, the marks so far numbered
    python tools/players_eye.py zoom   LABELS.json FRAME CX CY OUT.png [--half 240x135] [--zoom 3]
    python tools/players_eye.py mark   LABELS.json FRAME X Y KIND [SHIRT]     X Y: the point between the person's feet
                                                                              (source px); KIND player|keeper|referee;
                                                                              SHIRT: the shirt colour in one word
    python tools/players_eye.py move   LABELS.json FRAME N X Y
    python tools/players_eye.py unmark LABELS.json FRAME N
    python tools/players_eye.py done   LABELS.json FRAME                      every person on the pitch is marked
    python tools/players_eye.py pair   LABELS.json P OUT.jpg                  the two frames of pair P, marks numbered
    python tools/players_eye.py link   LABELS.json P N M                      mark N of the first frame is mark M of the
                                                                              second ('-': not in the second frame)
    python tools/players_eye.py status LABELS.json

Who is marked: everyone on the field of play or on its lines - players, goalkeepers, the referee, the assistant
referees on the touchlines. Not spectators, coaches, substitutes or ball kids off the field. Marks are numbered from 0 in
the order they were made (unmark renumbers the later ones)."""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import ballnet_frames as bf   # noqa: E402

KINDS = ('player', 'keeper', 'referee')
COLOURS = {'player': (0, 255, 255), 'keeper': (255, 0, 255), 'referee': (0, 128, 255)}


def _load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _save(path, labels):
    Path(path).write_text(json.dumps(labels, indent=0, sort_keys=True), encoding='utf-8')


def _grid(img, x0=0, y0=0, z=1.0, step=120, label_every=240):
    h, w = img.shape[:2]
    first = (-x0) % step
    for g in np.arange(first, w/z+1, step):
        sx = int(round(x0+g))
        X = int(g*z)
        cv2.line(img, (X, 0), (X, 14 if sx % label_every else 26), (0, 255, 255), 2)
        if sx % label_every == 0:
            cv2.putText(img, str(sx), (X+3, 44), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 255, 255), 2)
    first = (-y0) % step
    for g in np.arange(first, h/z+1, step):
        sy = int(round(y0+g))
        Y = int(g*z)
        cv2.line(img, (0, Y), (14 if sy % label_every else 26, Y), (0, 255, 255), 2)
        if sy % label_every == 0 and Y > 50:
            cv2.putText(img, str(sy), (30, Y+8), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 255, 255), 2)
    return img


def _draw_marks(img, marks, x0=0, y0=0, z=1.0, scale_text=.6):
    for n, m in enumerate(marks):
        X, Y = int((m['x']-x0)*z), int((m['y']-y0)*z)
        col = COLOURS.get(m['kind'], (0, 255, 0))
        cv2.circle(img, (X, Y), max(4, int(5*z)), col, 2)
        cv2.putText(img, str(n), (X+6, Y-6), cv2.FONT_HERSHEY_SIMPLEX, scale_text, (0, 0, 0), 4)
        cv2.putText(img, str(n), (X+6, Y-6), cv2.FONT_HERSHEY_SIMPLEX, scale_text, col, 2)
    return img


def init(path, video, pairs, key):
    cap = cv2.VideoCapture(str(video))
    fps, W, H = float(cap.get(cv2.CAP_PROP_FPS)), int(cap.get(3)), int(cap.get(4))
    cap.release()
    labels = {'video': key, 'videoPath': str(video), 'fps': fps, 'width': W, 'height': H, 'pairs': [list(p) for p in pairs],
              'frames': {str(f): {'marks': [], 'done': False} for p in pairs for f in p}, 'links': {str(k): {} for k in range(len(pairs))},
              'note': 'By-eye truth (tools/players_eye.py): every person on the field marked between the feet; who is who within each pair. No model output shown.'}
    _save(path, labels)
    return len(labels['frames'])


def view(labels, frame, out):
    img = bf.read_frames(labels['videoPath'], [frame])[frame].copy()
    img = _draw_marks(_grid(img), labels['frames'][str(frame)]['marks'], scale_text=.9)
    small = cv2.resize(img, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
    cv2.putText(small, f'frame {frame}', (small.shape[1]-210, small.shape[0]-14), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 0, 255), 2)
    cv2.imwrite(str(out), small, [cv2.IMWRITE_JPEG_QUALITY, 90])


def zoom(labels, frame, cx, cy, out, half=(240, 135), z=3):
    W, H = labels['width'], labels['height']
    hw, hh = half
    x0, y0 = int(np.clip(cx-hw, 0, W-2*hw)), int(np.clip(cy-hh, 0, H-2*hh))
    img = bf.read_frames(labels['videoPath'], [frame])[frame]
    crop = cv2.resize(img[y0:y0+2*hh, x0:x0+2*hw], (2*hw*z, 2*hh*z), interpolation=cv2.INTER_CUBIC)
    crop = _grid(crop, x0, y0, z, step=16, label_every=64)
    crop = _draw_marks(crop, labels['frames'][str(frame)]['marks'], x0, y0, z)
    cv2.putText(crop, f'f{frame}', (crop.shape[1]-110, crop.shape[0]-10), cv2.FONT_HERSHEY_SIMPLEX, .7, (0, 0, 255), 2)
    cv2.imwrite(str(out), crop)
    return x0, y0


def pair_view(labels, p, out):
    a, b = labels['pairs'][p]
    imgs = bf.read_frames(labels['videoPath'], [a, b])
    tiles = []
    for f in (a, b):
        img = _draw_marks(imgs[f].copy(), labels['frames'][str(f)]['marks'], scale_text=1.0)
        img = cv2.resize(img, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        cv2.putText(img, f'frame {f}', (10, 30), cv2.FONT_HERSHEY_SIMPLEX, .9, (0, 0, 255), 2)
        tiles.append(img)
    cv2.imwrite(str(out), np.vstack([tiles[0], np.full((6, tiles[0].shape[1], 3), 255, np.uint8), tiles[1]]), [cv2.IMWRITE_JPEG_QUALITY, 90])


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    i = sub.add_parser('init')
    i.add_argument('labels'), i.add_argument('video'), i.add_argument('--pairs', required=True), i.add_argument('--key', required=True)
    v = sub.add_parser('view')
    v.add_argument('labels'), v.add_argument('frame', type=int), v.add_argument('out')
    z = sub.add_parser('zoom')
    z.add_argument('labels'), z.add_argument('frame', type=int), z.add_argument('cx', type=float), z.add_argument('cy', type=float), z.add_argument('out')
    z.add_argument('--half', default='240x135'), z.add_argument('--zoom', type=int, default=3)
    m = sub.add_parser('mark')
    m.add_argument('labels'), m.add_argument('frame', type=int), m.add_argument('x', type=float), m.add_argument('y', type=float)
    m.add_argument('kind', choices=KINDS), m.add_argument('shirt', nargs='?')
    mv = sub.add_parser('move')
    mv.add_argument('labels'), mv.add_argument('frame', type=int), mv.add_argument('n', type=int), mv.add_argument('x', type=float), mv.add_argument('y', type=float)
    u = sub.add_parser('unmark')
    u.add_argument('labels'), u.add_argument('frame', type=int), u.add_argument('n', type=int)
    d = sub.add_parser('done')
    d.add_argument('labels'), d.add_argument('frame', type=int)
    pv = sub.add_parser('pair')
    pv.add_argument('labels'), pv.add_argument('p', type=int), pv.add_argument('out')
    lk = sub.add_parser('link')
    lk.add_argument('labels'), lk.add_argument('p', type=int), lk.add_argument('n', type=int), lk.add_argument('m')
    st = sub.add_parser('status')
    st.add_argument('labels')
    a = ap.parse_args(argv)
    if a.cmd == 'init':
        pairs = [tuple(int(x) for x in s.split(':')) for s in a.pairs.split(',')]
        print(init(a.labels, a.video, pairs, a.key), 'frames to mark')
        return
    labels = _load(a.labels)
    if a.cmd == 'view':
        view(labels, a.frame, a.out)
        print('half size: picture px = source px / 2;', len(labels['frames'][str(a.frame)]['marks']), 'marks so far')
    elif a.cmd == 'zoom':
        hw, hh = (int(x) for x in a.half.split('x'))
        print('top-left source px:', zoom(labels, a.frame, a.cx, a.cy, a.out, (hw, hh), a.zoom), f'({a.zoom} picture px per source px)')
    elif a.cmd in ('mark', 'move', 'unmark', 'done'):
        fr = labels['frames'].get(str(a.frame))
        if fr is None:
            raise SystemExit(f'frame {a.frame} is not one of the frames to mark')
        if a.cmd == 'mark':
            fr['marks'].append({'x': round(a.x, 1), 'y': round(a.y, 1), 'kind': a.kind, 'shirt': a.shirt})
            print('ok: mark', len(fr['marks'])-1)
        elif a.cmd == 'move':
            fr['marks'][a.n].update(x=round(a.x, 1), y=round(a.y, 1))
            print('ok')
        elif a.cmd == 'unmark':
            fr['marks'].pop(a.n)
            for p, (fa, fb) in enumerate(labels['pairs']):   # links that used the removed or renumbered marks
                L = labels['links'][str(p)]
                if a.frame == fa:
                    labels['links'][str(p)] = {str(int(k)-(int(k) > a.n)): v for k, v in L.items() if int(k) != a.n}
                elif a.frame == fb:
                    labels['links'][str(p)] = {k: (v if v == '-' or int(v) < a.n else (str(int(v)-1) if int(v) > a.n else '-')) for k, v in L.items()}
            print('ok; later marks renumbered')
        else:
            fr['done'] = True
            print('ok', len(fr['marks']), 'marks')
        _save(a.labels, labels)
    elif a.cmd == 'pair':
        pair_view(labels, a.p, a.out)
        fa, fb = labels['pairs'][a.p]
        print(f'top: frame {fa} ({len(labels["frames"][str(fa)]["marks"])} marks), bottom: frame {fb} ({len(labels["frames"][str(fb)]["marks"])} marks); half size')
    elif a.cmd == 'link':
        fa, fb = labels['pairs'][a.p]
        if not 0 <= a.n < len(labels['frames'][str(fa)]['marks']):
            raise SystemExit('no such mark in the first frame')
        if a.m != '-' and not 0 <= int(a.m) < len(labels['frames'][str(fb)]['marks']):
            raise SystemExit('no such mark in the second frame')
        labels['links'][str(a.p)][str(a.n)] = a.m
        _save(a.labels, labels)
        print('ok')
    elif a.cmd == 'status':
        for p, (fa, fb) in enumerate(labels['pairs']):
            A, B = labels['frames'][str(fa)], labels['frames'][str(fb)]
            print(f'pair {p}: frame {fa} {len(A["marks"])} marks{" done" if A["done"] else ""}; frame {fb} {len(B["marks"])} marks{" done" if B["done"] else ""}; '
                  f'links {len(labels["links"][str(p)])}/{len(A["marks"])}')


if __name__ == '__main__':
    main()
