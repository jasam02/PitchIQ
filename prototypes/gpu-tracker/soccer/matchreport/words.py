"""The match report's words: every sentence the PDF prints that is not a figure's label.

Where the words come from. A finding's sentences are the key-moments report's own (soccer/moments: coach_words.py and
language.py wrote them for the team's level), arranged the way a coach writes them up: the claim (the pattern's sentence
with how often it happened, or 'one moment worth a look' for a single example), the example the picture shows (the
moment's 'what', its clock moved to the caption), why it mattered, the other side of the topic when that was a pattern
too, and the lesson (the level's pointer). A goal is told from its breakdown (goal_story.py) in a few plain sentences.
Stats findings, the summary, the section openings and the training cards are written here from the figures, and only
from figures that were determined.

Players. The report's own team is named once ("Team A attacked quickly ...") and its players then without the team
("Player 7", "the central midfielder"); the opponents keep their team's name. When both teams have a "Player N" with the
same number in one paragraph, both keep their team's name, and a later bare "Player N" is given the team it last
referred to, so no sentence can be read as the wrong player. A number is PitchIQ's label for a tracked player (the data
note says so), shown only when the identity was confirmed (voice.py's rule, kept by the report's own wording).

Rules kept by check(): no tracking id ('A-10', 'B-?', 'A-P012'), no internal word (episode, detector, tier, sample), no
'None'/'NaN', no question mark in prose.
"""
import re

from . import figures as fg

TIMES = ('no times', 'once', 'twice', 'three times', 'four times', 'five times', 'six times', 'seven times', 'eight times',
         'nine times', 'ten times', 'eleven times', 'twelve times')
NUMBERS = ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve')
BANNED = (re.compile(r'\b[AB]-\d'), re.compile(r'\b[AB]-\?'), re.compile(r'\b[AB]-P\d'), re.compile(r'\bP\d{3}\b'),
          re.compile(r'\b(episode|detector|tier|sample|samples|NaN|None|null|undefined)\b'),
          re.compile(r'\(unconfirmed\)'), re.compile(r'\?'))
WORDS_MAX = 88                    # a finding's paragraph (the brief: about 40-80 words per screenshot)
ESTIMATE = re.compile(r"\s*[;,]?\s*by PitchIQ's estimate of who had the ball,?\s*", re.I)

ACTION_TITLES = {     # a priority, as an action
    ('pressing', 'improve'): 'Press together: one goes, the next covers', ('pressing', 'strength'): 'Keep pressing together',
    ('back_line', 'improve'): 'Keep the defensive lines connected', ('back_line', 'strength'): 'Keep the line moving together',
    ('wide_cover', 'improve'): 'Cover the space behind an advancing wide defender',
    ('wide_cover', 'strength'): 'Keep covering behind the full backs',
    ('runs', 'improve'): 'Find the runner earlier', ('runs', 'strength'): 'Keep making runs into space',
    ('support', 'improve'): 'Use the free team-mate', ('support', 'strength'): 'Keep offering help under pressure',
    ('after_winning', 'improve'): 'Keep the ball after winning it', ('after_winning', 'strength'): 'Keep the ball after winning it',
    ('recovery', 'improve'): 'React faster after losing the ball', ('recovery', 'strength'): 'Keep sprinting back after losing it',
    ('counter', 'strength'): 'Attack quickly after winning the ball', ('counter', 'improve'): 'Attack quickly after winning the ball',
    ('ball_winning', 'strength'): 'Keep reading the next pass', ('ball_winning', 'improve'): 'Read the next pass earlier',
    ('chances', 'improve'): 'Create better chances', ('shots_against', 'improve'): 'Protect the box'}
WELL_TITLES = {       # a strength in the overview's list (the pattern titles of the misses read oddly there)
    'run_unrewarded': 'Runs into space, even when the pass did not come',
    'press_forced_back': 'Pressure that stopped forward passes', 'press_won': 'Pressing that won the ball back',
    'quick_attack': 'Quick attacks after winning the ball', 'interception': 'Reading passes and cutting them out',
    'support_found': 'Moving to help a team-mate under pressure', 'offered_support': 'Moving to help a team-mate under pressure',
    'run_found': 'Runs found by a pass', 'press_delayed': 'Delaying attacks until help arrived',
    'recovery_sprint': 'Sprinting back after losing the ball', 'tackle_won': 'Winning the ball from the carrier'}
FOCUS_WORD = {        # the part the ringed player played (the moment's focus is its subject: checked on every kind used)
    'run_found': 'runner', 'run_unrewarded': 'runner', 'run_not_found': 'runner', 'run_in_behind': 'runner',
    'created_separation': 'runner', 'support_found': 'support', 'offered_support': 'support',
    'press_won': 'presser', 'press_forced_back': 'presser', 'press_delayed': 'presser', 'press_and_cover': 'presser',
    'press_exposed': 'presser', 'press_no_cover': 'presser', 'press_overcommit': 'presser', 'double_press_free': 'presser',
    'interception': 'interception', 'tackle_won': 'tackle', 'stepped_out_open': 'stepped out',
    'stepped_out_covered': 'stepped out', 'quick_attack': 'won the ball', 'recovery_sprint': 'recovery run',
    'recovery_run': 'recovery run', 'exposed_channel': 'pushed on'}
