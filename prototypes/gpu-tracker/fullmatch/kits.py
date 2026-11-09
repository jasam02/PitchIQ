"""Match kits: one team kit model for a whole match, learned before tracking from player shirts sampled across the
match, given to every segment locked (soccer/teams.TeamModel.locked: a run never refits the two team kits).

Why: a segment run learns its two kits from the first shirts it sees (soccer/teams.fit_team_model over 12-24 samples
in the first seconds) and then only blends refits into them. On the user's Veo amateur match (20261105-031658-32abdc,
blue v white, yellow referees) that went wrong in most segments: two shades of blue, blue mixed with white, or the
referees' yellow learned as a team, white never learned at all; segment 15 never learned any kit. By the torso colour
of the tracked shirts, a third of the players never got a team and about 15% the wrong one within their segment, and
the match's A/B letters, linked between segments by those kits (fullmatch/identities.team_mapping, median margin .085
against .80 on the CAN-ISL broadcast), flipped from segment to segment. The colour descriptor itself was not the
problem: on that match the tracker's jersey histograms put blue and white shirts .71-.78 apart (Hellinger, median),
against .31-.44 between two shirts of one kit, at every distance from the camera.

learn() samples one frame every SAMPLE_S seconds of the match periods, detects people with the tracker's detector
(pipeline.detect), keeps the players standing on the pitch (soccer/pitch zone_of over the frame's own pitch analysis),
MIN_HEIGHT_PX tall or more and clear of other people (a crop of two people is a mixture), describes them with the
tracker's descriptor (soccer/appearance.describe), and fits the kits with the tracker's own fit (fit_team_model) on
FITS interleaved subsets of those shirts: the kits are kept only when the subsets agree (AGREE of them within
SAME_KIT of the consensus, whichever letter they used); the referee kit comes from the shirts the detector calls
referees. The result says how the shirts of the sample vote with it (kit_vote), with a colour swatch per kit for the
user to confirm. Nothing is decided when the shirts do not split into two kits: the match then runs as before.

The teams by appearance (APPEARANCE_VERSION). On the same match the colour kits were still wrong for one team: the
white kit has navy side panels and is pale blue in shade, and the 24-bin jersey histogram put those shirts nearer the
blue kit (hand-labelled kick-off shirts, 31 white and 25 blue: white called white 5% of the time, blue 100%), and no
re-binning of it did much better (a pale/vivid split 80-83%, a supervised linear fit on it 73%). The tracker's
appearance descriptor (the OSNet embedding it computes for every person) separates the two teams (95% right, a
nearest-centroid split learned on three kick-offs and tested on the fourth), but only when it is taught with the right
shirts: centroids from a 2-means over the whole match, or seeded by the confident colour votes, were 46-75% right. A
kick-off teaches it (law 8: each team in its own half): kickoff_frames() looks at every second from KICKOFF_BEFORE_S
before to KICKOFF_AFTER_S after each period's start, finds the halfway line as the paint segment the centre circle is
found on (soccer/pitch.find_circle: no calibration needed; the keyless calibration failed on most of the Veo's
kick-off frames, its circle seen too flat), gives every player standing clear of it a side, and keeps a frame as a
kick-off layout when it has KICKOFF_PLAYERS of them, each side KICKOFF_SHARE of them, and their sides are told by
their own appearance (leave-one-out nearest side centroid) KICKOFF_SIDE_ACC of the time; the period's first run of
such frames (KICKOFF_GAP_S apart) is its line-up. The ends swap every period (law 8): one team is the image's left in
the first period and its right in the second. The two centroids are the mean appearance of each team's line-up
shirts over all periods: one period's alone was 73-90% right on open play, the other period's light being another
direction in the descriptor (the two periods' left-right directions were orthogonal, cosine .02). Measured on the
Veo match (line-ups found at 0-7 s and 3363-3378 s; 211 and 141 shirts): 59 hand-labelled players in open play at
five times of the match, 93% decided at EMB_MARGIN, 98% of them right; the 56 kick-off shirts 96%. The letters follow
the colour kits (the team whose line-up shirts' mean colour is nearer kit A is A). The colour kits stay for the
referee and the keepers (soccer/teams.kit_vote).

Burned-in overlays (fixed_overlays). A Veo burns its watermark into the bottom right of every frame and the detector
calls it a person now and then; once the teams were told apart by appearance it became a confirmed white player
(B-07, B-03, B-09: 580-1049 frames in each of the first three segments of the Nov 6 run), because its white letters fit
the white kit and its appearance the white team. collect() keeps every person box of its sampled frames and a small
grey thumbnail of each frame; a box at one spot (OVERLAY_IOU, its centre still to OVERLAY_STEADY) in OVERLAY_SHARE of
the sampled frames while the picture around it changed between its sightings (OVERLAY_SCENE: the camera moved; a
person standing still in front of a still camera is not an overlay) is an overlay. The shirts and line-up players on
it are left out here, and the tracker rejects the person detections on it (soccer/tracker.py, reason 'overlay').

Not claimed: that the user's confirmation is optional (the swatches are there to be checked), goalkeepers (each segment
still learns them), any kits but two teams and one referee kit, matches whose video starts after a period's kick-off
(that period teaches nothing; none at all: the colour kits decide, as before), and broadcast footage (not measured:
there the colour kits already tell the teams apart).
"""
import math

