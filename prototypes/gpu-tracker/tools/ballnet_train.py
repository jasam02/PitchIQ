"""Train BallNet (soccer/ballnet.py) on verified ball labels.

    python tools/ballnet_train.py --data DATA_DIR/<key> [--data ...] --out OUT_DIR [--val-range F0:F1] [--epochs 60]

DATA_DIR/<key>/samples.json comes from tools/ballnet_data.py extract: per labelled frame its neighbouring frames (JPEG)
and the camera transforms that carry each neighbour into it. Samples whose frame lies in --val-range are held out for
choosing the epoch (never the test windows: those are never read here).

Each epoch draws, per ball label, one crop with the ball somewhere inside (not always the centre) and one crop at a
random place of the same frame (the whole crop is supervised: the label is the frame's ball; places marked `ignore`,
another real ball or a confident peak nobody reviewed, are left out); per hard negative (a place verified NOT to be a
ball) one crop around it, supervised only within NEG_R of the place (the ball may be visible elsewhere in that frame);
per ball known only at its place (`balls`: a weak or off-path peak a reviewer confirmed) one crop around it, supervised
within LOCAL_R. Augmentation: zoom (--zoom; the follow-cam zooms), horizontal flip, the same colour
jitter for all input frames, +-1 px jitter of each neighbour's alignment (the stored camera motion is not exact) and,
with --drift, a pan error of up to 1 px a frame on the whole stack, noise.
Validation: whole frames, as the pipeline will run it: is the top peak on the ball (within 4 / 8 px), is the ball found
with a score above .5 (sure@8), and how many peaks above .5 sit elsewhere; per validation folder (perSet: top1@8 / sure@8 /
false per frame) and the mean over the folders, which chooses the best epoch."""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from soccer import ballnet as bn   # noqa: E402

CROP = 384
MASK_R = 28          # px (input): the supervised disk around a pasted ball
NEG_R = 12           # ... around a place verified NOT to be a ball (the reviewer saw 13 px each side of it: a ball next to it stays unjudged)
LOCAL_R = 16         # ... around a ball known only at its place (a weak or off-path peak a reviewer confirmed)
IGNORE_R = 16        # the disk left out of the loss around another real ball or an unreviewed confident peak


def load_samples(dirs):
    out = []
    for d in dirs:
        d = Path(d)
        data = json.loads((d/'samples.json').read_text(encoding='utf-8'))
        for s in data['samples']:
            s = dict(s, root=str(d), offsets=data['offsets'])
            out.append(s)
    return out


def sprite_bank(samples, limit=600, min_d=5.0):
    """Real balls cut out of training frames for copy-paste: (patch BGR float, alpha float, diameter px). Only balls on
    open grass (a player's foot would be pasted along) of at least min_d px."""
    out = []
    rng = random.Random(1)
    pool = [s for s in samples if s['state'] == 'visible' and s.get('d', 0) >= min_d]
    rng.shuffle(pool)
    for s in pool:
        if len(out) >= limit:
            break
        img = cv2.imread(str(Path(s['root'])/s['files']['0']), cv2.IMREAD_COLOR)
        if img is None:
            continue
        d = float(s['d'])
        r = int(math.ceil(d*1.25))+2
        x, y = int(round(s['x'])), int(round(s['y']))
        if x-r < 0 or y-r < 0 or x+r+1 > img.shape[1] or y+r+1 > img.shape[0]:
            continue
        patch = img[y-r:y+r+1, x-r:x+r+1]
        hsv = cv2.cvtColor(img[max(0, y-3*r):y+3*r+1, max(0, x-3*r):x+3*r+1], cv2.COLOR_BGR2HSV)
        grass = np.mean((hsv[..., 0] >= 30) & (hsv[..., 0] <= 85) & (hsv[..., 1] >= 50))
        if grass < .7:
            continue
        yy, xx = np.mgrid[-r:r+1, -r:r+1]
        dist = np.sqrt((xx-(s['x']-x))**2+(yy-(s['y']-y))**2)
        alpha = np.clip((d*.55+1.0-dist)/1.5, 0, 1).astype(np.float32)   # the ball's disk, a soft 1.5 px edge
        out.append((patch.astype(np.float32), alpha, d))
    return out


