"""Shirt numbers read from the video (Player Identity V2): the readings reid/jersey.py turns into a fragment's number.

What is read. Every row of the match's identity evidence (reid/crops.py: clean, isolated player boxes sampled once a
second) whose box is at least MIN_PX tall (at 1080 rows, scaled with the video height). Two crops of the upper back
(CROPS, fractions of the person box: where a back number sits on a standing player) are cut at the video's own
resolution and read by PARSeq (reid/parseq.py, the authors' released weights, nothing trained here). A reading is a
number only when both crops read the same number 1-99 and nothing else (a letter, a longer string or nothing is no
number); its confidence is the lower of the two. jersey.py then needs confident occasions seconds apart before a
fragment's number is confirmed.

Measured against shirt numbers read by eye (13 sheets of the Veo match, 7 of CAN-ISL; PLAYER_IDENTITY_V2.md, part 3):
- the crop: of six shapes, a tight crop of the upper back read by far the most (a whole-torso crop read 2 of 206
  numbered crops at .9, this one 78), chosen on half the Veo sheets and judged on the other half and on CAN-ISL;
- per fragment (Veo): 31 of the 92 labelled fragments confirmed with the right number, none with a wrong one;
- the people (Veo): 23 joins by shirt number, the 15 between labelled fragments all right; 608 people -> 585. On the
  tactical-wide broadcast (players about 40 px tall) only 4 fragments were confirmed and one join made.
Where a fragment reads two numbers in two spans, the tracker followed two players (jersey.hand_over): it is then
'conflicted' and never joined by number.

Stored in the match's assembly/identity/ next to the evidence, keyed by the evidence's fingerprint and READER:
- numbers-<fp16>.npz: per reading its time, fragment, number (0 = none) and confidence;
- numbers-<fp16>.json: what was done, the counts and the timings.
"""
import hashlib
import json
import re
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import crops as cr

ENABLED = True
READER = 'parseq-bb5792a6/back2/v1'
MIN_PX = 64.0                 # smallest box height read (at 1080 rows): below it a back number is a few pixels
CROPS = ((.20, .80, .18, .42), (.25, .75, .18, .39))    # (x0, x1, y0, y1) of the person box
BATCH = 1024
NUMBER = re.compile(r'[1-9][0-9]?')


def fingerprint(evidence_fp):
    return hashlib.sha256(f'numbers-{READER}-{MIN_PX}-{CROPS}-{evidence_fp}'.encode()).hexdigest()


def _paths(folder, evidence_fp, out_dir=None):
    fp = fingerprint(evidence_fp)
    from . import DIR
    base = Path(out_dir) if out_dir else Path(folder)/'assembly'/DIR
    return fp, base/f'numbers-{fp[:16]}.npz', base/f'numbers-{fp[:16]}.json'


def cut(img, box, crop):
    """The crop (x0, x1, y0, y1 fractions) of a person box (x, y, w, h in pixels) out of an image (rows, columns)."""
    x, y, w, h = box
    x0, x1, y0, y1 = crop
    H, W = img.shape[:2]
    X0, X1 = max(0, int(round(x+x0*w))), min(W, int(round(x+x1*w)))
    Y0, Y1 = max(0, int(round(y+y0*h))), min(H, int(round(y+y1*h)))
    return img[Y0:Y1, X0:X1]


def agree(texts):
    """(number, confidence) of one sample from its crops' readings [(text, p)]: the number when every crop read the
    same 1-99, the lowest confidence; else (0, 0.0)."""
    nums = {t for t, _ in texts}
    if len(nums) != 1:
        return 0, 0.0
    t = next(iter(nums))
    if not NUMBER.fullmatch(t):
        return 0, 0.0
    return int(t), float(min(p for _, p in texts))


def read(video, rows, keys, index, model=None, progress=None, device=None):
    """Read the shirt numbers of the evidence rows (reid/crops.py COLS) tall enough, in one pass over the video.
    Returns (times, fragments, numbers, confidences) of the rows read that belong to a fragment."""
    import cv2
    import torch
    from . import parseq as pq
    frag_of = cr.fragment_of_rows(rows, keys, index)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f'cannot open the video {video}')
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
    min_px = MIN_PX*H/1080.0
    need = defaultdict(list)
    for i, f in frag_of.items():
        if rows[i, cr.C['h']] >= min_px:
            need[int(rows[i, cr.C['frame']])].append(i)
    if model is None:
        model = pq.load(device=device)
    dev = next(model.parameters()).device
    out_t, out_f, out_n, out_c = [], [], [], []
    queue = []

    def flush():
        if not queue:
            return
        with torch.inference_mode():
            reads = [pq.text(model(pq.to_batch([q[1][v] for q in queue], dev))) for v in range(len(CROPS))]
        for k, (i, _) in enumerate(queue):
            n, c = agree([reads[v][k] for v in range(len(CROPS))])
            out_t.append(float(rows[i, cr.C['time']]))
            out_f.append(frag_of[i])
            out_n.append(n)
            out_c.append(c)
        queue.clear()
    last = max(need) if need else -1
    frame = 0
    try:
        while frame <= last:
            if frame in need:
                ok, img = cap.read()
                if not ok:
                    break
                for i in need[frame]:
                    box = rows[i, cr.C['x']:cr.C['h']+1]
                    queue.append((i, [np.ascontiguousarray(cut(img, box, c)[:, :, ::-1]) for c in CROPS]))
                if len(queue) >= BATCH:
                    flush()
            elif not cap.grab():
                break
            frame += 1
            if progress and frame % 5000 == 0:
                progress(frame/max(1, last), "Reading the players' shirt numbers")
        flush()
    finally:
        cap.release()
    order = np.argsort(np.array(out_t, np.float64), kind='stable')
    return (np.array(out_t, np.float64)[order], np.array(out_f)[order] if out_f else np.array([], dtype=str),
            np.array(out_n, np.int16)[order], np.array(out_c, np.float32)[order])