import cv2
import numpy as np

VERSION = 'kits-1'
SAMPLE_S = 10.0         # seconds between sampled frames (a 90-minute match: about 540 frames)
EDGE_S = 2.0            # seconds left out at each end of a period
MIN_SCORE = .25         # detector score of a sampled person (the Veo match's white shirts: median .65, blue .81)
MIN_HEIGHT_PX = 35      # box height: smaller shirts are a few pixels of blur (at 1080p)
CLEAR_IOU = .02         # a box overlapping another person's this much or more is a mixed crop
MIN_QUALITY = .25       # descriptor quality (the tracker's own floor for kit samples)
FITS = 5                # interleaved subsets fitted
AGREE = 4               # ... of which this many must find the same two kits
SAME_KIT = .2           # Hellinger: two fits found the same kit
REFEREE_CUT = .4        # a player shirt this close to the referees' kit is left out of the team fit (a referee or a
                        # keeper in their colour the detector called a player: on the Veo match 172 of 212 were yellow)
MIN_PLAYERS = 120       # usable player shirts needed at all
PEOPLE = {1: 'goalkeeper', 2: 'player', 3: 'referee'}
APPEARANCE_VERSION = 'kickoff-appearance-1'
KICKOFF_BEFORE_S, KICKOFF_AFTER_S, KICKOFF_STEP_S = 10.0, 20.0, 1.0   # the window around each period's start searched
KICKOFF_PLAYERS = 12    # players with a side of the halfway line in a line-up frame
KICKOFF_SHARE = (.3, .7)   # ... each side this share of them
KICKOFF_SIDE_ACC = .8   # ... their sides told by their own appearance (leave-one-out) this often (Veo: line-up .82-1.0,
                        # open play after the kick-off .55-.86)
KICKOFF_GAP_S = 3.0     # line-up frames this close are one run; a period's first run is its line-up
KICKOFF_MIN_HEIGHT_PX = 30
LINE_CLEAR_PX = 8.0     # a foot this close to the halfway line (or a quarter of its box height) has no side
MIN_LINEUP_SHIRTS = 30  # line-up shirts each team needs over the periods
OVERLAY_IOU = .6        # boxes this alike are one fixed spot of the image
OVERLAY_SHARE = .05     # ... seen in this share of the sampled frames at least (the Veo watermark: 30% of them)
OVERLAY_MIN_FRAMES = 12
OVERLAY_STEADY = .004   # ... its box centre's spread (frame widths and heights) at most: it never moves
OVERLAY_SCENE = 12.0    # ... and the picture around it changed between its sightings by this much at the median (mean
                        # absolute grey difference, 0-255, over THUMB-size thumbnails, the spot itself left out)
