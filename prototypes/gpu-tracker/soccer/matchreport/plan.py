"""The match report's plan: which findings its three or four pages tell, in what order, with which evidence.

Nothing is detected again. The plan reads what PitchIQ worked out for the whole match:
- the team's key-moments report (soccer/moments/report.py): every moment with its evidence record (the key frame, its
  calibration tier and the annotation in source pixels), the repeated patterns counted over the whole match
  (value.patterns: moments of one kind that passed the coaching-value gate, 20 s or more apart, three or more of them),
  the goals with their breakdowns, and the training drills by level;
- the Match stats figures (figures.py): possession, shots and xG, corners, entries by channel, formations by phase and
  the back line's height, exactly as the Analytics board counts them.

Findings. Moments are grouped by TOPIC (pressing, the back line, runs, support, counter-attacks, ...). A topic gives a
STRENGTH finding from its positive moments and an IMPROVEMENT finding from the others. A finding is RECURRING only when
the report counted one of its kinds as a pattern (three or more separate examples over the match). Otherwise it is told
with the examples the report showed ('seen twice (21', 90+3')') or as one example, and never as a habit. The other side
of a topic is added in a clause only when it is a pattern too. Stats give findings of their own (the side the attacks
leaned to, where the chances came from, where the opponents shot from), and goals give the educational sequences: a
counter-attack goal becomes the example of the counter-attack pattern, another goal can be a finding of its own.

Ranking (score in 0..1, WEIGHTS; a single example x .92): tactical importance of the topic, educational use (a lesson exists), reliability of the
evidence (the example's observation and interpretation), frequency (the pattern's count, else the examples seen), impact
(the consequence the moment observed; a goal), relevance to the level (LEVEL_FIT), the quality of the screenshot
(calibration tier, players' size in the picture, a drawable annotation) and a specific lesson. Selection: SECTION_MAX
findings per section, supported findings first (single examples only fill what is left), one per topic (a second, opposite one only when both are patterns of four or more), no moment or
goal used twice, at least two strengths and two improvements when the match has them. PRIORITIES (the overview's 'Main
improvement priorities' and the training cards, the same list) are the best improvement findings whether or not a page
has room for their picture. Pages: four when attack and defence have two findings each and transitions or set pieces
have something to say; three otherwise. The layout keeps the page limit by dropping the lowest-ranked optional block.
"""
from collections import Counter

from . import figures as fg

WEIGHTS = {'importance': .20, 'education': .10, 'reliability': .15, 'frequency': .15, 'impact': .12, 'level': .12,
           'screenshot': .10, 'lesson': .06}
SECTION_MAX = {'attack': 3, 'defence': 3, 'transition': 2}
RECURRING_MIN = 3             # value.patterns' own minimum: three separate examples
SPLIT_MIN = 4                 # a topic shows both a strength and an improvement only when both happened this often
SEEN_GAP_S = 20.0             # examples closer than this are one situation (value.patterns' spacing)
MIN_TIER_FOR_FRAME = ('world', 'pinned')
STAT_TOPICS = ('attack_sides', 'chances', 'shots_against', 'goal')

# topic -> section, importance, fit by level band
TOPICS = {
    'pressing': ('defence', .90, {'development': .90, 'intermediate': 1.0, 'advanced': 1.0}),
    'ball_winning': ('defence', .62, {'development': .90, 'intermediate': .80, 'advanced': .70}),
    'back_line': ('defence', .90, {'development': .55, 'intermediate': .90, 'advanced': 1.0}),
    'wide_cover': ('defence', .75, {'development': .50, 'intermediate': .80, 'advanced': 1.0}),
    'shots_against': ('defence', .66, {'development': .80, 'intermediate': .85, 'advanced': .85}),
    'runs': ('attack', .85, {'development': .80, 'intermediate': 1.0, 'advanced': 1.0}),
    'support': ('attack', .80, {'development': 1.0, 'intermediate': .90, 'advanced': .80}),
    'attack_sides': ('attack', .55, {'development': .70, 'intermediate': .85, 'advanced': .90}),
    'chances': ('attack', .75, {'development': .80, 'intermediate': .90, 'advanced': .90}),
    'counter': ('transition', .85, {'development': .90, 'intermediate': 1.0, 'advanced': 1.0}),
    'after_winning': ('transition', .72, {'development': 1.0, 'intermediate': .90, 'advanced': .80}),
    'recovery': ('transition', .85, {'development': .90, 'intermediate': 1.0, 'advanced': 1.0}),
    'goal': ('transition', .80, {'development': .90, 'intermediate': .90, 'advanced': .90}),
}
KIND_TOPIC = {
    'press_won': 'pressing', 'press_forced_back': 'pressing', 'press_delayed': 'pressing', 'press_and_cover': 'pressing',
    'press_exposed': 'pressing', 'press_no_cover': 'pressing', 'press_overcommit': 'pressing', 'double_press_free': 'pressing',
    'interception': 'ball_winning', 'tackle_won': 'ball_winning',
    'free_between_lines': 'back_line', 'stepped_out_open': 'back_line', 'stepped_out_covered': 'back_line',
    'gap_attacker': 'back_line', 'dropped_off': 'back_line', 'stepped_up_together': 'back_line',
    'exposed_channel': 'wide_cover', 'rotated_to_cover': 'wide_cover', 'covered_advance': 'wide_cover',
    'run_found': 'runs', 'run_unrewarded': 'runs', 'run_not_found': 'runs', 'run_in_behind': 'runs',
    'created_separation': 'runs',
    'support_found': 'support', 'offered_support': 'support', 'support_unused': 'support', 'carrier_isolated': 'support',
    'quick_attack': 'counter', 'lost_again': 'after_winning',
    'slow_recovery': 'recovery', 'slow_reorganisation': 'recovery', 'recovery_sprint': 'recovery', 'recovery_run': 'recovery'}
