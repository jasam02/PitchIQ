"""The match's own appearance model (Player Identity V2): a small CNN trained on the match itself, without labels.

Why: the shipped OSNet x0.25 (ONNX, CPU) is a general person re-ID model. Between teammates in the same kit it barely
ranks the right player first. Measured on CAN-ISL across segment boundaries, with the crops at least 60 s apart:
- top-1 44% of about 9 same-team candidates (chance 11%), AUC .70;
- three segments later, top-1 25% and AUC .61.
A model that learns this match's players does better: top-1 56% / AUC .87 at the next segment, 34% / .71 three
segments later. On the Veo match, which the recipe was not designed on, AUC .73-.79 -> .89-.93.

How it learns, with certain answers only:
- **Positives:** crops of one segment identity (one person as far as that run knows), at different times; for people
  the run never named, crops of one local track.
- **Negatives:** the other people seen in the SAME frame. Two boxes in one frame are two people, so every negative
  pair in a batch is certain.
- Each batch is the people of one frame, P of them, K crops each; there are two batches per step. The loss is
  supervised contrastive (temperature .1).
- The crops are 96 x 48. The augmentations are flips, small shifts and scales, a lower resolution now and then, and
  brightness and contrast only: colour itself is evidence (hair, skin, boots).

Training takes 2-2.5 minutes on the RTX 5080 (6,000 steps) and runs on the CPU when there is no GPU (slower). The
weights are not kept: only the embeddings are, each stored with MODEL_VERSION and the seed. A model trained on another
match is never compared with this one: every match trains its own.
"""
import time

import numpy as np

MODEL_VERSION = 'adapt-1'
STEPS = 6000
PEOPLE, CROPS_EACH = 16, 4
MIN_PEOPLE = 4           # a frame lends a batch when at least this many people of it have crops
MIN_CROPS = 4            # a person needs this many crops to take part
DIM = 128
SEED = 0
LR = 2e-3
TAU = .1


def _torch():
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    return torch, nn, F


def build_net(dim=DIM):
    torch, nn, F = _torch()

    class Block(nn.Module):
        def __init__(self, cin, cout, stride):
            super().__init__()
            self.c1 = nn.Conv2d(cin, cout, 3, stride, 1, bias=False)
            self.b1 = nn.BatchNorm2d(cout)
            self.c2 = nn.Conv2d(cout, cout, 3, 1, 1, bias=False)
            self.b2 = nn.BatchNorm2d(cout)
            self.sc = None if (cin == cout and stride == 1) else nn.Sequential(nn.Conv2d(cin, cout, 1, stride, bias=False),
                                                                               nn.BatchNorm2d(cout))

        def forward(self, x):
            y = F.relu(self.b1(self.c1(x)))
            y = self.b2(self.c2(y))
            return F.relu(y+(x if self.sc is None else self.sc(x)))

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.stem = nn.Sequential(nn.Conv2d(3, 32, 3, 1, 1, bias=False), nn.BatchNorm2d(32), nn.ReLU())
            self.layers = nn.Sequential(Block(32, 32, 1), Block(32, 32, 1), Block(32, 64, 2), Block(64, 64, 1),
                                        Block(64, 128, 2), Block(128, 128, 1), Block(128, 256, 2), Block(256, 256, 1))
            self.fc = nn.Linear(512, dim)

        def forward(self, x):
            x = self.layers(self.stem(x))
            x = torch.cat([F.adaptive_avg_pool2d(x, 1).flatten(1), F.adaptive_max_pool2d(x, 1).flatten(1)], 1)
            return F.normalize(self.fc(x), dim=1)
    return Net()


def classes(rows, cols):
    """Per row the person it shows for training (-1: none): a confirmed segment identity, else (segment, local track)."""
    code = rows[:, cols['code']].astype(np.int64)
    state = rows[:, cols['state']].astype(np.int64)
    track = rows[:, cols['track']].astype(np.int64)
    seg = rows[:, cols['segment']].astype(np.int64)
    out = np.full(len(rows), -1, np.int64)
    named = (code >= 0) & (state == 0)
    out[named] = code[named]
    base = int(code.max())+1 if len(code) else 0
    anon = (code < 0) & (track >= 0)
    keys = {}
    for i in np.flatnonzero(anon):
        out[i] = base+keys.setdefault((int(seg[i]), int(track[i])), len(keys))
    return out