THUMB = (64, 36)
SWATCH_LIGHT = .75      # a kit's swatch: the median of its brightest quarter of shirts (Veo: the white team's median
                        # shirt, mostly shade and navy panels, was #51678c, its brightest quarter #bebfcc; the blue
                        # team's #1c2f46 and #3a5378; the referees' #5f6046 and #e0da57)


def sample_times(periods, step=SAMPLE_S, edge=EDGE_S):
    """Times (s) every `step` inside each period [{'start', 'end'}], EDGE_S clear of its ends."""
    out = []
    for p in periods:
        a, b = float(p['start'])+edge, float(p['end'])-edge
        t = a
        while t <= b:
            out.append(round(t, 3))
            t += step
    return out


def _iou(a, b):
    w = max(0.0, min(a[2], b[2])-max(a[0], b[0]))
    h = max(0.0, min(a[3], b[3])-max(a[1], b[1]))
    inter = w*h
    union = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-inter
    return inter/union if union > 0 else 0.0


def _swatch(frame, box):
    """The median colour of the shirt (the box's torso, grass left out), as #rrggbb."""
    x1, y1, x2, y2 = box
    w, h = x2-x1, y2-y1
    crop = frame[int(y1+.22*h):int(y1+.45*h), int(x1+.3*w):int(x1+.7*w)]
    if crop.size == 0:
        return None
    px = crop.reshape(-1, 3).astype(np.float32)
    b, g, r = px[:, 0], px[:, 1], px[:, 2]
    keep = ~((g > r+12) & (g > b+8))      # green dominant: grass between the arms
    if keep.sum() >= 4:
        px = px[keep]
    m = np.median(px, axis=0)
    return '#{:02x}{:02x}{:02x}'.format(int(m[2]), int(m[1]), int(m[0]))


def collect(video, times, detector, detail=1280, progress=None, cancelled=None, embedder=None, spots=None):
    """Shirt samples at `times`: [{'t', 'cls', 'jersey', 'shorts', 'weight', 'height', 'swatch', 'embedding'}] and the
    frame count. embedder: (frame, [x1, y1, x2, y2] boxes) -> appearance descriptors (pipeline's appearance.embed).
    spots: a dict that receives every person box of the sampled frames ('sightings': [(frame number, [x, y, w, h])]) and
    each frame's grey thumbnail ('thumbs'), for fixed_overlays()."""
    import pipeline
    from soccer import appearance as app
    from soccer.pitch import FieldFilter, PitchDetector, zone_of
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f'cannot open {video}')
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    field = FieldFilter.with_margin(.35)
    out, frames = [], 0
    try:
        for k, t in enumerate(times):
            if cancelled is not None and cancelled():
                break
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t*fps)))
            ok, frame = cap.read()
            if not ok:
                continue
            frames += 1
            H, W = frame.shape[:2]
            rows = pipeline.detect(detector, frame, detail)
            people = [(r[:4].astype(float).tolist(), PEOPLE[int(r[5])]) for r in rows if int(r[5]) in PEOPLE and float(r[4]) >= MIN_SCORE]
            if spots is not None:
                spots.setdefault('thumbs', {})[k] = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), THUMB, interpolation=cv2.INTER_AREA)
                spots.setdefault('sightings', []).extend((k, [b[0]/W, b[1]/H, (b[2]-b[0])/W, (b[3]-b[1])/H]) for b, _ in people)
            if not people:
                continue
            pitch = PitchDetector().analyze(frame, t, None, False, True)
            grass = app.grass_reference(frame)
            boxes = [b for b, _ in people]
            kept = []
            for i, (b, cls) in enumerate(people):
                height = b[3]-b[1]
                if height < MIN_HEIGHT_PX*H/1080:
                    continue
                if any(_iou(b, o) >= CLEAR_IOU for j, o in enumerate(boxes) if j != i):
                    continue
                norm = [b[0]/W, b[1]/H, (b[2]-b[0])/W, (b[3]-b[1])/H]
                zone = zone_of(pitch, norm, field)[0]
                if zone not in ('inside', 'boundary'):
                    continue
                d = app.describe(frame, b, boxes, None, grass)
                if d.quality < MIN_QUALITY or not d.has_jersey:
                    continue
                kept.append((b, {'t': t, 'cls': cls, 'jersey': np.asarray(d.jersey, float), 'shorts': np.asarray(d.shorts, float),
                                 'weight': float(d.quality), 'height': round(height*1080/H, 1), 'swatch': _swatch(frame, b),
                                 'embedding': None, 'box': norm}))
            if kept and embedder is not None:
                for (_, sample), e in zip(kept, embedder(frame, [b for b, _ in kept])):
                    sample['embedding'] = np.asarray(e, float)
            out += [sample for _, sample in kept]
            if progress is not None:
                progress((k+1)/max(1, len(times)), f'Reading shirts: {k+1} of {len(times)} frames')
    finally:
        cap.release()
    return out, frames


