"""Full Match Mode's routes in the review server (registered by server.main; nothing here runs on a Segment run).

    GET  /api/match                  the open video's matches, the one being processed, the resumable one, the computer
    POST /api/match/plan             what a full match would be: periods, segments, workers, estimated time, disk, calibration
                                     ({start, end, halftime, hydration: up to 2 [start, end] breaks inside the halves,
                                     processed but left out of the analysis (fullmatch/halftime.py), workers, settings})
    POST /api/match/kits/find        {start, end, halftime, settings}: the match's kits (fullmatch/kits.py), on a thread,
                                     into runs/<video>/kits.json; GET /api/match/kits: where that is
    POST /api/match/kits/choice      {use?, swap?}: use them for every segment of the next match / swap A and B
    POST /api/match/start            plan and start it (the processing settings and keyframes are the dock's, validated like a run)
    POST /api/match/pause            no new segments; the running ones finish and are kept
    POST /api/match/stop             cancel the running segments (they go back to pending); finished ones are kept
    POST /api/match/resume           continue a paused, stopped, failed or interrupted match: only what is missing
    GET  /api/match/status           progress, ETA, workers, resources of the match being processed (or the last one)
    GET  /api/match/intel            the match's state timeline, events, masks and halftime (fullmatch/intel.py)
    POST /api/match/intel/build      make them (the match data once, about a minute; then seconds), on a thread
    POST /api/match/halftime         {match, mode, firstHalfEnd, secondHalfStart, teamAFirstHalf, hydration?}: the coach's
                                     halftime and hydration breaks
    POST /api/match/halftime/reset   back to the plan's break and the inferred direction
    POST /api/match/event            {match, kind: confirm|retype|move|remove|add|state, ...}: an event correction
    POST /api/match/event/remove     {match, cid}: undo one
    POST /api/possession2/build      {match}: the match's possession v2 record (fullmatch/possession_match.py), on a
                                     thread: the match state first when it is missing, then the frame table (about a
                                     minute once), then the decode (seconds); GET /api/possession2?match= is server.py's
    POST /api/attacking/check        the coach's check of one shot {match, key, verdict}: 'shot', 'not' or null
    GET  /api/attacking?match=       the match's shots, corners and entries (fullmatch/attacking.py), made on a thread
                                     when missing (the match state first; the frame table once); POST /api/attacking/build
                                     {match} makes it again after a failure

One match is processed at a time, on the whole computer: while it runs the server refuses Segment runs (they would share
the GPU) and frees its own detectors and embedder (the workers load theirs; the server reloads its pair afterwards).
A match the server did not finish (closed, crashed) is found at start and shown as resumable; its segments that verify
on disk are kept.
"""
import json
import math
import os
import threading
import time
from pathlib import Path

from flask import jsonify, request

from . import kits as match_kits
from . import manifest as mf
from . import plan as planning
from . import scheduler as sch
from . import system

THROUGHPUT_FILE = '_match_throughput.json'   # runs/_match_throughput.json: this computer's measured aggregate fps per worker count
COACHING_RUN = 'match-'                      # the run name of a match's coaching report (fullmatch.coaching.run_name)
RESTATE_KINDS = ('merge', 'split', 'different', 'exclude', 'include', 'team', 'keeper', 'confirm', 'substitution')
ROLL_SECONDS = mf.ROLL_SECONDS