def train(crops, rows, cols, steps=STEPS, seed=SEED, device=None, progress=None):
    """(net, info) trained on the crops (N x 96 x 48 x 3 uint8 BGR) of the rows (crops.COLS)."""
    torch, nn, F = _torch()
    device = device or ('cuda' if torch.cuda.is_available() else 'cpu')
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    cls = classes(rows, cols)
    frame = rows[:, cols['frame']].astype(np.int64)
    by_cls = {}
    for i in np.flatnonzero(cls >= 0):
        by_cls.setdefault(int(cls[i]), []).append(i)
    by_cls = {c: np.array(v) for c, v in by_cls.items() if len(v) >= MIN_CROPS}
    frames = {}
    for i in np.flatnonzero(cls >= 0):
        if int(cls[i]) in by_cls:
            frames.setdefault(int(frame[i]), set()).add(int(cls[i]))
    frame_list = [f for f, s in frames.items() if len(s) >= MIN_PEOPLE]
    info = {'version': MODEL_VERSION, 'seed': seed, 'steps': steps, 'people': len(by_cls), 'frames': len(frame_list),
            'crops': int(len(crops)), 'device': device}
    if len(frame_list) < 20:
        info['skipped'] = 'too few frames with several people to learn from'
        return None, info
    net = build_net().to(device)
    mean = torch.tensor([.45, .45, .45], device=device).view(1, 3, 1, 1)
    std = torch.tensor([.25, .25, .25], device=device).view(1, 3, 1, 1)
    source = torch.from_numpy(crops)

    def prep(idx, aug):
        x = source[idx].to(device, non_blocking=True).permute(0, 3, 1, 2).float()/255.0
        if aug:
            n = x.shape[0]
            flip = torch.rand(n, device=device) < .5
            x = torch.where(flip.view(-1, 1, 1, 1), x.flip(3), x)
            theta = torch.zeros(n, 2, 3, device=device)
            s = 1+(torch.rand(n, device=device)-.5)*.16
            theta[:, 0, 0], theta[:, 1, 1] = s, s
            theta[:, 0, 2] = (torch.rand(n, device=device)-.5)*.12
            theta[:, 1, 2] = (torch.rand(n, device=device)-.5)*.08
            x = F.grid_sample(x, F.affine_grid(theta, x.shape, align_corners=False), padding_mode='border', align_corners=False)
            low = torch.rand(n, device=device) < .4
            if bool(low.any()):
                f = float(rng.uniform(.4, .8))
                small = F.interpolate(x[low], scale_factor=f, mode='bilinear', align_corners=False)
                x[low] = F.interpolate(small, size=x.shape[2:], mode='bilinear', align_corners=False)
            b = 1+(torch.rand(n, 1, 1, 1, device=device)-.5)*.2
            c = (torch.rand(n, 1, 1, 1, device=device)-.5)*.1
            x = (x*b+c).clamp(0, 1)
        return (x-mean)/std

    def batch():
        f = frame_list[rng.integers(len(frame_list))]
        people = sorted(frames[f])
        rng.shuffle(people)
        people = people[:PEOPLE]
        idx, lab = [], []
        for j, c in enumerate(people):
            pool = by_cls[c]
            idx.extend(rng.choice(pool, size=CROPS_EACH, replace=len(pool) < CROPS_EACH).tolist())
            lab.extend([j]*CROPS_EACH)
        return torch.tensor(idx), torch.tensor(lab, device=device)

    def supcon(e, lab):
        S = e @ e.T/TAU
        eye = torch.eye(e.shape[0], device=device, dtype=torch.bool)
        S = S.masked_fill(eye, -1e9)
        pos = (lab.view(-1, 1) == lab.view(1, -1)) & ~eye
        logp = S-torch.logsumexp(S, dim=1, keepdim=True)
        return -(logp*pos).sum(1).div(pos.sum(1).clamp(min=1)).mean()

    opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=5e-4)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=LR, total_steps=steps, pct_start=.1)
    cuda = device.startswith('cuda')
    started = time.time()
    net.train()
    for step in range(steps):
        i1, l1 = batch()
        i2, l2 = batch()
        with torch.autocast('cuda' if cuda else 'cpu', dtype=torch.bfloat16, enabled=cuda):
            e1 = net(prep(i1, True)).float()
            e2 = net(prep(i2, True)).float()
        loss = supcon(e1, l1)+supcon(e2, l2)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        sched.step()
        if progress and step % 200 == 0:
            progress(step/steps, 'Learning what this match\'s players look like')
    net.eval()
    info['seconds'] = round(time.time()-started, 1)
    info['finalLoss'] = round(float(loss.item()), 3)
    return net, info


def embed(net, crops, device=None, batch=256):
    """L2-normalized DIM-d embeddings (float32) of the crops, averaged with their mirror image. Batches of 256 keep the
    GPU memory near a gigabyte (1,024 at once peaked at 3 GB on the 5080)."""
    torch, nn, F = _torch()
    device = device or next(net.parameters()).device
    mean = torch.tensor([.45, .45, .45], device=device).view(1, 3, 1, 1)
    std = torch.tensor([.25, .25, .25], device=device).view(1, 3, 1, 1)
    out = []
    with torch.no_grad():
        for a in range(0, len(crops), batch):
            x = torch.from_numpy(crops[a:a+batch]).to(device).permute(0, 3, 1, 2).float()/255.0
            x = (x-mean)/std
            e = net(x)+net(x.flip(3))
            out.append(F.normalize(e, dim=1).cpu().numpy())
    return np.concatenate(out).astype(np.float32) if out else np.zeros((0, DIM), np.float32)
