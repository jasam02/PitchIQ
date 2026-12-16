"""The team players WITHOUT an identity of a full match ('A-?', 'B-?': a detection the tracker gave a team but no
person), on the samples of its MatchData (soccer/moments/data.py), for the match state's team checks.

Why: the match data keeps only players with an identity (and, on a match-kits run, anonymous per-track players). At a
goal celebration pro broadcasts lose most identities until the next segment starts: on Bosnia v Qatar (Dec 10) team B
fell from 7 identified players to 1 (and to 0 at the own goal) while the detector still saw 17-19 team-labelled players
in every frame, so the kick-off after both goals was not recognised and both goals were lost. The same thin margin was
measured at BAR-RMA goals 1 and 3, three CAN-ISL goals and Bosnia's 3-1 (one team under 3 identified players for 30-84%
of the time from the goal to its kick-off).

What: per sample, every team-labelled player or keeper the frame names without an identity, seen (not carried), with a
pitch position of confidence MIN_PITCH_CONF or more and an uncertainty under MAX_SIGMA_M (the match data's own rules),
its position smoothed and its velocity measured along its own segment track exactly as the match data does for people
(the same _Collector, the same sampling: the samples line up one to one). A match-kits run already holds these players as
anonymous people (data.py): it gets none here.

Cache: assembly/intel/crowd-<fp16>.npz, keyed by the match data's source fingerprint and VERSION; built once when the
match state is first made (reading the views: about as long as building the match data)."""
import gzip
import hashlib
import json
import time
from pathlib import Path

import numpy as np

VERSION = 1
PREFIX = 'crowd-'
TEAM_CODES = {'A': 1, 'B': 2}


class Crowd:
    """CSR by sample: ptr[s]..ptr[s+1] rows of team (1 A, 2 B), keeper, x, y, vx, vy, sigma (metres, m/s)."""

    def __init__(self, arrays):
        for k in ('t', 'frame', 'ptr', 'team', 'keeper', 'x', 'y', 'vx', 'vy', 'sigma'):
            setattr(self, k, arrays[k])

    def rows(self, s):
        return slice(int(self.ptr[s]), int(self.ptr[s+1]))

    def matches(self, data):
        """Does it line up with this MatchData's samples (same frames)?"""
        return len(self.frame) == len(data.frame) and bool(np.array_equal(self.frame, data.frame))


def fingerprint(folder):
    from soccer.moments import data as md
    return hashlib.sha256(f'crowd-{VERSION}|{md.source_fingerprint(folder)}'.encode()).hexdigest()


def build(folder, progress=None):
    """The Crowd of an assembled match (None on a match-kits run: its data holds these players already)."""
    from soccer.moments import data as md
    folder = Path(folder)
    if md.match_kits(folder):
        return None
    asm = folder/'assembly'
    index = json.loads((asm/'match.json').read_text(encoding='utf-8'))
    size = index.get('pitchSize') or {}
    length, width = float(size.get('length') or 105.0), float(size.get('width') or 68.0)
    col = md._Collector(length, width, {}, anonymous=True)
    for seg in index['segments']:
        view = json.loads(gzip.decompress((asm/seg['view']).read_bytes()).decode('utf-8'))
        for f in view.get('frames') or []:
            if seg['cut0'] <= f['frame'] < seg['cut1']:
                # only the players without an identity (each becomes one anonymous person per segment track)
                people = [p for p in f.get('people') or [] if p.get('id') is None]
                col.add_frame(dict(f, people=people), seg['index'])
        del view
        if progress:
            progress(seg['index']+1, len(index['segments']))
    periods = [{'index': p['index'], 'start': p['start'], 'end': p['end']} for p in index['periods']]
    arrays, _, _ = col.finish(float(index['video']['fps']), periods, {})
    team = np.array([TEAM_CODES.get(p.get('team'), 0) for p in col.people], dtype=np.int8)
    keeper = np.array([p.get('role') == 'GOALKEEPER' for p in col.people], dtype=bool)
    pid = arrays['pid']
    return Crowd({'t': arrays['t'], 'frame': arrays['frame'], 'ptr': arrays['obsPtr'],
                  'team': team[pid] if len(pid) else np.zeros(0, np.int8),
                  'keeper': keeper[pid] if len(pid) else np.zeros(0, bool),
                  'x': arrays['x'], 'y': arrays['y'], 'vx': arrays['vx'], 'vy': arrays['vy'], 'sigma': arrays['sigma']})


def save(crowd, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.tmp.npz')
    np.savez_compressed(tmp, **{k: getattr(crowd, k) for k in ('t', 'frame', 'ptr', 'team', 'keeper', 'x', 'y', 'vx',
                                                               'vy', 'sigma')})
    for attempt in range(20):
        try:
            tmp.replace(path)
            return path
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(.05*(attempt+1))


def load(path):
    with np.load(path, allow_pickle=False) as z:
        return Crowd({k: z[k] for k in z.files})


def cached(folder, data=None, progress=None):
    """The match's Crowd from assembly/intel/crowd-<fp16>.npz, built (and older ones removed) when missing; None on a
    match-kits run, or when it does not line up with `data`."""
    folder = Path(folder)
    from soccer.moments import data as md
    if md.match_kits(folder):
        return None
    fp = fingerprint(folder)
    path = folder/'assembly'/'intel'/f'{PREFIX}{fp[:16]}.npz'
    crowd = None
    if path.is_file():
        try:
            crowd = load(path)
        except (OSError, ValueError, KeyError):
            crowd = None
    if crowd is None:
        crowd = build(folder, progress=progress)
        if crowd is None:
            return None
        save(crowd, path)
        for old in path.parent.glob(f'{PREFIX}*.npz'):
            if old != path:
                try:
                    old.unlink()
                except OSError:
                    pass
    if data is not None and not crowd.matches(data):
        return None
    return crowd
