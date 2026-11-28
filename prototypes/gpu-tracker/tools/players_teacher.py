"""A second opinion on who is in a frame: YOLOX-Tiny (the official COCO model the web app ships, Apache 2.0:
public/models/yolox-tiny.onnx) run over overlapping tiles of the frame. A general person detector sees large, close
players that the football detector (trained on broadcast views, where players are small) misses on amateur cameras.

    yolox_people(img) -> [(x0, y0, x1, y1, score)] in source pixels (person class, after non-maximum suppression)

Preprocessing as lib/detection-core.ts: a tile letterboxed into 416 x 416 at the top left (grey 114), BGR, raw 0-255,
channel first; the output (1, 3549, 85) decoded on the stride 8 / 16 / 32 grids (scores already sigmoid'ed)."""
from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parents[3]/'public'/'models'/'yolox-tiny.onnx'
INPUT = 416
_SESSION = None


def session():
    global _SESSION
    if _SESSION is None:
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        _SESSION = ort.InferenceSession(str(MODEL), opts, providers=['CPUExecutionProvider'])
    return _SESSION


def _grids():
    out = []
    for stride in (8, 16, 32):
        n = INPUT//stride
        gy, gx = np.mgrid[0:n, 0:n]
        out.append(np.stack([gx.ravel(), gy.ravel(), np.full(n*n, stride)], 1))
    return np.concatenate(out).astype(np.float32)


GRID = _grids()


def detect_tile(tile, min_score=.3):
    h, w = tile.shape[:2]
    r = min(INPUT/w, INPUT/h)
    canvas = np.full((INPUT, INPUT, 3), 114, np.uint8)
    canvas[:int(h*r), :int(w*r)] = cv2.resize(tile, (int(w*r), int(h*r)), interpolation=cv2.INTER_LINEAR)
    x = canvas.transpose(2, 0, 1)[None].astype(np.float32)
    out = session().run(None, {session().get_inputs()[0].name: x})[0][0]
    score = out[:, 4]*out[:, 5]                       # objectness x person
    keep = score >= min_score
    o, g, s = out[keep], GRID[keep], score[keep]
    cx = (o[:, 0]+g[:, 0])*g[:, 2]/r
    cy = (o[:, 1]+g[:, 1])*g[:, 2]/r
    bw = np.exp(o[:, 2])*g[:, 2]/r
    bh = np.exp(o[:, 3])*g[:, 2]/r
    return np.stack([cx-bw/2, cy-bh/2, cx+bw/2, cy+bh/2, s], 1)


def nms(boxes, iou=.5):
    if not len(boxes):
        return boxes
    idx = cv2.dnn.NMSBoxes([[float(b[0]), float(b[1]), float(b[2]-b[0]), float(b[3]-b[1])] for b in boxes],
                           [float(b[4]) for b in boxes], 0.0, iou)
    idx = np.array(idx).ravel() if len(idx) else np.array([], int)
    return boxes[idx]


def yolox_people(img, tile=640, overlap=.25, min_score=.3):
    """Person boxes over overlapping tile x tile crops of the frame (and the whole frame once, for the very largest)."""
    H, W = img.shape[:2]
    step = int(tile*(1-overlap))
    xs = list(range(0, max(1, W-tile)+1, step))
    ys = list(range(0, max(1, H-tile)+1, step))
    if xs[-1]+tile < W:
        xs.append(W-tile)
    if ys[-1]+tile < H:
        ys.append(H-tile)
    found = [detect_tile(img, min_score)]
    for y in ys:
        for x in xs:
            b = detect_tile(img[y:y+tile, x:x+tile], min_score)
            b[:, [0, 2]] += x
            b[:, [1, 3]] += y
            # a box cut by the tile's inner edge is the tile's guess at a person it only partly sees: dropped
            cut = ((b[:, 0] < x+2) & (x > 0)) | ((b[:, 2] > x+tile-2) & (x+tile < W)) | ((b[:, 1] < y+2) & (y > 0)) | ((b[:, 3] > y+tile-2) & (y+tile < H))
            found.append(b[~cut])
    allb = np.concatenate(found)
    return nms(allb)