FOCUS_CAPTION = {     # the caption's name for a ring with a FOCUS_WORD label
    'runner': 'the runner', 'support': 'the supporting player', 'presser': 'the presser',
    'interception': 'the player who intercepted', 'tackle': 'the player who made the tackle',
    'stepped out': 'the player who stepped out', 'won the ball': 'the player who won the ball',
    'recovery run': 'the player recovering', 'pushed on': 'the player who pushed on', 'on the ball': 'the player on the ball',
    'shot': 'the player who shot', 'nearest defender': 'the nearest defender', 'loose ball': 'the player at the loose ball'}
SIDES_LESSON = {
    'development': 'Using both sides makes the pitch bigger: when one side gets crowded, look for the team-mate on the other side.',
    'intermediate': 'When the {lead} side gets crowded, a switch of play can find the space on the {other}.',
    'advanced': 'When the opponents shift across to the {lead}, a quicker switch could attack the space they leave on the '
                '{other}; worth checking whether leaning {lead} was the plan or a habit.'}


def times(n):
    return TIMES[n] if 0 <= n < len(TIMES) else f'{n} times'


def number(n):
    return NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)


def cap(s):
    return s[:1].upper()+s[1:] if s else s


def low(s):
    if not s or re.match(r"^(Team [AB]\b|Player \d)", s) or s[:2].isupper():
        return s
    return s[:1].lower()+s[1:]


def sentence(s):
    s = (s or '').strip()
    return s if not s or s[-1] in '.!' else s+'.'


def words(s):
    return len(re.findall(r"[A-Za-z0-9'%.+-]+", s or ''))


def minutes_list(ms):
    return ', '.join(ms[:-1])+' and '+ms[-1] if len(ms) > 1 else (ms[0] if ms else '')


# ---------------------------------------------------------------- cleaning the report's sentences
CLOCK = r'\d{1,3}:\d{2}'


def unclock(s):
    """A sentence without its video clocks (the caption carries the time)."""
    s = str(s or '').strip()
    s = re.sub(rf'^At {CLOCK},\s*', '', s)
    s = re.sub(rf'^Between {CLOCK} and {CLOCK},\s*', '', s)
    s = re.sub(rf'\s+between {CLOCK} and {CLOCK}', '', s)
    s = re.sub(rf'\s+(?:at|around|from around|from) {CLOCK}(?=[\s,.;:)]|$)', '', s)
    s = re.sub(rf'\s+by {CLOCK}\b', ' moments later', s)
    s = re.sub(rf'\s*\(?see the key moment\)?', '', s)
    s = ESTIMATE.sub(lambda m: '; ' if m.group(0).lstrip().startswith(';') else (', ' if m.group(0).lstrip().startswith(',')
                                                                                 else ' '), s)
    s = re.sub(r'\s+,', ',', s).replace(',,', ',').replace(' ,', ',')
    s = re.sub(r'\s{2,}', ' ', s).strip()
    return cap(s)


REF = re.compile(r"\b(?:(Team [AB])'s )?Player (\d+)\b")


def tidy_all(parts, ctx):
    """The report's sentences for the paragraph of ctx.team (see the module doc): clocks out, the own team's possessive
    dropped where it cannot confuse, clashing numbers kept with their teams."""
    own = ctx.name[ctx.team]
    opp = ctx.name[ctx.opp]
    parts = [unclock(p) if p else '' for p in parts]
    joined = ' '.join(parts)
    clash = set(re.findall(rf"{own}'s Player (\d+)", joined)) & set(re.findall(rf"{opp}'s Player (\d+)", joined))
    last = {}
    out = []
    for p in parts:
        if not p:
            out.append('')
            continue

        def sub(m):
            team, n = m.group(1), m.group(2)
            if team:
                last[n] = team
                return f'Player {n}' if team == own and n not in clash else m.group(0)
            if n in clash and n in last:
                return f"{last[n]}'s Player {n}"
            return m.group(0)
        s = REF.sub(sub, p)
        s = re.sub(rf"\b{re.escape(own)}'s (?=(?:left |right |central |centre|holding |striker|goalkeeper|winger|"
                   rf"midfielder|defender|full|wing|back))", 'the ', s)
        s = re.sub(rf"\ba {re.escape(own)} (?=player|forward|defender|midfielder|attacker)", 'a ', s)
        # 'the right centre-back, a defender and ...': the second player of a list is 'another' one
        s = re.sub(r"\b((?:centre-back|centre back|full back|right back|left back|wing back|defender)s?), a defender\b",
                   r'\1, another defender', s)
        s = re.sub(r"\b((?:midfielder|winger|forward|striker)s?), a (midfielder|forward)\b", r'\1, another \2', s)
        s = re.sub(r'(^|[.!]\s+)([a-z])', lambda m: m.group(1)+m.group(2).upper(), s)
        out.append(s)
    return out


def check(text):
    """The rules every printed sentence keeps (module doc): [] or the problems found."""
    return [p.pattern for p in BANNED if p.search(text or '')]


