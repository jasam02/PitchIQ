"""Building the match report: inputs -> plan (plan.py) -> words (words.py) -> pictures (telestrate.py, the exact source
frames) -> pages (layout.py) -> checks -> bytes. The route caches the PDF beside the match's coaching reports.

Inputs (one dict, everything the analysis already saved; nothing is tracked again):
    team, profile        the team the report is for and its coaching profile (level, age group, format)
    teams                {A|B: {kit, label}} as the page names them
    report               the team's key-moments report with the coach's goal-review corrections merged
    possession           the possession answer (GET /api/possession2) or None
    attacking            the attacking answer (GET /api/attacking) or None
    shape                {A: team-shape report, B: team-shape report} (GET /api/team-shape) or {}
    intel                the match state answer (GET /api/match/intel) or None: goals, halftime, the match clock
    score                {'confirmed': bool, 'A': n, 'B': n}: printed only when the coach confirmed it
    video                {'path', 'fps'}

Labels on the pictures. A ringed player gets a small label only when it cannot mislead: 'Player 9' when the paragraph
names that player so (a confirmed label no other player of the moment shares), else the part they played ('Runner',
'Presser': the moment's focus is its subject), else none. The caption names the rings the same way.

The checks (verify): at most MAX_PAGES pages, every character in the PDF's font (nothing replaced), no tracking id,
internal word or question mark in the printed text (words.check).
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path

import numpy as np

from . import figures as fg, layout as lo, plan as pl, telestrate as ts, words as wd

VERSION = 1
MAX_PAGES = 4
STEPS = ('Reading the analysis', 'Choosing the findings', 'Drawing the pictures', 'Laying out the pages')
HERE = Path(__file__).resolve().parent
DEPENDS = [HERE/n for n in ('__init__.py', 'build.py', 'exercises.json', 'figures.py', 'layout.py', 'plan.py', 'telestrate.py', 'words.py')]+[
    HERE.parent/'coaching'/'pdf.py', HERE.parent/'coaching'/'drills.json']
GOAL_RING = {        # a goal phase's ringed player (goal_story._evidence), when no confirmed name: (group, phase) -> word
    ('scored', 'buildup'): 'won the ball', ('scored', 'development'): 'on the ball', ('scored', 'decisive'): 'on the ball',
    ('scored', 'finish'): 'shot', ('conceded', 'buildup'): 'loose ball', ('conceded', 'decisive'): 'nearest defender'}


def code_sha():
    h = hashlib.sha256()
    for p in DEPENDS:
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b'-')
    return h.hexdigest()


def _canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), default=str)


def cache_key(inputs):
    """The report's key: the inputs that change what it says (not the video path) and the code that writes it."""
    h = hashlib.sha256()
    for part in (VERSION, code_sha(), inputs.get('team'), inputs.get('profile'), inputs.get('score'), inputs.get('teams'),
                 inputs.get('report'), _poss_key(inputs.get('possession')), _att_key(inputs.get('attacking')),
                 inputs.get('shape'), _intel_key(inputs.get('intel'))):
        h.update(_canon(part).encode('utf-8'))
        h.update(b'|')
    return h.hexdigest()[:16]


def _poss_key(a):
    if not isinstance(a, dict) or a.get('state') != 'ready':
        return None
    est = a.get('estimate') or {}
    return {'match': est.get('match'), 'halves': est.get('halves'), 'directions': est.get('directions')}


def _att_key(a):
    if not isinstance(a, dict) or a.get('state') != 'ready':
        return None
    return {'analysis': a.get('analysis'), 'checks': a.get('checks')}


def _intel_key(a):
    if not isinstance(a, dict):
        return None
    return {'events': [e for e in a.get('events') or [] if isinstance(e, dict) and e.get('type') == 'GOAL'],
            'halftime': a.get('halftime'), 'recording': a.get('recording')}


# ---------------------------------------------------------------- names
def player_name(display):
    """'Player 9' for a confirmed label ('A-09'), 'Goalkeeper' for a keeper's; None otherwise (a label that is not sure
    is never printed as a number: voice.py's rule)."""
    from soccer.moments import voice
    s = str(display or '')
    if voice.KEEPER_LABEL.match(s):
        return 'Goalkeeper'
    m = voice.CONFIRMED_LABEL.match(s)
    return f'Player {int(m.group(2))}' if m else None


