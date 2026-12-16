"""PitchIQ's coaching voice: one place for how the coaching report names players, puts measurements into words, words a
claim by how sure the evidence is, and checks itself for robotic or generic writing. Every report generator (key
moments, goal breakdowns and reviews, the full match analysis, the summary) writes through it, so the report reads like
one coach reviewing the video, not like a list of tracking measurements.

PLAYERS (Players, Ref, Mentions). A player is named, in this order of preference:
    the goalkeeper                        "Team A's goalkeeper"
    a role the positions support well     "Team A's left back"          (roles.py confidence 'high' at that time)
    a confirmed player                    "Team A's Player 9"           (a roster label without '?'; the number is the
                                                                         label PitchIQ gives, never called a shirt number)
    a line the positions suggest          "a Team A defender"           (roles.py confidence 'medium')
    anyone else                           "a Team A player"             (an unconfirmed or unresolved identity: the
                                                                         label's number is never shown as if certain)
and, once introduced in a paragraph, more briefly: "the left back", "Player 9", or the part they played in the action
("the runner", "the passer", "the defender") when the generator says it (func). Pronouns are 'they' / 'them' unless a
player's pronouns are known (they never are from tracking). The labels (A-09?, B-P067) and how sure the identity is stay
in the technical details (Ref.tech) and in the page's player chips (Ref.chip: "Team A - Player 9 (unconfirmed)").

MEASUREMENTS (near, gap, run, pace, shot_range, often, count). The narrative says what a distance or a share MEANS for
the play ("close enough to challenge", "a long run", "most of the time"); the numbers stay in the report's statistics,
evidence and technical details, where a coach who wants them finds them. Clock times (mm:ss) are kept: they let the
coach find the moment on the video.

HOW SURE (sure, soft). A claim is worded by its evidence: observed or high -> stated plainly; inferred or medium ->
stated with care ("appears to", "most likely"); ambiguous or low -> a possibility ("may have"). Natural writing never
turns a tentative reading into a definite accusation.

CHECKS (audit). Every narrative sentence of a report is checked for raw tracking labels, measurements and wording that
could describe almost any match (no player, place, time or football action in it): the report carries the flags in its
technical details and the tests keep them at zero where the writing is meant to be specific.
"""
import re

TEAM_WORD = {'A': 'Team A', 'B': 'Team B'}
LINE_WORD = {'LB': 'defender', 'RB': 'defender', 'LWB': 'defender', 'RWB': 'defender', 'LCB': 'defender', 'CB': 'defender',
             'RCB': 'defender', 'DM': 'midfielder', 'CM': 'midfielder', 'LM': 'midfielder', 'RM': 'midfielder', 'ST': 'forward',
             'LS': 'forward', 'RS': 'forward', 'LW': 'forward', 'RW': 'forward'}
ROLE_WORD = {'LB': 'left back', 'RB': 'right back', 'LWB': 'left wing-back', 'RWB': 'right wing-back', 'LCB': 'left centre-back',
             'CB': 'centre-back', 'RCB': 'right centre-back', 'DM': 'holding midfielder', 'CM': 'central midfielder',
             'LM': 'left midfielder', 'RM': 'right midfielder', 'ST': 'striker', 'LS': 'striker', 'RS': 'striker',
             'LW': 'left winger', 'RW': 'right winger'}
LINE_ROLES = ('defender', 'midfielder', 'forward', 'attacker')     # a part played that is also a line: 'one of Team B's defenders'
CONFIRMED_LABEL = re.compile(r'^([AB])-0*(\d{1,3})$')
UNCERTAIN_LABEL = re.compile(r'^([AB])-0*(\d{1,3})\?$')
KEEPER_LABEL = re.compile(r'^GK(?:-([AB]))?', re.I)
NUMBERS = ('no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve')


def cap(text):
    return text[:1].upper()+text[1:] if text else text


def team(t, kit=None):
    """'Team A', or 'Team A (white)' with the kit colour (the overview's first mention)."""
    w = TEAM_WORD.get(t, f'Team {t}')
    return f'{w} ({kit})' if kit else w


def other(t):
    return 'B' if t == 'A' else 'A'