# ---------------------------------------------------------------- frequency
def freq_text(c, short=False):
    """How often a finding was seen, as the report can stand behind it: the pattern's count over the whole match, or the
    examples the report showed (at least that many), or one example."""
    pat = c.get('pattern')
    if pat:
        return f'{times(pat["count"])} in the match' if short else f'{cap(times(pat["count"]))} in the match.'
    goals = c.get('goalsLikeThis') or []
    if goals:
        n = number(len(goals))
        noun = 'goal' if len(goals) == 1 else 'goals'
        return f'{n} {noun} came from it' if short else f'{cap(n)} {noun} came from it ({minutes_list(goals)}).'
    seen = c.get('seen') or []
    if len(seen) >= 2:
        return (f'seen {times(len(seen))}' if short else f'Seen {times(len(seen))} ({minutes_list(seen)}).')
    if seen:
        return 'one example' if short else f'One example ({seen[0]}).'
    return ''


# ---------------------------------------------------------------- findings
def pattern_claim(kind, ctx, count, halves):
    """The pattern's own sentence (coach_words / language) and how often, in the level's words."""
    from soccer.moments import coach_words as cw, language as lg
    team = ctx.name[ctx.team]
    if kind in cw.KINDS:
        text = cw.PATTERN_TEXT.get(kind, '').format(team=team)
    else:
        text = re.sub(r'\s*This happened .*$', '', lg.pattern_text(kind, team, count, tuple(halves or (0, 0)), ctx.level)[1])
    text = sentence(text.strip())
    how = f'It happened {times(count)} in the match'
    if halves and len(halves) == 2 and halves[0] and halves[1]:
        how += f', {times(halves[0])} in the first half and {times(halves[1])} in the second'
    return f'{text} {how}.'


def pointer(kind, ctx, m=None):
    from soccer.moments import coach_words as cw, language as lg
    p = (cw.POINTERS.get(kind) or lg.POINTERS.get(kind) or {}).get(ctx.band)
    if not p and m is not None:
        p = m.get('pointer')
    return sentence(tidy_all([p], ctx)[0]) if p else ''


TOPIC_TITLES = {     # a finding whose examples are of more than one kind: a title true of all of them
    ('pressing', 'improve'): 'Presses that left an opponent free', ('pressing', 'strength'): 'Pressing that worked',
    ('back_line', 'improve'): 'Gaps around the back line', ('back_line', 'strength'): 'The back line moving together',
    ('wide_cover', 'improve'): 'Space behind the full backs', ('wide_cover', 'strength'): 'Cover behind the full backs',
    ('runs', 'improve'): 'Runs the ball did not find', ('runs', 'strength'): 'Runs into space',
    ('support', 'improve'): 'A player on the ball without help', ('support', 'strength'): 'Help for the player on the ball',
    ('after_winning', 'improve'): 'The ball lost again straight after winning it',
    ('recovery', 'improve'): 'Slow to get back after losing the ball', ('recovery', 'strength'): 'Sprinting back after losing the ball',
    ('ball_winning', 'strength'): 'Winning the ball back', ('counter', 'strength'): 'Quick attacks after winning the ball'}


def counter_clause(c, ctx):
    o = c.get('counter')
    if not o or (c['topic'], 'improve' if c['tone'] == 'strength' else 'strength') in getattr(ctx, 'shown', ()):
        return ''                        # the other side has its own finding in the report
    from soccer.moments import coach_words as cw, language as lg
    team = ctx.name[ctx.team]
    if o['kind'] in cw.KINDS:
        text = cw.PATTERN_TEXT.get(o['kind'], '').format(team=team)
    else:
        text = re.sub(r'\s*This happened .*$', '', lg.pattern_text(o['kind'], team, o['count'], (0, 0), ctx.level)[1])
    text = text.strip().rstrip('.')
    if not text:
        return ''
    lead = 'On the other hand' if c['tone'] == 'strength' else 'There was good work too'
    return f'{lead}: {low(text)} ({times(o["count"])}).'


def finding_text(c, ctx):
    """{title, tag, text, minute, video} of a topic finding (see the module doc)."""
    if c.get('goalExample'):
        return goal_example_text(c, ctx)
    m = ctx.moments[c['example']]
    pat = c.get('pattern')
    minute = ctx.minute(m.get('time'))
    if pat:
        title = pat.get('title') or m.get('title')
        claim = pattern_claim(pat['kind'], ctx, pat['count'], pat.get('halves'))
        lead = f'In the example ({minute}), '
    else:
        title = m.get('title') or 'One moment'
        if len(set(c.get('kinds') or [])) > 1:
            title = TOPIC_TITLES.get((c['topic'], c['tone'])) or title
        seen = c.get('seen') or []
        claim = (f'Seen {times(len(seen))} in the match ({minutes_list(seen)}).' if len(seen) >= 2 else '')
        lead = (f'In the example ({minute}), ' if claim else
                (f'A good example from the match ({minute}): ' if c['tone'] == 'strength'
                 else f'One moment worth reviewing ({minute}): '))
    sug = m.get('suggestion') or {}
    sug_text = sug.get('text') if c['tone'] == 'improve' and isinstance(sug, dict) else None
    what, why, lesson_p, sug_t = tidy_all([m.get('what'), m.get('why'), (cw_pointer(m.get('kind'), ctx) or m.get('pointer')),
                                           sug_text], ctx)
    what, why = (re.sub(r'\b[Yy]our (team-mates?)\b', r'the \1', x or '') for x in (what, why))
    example = lead+(low(what) if lead.endswith(', ') else what)
    other = counter_clause(c, ctx)
    lesson = sentence(lesson_p)
    if sug_t:
        lesson = sentence(sug_t)+(' '+lesson if lesson and words(lesson) < 16 else '')
    parts = [claim, sentence(example), sentence(why), other, lesson]
    # the word budget: the other side goes first, then the reason, never the example or the lesson
    for drop in (3, 2):
        if words(' '.join(p for p in parts if p)) <= WORDS_MAX:
            break
        parts[drop] = ''
    text = ' '.join(p for p in parts if p)
    return {'title': title, 'tag': 'Strength' if c['tone'] == 'strength' else 'To improve', 'text': text,
            'minute': minute, 'video': fg.video_clock(m.get('time') or 0), 'kind': m.get('kind')}