TIER_QUALITY = {'world': 1.0, 'pinned': .72, 'image': .40}
OBS_QUALITY = {'high': 1.0, 'medium': .78, 'low': .45}
READ_QUALITY = {'clear': 1.0, 'plausible': .82, 'uncertain': .55}
RICH = {'arrow', 'channel', 'passLine', 'defLine', 'suggestedZone', 'moveArrow', 'ballPath', 'relation'}
GOAL_PHASE_PREF = {'buildup': 0, 'decisive': 1, 'development': 2, 'finish': 3}


def _num(v, default=None):
    return float(v) if fg.finite(v) else default


class Context:
    """What the planner and the writer share about the match and the team."""

    def __init__(self, inputs):
        self.inputs = inputs
        self.team = inputs['team']
        self.opp = 'B' if self.team == 'A' else 'A'
        self.report = inputs['report']
        prof = dict(inputs.get('profile') or {})
        prof.update({k: v for k, v in (self.report.get('profile') or {}).items() if v is not None})
        self.profile = prof
        self.level = int(prof.get('level') or 5)
        self.band = prof.get('band') or ('development' if self.level <= 3 else 'intermediate' if self.level <= 5 else 'advanced')
        teams = inputs.get('teams') or {}
        self.kits = {t: (teams.get(t) or {}).get('kit') for t in ('A', 'B')}
        self.name = {t: f'Team {t}' for t in ('A', 'B')}
        self.label = {t: (f'Team {t} ({self.kits[t]})' if self.kits[t] else f'Team {t}') for t in ('A', 'B')}
        self.moments = {mid: m for mid, m in (self.report.get('moments') or {}).items()
                        if isinstance(m, dict) and m.get('team') == self.team}
        self.patterns = {p['kind']: p for p in (self.report.get('patterns') or []) if isinstance(p, dict)}
        att = inputs.get('attacking')
        self.attacking = att if isinstance(att, dict) and att.get('state') == 'ready' else None
        self.tally = (fg.tally(self.attacking.get('analysis'), None, fg.read_checks(self.attacking.get('checks')))
                      if self.attacking else None)
        self.possession = fg.possession(inputs.get('possession'))
        self.territory = fg.territory(inputs.get('possession'))
        self.turnovers = fg.turnovers(inputs.get('possession'))
        self.shape = {t: fg.shape((inputs.get('shape') or {}).get(t)) for t in ('A', 'B')}
        self.halves = fg.halves_of(inputs.get('possession'), inputs.get('attacking'), inputs.get('intel'))
        self.goals = fg.goals_of(inputs.get('intel'))
        self.goal_breakdowns = self.report.get('goals') if isinstance(self.report.get('goals'), dict) else None

    def minute(self, t):
        return fg.minute_text(t, self.halves)


# ---------------------------------------------------------------- moments
def example_quality(m):
    """0..1: how well a moment's key frame can show its point (calibration tier, the players' size in the picture,
    how reliably it was observed and read, a drawable annotation)."""
    ev = m.get('evidence') or {}
    tier = TIER_QUALITY.get(ev.get('tier'), .3)
    px = (m.get('value') or {}).get('videoPx')
    size = min(1.0, max(.35, float(px)/60.0)) if fg.finite(px) else .6
    rel = m.get('reliability') or {}
    obs = OBS_QUALITY.get(rel.get('observation'), .5)
    read = READ_QUALITY.get(rel.get('interpretation'), .55)
    kinds = {e.get('type') for e in ((ev.get('videoOverlay') or {}).get('elements') or []) if isinstance(e, dict)}
    rich = 1.0 if kinds & RICH else .4
    feat = 1.0 if m.get('featured') else .8
    return round(.38*tier+.18*size+.16*obs+.10*read+.10*rich+.08*feat, 4)


def impact_of(m):
    c = m.get('consequence') or {}
    s = _num(c.get('strength'), .5)
    if c and not c.get('observed', True):
        s *= .6
    return max(0.0, min(1.0, s))