def measured_throughput(runs):
    try:
        return json.loads((Path(runs)/THROUGHPUT_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def remember_throughput(runs, workers, fps):
    data = measured_throughput(runs)
    data[str(int(workers))] = round(float(fps), 2)
    try:
        mf.write_json(Path(runs)/THROUGHPUT_FILE, data)
    except OSError:
        pass


def calibration_status(settings, segments, fps, discovery=None):
    """Which segments have a calibration keyframe within reach (inside their processed frames or ROLL_SECONDS of them):
    those are anchored by it; the others rely on the automatic calibration, which a high, wide camera can get wrong.
    discovery: {'runs', 'seconds', ...} when the calibration discovery will look for keyframes first (calibration.py)."""
    times = sorted(float(c['time']) for c in settings.get('calibrations') or [])
    anchored = []
    for s in segments:
        t0, t1 = s.proc0/fps-ROLL_SECONDS, s.proc1/fps+ROLL_SECONDS
        if any(t0 <= t <= t1 for t in times):
            anchored.append(s.index)
    n = len(segments)
    out = {'keyframes': len(times), 'segments': n, 'anchored': len(anchored), 'anchoredSegments': anchored,
           'automatic': n-len(anchored), 'discovery': discovery,
           'note': ('Every segment has a calibration keyframe within reach.' if len(anchored) == n else
                    f'{n-len(anchored)} of {n} segments have no calibration keyframe within 15 s and rely on the automatic '
                    'calibration. On a high, wide camera that can place players metres off; add keyframes in the stretches '
                    'that matter, or check the calibration report after the run.')}
    if discovery and discovery.get('runs'):
        out['note'] = (f'{n-len(anchored)} of {n} segments have no calibration keyframe within 15 s: PitchIQ first looks for '
                       f"their calibration automatically (about {max(1, round(discovery['seconds']/60))} min: frames across the "
                       'match, kept only where they agree with one camera position). Segments it cannot anchor safely keep the '
                       'per-segment calibration and are listed when it ends.')
    return out


def parse_periods(body, meta):
    duration = float(meta['duration'])
    ranges = body.get('ranges')
    if ranges:
        return planning.periods(duration, ranges=[(float(a), float(b)) for a, b in ranges])
    halftime = body.get('halftime')
    return planning.periods(duration, body.get('start'), body.get('end'),
                            (float(halftime[0]), float(halftime[1])) if halftime else None)


def register(app, context):
    """context: 'video' () -> the open server.Video or None; 'single_busy' () -> a Segment run is processing;
    'validate' (payload, meta) -> clean run settings (server.validate); 'check_models' (settings) raises ValueError when
    a model they turn on is not installed (server.refuse_missing_models, optional); 'release_models', 'preload_models' (); 'runs'
    the runs folder; 'seeds' (video) -> the corrections' remembered people (or None); 'read_only' (optional): a view-only
    server (the demo) that changes no manifest. Sets context['match_busy'] and context['match_status'] (the status of the
    match being processed, as GET /api/match/status gives it, or None)."""
    lock = threading.RLock()
    active = {'scheduler': None, 'manifest': None}
    runs = Path(context['runs'])

    def busy():
        s = active['scheduler']
        return s is not None and s.mode in ('running', 'pausing', 'stopping', 'assembling')
    kit_jobs = {}    # video key -> {'state': 'finding' | 'error', 'progress', 'stage', 'error'}

    def finding_kits():
        return any(j.get('state') == 'finding' for j in kit_jobs.values())
    context['match_busy'] = lambda: busy() or finding_kits()   # a Segment run would share the server's detector
    context['match_status'] = lambda: current_status()

    # A match the server left running (closed or crashed mid-run) is interrupted: resumable, not running. A view-only
    # server changes no manifest (a match another process is running stays running).
    for path in ([] if context.get('read_only') else runs.glob('*/matches/*/manifest.json')):
        try:
            m = mf.Manifest.load(path)
            if m.data['state'] in ('running', 'assembling'):
                m.set_state('stopped', reason='interrupted: the app was closed while it ran')
        except (OSError, ValueError, KeyError, TypeError):
            continue

    def clean_settings(payload, meta):
        """The dock's processing settings and keyframes, checked exactly as a Segment run's (start/length are the plan's)."""
        body = dict(payload.get('settings') or {})
        body.update(start=0, seconds=min(60.0, float(meta['duration'])))
        settings = context['validate'](body, meta)
        for key in ('start', 'seconds', 'continueIdentities'):
            settings.pop(key, None)
        return settings

    def workers_for(choice, snap):
        if choice in (None, 'auto', 'AUTO'):
            count, why = system.auto_workers(snap)
            return {'mode': 'auto', 'count': count, 'limits': why['limits'], 'binding': why['binding'], 'note': None}
        count, note = system.allowed(int(choice), snap)
        return {'mode': str(int(choice)), 'count': count, 'note': note,
                'experimental': int(choice) > system.AUTO_MAX}

    def describe(body):
        v = context['video']()
        if v is None:
            raise ValueError('Upload or open a video first.')
        meta = v.meta
        periods = parse_periods(body, meta)
        from . import halftime as ht
        hydration = ht.clean_hydration(body.get('hydration'), periods)   # processed as usual, left out of the analysis
        segment_s = float(body.get('segmentSeconds', planning.SEGMENT_S))
        pad_s = float(body.get('padSeconds', planning.PAD_S))
        if not 30 <= segment_s <= planning.SEGMENT_S or not 0 <= pad_s <= 15:
            raise ValueError('Segments must be 30-180 s and the context 0-15 s.')
        segments = planning.plan(meta['frames'], meta['fps'], periods, segment_s, pad_s)
        settings = clean_settings(body, meta)
        snap = system.snapshot()
        workers = workers_for(body.get('workers'), snap)
        frames = planning.processed_frames(segments)
        measured = measured_throughput(runs)
        anchored = calibration_status(settings, segments, float(meta['fps']))
        mode = 'off' if str(body.get('discovery', 'auto')).lower() == 'off' else 'auto'
        streams = min(sch.DISCOVERY_STREAMS, max(1, (os.cpu_count() or 2)//2))
        runs_discovery = mode == 'auto' and anchored['automatic'] > 0
        discovery = {'mode': mode, 'runs': runs_discovery, 'streams': streams,
                     'seconds': round(system.discovery_seconds(frames, float(meta['fps']), streams)) if runs_discovery else 0}
        low, likely, high = system.estimate_seconds(frames, workers['count'], measured,
                                                    sch.ASSEMBLY_GUESS_S[0]+sch.ASSEMBLY_GUESS_S[1]*len(segments)+discovery['seconds'])
        needed, free = system.disk_needed(frames, len(segments)), system.disk_free(v.directory)
        owned = sum(s.own1-s.own0 for s in segments)
        plan_out = {'periods': [{'start': a, 'end': b, 'name': mf.period_name(i, len(periods))} for i, (a, b) in enumerate(periods)],
                    'hydration': hydration,
                    'segments': len(segments), 'segmentSeconds': segment_s, 'padSeconds': pad_s,
                    'matchSeconds': round(owned/meta['fps'], 1), 'processedSeconds': round(frames/meta['fps'], 1),
                    'workers': workers, 'system': snap,
                    'estimate': {'low': round(low), 'likely': round(likely), 'high': round(high),
                                 'basis': 'this computer' if str(workers['count']) in measured else 'benchmark',
                                 'fps': round(system.throughput(workers['count'], measured), 2)},
                    'disk': {'needed': needed, 'free': free, 'ok': free > 1.2*needed,
                             'neededText': system.human_bytes(needed), 'freeText': system.human_bytes(free)},
                    'calibration': calibration_status(settings, segments, float(meta['fps']), discovery),
                    'kits': kits_answer(v, periods),
                    'video': {k: meta[k] for k in ('name', 'duration', 'fps', 'frames', 'width', 'height')}}
        return v, periods, segments, settings, plan_out

    # ---------- match kits (fullmatch/kits.py): one team kit model for the whole match, found before tracking ----------
    def kits_stored(v):
        try:
            return json.loads((v.directory/'kits.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def same_periods(a, b):
        return len(a) == len(b) and all(abs(float(x[0])-float(y[0])) <= 1.0 and abs(float(x[1])-float(y[1])) <= 1.0
                                        for x, y in zip(a, b))

    def kits_answer(v, periods=None):
        """Where the video's match kits are: none, finding (progress), ready (swatches, votes, use, swapped), refused (the
        reason), error; with periods, whether they were found for those periods (matchesPlan)."""
        with lock:
            job = dict(kit_jobs.get(v.key) or {})
        if job.get('state') == 'finding':
            return {'state': 'finding', 'progress': job.get('progress'), 'stage': job.get('stage')}
        stored = kits_stored(v)
        out = {'state': 'none'}
        if stored and isinstance(stored.get('result'), dict):
            r = stored['result']
            out = {'state': 'ready' if r.get('model') else 'refused', 'use': bool(stored.get('use')) and bool(r.get('model')),
                   'swapped': bool(stored.get('swapped')), 'periods': stored.get('periods'), 'swatches': r.get('swatches'),
                   'votes': r.get('votes'), 'refusal': r.get('refused'), 'samples': r.get('samples'),
                   'separation': r.get('separation'), 'created': stored.get('created'), 'appearance': r.get('appearance'),
                   'overlays': r.get('overlays') or []}
            if periods is not None:
                out['matchesPlan'] = same_periods(stored.get('periods') or [], periods)
        if job.get('state') == 'error':
            out = out | {'state': 'error', 'error': job.get('error')}
        return out

    def chosen_kits(v, periods):
        """The kits a match started now runs with: found for these periods and chosen by the user, else None."""
        stored = kits_stored(v)
        if not stored or not stored.get('use') or not (stored.get('result') or {}).get('model'):
            return None
        if not same_periods(stored.get('periods') or [], periods):
            return None
        return stored['result'] | {'swapped': bool(stored.get('swapped'))}

    @app.get('/api/match/kits')
    def match_kits_get():
        v = context['video']()
        if v is None:
            return jsonify(state='none')
        return jsonify(kits_answer(v))

    @app.post('/api/match/kits/find')
    def match_kits_find():
        body = request.get_json(silent=True) or {}
        try:
            v = context['video']()
            if v is None:
                raise ValueError('Upload or open a video first.')
            periods = parse_periods(body, v.meta)
            settings = clean_settings(body, v.meta)
            with lock:
                if busy():
                    raise ValueError('A full match analysis is running.')
                if context['single_busy']():
                    raise ValueError('A segment run is processing; wait for it or stop it first.')
                if (kit_jobs.get(v.key) or {}).get('state') == 'finding':
                    return jsonify(kits_answer(v, periods))
                kit_jobs[v.key] = {'state': 'finding', 'progress': 0.0, 'stage': 'Loading the detector'}
        except (ValueError, KeyError, TypeError) as error:
            return jsonify(error=str(error)), 400
        key, source, folder = v.key, v.source, v.directory
        detail = int(settings.get('imageSize', 1280))

        def progress(f, text):
            with lock:
                kit_jobs[key] = {'state': 'finding', 'progress': round(float(f), 3), 'stage': text}

        def work():
            try:
                import pipeline
                from download_model import get_model
                resources = pipeline.RESOURCES.load(get_model())
                result = match_kits.learn(source, [{'start': a, 'end': b} for a, b in periods], resources.detector, detail,
                                          progress=progress, embedder=resources.appearance.embed)
                mf.write_json(folder/'kits.json', {'version': match_kits.VERSION, 'periods': [[a, b] for a, b in periods],
                                                   'result': result, 'use': bool(result.get('model')), 'swapped': False,
                                                   'created': mf.now()})
                with lock:
                    kit_jobs.pop(key, None)
            except Exception as error:   # noqa: BLE001 - reported to the page; the match can still run without kits
                import traceback
                traceback.print_exc()
                with lock:
                    kit_jobs[key] = {'state': 'error', 'error': f'The kits could not be found: {error}'}
        threading.Thread(target=work, name='match-kits', daemon=True).start()
        return jsonify(kits_answer(v, periods))

    @app.post('/api/match/kits/choice')
    def match_kits_choice():
        body = request.get_json(silent=True) or {}
        v = context['video']()
        if v is None:
            return jsonify(error='Upload or open a video first.'), 400
        with lock:
            stored = kits_stored(v)
            if not stored or not (stored.get('result') or {}).get('model'):
                return jsonify(error='No match kits were found for this video yet.'), 400
            if 'swap' in body and bool(body['swap']) != bool(stored.get('swapped')):
                stored['result'] = match_kits.swapped(stored['result'])
                stored['swapped'] = bool(body['swap'])
            if 'use' in body:
                stored['use'] = bool(body['use'])
            mf.write_json(v.directory/'kits.json', stored)
        return jsonify(kits_answer(v))

    def matches_of(v):
        out = []
        for m in mf.find(v.directory):
            counts = m.counts()
            out.append({'matchId': m.data['matchId'], 'state': m.data['state'], 'created': m.data['created'],
                        'updated': m.data['updated'], 'reason': m.data.get('reason'), 'segments': counts,
                        'total': len(m.data['segments']), 'periods': m.data['periods'],
                        'compatible': m.data['source'].get('key') == v.key, 'runtime': m.data.get('runtime')})
        return out

    def current_status():
        with lock:
            s = active['scheduler']
            if s is not None:
                return s.status()
        return None

    def after_match(manifest):
        runtime = manifest.data.get('runtime') or {}
        if runtime.get('aggregateFPS') and manifest.data['state'] in ('complete', 'assembling'):
            remember_throughput(runs, runtime.get('workers', 1), runtime['aggregateFPS'])

    def launch(manifest, workers, threads, resume):
        v = context['video']()
        seeds = context['seeds'](v) if v is not None and context.get('seeds') else None

        def finished():
            after_match(manifest)
            context['preload_models']()
        assemble = None
        try:
            from . import assemble as assembly
            assemble = assembly.assemble
        except ImportError:
            assemble = None
        s = sch.MatchScheduler(manifest, workers, threads=threads, assemble=assemble, before_start=context['release_models'],
                               after_stop=finished, seeds=seeds, measured=measured_throughput(runs))
        active['scheduler'], active['manifest'] = s, manifest
        s.start(resume=resume)
        return s

    def coaching_match_id():
        """The match a coaching request is for: ?match= (the page adds it in match playback), else a run named
        'match-<id>' (the match report's run: its evidence frames and its PDF are asked for by run)."""
        if request.args.get('match'):
            return request.args['match']
        run = request.args.get('run') or ''
        if not run and request.method == 'POST':
            try:
                body = request.get_json(silent=True)
            except RecursionError:
                body = None
            run = body.get('run') if isinstance(body, dict) and isinstance(body.get('run'), str) else ''
        return run[len(COACHING_RUN):] if run.startswith(COACHING_RUN) else None

    def coaching_range(values):
        team = values.get('team', 'A')
        if team not in ('A', 'B'):
            raise ValueError('team must be A or B')
        out = []
        for key in ('t0', 't1'):
            x = values.get(key)
            if x in (None, ''):
                out.append(None)
                continue
            x = float(x)
            if not math.isfinite(x):
                raise ValueError(f'{key} must be a number of seconds')
            out.append(x)
        return team, out[0], out[1]

    def coaching_text(store, data, status=200):
        return app.response_class(store.json_text(data), status=status, mimetype='application/json')

    def coaching_inputs(folder):
        """The match coaching report's inputs from the match's state (fullmatch/intel.py): the stoppages, set pieces and
        halftime as 'dead' coach spans (left out of the tactical judgements), the attacking direction from the halftime;
        (None, None) when the state is not built (then the report reads the possession record and the plan's periods)."""
        from . import halftime as ht, intel
        from soccer import team_shape
        snap = intel.snapshot(folder)
        if snap is None or snap.get('state') is None:
            return None, None
        index = snap['index']
        shape = team_shape.clean_settings({'direction': ht.direction_settings(index, snap['halftime'])})
        return intel.dead_spans(snap), shape

    def coaching_report(v, folder, mc, store):
        """GET /api/coaching?match=: one team's match report, as the Segment answer (fullmatch.coaching.report_state)."""
        team, t0, t1 = coaching_range(request.args)
        spans, shape = coaching_inputs(folder)
        return coaching_text(store, mc.report_state(folder, None, team, None, video_dir=v.directory, t0=t0, t1=t1,
                                                    spans=spans, shape_settings=shape))

    def coaching_build(v, folder, mc, store):
        """POST /api/coaching/build?match=: measure the segments (both teams, when not stored) and build the report on a
        background thread, one match build at a time (409 while another runs)."""
        body = request.get_json(silent=True) or {}
        team, t0, t1 = coaching_range(body)
        spans, shape = coaching_inputs(folder)
        out = mc.start_build(folder, None, team, None, video_dir=v.directory, t0=t0, t1=t1, force=bool(body.get('force')),
                             spans=spans, shape_settings=shape)
        return coaching_text(store, out, 409 if out.get('state') == 'busy' else 200)

    def coaching_settings_get(v, folder, mc, store):
        """GET /api/coaching/settings?match=: the match's coaching settings (its own file, else the video's without the
        confirmed roles, which name a Segment run's ids), and each team's measured roles once its roles file is stored."""
        settings, info = mc.match_settings(v.directory, folder)
        inferred = {}
        for team in ('A', 'B'):
            try:
                spans, shape = coaching_inputs(folder)
                inferred[team] = mc.report_state(folder, None, team, settings, video_dir=v.directory, make=False,
                                                 spans=spans, shape_settings=shape).get('inferred')
            except Exception:   # noqa: BLE001 - the roles editor then shows no measured role
                inferred[team] = None
        return coaching_text(store, {'run': mc.run_name({'matchId': folder.name}), 'settings': settings, 'inferred': inferred,
                                     'squads': [], 'links': [], 'matchDate': None, 'source': info})

    def coaching_settings_post(v, folder, mc, store):
        """POST /api/coaching/settings?match= {team, settings}: one team's block saved in the match's own settings file
        (assembly/coaching/coaching_settings.json); squads are not linked to a match."""
        body = request.get_json(silent=True) or {}
        team, raw = body.get('team'), body.get('settings')
        if team not in ('A', 'B') or not isinstance(raw, dict):
            raise ValueError('Send {team: A or B, settings: the team settings object}.')
        if raw.get('squad'):
            return jsonify(error='Squads and progress are not linked to a full match yet; save the team without a squad.'), 400
        try:
            saved = store.save_team_settings(mc.settings_dir(folder), team, raw, squad_exists=lambda squad: False)
        except store.SettingsRefused as error:
            return coaching_text(store, {'error': f'The settings were not saved: {error}', 'problems': error.problems}, 400)
        except store.SettingsUnreadable as error:
            return jsonify(error=str(error)), 503
        return coaching_text(store, {'ok': True, 'settings': saved['settings'], 'stale': saved['stale'], 'squad': None, 'note': None})

    def coaching_spans_get(v, folder, mc, store):
        """GET /api/coaching/spans for a match: none (coach-marked possession is a Segment run's)."""
        return coaching_text(store, {'run': mc.run_name({'matchId': folder.name}), 'spans': store.empty_spans(), 'segment': None,
                                     'saved': None, 'unavailable': 'Coach-marked possession is not available for a full match yet.'})

    def coaching_frame(v, folder, mc, store):
        """GET /api/coaching/frame?run=match-<id>: one evidence frame of a stored match report (only those)."""
        try:
            frame, width = int(request.args.get('frame', '')), int(request.args.get('w', 640))
        except (TypeError, ValueError):
            raise ValueError('frame and w must be whole numbers')
        if frame < 0 or width not in store.FRAME_WIDTHS:
            raise ValueError(f'frame must be 0 or more and w one of {", ".join(map(str, store.FRAME_WIDTHS))}')
        times = {}
        for record in store.records_v2(mc.assembly_dir(folder)):
            times.update(store.evidence_times(record))
        if frame not in times:
            return jsonify(error='That frame is not evidence in a coaching report of this match.'), 404
        try:
            data = store.frame_jpeg(v.source, v.directory, frame, width, times[frame], v.meta.get('fps'))
        except store.FrameUnavailable as error:
            return jsonify(error=str(error)), 404
        from io import BytesIO
        from flask import send_file
        return send_file(BytesIO(data), mimetype='image/jpeg')

    def moments_frame(v, folder, mc, store):
        """GET /api/coaching/moments/frame?match=&frame=&w=: one evidence frame (a goal phase, a full match analysis
        example, a key moment) of a stored key-moments report of this match (only those), as a JPEG of the source video's
        exact frame (soccer/coaching/frames.py, cached in runs/<video>/coaching/frames/). Nothing is drawn into it: the page
        draws the annotation over it from the evidence record."""
        from soccer.moments import report as moments
        try:
            frame, width = int(request.args.get('frame', '')), int(request.args.get('w', 640))
        except (TypeError, ValueError):
            raise ValueError('frame and w must be whole numbers')
        if frame < 0 or width not in store.FRAME_WIDTHS:
            raise ValueError(f'frame must be 0 or more and w one of {", ".join(map(str, store.FRAME_WIDTHS))}')
        times = moments.evidence_frames(folder)
        if frame not in times:
            return jsonify(error='That frame is not evidence in a key-moments report of this match.'), 404
        try:
            data = store.frame_jpeg(v.source, v.directory, frame, width, times[frame], v.meta.get('fps'))
        except store.FrameUnavailable as error:
            return jsonify(error=str(error)), 404
        from io import BytesIO
        from flask import send_file
        return send_file(BytesIO(data), mimetype='image/jpeg')

    def coaching_pdf(v, folder, mc, store):
        """GET /api/coaching/pdf?run=match-<id>: the match report of one team as a PDF, the people named as the corrected
        match roster names them."""
        team, t0, t1 = coaching_range(request.args)
        spans, shape = coaching_inputs(folder)
        answer = mc.report_state(folder, None, team, None, video_dir=v.directory, t0=t0, t1=t1, spans=spans,
                                 shape_settings=shape)
        if answer['report'] is None:
            return jsonify(error='Generate the coaching report first.'), 404
        labels = {p['matchId']: p.get('display') or p['matchId'] for p in corrected_index(folder).get('roster') or []}
        colours = {t: request.args.get(f'colour{t}') for t in ('A', 'B')}
        colours = {t: c for t, c in colours.items() if isinstance(c, str) and store.HEX_COLOUR.fullmatch(c)}
        frames = store.EvidenceFrames(v.source, v.directory, answer['report'], v.meta.get('fps'))
        try:
            data = store.render_pdf(answer['report'], labels, frames, answer['reasons'] if answer['state'] != 'ready' else None,
                                    feedback=[], colours=colours or None, squad=None, coach_spans=False, marked=None)
        except store.PdfUnavailable as error:
            return jsonify(error=str(error)), 503
        from io import BytesIO
        from flask import send_file
        return send_file(BytesIO(data), mimetype='application/pdf', as_attachment=True,
                         download_name=store.pdf_filename_v2(answer['report'], v.meta.get('name'), answer['run'], v.key[:16]))

    moments_builds = {}               # (match id, team) -> {'state', 'progress', 'error', 'started'}
    moments_lock = threading.Lock()

    def moments_step(name, **more):
        """A build's progress for the page: {stage, step (1-based; 0 while starting), steps (the names, in order)} and
        anything more (the segments read: done, of)."""
        from soccer.moments import report as moments
        steps = list(moments.STAGES)
        return dict({'stage': name, 'step': steps.index(name)+1 if name in steps else 0, 'steps': steps}, **more)

    def moments_progress(build):
        """The stored build's progress with the seconds it has run so far ('elapsed'), as the page shows it."""
        out = dict(build.get('progress') or {})
        if isinstance(build.get('started'), (int, float)):
            out['elapsed'] = round(max(0.0, time.time()-build['started']), 1)
        return out or None

    moments_kits = {}

    def moments_teams(folder):
        """{letter: {kit, label}} for every answer (the page names the team buttons before a report exists), from the
        kit colours the tracker learned (soccer/moments/kits.py), cached per assembled index."""
        from soccer.moments import kits
        path = Path(folder)/'assembly'/'match.json'
        try:
            stamp = (str(path), path.stat().st_mtime_ns)
        except OSError:
            return {t: {'kit': None, 'label': f'Team {t}'} for t in ('A', 'B')}
        if stamp not in moments_kits:
            named = kits.team_kits(json.loads(path.read_text(encoding='utf-8')))
            moments_kits.clear()
            moments_kits[stamp] = {t: {'kit': named.get(t), 'label': f'Team {t} ({named[t]})' if named.get(t) else f'Team {t}'}
                                   for t in ('A', 'B')}
        return moments_kits[stamp]

    def moments_profile(v, folder, mc, team):
        from soccer.moments import report as moments
        settings, _ = mc.match_settings(v.directory, folder)
        return moments.profile_from_settings(settings, team)

    def moments_report(v, folder, mc, store):
        """GET /api/coaching/moments?match=&team=: the team's key-moments report (soccer/moments/report.py) when it is
        stored for the match as it is now (roster corrections and the coaching level included), else the build's state."""
        from soccer.moments import report as moments
        team = request.args.get('team', 'A')
        if team not in ('A', 'B'):
            raise ValueError('team must be A or B')
        profile = moments_profile(v, folder, mc, team)
        report = moments.cached(folder, team, profile)
        with moments_lock:
            build = dict(moments_builds.get((folder.name, team)) or {})
        teams = moments_teams(folder)
        if report is not None:
            from soccer.moments import goal_review
            report = goal_review.with_corrections(report, folder)     # the coach's goal-review corrections, kept apart
            return coaching_text(store, {'state': 'ready', 'report': report, 'profile': profile, 'teams': teams})
        if build.get('state') == 'building':
            return coaching_text(store, {'state': 'building', 'progress': moments_progress(build), 'profile': profile,
                                         'teams': teams})
        return coaching_text(store, {'state': 'missing', 'error': build.get('error'), 'profile': profile, 'teams': teams})

    def moments_build(v, folder, mc, store):
        """POST /api/coaching/moments/build?match= {team}: build the key-moments report on a background thread (the
        match's data is read once from the views, about a minute on a 96-minute match, then cached); one at a time."""
        from soccer.moments import report as moments
        body = request.get_json(silent=True) or {}
        team = body.get('team', 'A')
        if team not in ('A', 'B'):
            raise ValueError('team must be A or B')
        profile = moments_profile(v, folder, mc, team)
        report = moments.cached(folder, team, profile)
        teams = moments_teams(folder)
        if report is not None:
            return coaching_text(store, {'state': 'ready', 'report': report, 'profile': profile, 'teams': teams})
        key = (folder.name, team)
        with moments_lock:
            if any(b.get('state') == 'building' for b in moments_builds.values()):
                mine = moments_builds.get(key) or {}
                return coaching_text(store, {'state': 'building', 'progress': moments_progress(mine) if mine.get('state') == 'building' else None,
                                             'busy': True, 'profile': profile, 'teams': teams})
            moments_builds[key] = {'state': 'building', 'progress': moments_step('starting'), 'started': time.time()}
            first = moments_progress(moments_builds[key])

        def told(progress):
            with moments_lock:
                if (moments_builds.get(key) or {}).get('state') == 'building':
                    moments_builds[key]['progress'] = progress

        def work():
            try:
                moments.build(folder, team, profile, progress=lambda i, n: told(moments_step(moments.STAGES[0], done=i, of=n)),
                              stage=lambda name: told(moments_step(name)))
                with moments_lock:
                    moments_builds[key] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - reported to the page
                with moments_lock:
                    moments_builds[key] = {'state': 'error', 'error': f'The key-moments report could not be built: {error}'}
        threading.Thread(target=work, name='moments-build', daemon=True).start()
        return coaching_text(store, {'state': 'building', 'progress': first, 'profile': profile, 'teams': teams})

    def goal_reviews_get(v, folder, mc, store):
        """GET /api/coaching/goal-reviews?match=: the coach's corrections of the match's goal reviews
        (soccer/moments/goal_review.py; stored apart from the generated reviews, never overwritten by a rebuild)."""
        from soccer.moments import goal_review
        return coaching_text(store, {'corrections': goal_review.load_corrections(folder)})

    def goal_reviews_post(v, folder, mc, store):
        """POST /api/coaching/goal-reviews?match= {goalId, momentId?, action, team?, ...}: one correction (confirm,
        incorrect, reclassify, retime, players, remove, add, text, approve, reset); the answer has the corrections and,
        when the team's report is stored, that goal's review with them merged."""
        from soccer.moments import goal_review, report as moments
        body = request.get_json(silent=True)
        team = (body or {}).get('team') if isinstance(body, dict) else None
        report = moments.cached(folder, team, moments_profile(v, folder, mc, team)) if team in ('A', 'B') else None
        if report is not None:                        # a coach-added moment must be inside that goal's replay
            for group in ('scored', 'conceded'):
                for g in (report.get('goals') or {}).get(group) or []:
                    if g.get('id') == body.get('goalId') and isinstance(g.get('review'), dict):
                        goal_review.check_add(g['review'], body)
        stored = goal_review.correct(folder, body)
        out = {'corrections': stored}
        if team in ('A', 'B'):
            if report is not None:
                merged = goal_review.with_corrections(report, folder)
                for group in ('scored', 'conceded'):
                    for g in (merged.get('goals') or {}).get(group) or []:
                        if g.get('id') == body.get('goalId') and isinstance(g.get('review'), dict):
                            out['review'] = g['review']
        return coaching_text(store, out)

    # ---------- the match report (soccer/matchreport): a 3-4 page PDF coaching report of one team ----------
    report_builds = {}             # (match id, team) -> {'state', 'progress', 'started', 'error', 'stamp'}
    report_lock = threading.Lock()

    def report_team(args):
        team = args.get('team', 'A')
        if team not in ('A', 'B'):
            raise ValueError('team must be A or B')
        return team

    def report_score(folder):
        """The report's score input: printed only when the coach confirmed it."""
        from soccer.matchreport import build as mb
        s = mb.load_score(folder)
        return {'confirmed': True, 'A': s['A'], 'B': s['B']} if s else {'confirmed': False}

    def report_step(name, detail=None):
        from soccer.matchreport import build as mb
        steps = list(mb.STEPS)
        return {'stage': name, 'step': steps.index(name)+1 if name in steps else 0, 'steps': steps, 'detail': detail}

    def report_answer(v, folder, mc, team):
        """The team's match report for the page: ready (made from the analysis as it is now: its file name, pages and
        summary), stale (made before the analysis, the coaching settings or the score changed), building (progress),
        error or missing; with the score the match state found (to confirm) and the one the coach confirmed."""
        from soccer.matchreport import build as mb, figures as fg
        profile = moments_profile(v, folder, mc, team)
        stamp = mb.analysis_stamp(folder, team, profile, report_score(folder))
        with report_lock:
            build = dict(report_builds.get((folder.name, team)) or {})
            busy = any(b.get('state') == 'building' for k, b in report_builds.items() if k != (folder.name, team))
        held = mb.current(folder, team)
        snap = intel_answer(folder)
        goals = fg.goals_of(snap) if snap.get('state') == 'ready' else None
        out = {'team': team, 'teams': moments_teams(folder), 'profile': profile, 'busy': busy,
               'score': {'confirmed': mb.load_score(folder),
                         'detected': None if goals is None else {t: sum(1 for g in goals if g['team'] == t) for t in ('A', 'B')}}}
        if held is not None:
            info = held.get('info') or {}
            labels = {t: x['label'] for t, x in out['teams'].items()}
            out['report'] = {'file': mb.filename(labels, team, folder.name), 'pages': info.get('pages'),
                             'created': held.get('created'), 'wentWell': info.get('wentWell') or [],
                             'priorities': info.get('priorities') or [], 'findings': len(info.get('findings') or []),
                             'problems': info.get('problems') or []}
        if build.get('state') == 'building':
            progress = dict(build.get('progress') or {})
            if isinstance(build.get('started'), (int, float)):
                progress['elapsed'] = round(max(0.0, time.time()-build['started']), 1)
            return out | {'state': 'building', 'progress': progress}
        if held is not None and held.get('stamp') == stamp:
            return out | {'state': 'ready'}
        if build.get('state') == 'error' and build.get('stamp') == stamp:
            return out | {'state': 'error', 'error': build.get('error')}
        return out | {'state': 'stale' if held is not None else 'missing'}

    def report_inputs(v, folder, mc, store, team, told):
        """(inputs, match data) of the team's report: the same JSON the page's own answers give (the key moments with
        the coach's goal-review corrections, the match state, possession, attacking play, both teams' observed shapes),
        each layer made first when it is missing, as its own tab would make it (waiting for a build already running)."""
        from soccer.matchreport import build as mb
        from soccer.moments import data as md, goal_review, report as moments

        def plain(x):
            return json.loads(app.json.dumps(x))

        def settle(builds, key):
            while True:
                with lock:
                    if (builds.get(key) or {}).get('state') != 'building':
                        return
                time.sleep(2.0)

        first = mb.STEPS[0]
        profile = moments_profile(v, folder, mc, team)
        report = moments.cached(folder, team, profile)
        if report is None:
            told(first, 'Finding the key moments first (a minute or two)')
            mkey = (folder.name, team)
            while True:                       # one key-moments build at a time (moments_build's rule)
                with moments_lock:
                    if not any(b.get('state') == 'building' for b in moments_builds.values()):
                        moments_builds[mkey] = {'state': 'building', 'progress': moments_step('starting'), 'started': time.time()}
                        break
                time.sleep(2.0)

            def moments_told(progress):
                with moments_lock:
                    if (moments_builds.get(mkey) or {}).get('state') == 'building':
                        moments_builds[mkey]['progress'] = progress
            try:
                report = moments.cached(folder, team, profile)       # a build of the page's may have made it meanwhile
                if report is None:
                    moments.build(folder, team, profile,
                                  progress=lambda i, n: moments_told(moments_step(moments.STAGES[0], done=i, of=n)),
                                  stage=lambda name: moments_told(moments_step(name)))
                    report = moments.cached(folder, team, profile)
                with moments_lock:
                    moments_builds[mkey] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - told to the key-moments view too, then raised
                with moments_lock:
                    moments_builds[mkey] = {'state': 'error', 'error': f'The key-moments report could not be built: {error}'}
                raise
            if report is None:
                raise RuntimeError('the key moments could not be read after they were found')
        report = json.loads(store.json_text(goal_review.with_corrections(report, folder)))
        told(first, 'Reading the match state, possession and attacking play')
        layers = {}
        for name, builds, answer, start in (('intel', intel_builds, intel_answer, start_intel),
                                            ('possession', possession2_builds, possession2_answer, start_possession2),
                                            ('attacking', attacking_builds, attacking_answer, start_attacking)):
            settle(builds, str(folder))
            got = answer(folder)
            if got.get('state') in ('missing', 'needs-state'):
                start(v, folder)
                settle(builds, str(folder))
                got = answer(folder)
            layers[name] = plain(got)
        told(first, 'Reading both teams\' shapes')
        shape = {}
        for t in ('A', 'B'):
            try:
                shape[t] = plain(match_shape(folder.name).report(t))
            except LookupError:
                pass                          # the report leaves the shapes out and says so
        data = md.match_data(folder)
        inputs = {'team': team, 'profile': plain(profile), 'teams': plain(moments_teams(folder)), 'report': report,
                  'possession': layers['possession'], 'attacking': layers['attacking'], 'shape': shape,
                  'intel': layers['intel'], 'score': report_score(folder),
                  'video': {'path': str(v.source), 'fps': float(data.fps) if data is not None else v.meta.get('fps')}}
        return inputs, data

    def start_report(v, folder, mc, store, team):
        """Make the team's report on a thread (one report at a time); False when another one is being made."""
        from soccer.matchreport import build as mb
        key = (folder.name, team)
        with report_lock:
            if any(b.get('state') == 'building' for b in report_builds.values()):
                return False
            report_builds[key] = {'state': 'building', 'started': time.time(), 'progress': report_step(mb.STEPS[0])}

        def told(name, detail=None):
            with report_lock:
                if (report_builds.get(key) or {}).get('state') == 'building':
                    report_builds[key]['progress'] = report_step(name, detail)

        def work():
            stamp = None
            try:
                inputs, data = report_inputs(v, folder, mc, store, team, told)
                stamp = mb.analysis_stamp(folder, team, inputs['profile'], inputs['score'])
                made = time.strftime('%d %b %Y')
                key_ = mb.cache_key(inputs)
                if mb.cached(folder, team, key_) is None:   # unchanged inputs (only other files moved) keep the stored PDF
                    pdf, info = mb.make(inputs, data=data, created=made, stage=lambda name: told(name))
                    mb.store(folder, team, key_, pdf, info)
                mb.mark(folder, team, key_, stamp, created=made)
                with report_lock:
                    report_builds[key] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - reported to the page
                import traceback
                traceback.print_exc()
                if stamp is None:
                    try:
                        stamp = mb.analysis_stamp(folder, team, moments_profile(v, folder, mc, team), report_score(folder))
                    except Exception:   # noqa: BLE001
                        stamp = None
                with report_lock:
                    report_builds[key] = {'state': 'error', 'stamp': stamp,
                                          'error': f'The match report could not be made: {error}'}
        threading.Thread(target=work, name='match-report', daemon=True).start()
        return True

    def match_report_get(v, folder, mc, store):
        """GET /api/coaching/match-report?match=&team=[&auto=1]: the team's PDF match report (report_answer); with auto=1
        a missing or stale report starts being made, so the report follows the analysis without a click (the page asks
        so when it shows the coaching report). A failed build is not retried here until the analysis changes."""
        team = report_team(request.args)
        out = report_answer(v, folder, mc, team)
        if request.args.get('auto') == '1' and out['state'] in ('missing', 'stale') and start_report(v, folder, mc, store, team):
            out = report_answer(v, folder, mc, team)
        return coaching_text(store, out)

    def match_report_build(v, folder, mc, store):
        """POST /api/coaching/match-report/build?match= {team, score?}: make the team's report (on a background thread,
        one at a time) unless it is ready; score {A, B} keeps the final score as the coach confirmed it (the report prints
        it), null forgets it (the report prints none)."""
        from soccer.matchreport import build as mb
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        team = report_team(body)
        if 'score' in body:
            mb.save_score(folder, body['score'])
        out = report_answer(v, folder, mc, team)
        if out['state'] != 'ready' and start_report(v, folder, mc, store, team):
            out = report_answer(v, folder, mc, team)
        return coaching_text(store, out)

    def match_report_file(v, folder, mc, store):
        """GET /api/coaching/match-report/file?match=&team=: the team's stored PDF, as a download."""
        from soccer.matchreport import build as mb
        team = report_team(request.args)
        held = mb.current(folder, team)
        if held is None:
            return jsonify(error='The match report has not been made yet.'), 404
        from flask import send_file
        labels = {t: x['label'] for t, x in moments_teams(folder).items()}
        return send_file(mb.cached(folder, team, held['key']), mimetype='application/pdf', as_attachment=True,
                         download_name=mb.filename(labels, team, folder.name), max_age=0)

    coaching_handlers = {('GET', '/api/coaching'): coaching_report, ('POST', '/api/coaching/build'): coaching_build,
                         ('GET', '/api/coaching/goal-reviews'): goal_reviews_get,
                         ('POST', '/api/coaching/goal-reviews'): goal_reviews_post,
                         ('GET', '/api/coaching/moments'): moments_report, ('POST', '/api/coaching/moments/build'): moments_build,
                         ('GET', '/api/coaching/moments/frame'): moments_frame,
                         ('GET', '/api/coaching/settings'): coaching_settings_get,
                         ('POST', '/api/coaching/settings'): coaching_settings_post,
                         ('GET', '/api/coaching/spans'): coaching_spans_get, ('GET', '/api/coaching/frame'): coaching_frame,
                         ('GET', '/api/coaching/pdf'): coaching_pdf,
                         ('GET', '/api/coaching/match-report'): match_report_get,
                         ('POST', '/api/coaching/match-report/build'): match_report_build,
                         ('GET', '/api/coaching/match-report/file'): match_report_file}

    @app.before_request
    def coaching_in_match_mode():
        """The coaching routes of a full match (fullmatch/coaching.py: ONE report per team over the whole match, from the
        assembled views): a request with match= (the page adds it in match playback) or for a 'match-<id>' run is
        answered here, never by the Segment run the video last showed. The catalogue of profiles is the same for both;
        what a match has no data for yet (coach-marked possession edits, squads and progress, feedback, the match date)
        is refused plainly."""
        if not request.path.startswith('/api/coaching'):
            return None
        match_id = coaching_match_id()
        if not match_id or request.path == '/api/coaching/profiles':
            return None
        if request.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site'):
            return jsonify(error='Coaching requests are answered for this page only.'), 403
        if 'context' in request.args:
            return jsonify(error='The v1 coaching report is not made for a full match.'), 400
        try:
            v, folder = assembled(match_id)
        except LookupError as error:
            return jsonify(error=str(error), state='unavailable'), 404
        handler = coaching_handlers.get((request.method, request.path))
        if handler is None:
            return jsonify(error='Not available for a full match yet.', state='unavailable'), 404
        try:
            from soccer.coaching import store
            from . import coaching as match_coaching
        except Exception as error:   # noqa: BLE001 - a broken coaching package fails the coaching routes only
            return jsonify(error=f'The coaching engine could not be loaded: {error}'), 503
        try:
            return handler(v, folder, match_coaching, store)
        except (ValueError, TypeError) as error:
            return jsonify(error=str(error)), 400
    context['match_coaching'] = True

    @app.get('/match.js')
    def match_script():
        """The page's Full Match Mode (the dock's match panel and the match player)."""
        from flask import send_file
        return send_file(Path(context['root'])/'match.js', mimetype='text/javascript')

    @app.get('/api/match')
    def match_overview():
        v = context['video']()
        snap = system.snapshot(gpu=False)
        auto, why = system.auto_workers(snap)
        out = {'running': current_status() if busy() else None, 'last': current_status() if not busy() else None,
               'video': None, 'matches': [], 'resumable': None, 'busy': busy(),
               'defaults': {'segmentSeconds': planning.SEGMENT_S, 'padSeconds': planning.PAD_S, 'workers': 'auto',
                            'autoWorkers': auto, 'maxWorkers': system.MAX_WORKERS, 'autoMax': system.AUTO_MAX}}
        if v is not None:
            out['video'] = {'key': v.key, 'name': v.meta.get('name'), 'duration': v.meta['duration'], 'fps': v.meta['fps']}
            out['matches'] = matches_of(v)
            out['resumable'] = resumable_of(out['matches'])
        return jsonify(out)

    @app.post('/api/match/plan')
    def match_plan():
        try:
            _, _, _, _, out = describe(request.get_json() or {})
            return jsonify(out)
        except (ValueError, KeyError, TypeError) as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/match/start')
    def match_start():
        try:
            body = request.get_json() or {}
            with lock:
                if busy():
                    raise ValueError('A full match analysis is already running.')
                if context['single_busy']():
                    raise ValueError('A segment run is processing; wait for it or stop it first.')
                v, periods, segments, settings, out = describe(body)
                if not out['disk']['ok']:
                    raise ValueError(f"Not enough free disk space: about {out['disk']['neededText']} needed, {out['disk']['freeText']} free.")
                folder = v.directory/'matches'/mf.new_id()
                source = {'key': v.key, 'path': str(v.source), 'bytes': v.source.stat().st_size, 'name': v.meta.get('name')}
                manifest = mf.Manifest.create(folder, source, v.meta, periods, segments, settings,
                                              {'mode': out['workers']['mode'], 'count': out['workers']['count']},
                                              out['padSeconds'], out['segmentSeconds'],
                                              extra={'estimate': out['estimate'], 'calibrationStatus': out['calibration'],
                                                     'discovery': {'mode': out['calibration']['discovery']['mode'],
                                                                   'state': 'pending' if out['calibration']['discovery']['runs'] else 'off'},
                                                     'kits': chosen_kits(v, periods), 'hydration': out['hydration']})
                # The dock's settings become the video's saved settings, as a Segment run's do.
                saved = dict(settings) | {'start': float(v.defaults.get('start', 0)), 'seconds': float(v.defaults.get('seconds', 60))}
                v.saved.write_text(json.dumps(saved, indent=2), encoding='utf-8')
                v.defaults.update(settings)
                launch(manifest, out['workers']['count'], int(body.get('threads', 0)), resume=False)
            return jsonify(ok=True, matchId=manifest.data['matchId'], plan=out)
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/match/resume')
    def match_resume():
        try:
            body = request.get_json() or {}
            with lock:
                if busy():
                    raise ValueError('A full match analysis is already running.')
                if context['single_busy']():
                    raise ValueError('A segment run is processing; wait for it or stop it first.')
                v = context['video']()
                if v is None:
                    raise ValueError('Open the match video first.')
                match_id = str(body.get('matchId') or '')
                path = v.directory/'matches'/match_id/'manifest.json'
                if not match_id or path.parent.parent != v.directory/'matches' or not path.exists():
                    raise ValueError('That match does not exist for this video.')
                manifest = mf.Manifest.load(path)
                problem = manifest.compatible(v.key, v.meta['frames'], v.meta['fps'], manifest.data['settings'])
                if problem:
                    raise ValueError(f'This match cannot be resumed: {problem}.')
                if context.get('check_models'):
                    context['check_models'](manifest.data['settings'])   # its models must still be here (audit REL-06)
                if manifest.data['state'] == 'complete':
                    raise ValueError('This match is already complete.')
                snap = system.snapshot()
                chosen = body.get('workers', manifest.data['workers'].get('mode', 'auto'))
                workers = workers_for(chosen, snap)
                launch(manifest, workers['count'], int(body.get('threads', 0)), resume=True)
            return jsonify(ok=True, matchId=match_id)
        except (ValueError, KeyError, TypeError, RuntimeError, OSError) as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/match/pause')
    def match_pause():
        with lock:
            if not busy():
                return jsonify(error='No full match analysis is running.'), 400
            active['scheduler'].pause()
        return jsonify(ok=True)

    @app.post('/api/match/stop')
    def match_stop():
        with lock:
            if not busy():
                return jsonify(error='No full match analysis is running.'), 400
            active['scheduler'].stop()
        return jsonify(ok=True)

    @app.get('/api/match/status')
    def match_status():
        status = current_status()
        if status is None:
            return jsonify(state='none')
        return jsonify(status)

    def assembled(match_id):
        """(video, manifest folder) of an assembled match of the open video, or raise LookupError."""
        v = context['video']()
        if v is None:
            raise LookupError('Open the match video first.')
        root = v.directory/'matches'
        folder = root/str(match_id or '')
        if not match_id or folder.parent != root or not (folder/'assembly'/'match.json').exists():
            raise LookupError('That match has not been assembled for this video.')
        return v, folder

    samples_cache = {}

    def match_samples(match_id, orient=None, kind='movement'):
        """The match's player samples (assembly/samples.npz as fullmatch.analytics.MatchSamples), one cached per match,
        orientation and kind: the server's /api/analytics answers a match from them exactly as it answers a segment.
        With the match's people built (fullmatch/intel.py): one person per real-person estimate, the attacking direction
        from the halftime, only the samples `kind` of analysis counts (gamestate.ELIGIBLE: 'movement' for heatmaps,
        positions and trails; 'open_play' for team shape), trails broken at the halftime.
        orient='attack' lays every team out attacking toward x = 1 in both halves when every period's direction is known
        (fullmatch/analytics.Oriented over the same cached samples; else the camera's frame, which the report then
        names); `halves` (fullmatch/analytics.halves) are the parts /api/analytics splits a selection over both halves
        into."""
        _, folder = assembled(match_id)
        path = folder/'assembly'/'samples.npz'
        if not path.exists():
            raise LookupError('This match has no player samples yet: assemble it again.')
        from . import analytics as match_analytics, corrections as match_corrections, halftime as ht, intel
        snap = intel.snapshot(folder)
        index = snap['index'] if snap is not None else json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
        direction_periods = snap['directionPeriods'] if snap is not None else index.get('periods') or []
        # which way a team attacks not known in every period: the camera's frame, which the report says
        attack = orient == 'attack' and match_analytics.directions_known(direction_periods)
        fixes = folder/'assembly'/match_corrections.FILE
        key = (str(path), path.stat().st_mtime_ns, kind, fixes.stat().st_mtime_ns if fixes.exists() else 0,
               id(snap) if snap is not None else None)
        with lock:
            hit = samples_cache.get(key)
        if hit is not None:
            return match_analytics.Oriented(hit, direction_periods) if attack else hit
        if snap is not None:
            aliases, excluded, teams = intel.aliases_of(snap['people'])
            names = {pid: {'display': p['display'], 'team': p['team'], 'role': 'GOALKEEPER' if p['keeper'] else 'PLAYER',
                           'identity': {'fragments': len(p['fragments']), 'how': p['how'],
                                        'state': ('confirmed' if p['how'] == 'joined by you' else
                                                  'unresolved' if p.get('slot') is None else
                                                  'estimate' if p.get('provisional') else 'high'),
                                        'number': p.get('number'), 'numberState': p.get('numberState')}}
                     for pid, p in snap['people']['people'].items()}
            periods = [dict(q, defendsLeft=q.get('attacksRight')) for q in snap['directionPeriods']]
            half = ht.interval(snap['halftime'])
            edges = set(half or ()) | {x for pair in ht.hydration(snap['halftime']) for x in pair}   # trails break there
            built = match_analytics.MatchSamples(path, periods=periods, aliases=aliases, excluded_ids=excluded,
                                                 teams=teams, keep=intel.keep_function(snap, kind),
                                                 breaks_at=sorted(edges), people=names)
        else:
            aliases, excluded, teams = match_corrections.resolve_aliases(match_corrections.load(folder))
            built = match_analytics.MatchSamples(path, periods=index['periods'], aliases=aliases,
                                                 excluded_ids=excluded, teams=teams)
        built.halves = match_analytics.halves(direction_periods)
        with lock:
            if len(samples_cache) >= 3:
                samples_cache.pop(next(iter(samples_cache)))
            samples_cache[key] = built
        return match_analytics.Oriented(built, direction_periods) if attack else built

    def match_possession(match_id):
        """The match's possession record (assembly/possession.json) as JSON text."""
        _, folder = assembled(match_id)
        path = folder/'assembly'/'possession.json'
        if not path.exists():
            raise LookupError('This match has no possession record yet: assemble it again.')
        from . import analytics as match_analytics, corrections as match_corrections, intel
        snap = intel.snapshot(folder)
        items = match_corrections.load(folder)
        if snap is not None:
            aliases, excluded, _ = intel.aliases_of(snap['people'])
        elif not items:
            return path.read_text(encoding='utf-8')
        else:
            aliases, excluded, _ = match_corrections.resolve_aliases(items)
        record = json.loads(path.read_text(encoding='utf-8'))
        return json.dumps(match_analytics.possession_with(record, aliases, excluded), separators=(',', ':'))
    shape_cache = {}

    def match_shape(match_id, mode='observed'):
        """The match's team shape (soccer/team_shape.TeamShape) over every owned frame: the match samples, the owned frames'
        times and camera views (assembly/frames.json.gz), the corrected match roster, and the attacking direction from the
        periods (team A's defending side in the first period, swapped from the second period's start when the teams
        changed ends). Observed positions only: the estimated mode needs each segment's estimated timeline merged."""
        if mode != 'observed':
            raise LookupError('A full match has observed team shapes only (the estimated positions are per segment).')
        _, folder = assembled(match_id)
        path = folder/'assembly'/'frames.json.gz'
        if not path.exists():
            raise LookupError('This match has no team-shape inputs yet: assemble it again.')
        samples = match_samples(match_id, kind='open_play')
        from . import assemble as assembly, halftime as ht, intel
        from soccer import team_shape
        index = corrected_index(folder)
        key = (match_id, id(samples), path.stat().st_mtime_ns)
        with lock:
            hit = shape_cache.get(key)
        if hit is not None:
            return shape_possession(hit, folder, intel.snapshot(folder))
        frames = assembly.load_view(folder/'assembly', 'frames.json.gz')
        snap = intel.snapshot(folder)
        if snap is not None:
            direction = ht.direction_settings(index, snap['halftime'])
            first = None if direction['A'] is None else ('A' if direction['A'] == 'left' else 'B')
        else:
            periods = index['periods']
            first = periods[0].get('defendsLeft') if periods else None
            direction = {'A': None, 'switchAt': None}
            if first in ('A', 'B'):
                direction['A'] = 'left' if first == 'A' else 'right'
                if len(periods) > 1 and periods[1].get('defendsLeft') in ('A', 'B') and periods[1]['defendsLeft'] != first:
                    direction['switchAt'] = float(periods[1]['start'])
        if direction.get('A') in ('left', 'right'):
            direction = dict(direction, source='match')   # the match's goal ends and halftime, never 'set by you' (UIX-24)
        people = [p for p in index['roster'] if not p.get('excluded') and p.get('team') in ('A', 'B')
                  and p.get('confidence') != 'unresolved']
        entries = [{'id': p['matchId'], 'display': p['display'], 'team': p['team'], 'role': p['role'], 'status': 'ACTIVE',
                    'firstSeen': p['firstSeen'], 'lastSeen': p['lastSeen']} for p in people]
        slim = {'frames': [{'time': t, 'view': v} for t, v in zip(frames['time'], frames['view'])],
                'roster': {'expected': {'A': 11, 'B': 11, 'goalkeepers': 2},
                           'slots': [e | {'left': None} for e in entries]},
                'tactical': {'goalEnds': ({'left': first, 'right': 'B' if first == 'A' else 'A'} if first in ('A', 'B') else {}),
                             'pitchSize': index.get('pitchSize') or {'length': 105.0, 'width': 68.0}},
                'match': {'players': [e for e in entries if e['role'] != 'GOALKEEPER'],
                          'goalkeepers': [e for e in entries if e['role'] == 'GOALKEEPER']},
                'timeline': None, 'corrections': None}
        built = team_shape.TeamShape(slim, samples=samples, mode='observed',
                                     settings=team_shape.clean_settings({'direction': direction}))
        with lock:
            shape_cache.clear()
            shape_cache[key] = built
        return shape_possession(built, folder, snap)

    def shape_possession(built, folder, snap):
        """The match's possession (record and estimate, fullmatch/possession_match.phase_possession) given to its team
        shape for the formations with and without the ball; when they are not made yet, the shape says so and their
        build starts (as the Ball possession tab would start it)."""
        from . import possession_match as pm
        poss, why, building = None, None, False
        try:
            rec = pm.latest(folder, snap) if snap is not None and snap.get('state') is not None else None
            poss = pm.phase_possession(rec, pm.latest_estimate(folder, rec)) if rec is not None else None
        except Exception as error:   # noqa: BLE001 - the shapes over both phases stay
            why = f'Possession could not be read ({error}), so attacking and defending shapes are not told apart.'
        if poss is None and why is None:
            if snap is None or snap.get('state') is None:
                why = 'The match state is not built yet, so possession (and with it attacking and defending shapes) is not known.'
            else:
                with lock:
                    failed = (possession2_builds.get(str(folder)) or {}).get('state') == 'error'
                if failed:
                    why = 'Possession could not be worked out for this match (see Ball possession), so attacking and defending shapes are not told apart.'
                else:
                    start_possession2(context['video'](), folder)
                    why = ('Possession is being worked out for this match (about a minute the first time); the attacking and '
                           'defending shapes follow it.')
                    building = True
        built.set_possession(poss, unavailable=why, building=building)
        return built

    context['match_samples'] = match_samples
    context['match_possession'] = match_possession
    context['match_shape'] = match_shape

    analysable_cache = {}

    def analysable_people(folder, snap):
        """The people /api/analytics answers for (match_samples: fullmatch/analytics.MatchSamples over the samples the
        movement analysis counts): one of their fragments is a numbered identity of assembly/samples.npz and one has a
        sample the analysis counts. Read from the file's names and sample times only (a tenth of a second for a whole
        match); None without the file."""
        path = folder/'assembly'/'samples.npz'
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return None
        import hashlib
        import numpy as np
        from . import intel
        aliases, excluded, _ = intel.aliases_of(snap['people'])
        people_key = hashlib.sha256(json.dumps([sorted(aliases.items()), sorted(excluded)]).encode()).hexdigest()
        key = (stamp, intel.masks_fingerprint(snap), people_key)
        hit = analysable_cache.get(str(path))
        if hit and hit[0] == key:
            return hit[1]
        keep = intel.keep_function(snap, 'movement')
        with np.load(path) as data:
            meta = json.loads(bytes(data['__meta__']).decode('utf-8'))
            named = {aliases.get(pid, pid) for pid in meta['people']
                     if pid not in excluded and aliases.get(pid, pid) not in excluded}
            counted = set()
            for name in data.files:
                if not name.endswith('|t'):
                    continue
                pid = name[:-2]
                final = aliases.get(pid, pid)
                if final in counted or final not in named or pid in excluded:
                    continue
                if keep is None or keep(np.asarray(data[name], np.float64)).any():
                    counted.add(final)
        out = frozenset(counted)
        analysable_cache[str(path)] = (key, out)
        return out

    def corrected_index(folder):
        """The assembled index with the roster the page shows: the match's people and slots (fullmatch/persons.py)
        once they are built, else the coach's merges over the stitched roster as before. Each person says whether the
        analytics answers for it (analysable): a slot can be held by a short fragment that has no position samples."""
        from . import corrections as match_corrections, intel, persons
        snap = intel.snapshot(folder)
        index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
        kits = moments_teams(folder)
        if snap is None:
            out = match_corrections.apply_index(index, match_corrections.load(folder))
            out['intel'] = {'state': 'missing'}
            out['teamKits'] = kits
            return out
        out = persons.corrected_index(index, snap['people'], snap['items'])
        analysable = analysable_people(folder, snap)
        if analysable is not None:
            for p in out['roster']:
                if not p.get('excluded'):
                    p['analysable'] = p['matchId'] in analysable
        out['halftime'] = snap['halftime']
        out['directionPeriods'] = snap['directionPeriods']
        out['intel'] = {'state': 'ready' if snap.get('state') is not None else 'people'}
        out['teamKits'] = kits
        return out

    @app.get('/api/match/index')
    def match_index():
        """The assembled match (assembly/match.json) with the coach's roster corrections applied: periods, segments with
        their cuts and views, boundaries, the roster, the merge suggestions, and the alias map the page renames views by."""
        try:
            _, folder = assembled(request.args.get('id'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        return jsonify(corrected_index(folder))

    @app.post('/api/match/correction')
    def match_correction():
        """{match, kind: merge|exclude|team, target, into?, team?}: a roster correction of an assembled match."""
        from . import corrections as match_corrections
        body = request.get_json() or {}
        try:
            _, folder = assembled(body.get('match'))
            index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
            try:
                together = json.loads((folder/'assembly'/'together.json').read_text(encoding='utf-8'))
            except (OSError, ValueError):
                together = {}
            from . import intel
            snap = intel.snapshot(folder)
            with lock:
                entry = match_corrections.add(folder, index, together, body, people=snap['people'] if snap else None)
            if snap is not None and entry.get('kind') in RESTATE_KINDS:
                start_intel(context['video'](), folder)       # the people's teams or places changed: remake the state
            return jsonify(ok=True, correction=entry, index=corrected_index(folder))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        except (ValueError, KeyError, TypeError) as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/match/correction/remove')
    def match_correction_remove():
        from . import corrections as match_corrections
        body = request.get_json() or {}
        try:
            _, folder = assembled(body.get('match'))
            with lock:
                match_corrections.remove(folder, str(body.get('id') or ''))
            from . import intel
            if intel.snapshot(folder) is not None:
                start_intel(context['video'](), folder)
            return jsonify(ok=True, index=corrected_index(folder))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        except ValueError as error:
            return jsonify(error=str(error)), 400

    intel_builds = {}            # folder -> {'state', 'progress', 'stage', 'error'}

    def intel_answer(folder):
        """The match's state for the page: ready (timeline, events, masks, halftime, stats), building, or missing."""
        from . import gamestate, halftime as ht, intel
        snap = intel.snapshot(folder)
        with lock:
            build = dict(intel_builds.get(str(folder)) or {})
        index = snap['index'] if snap else json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
        settings = snap['halftime'] if snap else ht.load(folder, index)
        base = {'halftime': settings, 'directionPeriods': ht.periods(index, settings), 'build': build,
                'eligible': {k: list(v) for k, v in gamestate.ELIGIBLE.items()}, 'states': list(gamestate.STATES),
                'events': [], 'eventTypes': list(gamestate.EVENTS), 'masks': None}
        if snap is None or snap.get('state') is None:
            return base | {'state': build.get('state') if build.get('state') in ('building', 'error') else 'missing',
                           'error': build.get('error')}
        st = snap['state']
        return base | {'state': 'ready', 'timeline': st['timeline'], 'events': st['events'], 'stats': st['stats'],
                       'masks': snap['masks'], 'corrections': st.get('corrections') or [],
                       'stoppages': st.get('stoppages') or [], 'directionCheck': st.get('directionCheck'),
                       'recording': st.get('recording')}

    def start_intel(v, folder):
        """Make the match's state on a thread (one per match at a time)."""
        from . import intel
        key = str(folder)
        with lock:
            if (intel_builds.get(key) or {}).get('state') == 'building':
                return
            intel_builds[key] = {'state': 'building', 'progress': 0.0, 'stage': 'starting'}

        def progress(f, text):
            with lock:
                intel_builds[key] = {'state': 'building', 'progress': round(float(f), 3), 'stage': text}

        def work():
            try:
                intel.build(folder, video=getattr(v, 'source', None), progress=progress)
                with lock:
                    intel_builds[key] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - reported to the page
                import traceback
                traceback.print_exc()
                with lock:
                    intel_builds[key] = {'state': 'error', 'error': f'The match state could not be made: {error}'}
        threading.Thread(target=work, name='match-intel', daemon=True).start()

    @app.get('/api/match/intel')
    def match_intel():
        """?id=<match>: the match's state timeline, events (with the coach's corrections), masks and halftime."""
        try:
            _, folder = assembled(request.args.get('id'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        return jsonify(intel_answer(folder))

    @app.post('/api/match/intel/build')
    def match_intel_build():
        body = request.get_json(silent=True) or {}
        try:
            v, folder = assembled(body.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        start_intel(v, folder)
        return jsonify(intel_answer(folder))

    # ---------- possession v2 (fullmatch/possession_match.py): controlled in-play possession over the whole match ----------
    possession2_builds = {}      # folder -> {'state', 'progress', 'stage', 'error'}

    def possession2_answer(folder, t0=None, t1=None):
        """The match's possession v2 for the page: ready (the record, its estimate without the per-run shares, the range's
        stats and estimate when t0 / t1 are given, the team labels), building (progress), needs-state (the match state
        is not built: the build makes it first), missing (no record, or a record without its estimate) or error."""
        from soccer import possession_v2 as pv
        from . import intel, possession_match as pm
        key = str(folder)
        with lock:
            build = dict(possession2_builds.get(key) or {})
        base = {'teams': moments_teams(folder), 'definition': pv.DEFINITION}
        if build.get('state') == 'building':
            return base | {'state': 'building', 'progress': build.get('progress'), 'stage': build.get('stage')}
        snap = intel.snapshot(folder)
        if snap is None or snap.get('state') is None:
            return base | {'state': 'error' if build.get('state') == 'error' else 'needs-state', 'error': build.get('error')}
        rec = pm.latest(folder, snap)
        est = pm.latest_estimate(folder, rec) if rec is not None else None
        if rec is None or est is None:
            return base | {'state': 'error' if build.get('state') == 'error' else 'missing', 'error': build.get('error')}
        out = base | {'state': 'ready', 'record': rec, 'estimate': {k: v for k, v in est.items() if k != 'runs'}}
        if t0 is not None or t1 is not None:
            out['range'] = pv.range_stats(rec, t0, t1) | {'t0': t0, 't1': t1}
            out['rangeEstimate'] = pv.estimate_range(rec, est['runs'], t0, t1) | {'t0': t0, 't1': t1}
        return out

    def start_possession2(v, folder):
        """Make the match's possession v2 record on a thread (one per match at a time)."""
        from . import intel, possession_match as pm
        key = str(folder)
        with lock:
            if (possession2_builds.get(key) or {}).get('state') == 'building':
                return
            possession2_builds[key] = {'state': 'building', 'progress': 0.0, 'stage': 'starting'}

        def progress(f, text):
            with lock:
                possession2_builds[key] = {'state': 'building', 'progress': round(float(f), 3), 'stage': text}

        def work():
            try:
                snap = intel.snapshot(folder)
                if snap is None or snap.get('state') is None:
                    snap = intel.build(folder, video=getattr(v, 'source', None),
                                       progress=lambda f, text: progress(.4*f, f'Match state: {text}'))
                pm.build(folder, snap, progress=lambda f, text: progress(.4+.6*f, text))
                with lock:
                    possession2_builds[key] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - reported to the page
                import traceback
                traceback.print_exc()
                with lock:
                    possession2_builds[key] = {'state': 'error', 'error': f'Possession could not be worked out: {error}'}
        threading.Thread(target=work, name='match-possession2', daemon=True).start()

    def match_possession2(match_id, t0=None, t1=None):
        """GET /api/possession2?match=: the answer; a match whose state is built but whose record or estimate is not
        starts making them (the record's frame table is read once, about a minute; a stored record's estimate takes
        seconds), so a fully analysed match shows its possession without a click. A failed build is not retried here."""
        v, folder = assembled(match_id)
        out = possession2_answer(folder, t0, t1)
        if out.get('state') == 'missing':
            start_possession2(v, folder)
            out = possession2_answer(folder, t0, t1)
        return out

    context['match_possession2'] = match_possession2

    @app.post('/api/possession2/build')
    def possession2_build():
        body = request.get_json(silent=True) or {}
        try:
            v, folder = assembled(body.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        start_possession2(v, folder)
        return jsonify(possession2_answer(folder))

    # ---------- attacking play (fullmatch/attacking.py, soccer/attacking.py): shots, corners, entries over the match ----------
    attacking_builds = {}      # folder -> {'state', 'progress', 'stage', 'error'}

    def attacking_answer(folder):
        """The match's attacking analysis for the page: ready (the analysis and the team labels), building (progress),
        needs-state (the match state is not built: the build makes it first), missing (not made for the match as it is
        now) or error."""
        from . import attacking as fa, intel
        key = str(folder)
        with lock:
            build = dict(attacking_builds.get(key) or {})
        base = {'teams': moments_teams(folder)}
        if build.get('state') == 'building':
            return base | {'state': 'building', 'progress': build.get('progress'), 'stage': build.get('stage')}
        snap = intel.snapshot(folder)
        if snap is None or snap.get('state') is None:
            return base | {'state': 'error' if build.get('state') == 'error' else 'needs-state', 'error': build.get('error')}
        out = fa.latest(folder, snap)
        if out is None:
            return base | {'state': 'error' if build.get('state') == 'error' else 'missing', 'error': build.get('error')}
        return base | {'state': 'ready', 'analysis': out, 'checks': fa.checks(folder)}

    def start_attacking(v, folder):
        """Make the match's attacking analysis on a thread (one per match at a time): the match state first when it is
        missing, then the frame table (shared with possession v2; about a minute once), then seconds."""
        from . import attacking as fa, intel
        key = str(folder)
        with lock:
            if (attacking_builds.get(key) or {}).get('state') == 'building':
                return
            attacking_builds[key] = {'state': 'building', 'progress': 0.0, 'stage': 'starting'}

        def progress(f, text):
            with lock:
                attacking_builds[key] = {'state': 'building', 'progress': round(float(f), 3), 'stage': text}

        def work():
            try:
                snap = intel.snapshot(folder)
                if snap is None or snap.get('state') is None:
                    snap = intel.build(folder, video=getattr(v, 'source', None),
                                       progress=lambda f, text: progress(.4*f, f'Match state: {text}'))
                fa.build(folder, snap, progress=lambda f, text: progress(.4+.6*f, text))
                with lock:
                    attacking_builds[key] = {'state': 'ready'}
            except Exception as error:   # noqa: BLE001 - reported to the page
                import traceback
                traceback.print_exc()
                with lock:
                    attacking_builds[key] = {'state': 'error', 'error': f'Attacking play could not be worked out: {error}'}
        threading.Thread(target=work, name='match-attacking', daemon=True).start()

    @app.get('/api/attacking')
    def attacking_report():
        """GET /api/attacking?match=: the answer; a match whose state is built but whose analysis is not (or is stale)
        starts making it, so a fully analysed match shows it without a click. A failed build is not retried here."""
        try:
            v, folder = assembled(request.args.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        out = attacking_answer(folder)
        if out.get('state') == 'missing':
            start_attacking(v, folder)
            out = attacking_answer(folder)
        return jsonify(out)

    @app.post('/api/attacking/build')
    def attacking_build():
        body = request.get_json(silent=True) or {}
        try:
            v, folder = assembled(body.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        start_attacking(v, folder)
        return jsonify(attacking_answer(folder))

    @app.post('/api/attacking/check')
    def attacking_check():
        """POST /api/attacking/check {match, key, verdict}: the coach's check of one shot ('shot', 'not', or null to
        clear it), kept beside the analysis (fullmatch/attacking.py set_check); answers {checks}."""
        from . import attacking as fa
        body = request.get_json(silent=True) or {}
        try:
            _, folder = assembled(body.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        try:
            items = fa.set_check(folder, body.get('key'), body.get('verdict'))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(checks=items)

    @app.post('/api/match/halftime')
    def match_halftime():
        """{match, mode: marker|break, firstHalfEnd, secondHalfStart, teamAFirstHalf: left|right, hydration?: [[start,
        end], ...], clock?: {t, minute} | null}: saved, and the state made again for it (on a thread: directions, masks and the reports that read
        them follow; no detection runs). Without hydration the breaks in force stay
        (the coach's last ones, else the plan's)."""
        from . import halftime as ht
        body = request.get_json(silent=True) or {}
        try:
            v, folder = assembled(body.get('match'))
            index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
            if 'hydration' not in body:     # the hydration breaks in force stay (checked against the new halftime)
                body = dict(body, hydration=ht.load(folder, index).get('hydration') or [])
            if 'clock' not in body:         # so does the coach's match clock
                body = dict(body, clock=ht.load(folder, index).get('clock'))
            settings = ht.clean(index, body)
        except LookupError as error:
            return jsonify(error=str(error)), 404
        except ValueError as error:
            return jsonify(error=str(error)), 400
        with lock:
            ht.save(folder, settings)
        start_intel(v, folder)
        return jsonify(ok=True, intel=intel_answer(folder), index=corrected_index(folder))

    @app.post('/api/match/halftime/reset')
    def match_halftime_reset():
        from . import halftime as ht
        body = request.get_json(silent=True) or {}
        try:
            v, folder = assembled(body.get('match'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        with lock:
            ht.reset(folder)
        start_intel(v, folder)
        return jsonify(ok=True, intel=intel_answer(folder), index=corrected_index(folder))

    @app.post('/api/match/event')
    def match_event():
        """{match, kind, ...}: an event correction (fullmatch/gamestate.add_correction)."""
        from . import gamestate, intel
        body = request.get_json(silent=True) or {}
        try:
            _, folder = assembled(body.get('match'))
            snap = intel.snapshot(folder)
            if snap is None or snap.get('state') is None:
                return jsonify(error='Make the match state first.'), 409
            with lock:
                entry = gamestate.add_correction(folder, snap['state'], body)
        except LookupError as error:
            return jsonify(error=str(error)), 404
        except (ValueError, KeyError, TypeError) as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, correction=entry, intel=intel_answer(folder))

    @app.post('/api/match/event/remove')
    def match_event_remove():
        from . import gamestate
        body = request.get_json(silent=True) or {}
        try:
            _, folder = assembled(body.get('match'))
            with lock:
                gamestate.remove_correction(folder, str(body.get('cid') or ''))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, intel=intel_answer(folder))

    # ---------- Player Identity V2 (PLAYER_IDENTITY_V2.md): the review list and the players' reference crops ----------
    @app.get('/api/match/identity/review')
    def match_identity_review():
        """?id=<match>: the ranked review cards (fullmatch/review.py), or state 'not-ready' before the people exist."""
        from . import intel, reid, review
        try:
            _, folder = assembled(request.args.get('id'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        snap = intel.snapshot(folder)
        if snap is None:
            return jsonify(state='not-ready', cards=[])
        out = review.cards(snap, limit=int(request.args.get('limit', review.LIMIT)))
        return jsonify(state='ready', cards=out, pictures=reid.stored_fingerprint(folder) is not None,
                       joins=len(snap['people'].get('joins') or []), conflicts=snap['people'].get('conflicts') or [])

    @app.get('/api/match/identity/thumb')
    def match_identity_thumb():
        """?id=<match>&fragment=<fragment>: the fragment's reference crops (a JPEG strip), 404 without them."""
        from . import reid
        try:
            _, folder = assembled(request.args.get('id'))
        except LookupError as error:
            return jsonify(error=str(error)), 404
        data = reid.thumb(folder, str(request.args.get('fragment') or ''))
        if data is None:
            return jsonify(error='No pictures of this player yet.'), 404
        from flask import Response
        response = Response(data, mimetype='image/jpeg')
        response.headers['Cache-Control'] = 'private, max-age=3600'
        return response

    @app.get('/api/match/view')
    def match_view():
        """One segment's view (its result with the match's names and the frames it owns), sent compressed as stored: the
        browser inflates it (Content-Encoding: gzip). ?id=<match>&segment=<index>."""
        try:
            _, folder = assembled(request.args.get('id'))
            index = json.loads((folder/'assembly'/'match.json').read_text(encoding='utf-8'))
            k = int(request.args.get('segment', -1))
            entry = next(s for s in index['segments'] if s['index'] == k)
        except (LookupError, StopIteration, ValueError) as error:
            return jsonify(error=str(error) or 'No such segment.'), 404
        from flask import Response
        path = folder/'assembly'/entry['view']
        data = path.read_bytes()
        response = Response(data, mimetype='application/json')
        response.headers['Content-Encoding'] = 'gzip'
        response.headers['Content-Length'] = str(len(data))
        return response

    @app.get('/api/match/latest')
    def match_latest():
        """The newest assembled match of the open video (what 'Open the full match' opens)."""
        v = context['video']()
        if v is None:
            return jsonify(match=None)
        for m in mf.find(v.directory):
            if (m.folder/'assembly'/'match.json').exists() and m.data['state'] == 'complete':
                return jsonify(match={'matchId': m.data['matchId'], 'created': m.data['created'],
                                      'assembledAt': (m.data.get('assembly') or {}).get('at'),
                                      'segments': len(m.data['segments']), 'periods': m.data['periods'],
                                      'runtime': m.data.get('runtime')})
        return jsonify(match=None)

    def close():
        s = active['scheduler']
        if s is not None and busy():
            s.stop()
            s.wait(20)
    context['match_close'] = close
    return context


def resumable_of(matches):
    """The incomplete match RESUME ANALYSIS offers (matches newest first): the newest incomplete one of this file, unless
    a newer analysis of it completed (a stopped match the complete one replaced was offered above it)."""
    for m in matches:
        if m['state'] == 'complete' and m['compatible']:
            return None
        if m['state'] in ('paused', 'stopped', 'failed', 'planned') and m['compatible']:
            return m
    return None


def ceil_minutes(seconds):
    return int(math.ceil(float(seconds)/60))