def cw_pointer(kind, ctx):
    from soccer.moments import coach_words as cw, language as lg
    return (cw.POINTERS.get(kind) or lg.POINTERS.get(kind) or {}).get(ctx.band)


def goal_sentences(g, b, ctx):
    """(won, build, decisive, finish) plain sentences of a goal's breakdown (goal_story.py phases)."""
    phases = {p.get('key'): p for p in b.get('phases') or [] if isinstance(p, dict)}

    def first(key, keep=1, skip_estimates=True):
        text = (phases.get(key) or {}).get('text') or ''
        ss = [s for s in re.split(r'(?<=[.!])\s+', text) if s]
        if skip_estimates:
            ss = [s for s in ss if not s.startswith("By PitchIQ's estimate")]
        return ' '.join(ss[:keep])
    raw = [first('buildup'), first('development', 2), first('decisive'), first('finish')]
    return tidy_all(raw, ctx)


def goal_example_text(c, ctx):
    """A pattern finding whose example is a goal (a counter-attack that scored): the pattern, then the goal as a short
    sequence, then the lesson."""
    ge = c['goalExample']
    g, b = ge['goal'], ge['breakdown']
    pat = c.get('pattern')
    minute = ctx.minute(g.get('t'))
    claim = pattern_claim(pat['kind'], ctx, pat['count'], pat.get('halves')) if pat else ''
    goals = c.get('goalsLikeThis') or []
    if not pat and goals:
        team = ctx.name[ctx.team]
        claim = (f'{team} scored {number(len(goals))} {"goal" if len(goals) == 1 else "goals"} by attacking quickly after '
                 f'winning the ball ({minutes_list(goals)}).')
    won, build, decisive, finish = goal_sentences(g, b, ctx)
    secs = g.get('seconds')
    lead = (f'The best example was the goal ({minute}): ' if pat or len(goals) < 2 else
            f'The goal at {minute}: ')
    body = [lead+low(won)]
    if build:
        body.append(build)
    if fg.finite(secs) and secs <= 25:
        body.append(f'The ball was in the net {round(secs)} seconds after it was won.')
    lesson = pointer(c['kinds'][0] if c.get('kinds') else 'quick_attack', ctx)
    parts = [claim]+[sentence(x) for x in body]+[lesson]
    while words(' '.join(p for p in parts if p)) > WORDS_MAX and len(parts) > 3:
        parts.pop(2)
    return {'title': pat.get('title') if pat else 'Quick attacks after winning the ball', 'tag': 'Strength',
            'text': ' '.join(p for p in parts if p), 'minute': minute, 'video': fg.video_clock(g.get('t') or 0),
            'kind': 'quick_attack'}


def sides_text(c, ctx):
    f = c['facts']
    team = ctx.name[ctx.team]
    lead, other = f['lead'], f['other']
    claim = (f"{team}'s attacks leaned to the {lead}: {f['sides'][lead]} of their {f['total']} entries into the final third "
             f"came down the {lead}, {f['sides'][other]} down the {other} and {f['sides']['centre']} through the middle.")
    kept = f"They kept the ball after {f['kept']} of those entries." if f.get('kept') else ''
    lesson = SIDES_LESSON[ctx.band].format(lead=lead, other=other)
    return {'title': f'Attacks leaned to the {lead}', 'tag': 'Match facts', 'text': ' '.join(p for p in (claim, kept, lesson) if p)}