def frame_figure(ev, tone, **more):
    if ev.get('tier') in MIN_TIER_FOR_FRAME and isinstance(ev.get('frame'), int) and isinstance(ev.get('videoOverlay'), dict):
        return dict({'kind': 'frame', 'frame': int(ev['frame']), 'time': _num(ev.get('time')), 'tier': ev['tier'],
                     'overlay': ev['videoOverlay'], 'tone': tone, 'window': ev.get('window'),
                     'players': ev.get('players') or []}, **more)
    return None


def figure_of(m, tone):
    """The figure of a moment: its key frame with the annotation when the frame's calibration lets the players be
    marked on it, else the 2D diagram the page draws (a clean tactical diagram, never a guess drawn on the video)."""
    ev = m.get('evidence') or {}
    fig = frame_figure(ev, tone, moment=m['id'], kindOf=m.get('kind'))
    if fig:
        return fig
    if isinstance(ev.get('diagram'), dict):
        return {'kind': 'diagram', 'diagram': ev['diagram'], 'moment': m['id'], 'time': _num(ev.get('time')), 'tone': tone}
    return None


def seen_minutes(ms, ctx):
    """The match minutes of separate examples (SEEN_GAP_S apart), in time order."""
    out, last = [], None
    for m in sorted(ms, key=lambda m: float(m.get('time') or 0)):
        t = float(m.get('time') or 0)
        if last is None or t-last >= SEEN_GAP_S:
            out.append(ctx.minute(t))
            last = t
    return out


def topic_candidates(ctx):
    """One candidate per topic and tone from the team's moments and patterns."""
    groups = {}
    for m in ctx.moments.values():
        topic = KIND_TOPIC.get(m.get('kind'))
        if topic is None or m.get('category') not in ('positive', 'improvement'):
            continue
        tone = 'strength' if m['category'] == 'positive' else 'improve'
        groups.setdefault((topic, tone), []).append(m)
    out = []
    for (topic, tone), ms in groups.items():
        section, importance, fit = TOPICS[topic]
        kinds = Counter(m['kind'] for m in ms)
        pats = [ctx.patterns[k] for k in kinds if k in ctx.patterns and ctx.patterns[k].get('count', 0) >= RECURRING_MIN]
        pat = max(pats, key=lambda p: p['count']) if pats else None
        # the example: the pattern's own examples first (they are the ones the page shows), then the best moment
        ranked = sorted(ms, key=lambda m: (-(1 if pat and m['id'] in (pat.get('examples') or []) else 0),
                                           -example_quality(m), -float(m.get('score') or 0)))
        other = groups.get((topic, 'improve' if tone == 'strength' else 'strength')) or []
        other_pats = [ctx.patterns[k] for k in {m['kind'] for m in other}
                      if k in ctx.patterns and ctx.patterns[k].get('count', 0) >= RECURRING_MIN]
        counter = max(other_pats, key=lambda p: p['count']) if other_pats else None
        out.append({'id': f'f-{topic}-{tone}', 'topic': topic, 'section': section, 'tone': tone,
                    'kinds': [k for k, _ in kinds.most_common()], 'pattern': _pat(pat), 'counter': _pat(counter),
                    'recurring': pat is not None, 'examples': [m['id'] for m in ranked], 'seen': seen_minutes(ms, ctx),
                    'importance': importance, 'fit': fit.get(ctx.band, .85)})
    return out


def _pat(p):
    if not p:
        return None
    return {'kind': p['kind'], 'count': int(p['count']), 'halves': list(p.get('halves') or []), 'title': p.get('title'),
            'text': p.get('text'), 'id': p.get('id'), 'examples': list(p.get('examples') or [])}


# ---------------------------------------------------------------- stats
def _shot(s):
    return {'t': s['t'], 'depth': s.get('depth'), 'lateral': s.get('lateral'), 'outcome': s.get('outcome'),
            'xg': s.get('xg'), 'inBox': s.get('inBox')}


