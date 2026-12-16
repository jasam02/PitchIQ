"""Attacking play over a whole assembled match (soccer/attacking.py): shots with their outcome, corners with what came
of them, and entries into the final third and the penalty area by channel. Nothing is detected or tracked again: it is
read from the saved ball and player positions, the match's people, its state and its possession record.

Inputs, as the key-moments report prepares them (soccer/moments/report.analyse): the match's MatchData (5 Hz players,
the ball, the camera) with the coach's and the match's people corrections, the halftime's directions, the open-play mask
and the state's restarts; the action layer over it (soccer/moments/actions.py: the ball at players' feet); and the raw
frame table of possession v2 (fullmatch/possession_match.frame_table: the ball at the full frame rate and the people
near it, read once from the views and shared with possession v2).

Cache: assembly/intel/attacking-<fp>.json, keyed by everything above (the views and index through the table and the
data's fingerprints, the people, the corrections, the state, the halftime, the possession record) and the code of the
rule module and of this one, so a correction or a new rule makes it again and nothing else does. Building it takes
seconds once the table exists (about a minute to read the views when it does not).

The coach's checks of the shots ("Shot" / "Not a shot" on the page) are kept apart, in assembly/intel/
attacking_checks.json ({'version', 'shots': {<key>: 'shot' | 'not'}}, a shot's key its strike time to the hundredth and
its team, as shot_key()), so checking a shot never makes the analysis again; the page counts a likely shot unless it
was marked 'not', a possible one when it was marked 'shot'. A check whose shot is no longer in the analysis (rebuilt
after a correction) stays in the file and is simply not shown."""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

VERSION = 2
PREFIX = 'attacking-'
CHECKS = 'attacking_checks.json'          # not under PREFIX: build() removes older attacking-*.json files
VERDICTS = ('shot', 'not')
_checks_lock = threading.Lock()


def _sha(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def _code_sha():
    here = Path(__file__).resolve()
    soccer = here.parent.parent/'soccer'
    h = hashlib.sha256()
    files = [here, soccer/'attacking.py', soccer/'moments'/'actions.py', soccer/'xg.py',
             here.parent.parent/'models'/'xg.json'] + sorted((soccer/'events').glob('*.py'))
    for p in files:
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(str(p).encode())
    return h.hexdigest()[:16]


def key_of(folder, snap):
    """The cache key of the match as it is now (cheap: no views or positions are read), or None without its state."""
    from soccer.moments import data as md
    from . import halftime as ht, intel, possession_match as pm
    if not snap or snap.get('state') is None:
        return None
    folder = Path(folder)
    rec = None
    try:
        rec = pm.latest(folder, snap)
    except Exception:   # noqa: BLE001 - without the possession record the phases come from the segments' record
        rec = None
    state = snap['state']
    parts = {'version': VERSION, 'code': _code_sha(), 'table': pm.table_fingerprint(snap['index']),
             'data': md.source_fingerprint(folder)[:16], 'people': intel.people_fingerprint(snap['auto'], snap['items']),
             'halftime': ht.fingerprint(snap['halftime']), 'masks': intel.masks_fingerprint(snap),
             'clock': snap['halftime'].get('clock'),
             'state': _sha(state.get('events'), state.get('timeline'))[:16],
             'possession2': (rec or {}).get('fingerprint')}
    return _sha(parts)[:16]


def path_of(folder, key):
    return Path(folder)/'assembly'/'intel'/f'{PREFIX}{key}.json'


def latest(folder, snap):
    """The stored analysis of the match as it is now, or None (none stored, or made from other inputs or code)."""
    key = key_of(folder, snap)
    if key is None:
        return None
    path = path_of(folder, key)
    if not path.is_file():
        return None
    try:
        out = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return out if isinstance(out, dict) and out.get('key') == key and out.get('version') == VERSION else None


def prepared(folder, snap, progress=None):
    """(data, engine): the match's MatchData under its people, halftime, open play, state and possession record, and the
    key-moments engine over it (the same preparation as soccer/moments/report.analyse, without its detectors)."""
    from soccer.moments import data as md, report as mr
    from soccer.moments.engine import Engine
    from . import gamestate as gs, halftime as ht
    data = md.match_data(folder, progress=progress)
    data.folder = Path(folder)
    _, aliases, excluded, teams, snap2 = mr._corrections(folder)
    md.apply_corrections(data, aliases, excluded, teams)
    snap = snap2 if snap2 is not None else snap
    if snap is not None:
        shown = (snap.get('people') or {}).get('people') or {}
        for p in data.people:
            p['display'] = (shown.get(p['id']) or {}).get('display') or ''
        ht.apply_to_data(data, snap['index'], snap['halftime'])
        if snap.get('masks'):
            data.open_play = gs.eligible(gs.mask_at(snap['masks'], data.t), 'open_play')
        data.match_state = snap.get('state')
        rec = mr.possession_v2(folder, snap)
        if rec is not None:
            md.apply_possession_v2(data, rec)
    return data, Engine(data)


def build(folder, snap, progress=None):
    """The match's attacking analysis (cached; see the module doc). progress(fraction, text)."""
    from soccer import attacking as sa
    from . import possession_match as pm
    folder = Path(folder)
    say = progress or (lambda f, text: None)
    key = key_of(folder, snap)
    if key is None:
        raise ValueError('The match state is not built yet.')
    hit = latest(folder, snap)
    if hit is not None:
        return hit
    started = time.perf_counter()
    T, _ = pm.frame_table(folder, snap['index'], progress=lambda f, text: say(.05+.6*f, text))
    say(.7, 'Reading the match')
    data, engine = prepared(folder, snap)
    say(.85, 'Finding shots, corners and entries')
    out = sa.analyse(T, data, engine, snap['state'])
    out.update(version=VERSION, key=key, seconds=round(time.perf_counter()-started, 2))
    path = path_of(folder, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(out, separators=(',', ':'), allow_nan=False), encoding='utf-8')
    tmp.replace(path)
    for old in path.parent.glob(f'{PREFIX}*.json'):
        if old != path:
            try:
                old.unlink()
            except OSError:
                pass
    say(1.0, 'Ready')
    return out


# ---------------------------------------------------------------- the coach's checks of the shots
def shot_key(shot):
    """The key of a shot in the checks: '<strike time to the hundredth>|<team>'."""
    return f"{float(shot['t']):.2f}|{shot['team']}"


def checks_path(folder):
    return Path(folder)/'assembly'/'intel'/CHECKS


def checks(folder):
    """{shot key: 'shot' | 'not'} as the coach left them ({} when none)."""
    try:
        raw = json.loads(checks_path(folder).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    items = raw.get('shots') if isinstance(raw, dict) else None
    return {str(k): v for k, v in (items or {}).items() if v in VERDICTS} if isinstance(items, dict) else {}


def set_check(folder, key, verdict):
    """Store the coach's check of one shot: verdict 'shot', 'not', or None to clear it. Returns all the checks."""
    if not isinstance(key, str) or not re.fullmatch(r'\d{1,6}\.\d{2}\|[AB]', key):
        raise ValueError('A shot is named by its time and team, as "1234.56|A".')
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError('A check is "shot", "not" or null.')
    with _checks_lock:
        items = checks(folder)
        if verdict is None:
            items.pop(key, None)
        else:
            items[key] = verdict
        path = checks_path(folder)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'version': 1, 'shots': items}, sort_keys=True), encoding='utf-8')
        tmp.replace(path)
    return items