def _fits(players):
    """FITS interleaved subsets of the player shirts (in time order), each fitted with the tracker's fit."""
    from soccer.teams import fit_team_model
    out = []
    for k in range(FITS):
        part = players[k::FITS]
        samples = [{'jersey': s['jersey'], 'shorts': s['shorts'], 'weight': s['weight'], 'order': s['t']} for s in part]
        out.append(fit_team_model(samples, relative=False))
    return out


def _consensus(models):
    """The fit most of the others agree with (the same two kits, either letter), and how many agree with it."""
    from soccer.teams import hellinger
    ready = [m for m in models if m.ready]
    best, best_n = None, 0
    for m in ready:
        n = 0
        for o in ready:
            same = max(hellinger(m.a, o.a), hellinger(m.b, o.b))
            cross = max(hellinger(m.a, o.b), hellinger(m.b, o.a))
            n += min(same, cross) <= SAME_KIT
        if n > best_n:
            best, best_n = m, n
    return best, best_n


def learn(video, periods, detector, detail=1280, step=SAMPLE_S, progress=None, cancelled=None, embedder=None):
    """The match's kits (see the module doc): {'version', 'model' (TeamModel json, locked) or None, 'refused',
    'samples', 'agreement', 'separation', 'votes', 'swatches', 'appearance'}. embedder: the tracker's appearance
    descriptor (None: the colour kits alone, as before)."""
    say = progress or (lambda f, text: None)
    times = sample_times(periods, step)
    spots = {}
    shirts, frames = collect(video, times, detector, detail, lambda f, text: say(.8*f, text), cancelled, embedder, spots)
    overlays = fixed_overlays(spots.get('sightings') or [], spots.get('thumbs') or {}, frames)
    if overlays:
        shirts = [s for s in shirts if not on_overlay(s.get('box'), overlays)]
    lineups = None
    if embedder is not None:
        lineups = kickoff_frames(video, periods, detector, embedder, detail, lambda f, text: say(.8+.15*f, text), cancelled,
                                 overlays)
    out = fit(shirts, frames, len(times), step, lineups)
    out['overlays'] = overlays
    say(1.0, 'Kits ready' if out['model'] else 'No match kits')
    return out


