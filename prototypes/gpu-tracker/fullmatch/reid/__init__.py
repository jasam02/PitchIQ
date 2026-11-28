"""Identity evidence of an assembled match (Player Identity V2, PLAYER_IDENTITY_V2.md).

The match's people are joined from its fragments (fullmatch/persons.py). This package gathers what tells two
fragments apart or together, without re-running detection, tracking, ball tracking or calibration:

1. **Crops** of the players, read selectively from the source video in one pass (reid/crops.py).
2. **The match's own appearance model,** trained on those crops without labels (reid/model.py). Every fragment gets
   three galleries of embeddings:
   - **head:** its first HEAD_S of sightings;
   - **tail:** its last HEAD_S;
   - **whole:** the fragment.
   A link compares the earlier fragment's tail with the later one's head. On CAN-ISL the most recent piece is the
   best reference (top-1 43% against 35% for a whole history), because appearance drifts over a match.
3. **Similarities scaled inside the match.** Two fragments seen in the same frame are certainly two people, so the
   similarities of all such same-team pairs give the match's own 'different people' distribution. A link's
   appearance is reported as standard deviations above it (a z-score) and as the share of certain-different pairs
   that look at least as alike. No labels are used, and the number means the same on a broadcast as on a Veo match.
4. **Reference images** for the review: per fragment a strip of up to 6 of its largest clean crops (JPEG).

Stored in the match's `assembly/identity/` (or the out_dir given, for measurements that must not write into a match
folder), atomically, keyed by a fingerprint of the assembled index, this package's VERSION and the model's version:
- `evidence-<fp16>.npz`: the per-crop rows and embeddings (float16) and the galleries;
- `evidence-<fp16>.json`: what was done, the counts and the timings;
- `thumbs-<fp16>.npz`: the reference strips.
Nothing in a segment artifact or in the assembled views changes.
"""
import hashlib
import json
import os
import time
import uuid
from pathlib import Path

import numpy as np

from . import crops as cr
from . import model as md

VERSION = 1
ENABLED = True           # the match build uses stored evidence (fullmatch/intel.identity_evidence, persons.latest)
BUILD = True             # ... and makes it when missing (GPU training): server.py --demo turns this off
HEAD_S = 90.0            # seconds of a fragment's first / last sightings that make its head / tail gallery
GALLERY = 32             # embeddings kept per gallery (the most different ones: k-centre on the embeddings)
MIN_GALLERY = 2          # a gallery needs at least this many crops to be compared
NEGATIVE_MIN_TOGETHER = 5   # sampled frames two fragments must share to count as a certain 'different people' pair
DIR = 'identity'


def fingerprint(folder):
    asm = Path(folder)/'assembly'
    h = hashlib.sha256(f'reid-{VERSION}-{md.MODEL_VERSION}-{cr.STEP_S}-{cr.MIN_PX}-{cr.ISOLATION_IOU}-{md.STEPS}-{md.SEED}'.encode())
    h.update(hashlib.sha256((asm/'match.json').read_bytes()).digest())
    return h.hexdigest()


def _paths(folder, out_dir=None, fp=None):
    fp = fp or fingerprint(folder)
    base = Path(out_dir) if out_dir else Path(folder)/'assembly'/DIR
    return fp, base/f'evidence-{fp[:16]}.npz', base/f'evidence-{fp[:16]}.json', base/f'thumbs-{fp[:16]}.npz'