def chances_text(c, ctx):
    f = c['facts']
    team = ctx.name[ctx.team]
    shots, box = f['shots'], f['inBox']
    claim = f"{team} had {shots} shots, {f['onTarget']} on target"
    if f['goals'] and f['goals'] == f['onTarget']:
        claim += f", all of them goals" if f['goals'] > 1 else ', and it was a goal'
    elif f['goals']:
        claim += f" and {f['goals']} {'goal' if f['goals'] == 1 else 'goals'}"
    claim += f"; {box} of the {shots} came from inside the box."
    xg = f"PitchIQ's estimated xG for those shots adds up to {f['xg']:.2f}." if f.get('xg') is not None and ctx.band != 'development' else ''
    goals_in_box = f.get('goalsInBox')
    if f['goals'] and goals_in_box == f['goals']:
        where = ('Both goals' if f['goals'] == 2 else 'The goal' if f['goals'] == 1 else 'All the goals')+' came from inside the box.'
    else:
        where = ''
    if c['tone'] == 'improve':
        lesson = ('Most shots came from distance, where few go in: one more pass or carry into the box would give better '
                  'chances.' if box/shots < .4 else 'Many of the chances were hard ones; one more pass to a team-mate in a better '
                  'position would make them easier.')
    elif c['tone'] == 'strength':
        lesson = 'Most chances came from good places close to goal: keep getting players into the box.'
    else:
        lesson = 'Getting into the box more often is the way to turn the long-range efforts into clearer chances.'
    return {'title': 'Where the chances came from',
            'tag': {'improve': 'To improve', 'strength': 'Strength'}.get(c['tone'], 'Match facts'),
            'text': ' '.join(p for p in (claim, xg, where, lesson) if p)}


def shots_against_text(c, ctx):
    f = c['facts']
    team, opp = ctx.name[ctx.team], ctx.name[ctx.opp]
    claim = (f"{opp} had {f['shots']} shots to {team}'s {f['ours']}, {f['onTarget']} of them on target, and {f['inBox']} "
             f"from inside the box.")
    where = (f"Most came from inside the box, where shots are hardest to stop." if f['inBox'] >= f['shots']/2 else
             f"Most came from outside the box, which is where a defending team wants them.")
    lesson = {'development': 'Get between the ball and the goal early, and close down the shooter.',
              'intermediate': 'Stay compact in front of the box and close down the shooter quickly, so shots come from further out.',
              'advanced': 'Protect the zone in front of the box: deny the pass into it, and pressure the shooter before the '
                          'ball is set.'}[ctx.band]
    return {'title': 'Where the opponents shot from', 'tag': 'To improve', 'text': ' '.join((claim, where, lesson))}


COMMON = {'team', 'ball', 'with', 'from', 'that', 'their', 'into', 'they', 'then', 'when', 'were', 'have', 'there', 'this'}


def _words(text):
    return {x for x in re.findall(r"[a-z']+", (text or '').lower()) if len(x) > 3 and x not in COMMON}


def _says(point, sentence_text):
    """True when a point of the breakdown tells what a phase sentence tells (the breakdown tells a run in its phase and
    again, more precisely, as a point)."""
    w, o = _words(point), _words(sentence_text)
    return bool(w and o) and len(w & o)/min(len(w), len(o)) >= .5


def goal_points(points):
    """The breakdown's points, strongest first by goal_review's own weights (role x influence)."""
    from soccer.moments import goal_review as gr
    def weight(p):
        role = (gr.STORY.get(p.get('type')) or (None, 'contributing'))[1]
        return gr.ROLE_W.get(role, .7)*float(p.get('influence') or .5)
    return sorted((p for p in points or [] if isinstance(p, dict) and p.get('text')), key=lambda p: -weight(p))


def goal_lesson(points, ctx):
    """The breakdown's own coaching pointer (goal_story.POINTERS, the level's words) of its strongest point."""
    from soccer.moments import goal_story as gs
    for p in goal_points(points):
        text = (gs.POINTERS.get(p.get('type')) or (None, {}))[1].get(ctx.band)
        if text:
            return text
    return ''


def goal_text(c, ctx):
    """A goal told as a sequence: the breakdown's phase sentences, its two strongest points (each replacing the phase
    sentence it tells more precisely, else added), and the lesson of the strongest; a goal conceded is about the team's
    organisation, never one defender's fault."""
    g, b = c['goal'], c['breakdown']
    minute = ctx.minute(g.get('t'))
    won, build, decisive, finish = goal_sentences(g, b, ctx)
    scored = g['group'] == 'scored'
    pts = goal_points(b.get('positives') if scored else b.get('improvements'))
    texts = tidy_all([x['text'] for x in pts[:2]], ctx)
    story = [x for x in re.split(r'(?<=[.!])\s+', ' '.join(sentence(x) for x in (won, build if scored else decisive) if x)) if x]
    for p, text in zip(pts[:2], texts):
        if not text:
            continue
        k = next((i for i, x in enumerate(story) if _says(text, x)), None)
        if k is None and p.get('type') in ('won_loose_ball', 'loose_ball_lost'):
            k = next((i for i, x in enumerate(story) if 'not clear' in x), None)   # the point says how it was won
        if k is not None:
            story[k] = sentence(text)
        elif p is pts[0]:
            story.append(sentence(text))
    pointer_text = goal_lesson(pts, ctx)
    if scored:
        title, tag = 'How the goal was made', 'Goal scored'
        lesson = (pointer_text if ':' in pointer_text else 'The lesson: '+low(pointer_text)) if pointer_text else ''
    else:
        title, tag = 'How the goal was conceded', 'Goal conceded'
        whole = 'A lesson for the whole team, not one defender'
        if not pointer_text:
            lesson = whole+': get pressure on the ball early and keep the distances short.'
        elif ':' in pointer_text:            # a pointer with its own colon ('Second balls: ...') stands as its own sentence
            lesson = whole+'. '+cap(pointer_text)
        else:
            lesson = whole+': '+low(pointer_text)
    body = story+[sentence(lesson)]
    while words(' '.join(p for p in body if p)) > WORDS_MAX and len([p for p in body if p]) > 2:
        k = max(i for i, p in enumerate(body[:-1]) if p)
        body[k] = ''
    return {'title': title, 'tag': tag, 'text': ' '.join(p for p in body if p), 'minute': minute,
            'video': fg.video_clock(g.get('t') or 0)}