def stat_candidates(ctx):
    out = []
    t = ctx.tally
    if not t:
        return out
    mine, theirs = t[ctx.team], t[ctx.opp]
    pitch = ((ctx.attacking or {}).get('analysis') or {}).get('pitch')
    third = mine['third']
    total = third['total']
    if total >= 15:
        sides = {'left': third['left'], 'centre': third['centre'], 'right': third['right']}
        lead, other = sorted(('left', 'right'), key=lambda k: -sides[k])
        if sides[lead]/total >= .45 and sides[lead] >= 1.4*max(1, sides[other]):
            out.append({'id': 'f-attack-sides', 'topic': 'attack_sides', 'section': 'attack', 'tone': 'neutral',
                        'facts': {'lead': lead, 'other': other, 'sides': sides, 'total': total, 'kept': third['kept'],
                                  'box': mine['box']['total']},
                        'figure': {'kind': 'channels', 'team': ctx.team, 'third': third, 'box': mine['box']},
                        'recurring': True, 'examples': [], 'seen': []})
    shots = mine['shots']
    if shots >= 5:
        in_box = mine['inBox']/shots
        per = (mine['xg']/mine['xgShots']) if mine['xg'] is not None and mine['xgShots'] else None
        tone = 'improve' if (in_box < .4 or (per is not None and per < .07)) else \
            ('strength' if in_box >= .6 and (mine['accuracy'] or 0) >= .4 else 'neutral')
        goals_in_box = sum(1 for s in mine['shotList'] if s.get('outcome') == 'goal' and s.get('inBox'))
        out.append({'id': 'f-chances', 'topic': 'chances', 'section': 'attack', 'tone': tone,
                    'facts': {'shots': shots, 'onTarget': mine['onTarget'], 'goals': mine['goals'], 'inBox': mine['inBox'],
                              'goalsInBox': goals_in_box, 'xg': mine['xg'], 'xgPerShot': per, 'accuracy': mine['accuracy'],
                              'keyPasses': mine['keyPasses'], 'blocked': mine['blocked']},
                    'figure': {'kind': 'shots', 'team': ctx.team, 'shots': [_shot(s) for s in mine['shotList']], 'pitch': pitch},
                    'recurring': True, 'examples': [], 'seen': []})
    if theirs['shots'] >= 10 and theirs['shots'] >= 1.5*max(1, shots):
        out.append({'id': 'f-shots-against', 'topic': 'shots_against', 'section': 'defence', 'tone': 'improve',
                    'facts': {'shots': theirs['shots'], 'ours': shots, 'onTarget': theirs['onTarget'], 'inBox': theirs['inBox'],
                              'xg': theirs['xg']},
                    'figure': {'kind': 'shots', 'team': ctx.opp, 'against': True,
                               'shots': [_shot(s) for s in theirs['shotList']], 'pitch': pitch},
                    'recurring': True, 'examples': [], 'seen': []})
    for c in out:
        _, importance, fit = TOPICS[c['topic']]
        c['importance'], c['fit'] = importance, fit.get(ctx.band, .85)
    return out


def set_pieces(ctx):
    """The set-piece facts the report can stand behind: corners and their outcomes, shots from set pieces, goals from set
    pieces (as the match state and attacking play classed them). Nothing about deliveries or marking is claimed."""
    t = ctx.tally
    if not t:
        return None
    mine, theirs = t[ctx.team], t[ctx.opp]
    goals = (ctx.goal_breakdowns or {})
    scored = [g for g in goals.get('scored') or [] if isinstance(g, dict) and g.get('kind') not in (None, 'open_play', 'counter_attack')]
    conceded = [g for g in goals.get('conceded') or [] if isinstance(g, dict) and g.get('kind') not in (None, 'open_play', 'counter_attack')]
    if not (mine['corners'] or theirs['corners'] or mine['setPieces'] or scored or conceded):
        return None
    return {'corners': mine['corners'], 'cornerOutcomes': mine['cornerOutcomes'], 'against': theirs['corners'],
            'againstOutcomes': theirs['cornerOutcomes'], 'setPieceShots': mine['setPieces'],
            'scored': [{'t': g.get('t'), 'kind': g.get('kind'), 'minute': ctx.minute(g.get('t'))} for g in scored],
            'conceded': [{'t': g.get('t'), 'kind': g.get('kind'), 'minute': ctx.minute(g.get('t'))} for g in conceded]}


# ---------------------------------------------------------------- goals
GOAL_PHASE_PREF_ATTACK = {'decisive': 0, 'development': 1, 'buildup': 2, 'finish': 3}


def _own_focus(fig, team):
    """True when the frame rings one of the team's players (as its focus, or as the one supporting player build.own_focus
    makes the focus)."""
    from . import build as mb
    els = [e for e in (fig.get('overlay') or {}).get('elements') or [] if isinstance(e, dict)]
    mine = [e for e in els if str(e.get('id') or '').startswith(team+'-')]
    if any(e.get('type') == 'focus' for e in mine):
        return True
    if sum(1 for e in mine if e.get('type') == 'support') == 1:
        return True
    return mb.marked_defender(els, team) is not None


def goal_figure(g, tone, team=None, transition=True):
    """(phase, figure) of a goal: a phase key frame with one of the team's players ringed when there is one, the win of
    the ball first for a transition goal, the decisive moment first for a goal from a settled attack."""
    b = g.get('breakdown') if isinstance(g, dict) else None
    if not isinstance(b, dict):
        return None, None
    pref = GOAL_PHASE_PREF if transition else GOAL_PHASE_PREF_ATTACK
    figs = []
    for p in b.get('phases') or []:
        if isinstance(p, dict) and p.get('key') in pref:
            f = frame_figure(p.get('evidence') or {}, tone, source='goal', goal=g.get('id'), phase=p.get('key'))
            if f:
                figs.append((p, f))
    if not figs:
        return None, None
    return min(figs, key=lambda pf: (0 if team is None or _own_focus(pf[1], team) else 1, pref[pf[0]['key']],
                                     -TIER_QUALITY.get(pf[1]['tier'], 0)))


