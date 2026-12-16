"""BallNet: a network whose only job is finding the ball.

Why this shape (the research, 2026-11-09; references in tools/annotations/ball/README.md):
  - Small, fast balls are found far better by a heatmap network that looks at several frames at once (TrackNet,
    WASB-SBDT: F1 88 at 4 px on fixed full-HD soccer; box detectors such as YOLO fall apart below ~10 px: shuttlecock
    YOLOv7 F1 68 vs TrackNetV2 97). Veo's own patent (US20200404174A1) uses the same idea: a per-pixel ball probability
    from 11 neighbouring frames.
  - Our footage pans and zooms (the Veo follow-cam is a virtual camera cut from a fixed panorama), so the neighbouring
    frames are first carried into the current frame's pixels with the camera motion the pipeline already estimates
    (registration 'M' per frame). Then a still thing (a penalty spot, an arc tip, a speck on the turf, a light on the
    stand, a spare ball) is identical in every input frame and a ball in play is not.
  - Resolution matters most for tiny balls (WASB: stem stride 4 -> 2 -> 1, F1 81.7 -> 86.4 -> 88.3), so the network
    starts at full resolution and outputs its heatmap at stride 2 (a 4 px ball is a 2 px blob).

Input: FRAMES consecutive frames (offsets OFFSETS around the frame of interest, default -4, -2, 0, +2, +4), each carried
into the middle frame's pixels, RGB in [0, 1], stacked as 3*FRAMES channels. The offsets count frames of 25-30 fps video
(all training footage was 25 or 29.97/30 fps); at a higher frame rate each offset is stretched by frame_step(fps)
frames (2 at 50 or 59.94 fps), so that the input spans the same time it did in training (+-0.13 to 0.16 s). Output: one logit map at stride 2; the
ball is a peak (sigmoid of the logit = how sure it is that the ball is visible there).
Plain PyTorch, no compiled engines (portable to cloud GPUs)."""
import math
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

OFFSETS = (-4, -2, 0, 2, 4)
REFERENCE_FPS = 25.0   # the frame rate the offsets mean (training footage: 25 and 29.97/30 fps)
STRIDE = 2
WIDTHS = (32, 64, 128, 192)


def frame_step(fps):
    """How many source frames one unit of OFFSETS spans in video of this frame rate: round(fps / REFERENCE_FPS), at
    least 1 (1 up to 37 fps, 2 at 50 and 59.94 fps, 5 at 120 fps). 1 when the frame rate is unknown."""
    try:
        fps = float(fps)
    except (TypeError, ValueError):
        return 1
    if not math.isfinite(fps) or fps <= 0:
        return 1
    return max(1, int(round(fps/REFERENCE_FPS)))


def _cbr(i, o, s=1):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class BallNet(nn.Module):
    """U-Net: a full-resolution first layer, an encoder to stride 16, a decoder back to stride 2."""

    def __init__(self, frames=len(OFFSETS), widths=WIDTHS):
        super().__init__()
        c0, c1, c2, c3 = widths
        cin = 3*frames
        self.frames = frames
        self.full = _cbr(cin, 24)                                       # s1: the tiny ball's own pixels
        self.stem = nn.Sequential(_cbr(24, c0, 2), _cbr(c0, c0))        # s2
        self.e1 = nn.Sequential(_cbr(c0, c1, 2), _cbr(c1, c1))          # s4
        self.e2 = nn.Sequential(_cbr(c1, c2, 2), _cbr(c2, c2), _cbr(c2, c2))     # s8
        self.e3 = nn.Sequential(_cbr(c2, c3, 2), _cbr(c3, c3), _cbr(c3, c3))     # s16: context (a player, the turf)
        self.d2 = nn.Sequential(_cbr(c3+c2, c2), _cbr(c2, c2))
        self.d1 = nn.Sequential(_cbr(c2+c1, c1), _cbr(c1, c1))
        self.d0 = nn.Sequential(_cbr(c1+c0, c0), _cbr(c0, c0))
        self.head = nn.Conv2d(c0, 1, 1)
        nn.init.constant_(self.head.bias, -4.6)                         # start at p ~ .01 everywhere (focal-loss practice)

    def forward(self, x):
        s2 = self.stem(self.full(x))
        s4 = self.e1(s2)
        s8 = self.e2(s4)
        s16 = self.e3(s8)
        up = lambda t, ref: F.interpolate(t, size=ref.shape[-2:], mode='bilinear', align_corners=False)
        d = self.d2(torch.cat([up(s16, s8), s8], 1))
        d = self.d1(torch.cat([up(d, s4), s4], 1))
        d = self.d0(torch.cat([up(d, s2), s2], 1))
        return self.head(d)