def ring_names(c, f, ctx, labels):
    """{focus id: label text} of the ringed players of a figure (see the module doc)."""
    els = [e for e in (f.get('overlay') or {}).get('elements') or [] if isinstance(e, dict)]
    focus = [e.get('id') for e in els if e.get('type') == 'focus' and e.get('id')]
    own = [e.get('id') for e in els if e.get('type') in ('focus', 'support') and e.get('id')]
    if c.get('example') and c['example'] in ctx.moments:
        m = ctx.moments[c['example']]
        own = [p for g in ('focus', 'support') for p in (m.get('players') or {}).get(g) or []] or own
        said = ' '.join(str(m.get(k) or '') for k in ('what', 'why'))
        word = wd.FOCUS_WORD.get(m.get('kind'))
    else:
        said = ' '.join(str(p.get('text') or '') for p in ((c.get('goalExample') or {}).get('breakdown') or c.get('breakdown') or {}).get('phases') or [])
        group = (c.get('goal') or {}).get('group') or 'scored'
        promoted = next((e.get('promoted') for e in els if e.get('type') == 'focus' and e.get('promoted')), None)
        word = {'runner': 'runner', 'defender': 'nearest defender'}.get(promoted) or GOAL_RING.get((group, f.get('phase')))
    team_name = ctx.name[ctx.team]
    out = {}
    for pid in focus:
        disp = (labels or {}).get(pid)
        name = player_name(disp)
        twins = [p for p in own if (labels or {}).get(p) == disp]
        if name and len(twins) <= 1 and (name == 'Goalkeeper' or re.search(rf"{team_name}'s {name}\b", said)):
            out[pid] = name
        elif word and len(focus) == 1:
            out[pid] = wd.cap(word)
    return out


# ---------------------------------------------------------------- pictures
def marked_defender(els, team):
    """The index of the team's player an opponent's ball carrier is measured against in a goal phase (goal_story's
    'opponent' relation from the carrier to the nearest defender), or None."""
    for e in els:
        if isinstance(e, dict) and e.get('type') == 'relation' and e.get('kind') == 'opponent':
            for pid in (e.get('a'), e.get('b')):
                if isinstance(pid, str) and pid.startswith(team+'-'):
                    k = next((i for i, x in enumerate(els) if isinstance(x, dict) and x.get('type') == 'player'
                              and x.get('id') == pid), None)
                    if k is not None:
                        return k
    return None


def own_focus(overlay, team, tone='strength'):
    """The overlay with the report's own team as its focus: an opponent ringed as a focus (a goal phase names the player
    who lost the ball) is drawn as an opponent, so green and amber always mean the team's own play; when that leaves no
    focus, the team's supporting player of the moment becomes it."""
    els = []
    for e in overlay.get('elements') or []:
        if isinstance(e, dict) and e.get('type') == 'focus' and isinstance(e.get('id'), str) and not e['id'].startswith(team+'-'):
            e = dict(e, type='player', kind='O', emphasis=True)
        els.append(e)
    if not any(isinstance(e, dict) and e.get('type') == 'focus' for e in els):
        own = [k for k, e in enumerate(els) if isinstance(e, dict) and e.get('type') == 'support'
               and str(e.get('id') or '').startswith(team+'-')]
        if len(own) == 1:                # a goal phase's supporting player is a runner (goal_story._evidence)
            els[own[0]] = dict(els[own[0]], type='focus', tone='strength' if tone == 'strength' else 'review',
                               promoted='runner')
        else:                            # a goal conceded: the team's nearest player to the ball carrier (its relation)
            k = marked_defender(els, team)
            if k is not None:
                els[k] = dict(els[k], type='focus', tone='review', promoted='defender')
    return dict(overlay, elements=els)


def frame_jobs(plan):
    """[(finding, figure)] of the selected findings whose figure is a video frame."""
    out = []
    for sec in plan['chosen'].values():
        for c in sec:
            f = c.get('figure')
            if isinstance(f, dict) and f.get('kind') == 'frame' and isinstance(f.get('frame'), int):
                out.append((c, f))
    return out