def goal_info(g, group):
    facts = g.get('facts') or {}
    secs = facts.get('seconds')
    quick = fg.finite(secs) and float(secs) <= 15.0
    return {'id': g.get('id'), 't': g.get('t'), 'group': group, 'kind': g.get('kind'), 'startKind': g.get('startKind'),
            'seconds': secs,
            'transition': g.get('kind') == 'counter_attack' or (g.get('startKind') in ('turnover', 'loss') and quick)}


def goal_candidates(ctx):
    """A goal told as a sequence: one the team scored (a transition or a build-up) or one it conceded with something to
    learn for the team; its figure is a well-calibrated phase key frame."""
    gs = ctx.goal_breakdowns
    if not gs:
        return []
    out = []
    for group, tone in (('scored', 'strength'), ('conceded', 'improve')):
        for g in gs.get(group) or []:
            if not isinstance(g, dict) or g.get('confidence') not in ('high', 'medium'):
                continue
            if g.get('kind') not in (None, 'open_play', 'counter_attack'):
                continue                 # a penalty or another set piece: the set-pieces box says how it came
            b = g.get('breakdown') or {}
            if not (b.get('positives') if tone == 'strength' else b.get('improvements')):
                continue
            info = goal_info(g, group)
            phase, fig = goal_figure(g, tone, ctx.team, info['transition'])
            if fig is None:
                continue
            section = 'transition' if info['transition'] else ('attack' if group == 'scored' else 'defence')
            out.append({'id': f"f-goal-{g.get('id')}", 'topic': 'goal', 'section': section, 'tone': tone,
                        'goal': info, 'breakdown': b, 'phase': phase.get('key'), 'figure': fig,
                        'importance': TOPICS['goal'][1]+(.08 if info['transition'] else 0.0),
                        'fit': TOPICS['goal'][2].get(ctx.band, .85), 'recurring': False, 'examples': [], 'seen': [],
                        'quality': TIER_QUALITY.get(fig['tier'], .3)})
    return out


def attach_goal_examples(cands, ctx):
    """The counter-attack finding's example becomes a counter-attack goal the team scored, when there is one with a
    picture: the clearest lesson quick attacks have. Every counter-attack goal is then part of that finding (its count:
    'two goals came from it'), not a finding of its own."""
    gs = (ctx.goal_breakdowns or {}).get('scored') or []
    counter = next((c for c in cands if c['topic'] == 'counter' and c['tone'] == 'strength'), None)
    if counter is None:
        return cands
    goals, best = [], None
    for g in gs:
        if not isinstance(g, dict) or g.get('confidence') not in ('high', 'medium') or g.get('kind') != 'counter_attack':
            continue
        goals.append(g)
        phase, fig = goal_figure(g, 'strength', ctx.team, True)
        if fig is not None and (best is None or (fig['tier'] == 'world' and best[2]['tier'] != 'world')):
            best = (g, phase, fig)
    if best is None:
        return cands
    g, phase, fig = best
    counter['goalExample'] = {'goal': goal_info(g, 'scored'), 'breakdown': g.get('breakdown') or {}, 'phase': phase.get('key'),
                              'figure': fig}
    counter['goalsLikeThis'] = [ctx.minute(x.get('t')) for x in sorted(goals, key=lambda x: float(x.get('t') or 0))]
    gone = {f"f-goal-{x.get('id')}" for x in goals}
    return [c for c in cands if c.get('id') not in gone]


# ---------------------------------------------------------------- ranking and selection
def frequency_of(c):
    pat = c.get('pattern')
    if pat:
        return min(1.0, pat['count']/8.0)
    if c['topic'] in ('attack_sides', 'chances', 'shots_against'):
        return .6
    if c.get('goalsLikeThis'):
        return min(.8, .35*len(c['goalsLikeThis'])+.1*len(c.get('seen') or []))
    if c['topic'] == 'goal':
        return .5
    return min(.5, .14*max(1, len(c.get('seen') or [])))