def focal_loss(logits, target, mask=None, alpha=2.0, beta=4.0):
    """CenterNet's penalty-reduced focal loss: target 1 at the ball's peak cell, a Gaussian bump around it (negatives
    near the ball count less), `mask` (0/1) restricts the loss to the cells that are known (a hard-negative crop is only
    known to be 'no ball' near its centre). Normalised by the number of balls (at least 1)."""
    p = torch.sigmoid(logits.float()).clamp(1e-4, 1-1e-4)
    pos = target.eq(1).float()
    neg = 1.0-pos
    pos_loss = -torch.log(p)*(1-p)**alpha*pos
    neg_loss = -torch.log(1-p)*p**alpha*(1-target)**beta*neg
    if mask is not None:
        pos_loss, neg_loss = pos_loss*mask, neg_loss*mask
    n = pos.sum().clamp(min=1.0)
    return (pos_loss.sum()+neg_loss.sum())/n


def gaussian_target(h, w, points, stride=STRIDE):
    """Heatmap target (h, w) at `stride` for ball centres [(x, y, d)] in input pixels: a Gaussian with sigma from the
    ball's size, exactly 1 at the nearest cell."""
    t = np.zeros((h, w), np.float32)
    ys, xs = np.mgrid[0:h, 0:w]
    for x, y, d in points:
        u, v = x/stride-.5, y/stride-.5
        if not (-2 <= u < w+2 and -2 <= v < h+2):
            continue
        sigma = float(np.clip(d/stride/2.5, 1.0, 2.5))
        g = np.exp(-((xs-u)**2+(ys-v)**2)/(2*sigma**2))
        t = np.maximum(t, g)
        iu, iv = int(round(u)), int(round(v))
        if 0 <= iu < w and 0 <= iv < h:
            t[iv, iu] = 1.0
    return t


def peaks(logits, k=10, floor=.05, stride=STRIDE):
    """Top-k local maxima of the sigmoid map above `floor`: [(x, y, score)] in input pixels, sub-cell positions from the
    3x3 weighted centroid. logits: (H, W) tensor or array."""
    prob = torch.sigmoid(torch.as_tensor(logits).float())
    if prob.dim() == 2:
        prob = prob[None, None]
    pooled = F.max_pool2d(prob, 3, 1, 1)
    keep = (prob == pooled) & (prob >= floor)
    scores = prob[keep]
    if scores.numel() == 0:
        return []
    idx = torch.nonzero(keep[0, 0], as_tuple=False)
    order = torch.argsort(scores, descending=True)[:4*k]
    pm = prob[0, 0].cpu().numpy()
    H, W = pm.shape
    out, taken = [], []
    for j in order.tolist():
        v, u = idx[j].tolist()
        if any(abs(v-tv) <= 2 and abs(u-tu) <= 2 for tv, tu in taken):
            continue   # a plateau (equal neighbouring cells) or a shoulder of a stronger peak: the same object
        if len(out) == k:
            break
        taken.append((v, u))
        v0, v1, u0, u1 = max(0, v-1), min(H, v+2), max(0, u-1), min(W, u+2)
        win = pm[v0:v1, u0:u1]
        yy, xx = np.mgrid[v0:v1, u0:u1]
        sw = float(win.sum())
        cu, cv = (float((xx*win).sum()/sw), float((yy*win).sum()/sw)) if sw > 0 else (float(u), float(v))
        out.append(((cu+.5)*stride, (cv+.5)*stride, float(pm[v, u])))
    return out


