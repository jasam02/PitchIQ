"""The home page (index.html #home, home.js): every uploaded video as a match, with a thumbnail, whether and how far it
was analysed, and the setup asked before a full-match analysis.

Read: uploads/ (the uploaded videos; their names in uploads/index.json) and runs/<key>/, key = the upload's file name
stem (the first 16 hex of its SHA-256: server.Video names its run folder so). A video's analyses are its Segment runs
(a run folder with result.json) and its full matches (runs/<key>/matches/<id>/manifest.json: state, segments, assembly).
Nothing is analysed here.

Written only when the page asks (a match's own folder, runs/<key>/home/):
- thumb.jpg: one frame of the video at a random time between 10% and 90% of it, chosen once (a new one only when the
  file is deleted), 480 px wide;
- meta.json: the video's duration, frame rate and size (read once, kept while the file's size and time stay the same).
The setup (POST /api/home/setup) goes where the rest of the app reads it: the coaching team settings of both teams
(soccer/coaching/store.py: age group, playing level, format, playing style; before an analysis nobody knows which kit
will be team A, and a match's two teams play the same age group and format, so both get it and the coaching report's
setup refines one team later) and the video's run settings (runs/<key>/settings.json: the footage, which preselects the
Analyze dock's footage switch, and the team size of the format, maxPerTeam: 9 for 9 a side, which the analysis keeps
as the team's places, fullmatch/persons.places_of).
"""
import json
import os
import random
import re
import time
import uuid
from pathlib import Path

KEY = re.compile(r'^[0-9a-f]{16}$')
THUMB_W = 480
SEGMENT_RUN = re.compile(r'^\d{8}-\d{6}-[0-9a-f]{6}$')
RUNNING = ('running', 'assembling')
STOPPED = ('planned', 'paused', 'stopped', 'failed')


def key_of(file):
    """The run folder key of an upload's file name, or None."""
    stem = Path(str(file)).stem
    return stem if KEY.fullmatch(stem) else None


def _atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{uuid.uuid4().hex[:8]}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)


def video_meta(path, cache_dir):
    """{'duration', 'fps', 'width', 'height'} of a video (OpenCV), cached in cache_dir/meta.json while the file's size
    and modification time stay the same; None when it cannot be read."""
    path, cache = Path(path), Path(cache_dir)/'meta.json'
    try:
        st = path.stat()
    except OSError:
        return None
    stamp = [st.st_size, st.st_mtime_ns]
    try:
        hit = json.loads(cache.read_text(encoding='utf-8'))
        if hit.get('stamp') == stamp:
            return hit['meta']
    except (OSError, ValueError, KeyError):
        pass
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return None
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        meta = {'duration': round(frames/fps, 2) if fps > 0 else None, 'fps': round(fps, 3) if fps > 0 else None,
                'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0), 'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)}
    finally:
        cap.release()
    try:
        _atomic_write(cache, json.dumps({'stamp': stamp, 'meta': meta}).encode('utf-8'))
    except OSError:
        pass
    return meta