def score(c, ctx):
    """The candidate's score and its parts (WEIGHTS)."""
    ex = [ctx.moments[i] for i in c.get('examples') or [] if i in ctx.moments]
    best = ex[0] if ex else None
    if best is not None:
        rel = best.get('reliability') or {}
        reliability = OBS_QUALITY.get(rel.get('observation'), .5)*READ_QUALITY.get(rel.get('interpretation'), .55)
        shot = example_quality(best)
        impact = impact_of(best)
        lesson = 1.0 if best.get('pointer') else .4
    else:
        reliability = .8 if c['topic'] in STAT_TOPICS else .75
        shot = c.get('quality', .55 if c.get('figure') else .2)
        impact = .55
        lesson = .7
    if c.get('goalExample'):
        impact, shot = 1.0, max(shot, TIER_QUALITY.get(c['goalExample']['figure']['tier'], .5))
    if c['topic'] == 'goal':
        impact = 1.0
    parts = {'importance': c['importance'], 'education': 1.0 if lesson >= .9 else .6, 'reliability': reliability,
             'frequency': frequency_of(c), 'impact': impact, 'level': c['fit'], 'screenshot': shot, 'lesson': lesson}
    total = sum(WEIGHTS[k]*v for k, v in parts.items())
    if c['tone'] == 'neutral':
        total *= .92
    if support(c) == 0 and c['topic'] not in STAT_TOPICS:
        total *= .92                      # one example is weaker evidence of how the team plays
    return round(total, 4), {k: round(v, 3) for k, v in parts.items()}


def select(cands, ctx, must=()):
    """{section: [findings]} (see the module doc), each with its example and figure fixed; the findings in `must` (the
    first priorities) are shown on their section's page."""
    for c in cands:
        if 'score' not in c:
            c['score'], c['parts'] = score(c, ctx)
    chosen = {s: [] for s in SECTION_MAX}
    topics_used = Counter()
    used = set()
    # supported findings (a pattern, repeated examples, a goal, a whole-match figure) fill the sections first; a single
    # example only takes a place they leave
    for c in sorted(cands, key=lambda c: (0 if (support(c) >= 1 or c['topic'] in STAT_TOPICS) else 1, -c['score'])):
        sec = c['section']
        if sec not in chosen or len(chosen[sec]) >= SECTION_MAX[sec]:
            continue
        if topics_used[c['topic']] and c['topic'] != 'goal':
            pat = c.get('pattern')
            other = next((x for x in chosen[sec] if x['topic'] == c['topic']), None)
            other_pat = (other or {}).get('pattern')
            if not (pat and other_pat and pat['count'] >= SPLIT_MIN and other_pat['count'] >= SPLIT_MIN):
                continue
        if not fix_example(c, ctx, used):
            continue
        chosen[sec].append(c)
        topics_used[c['topic']] += 1
    balance(chosen, cands, ctx, used)
    show(must, chosen, ctx, used)
    for sec in chosen:
        chosen[sec].sort(key=lambda c: -c['score'])
    return chosen


def _free(c, used):
    if c.get('example'):
        used.discard(c['example'])
    if c.get('goalExample'):
        used.discard(('goal', c['goalExample']['goal']['id']))
    if c.get('goal'):
        used.discard(('goal', c['goal']['id']))


def show(must, chosen, ctx, used):
    """A first priority the pages do not show yet takes a place in its section (a second finding of the same topic is
    allowed for it): the section's lowest-ranked match fact or strength gives way, as long as two strengths stay."""
    def placed():
        return [c for s in chosen.values() for c in s]
    for c in must:
        if any(c is x for x in placed()):
            continue
        sec = chosen.get(c['section'])
        if sec is None:
            continue
        victim = None
        if len(sec) >= SECTION_MAX[c['section']]:
            strong = sum(1 for x in placed() if x['tone'] == 'strength')
            victims = [x for x in sec if not any(x is m for m in must)
                       and (x['tone'] == 'neutral' or (x['tone'] == 'strength' and strong > 2))]
            if not victims:
                continue
            victim = min(victims, key=lambda x: x['score'])
        if not fix_example(c, ctx, used):
            continue
        if victim is not None:
            sec.remove(victim)
            _free(victim, used)
        sec.append(c)


def fix_example(c, ctx, used):
    """Pick the candidate's example (a moment no other finding uses, or its goal) and its figure; False when it has none."""
    if c.get('goalExample'):
        key = ('goal', c['goalExample']['goal']['id'])
        if key in used:
            return False
        c['figure'] = dict(c['goalExample']['figure'])
        used.add(key)
        return True
    if c['topic'] in STAT_TOPICS:
        if c['topic'] == 'goal':
            if ('goal', c['goal']['id']) in used:
                return False
            used.add(('goal', c['goal']['id']))
        return True
    for mid in c.get('examples') or []:
        m = ctx.moments.get(mid)
        if m is None or mid in used:
            continue
        fig = figure_of(m, c['tone'])
        if fig is None:
            continue
        c['example'], c['figure'] = mid, fig
        used.add(mid)
        return True
    return False