def stack(frames, transforms, size=None):
    """The network input for one frame: `frames` [BGR uint8 per offset], `transforms` [3x3 or None per offset] carrying
    each into the middle frame's pixels (None = the middle frame itself). Returns float32 (3*n, H, W) RGB in [0, 1],
    padded to a multiple of 16."""
    h, w = frames[len(frames)//2].shape[:2]
    chans = []
    for img, T in zip(frames, transforms):
        if T is not None:
            img = cv2.warpPerspective(img, np.asarray(T, np.float64), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        chans.append(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    x = np.concatenate(chans, axis=2).astype(np.float32)/255.0
    H, W = int(math.ceil(h/16)*16), int(math.ceil(w/16)*16)
    if (H, W) != (h, w):
        x = np.pad(x, ((0, H-h), (0, W-w), (0, 0)), mode='edge')
    return np.ascontiguousarray(x.transpose(2, 0, 1))


def fuse_peaks(lists, px=4.0, floor=.02, k=10):
    """Several models' peaks of one frame fused: the union of their places (a place within `px` of one already taken is
    the same), each scored by the MEAN of the models' scores there (a model with no peak within `px` counts `floor`, the
    lowest score a peak is kept at) and placed at the mean of the models' peaks there; best first, at most k.
    Validated against single models on the by-eye validation sets (2026-11-10): v3 + v5a fused this way showed the ball
    on 325 of 358 visible frames, 22 elsewhere; v5a alone 313 / 40, v3 alone 288 / 25."""
    pts = []
    for pk in lists:
        for x, y, p in pk:
            if not any(math.hypot(x-q[0], y-q[1]) <= px for q in pts):
                pts.append((x, y))
    out = []
    for x, y in pts:
        scores, xs, ys = [], [], []
        for pk in lists:
            near = [q for q in pk if math.hypot(q[0]-x, q[1]-y) <= px]
            if near:
                best = max(near, key=lambda q: q[2])
                scores.append(best[2])
                xs.append(best[0])
                ys.append(best[1])
            else:
                scores.append(floor)
        out.append((sum(xs)/len(xs), sum(ys)/len(ys), sum(scores)/len(scores)))
    out.sort(key=lambda q: -q[2])
    return out[:k]


class BallEnsemble(nn.Module):
    """Several trained BallNets that see the same input; `each(x)` gives every member's logits (the runner fuses their
    peaks with fuse_peaks), forward(x) the logit of the members' mean probability (for tools that want one map)."""

    def __init__(self, members, fusion=None):
        super().__init__()
        self.members = nn.ModuleList(members)
        self.fusion = dict(fusion or {})
        self.frames = members[0].frames

    def each(self, x):
        return [m(x) for m in self.members]

    def forward(self, x):
        p = torch.stack([torch.sigmoid(m(x).float()) for m in self.members]).mean(0).clamp(1e-6, 1-1e-6)
        return torch.log(p/(1-p))


def _one(ck):
    net = BallNet(frames=len(ck['offsets']), widths=tuple(ck['widths']))
    net.load_state_dict(ck['model'])
    net.offsets = tuple(ck['offsets'])
    net.version = ck.get('version')            # the name it was trained under (tools/ballnet_train.py --out .../<name>)
    return net


def save_ensemble(paths, out, version=None, fusion=None):
    """One checkpoint holding the BallNets of `paths` (same frame offsets), fused at run time (fuse_peaks)."""
    cks = [torch.load(p, map_location='cpu', weights_only=False) for p in paths]
    if len({tuple(c['offsets']) for c in cks}) != 1:
        raise ValueError('the members must see the same frames (offsets)')
    names = [c.get('version') or Path(p).parent.name for c, p in zip(cks, paths)]
    for c, name in zip(cks, names):
        c['version'] = name
    data = {'members': cks, 'offsets': cks[0]['offsets'], 'fusion': dict(fusion or {'rule': 'peak-mean', 'px': 4.0}),
            'version': version or '+'.join(names)}
    torch.save(data, out)
    return data['version']


def load(path, device='cuda'):
    """A trained BallNet (or an ensemble of them, save_ensemble) from a checkpoint (tools/ballnet_train.py), in eval mode."""
    ck = torch.load(path, map_location='cpu', weights_only=False)
    if 'members' in ck:
        net = BallEnsemble([_one(c) for c in ck['members']], ck.get('fusion'))
        net.offsets = tuple(ck['offsets'])
        net.version = ck.get('version')
        return net.to(device).eval()
    return _one(ck).to(device).eval()