class Ref:
    """One player as the report names them (see the module doc)."""

    def __init__(self, team_code, label=None, role=None, role_conf=None, keeper=False, func=None, key=None):
        self.team = team_code if team_code in ('A', 'B') else None
        self.label = label or ''
        self.role, self.role_conf = role, role_conf
        self.keeper = bool(keeper) or bool(KEEPER_LABEL.match(self.label or ''))
        self.func = func
        self.key = key
        m = CONFIRMED_LABEL.match(self.label)
        u = UNCERTAIN_LABEL.match(self.label)
        if self.keeper:
            self.ident, self.number = 'keeper', None
        elif m:
            self.ident, self.number = 'confirmed', int(m.group(2))
        elif u:
            self.ident, self.number = 'uncertain', int(u.group(2))
        else:
            self.ident, self.number = 'anonymous', None

    @property
    def tw(self):
        return TEAM_WORD.get(self.team, 'a team')

    def _role_word(self):
        if self.role and self.role_conf == 'high':
            return ROLE_WORD.get(self.role)
        return None

    def _line_word(self):
        if self.role and self.role_conf in ('high', 'medium'):
            return LINE_WORD.get(self.role)
        return None

    def fits(self, func):
        """Whether a part played that is also a line ('defender', 'attacker') may name this player: only when the
        positions do not suggest a different line. A midfielder closing down a shot stays 'a Team A midfielder', never
        'one of Team A's defenders' (no role is invented from the situation)."""
        if func not in LINE_ROLES:
            return True
        line = self._line_word()
        return line is None or line == func or (func == 'attacker' and line == 'forward')

    def first(self, func=None):
        """The first mention in a paragraph."""
        func = func or self.func
        if self.keeper:
            return f"{self.tw}'s goalkeeper"
        role = self._role_word()
        if role:
            return f"{self.tw}'s {role}"
        if self.ident == 'confirmed':
            return f"{self.tw}'s Player {self.number}"
        line = self._line_word()
        if func in LINE_ROLES and self.fits(func):
            return f"one of {self.tw}'s {func}s" if func != 'attacker' else f"one of {self.tw}'s attackers"
        if line:
            return f"a {self.tw} {line}"
        return f"a {self.tw} player"

    def again(self, func=None):
        """A later mention in the same paragraph."""
        func = func or self.func
        if self.keeper:
            return 'the goalkeeper'
        role = self._role_word()
        if role:
            return f'the {role}'
        if self.ident == 'confirmed':
            return f'Player {self.number}'
        if func and self.fits(func):
            return f'the {func}'
        line = self._line_word()
        return f'the {line}' if line else 'the same player'

    def chip(self):
        """The page's player chip and the popup's players line: readable, honest about an unconfirmed identity."""
        if self.keeper:
            return f'{self.tw} \u00b7 goalkeeper'
        if self.ident == 'confirmed':
            return f'{self.tw} \u00b7 Player {self.number}'
        if self.ident == 'uncertain':
            return f'{self.tw} \u00b7 Player {self.number} (unconfirmed)'
        return f'{self.tw} \u00b7 unidentified player'

    def tech(self):
        """The technical details: the label as tracked and how sure the identity is."""
        sure = {'confirmed': 'identity confirmed', 'uncertain': 'identity not confirmed', 'anonymous': 'not identified',
                'keeper': 'goalkeeper'}[self.ident]
        role = f", positions suggest {ROLE_WORD.get(self.role, self.role)} ({self.role_conf} confidence)" if self.role else ''
        return f"{self.label or 'unlabelled track'} ({sure}{role})"


class Players:
    """The references of one report: a MatchData's people (display labels, teams, goalkeepers) and, when known, the
    roles (a {person index: role record} dict, or the moments engine to look them up at a time)."""

    def __init__(self, data, roles=None, engine=None):
        self.data, self.roles, self.engine = data, roles or {}, engine

    def ref(self, pid, t=None, func=None):
        if pid is None or (isinstance(pid, int) and pid < 0):
            return Ref(None, func=func)
        if isinstance(pid, str):                      # an anonymous track key ('A-?s19t453') or a label
            code = pid[:1] if pid[:2] in ('A-', 'B-') else None
            return Ref(code, label=pid if not pid.startswith(f'{code}-?s') else f'{code}-?', func=func, key=pid)
        p = self.data.people[int(pid)]
        rec = self.roles.get(int(pid))
        if rec is None and self.engine is not None and t is not None and p.get('team') in ('A', 'B'):
            try:
                rec = self.engine.role(p['team'], int(pid), int(self.data.sample_at(float(t))))
            except Exception:   # noqa: BLE001 - no role is a plain reference, never a guessed one
                rec = None
        return Ref(p.get('team'), label=p.get('display') or '', role=(rec or {}).get('role'),
                   role_conf=(rec or {}).get('confidence'), keeper=p.get('role') == 'GOALKEEPER', func=func, key=p.get('id'))