def fit(shirts, frames, sampled, step=SAMPLE_S, lineups=None):
    """learn()'s decision from collected shirts (collect()) and the periods' kick-off frames (kickoff_frames())."""
    from soccer.teams import TeamModel, fit_team_model, hellinger, kit_vote, with_referee
    players = [s for s in shirts if s['cls'] == 'player']
    referees = [s for s in shirts if s['cls'] == 'referee']
    referee = with_referee(TeamModel(), [(s['jersey'], s['shorts']) for s in referees]).referee
    if referee is not None:
        players = [s for s in players if hellinger(s['jersey'], referee) >= REFEREE_CUT]
    out = {'version': VERSION, 'model': None, 'refused': None, 'step': step,
           'samples': {'frames': frames, 'sampledFrames': sampled, 'players': len(players), 'referees': len(referees),
                       'goalkeepers': sum(s['cls'] == 'goalkeeper' for s in shirts)}}
    if len(players) < MIN_PLAYERS:
        out['refused'] = f'only {len(players)} clear player shirts on the pitch were found ({MIN_PLAYERS} needed)'
        return out
    models = _fits(players)
    model, agree = _consensus(models)
    out['agreement'] = {'fits': FITS, 'agree': agree, 'needed': AGREE}
    if model is None or agree < AGREE:
        out['refused'] = (f'the shirts did not split into the same two kits: {agree} of {FITS} subsets agreed ({AGREE} needed)'
                          if model is not None else 'the shirts did not split into two kits')
        return out
    # The kits from all the shirts, starting from the consensus (fit_team_model keeps its letters and refines it).
    samples = [{'jersey': s['jersey'], 'shorts': s['shorts'], 'weight': s['weight'], 'order': s['t']} for s in players]
    full = fit_team_model(samples, model, relative=False)
    if not full.ready or max(hellinger(full.a, model.a), hellinger(full.b, model.b)) > SAME_KIT:
        full = model
    full = with_referee(full, [(s['jersey'], s['shorts']) for s in referees])
    full = full.replace(samples=len(players), locked=True)
    out['separation'] = round(float(hellinger(full.a, full.b)), 3)
    if lineups is not None:
        found = appearance_teams(lineups, full)
        out['appearance'] = found['report']
        if found['a'] is not None:
            full = full.replace(emb_a=found['a'], emb_b=found['b'])
    votes, swatches = {'A': 0, 'B': 0, 'none': 0}, {'A': [], 'B': [], 'referee': []}
    every = [s for s in shirts if s['cls'] == 'player']
    for s in every:
        v = kit_vote(full, s['jersey'], s['shorts'], s.get('embedding'))
        key = v.team if v.team in ('A', 'B') else 'none'
        votes[key] += 1
        if key in ('A', 'B') and s['swatch']:
            swatches[key].append(s['swatch'])
    ref_votes = {'referee': 0, 'team': 0, 'none': 0}
    for s in referees:
        v = kit_vote(full, s['jersey'], s['shorts'], s.get('embedding'))
        ref_votes['referee' if v.ref_like else 'team' if v.team else 'none'] += 1
        if s['swatch']:
            swatches['referee'].append(s['swatch'])
    n = max(1, len(every))
    out['votes'] = {k: round(v/n, 3) for k, v in votes.items()}
    out['refereeVotes'] = {k: round(v/max(1, len(referees)), 3) for k, v in ref_votes.items()}
    out['swatches'] = {k: _median_hex(v, SWATCH_LIGHT) for k, v in swatches.items()}
    out['model'] = full.to_json()
    return out


def _iou_xywh(a, b):
    w = max(0.0, min(a[0]+a[2], b[0]+b[2])-max(a[0], b[0]))
    h = max(0.0, min(a[1]+a[3], b[1]+b[3])-max(a[1], b[1]))
    inter = w*h
    union = a[2]*a[3]+b[2]*b[3]-inter
    return inter/union if union > 0 else 0.0


def on_overlay(box, overlays):
    """Is a normalized [x, y, w, h] box on one of the overlays (its centre inside one, or overlapping it by IoU .3)?
    overlays: [{'box': [x, y, w, h]}] or plain boxes."""
    if not box or not overlays:
        return False
    cx, cy = box[0]+box[2]/2, box[1]+box[3]/2
    for o in overlays:
        b = o['box'] if isinstance(o, dict) else o
        if b[0] <= cx <= b[0]+b[2] and b[1] <= cy <= b[1]+b[3]:
            return True
        if _iou_xywh(box, b) >= .3:
            return True
    return False