def sample_of(data, frame, t):
    s = int(np.searchsorted(data.frame, frame))
    if 0 <= s < len(data.frame) and int(data.frame[s]) == int(frame):
        return s
    return data.sample_at(float(t)) if fg.finite(t) else None


def people_boxes(data, s):
    W, Hh = data.meta.get('videoSize') or [1920, 1080]
    out = []
    r = data.rows(s)
    for i in range(r.start, r.stop):
        b = data.box[i]
        if np.all(np.isfinite(b)):
            out.append([float(b[0]*W), float(b[1]*Hh), float(b[2]*W), float(b[3]*Hh)])
    return out


def pictures(plan, video, data, labels):
    """{finding id: picture} (telestrate.picture) for the findings shown on a video frame; a finding whose frame cannot be
    read is drawn as its 2D diagram instead (layout's fallback), or left out."""
    from soccer.coaching import frames as fr
    from soccer.moments import overlay as ov
    jobs = frame_jobs(plan)
    if not jobs:
        return {}
    times = {f['frame']: f.get('time') for _, f in jobs if fg.finite(f.get('time'))}
    images = {}
    for frame, image, error in fr.iter_frames(video['path'], [f['frame'] for _, f in jobs], times=times, fps=video.get('fps')):
        images[frame] = image
    ctx = plan['ctx']
    out = {}
    for c, f in jobs:
        image = images.get(f['frame'])
        if image is None:
            continue
        H, boxes = None, []
        if data is not None:
            s = sample_of(data, f['frame'], f.get('time'))
            if s is not None:
                H, _, _ = ov.frame_facts(data, s, set(f.get('players') or []))
                boxes = people_boxes(data, s)
        overlay = own_focus(f['overlay'], ctx.team, c['tone'])
        f = dict(f, overlay=overlay)
        names = ring_names(c, f, ctx, labels)
        pic = ts.picture(image, overlay, H, boxes, names, tone=c['tone'])
        focus = [e.get('id') for e in (overlay.get('elements') or []) if isinstance(e, dict) and e.get('type') == 'focus']
        pic['focusNames'] = [names[p] if names[p].startswith(('Player', 'Goalkeeper')) else
                             wd.FOCUS_CAPTION.get(names[p].lower(), 'the '+names[p].lower()) for p in focus if p in names]
        pic['focusCount'] = len(focus)
        out[c['id']] = pic
    return out


# ---------------------------------------------------------------- the pages
def tiles(ctx):
    """The overview's stat tiles: only figures that were determined."""
    out = []
    me, them = ctx.team, ctx.opp
    p = ctx.possession
    if p:
        out.append({'label': 'Possession', 'value': f'{p[me]}%', 'other': f'v {p[them]}%', 'note': p['levelText']})
    t = ctx.tally
    if t:
        a, b = t[me], t[them]
        out.append({'label': 'Shots', 'value': str(a['shots']), 'other': f"v {b['shots']}"})
        out.append({'label': 'On target', 'value': str(a['onTarget']), 'other': f"v {b['onTarget']}"})
        if a['xg'] is not None and b['xg'] is not None and ctx.band != 'development':
            out.append({'label': 'xG', 'value': f"{a['xg']:.2f}", 'other': f"v {b['xg']:.2f}", 'note': 'PitchIQ estimate'})
        out.append({'label': 'Corners', 'value': str(a['corners']), 'other': f"v {b['corners']}"})
        if a['third']['total'] or b['third']['total']:
            out.append({'label': 'Final-third entries', 'value': str(a['third']['total']), 'other': f"v {b['third']['total']}"})
    return out[:6]


def head(ctx, inputs):
    teams = ctx.label
    prof = ctx.profile
    meta = []
    if prof.get('ageGroup'):
        meta.append(str(prof['ageGroup']))
    meta.append(f"Level {ctx.level} ({ctx.band})")
    if prof.get('format'):
        meta.append(str(prof['format']).replace('v', ' v '))
    out = {'title': f"{teams['A']} v {teams['B']}", 'for': f'Coaching report for {teams[ctx.team]}', 'meta': '  ·  '.join(meta)}
    score = inputs.get('score') or {}
    if score.get('confirmed') and isinstance(score.get('A'), int) and isinstance(score.get('B'), int):
        out['score'] = f"{score['A']} – {score['B']}"
    else:
        out['note'] = 'Score not confirmed by the coach, so it is not printed.'
    return out