class Mentions:
    """First and later mentions across one paragraph: m(pid) is 'Team A's left back' the first time and 'the left back'
    after; m(pid, func='runner') names the part a player played when nothing better is known. A second unnamed player of
    a team already introduced as 'a Team A player' is 'a team-mate' (or 'another Team B defender'), never a second 'a Team
    A player' the reader cannot tell apart. A second player whose first mention would read like an earlier player's
    ('Team B's right centre-back ran into the space ... and Team B's right centre-back found the run': BAR-RMA 60:24, a
    pass that reads as a pass to oneself) is 'a team-mate', then 'the team-mate'. ref: a callable key -> Ref instead of
    players (the goal replay's)."""

    def __init__(self, players=None, t=None, ref=None):
        self.players, self.t, self.ref, self.seen = players, t, ref, set()
        self.generic = []                       # teams of the unnamed players introduced so far
        self.firsts, self.alias = {}, {}        # first-mention words -> whose they are; later words of a renamed player

    def __call__(self, pid, func=None, t=None, start=False):
        if isinstance(pid, Ref):
            r = pid
        elif self.ref is not None:
            r = self.ref(pid)
        else:
            r = self.players.ref(pid, self.t if t is None else t, func)
        key = r.key if r.key is not None else (pid if isinstance(pid, (int, str)) else id(r))
        if key in self.seen:
            text = self.alias.get(key) or r.again(func)
        else:
            text = r.first(func)
            if text.startswith('a ') and r.team is not None:
                if r.team in self.generic:
                    noun = func if r.fits(func) else r._line_word()
                    text = ('a team-mate' if noun in (None, 'passer', 'runner', 'receiver', 'ball carrier', 'shooter', 'cover',
                                                     'supporter', 'free player', 'presser', 'winner', 'player',
                                                     'team-mate', 'mover') else
                            f"another {r.tw} {noun}")
                self.generic.append(r.team)
            elif self.firsts.get(text.lower(), key) != key:
                text, self.alias[key] = 'a team-mate', 'the team-mate'
            self.firsts.setdefault(text.lower(), key)
        self.seen.add(key)
        return cap(text) if start else text


# ---------------------------------------------------------------- measurements in words
def near(m):
    """How close a player was (to the ball, an opponent, a space), as a coach would say it."""
    if m is None:
        return 'near'
    return ('right next to' if m <= 1.5 else 'close to' if m <= 3.0 else 'a few metres from' if m <= 7.0
            else 'some way from' if m <= 15.0 else 'well away from')


def gap(m):
    return 'a small gap' if m < 8 else 'a gap' if m < 15 else 'a big gap'


def run(m):
    return 'a short run' if m < 10 else 'a run' if m < 20 else 'a long run'


def pace(ms):
    return 'at full speed' if ms is not None and ms >= 7.0 else 'at pace' if ms is not None and ms >= 5.0 else ''


def shot_range(m):
    if m is None:
        return ''
    return ('from close range' if m <= 11 else 'from inside the box' if m <= 17 else 'from the edge of the box' if m <= 22
            else 'from outside the box' if m <= 30 else 'from long range')


def often(share):
    """How consistently something happened, from the share of situations it did."""
    if share is None:
        return 'at times'
    return ('almost always' if share >= .9 else 'most of the time' if share >= .75 else 'more often than not' if share >= .55
            else 'about half the time' if share >= .45 else 'some of the time' if share >= .25 else 'now and then'
            if share >= .1 else 'rarely')


def count(n, noun=None):
    """'two defenders', 'one player'; numbers over twelve as digits."""
    w = NUMBERS[n] if 0 <= n < len(NUMBERS) else str(n)
    if noun is None:
        return w
    return f"{w} {noun}{'' if n == 1 else 's'}"


def minutes(seconds):
    m = int(round(float(seconds)/60.0))
    return 'under a minute' if m < 1 else f"about {m} minute{'s' if m != 1 else ''}"


# ---------------------------------------------------------------- how sure
SURE = ('observed', 'high', 'clear', 'measured')
LIKELY = ('inferred', 'medium', 'plausible', 'estimated')


def sure(level):
    return level in SURE


def soft(level, strong, likely, possible=None):
    """The wording a claim's evidence supports: strong when observed / high, likely when inferred / medium, possible
    (default: the likely wording) when only ambiguous / low."""
    if level in SURE:
        return strong
    if level in LIKELY:
        return likely
    return possible if possible is not None else likely


# ---------------------------------------------------------------- checks
LABEL = re.compile(r'(?<![\w-])(?:[AB]-(?:\d{1,3}\??|\?[\w]*|P\d+)|GK-[AB\d]+)(?![\w-])')
MEASURE = re.compile(r'\b\d+(?:\.\d+)?\s?(?:m/s|m|metres|meters|%)(?![\w])|\b\d+ of \d+\b')
ANCHOR = re.compile(r"\b\d{1,2}:\d{2}\b|Team [AB]\b|\bPlayer \d|goalkeeper|keeper|\bleft\b|\bright\b|centre|central|wing|"
                    r"\bbox\b|penalty|halfway|\bhalf\b|third|channel|touchline|\bline\b|back line|midfield|striker|winger|"
                    r"defender|full back|centre-back|\bpass|\brun\b|\bruns\b|\bshot|\bshoot|cross|tackle|header|dribbl|"
                    r"corner|free kick|throw-in|\bpress|interception|counter|turnover|lost the ball|won the ball|recover|"
                    r"\bgap\b|space behind|in behind|goal-side|set piece|scored|conceded|opponent", re.I)