def build(folder, video, evidence, index=None, out_dir=None, progress=None):
    """Read and store the numbers of a match with identity evidence (reid.Evidence with its rows); returns
    {fragment: consensus} (reid/jersey.fragment_numbers)."""
    from . import _atomic_json, _atomic_npz
    folder = Path(folder)
    started = time.time()
    ev_fp = (evidence.meta or {}).get('fingerprint')
    fp, npz_path, json_path = _paths(folder, ev_fp, out_dir)
    if index is None:
        index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
    times, frags, nums, confs = read(video, evidence.rows, evidence.keys, index, progress=progress)
    _atomic_npz(npz_path, times=times, fragments=frags.astype(str), numbers=nums, confidence=confs.astype(np.float16))
    found = numbers_from(times, frags, nums, confs)
    meta = {'version': 1, 'reader': READER, 'fingerprint': fp, 'evidence': ev_fp, 'minPx': MIN_PX, 'crops': CROPS,
            'read': int(len(times)), 'withNumber': int((nums > 0).sum()), 'fragments': len(found),
            'confirmed': sum(1 for v in found.values() if v['state'] == 'confirmed'),
            'conflicted': sum(1 for v in found.values() if v['state'] == 'conflicted'),
            'seconds': round(time.time()-started, 1)}
    _atomic_json(json_path, meta)
    if progress:
        progress(1.0, 'Shirt numbers read')
    return found


def numbers_from(times, frags, nums, confs):
    """{fragment: consensus} (reid/jersey.py) from the stored readings."""
    from . import jersey
    by = defaultdict(list)
    for k, f in enumerate(frags):
        by[str(f)].append(k)
    readings = {}
    for f, ks in by.items():
        P = np.zeros((len(ks), 100))
        for j, k in enumerate(ks):
            if nums[k] > 0:
                P[j, int(nums[k])] = float(confs[k])
        P[:, 0] = 1.0-P[:, 1:].sum(1)
        readings[f] = (np.asarray(times, float)[ks], P)
    return jersey.fragment_numbers(readings)


def stored(folder, evidence_fp, out_dir=None):
    """(fingerprint, {fragment: consensus}) of the numbers stored for this evidence, or None."""
    try:
        fp, npz_path, json_path = _paths(folder, evidence_fp, out_dir)
        meta = json.loads(Path(json_path).read_text(encoding='utf-8'))
        if meta.get('fingerprint') != fp or meta.get('reader') != READER:
            return None
        with np.load(npz_path, allow_pickle=False) as z:
            return fp, numbers_from(z['times'], z['fragments'], z['numbers'], z['confidence'].astype(np.float32))
    except (OSError, ValueError, KeyError):
        return None


def stored_fingerprint(folder, evidence_fp, out_dir=None):
    """The fingerprint of the numbers stored for this evidence (a look at the JSON only), or None."""
    try:
        fp, _, json_path = _paths(folder, evidence_fp, out_dir)
        meta = json.loads(Path(json_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, KeyError):
        return None
    return fp if meta.get('fingerprint') == fp and meta.get('reader') == READER else None


def available():
    """True when the reader can run here: torch and the PARSeq weights (fetched once when missing)."""
    try:
        import torch  # noqa: F401
        from . import parseq as pq
    except Exception:
        return False
    return pq.weights_path(download=True) is not None


def attach(folder, evidence, video=None, out_dir=None, progress=None, build_missing=True):
    """Give the evidence its shirt numbers (evidence.numbers, evidence.numbers_fp): the stored ones, else read from the
    video when it is at hand and the reader can run. Without numbers the evidence is returned unchanged."""
    if evidence is None or not ENABLED:
        return evidence
    ev_fp = (evidence.meta or {}).get('fingerprint')
    hit = stored(folder, ev_fp, out_dir)
    if hit is None and build_missing and video and Path(video).is_file() and available():
        from . import load
        full = evidence if evidence.rows is not None else load(folder, out_dir=out_dir, with_rows=True)
        if full is not None and full.rows is not None:
            try:
                build(folder, video, full, out_dir=out_dir, progress=progress)
            except Exception as error:       # an improvement, never a requirement of the match
                print(f'shirt numbers not read: {error}', flush=True)
            hit = stored(folder, ev_fp, out_dir)
    if hit is not None:
        evidence.numbers_fp, evidence.numbers = hit
    return evidence