def text_of(c, ctx):
    if c['topic'] == 'attack_sides':
        return sides_text(c, ctx)
    if c['topic'] == 'chances':
        return chances_text(c, ctx)
    if c['topic'] == 'shots_against':
        return shots_against_text(c, ctx)
    if c['topic'] == 'goal':
        return goal_text(c, ctx)
    return finding_text(c, ctx)


# ---------------------------------------------------------------- overview, sections, training
SHORT = {('pressing', 'strength'): 'pressing together to win the ball back',
         ('pressing', 'improve'): 'pressing together, one player going and the next covering',
         ('back_line', 'improve'): 'keeping the defensive lines connected', ('back_line', 'strength'): 'the back line moving together',
         ('wide_cover', 'improve'): 'covering the space behind an advancing wide defender', ('wide_cover', 'strength'): 'covering behind the full backs',
         ('runs', 'strength'): 'runs into space', ('runs', 'improve'): 'finding the runners',
         ('support', 'strength'): 'support for the player on the ball', ('support', 'improve'): 'using the free team-mate',
         ('counter', 'strength'): 'attacking quickly after winning the ball', ('counter', 'improve'): 'attacking quickly after winning the ball',
         ('after_winning', 'improve'): 'keeping the ball after winning it', ('after_winning', 'strength'): 'keeping the ball after winning it',
         ('recovery', 'improve'): 'the reaction after losing the ball', ('recovery', 'strength'): 'sprinting back after losing the ball',
         ('ball_winning', 'strength'): 'reading passes and cutting them out', ('ball_winning', 'improve'): 'reading the next pass',
         ('chances', 'improve'): 'the quality of the chances', ('chances', 'strength'): 'getting into good shooting positions',
         ('shots_against', 'improve'): 'the shots allowed', ('goal', 'strength'): 'the goal-scoring move',
         ('goal', 'improve'): 'the goal conceded'}


SHORT_KIND = {       # a recurring strength by the kind that was counted
    'press_forced_back': 'pressure that stopped the opponents playing forward', 'press_won': 'pressing that won the ball back',
    'press_delayed': 'delaying attacks until help arrived', 'quick_attack': 'attacking quickly after winning the ball',
    'run_unrewarded': 'runs into space', 'run_found': 'runs that a pass found', 'interception': 'reading passes and cutting them out',
    'tackle_won': 'winning the ball from the carrier', 'support_found': 'support for the player on the ball',
    'offered_support': 'support for the player on the ball', 'recovery_sprint': 'sprinting back after losing the ball'}


def short(c):
    if c['tone'] == 'strength':
        kind = (c.get('pattern') or {}).get('kind') or (c.get('kinds') or [None])[0]
        if kind in SHORT_KIND and (c.get('pattern') or len(set(c.get('kinds') or [])) == 1):
            return SHORT_KIND[kind]
    return SHORT.get((c['topic'], c['tone']), low((c.get('text') or {}).get('title', 'this')))


def summary(ctx, well, work):
    """The match summary paragraph: how the team played (ball, chances, shape), its best and its weakest side, from the
    figures and the findings only. A priority is called the main thing to work on only when it recurred."""
    team, opp = ctx.name[ctx.team], ctx.name[ctx.opp]
    out = []
    p = ctx.possession
    if p:
        mine, theirs = p[ctx.team], p[ctx.opp]
        if mine >= theirs+12:
            out.append(f'{team} had most of the ball ({mine}% to {theirs}%, {_article(p["levelText"])}).')
        elif theirs >= mine+12:
            out.append(f'{team} had less of the ball ({mine}% to {theirs}%, {_article(p["levelText"])}), so much of their work '
                       f'was done without it.')
        else:
            out.append(f'Possession was close to even ({mine}% to {theirs}%, {_article(p["levelText"])}).')
    t = ctx.tally
    if t:
        a, b = t[ctx.team], t[ctx.opp]
        s = f'{team} had {a["shots"]} shots ({a["onTarget"]} on target) to {opp}\'s {b["shots"]}'
        if a['xg'] is not None and b['xg'] is not None and ctx.band != 'development':
            s += f', with an estimated xG of {a["xg"]:.2f} against {b["xg"]:.2f}'
        out.append(s+'.')
    ph = (ctx.shape.get(ctx.team) or {}).get('phases') or {}
    d = ph.get('defence')
    line = (ctx.shape.get(ctx.team) or {}).get('line')
    if d and d.get('confidence') in ('clear', 'likely') and ctx.band != 'development':
        s = f'Without the ball {"they" if out else team} set up in a {d["formation"]}'
        if line and not line['low']:
            s += f', the back line on average {line["median"]:.0f} m from their own goal'
        out.append(s+'.')
    if well:
        from . import plan as pl
        also = [c for c in well[1:2] if pl.support(c) >= 1]
        out.append(f'The clearest strength was {low(short(well[0]))}' +
                   (f'; {low(short(also[0]))} also stood out.' if also else '.'))
    if not work:
        out.append('No weakness came up clearly enough in what was seen to name a main thing to work on.')
    else:
        top = work[0]
        if top.get('pattern') or len(top.get('seen') or []) >= 3:
            out.append(f'The main thing to work on is {low(short(top))}.')
        else:
            out.append(f'No weakness came up often enough to call it a habit; the moments most worth reviewing are about '
                       f'{low(short(top))}' + (f' and {low(short(work[1]))}.' if len(work) > 1 else '.'))
    return ' '.join(out)