CAVEAT = re.compile(r"can.t be seen|isn.t visible|wasn.t visible|not visible|can.t tell|could be confirmed|from the tracking|"
                    r"tracking cannot show|tracking shows|cannot be judged|can.t be judged|"
                    r"on the video|PitchIQ.s estimate|too few", re.I)   # an evidence caveat: deliberately general, never flagged
ROBOTIC = re.compile(r'\b(?:algorithm|positional deviation|suboptimal|negative tactical event|judged situations|met the rule|'
                     r'eligible|exhibited|demonstrated insufficient|was located)\b', re.I)


def sentences(text):
    # a '?' ends a sentence, not a label's ('A-09? and ...')
    return [s.strip() for s in re.split(r'(?<=[.!])\s+|(?<=[^\d-]\?)\s+', text or '') if s.strip()]


def audit(texts):
    """{'labels', 'measures', 'robotic', 'generic'}: the narrative sentences carrying a raw tracking label, a measurement,
    a robotic phrase, or nothing specific to this match (no player, place, time or football action)."""
    out = {'labels': [], 'measures': [], 'robotic': [], 'generic': []}
    for text in texts:
        for s in sentences(text):
            if LABEL.search(s):
                out['labels'].append(s)
            if MEASURE.search(s):
                out['measures'].append(s)
            if ROBOTIC.search(s):
                out['robotic'].append(s)
            if len(s) > 20 and not ANCHOR.search(s) and not CAVEAT.search(s):
                out['generic'].append(s)
    return out


# ---------------------------------------------------------------- the whole report
def report_prose(report):
    """Every narrative text of a key-moments coaching report (soccer/moments/report.py): the summary, the moments' words
    and suggestions, the patterns, the goal breakdowns, findings and reviews, the full match analysis. The technical
    fields (details, whyDetail, rubric, measures, evidence) are left out: numbers belong there."""
    out = []

    def add(*xs):
        out.extend(x for x in xs if isinstance(x, str) and x)
    r = report or {}
    add((r.get('summary') or {}).get('text'))
    for m in (r.get('moments') or {}).values():
        add(m.get('title'), m.get('finding'), m.get('what'), m.get('why'), m.get('assessment'), m.get('after'), m.get('pointer'),
            (m.get('suggestion') or {}).get('text'), (m.get('reliability') or {}).get('text'))
        for alt in (m.get('suggestion') or {}).get('alternatives') or []:
            add(alt.get('text'))
    for p in r.get('patterns') or []:
        add(p.get('title'), p.get('text'), p.get('count'))
    for group in ('scored', 'conceded'):
        for g in (r.get('goals') or {}).get(group) or []:
            b = g.get('breakdown') or {}
            for ph in b.get('phases') or []:
                add(ph.get('text'))
            for key in ('positives', 'improvements'):
                for x in b.get(key) or []:
                    add(x.get('text'))
            for x in g.get('findings') or []:
                add(x.get('text'))
            rv = g.get('review') or {}
            for km in rv.get('keyMoments') or []:
                pp = km.get('popup') or {}
                add(pp.get('what'), pp.get('why'), pp.get('better'), pp.get('other'))
            sx = (rv.get('summary') or {}).get('sections') or {}
            add(sx.get('overview'))
            for key in ('howStarted', 'howDeveloped', 'decisive', 'scoringWell', 'concedingImprove'):
                add(*(sx.get(key) or []))
    ma = r.get('matchAnalysis') or {}
    ov = ma.get('overview') or {}
    add(ov.get('text'))
    for key in ('strengths', 'priorities'):
        for x in ov.get(key) or []:
            add(x.get('text'))
    for c in ma.get('categories') or []:
        add(c.get('summary'), c.get('why'))
        add(*(c.get('positives') or []), *(c.get('concerns') or []), *(c.get('pointers') or []))
        for x in c.get('examples') or []:
            add(x.get('text'))
    return out


def report_check(report, keep=8):
    """voice.audit over a report's narrative (report_prose): counts and the first few flagged sentences of each kind, for
    the report's technical details and the tests (labels, measures and robotic phrases are meant to be zero)."""
    prose = report_prose(report)
    found = audit(prose)
    # a title is a label, not a sentence: checked for labels, measurements and robotic words, not for genericness
    r = report or {}
    titles = {m.get('title') for m in (r.get('moments') or {}).values()} | {p.get('title') for p in r.get('patterns') or []}
    found['generic'] = [x for x in found['generic'] if x not in titles and x.rstrip('.') not in titles]
    return {'checked': len(prose), 'counts': {k: len(v) for k, v in found.items()},
            'flags': {k: v[:keep] for k, v in found.items() if v}}