def finding_block(c, ctx, pics, priority, required):
    t = c['text']
    fig = c.get('figure') or {}
    pic = pics.get(c['id'])
    if fig.get('kind') == 'frame' and pic is None:
        m = ctx.moments.get(c.get('example')) if c.get('example') else None
        dg = ((m or {}).get('evidence') or {}).get('diagram')
        if not isinstance(dg, dict):
            return None
        fig = dict(fig, kind='diagram', diagram=dg)
        c['figure'] = fig
    count = wd.freq_text(c, short=True) if c['topic'] not in pl.STAT_TOPICS else None
    minute, video = t.get('minute') or '', t.get('video') or ''
    if fg.finite(fig.get('time')):                   # the caption gives the time of the picture itself
        minute, video = ctx.minute(fig['time']), fg.video_clock(fig['time'])
    if fig.get('kind') == 'frame':
        cap = lo.caption(minute, video, set(pic.get('drawn') or []), c['tone'], pic.get('focusNames') or [],
                         focus_count=pic.get('focusCount', 1))
    elif fig.get('kind') == 'diagram':
        cap = lo.caption(minute, video, set(), c['tone'], [], vector='diagram')
    else:
        cap = lo.caption(minute, video, set(), c['tone'], [], vector=fig.get('kind'), against=fig.get('against'))
    return lo.FindingBlock(c['id'], dict(t, tone=c['tone']), fig, pic, cap, priority=priority, required=required, count=count)


SECTION_HEADS = {'attack': ('In possession', 'Attacking play'), 'defence': ('Out of possession', 'Defending'),
                 'transition': ('Transitions', 'Winning and losing the ball')}


def section_blocks(sec, plan, pics, small=False):
    ctx = plan['ctx']
    blocks = []
    for k, c in enumerate(plan['chosen'].get(sec) or []):
        b = finding_block(c, ctx, pics, priority=c['score']-(.2 if k else 0), required=(k == 0))
        if b is not None:
            blocks.append(b)
    if not blocks:
        return []
    if not any(b.required for b in blocks):
        blocks[0].required = True
    kicker, title = SECTION_HEADS[sec]
    return [lo.SectionHead(kicker, title, wd.section_intro(sec, ctx), small=small)]+blocks


def shapes_block(ctx):
    sh = ctx.shape.get(ctx.team) or {}
    phases = sh.get('phases') or {}
    items, named = [], []
    for key, name in (('attack', 'With the ball'), ('defence', 'Without the ball')):
        ph = phases.get(key)
        if ph and ph.get('drawable'):
            line = sh.get('line')
            items.append({'phase': ph, 'title': f"{name}: {fg.formation_text(ph)}",
                          'line': line['median'] if key == 'defence' and line and not line['low'] else None})
        elif ph and ph.get('formation'):
            named.append(f"{name.lower()} the shape was closest to a {fg.formation_text(ph)}, too unclear to draw")
    if not items:
        return None
    facts = []
    line = sh.get('line')
    if line and not line['low']:
        facts.append(('Back line', f"{line['median']:.0f} m from goal on average"))
    if fg.finite(sh.get('width')):
        facts.append(('Team width', f"{sh['width']:.0f} m on average"))
    if fg.finite(sh.get('length')):
        facts.append(('Team length', f"{sh['length']:.0f} m on average"))
    note = 'Average positions over the match in each phase; lines join the players of a unit.'
    if any(it.get('line') for it in items):
        note += " Dashed: the back line's average height without the ball."
    if named:
        note += ' '+wd.cap('; '.join(named))+'.'
    return lo.Shapes(items, note, facts)