def fixed_overlays(sightings, thumbs, sampled):
    """Burned-in overlays the detector takes for people: the boxes at one fixed spot of the image (OVERLAY_IOU, the
    centre spread under OVERLAY_STEADY) in OVERLAY_SHARE of the sampled frames or more, whose surroundings changed
    between their sightings (OVERLAY_SCENE: the camera moved). sightings: [(frame number, [x, y, w, h])], thumbs: {frame
    number: grey thumbnail}. [{'box' (the median box, normalized), 'frames', 'share', 'scene'}]."""
    clusters = []
    for k, b in sightings:
        best, best_iou = None, OVERLAY_IOU
        for c in clusters:
            o = _iou_xywh(b, c['ref'])
            if o >= best_iou:
                best, best_iou = c, o
        if best is None:
            clusters.append({'ref': list(b), 'boxes': [list(b)], 'frames': {k}})
        else:
            best['boxes'].append(list(b))
            best['frames'].add(k)
            if len(best['boxes']) <= 50 or len(best['boxes']) % 25 == 0:
                best['ref'] = [float(v) for v in np.median(best['boxes'], axis=0)]
    need = max(OVERLAY_MIN_FRAMES, OVERLAY_SHARE*max(1, sampled))
    out = []
    for c in clusters:
        if len(c['frames']) < need:
            continue
        B = np.asarray(c['boxes'], float)
        centres = B[:, :2]+B[:, 2:]/2
        if float(centres.std(axis=0).max()) > OVERLAY_STEADY:
            continue
        box = np.median(B, axis=0)
        ks = sorted(k for k in c['frames'] if k in thumbs)
        diffs = []
        for a, b in zip(ks, ks[1:]):
            ta, tb = thumbs[a].astype(np.float32), thumbs[b].astype(np.float32)
            mask = np.ones(ta.shape, bool)
            h, w = ta.shape
            x0, y0 = int(box[0]*w), int(box[1]*h)
            x1, y1 = int(np.ceil((box[0]+box[2])*w)), int(np.ceil((box[1]+box[3])*h))
            mask[max(0, y0-1):y1+1, max(0, x0-1):x1+1] = False
            diffs.append(float(np.abs(ta-tb)[mask].mean()))
        scene = float(np.median(diffs)) if diffs else 0.0
        if scene < OVERLAY_SCENE:
            continue
        out.append({'box': [round(float(v), 4) for v in box], 'frames': len(c['frames']),
                    'share': round(len(c['frames'])/max(1, sampled), 3), 'scene': round(scene, 1)})
    return out


def _halfway(frame, t):
    """The halfway line as the paint segment the centre circle is found on (pixels, a above b), or None."""
    from soccer.pitch import PitchDetector, find_circle
    H, W = frame.shape[:2]
    det = PitchDetector()
    model = det.analyze(frame, float(t))
    if not model.reliable:
        return None
    circle, seg = find_circle(det.masks, model, on_grass=True)
    if seg is None:
        return None
    a, b = np.array(seg['a'], float)*(W, H), np.array(seg['b'], float)*(W, H)
    return (b, a) if b[1] < a[1] else (a, b)


def sides(boxes, line):
    """For each box's feet: True left of the line (which runs down the image), False right of it, None on it."""
    a, b = line
    d = b-a
    length = max(float(np.hypot(*d)), 1e-9)
    out = []
    for x1, y1, x2, y2 in boxes:
        cross = d[0]*(y2-a[1])-d[1]*((x1+x2)/2-a[0])
        out.append(None if abs(cross)/length < max(LINE_CLEAR_PX, .25*(y2-y1)) else bool(cross > 0))
    return out


