"""BallNet over a stretch of video, fast: frames read once in order, neighbours carried into each frame on the GPU.

BallRunner(model).run(video, first, last, motion) -> {frame: [(x, y, score), ...]} for every frame first..last.
An ensemble checkpoint (soccer/ballnet.save_ensemble) runs every member on the same input and fuses their peaks.
`motion(source, target)` returns the 3x3 transform taking pixels of frame `source` into frame `target` (or None: the
neighbour is used as it is, as at a cut or the very first frames). The network's frame offsets are stretched by
ballnet.frame_step of the video's frame rate (2 at 50/59.94 fps: the input spans the time it spanned in training);
`step` forces a stretch (1: the offsets as frames, whatever the frame rate). The warp is the same as cv2.warpPerspective with
INTER_LINEAR and BORDER_REPLICATE (what training used), done with torch.grid_sample on pixel centres."""
from collections import deque

import cv2
import numpy as np
import torch
import torch.nn.functional as F

from . import ballnet as bn


class BallRunner:
    # batch 1: measured on an RTX 5080 with the v3+v5a ensemble (300 full-HD frames): batch 6 21.3 ms a frame and 5.4 GB
    # of GPU memory reserved, batch 1 19.8 ms and 1.1 GB: a full-HD frame fills the GPU alone, and a full match runs
    # several of these jobs side by side next to the tracker's detectors.
    def __init__(self, model_path, device='cuda', batch=1, k=10, floor=.02, step=None):
        self.net = bn.load(model_path, device).to(memory_format=torch.channels_last)
        self.offsets = tuple(self.net.offsets)
        self.step = step          # None: from each video's frame rate (ballnet.frame_step)
        self.last_step = None     # the stretch the last run used
        self.version = getattr(self.net, 'version', None)
        self.device = device
        self.batch = batch
        self.k, self.floor = k, floor
        self._grid = None

    def _pixel_grid(self, h, w):
        if self._grid is None or self._grid.shape[:2] != (h, w):
            ys, xs = torch.meshgrid(torch.arange(h, device=self.device, dtype=torch.float32),
                                    torch.arange(w, device=self.device, dtype=torch.float32), indexing='ij')
            self._grid = torch.stack([xs, ys, torch.ones_like(xs)], -1)   # (h, w, 3) pixel coordinates
        return self._grid

    def _warp(self, img, T, h, w):
        """img: (3, h, w) float on the device; T: 3x3 source->target. Returns img carried into the target pixels."""
        Tinv = torch.as_tensor(np.linalg.inv(np.asarray(T, np.float64)), dtype=torch.float32, device=self.device)
        p = self._pixel_grid(h, w) @ Tinv.T
        q = p[..., :2]/p[..., 2:3]
        gx = q[..., 0]/(w-1)*2-1
        gy = q[..., 1]/(h-1)*2-1
        grid = torch.stack([gx, gy], -1)[None]
        return F.grid_sample(img[None], grid, mode='bilinear', padding_mode='border', align_corners=True)[0]

    def run(self, video, first, last, motion, progress=None):
        cap = cv2.VideoCapture(str(video))
        step = int(self.step) if self.step else bn.frame_step(cap.get(cv2.CAP_PROP_FPS))
        self.last_step = step
        offsets = tuple(o*step for o in self.offsets)
        lo, hi = min(offsets), max(offsets)
        start = max(0, first+lo)
        cap.set(cv2.CAP_PROP_POS_FRAMES, start)
        frames = {}       # index -> (3, h, w) float tensor on the device, RGB in [0, 1]
        out = {}
        state = {'next': start, 'ended': False, 'H': None, 'W': None}

        def read_until(i):
            while not state['ended'] and state['next'] <= i:
                ok, img = cap.read()
                if not ok:
                    state['ended'] = True
                    break
                if state['H'] is None:
                    state['H'], state['W'] = img.shape[:2]
                frames[state['next']] = torch.from_numpy(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).to(self.device).permute(2, 0, 1).float()/255.0
                state['next'] += 1

        def infer(targets):
            H, W = state['H'], state['W']
            xs = []
            for t in targets:
                chans = []
                for o in offsets:
                    g = t+o
                    if g not in frames:
                        g = min(frames, key=lambda k: abs(k-g))   # past the video's ends: the nearest frame
                    T = None if g == t else motion(g, t)
                    chans.append(frames[g] if T is None else self._warp(frames[g], T, H, W))
                xs.append(torch.cat(chans, 0))
            x = torch.stack(xs)
            Hp, Wp = (H+15)//16*16, (W+15)//16*16
            if (Hp, Wp) != (H, W):
                x = F.pad(x, (0, Wp-W, 0, Hp-H), mode='replicate')
            x = x.contiguous(memory_format=torch.channels_last)
            with torch.no_grad(), torch.autocast('cuda', dtype=torch.bfloat16):
                outs = self.net.each(x) if hasattr(self.net, 'each') else [self.net(x)]
            px = float((getattr(self.net, 'fusion', None) or {}).get('px', 4.0))
            for b, t in enumerate(targets):
                lists = [[p for p in bn.peaks(o[b, 0].float(), k=self.k, floor=self.floor) if p[0] < W and p[1] < H] for o in outs]
                pk = lists[0] if len(lists) == 1 else bn.fuse_peaks(lists, px, self.floor, self.k)   # an ensemble: the members' peaks fused
                out[t] = [(round(px2, 1), round(py, 1), round(sc, 4)) for px2, py, sc in pk]

        batch = []
        for t in range(first, last+1):
            read_until(t+hi)
            if t not in frames:
                break                     # the video ended before this frame
            batch.append(t)
            if len(batch) == self.batch:
                infer(batch)
                keep_from = batch[-1]+1+lo
                for k in [k for k in frames if k < keep_from]:
                    del frames[k]
                if progress:
                    progress(batch[-1])
                batch = []
        if batch:
            infer(batch)
        cap.release()
        return out