def thumb(path, cache_dir, rng=None):
    """The thumbnail JPEG (bytes) of a video: cache_dir/thumb.jpg, made once from a frame at a random time between 10%
    and 90% of the video; None when no frame can be read."""
    cache = Path(cache_dir)/'thumb.jpg'
    try:
        return cache.read_bytes()
    except OSError:
        pass
    import cv2
    rng = rng or random.Random()
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return None
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        img = None
        for _ in range(3):                     # a frame the decoder cannot seek to: another time
            if frames > 10:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(frames*rng.uniform(.1, .9)))
            ok, img = cap.read()
            if ok and img is not None and img.size:
                break
            img = None
    finally:
        cap.release()
    if img is None:
        return None
    h, w = img.shape[:2]
    if w > THUMB_W:
        img = cv2.resize(img, (THUMB_W, max(1, round(h*THUMB_W/w))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        return None
    data = buf.tobytes()
    try:
        _atomic_write(cache, data)
    except OSError:
        pass
    return data


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def analysis(run_dir):
    """What was analysed of a video: {'state': 'full' | 'running' | 'stopped' | 'segments' | 'none', 'segments' (Segment
    runs with a result), 'full' (the full match the page opens: the newest assembled one, else the newest one), and
    'progress' (segments done / all, a running or stopped match)}."""
    run_dir = Path(run_dir)
    segments = 0
    if run_dir.is_dir():
        for d in run_dir.iterdir():
            if d.is_dir() and SEGMENT_RUN.fullmatch(d.name) and (d/'result.json').is_file():
                segments += 1
    matches = []
    for m in sorted((run_dir/'matches').glob('*/manifest.json')) if (run_dir/'matches').is_dir() else []:
        doc = _read_json(m)
        if not isinstance(doc, dict):
            continue
        segs = doc.get('segments') or []
        done = sum(1 for s in segs if isinstance(s, dict) and s.get('state') == 'done')
        assembled = (doc.get('assembly') or {}).get('state') == 'complete' and (m.parent/'assembly'/'match.json').is_file()
        matches.append({'id': doc.get('matchId') or m.parent.name, 'state': doc.get('state'), 'created': doc.get('created'),
                        'updated': doc.get('updated'), 'segments': len(segs), 'done': done, 'assembled': assembled,
                        'duration': (doc.get('video') or {}).get('duration')})
    matches.sort(key=lambda q: str(q.get('created') or ''))
    assembled = [q for q in matches if q['assembled']]
    running = [q for q in matches if q['state'] in RUNNING]
    full = assembled[-1] if assembled else (matches[-1] if matches else None)
    if running:
        state, full = 'running', running[-1]
    elif assembled:
        state = 'full'
    elif matches and matches[-1]['state'] in STOPPED:
        state = 'stopped'
    elif segments:
        state = 'segments'
    else:
        state = 'none'
    progress = None
    if full is not None and state in ('running', 'stopped') and full['segments']:
        progress = round(full['done']/full['segments'], 3)
    return {'state': state, 'segments': segments, 'full': full, 'progress': progress, 'matches': len(matches)}


def listing(uploads, runs_root, uploaded):
    """The home page's matches: one per uploaded video (uploaded: server.uploaded_videos(), newest first), with its
    analysis, its size and duration and when it was uploaded."""
    out = []
    for u in uploaded:
        key = key_of(u['file'])
        if key is None:
            continue
        path = Path(uploads)/u['file']
        run_dir = Path(runs_root)/key
        try:
            added = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(path.stat().st_mtime))
        except OSError:
            continue
        a = analysis(run_dir)
        meta = video_meta(path, run_dir/'home')
        out.append({'file': u['file'], 'key': key, 'name': u.get('name') or u['file'], 'sizeMB': u.get('sizeMB'),
                    'added': added, 'video': meta, 'analysis': a,
                    'thumb': f"/api/home/thumb?file={u['file']}"})
    return out


SETUP_FIELDS = ('ageGroup', 'playingLevel', 'format', 'style', 'federation')


def read_setup(run_dir):
    """The setup the page shows before a full-match analysis: team A's coaching settings (age group, level, format,
    style, federation; both teams get the same from here) and the footage of the video's run settings."""
    from soccer.coaching import store
    run_dir = Path(run_dir)
    try:
        team = (store.read_settings(run_dir).get('teams') or {}).get('A') or {}
    except Exception:            # noqa: BLE001 - an unreadable settings file: the form starts empty
        team = {}
    saved = _read_json(run_dir/'settings.json') or {}
    return {k: team.get(k) for k in SETUP_FIELDS} | {'footage': saved.get('footage')}


def save_setup(run_dir, body, validate, meta):
    """Save the setup of a video before its full-match analysis: the coaching settings of both teams (store.
    save_team_settings: cleaned and validated; refused with the problems) and the footage into the video's run settings
    (server.validate, merged with what is saved). Returns read_setup()."""
    from soccer.coaching import store
    run_dir = Path(run_dir)
    raw = {}
    for k in SETUP_FIELDS:
        if body.get(k) not in (None, ''):
            raw[k] = body[k]
    if raw:
        current = store.read_settings(run_dir).get('teams') or {}
        for team in ('A', 'B'):
            block = dict(current.get(team) or {})
            block.update(raw)
            store.save_team_settings(run_dir, team, block)
    fmt = body.get('format') if isinstance(body.get('format'), dict) else None
    if body.get('footage') or fmt:
        path = run_dir/'settings.json'
        saved = _read_json(path) or {}
        if body.get('footage'):
            saved['footage'] = body['footage']
        if fmt and isinstance(fmt.get('players'), int):
            saved['maxPerTeam'] = max(5, min(30, fmt['players']))     # the team size a run expects (its 5-30 range)
        settings = validate(saved, meta)
        run_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write(path, json.dumps(settings, indent=2).encode('utf-8'))
    return read_setup(run_dir)