def halves_block(ctx):
    """The match by half (possession, shots, on target, xG, entries, corners), only the rows that were determined."""
    halves = [h for h in ctx.halves if h.get('name') in ('first half', 'second half')][:2]
    if len(halves) != 2:
        return None
    me, them = ctx.team, ctx.opp
    rows = []
    poss = [fg.possession(ctx.inputs.get('possession'), (h['t0'], h['t1'])) for h in halves]
    if all(poss):
        rows.append(('Possession', [(f"{p[me]}%", f"{p[them]}%") for p in poss]))
    if ctx.attacking:
        checks = fg.read_checks(ctx.attacking.get('checks'))
        tl = [fg.tally(ctx.attacking.get('analysis'), (h['t0'], h['t1']+1e-6), checks) for h in halves]
        rows.append(('Shots', [(str(t[me]['shots']), str(t[them]['shots'])) for t in tl]))
        rows.append(('On target', [(str(t[me]['onTarget']), str(t[them]['onTarget'])) for t in tl]))
        if ctx.band != 'development' and all(t[me]['xg'] is not None and t[them]['xg'] is not None for t in tl):
            rows.append(('xG (estimate)', [(f"{t[me]['xg']:.2f}", f"{t[them]['xg']:.2f}") for t in tl]))
        rows.append(('Final-third entries', [(str(t[me]['third']['total']), str(t[them]['third']['total'])) for t in tl]))
        rows.append(('Corners', [(str(t[me]['corners']), str(t[them]['corners'])) for t in tl]))
    if len(rows) < 2:
        return None
    return lo.HalfTable(['First half', 'Second half'], rows, ctx.name[me], ctx.name[them])


def assemble(plan, inputs, pics):
    """([[blocks of page 1], [blocks of page 2], ...], kept finding ids, dropped block names)."""
    ctx = plan['ctx']
    room = lo.BOTTOM-lo.TOP
    pages = []
    specs = [p for p in plan['pages'] if p != ['overview']]
    small = len(specs) == 2
    leftovers = []
    for spec in specs:
        blocks = list(leftovers)
        leftovers = []
        for k, part in enumerate(spec):
            if part in SECTION_HEADS:
                blocks += section_blocks(part, plan, pics, small=small and k > 0)
            elif part == 'setpieces':
                text = wd.setpieces_text(plan['setpieces'], ctx)
                if text:
                    blocks.append(lo.Box('Set pieces', text, priority=.35, name='setpieces'))
            elif part == 'training':
                cards = [wd.training_card(p, ctx) for p in plan['training']]
                if cards:
                    blocks.append(lo.Training(cards))
                blocks.append(lo.Box('About this report', wd.data_note(ctx), size=7.4, lead=9.6, required=True, name='note'))
        if not any(isinstance(b, (lo.FindingBlock, lo.Training)) for b in blocks):
            leftovers = blocks            # a page with no finding: its boxes go to the next page
            continue
        pages.append(blocks)
    if leftovers:
        if pages:
            pages[-1] += leftovers
        else:
            pages.append(leftovers)
    fitted, dropped = [], []
    for b in pages:
        kept, gone = lo.fit(b, room)
        fitted.append(kept)
        dropped += gone
    for b in list(dropped):              # a box that did not fit its page goes to the section page with the most room
        if isinstance(b, lo.Box) and fitted:
            page = max(fitted, key=lambda pg: room-sum(x.height() for x in pg))
            if room-sum(x.height() for x in page) >= b.height():
                page.append(b)
                dropped.remove(b)
    kept_ids = [b.fid for bl in fitted for b in bl if isinstance(b, lo.FindingBlock)]
    trainer = next((b for bl in fitted for b in bl if isinstance(b, lo.Training)), None)
    plan['training'] = plan['training'][:trainer.keep] if trainer is not None else []
    well = plan['well']
    work = plan['work']
    first = [lo.Overview(head(ctx, inputs), tiles(ctx), wd.summary(ctx, well, work), [wd.bullet(c, ctx) for c in well],
                         [wd.bullet(c, ctx) for c in work], wd.missing_note(ctx))]
    sb = shapes_block(ctx)
    if sb is not None:
        first.append(sb)
    hb = halves_block(ctx)
    if hb is not None:
        first.append(hb)
    return [first]+fitted, kept_ids, [getattr(b, 'fid', None) or b.name for b in dropped]