def balance(chosen, cands, ctx, used):
    """At least two strengths and two improvements over the report when the match has them: the lowest-ranked finding of
    the over-represented tone gives its place to the best unused finding of the other tone in the same section."""
    def placed():
        return [c for s in chosen.values() for c in s]
    for want in ('improve', 'strength'):
        spare = [c for c in sorted(cands, key=lambda c: -c['score'])
                 if c['tone'] == want and not any(c is x for x in placed())]
        for c in spare:
            if sum(1 for x in placed() if x['tone'] == want) >= 2:
                break
            sec = chosen.get(c['section'])
            if sec is None or (any(x['topic'] == c['topic'] for x in sec) and c['topic'] != 'goal'):
                continue
            victim = None
            if len(sec) >= SECTION_MAX[c['section']]:
                victims = [x for x in sec if x['tone'] != want]
                if not victims:
                    continue
                victim = min(victims, key=lambda x: x['score'])
                if sum(1 for x in placed() if x['tone'] == victim['tone']) <= 2:
                    continue
            if not fix_example(c, ctx, used):
                continue
            if victim is not None:
                sec.remove(victim)
                _free(victim, used)
            sec.append(c)


def pages(chosen, setpieces):
    """The sections of each page after the overview: four pages when attack and defence have two findings each and the
    transitions or set pieces have something to say, else three."""
    a, d, t = (len(chosen[k]) for k in ('attack', 'defence', 'transition'))
    if a >= 2 and d >= 2 and (t >= 1 or setpieces):
        return [['overview'], ['attack'], ['defence'], ['transition', 'setpieces', 'training']]
    return [['overview'], ['attack', 'transition'], ['defence', 'setpieces', 'training']]


# ---------------------------------------------------------------- priorities and training
def _library():
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parent.parent/'coaching'/'drills.json'
    try:
        return json.loads(path.read_text(encoding='utf-8'))['drills']
    except (OSError, ValueError, KeyError):
        return []


def _exercises():
    """The match report's own exercises (exercises.json) for the topics the drill library has none for near a level."""
    import json
    from pathlib import Path
    try:
        return json.loads((Path(__file__).resolve().parent/'exercises.json').read_text(encoding='utf-8'))['drills']
    except (OSError, ValueError, KeyError):
        return []


def exercise_for(topic, profile, avoid=()):
    """The match report's exercise for a topic within one level of the team's (nearest level first), as drill_for gives
    a drill; None when there is none."""
    level, fmt = int(profile.get('level') or 5), profile.get('format') or '11v11'
    ranked = []
    for d in _exercises():
        if d.get('drill_id') in avoid or topic not in (d.get('topics') or []):
            continue
        levels = d.get('development_level') or []
        dist = min(abs(level-v) for v in levels) if levels else 9
        if dist <= 1:
            ranked.append(((dist, 0 if fmt in (d.get('recommended_format') or []) else 1), d))
    if not ranked:
        return None
    d = min(ranked, key=lambda kd: kd[0])[1]
    return {'id': d['drill_id'], 'name': d['name'], 'minutes': (d.get('duration') or {}).get('minutes'),
            'setup': (d.get('field_setup') or {}).get('notes'), 'coachingPoints': list(d.get('coaching_points') or [])[:3],
            'levels': d.get('development_level')}


def drill_for(kinds, profile, avoid=(), library=None):
    """The best drill for the skills of these moment kinds (report.SKILLS) that is not in avoid: level within one (the
    report's rule), then the most relevant skill first (the kinds' first skill as the drill's primary skill, then as a
    secondary one, then their second skill...), then the nearest level and the format; None when the library has none."""
    from soccer.moments import report as mr
    library = _library() if library is None else library
    skills = []
    for k in kinds:
        for s in mr.SKILLS.get(k, ()):
            if s not in skills:
                skills.append(s)
    level, fmt = int(profile.get('level') or 5), profile.get('format') or '11v11'
    ranked = []
    for d in library:
        if d.get('drill_id') in avoid:
            continue
        prim, sec = d.get('primary_skill'), d.get('secondary_skills') or []
        rank = next((k for k, s in enumerate(skills) if s == prim), None)
        rank2 = next((k for k, s in enumerate(skills) if s in sec), None)
        if rank is None and rank2 is None:
            continue
        levels = d.get('development_level') or []
        dist = min(abs(level-v) for v in levels) if levels else 9
        if dist > 1:
            continue
        best = min(x for x in (None if rank is None else 2*rank, None if rank2 is None else 2*rank2+1) if x is not None)
        ranked.append(((best, dist, 0 if fmt in (d.get('recommended_format') or []) else 1), d))
    if not ranked:
        return None
    d = min(ranked, key=lambda kd: kd[0])[1]
    return {'id': d['drill_id'], 'name': d['name'], 'minutes': (d.get('duration') or {}).get('minutes'),
            'setup': (d.get('field_setup') or {}).get('notes'), 'coachingPoints': list(d.get('coaching_points') or [])[:3],
            'levels': d.get('development_level')}