def side_accuracy(E, left):
    """How often a person's side is told by the others' appearance (leave-one-out nearest side centroid, cosine)."""
    E, left = np.asarray(E, float), np.asarray(left, bool)
    right = 0
    for i in range(len(E)):
        m = np.ones(len(E), bool)
        m[i] = False
        cl, cr = E[m & left].sum(axis=0), E[m & ~left].sum(axis=0)
        nl, nr = float(np.linalg.norm(cl)), float(np.linalg.norm(cr))
        if nl > 0 and nr > 0:
            right += bool((float(E[i] @ cl)/nl > float(E[i] @ cr)/nr) == bool(left[i]))
    return right/max(1, len(E))


def kickoff_frames(video, periods, detector, embedder, detail=1280, progress=None, cancelled=None, overlays=()):
    """Every KICKOFF_STEP_S from KICKOFF_BEFORE_S before to KICKOFF_AFTER_S after each period's start: the frames with
    a halfway line and KICKOFF_PLAYERS players on its two sides (KICKOFF_SHARE each), as [{'period', 't', 'left'
    (bools), 'embedding' (unit rows), 'jersey', 'accuracy' (side_accuracy)}]; lineup() picks the line-up among them."""
    import pipeline
    from soccer import appearance as app
    from soccer.pitch import FieldFilter, PitchDetector, zone_of
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f'cannot open {video}')
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    field = FieldFilter.with_margin(.35)
    times = []
    for k, p in enumerate(periods):
        t, end = max(0.0, float(p['start'])-KICKOFF_BEFORE_S), min(float(p['end']), float(p['start'])+KICKOFF_AFTER_S)
        while t <= end+1e-9:
            times.append((k, round(t, 3)))
            t += KICKOFF_STEP_S
    out = []
    try:
        for n, (k, t) in enumerate(times):
            if cancelled is not None and cancelled():
                break
            if progress is not None:
                progress(n/max(1, len(times)), f'Looking for the kick-offs: {n+1} of {len(times)} frames')
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t*fps)))
            ok, frame = cap.read()
            if not ok:
                continue
            H, W = frame.shape[:2]
            line = _halfway(frame, t)
            if line is None:
                continue
            rows = pipeline.detect(detector, frame, detail)
            people = [r[:4].astype(float).tolist() for r in rows if int(r[5]) == 2 and float(r[4]) >= MIN_SCORE]
            pitch = PitchDetector().analyze(frame, t, None, False, True)
            boxes = [b for b in people if b[3]-b[1] >= KICKOFF_MIN_HEIGHT_PX*H/1080
                     and zone_of(pitch, [b[0]/W, b[1]/H, (b[2]-b[0])/W, (b[3]-b[1])/H], field)[0] in ('inside', 'boundary')
                     and not on_overlay([b[0]/W, b[1]/H, (b[2]-b[0])/W, (b[3]-b[1])/H], overlays)]
            side = sides(boxes, line)
            keep = [i for i, v in enumerate(side) if v is not None]
            left = np.array([side[i] for i in keep], bool)
            if len(keep) < KICKOFF_PLAYERS or not KICKOFF_SHARE[0] <= float(left.mean()) <= KICKOFF_SHARE[1]:
                continue
            boxes = [boxes[i] for i in keep]
            E = np.asarray(embedder(frame, boxes), float)
            E = E/np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-9)
            grass = app.grass_reference(frame)
            jerseys = [np.asarray(app.describe(frame, b, boxes, None, grass).jersey, float) for b in boxes]
            out.append({'period': k, 't': t, 'left': left, 'embedding': E, 'jersey': jerseys,
                        'accuracy': round(side_accuracy(E, left), 3)})
    finally:
        cap.release()
    return out


def lineup(frames, period):
    """The period's line-up: its first run of kick-off layout frames (KICKOFF_SIDE_ACC, KICKOFF_GAP_S apart)."""
    good = sorted((f for f in frames if f['period'] == period and f['accuracy'] >= KICKOFF_SIDE_ACC), key=lambda f: f['t'])
    run = []
    for f in good:
        if run and f['t']-run[-1]['t'] > KICKOFF_GAP_S:
            break
        run.append(f)
    return run