def verify(info, pages_n):
    problems = []
    if pages_n > MAX_PAGES:
        problems.append(f'{pages_n} pages (the limit is {MAX_PAGES})')
    if info['stats'].get('replaced'):
        problems.append(f"{info['stats']['replaced']} characters outside the PDF font")
    for s in info['texts']:
        bad = wd.check(s)
        if bad:
            problems.append(f'printed text breaks a writing rule ({", ".join(bad)}): {s[:80]}')
    return problems


class NotEnough(Exception):
    """The analysis has nothing to report for the team: no finding, no strength, no priority."""


def make(inputs, data=None, created=None, stage=None):
    """(pdf bytes, info): info has the findings placed, the pages, the checks' problems and the timings. Raises NotEnough
    rather than make a report with nothing in it."""
    say = stage or (lambda name: None)
    timings = {}
    started = time.perf_counter()
    say(STEPS[1])
    plan = pl.build(inputs)
    ctx = plan['ctx']
    if not any(plan['chosen'].values()) and not plan['well'] and not plan['work']:
        raise NotEnough('too little of the match was analysed for this team (no key moments, goals or match figures '
                        'were found)')
    for sec in plan['chosen'].values():
        for c in sec:
            c['text'] = wd.text_of(c, ctx)
    timings['plan'] = round(time.perf_counter()-started, 2)
    say(STEPS[2])
    t0 = time.perf_counter()
    pics = pictures(plan, inputs['video'], data, ctx.report.get('labels'))
    timings['pictures'] = round(time.perf_counter()-t0, 2)
    say(STEPS[3])
    t0 = time.perf_counter()
    pages, kept, dropped = assemble(plan, inputs, pics)
    labels = ctx.label
    meta = {'title': f"Match report: {labels[ctx.team]}", 'subject': f"{labels['A']} v {labels['B']}",
            'matchLine': f"{labels['A']} v {labels['B']}  ·  report for {labels[ctx.team]}",
            'footer': 'Made by PitchIQ from the match video and its analysis' + (f'  ·  {created}' if created else '')}
    pdf, info = lo.render(pages, meta)
    timings['layout'] = round(time.perf_counter()-t0, 2)
    problems = verify(info, len(info['pages']))
    every = {c['id']: c for s in plan['chosen'].values() for c in s}
    summary = {
        'version': VERSION, 'team': ctx.team, 'level': ctx.level, 'band': ctx.band, 'pages': len(info['pages']),
        'layout': info['pages'], 'dropped': dropped+info['dropped'], 'problems': problems, 'timings': timings, 'bytes': len(pdf),
        'findings': [{'id': i, 'section': every[i]['section'], 'tone': every[i]['tone'], 'topic': every[i]['topic'],
                      'score': every[i].get('score'), 'parts': every[i].get('parts'), 'recurring': every[i].get('recurring'),
                      'pattern': every[i].get('pattern'), 'seen': every[i].get('seen'), 'example': every[i].get('example'),
                      'goalExample': (every[i].get('goalExample') or {}).get('goal'),
                      'figure': {k: v for k, v in (every[i].get('figure') or {}).items()
                                 if k in ('kind', 'frame', 'time', 'tier', 'moment', 'goal', 'phase')},
                      'title': (every[i].get('text') or {}).get('title'), 'text': (every[i].get('text') or {}).get('text'),
                      'picture': {k: v for k, v in (pics.get(i) or {}).items() if k in ('size', 'crop', 'drawn', 'labels', 'focusNames')}}
                     for i in kept if i in every],
        'wentWell': [wd.bullet(c, ctx) for c in plan['well']], 'priorities': [wd.bullet(c, ctx) for c in plan['work']],
        'training': [{'topic': p['finding']['topic'], 'drill': p['drill']['id']} for p in plan['training']],
        'candidates': [{'id': c['id'], 'score': c.get('score'), 'tone': c['tone']} for c in plan['candidates']]}
    return pdf, summary


# ---------------------------------------------------------------- the cache (written by the app's route only)
def cache_dir(folder):
    return Path(folder)/'assembly'/'coaching'/'matchreport'


def cached(folder, team, key):
    p = cache_dir(folder)/f'report-{team}-{key}.pdf'
    return p if p.is_file() else None