def _atomic_npz(path, **arrays):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.stem}.{uuid.uuid4().hex[:8]}.tmp.npz')
    np.savez_compressed(tmp, **arrays)
    os.replace(tmp, path)


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{uuid.uuid4().hex[:8]}.tmp')
    tmp.write_text(json.dumps(data, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def k_centre(E, k):
    """Indices of up to k rows of E spread over it (greedy farthest point on cosine distance, from the medoid-ish
    row nearest the mean)."""
    if len(E) <= k:
        return np.arange(len(E))
    m = E.mean(0)
    first = int(np.argmax(E @ m))
    chosen = [first]
    d = 1-E @ E[first]
    for _ in range(k-1):
        j = int(np.argmax(d))
        chosen.append(j)
        d = np.minimum(d, 1-E @ E[j])
    return np.array(sorted(chosen))


def galleries(rows, emb, frag_of_rows, k=GALLERY, head_s=HEAD_S):
    """{fragment: {'head': E, 'tail': E, 'whole': E}} from the crops' rows and embeddings; frag_of_rows: row -> fragment."""
    t = rows[:, cr.C['time']]
    by = {}
    for i, f in frag_of_rows.items():
        by.setdefault(f, []).append(i)
    out = {}
    for f, idx in by.items():
        idx = np.array(sorted(idx, key=lambda i: t[i]))
        if len(idx) < MIN_GALLERY:
            continue
        tt = t[idx]
        parts = {'head': idx[tt <= tt[0]+head_s], 'tail': idx[tt >= tt[-1]-head_s], 'whole': idx}
        g = {}
        for name, sel in parts.items():
            E = emb[sel]
            g[name] = E[k_centre(E, k)] if len(E) >= MIN_GALLERY else None
        out[f] = g
    return out


def similarity(A, B):
    """Cosine of the two galleries' mean embeddings (the measured best of the rules tried), or None."""
    if A is None or B is None or not len(A) or not len(B):
        return None
    a, b = A.mean(0), B.mean(0)
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na <= 0 or nb <= 0:
        return None
    return float(a @ b/(na*nb))


class Evidence:
    """The stored evidence of a match: galleries, the match's 'different people' scale, the rows and embeddings."""

    def __init__(self, gal, meta, rows=None, emb=None, keys=None):
        self.gal, self.meta = gal, meta
        self.rows, self.emb, self.keys = rows, emb, keys
        self.scale = meta.get('scale') or {}
        self.numbers, self.numbers_fp = None, None     # shirt numbers (reid/numbers.attach): {fragment: consensus}

    def look(self, earlier, later):
        """(cosine, z, share) of earlier's tail against later's head, or None. z: standard deviations above the mean
        of the match's certain-different pairs of that team; share: the share of those pairs at least as alike."""
        ga, gb = self.gal.get(earlier), self.gal.get(later)
        if not ga or not gb:
            return None
        s = similarity(ga.get('tail'), gb.get('head'))
        if s is None:
            s = similarity(ga.get('whole'), gb.get('whole'))
        if s is None:
            return None
        return (s,)+self.scaled(s)

    def whole(self, a, b):
        ga, gb = self.gal.get(a), self.gal.get(b)
        if not ga or not gb:
            return None
        s = similarity(ga.get('whole'), gb.get('whole'))
        return None if s is None else (s,)+self.scaled(s)

    def scaled(self, s):
        sc = self.scale
        if not sc or not sc.get('n') or 'mean' not in sc:
            return (0.0, None)
        z = (s-sc['mean'])/max(sc['std'], 1e-6)
        q = np.asarray(sc.get('quantiles') or [], float)
        share = None
        if len(q):
            share = float(1.0-np.searchsorted(q, s, side='left')/len(q))
        return (float(z), share)


def negative_scale(gal, together, team_of):
    """The match's certain-different scale: whole-gallery cosines of fragment pairs seen together (same team), their
    mean, standard deviation and 200 quantiles."""
    vals = []
    for key, n in (together or {}).items():
        if n < NEGATIVE_MIN_TOGETHER:
            continue
        a, b = key.split('|')
        if team_of.get(a) not in ('A', 'B') or team_of.get(a) != team_of.get(b):
            continue
        ga, gb = gal.get(a), gal.get(b)
        if not ga or not gb:
            continue
        s = similarity(ga.get('whole'), gb.get('whole'))
        if s is not None:
            vals.append(s)
    if len(vals) < 20:
        return {'n': len(vals)}
    v = np.sort(np.array(vals))
    return {'n': int(len(v)), 'mean': float(v.mean()), 'std': float(v.std()),
            'quantiles': [round(float(x), 5) for x in np.quantile(v, np.linspace(0, 1, 200))]}


def build(folder, video, out_dir=None, progress=None, steps=None):
    """Make the evidence of an assembled match (see the module doc); returns the Evidence."""
    from .. import manifest as mf
    say = progress or (lambda f, text: None)
    folder = Path(folder)
    asm = folder/'assembly'
    started = time.time()
    fp, npz_path, json_path, thumbs_path = _paths(folder, out_dir)
    index = json.loads((asm/'match.json').read_text(encoding='utf-8'))
    try:
        together = json.loads((asm/'together.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        together = {}
    folders = {s['index']: folder/'segments'/s['key'] for s in index['segments']}
    timings = {}
    t0 = time.time()
    rows, keys, size = cr.sample(index, mf.read_result, folders, progress=lambda f, text: say(.25*f, text))
    timings['sample'] = round(time.time()-t0, 1)
    keep = cr.clean(rows)
    idx = cr.thin(np.flatnonzero(keep))
    frag_all = cr.fragment_of_rows(rows, keys, index)
    thumbs = cr.choose_thumbs(rows, keep, frag_all)
    t0 = time.time()
    crops, got, strips = cr.extract(video, rows, idx, thumbs, progress=lambda f, text: say(.25+.25*f, text))
    timings['video'] = round(time.time()-t0, 1)
    idx, crops = idx[got], crops[got]
    R = rows[idx]
    t0 = time.time()
    net, info = md.train(crops, R, cr.C, steps=steps or md.STEPS, progress=lambda f, text: say(.5+.4*f, text))
    timings['train'] = round(time.time()-t0, 1)
    if net is None:
        emb = np.zeros((len(R), md.DIM), np.float32)
        gal = {}
    else:
        t0 = time.time()
        emb = md.embed(net, crops)
        timings['embed'] = round(time.time()-t0, 1)
        del net
        frag_rows = {j: frag_all[int(i)] for j, i in enumerate(idx) if int(i) in frag_all}
        gal = galleries(R, emb, frag_rows)
    del crops
    team_of = {r['matchId']: r.get('team') for r in index.get('roster') or []}
    scale = negative_scale(gal, together, team_of)
    meta = {'version': VERSION, 'fingerprint': fp, 'model': info, 'scale': scale,
            'samples': int(len(rows)), 'cleanSamples': int(keep.sum()), 'crops': int(len(R)),
            'fragments': len(gal), 'thumbs': len(strips), 'videoSize': list(size) if size else None,
            'timings': timings, 'seconds': round(time.time()-started, 1)}
    names = sorted(gal)
    arrays = {'rows': R.astype(np.float32), 'emb': emb.astype(np.float16), 'keys': np.array(keys),
              'gal_names': np.array(names)}
    for part in ('head', 'tail', 'whole'):
        offs, mats = [0], []
        for f in names:
            E = gal[f].get(part)
            n = 0 if E is None else len(E)
            if n:
                mats.append(E.astype(np.float16))
            offs.append(offs[-1]+n)
        arrays[f'gal_{part}'] = np.concatenate(mats) if mats else np.zeros((0, md.DIM), np.float16)
        arrays[f'gal_{part}_offs'] = np.array(offs, np.int64)
    _atomic_npz(npz_path, **arrays)
    if strips:
        tn = sorted(strips)
        _atomic_npz(thumbs_path, names=np.array(tn),
                    jpeg=np.frombuffer(b''.join(strips[f] for f in tn), np.uint8),
                    offs=np.cumsum([0]+[len(strips[f]) for f in tn]).astype(np.int64))
    _atomic_json(json_path, meta)
    say(1.0, 'Identity evidence ready')
    return Evidence(gal, meta, R, emb, keys)


def load(folder, out_dir=None, fp=None, with_rows=False):
    """The stored evidence of the match as it is now (fingerprint), or None."""
    try:
        fp, npz_path, json_path, _ = _paths(folder, out_dir, fp)
        meta = json.loads(Path(json_path).read_text(encoding='utf-8'))
        if meta.get('fingerprint') != fp or meta.get('version') != VERSION:
            return None
        with np.load(npz_path, allow_pickle=False) as z:
            names = [str(n) for n in z['gal_names']]
            gal = {f: {} for f in names}
            for part in ('head', 'tail', 'whole'):
                E = z[f'gal_{part}'].astype(np.float32)
                offs = z[f'gal_{part}_offs']
                for k, f in enumerate(names):
                    a, b = int(offs[k]), int(offs[k+1])
                    gal[f][part] = E[a:b] if b > a else None
            rows = z['rows'].astype(np.float64) if with_rows else None
            emb = z['emb'].astype(np.float32) if with_rows else None
            keys = [str(k) for k in z['keys']] if with_rows else None
    except (OSError, ValueError, KeyError):
        return None
    return Evidence(gal, meta, rows, emb, keys)


def stored_fingerprint(folder, out_dir=None):
    """The fingerprint of the evidence stored for the match as it is now (a quick look at its JSON), or None."""
    try:
        fp, _, json_path, _ = _paths(folder, out_dir)
        meta = json.loads(Path(json_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, KeyError):
        return None
    return fp if meta.get('fingerprint') == fp and meta.get('version') == VERSION else None


def identity_key(evidence):
    """What the people (fullmatch/persons.py) depend on of the evidence: its fingerprint and, when it has shirt
    numbers, theirs; None without evidence."""
    if evidence is None:
        return None
    fp = (evidence.meta or {}).get('fingerprint')
    nfp = getattr(evidence, 'numbers_fp', None)
    return f'{fp}+{nfp}' if fp and nfp else fp


def stored_key(folder, out_dir=None):
    """identity_key() of the evidence and numbers stored for the match as it is now (quick looks at their JSON)."""
    fp = stored_fingerprint(folder, out_dir)
    if fp is None:
        return None
    from . import numbers
    nfp = numbers.stored_fingerprint(folder, fp, out_dir) if numbers.ENABLED else None
    return f'{fp}+{nfp}' if nfp else fp


def cached(folder, video, out_dir=None, progress=None):
    """The evidence from the cache, built when missing."""
    ev = load(folder, out_dir)
    return ev if ev is not None else build(folder, video, out_dir=out_dir, progress=progress)


def thumb(folder, fragment, out_dir=None):
    """The JPEG strip of a fragment's reference crops, or None."""
    try:
        fp, _, _, thumbs_path = _paths(folder, out_dir)
        with np.load(thumbs_path, allow_pickle=False) as z:
            names = [str(n) for n in z['names']]
            if fragment not in names:
                return None
            k = names.index(fragment)
            offs = z['offs']
            return bytes(z['jpeg'][int(offs[k]):int(offs[k+1])])
    except (OSError, ValueError, KeyError):
        return None