class Crops(Dataset):
    def __init__(self, samples, offsets, epoch_len=None, seed=0, sprites=None, paste=0.0, zoom=(.65, 1.5), drift=0.0):
        self.samples = samples
        self.offsets = tuple(offsets)
        self.sprites = sprites or []
        self.paste = paste
        self.zoom = zoom
        self.drift = drift
        self.items = []
        for i, s in enumerate(samples):
            if s['state'] == 'visible':
                self.items += [(i, 'ball'), (i, 'random')]
            if s.get('notball'):
                self.items += [(i, 'neg')]
            if s.get('balls'):
                self.items += [(i, 'pos')]
        self.seed = seed

    def __len__(self):
        return len(self.items)

    def _read(self, s):
        imgs = []
        for o in self.offsets:
            img = cv2.imread(str(Path(s['root'])/s['files'][str(o)]), cv2.IMREAD_COLOR)
            if img is None:
                raise FileNotFoundError(s['files'][str(o)])
            imgs.append(img)
        return imgs

    def _paste(self, chans, scale, A, s, rng):
        """One real ball pasted on grass in every input frame: still (the same place in all of them: a ball placed for a
        set piece, waiting for a kick-off) or rolling (a straight line through them). Returns the frames and
        [(x, y, d)] of the ball in the middle frame (crop pixels)."""
        patch, alpha, d = self.sprites[rng.randrange(len(self.sprites))]
        f = scale*rng.uniform(.8, 1.25)
        if abs(f-1) > .05:
            patch = cv2.resize(patch, None, fx=f, fy=f, interpolation=cv2.INTER_LINEAR)
            alpha = cv2.resize(alpha, None, fx=f, fy=f, interpolation=cv2.INTER_LINEAR)
        ph, pw = alpha.shape
        real = None
        if s['state'] == 'visible':
            p = A @ np.array([s['x'], s['y'], 1.0])
            real = (p[0], p[1])
        still = rng.random() < .6
        v = (0.0, 0.0) if still else (rng.uniform(-6, 6)*scale, rng.uniform(-3, 3)*scale)   # crop px per frame
        reach = max(abs(v[0]), abs(v[1]))*max(abs(o) for o in self.offsets)
        for _ in range(12):
            cx = rng.uniform(pw+reach, CROP-pw-reach)
            cy = rng.uniform(ph+reach, CROP-ph-reach)
            if real is not None and math.hypot(cx-real[0], cy-real[1]) < 40:
                continue
            mid = chans[len(chans)//2]
            win = mid[int(cy)-ph:int(cy)+ph, int(cx)-pw:int(cx)+pw]
            if win.size == 0:
                continue
            hsv = cv2.cvtColor(win, cv2.COLOR_BGR2HSV)
            if np.mean((hsv[..., 0] >= 30) & (hsv[..., 0] <= 85) & (hsv[..., 1] >= 50)) < .8:
                continue
            out = []
            for o, c in zip(self.offsets, chans):
                px, py = cx+v[0]*o, cy+v[1]*o
                x0, y0 = int(round(px-pw/2)), int(round(py-ph/2))
                c = c.astype(np.float32)
                region = c[y0:y0+ph, x0:x0+pw]
                if region.shape[:2] != (ph, pw):
                    return chans, []
                a = alpha[..., None]
                c[y0:y0+ph, x0:x0+pw] = region*(1-a)+patch*a
                out.append(np.clip(c, 0, 255).astype(np.uint8))
            return out, [(cx, cy, d*f)]
        return chans, []

    def __getitem__(self, k):
        rng = random.Random(hash((self.seed, k, time.time_ns(), id(self))) & 0xFFFFFFFF)
        i, kind = self.items[k]
        s = self.samples[i]
        imgs = self._read(s)
        H, W = imgs[0].shape[:2]
        scale = math.exp(rng.uniform(math.log(self.zoom[0]), math.log(self.zoom[1])))
        win = CROP/scale                              # source pixels the crop covers
        if kind == 'ball':
            m = .1*win
            x0 = s['x']-rng.uniform(m, win-m)
            y0 = s['y']-rng.uniform(m, win-m)
        elif kind in ('neg', 'pos'):
            px, py = rng.choice(s['notball'] if kind == 'neg' else s['balls'])[:2]
            x0 = px-win/2+rng.uniform(-.3, .3)*win
            y0 = py-win/2+rng.uniform(-.3, .3)*win
        else:
            x0 = rng.uniform(0, max(1.0, W-win))
            y0 = rng.uniform(H*.25, max(H*.25+1, H-win))   # the pitch, mostly (the top quarter is sky and stands)
        A = np.array([[scale, 0, -scale*x0], [0, scale, -scale*y0], [0, 0, 1]], np.float64)
        flip = rng.random() < .5
        if flip:
            A = np.array([[-1, 0, CROP-1], [0, 1, 0], [0, 0, 1]], np.float64) @ A
        chans = []
        # the stored camera motion is not exact: each neighbour is off by up to a pixel, and on a fast pan of a
        # wide-angle camera the whole stack drifts (measured: over 4 frames 14-24% of ground patches are off by more
        # than 2 px on Veo footage). With `drift`, some crops get such a pan error: every neighbour shifted in
        # proportion to its offset, so a painted mark slides through the stack exactly as the grass around it does,
        # while a rolling ball still moves against it.
        dvx, dvy = (rng.uniform(-1, 1), rng.uniform(-1, 1)) if rng.random() < self.drift else (0.0, 0.0)
        for o, img in zip(self.offsets, imgs):
            M = A if o == 0 else A @ np.asarray(s['T'][str(o)], np.float64)
            if o != 0:
                M = np.array([[1, 0, rng.uniform(-1, 1)+dvx*o], [0, 1, rng.uniform(-1, 1)+dvy*o], [0, 0, 1]]) @ M
            chans.append(cv2.warpPerspective(img, M, (CROP, CROP), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
        pasted = []
        if self.sprites and rng.random() < self.paste:
            chans, pasted = self._paste(chans, scale, A, s, rng)
        x = np.concatenate([cv2.cvtColor(c, cv2.COLOR_BGR2RGB) for c in chans], axis=2).astype(np.float32)/255.0
        # colour jitter, the same for every frame of the stack
        b, c, sat = rng.uniform(-.12, .12), rng.uniform(.8, 1.2), rng.uniform(.75, 1.25)
        x = x.reshape(CROP, CROP, len(self.offsets), 3)
        grey = x.mean(axis=3, keepdims=True)
        x = grey+(x-grey)*sat
        x = (x-.5)*c+.5+b
        x = x.reshape(CROP, CROP, -1)
        if rng.random() < .3:
            x = x+np.random.default_rng(rng.randrange(1 << 30)).normal(0, .015, x.shape).astype(np.float32)
        x = np.clip(x, 0, 1).transpose(2, 0, 1)
        hs = CROP//bn.STRIDE
        points = []
        if s['state'] == 'visible':
            p = A @ np.array([s['x'], s['y'], 1.0])
            if -4 <= p[0] < CROP+4 and -4 <= p[1] < CROP+4:
                points.append((p[0], p[1], s.get('d', 8)*scale))
        for bx, by, bd in s.get('balls') or []:   # balls known at their place (a frame may have a label and such a ball)
            p = A @ np.array([bx, by, 1.0])
            if -4 <= p[0] < CROP+4 and -4 <= p[1] < CROP+4:
                points.append((p[0], p[1], bd*scale))
        points += pasted
        target = bn.gaussian_target(hs, hs, points)
        yy, xx = np.mgrid[0:hs, 0:hs]

        def disk(px, py, r):
            q = A @ np.array([px, py, 1.0])
            return ((xx+.5)*bn.STRIDE-q[0])**2+((yy+.5)*bn.STRIDE-q[1])**2 <= (r*scale)**2
        if s['state'] == 'visible':
            mask = np.ones((hs, hs), np.float32)   # the frame's ball is labelled: the whole crop is known ...
            for px, py in s.get('ignore') or []:   # ... but for another real ball or a confident peak nobody reviewed
                mask[disk(px, py, IGNORE_R)] = 0.0
            for bx, by, bd in s.get('balls') or []:
                mask[disk(bx, by, LOCAL_R)] = 1.0
        else:
            mask = np.zeros((hs, hs), np.float32)  # only the reviewed places are known
            for px, py in s.get('notball') or []:
                mask[disk(px, py, NEG_R)] = 1.0
            for bx, by, bd in s.get('balls') or []:
                mask[disk(bx, by, LOCAL_R)] = 1.0
        for px, py, pd in pasted:   # a pasted ball is known wherever the crop's loss is masked
            mask[((xx+.5)*bn.STRIDE-px)**2+((yy+.5)*bn.STRIDE-py)**2 <= (MASK_R*bn.STRIDE/2)**2] = 1.0
        return torch.from_numpy(np.ascontiguousarray(x, dtype=np.float32)), torch.from_numpy(target)[None], torch.from_numpy(mask)[None]


def full_input(s, offsets):
    imgs = [cv2.imread(str(Path(s['root'])/s['files'][str(o)]), cv2.IMREAD_COLOR) for o in offsets]
    Ts = [None if o == 0 else s['T'][str(o)] for o in offsets]
    return bn.stack(imgs, Ts)


@torch.no_grad()
def validate(net, samples, offsets, device):
    """Whole frames, as the pipeline runs it. Per validation folder (one per video or labelled set) and for all of them:
    the top peak on the ball within 4 / 8 px, the ball among the top 3, peaks above .5 elsewhere per frame. 'score' is
    the mean over the folders of top1@8 - .05 falseAbove.5PerFrame, so a small set of another venue counts as much as a
    large one of the venue most of the training comes from."""
    net.eval()
    groups = {}
    for s in samples:
        if s['state'] != 'visible':
            continue
        x = torch.from_numpy(full_input(s, offsets))[None].to(device)
        with torch.autocast('cuda', dtype=torch.bfloat16):
            out = net(x.to(memory_format=torch.channels_last))
        pk = bn.peaks(out[0, 0].float(), k=10, floor=.05)
        d = [math.hypot(px-s['x'], py-s['y']) for px, py, sc in pk]
        g = groups.setdefault(s['root'], {'n': 0, 'top1@4': 0, 'top1@8': 0, 'top3@8': 0, 'false': 0, 'sure@8': 0})
        g['n'] += 1
        g['top1@4'] += bool(d) and d[0] <= 4
        g['top1@8'] += bool(d) and d[0] <= 8
        g['top3@8'] += any(v <= 8 for v in d[:3])
        g['sure@8'] += any(v <= 8 and sc >= .5 for (px, py, sc), v in zip(pk, d))
        g['false'] += sum(1 for (px, py, sc), v in zip(pk, d) if sc >= .5 and v > 8)
    net.train()
    n = sum(g['n'] for g in groups.values())
    out = {'n': n}
    for k in ('top1@4', 'top1@8', 'top3@8', 'sure@8'):
        out[k] = sum(g[k] for g in groups.values())/max(1, n)
    out['falseAbove.5PerFrame'] = sum(g['false'] for g in groups.values())/max(1, n)
    per = {Path(root).parent.name+'/'+Path(root).name[:6]: (g['top1@8']/g['n'], g['sure@8']/g['n'], g['false']/g['n'], g['n']) for root, g in groups.items()}
    out['score'] = sum(t-.05*f for t, _, f, _ in per.values())/max(1, len(per))
    out['perSet'] = ' '.join(f'{k}:{t:.2f}/{c:.2f}/{f:.2f}' for k, (t, c, f, _) in per.items())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', action='append', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--val-range', default=None, help='F0:F1 frames held out (the first --data only)')
    ap.add_argument('--val-data', action='append', default=[], help='extracted validation samples (never trained on)')
    ap.add_argument('--epochs', type=int, default=60)
    ap.add_argument('--batch', type=int, default=16)
    ap.add_argument('--lr', type=float, default=2e-3)
    ap.add_argument('--workers', type=int, default=12)
    ap.add_argument('--val-every', type=int, default=5)
    ap.add_argument('--init', help='start from this checkpoint')
    ap.add_argument('--paste', type=float, default=0.0, help='share of crops that get one real ball pasted in (still or rolling)')
    ap.add_argument('--drift', type=float, default=0.0, help='share of crops whose neighbours get a pan error (up to 1 px a frame)')
    ap.add_argument('--zoom', default='.65,1.5', help='range of the random zoom of the crops (a wider one for footage whose ball is bigger or smaller)')
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    samples = load_samples(args.data)
    offsets = tuple(samples[0]['offsets'])
    val, train = [], []
    lo, hi = (int(v) for v in args.val_range.split(':')) if args.val_range else (1, 0)
    first = str(Path(args.data[0]))
    for s in samples:
        (val if s['root'] == first and lo <= s['frame'] < hi else train).append(s)
    if args.val_data:
        val += load_samples(args.val_data)
    log = open(out/'train.log', 'a', encoding='utf-8')

    def say(*a):
        line = ' '.join(str(v) for v in a)
        print(line, flush=True)
        log.write(line+'\n')
        log.flush()
    say(f'== {time.strftime("%Y-%m-%d %H:%M:%S")} train {len(train)} samples ({sum(s["state"] == "visible" for s in train)} balls, '
        f'{sum(bool(s.get("notball")) for s in train)} with hard negatives), val {len(val)} ({sum(s["state"] == "visible" for s in val)} balls); '
        f'offsets {offsets}; args {vars(args)}')
    device = 'cuda'
    torch.backends.cudnn.benchmark = True
    net = bn.BallNet(frames=len(offsets)).to(device).to(memory_format=torch.channels_last)
    if args.init:
        net.load_state_dict(torch.load(args.init, map_location='cpu', weights_only=False)['model'])
    sprites = sprite_bank(train) if args.paste > 0 else []
    if sprites:
        say(f'copy-paste: {len(sprites)} ball sprites, pasted into {args.paste:.0%} of the crops')
    data = Crops(train, offsets, sprites=sprites, paste=args.paste, zoom=tuple(float(v) for v in args.zoom.split(',')), drift=args.drift)
    loader = DataLoader(data, batch_size=args.batch, shuffle=True, num_workers=args.workers, drop_last=True,
                        persistent_workers=True, pin_memory=True, prefetch_factor=4)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)
    steps = args.epochs*len(loader)
    warm = min(300, steps//20)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda t: min(1.0, (t+1)/warm)*.5*(1+math.cos(math.pi*min(1.0, t/steps))))
    best, step = -1.0, 0
    for epoch in range(1, args.epochs+1):
        t0, total, nb = time.time(), 0.0, 0
        for x, target, mask in loader:
            x = x.to(device, non_blocking=True).to(memory_format=torch.channels_last)
            target, mask = target.to(device, non_blocking=True), mask.to(device, non_blocking=True)
            with torch.autocast('cuda', dtype=torch.bfloat16):
                logits = net(x)
            loss = bn.focal_loss(logits.float(), target, mask)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            opt.step()
            sched.step()
            total += float(loss)
            nb += 1
            step += 1
        msg = f'epoch {epoch} loss {total/max(1, nb):.4f} lr {sched.get_last_lr()[0]:.2e} {time.time()-t0:.0f}s'
        ck = {'model': net.state_dict(), 'offsets': list(offsets), 'widths': list(bn.WIDTHS), 'epoch': epoch, 'args': vars(args), 'version': out.name}
        if val and (epoch % args.val_every == 0 or epoch == args.epochs):
            m = validate(net, val, offsets, device)
            msg += ' | val ' + ' '.join(f'{k} {v:.3f}' if isinstance(v, float) else f'{k} {v}' for k, v in m.items())
            score = m['score']
            if score > best:
                best = score
                ck['val'] = m
                torch.save(ck, out/'best.pt')
                msg += ' (best)'
        torch.save(ck, out/'last.pt')
        say(msg)
    say('done; best val score', round(best, 4))


if __name__ == '__main__':
    main()