def store(folder, team, key, pdf, info):
    """Write the PDF and its info atomically; older reports of the team are removed (one per team is kept)."""
    d = cache_dir(folder)
    d.mkdir(parents=True, exist_ok=True)
    stem = f'report-{team}-{key}'
    for name, body in ((stem+'.pdf', pdf), (stem+'.json', json.dumps(info, indent=1, default=str).encode('utf-8'))):
        tmp = d/f'.{name}.{os.getpid()}.tmp'
        tmp.write_bytes(body)
        os.replace(tmp, d/name)
    for old in d.glob(f'report-{team}-*'):
        if not old.name.startswith(stem+'.'):
            try:
                old.unlink()
            except OSError:
                pass
    return d/(stem+'.pdf')


def analysis_stamp(folder, team, profile, score):
    """A cheap stamp of what the report is made from: the code, the team, its coaching profile, the coach's score and
    every analysis file of the match (assembly/ and calibration/: a layer rebuilt, a coach correction saved; they are
    written as new content-keyed files), the report's own folder left out. Listing about 400 files takes milliseconds,
    so the page can ask often; a stored report with another stamp is stale and is made again (unchanged inputs only
    restamp it: build.cache_key decides)."""
    folder = Path(folder)
    own = cache_dir(folder).resolve()
    n, newest, size = 0, 0, 0
    for base in (folder/'assembly', folder/'calibration'):
        for dirpath, dirnames, filenames in os.walk(base):
            here = Path(dirpath).resolve()
            if here == own:
                dirnames[:] = []
                continue
            for name in filenames:
                try:
                    st = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
                n += 1
                newest = max(newest, st.st_mtime_ns)
                size += st.st_size
    h = hashlib.sha256(_canon([VERSION, code_sha(), team, profile, score, n, newest, size]).encode('utf-8'))
    return h.hexdigest()[:16]


def current(folder, team):
    """{key, stamp, info} of the team's stored report (its PDF on disk), or None."""
    p = cache_dir(folder)/f'stamp-{team}.json'
    try:
        mark = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(mark, dict) or not cached(folder, team, str(mark.get('key'))):
        return None
    try:
        info = json.loads((cache_dir(folder)/f"report-{team}-{mark['key']}.json").read_text(encoding='utf-8'))
    except (OSError, ValueError):
        info = {}
    return dict(mark, info=info)


def mark(folder, team, key, stamp, created=None):
    """Record which stored report answers the analysis as it is now (atomically)."""
    d = cache_dir(folder)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d/f'.stamp-{team}.{os.getpid()}.tmp'
    tmp.write_text(json.dumps({'key': key, 'stamp': stamp, 'created': created}), encoding='utf-8')
    os.replace(tmp, d/f'stamp-{team}.json')


def load_score(folder):
    """The final score as the coach confirmed it ({'A': n, 'B': n}), or None: the report prints no score without it."""
    try:
        s = json.loads((cache_dir(folder)/'score.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if isinstance(s, dict) and all(isinstance(s.get(t), int) and not isinstance(s.get(t), bool) and 0 <= s[t] <= 99
                                   for t in ('A', 'B')):
        return {'A': s['A'], 'B': s['B']}
    return None


def save_score(folder, score):
    """Store the coach's confirmed score, or forget it (None)."""
    d = cache_dir(folder)
    d.mkdir(parents=True, exist_ok=True)
    path = d/'score.json'
    if score is None:
        try:
            path.unlink()
        except OSError:
            pass
        return None
    if not (isinstance(score, dict) and all(isinstance(score.get(t), int) and not isinstance(score.get(t), bool)
                                            and 0 <= score[t] <= 99 for t in ('A', 'B'))):
        raise ValueError('score must be {"A": goals, "B": goals}, whole numbers from 0 to 99')
    tmp = d/f'.score.{os.getpid()}.tmp'
    tmp.write_text(json.dumps({'A': score['A'], 'B': score['B']}), encoding='utf-8')
    os.replace(tmp, path)
    return {'A': score['A'], 'B': score['B']}


def filename(labels, team, match_id):
    kit = (labels or {}).get(team) or f'Team {team}'
    safe = ''.join(ch if ch.isalnum() else '-' for ch in kit).strip('-').lower()
    while '--' in safe:
        safe = safe.replace('--', '-')
    return f'pitchiq-match-report-{safe}-{str(match_id)[:15]}.pdf'