def missing_note(ctx):
    """What page 1 leaves out because the analysis could not work it out (a figure that is not known is never shown as
    0), and a formation too unclear to draw; '' when nothing is missing."""
    gone = []
    if not ctx.possession:
        gone.append('possession')
    if not ctx.tally:
        gone.append('the shot, xG and corner counts')
    sh = ctx.shape.get(ctx.team) or {}
    phases = sh.get('phases') or {}
    out = []
    if not phases:
        gone.append("the team's shape")
    if gone:
        out.append(f"Not shown, because the analysis could not work {'it' if len(gone) == 1 else 'them'} out for this "
                   f"match: {join_list(gone)}.")
    elif not any((ph or {}).get('drawable') for ph in phases.values()):
        out.append("The team's formation was too unclear in the tracking to draw.")
    return ' '.join(out)


def join_list(items):
    items = [str(x) for x in items if x]
    return items[0] if len(items) == 1 else ', '.join(items[:-1])+' and '+items[-1] if items else ''


def _article(level_text):
    return ('an ' if level_text[:1] in 'aeiou' else 'a ')+level_text


def bullet(c, ctx):
    """(title, line) of a 'what went well' or 'priority' item."""
    t = c.get('text') or {}
    if c['tone'] == 'improve':
        title = ACTION_TITLES.get((c['topic'], c['tone'])) or t.get('title') or ''
    else:
        from . import plan as pl
        kind = (c.get('pattern') or {}).get('kind') or (c.get('kinds') or [None])[0]
        if pl.support(c) >= 1 or not t.get('title'):
            title = WELL_TITLES.get(kind) or t.get('title') or ACTION_TITLES.get((c['topic'], c['tone'])) or ''
        else:
            title = t['title']
    if c['topic'] == 'chances':
        f = c['facts']
        line = f"{f['inBox']} of {f['shots']} shots from inside the box."
    elif c['topic'] == 'shots_against':
        f = c['facts']
        line = f"{f['shots']} shots allowed, {f['inBox']} from inside the box."
    elif c['topic'] == 'goal':
        line = f"{t.get('tag', 'Goal')} ({t.get('minute', '')})."
    else:
        line = freq_text(c)
        if c.get('goalExample') and not c.get('goalsLikeThis'):
            line = line.rstrip('.')+', including a goal.'
    return cap(title), line


def section_intro(section, ctx):
    team = ctx.name[ctx.team]
    t = ctx.tally[ctx.team] if ctx.tally else None
    ph = (ctx.shape.get(ctx.team) or {}).get('phases') or {}
    if section == 'attack':
        bits = []
        if ctx.possession:
            bits.append(f'{team} had the ball {ctx.possession[ctx.team]}% of the time')
        if t and t['third']['total']:
            box = t['box']['total']
            bits.append(f'got into the final third {t["third"]["total"]} times' +
                        (f' and into the box {box} times' if 0 < box <= t['third']['total'] else ''))
        s = (cap(' and '.join(bits))+'.') if bits else ''
        a = ph.get('attack')
        if a and a.get('confidence') in ('clear', 'likely') and ctx.band != 'development':
            s += f' With the ball the shape was closest to a {a["formation"]}.'
        return s.strip()
    if section == 'defence':
        out = []
        d = ph.get('defence')
        line = (ctx.shape.get(ctx.team) or {}).get('line')
        if d and d.get('confidence') in ('clear', 'likely') and ctx.band != 'development':
            s = f'Without the ball {team} defended in a {d["formation"]}'
            if line and not line['low']:
                s += f', the back line on average {line["median"]:.0f} m from their own goal'
            out.append(s+'.')
        if ctx.turnovers:
            w = ctx.turnovers[ctx.team]
            out.append(f'{"They" if out else team} won the ball {w["total"]} times, {w["attacking"]} of them in the attacking '
                       f'third.')
        return ' '.join(out)
    if section == 'transition':
        q = ctx.patterns.get('quick_attack')
        r = ctx.patterns.get('slow_recovery')
        bits = []
        if q:
            bits.append(f'{team} attacked quickly after winning the ball {times(q["count"])}')
        if r:
            bits.append(f'were slow to react after losing it {times(r["count"])}')
        return (cap(', and '.join(bits))+'.') if bits else 'The moments the ball changed hands.'
    return ''