def appearance_teams(frames, colour):
    """The two teams' appearance centroids from the periods' line-ups (the ends swap every period: one team is the
    image's left in even periods, its right in odd ones), lettered by the colour kits (colour: the TeamModel): {'a', 'b'
    (unit vectors, or None when the line-ups give under MIN_LINEUP_SHIRTS of a team), 'report'}."""
    from soccer.teams import hellinger
    periods = sorted({f['period'] for f in frames})
    runs = {p: lineup(frames, p) for p in periods}
    X, Y, jx, jy = [], [], [], []
    for p, run in runs.items():
        for f in run:
            mine = f['left'] if p % 2 == 0 else ~f['left']
            X += list(f['embedding'][mine])
            Y += list(f['embedding'][~mine])
            jx += [j for j, m in zip(f['jersey'], mine) if m and j.sum() > 0]
            jy += [j for j, m in zip(f['jersey'], mine) if not m and j.sum() > 0]
    report = {'version': APPEARANCE_VERSION, 'lineups': {str(p): [f['t'] for f in run] for p, run in runs.items()},
              'shirts': [len(X), len(Y)], 'used': False}
    if min(len(X), len(Y)) < MIN_LINEUP_SHIRTS:
        report['refused'] = (f'the kick-off line-ups gave {min(len(X), len(Y))} shirts of a team ({MIN_LINEUP_SHIRTS} needed): '
                             'the colour kits decide the teams')
        return {'a': None, 'b': None, 'report': report}
    cx, cy = np.mean(X, axis=0), np.mean(Y, axis=0)
    cx, cy = cx/np.linalg.norm(cx), cy/np.linalg.norm(cy)
    mx, my = (np.mean(jx, axis=0) if jx else None), (np.mean(jy, axis=0) if jy else None)
    x_is_a = (mx is None or my is None or
              hellinger(mx, colour.a)+hellinger(my, colour.b) <= hellinger(mx, colour.b)+hellinger(my, colour.a))
    report.update(used=True, cosine=round(float(cx @ cy), 4), firstPeriodLeft='A' if x_is_a else 'B')
    return {'a': cx if x_is_a else cy, 'b': cy if x_is_a else cx, 'report': report}


def _median_hex(values, light=0.0):
    """The median colour of the swatches; light: of the brightest (1-light) of them only."""
    if not values:
        return None
    rgb = np.array([[int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)] for v in values], float)
    if light > 0 and len(rgb) >= 8:
        bright = rgb.max(axis=1)
        rgb = rgb[bright >= np.quantile(bright, light)]
    m = np.median(rgb, axis=0)
    return '#{:02x}{:02x}{:02x}'.format(*(int(x) for x in m))


def swapped(result):
    """The same kits with the letters exchanged (the user's 'swap A and B')."""
    from soccer.teams import TeamModel
    if not result or not result.get('model'):
        return result
    m = TeamModel.from_json(result['model'])
    m = m.replace(a=m.b, b=m.a, spread_a=m.spread_b, spread_b=m.spread_a, shorts_a=m.shorts_b, shorts_b=m.shorts_a,
                  emb_a=m.emb_b, emb_b=m.emb_a)
    out = dict(result)
    out['model'] = m.to_json()
    sw = dict(result.get('swatches') or {})
    sw['A'], sw['B'] = sw.get('B'), sw.get('A')
    out['swatches'] = sw
    v = dict(result.get('votes') or {})
    v['A'], v['B'] = v.get('B'), v.get('A')
    out['votes'] = v
    return out


def seed(previous, result):
    """A segment job's 'previous' (the corrections' remembered people, or None) with the match's locked kits."""
    if not result or not result.get('model'):
        return previous
    out = dict(previous or {}) | {'teams': result['model']}
    if result.get('overlays'):
        out['overlays'] = [o['box'] for o in result['overlays']]
    return out