def support(c):
    """How well a finding is supported: 3 a counted pattern, 2 a whole-match figure or three separate examples, 1 two
    examples, 0 one."""
    if c.get('pattern'):
        return 3
    if (c['topic'] in STAT_TOPICS and c['topic'] != 'goal') or c.get('goalsLikeThis'):
        return 2
    n = len(c.get('seen') or [])
    return 2 if n >= 3 else (1 if n == 2 else 0)


def priorities(cands, ctx, limit=3):
    """The overview's improvement priorities, best supported first, then by score; one per topic. A single example is
    a priority only when nothing better supported is (it is then labelled as one example): one moment is an example
    for the pages, not a main priority, while a recurring weakness exists."""
    work = [c for c in cands if c['tone'] == 'improve' and c['topic'] != 'goal'
            and (c.get('examples') or c['topic'] in STAT_TOPICS)]
    work.sort(key=lambda c: (-support(c), -c.get('score', 0)))
    out, topics = [], set()
    for c in work:
        if c['topic'] in topics:
            continue
        if support(c) == 0 and out:
            break
        out.append(c)
        topics.add(c['topic'])
        if len(out) >= limit:
            break
    return out


def strengths(chosen, cands, limit=3):
    """The overview's 'what went well', best supported first: the strengths the pages show, then recurring ones they had
    no room for; a single good moment is listed only when nothing better supported is (as with the priorities)."""
    shown = [c for s in chosen.values() for c in s if c['tone'] == 'strength']
    more = [c for c in cands if c['tone'] == 'strength' and c.get('pattern') and not any(c is x for x in shown)]
    ranked = sorted(shown+more, key=lambda c: (-min(support(c), 2), -c.get('score', 0)))
    out, topics = [], set()
    for c in ranked:
        if c['topic'] in topics:
            continue
        if support(c) == 0 and c['topic'] not in STAT_TOPICS and out:
            break
        out.append(c)
        topics.add(c['topic'])
        if len(out) >= limit:
            break
    return out


def training(work, well, ctx, limit=3):
    """A card per priority (the report's own training objective when it has one for the kind), then a strength to build
    on when fewer than two priorities have a drill; no drill twice."""
    objectives, chosen_by_report = {}, {}
    for t in ctx.report.get('training') or []:
        kind = (t.get('id') or '')[3:]
        if kind and t.get('objective'):
            objectives[kind] = t['objective']
        if kind and isinstance(t.get('drill'), dict) and t['drill'].get('id') and t['drill'].get('name'):
            chosen_by_report[kind] = t['drill']
    library = _library()

    def kinds_of(c):
        lead = [c['pattern']['kind']] if c.get('pattern') else []
        return lead+[k for k in c.get('kinds') or [] if k not in lead]
    items = [c for c in work if c['topic'] not in STAT_TOPICS][:limit]
    items += [c for c in well if c['topic'] not in STAT_TOPICS and c['topic'] not in {x['topic'] for x in items}][:max(0, 2-len(items))]
    drills, used = {}, set()
    for k, c in enumerate(items):          # the drill the interactive report chose for the kind, first
        d = next((chosen_by_report[x] for x in kinds_of(c) if x in chosen_by_report
                  and chosen_by_report[x]['id'] not in used), None)
        if d is not None:
            drills[k] = dict(d)
            used.add(d['id'])
    level = int(ctx.profile.get('level') or 5)

    def dist(d):
        return min((abs(level-v) for v in d.get('levels') or []), default=9)
    for k, c in enumerate(items):        # then the library's drill for the skills, or the report's exercise for the topic
        if k not in drills:              # when it is as near the level (the library matches attacking play by one skill)
            lib, ex = drill_for(kinds_of(c), ctx.profile, used, library), exercise_for(c['topic'], ctx.profile, used)
            d = ex if ex is not None and (lib is None or dist(ex) <= dist(lib)) else lib
            if d is not None:
                drills[k] = d
                used.add(d['id'])
    out = []
    for k, c in enumerate(items):
        if k in drills:
            objective = next((objectives[x] for x in kinds_of(c) if x in objectives), None)
            out.append({'finding': c, 'drill': drills[k], 'objective': objective})
    return out[:limit]


# ---------------------------------------------------------------- the plan
def build(inputs):
    """The plan of the report: context, candidates, the selected findings by section, the pages, the overview's lists and
    the training priorities."""
    ctx = Context(inputs)
    cands = attach_goal_examples(topic_candidates(ctx)+stat_candidates(ctx)+goal_candidates(ctx), ctx)
    for c in cands:
        c['score'], c['parts'] = score(c, ctx)
    work = priorities(cands, ctx)
    chosen = select(cands, ctx, must=work[:2])
    ctx.shown = {(c['topic'], c['tone']) for s in chosen.values() for c in s}
    sp = set_pieces(ctx)
    well = strengths(chosen, cands)
    return {'ctx': ctx, 'candidates': cands, 'chosen': chosen, 'setpieces': sp, 'pages': pages(chosen, sp),
            'work': work, 'well': well, 'training': training(work, well, ctx)}