def setpieces_text(sp, ctx):
    if not sp:
        return ''
    team, opp = ctx.name[ctx.team], ctx.name[ctx.opp]
    out = []
    if sp['corners'] or sp['against']:
        s = f'{team} had {sp["corners"]} {"corner" if sp["corners"] == 1 else "corners"}'
        oc = {k: v for k, v in (sp.get('cornerOutcomes') or {}).items() if k}
        named = {'shot': ('led to a shot', 'led to a shot'), 'goal': ('led to a goal', 'led to a goal'),
                 'cleared': ('was cleared', 'were cleared'), 'kept': ('kept the ball', 'kept the ball'),
                 'lost': ('lost the ball', 'lost the ball'), 'out': ('went out of play', 'went out of play')}
        parts = [f'{v} {named[k][0 if v == 1 else 1]}' for k, v in sorted(oc.items(), key=lambda kv: -kv[1]) if k in named]
        if parts and sp['corners']:
            s += f' ({", ".join(parts)})'
        s += f'; {opp} had {sp["against"]}.'
        out.append(s)
    if sp['setPieceShots'] == 1:
        out.append(f'One of {team}\'s shots came from a set piece.')
    elif sp['setPieceShots']:
        out.append(f'{cap(number(sp["setPieceShots"]))} of {team}\'s shots came from set pieces.')
    for g in sp.get('scored') or []:
        out.append(f'The goal in {g["minute"]} came from a {str(g.get("kind") or "set piece").replace("_", " ")}.')
    for g in sp.get('conceded') or []:
        out.append(f'The goal conceded in {g["minute"]} came from a {str(g.get("kind") or "set piece").replace("_", " ")}.')
    out.append('Deliveries and marking were not analysed: only what the counts show is reported here.')
    return ' '.join(out)


WHY_IT_MATTERS = {    # why a priority matters: general coaching sense, not a claim about the match
    'pressing': 'When a press is not coordinated, one pass finds the free opponent.',
    'back_line': 'Gaps between or inside the defensive lines are where attackers can turn and face goal.',
    'wide_cover': 'The space behind an advanced full back is the quickest way past the defence.',
    'runs': 'A run the ball never reaches gives the defence time to recover.',
    'support': 'A player with no option close by has to beat someone or lose the ball.',
    'after_winning': 'Losing the ball straight after winning it wastes the work that won it.',
    'recovery': 'The first seconds after losing the ball decide whether the opponents can counter.',
    'counter': 'The moment the ball is won is when the opponents are least organised.',
    'ball_winning': 'Reading the pass early wins the ball without a tackle.',
    'chances': 'Shots from distance rarely score; chances inside the box decide matches.',
    'shots_against': 'Every shot allowed is a chance for the opponents to score.'}


def first_sentence(s, words_max=24):
    s = str(s or '').strip()
    m = re.match(r'(.+?[.!])(\s|$)', s)
    s = m.group(1) if m else s
    return s if 4 <= len(s.split()) <= words_max else ''


def training_card(p, ctx):
    """{title, why, focus, exercise, setup, points} of a training priority (one of the overview's priorities)."""
    c = p['finding']
    title = ACTION_TITLES.get((c['topic'], c['tone'])) or (c.get('text') or {}).get('title') or 'Training priority'
    why = freq_text(c)
    if c['tone'] == 'strength':
        why = why.rstrip('.')+': build on it.' if why else 'It went well: build on it.'
    elif WHY_IT_MATTERS.get(c['topic']):
        why = (why+' ' if why else '')+WHY_IT_MATTERS[c['topic']]
    focus = p.get('objective') or ''
    if not focus:
        kind = (c.get('pattern') or {}).get('kind') or (c.get('kinds') or [None])[0]
        focus = pointer(kind, ctx) if kind else ''
    d = p.get('drill') or {}
    ex = d.get('name') or ''
    if d.get('minutes'):
        ex += f' ({d["minutes"]} min)'
    points = [sentence(x) for x in (d.get('coachingPoints') or [])[:2]]
    return {'title': title, 'why': why, 'focus': sentence(focus), 'exercise': ex, 'setup': first_sentence(d.get('setup')),
            'points': points}


def data_note(ctx):
    """The short note on the data: what the reader should know about how sure the report is."""
    out = ['Rings mark the players involved; solid lines and arrows show what happened, dashed ones a pass or a position '
           'that was on; green marks good play, amber what to improve.']
    p = ctx.possession
    if p:
        out.append(f"Possession is {_article(p['levelText'])} from the tracking.")
    out.append('Counts are what the camera and the tracking saw, so treat them as minimums. Player numbers are PitchIQ\'s '
               'labels for the tracked players, not shirt numbers.')
    cov = (ctx.report.get('coverage') or {}).get('shares') or {}
    if fg.finite(cov.get('viewMedian')) and cov['viewMedian'] < .5:
        out.append('The camera showed less than half of the pitch most of the time, so team shape is judged from part of the team.')
    if not ctx.tally:
        out.append('Shots, corners and entries were not available for this match, so they are left out.')
    if not ctx.possession:
        out.append('Possession could not be estimated reliably, so it is left out.')
    return ' '.join(out)
