"""The coach's words for a key moment, a repeated pattern and the summary, built from the moment's own measurements and
written through voice.py, so a moment reads like a coach going through the video with the team (what happened, why it
mattered, what to take from it) and not like a list of tracking measurements.

    finding      the card's one line: a positive moment opens with the praise ("Good cover: ..."), an improvement says
                 what went wrong without blame
    what         what happened, with the clock time that finds it on the video
    why          why it mattered (the consequence, by who had the ball)
    assessment   the verdict: measured praise, or the constructive point
    suggestion   who could have moved where (the green area: suggest.py), and the alternatives the same way
    pointer      the coaching point to take away, by level band
    reliability  how clear the video was and how sure the reading of it is, in plain words
    after        what happened in the seconds after (it never changes the verdict)
    details      the numbers behind the words (metres, seconds, counts) for a coach who wants them

Three registers by coaching level (soccer/coaching profiles, levels 1-7):

    development   levels 1-3   short, plain words; level 1 without counts
    intermediate  levels 4-5   roles, cover, support, channels
    advanced      levels 6-7   unit and structure words (rest defence, rotation, line height)
The SAME measured event is described at every level; only the words and the depth change, never the facts. No prose
field carries a metre, a speed, a share or an 'n of m' at any level: those numbers are in 'details' (and the moment's
measures). Moments of one kind open in two or three ways, picked by the moment's id, so a list of them does not read
like one sentence repeated.

PLAYERS are named through voice.py (Names.ref / Names.mentions): "Team A's left back" when the positions give a confident
role, "Team A's Player 3" for a confirmed label, "a Team A defender" / "a Team A player" otherwise; later in the same
paragraph more briefly ("the left back", "the presser"); a team-mate of the paragraph's first player without the team
again ("Team A's holding midfielder moved behind the left back"); a second player who would read like one already named
as "another Team A defender". A raw tracking label never appears in the prose: the page's player chips show the labels.
Players are 'they'.

HOW SURE: the weaker of the moment's observation (high / medium / low) and its interpretation (clear / plausible /
uncertain) words every verdict through voice.soft: a clear moment is said plainly, a plausible one 'looks like' /
'appears to', an uncertain one 'may have' / 'possibly'. A tentative reading is never stated as a definite accusation.
Who had the ball is an estimate: the reliability line says so once per moment.

Nothing here says what a player thought or how hard they tried: only where they were and where they went.
"""
import hashlib

from . import roles as rl
from . import voice as vc

BANDS = {1: 'development', 2: 'development', 3: 'development', 4: 'intermediate', 5: 'intermediate', 6: 'advanced',
         7: 'advanced'}

TITLES = {
    'rotated_to_cover': 'Covered the space behind an advancing full back',
    'covered_advance': 'Full back pushed on with the space behind covered',
    'exposed_channel': 'Space left behind the advancing full back',
    'stepped_out_open': 'Stepped out of the back line, nobody filled the gap',
    'stepped_out_covered': 'Stepped out of the back line with cover behind',
    'gap_attacker': 'Gap in the back line with an attacker in it',
    'dropped_off': 'Deeper than the back line with a runner in front',
    'stepped_up_together': 'The back line stepped up together',
    'free_between_lines': 'Opponent free between defence and midfield',
    'press_and_cover': 'Pressure on the ball with cover behind',
    'double_press_free': 'Two players pressing one, an opponent left free',
    'press_no_cover': 'Pressure on the ball without cover',
    'recovery_run': 'Recovery run after losing the ball',
    'slow_reorganisation': 'Players stayed ahead of the ball after the loss',
    'run_in_behind': 'Run in behind the defence',
    'created_separation': 'Movement that lost the marker',
    'offered_support': 'Offered an angle to a team-mate under pressure',
    'carrier_isolated': 'Ball carrier under pressure without a nearby option',
}
PATTERN_TITLES = {
    'rotated_to_cover': 'Covering behind the advancing full backs',
    'covered_advance': 'Full backs pushing on with cover behind',
    'exposed_channel': 'Space behind the advancing full backs',
    'stepped_out_open': 'Defenders stepping out without the line adjusting',
    'stepped_out_covered': 'Stepping out to engage with cover',
    'gap_attacker': 'Gaps in the back line with an attacker in them',
    'dropped_off': 'A defender deeper than the line with runners in front',
    'stepped_up_together': 'The back line stepping up as a unit',
    'free_between_lines': 'Opponents free between defence and midfield',
    'press_and_cover': 'Pressure with cover',
    'double_press_free': 'Two pressing one, leaving an opponent free',
    'press_no_cover': 'Pressure without cover',
    'recovery_run': 'Recovery runs after losing the ball',
    'slow_reorganisation': 'Slow to get goal-side after a loss',
    'run_in_behind': 'Runs in behind the defence',
    'created_separation': 'Movement to lose markers',
    'offered_support': 'Giving the ball carrier an angle',
    'carrier_isolated': 'Ball carriers left without a nearby option',
}
POINTERS = {
    'rotated_to_cover': {'development': 'When a team-mate goes forward, someone fills the space they left.',
                         'intermediate': 'Full back goes, the nearest midfielder or centre-back tucks into the channel.',
                         'advanced': 'Rest defence: rotate into the vacated channel as the full back goes, not after the ball is lost.'},
    'covered_advance': {'development': 'Full backs: going forward is fine when a team-mate is ready behind you.',
                        'intermediate': 'Advance when the channel behind you is covered; check before the run.',
                        'advanced': 'Keep the cover behind the full back in place before the run.'},
    'exposed_channel': {'development': 'If you go forward, check that a team-mate is ready behind you.',
                        'intermediate': 'Full back advances only when the holding midfielder or nearest centre-back can cover the channel.',
                        'advanced': 'One covering player for each advanced full back, set before the run: rest defence first.'},
    'stepped_out_open': {'development': 'If one defender goes to the ball, the others move across.',
                         'intermediate': 'Step out, neighbour tucks in: never leave the gap open behind the step.',
                         'advanced': 'Press from the back line only with a cover trigger: the neighbour shifts across or the holding midfielder drops in.'},
    'stepped_out_covered': {'development': 'Defenders: go to the ball while a team-mate covers behind you.',
                            'intermediate': 'Step out with the neighbour tucking in behind: keep doing it.',
                            'advanced': 'Step out on the trigger with the neighbour covering: the line keeps its shape behind the step.'},
    'gap_attacker': {'development': 'Stay close to the defender next to you when an attacker is near.',
                     'intermediate': 'Keep the distances between defenders short when an attacker is near: the nearest defender narrows.',
                     'advanced': 'Back-line spacing follows the attacker, not the touchline: close the channel the striker stands in.'},
    'dropped_off': {'development': 'Defenders stay in a line together.',
                    'intermediate': 'Step up with the line unless you are marking a runner.',
                    'advanced': 'Hold the line height unless you are tracking a runner; one deep defender plays everyone onside.'},
    'stepped_up_together': {'development': 'Defenders: move up together, move back together.',
                            'intermediate': 'Up together, back together: the line keeps its shape as it moves.',
                            'advanced': 'Step up together on the backward pass: the line height rises and the block stays compact.'},
    'free_between_lines': {'development': 'Midfielders: watch the player behind you, not only the ball.',
                           'intermediate': 'Keep the midfield and the back line close; the nearest player steps onto anyone between them.',
                           'advanced': 'Compact the vertical distance and pass on the receiver between the lines.'},
    'press_and_cover': {'development': 'One presses the ball, one helps behind.',
                        'intermediate': 'First defender presses, second defender covers behind and inside.',
                        'advanced': 'Pressure and cover in that order: keep the second defender set behind the press.'},
    'double_press_free': {'development': 'One goes to the ball, the other helps behind.',
                          'intermediate': 'One presses, one covers: two on the ball leaves someone free.',
                          'advanced': 'Pressing roles: one presses, the next covers the nearest passing option.'},
    'press_no_cover': {'development': 'When a team-mate presses the ball, help behind them.',
                       'intermediate': 'Second defender: behind and inside the first, on the way to goal.',
                       'advanced': 'No press without a cover player on the line to goal.'},
    'recovery_run': {'development': 'Lose it, run back inside.',
                     'intermediate': 'On a loss, recover inside and goal-side of the ball.',
                     'advanced': 'Transition: recovery runs to the central lane first.'},
    'slow_reorganisation': {'development': 'Lose the ball, get back behind it.',
                            'intermediate': 'On a loss the nearest player presses; everyone else gets goal-side quickly.',
                            'advanced': 'Counter-press or recover: the players ahead of the ball pick one immediately.'},
    'run_in_behind': {'development': 'Run into the space behind the defenders.',
                      'intermediate': "Time the run off the last defender's shoulder.",
                      'advanced': 'Depth runs pin the back line and open the space in front of it.'},
    'created_separation': {'development': 'Move away from your marker to get free.',
                           'intermediate': 'Check away, then move: separation creates the option.',
                           'advanced': 'Separate from the marker before the pass to create a receiving option.'},
    'offered_support': {'development': 'Help the player with the ball: be close and free for a pass.',
                        'intermediate': 'Give the pressed carrier an angle: close enough, and not behind an opponent.',
                        'advanced': 'Open the support angle as soon as a team-mate is pressed, not after.'},
    'carrier_isolated': {'development': 'Help the player with the ball: be close and free for a pass.',
                         'intermediate': 'When a team-mate is pressed, give them an angle close enough for a short pass.',
                         'advanced': 'Support structure around the ball: two options on different lines for a pressed carrier.'},
}
# what a team did well and what to work on, in the summary's words ("what Team A did best was ...")
SUMMARY_GOOD = {
    'rotated_to_cover': 'covering the space behind the full backs when they pushed on',
    'covered_advance': 'keeping cover behind the full backs when they pushed on',
    'stepped_out_covered': 'stepping out of the back line with cover behind',
    'stepped_up_together': 'stepping up together as a back line',
    'press_and_cover': 'pressing the ball with a team-mate covering behind',
    'recovery_run': 'running back inside straight after losing the ball',
    'run_in_behind': 'making runs in behind the defence',
    'created_separation': 'moving to get free of markers',
    'offered_support': 'giving the player on the ball an angle under pressure',
}
SUMMARY_WORK = {
    'exposed_channel': 'cover behind the full backs when they push on',
    'stepped_out_open': 'filling the space when a defender steps out of the line',
    'gap_attacker': 'gaps in the back line with an attacker standing in them',
    'dropped_off': 'one defender deeper than the line with a runner in front',
    'free_between_lines': 'opponents left free between the midfield and the defence',
    'double_press_free': 'two players pressing the same opponent and leaving another free',
    'press_no_cover': 'pressing without a team-mate covering behind',
    'slow_reorganisation': 'getting back goal-side quickly after losing the ball',
    'carrier_isolated': 'support for the player on the ball under pressure',
}
REASON_WORDS = {
    'phase_unknown': 'it was not clear which team had the ball',
    'phase_unsettled': 'the ball was about to change hands',
    'role_medium': "the player's role is a best guess from the positions",
    'possession_low_confidence': 'it was not certain which team had the ball',
    'ball_from_carrier': 'the ball itself was not seen, only the player on it',
    'ball_not_placed': 'the ball was not seen at that moment',
    'change_low_confidence': 'the exact moment the ball was lost is not certain',
    'ball_from_player': 'the ball itself was not seen, only the players around it',
    'identity_medium': "one player's identity was not certain",
    'identity_low': "one player's identity was doubtful",
    'presence_medium': 'a player was out of sight for part of it',
    'presence_low': 'a player was out of sight for much of it',
    'calibration_medium': 'positions on the pitch were a little less precise than usual',
    'calibration_low': 'positions on the pitch were imprecise',
    'view_medium': 'part of the area was off camera',
    'view_low': 'much of the area was off camera',
    'position_medium': 'positions on the pitch were a little less precise than usual',
    'position_low': 'positions on the pitch were imprecise',
    'person_not_seen_at_key': 'a player was not seen at the key moment',
}
OBSERVATION_REASONS = ('identity_', 'presence_', 'calibration_', 'view_', 'position_', 'person_')
# what keeps a well-seen moment's reading short of certain when no reason was recorded (a limit of the kind itself)
KIND_LIMITS = {
    'dropped_off': 'offside cannot be judged without seeing when a pass was played',
    'carrier_isolated': 'a long ball may have been the plan',
    'run_in_behind': 'the passing line to the runner was not open',
    'created_separation': 'the passing line to the runner was not open',
    'slow_reorganisation': 'the tracking shows where players went, not why',
}
# the suggestion in words; {mover} {fb} {opp} {free} are players, named left to right as one paragraph names them
SUGGEST = {
    'rotate_cover': ('{mover} could have moved into the channel behind {fb} (the green area) as {fb} went forward: close '
                     'enough to get there in time by setting off with the run.'),
    'hold_deeper': '{fb} could have held a deeper position until a team-mate covered the channel.',
    'shift_across': '{mover} could have shifted across towards the channel, with the other centre-back tucking in.',
    'neighbour_narrows': '{mover} could have moved across into the gap left in the line (the green area).',
    'midfielder_drops': '{mover} could have dropped into the space (the green area) to hold the shape.',
    'hold_the_line': '{fb} could have held the line and let the midfield press the ball.',
    'narrow_the_gap': '{mover} could have narrowed towards the gap (the green area).',
    'step_up_level': '{mover} could have stepped up level with the line.',
    'defender_steps_in': '{mover} could have stepped in to the player between the lines, with the line covering.',
    'second_presser_covers': '{mover} could have dropped off the ball to cover {free}.',
    'cover_the_presser': '{mover} could have taken a covering position a few metres behind the presser (the green area).',
    'recover_central': '{mover} could have recovered into the central lane goal-side of the ball (the green area).',
    'offer_an_angle': '{mover} could have moved into the green area, where the passing line was open.',
}
# the part the focus, support and opponent players played: how they are named again later in a paragraph when no role
# or confirmed label names them (a line word, 'defender' / 'midfielder', only where the detector guarantees the line)
FUNCS = {
    'rotated_to_cover': ('full back', 'covering player', 'opponent'),
    'covered_advance': ('full back', 'covering player', 'opponent'),
    'exposed_channel': ('full back', 'defender', 'opponent'),
    'stepped_out_open': ('defender', 'team-mate', 'opponent'),
    'stepped_out_covered': ('defender', 'covering player', 'opponent'),
    'gap_attacker': ('defender', 'defender', 'attacker'),
    'dropped_off': ('defender', 'defender', 'runner'),
    'stepped_up_together': ('defender', 'defender', 'opponent'),
    'free_between_lines': ('midfielder', 'defender', 'free player'),
    'press_and_cover': ('presser', 'covering player', 'ball carrier'),
    'double_press_free': ('presser', 'team-mate', 'ball carrier'),
    'press_no_cover': ('presser', 'team-mate', 'ball carrier'),
    'recovery_run': ('runner', 'team-mate', 'opponent'),
    'slow_reorganisation': ('player', 'player', 'opponent'),
    'run_in_behind': ('runner', 'team-mate', 'marker'),
    'created_separation': ('runner', 'team-mate', 'marker'),
    'offered_support': ('supporting player', 'ball carrier', 'presser'),
    'carrier_isolated': ('ball carrier', 'team-mate', 'presser'),
}
RANK = {'high': 2, 'clear': 2, 'medium': 1, 'plausible': 1, 'low': 0, 'uncertain': 0}
SURENESS = ('uncertain', 'plausible', 'clear')


def cap(text):
    """First letter upper case, the rest untouched (labels such as A-34 keep their case)."""
    return text[:1].upper()+text[1:] if text else text


def band(level):
    return BANDS.get(int(level or 5), 'intermediate')


def clock(t):
    t = max(0.0, float(t))
    m = int(t//60)
    return f'{m:02d}:{int(t-60*m):02d}'


def metres(v, level):
    return '' if v is None or int(level) <= 2 else f'{abs(v):.0f} m'


class Names:
    """Player and team words for one report: labels, roles, kit colours. The report's prose names people through
    voice.py (ref / mentions / team_name: "Team A's left back", "a Team B defender", never a raw label); person() is the
    older label form ("red B-07? (striker)"), kept for the technical details and the callers not yet moved over."""

    def __init__(self, data, team, kits, roles, engine=None):
        self.data, self.team, self.kits, self.roles = data, team, kits or {}, roles or {}
        self.players = vc.Players(data, self.roles, engine)

    def team_word(self, team=None):
        """The team with its kit colour: 'Team A (white)' (headings, the overview's first mention)."""
        t = team or self.team
        kit = self.kits.get(t)
        return f'Team {t} ({kit})' if kit else f'Team {t}'

    def team_name(self, team=None):
        """The team in running prose: 'Team A'."""
        return vc.team(team or self.team)

    def ref(self, pid, t=None, func=None):
        """voice.Ref of person index pid (or an anonymous track key)."""
        return self.players.ref(pid, t, func)

    def mentions(self, t=None):
        """A voice.Mentions for one paragraph: first mention in full, later ones short."""
        return vc.Mentions(self.players, t)

    def person(self, pid, with_role=True):
        if pid is None or pid < 0:
            return 'a player'
        p = self.data.people[int(pid)]
        label = p.get('display') or p['id']
        r = self.roles.get(int(pid))
        if p.get('team') != self.team:
            kit = self.kits.get(p.get('team'))
            role = rl.role_word(r['role']) if with_role and r else None
            return f"opponent {label}" + (f" ({role})" if role and role != 'player' else '') if not kit else \
                f"{kit} {label}" + (f" ({role})" if role and role != 'player' else '')
        if with_role and r:
            return f"{rl.role_word(r['role'])} {label}"
        return label


def phase_key(ep):
    ph = ep.get('phase') or {}
    return ph.get('state') if ph.get('settled') and ph.get('state') in ('own', 'opp') else 'unknown'


def sureness(ep):
    """'clear' / 'plausible' / 'uncertain': the weaker of how well the moment was seen and how sure its reading is."""
    r = min(RANK.get(ep.get('reliability'), 1), RANK.get(ep.get('interpretation'), 1))
    return SURENESS[r]


def join(words):
    """'a', 'a and b', 'a, b and c'."""
    words = [w for w in words if w]
    if len(words) <= 1:
        return ''.join(words)
    return ', '.join(words[:-1])+' and '+words[-1]


def times(n):
    """'once', 'twice', 'five times'."""
    n = int(n)
    return 'once' if n == 1 else 'twice' if n == 2 else f'{vc.count(n)} times'


# ---------------------------------------------------------------- players in a paragraph
def _another(text):
    """A different player who would read like one already named: 'another Team A defender', 'the other defender'."""
    if text.startswith('a '):
        return 'another '+text[2:]
    if text.startswith('one of '):
        return 'another of '+text[7:]
    if text.startswith('the '):
        return 'the other '+text[4:]
    if "'s " in text:
        return text.replace("'s ", "'s other ", 1)
    return 'another player'


def _two(text):
    """Two players who read alike: 'two Team A defenders', 'two of Team A's defenders'."""
    if text.startswith('a '):
        return 'two '+text[2:]+'s'
    if text.startswith('one of '):
        return 'two of '+text[7:]
    return f'{text} and another'


def _noun(text):
    """The last word of a mention ('the right centre-back' -> 'centre-back')."""
    return text.split(' ')[-1] if text else text


class _Para:
    """The players of one paragraph in words (a voice.Mentions keeps who was named): the first mention in full
    (Ref.first), later ones short (Ref.again); a team-mate of the paragraph's first player without the team again
    ("Team A's holding midfielder moved behind the left back", "a team-mate covered behind"); a different player who
    would read exactly like one already named as "another Team B player" / "the other defender"; two team-mates at once
    as "Team A's centre-back and right centre-back", "two Team A defenders" or "Team A's right centre-back and one of
    their defenders"."""

    def __init__(self, names, t):
        self.names, self.t = names, t
        self.m = names.mentions(t)
        self.keys = set()
        self.firsts, self.agains, self.team_of = {}, {}, {}
        self.subject = None             # the team of the paragraph's first player

    def team(self, code):
        """'Team A' in running prose."""
        return self.names.team_name(code)

    def _ref(self, pid, func):
        if pid is None:
            return None
        try:
            if int(pid) < 0:
                return None
        except (TypeError, ValueError):     # an anonymous track key ('A-?s19t453')
            pass
        return self.names.ref(pid, self.t, func)

    @staticmethod
    def _key(r, pid):
        return r.key if r.key is not None else ('pid', str(pid))

    def _register(self, r, key, first_text):
        self.m(r)                       # the Mentions' own record of who this paragraph has named
        self.keys.add(key)
        self.team_of[key] = r.team
        self.firsts.setdefault(first_text, key)
        if self.subject is None and r.team in ('A', 'B'):
            self.subject = r.team

    def _first(self, r, key, func):
        text = r.first(func)
        if func == 'full back' and text == f'a {r.tw} defender':
            text = f'a {r.tw} full back'        # the detector only takes a full back's role (high or medium)
        prefix = f"{r.tw}'s "
        mate = self.subject == r.team
        if text.startswith(prefix) and mate:
            rest = text[len(prefix):]
            text = rest if rest.startswith('Player ') else 'the '+rest
        elif text == f'a {r.tw} player' and mate:
            text = 'a team-mate'
        other = self.firsts.get(text)
        if other is not None and other != key:
            text = 'another team-mate' if text == 'a team-mate' else _another(text)
        self._register(r, key, text)
        return text

    def _again(self, r, key, func):
        text = r.again(func)
        other = self.agains.get(text)
        if other is None and text.startswith('the '):
            # a player of the other team was introduced with the same role ("Team A's central midfielder"): this
            # 'the central midfielder' would be ambiguous
            clash = [k for t, k in self.firsts.items() if k != key and t.endswith(' '+text[4:])]
            if clash:
                other = (clash[0], self.team_of.get(clash[0]))
        if other is not None and other[0] != key:
            # two players who would both be 'the central midfielder': the other team's in full again, a team-mate's as
            # 'the other central midfielder'
            text = r.first(func) if other[1] != r.team else (_another(text) if text.startswith('the ') else 'another player')
        self.agains.setdefault(text, (key, r.team))
        return text

    def __call__(self, pid, func=None, start=False):
        r = self._ref(pid, func)
        if r is None:                   # nobody known in that part: 'an opponent', 'a covering player'
            text = (('an ' if func[:1] in 'aeiou' else 'a ')+func) if func else 'a player'
            return cap(text) if start else text
        key = self._key(r, pid)
        text = self._again(r, key, func) if key in self.keys else self._first(r, key, func)
        return cap(text) if start else text

    def pair(self, a, b, func=None, func_b=None, start=False):
        """Two team-mates at once, e.g. the two defenders a gap opened between."""
        func_b = func if func_b is None else func_b
        ra, rb = self._ref(a, func), self._ref(b, func_b)
        if ra is None or rb is None:                       # a detector always names both; never a singular verb anyway
            one = self(a, func) if ra is not None else self(b, func_b) if rb is not None else f'one {func or "player"}'
            text = f'{one} and another {func_b or func or "player"}'
            return cap(text) if start else text
        ka, kb = self._key(ra, a), self._key(rb, b)
        if ka in self.keys or kb in self.keys or ra.team != rb.team:
            ta, tb = self(a, func), self(b, func_b)
            alike = ta.startswith('the ') and tb.startswith('the ') and _noun(ta) == _noun(tb)
            text = f'the two {_noun(ta)}s' if alike else f'{ta} and {tb}'
            return cap(text) if start else text
        fa, fb = ra.first(func), rb.first(func_b)
        prefix = f"{ra.tw}'s "
        named_a, named_b = fa.startswith(prefix), fb.startswith(prefix)
        if fa == fb:                                       # 'two Team A defenders'
            self._register(ra, ka, fa)
            self._register(rb, kb, fb)
            text = _two(fa)
        elif named_a and named_b:                          # "Team A's centre-back and right centre-back"
            ta = self(a, func)
            self._register(rb, kb, fb)
            rest = fb[len(prefix):]
            text = f'{ta} and {rest}' if ta.startswith(prefix) else \
                f"{ta} and {'' if rest.startswith('Player ') else 'the '}{rest}"
        elif named_a or named_b:                           # "Team A's right centre-back and one of their defenders"
            (x, fx, rx, kx), (y, fy, ry, ky) = ((a, func, ra, ka), (b, func_b, rb, kb)) if named_a else \
                ((b, func_b, rb, kb), (a, func, ra, ka))
            tx = self(x, fx)
            gy = ry.first(fy)
            self._register(ry, ky, gy)
            short = (gy.replace(f"one of {ry.tw}'s ", 'one of their ') if gy.startswith('one of ') else
                     'a team-mate' if gy == f'a {ry.tw} player' else gy.replace(f'a {ry.tw} ', 'a '))
            text = f'{tx} and {short}'
        else:
            text = f'{self(a, func)} and {self(b, func_b)}'
        return cap(text) if start else text

    def fill(self, template, people):
        """A template's {slot}s filled left to right (people: {slot: (pid, func)}), each player named as this paragraph
        names them at that point: the first slot of a player in full, a repeated one short."""
        out, k = [], 0
        while True:
            i = template.find('{', k)
            if i < 0:
                out.append(template[k:])
                break
            j = template.find('}', i)
            out.append(template[k:i])
            pid, func = people.get(template[i+1:j], (None, None))
            before = ''.join(out).rstrip()
            out.append(self(pid, func, start=not before or before.endswith(('.', ':'))))
            k = j+1
        return ''.join(out)


# ---------------------------------------------------------------- a moment
class _Moment:
    """One moment being worded: its facts, the level band, how sure, and the paragraphs that name its players (the
    finding stands alone on the card; what, why, assessment and after read as one paragraph in the details)."""

    def __init__(self, ep, names, level):
        self.ep, self.names = ep, names
        self.kind = ep['kind']
        self.lv = int(level)
        self.b = band(level)
        self.m = ep.get('measures') or {}
        self.P = ep.get('players') or {}
        self.tk = float(ep['tKey'])
        self.t = clock(ep['tKey'])
        self.ph = phase_key(ep)
        self.team = ep.get('team') or names.team
        self.other = vc.other(self.team)
        self.sure = sureness(ep)
        # which of a kind's phrasings this moment takes: fixed by its id (the same at every level and on every build)
        self.v = int(hashlib.sha256(str(ep.get('id') or f'{self.tk:.1f}').encode('utf-8')).hexdigest()[:8], 16)
        self.funcs = FUNCS.get(self.kind, ('player', 'team-mate', 'opponent'))
        self.head = _Para(names, self.tk)
        self.para = _Para(names, self.tk)

    def pid(self, group, i=0):
        g = self.P.get(group) or []
        return g[i] if len(g) > i else None

    def soft(self, strong, likely, possible=None):
        return vc.soft(self.sure, strong, likely, possible)

    def pick(self, *options):
        return options[self.v % len(options)]

    def by_band(self, development, intermediate, advanced=None):
        return {'development': development, 'intermediate': intermediate,
                'advanced': intermediate if advanced is None else advanced}[self.b]

    def f(self, para, i=0, start=False):
        return para(self.pid('focus', i), self.funcs[0], start=start)

    def s(self, para, i=0, start=False):
        return para(self.pid('support', i), self.funcs[1], start=start)

    def o(self, para, i=0, start=False):
        return para(self.pid('opponents', i), self.funcs[2], start=start)


def _ahead(m):
    return 'far ahead of' if m is not None and m >= 25 else 'well ahead of'


def _ball_range(m):
    if m is None:
        return ''
    return ('with the ball close by' if m <= 12 else 'with the ball within passing range' if m <= 25
            else 'with the ball within reach of a longer pass')


def _praise(c, word):
    """'Good cover' / 'Looks like good cover' / 'Possibly good cover', by how sure."""
    return c.soft(f'Good {word}', f'Looks like good {word}', f'Possibly good {word}')


def _w_full_back(c):
    """rotated_to_cover / covered_advance: the full back went forward and a team-mate covered the space behind."""
    m, h, p = c.m, c.head, c.para
    side = m.get('side') or ''
    on_side = f' on the {side}' if side else ''
    rot = c.kind == 'rotated_to_cover'
    cov_h = c.s(h)
    fb_h = c.f(h)
    there = '' if side and side in fb_h else on_side          # not "the left back on the left"
    if rot:
        finding = f"{_praise(c, 'cover')}: {cov_h} moved across behind {fb_h}{there}."
    else:
        finding = f"{_praise(c, 'balance')}: {cov_h} held the space behind {fb_h}{there}."
    ahead = _ahead(m.get('advanceM'))
    if c.b == 'development':
        what = (f"At {c.t}, {c.f(p)} went forward{on_side}, and {c.s(p)} "
                + ('ran across to fill the space behind them.' if rot else 'was already in the space behind them.'))
    elif c.pick(0, 1) == 0:
        what = (f"At {c.t}, {c.f(p)} pushed up{on_side}, {ahead} the centre-backs, and {c.s(p)} "
                + ('moved across to fill the space behind them.' if rot else 'was already in position in the space behind them.'))
    else:
        what = (f"{c.f(p, start=True)} was high up{on_side} at {c.t}, {ahead} the centre-backs. {c.s(p, start=True)} "
                + ('moved across into the space behind them.' if rot else 'was already holding the space behind them.'))
    opp = c.pid('opponents')
    if opp is not None:
        what += f" {c.o(p, start=True)} was {vc.near(m.get('opponentToSpaceM'))} that space."
    if c.ph == 'own':
        why = c.by_band('If the ball had been lost there, the space behind was already filled.',
                        'If the ball had been lost there, that channel is where a counter-attack would go first, and it was covered.',
                        "Rest defence in place: had the ball been lost there, the counter-attack's first target, the channel "
                        'behind the full back, was already covered.')
    elif c.ph == 'opp':
        close = opp is not None and (m.get('opponentToSpaceM') if m.get('opponentToSpaceM') is not None else 99) <= 10
        if c.b == 'development':
            why = 'A ball into the space behind would have met a team-mate.'
        elif c.b == 'advanced':
            why = (f'With {p.team(c.other)} on the ball, the channel behind the full back was protected: a ball in behind '
                   'would have met a covering player.')
        else:
            why = ((f'With {c.o(p)} that close, a' if close else 'A')
                   + ' ball into the channel would have met a covering player rather than a free run.')
    else:
        why = f"Whichever team had the ball, the space behind {c.f(p)} stayed protected."
    team = p.team(c.team)
    there = f'on the {side}' if side else 'on that side'
    if rot:
        assessment = c.by_band(
            c.soft('Well done: when the full back went forward, someone filled the space behind.',
                   'This looks like good teamwork: when the full back went forward, someone filled the space behind.',
                   'This may have been good teamwork: when the full back went forward, someone filled the space behind.'),
            c.soft(f'Well done: the forward run was backed up, so {team} kept its balance {there}.',
                   f'This looks like good teamwork: the forward run was backed up and {team} kept its balance {there}.',
                   f'This may have been good teamwork: the forward run was backed up, so {team} kept its balance {there}.'),
            c.soft(f'Well done: the rotation kept the rest defence intact {there}.',
                   f'This looks like a good rotation: it kept the rest defence intact {there}.',
                   f'This may have been a good rotation: it kept the rest defence intact {there}.'))
    else:
        assessment = c.soft('Well done: the cover was already in place, so the full back going forward did not leave a hole behind.',
                            'This looks like good balance: the cover was already in place, so the full back going forward did not '
                            'leave a hole behind.',
                            'This may have been good balance: the cover was in place, so the full back going forward did not leave '
                            'a hole behind.')
    return finding, what, why, assessment


def _w_exposed(c):
    m, h, p = c.m, c.head, c.para
    side = m.get('side') or ''
    on_side = f' on the {side}' if side else ''
    fb_h, opp_h = c.f(h), c.o(h)
    there = '' if side and side in fb_h else on_side          # not "the left back on the left"
    finding = c.soft(f'Nobody covered the space behind {fb_h}{there}, and {opp_h} would have got there first.',
                     f'The space behind {fb_h}{there} appears to have been left open for {opp_h}.',
                     f'The space behind {fb_h}{there} may have been left open for {opp_h}.')
    margin = m.get('timeMarginS')
    first = 'well before' if margin is not None and margin >= 2.0 else 'before'
    near = vc.near(m.get('opponentToSpaceM'))
    team = p.team(c.team)
    if c.b == 'development':
        what = (f"At {c.t}, {c.f(p)} went forward{on_side} and nobody filled the space behind them. "
                f"{c.o(p, start=True)} was {near} that space.")
    elif c.pick(0, 1) == 0:
        what = (f"At {c.t}, {c.f(p)} was {_ahead(m.get('advanceM'))} the centre-backs{on_side}, with nobody covering the "
                f"channel behind them. {c.o(p, start=True)} was {near} that space and would have got there {first} any "
                f"{team} player.")
    else:
        what = (f"{c.f(p, start=True)} was high up{on_side} at {c.t}, {_ahead(m.get('advanceM'))} the centre-backs, and "
                f"nobody was covering the channel behind them. {c.o(p, start=True)}, {near} that space, would have reached it "
                f"{first} any {team} player.")
    opp = c.o(p)
    if c.ph == 'own':
        why = (f'That is the rest-defence risk: had the ball been lost, {opp} had a free run into the channel.'
               if c.b == 'advanced' else f'If {team} had lost the ball there, {opp} had a free run into that space.')
    elif c.ph == 'opp':
        why = f'With {p.team(c.other)} on the ball, that channel was open for a pass in behind {c.f(p)}.'
    else:
        why = f'Whichever team had the ball, that channel was open, and {opp} was the nearest player to it.'
    assessment = c.by_band(
        c.soft('Going forward is good; someone needed to fill the space behind.',
               'Going forward is good; it looks like someone needed to fill the space behind.',
               'Going forward is good; someone may have needed to fill the space behind.'),
        c.soft('Going forward can help the attack; what was missing was a team-mate covering behind.',
               'Going forward can help the attack; it looks like a team-mate covering behind was missing.',
               'Going forward can help the attack; a team-mate covering behind may have been missing.'),
        c.soft('The advance itself is fine; the rest defence behind it was not set.',
               'The advance itself is fine; the rest defence behind it does not appear to have been set.',
               'The advance itself is fine; the rest defence behind it may not have been set.'))
    return finding, what, why, assessment


def _w_stepped_out(c):
    m, h, p = c.m, c.head, c.para
    near = vc.near(m.get('opponentToPointM'))
    step = 'stepped well out of the back line' if (m.get('stepM') or 0) >= 12 else 'stepped out of the back line'
    if c.kind == 'stepped_out_open':
        fb_h = c.f(h, start=True)
        finding = c.soft(f'{fb_h} {step} and nobody filled the space behind.',
                         f'{fb_h} {step} and nobody seems to have filled the space behind.',
                         f'{fb_h} {step}, and the space behind may have been left open.')
        if c.pick(0, 1) == 0:
            what = (f"At {c.t}, {c.f(p)} {step} towards the ball. Nobody moved into the space they left, and "
                    f"{c.o(p)} was {near} it.")
        else:
            what = (f"{c.f(p, start=True)} {step} towards the ball at {c.t}, and nobody filled the space they left. "
                    f"{c.o(p, start=True)} was {near} it.")
        opp = c.o(p)
        if c.b == 'development':
            why = f'When a defender goes to the ball, the space behind needs filling; here it was open for {opp}.'
        elif c.b == 'advanced':
            why = f'Pressing from the back line needs cover behind the step; without it the line had a hole for {opp} to attack.'
        else:
            why = f'Stepping out works when a team-mate fills in behind; here the space behind the step was open for {opp}.'
        assessment = c.soft('Going to the ball was positive; the rest of the line did not move across to cover.',
                            'Going to the ball was positive; the rest of the line does not appear to have moved across to cover.',
                            'Going to the ball was positive; the rest of the line may not have moved across to cover.')
    else:
        fb_h, cov_h = c.f(h), c.s(h)
        finding = f"{_praise(c, 'defending')}: {fb_h} stepped out to engage and {cov_h} covered behind."
        if c.pick(0, 1) == 0:
            what = f"At {c.t}, {c.f(p)} {step} to close down {c.o(p)}, and {c.s(p)} closed the space behind them."
        else:
            what = f"{c.f(p, start=True)} {step} at {c.t} to close down {c.o(p)}, and {c.s(p)} closed the space behind."
        why = c.by_band('The defender went to the ball and a team-mate filled in behind, so no gap opened.',
                        'The pressure came from the back line without opening a gap in it.',
                        'The line pressed from the back without losing its shape: the step was covered.')
        how = 'stepping out with a team-mate covering is how a back line should work'
        assessment = c.soft(f'Well done: {how.replace(" is how", " is exactly how")}.',
                            f'This looks like good teamwork: {how}.',
                            f'This may have been good teamwork: {how}.')
    return finding, what, why, assessment


def _w_gap(c):
    m, h, p = c.m, c.head, c.para
    a, b = c.pid('focus', 0), c.pid('focus', 1)
    gap = vc.gap(m.get('gapM') if m.get('gapM') is not None else 99)
    opp_h = c.o(h, start=True)
    line = f"{h.team(c.team)}'s back line"                     # the two defenders are named in 'what'
    finding = c.soft(f'{opp_h} was standing unmarked in {gap} in {line}.',
                     f'{opp_h} appears to have been unmarked in {gap} in {line}.',
                     f'{opp_h} may have been left unmarked in {gap} in {line}.')
    ball = _ball_range(m.get('ballToPointM'))
    tail = f', {ball}.' if ball else '.'
    if c.pick(0, 1) == 0:
        what = f"At {c.t}, {p.pair(a, b, c.funcs[0])} were far apart, and {c.o(p)} stood unmarked in the gap between them{tail}"
    else:
        what = (f"{p.pair(a, b, c.funcs[0], start=True)} were far apart at {c.t}, and {c.o(p)} was standing unmarked in the "
                f"gap between them{tail}")
    lead = '' if c.ph == 'opp' else f'if {p.team(c.other)} had the ball, '
    opp = c.o(p)
    why = cap(lead + c.by_band(f'a pass into that gap would have let {opp} run through between the defenders.',
                               f'one pass through that gap would have put {opp} through between the defenders.',
                               f'one pass through that channel would have put {opp} through between the defenders.'))
    assessment = c.by_band(
        c.soft('The defenders were too far apart with an attacker between them.',
               'It looks like the defenders were too far apart with an attacker between them.',
               'The defenders may have been too far apart with an attacker between them.'),
        c.soft("The back line's spacing did not follow the attacker.",
               "It looks like the back line's spacing did not follow the attacker.",
               "The back line's spacing may not have followed the attacker."),
        c.soft("The line's spacing did not adjust to the attacker standing in it.",
               "The line's spacing does not appear to have adjusted to the attacker standing in it.",
               "The line's spacing may not have adjusted to the attacker standing in it."))
    return finding, what, why, assessment


def _w_dropped(c):
    m, h, p = c.m, c.head, c.para
    deeper = 'much deeper than' if (m.get('dropM') or 0) >= 10 else 'deeper than'
    fb_h = c.f(h, start=True)
    finding = c.soft(f'{fb_h} was {deeper} the back line with a runner free in front of them.',
                     f'{fb_h} was {deeper} the back line with a runner free in front of them.',
                     f'{fb_h} seems to have been {deeper} the back line with a runner free in front of them.')
    if c.pick(0, 1) == 0:
        what = (f"At {c.t}, {c.f(p)} was {deeper} the rest of the back line while {c.o(p)} ran towards goal unmarked "
                f"between them and the line.")
    else:
        what = (f"{c.f(p, start=True)} was {deeper} the rest of the back line at {c.t}, and {c.o(p)} was running towards "
                f"goal unmarked between them and the line.")
    why = c.by_band('When one defender stays deeper, the attackers in front of them are not offside.',
                    'One deep defender keeps every attacker in front of them onside.',
                    'One deep defender sets the offside line for everyone: the line height is lost.')
    assessment = 'Worth a look rather than a verdict: without seeing when a pass was played, offside cannot be judged here.'
    return finding, what, why, assessment


def _w_step_up(c):
    m, h, p = c.m, c.head, c.para
    lead = _praise(c, 'defending')
    team = h.team(c.team)
    finding = c.pick(f"{lead}: {team}'s back line stepped up together and stayed level.",
                     f"{lead}: {team}'s back line moved up as one unit.",
                     f"{lead}: {team}'s defenders stepped up together, level with each other.")
    rise = m.get('riseM') or 0
    how = 'a long way' if rise >= 12 else 'several metres' if rise >= 8 else 'a few metres'
    n = m.get('defenders')
    who = f'{vc.count(int(n))} defenders' if n and c.lv >= 2 else 'the defenders'
    tw = p.team(c.team)
    what = c.pick(f"At {c.t}, {tw}'s back line moved up {how} together, {who} staying level with each other.",
                  f"{tw}'s back line stepped up {how} at {c.t}, with {who} moving together and staying level.",
                  f"Watch the back line at {c.t}: {who} step up {how} together and stay level.")
    why = c.by_band('Moving up together keeps the team compact and leaves attackers behind the line.',
                    'Stepping up together squeezes the space between the lines and leaves attackers behind the line.',
                    'Stepping up as a unit raises the line height and squeezes the space between the lines.')
    assessment = c.soft('Well done: the line moved as one and stayed level.',
                        'This looks well organised: the line moved as one and stayed level.',
                        'This may have been well organised: the line moved as one and stayed level.')
    return finding, what, why, assessment


def _w_between(c):
    m, h, p = c.m, c.head, c.para
    opp_h = c.o(h, start=True)
    team = h.team(c.team)
    if c.pick(0, 1) == 0:
        finding = c.soft(f"{opp_h} was left free between {team}'s midfield and defence.",
                         f"{opp_h} appears to have been left free between {team}'s midfield and defence.",
                         f"{opp_h} may have been left free between {team}'s midfield and defence.")
    else:
        finding = c.soft(f"{opp_h} found space between {team}'s midfield and defence, with nobody close to them.",
                         f"{opp_h} appears to have found space between {team}'s midfield and defence, with nobody close to them.",
                         f"{opp_h} may have found space between {team}'s midfield and defence, with nobody close to them.")
    tw = p.team(c.team)
    gap = vc.gap(m.get('linesGapM') or 0)
    a, b = c.pid('focus'), c.pid('support')
    if c.b == 'development':
        what = (f"At {c.t}, {c.o(p)} was free in the space between {tw}'s midfield and defence, with the ball in front of "
                f"the midfield and nobody close to them.")
    elif c.pick(0, 1) == 0:
        what = (f"At {c.t}, {c.o(p)} stood unmarked between {tw}'s midfield and defence while the ball was in front of the "
                f"midfield. The nearest players were {p.pair(a, b, c.funcs[0], c.funcs[1])}, and there was {gap} between "
                f"the two lines.")
    else:
        what = (f"With the ball in front of {tw}'s midfield at {c.t}, {c.o(p)} was standing unmarked between the midfield and "
                f"the defence. {p.pair(a, b, c.funcs[0], c.funcs[1], start=True)} were the nearest players, with {gap} "
                f"between the two lines.")
    why = c.by_band('If they get the ball there, they can turn and run at the defenders.',
                    'A pass into that pocket lets the receiver turn and face the back line.',
                    'A receiver between the lines can turn and attack the back line before anyone steps onto them.')
    assessment = c.by_band(
        c.soft('The midfield and the defence were too far apart.',
               'The midfield and the defence look to have been too far apart.',
               'The midfield and the defence may have been too far apart.'),
        c.soft('The midfield and the defence were too far apart to control the player in between.',
               'The midfield and the defence look to have been too far apart to control the player in between.',
               'The midfield and the defence may have been too far apart to control the player in between.'),
        c.soft('The block was not compact enough between midfield and defence to control the receiver.',
               'The block does not appear to have been compact enough between midfield and defence to control the receiver.',
               'The block may not have been compact enough between midfield and defence to control the receiver.'))
    return finding, what, why, assessment


def _w_press_cover(c):
    m, h, p = c.m, c.head, c.para
    lead = _praise(c, 'pressing')
    fb_h, opp_h, cov_h = c.f(h), c.o(h), c.s(h)
    finding = c.pick(f'{lead}: {fb_h} closed down {opp_h} with {cov_h} covering behind.',
                     f'{lead}: {fb_h} pressed {opp_h}, and {cov_h} covered behind.')
    cover = m.get('coverDistanceM')
    behind = 'a few metres behind' if cover is not None and cover <= 8 else 'behind'
    if c.pick(0, 1) == 0:
        what = (f"At {c.t}, {c.f(p)} pressed {c.o(p)}, who had the ball, and {c.s(p)} covered {behind}, between the ball "
                f"and the goal.")
    else:
        what = (f"{c.f(p, start=True)} closed down {c.o(p)} on the ball at {c.t}, with {c.s(p)} covering {behind}, between "
                f"the ball and the goal.")
    why = c.by_band('The opponent on the ball had someone in front and someone behind: no easy way through.',
                    'The player on the ball had pressure in front and cover behind: no easy way forward.',
                    'With the second defender set behind, a dribble past the presser would have met the cover.')
    assessment = c.soft('Well done: pressure and cover in the right order.',
                        'This looks like good pressing: pressure and cover in the right order.',
                        'This may have been good pressing: pressure and cover in the right order.')
    return finding, what, why, assessment


def _w_double(c):
    m, h, p = c.m, c.head, c.para
    a, b = c.pid('focus', 0), c.pid('focus', 1)
    free = c.pid('opponents', 1)
    pair_h = h.pair(a, b, c.funcs[0], start=True)
    carrier_h = c.o(h)
    free_h = h(free, 'free player')
    finding = c.soft(f'{pair_h} both pressed {carrier_h} and left {free_h} free.',
                     f'{pair_h} both pressed {carrier_h}, which appears to have left {free_h} free.',
                     f'{pair_h} both pressed {carrier_h}, which may have left {free_h} free.')
    what = (f"At {c.t}, {p.pair(a, b, c.funcs[0])} both went to {c.o(p)}, who had the ball, while {p(free, 'free player')} "
            f"stood free nearby with an open passing line.")
    why = f"One pass to {p(free, 'free player')} would have taken both pressers out of the game."
    assessment = c.soft('The pressure was right; the second player was needed as cover, not as a second presser.',
                        'The pressure was right; the second player looks to have been needed as cover, not as a second presser.',
                        'The pressure was right; the second player may have been more useful as cover than as a second presser.')
    return finding, what, why, assessment


def _w_press_alone(c):
    m, h, p = c.m, c.head, c.para
    fb_h, opp_h = c.f(h, start=True), c.o(h)
    finding = c.soft(f'{fb_h} pressed {opp_h} with nobody covering behind.',
                     f'{fb_h} pressed {opp_h}, apparently with nobody covering behind.',
                     f'{fb_h} pressed {opp_h}, possibly with nobody covering behind.')
    what = f"At {c.t}, {c.f(p)} pressed {c.o(p)}, who had the ball, with nobody behind them on the way to goal."
    why = f'If {c.o(p)} had got past the presser, the way to goal was open.'
    assessment = c.soft('The pressure itself was right; the cover behind it was missing.',
                        'The pressure itself was right; the cover behind it seems to have been missing.',
                        'The pressure itself was right; the cover behind it may have been missing.')
    return finding, what, why, assessment


def _w_recovery(c):
    m, h, p = c.m, c.head, c.para
    lead = c.soft('Good recovery', 'Looks like a good recovery', 'Possibly a good recovery')
    pace = vc.pace(m.get('peakSpeed'))
    finding = f"{lead}: {c.f(h)} got back inside and goal-side of the ball straight after the loss."
    lost = clock(c.ep.get('t0', c.tk))
    team = p.team(c.team)
    if c.b == 'development':
        what = (f"Just after {team} lost the ball at {lost}, {c.f(p)} ran back towards goal and got between the ball and the "
                f"goal, in the middle.")
    else:
        what = (f"Just after {team} lost the ball at {lost}, {c.f(p)} made {vc.run(m.get('backM') or 0)} back towards "
                f"goal{' ' + pace if pace else ''} and finished goal-side of the ball, in the middle of the pitch.")
    why = c.by_band('Recovering between the ball and the goal, in the middle, protects the way to goal.',
                    'Recovering inside, goal-side of the ball, protects the most dangerous route to goal.',
                    'In transition the central lane is the most dangerous route to goal: the recovery run closed it first.')
    assessment = c.soft('Well done: the recovery run closed the central route.',
                        'This looks like a good recovery: it closed the central route.',
                        'This may have been a useful recovery: it closed the central route.')
    return finding, what, why, assessment


def _w_slow(c):
    m, h, p = c.m, c.head, c.para
    team = h.team(c.team)
    finding = c.soft(f'After losing the ball, {team} was slow to get players back goal-side of it.',
                     f'After losing the ball, {team} appears to have been slow to get players back goal-side of it.',
                     f'After losing the ball, {team} may have been slow to get players back goal-side of it.')
    n, g = m.get('opponentsAdvancing'), m.get('goalsideAtEnd')
    runners = f'{vc.count(int(n))} opponents' if n and c.lv >= 2 else 'opponents'
    what = (f"After {p.team(c.team)} lost the ball at {clock(c.ep.get('t0', c.tk))}, several players who were ahead of it "
            f"hardly moved back in the next few seconds, while {runners} ran forward.")
    if g is not None and c.lv >= 2:
        what += f" Afterwards only {vc.count(int(g), 'outfield player')} {'was' if int(g) == 1 else 'were'} goal-side of the ball."
    why = 'Players left ahead of the ball cannot defend the space the opponents run into.'
    assessment = 'Worth a look: the tracking shows where players went, not why they stayed.'
    return finding, what, why, assessment


def _w_run(c):
    m, h, p = c.m, c.head, c.para
    lead = c.soft('Good movement', 'Looks like useful movement', 'Possibly useful movement')
    if c.kind == 'run_in_behind':
        runner = c.f(h)
        finding = f"{lead}: {runner} ran in behind {h.team(c.other)}'s defence."
        what = (f"At {c.t}, {c.f(p)} made {vc.run(m.get('runM') or 0)} forward and got in behind "
                f"{p.team(c.other)}'s last defender.")
        why = c.by_band('Running in behind the defenders gives the player on the ball a pass forward.',
                        'Runs in behind stretch the back line and give the player on the ball a forward option.',
                        'Depth runs pin the back line and stretch it, opening space in front of it.')
    else:
        runner, marker = c.f(h), c.o(h)
        finding = f"{lead}: {runner} got away from {marker}."
        end = m.get('separationEndM')
        clear = 'well clear of them' if end is not None and end >= 10 else 'a few metres clear of them'
        what = f"At {c.t}, {c.f(p)} was tightly marked by {c.o(p)}, then moved away and ended up {clear}."
        why = c.by_band('Getting away from a marker makes you free for a pass.',
                        'Getting away from a marker turns a team-mate into a real option.',
                        'Separation from the marker created a receiving option.')
    if m.get('laneOpen'):
        what += ' From where the ball was, the passing line to them was open.'
    limit = 'whether the pass was on cannot be seen from the tracking'
    assessment = c.soft('Well done: the movement created an option. Whether the pass was on depends on things the camera '
                        'cannot show.',
                        f'This looks like useful movement: it created an option, though {limit}.',
                        f'This may have been useful movement: it created an option, though {limit}.')
    return finding, what, why, assessment


def _w_support(c):
    m, h, p = c.m, c.head, c.para
    lead = _praise(c, 'support')
    mover_h, carrier_h = c.f(h), c.s(h)
    finding = f'{lead}: {mover_h} moved to give {carrier_h} an angle under pressure.'
    carrier = c.s(p)
    what = f"At {c.t}, with {carrier} under pressure, {c.f(p)} moved into an open passing line, close enough for a pass."
    why = c.by_band('A team-mate with the ball and a defender on them needs a close, free option.',
                    'A player under pressure with a close, open option can keep the ball.',
                    'A pressed carrier with a close, open angle can play out of the pressure.')
    assessment = c.soft('Well done: the passing angle appeared when it was needed.',
                        'This looks like good support: the passing angle appeared when it was needed.',
                        'This may have been good support: the passing angle appeared when it was needed.')
    return finding, what, why, assessment


def _w_isolated(c):
    m, h, p = c.m, c.head, c.para
    n = m.get('optionsNear')
    none = n is None or n == 0
    tail_h = 'no easy pass nearby' if none else 'only one passing option nearby'
    fb_h = c.f(h, start=True)
    finding = c.soft(f'{fb_h} was under pressure with {tail_h}.', f'{fb_h} was under pressure with {tail_h}.',
                     f'{fb_h} may have been left under pressure with {tail_h}.')
    if c.lv <= 1:
        options = 'no easy pass nearby' if none else 'only one easy pass nearby'
    else:
        options = 'no open passing option within reach' if none else 'only one open passing option within reach'
    what = f"At {c.t}, {c.f(p)} had {c.o(p)} close to them and {options}."
    why = 'Without an angle, the player on the ball has to beat the opponent or play long.'
    assessment = 'Worth a review: sometimes a long pass is the plan, sometimes the support was late.'
    return finding, what, why, assessment


WRITERS = {'rotated_to_cover': _w_full_back, 'covered_advance': _w_full_back, 'exposed_channel': _w_exposed,
           'stepped_out_open': _w_stepped_out, 'stepped_out_covered': _w_stepped_out, 'gap_attacker': _w_gap,
           'dropped_off': _w_dropped, 'stepped_up_together': _w_step_up, 'free_between_lines': _w_between,
           'press_and_cover': _w_press_cover, 'double_press_free': _w_double, 'press_no_cover': _w_press_alone,
           'recovery_run': _w_recovery, 'slow_reorganisation': _w_slow, 'run_in_behind': _w_run,
           'created_separation': _w_run, 'offered_support': _w_support, 'carrier_isolated': _w_isolated}


# ---------------------------------------------------------------- the numbers behind the words
def _m(v):
    return None if v is None else f'{abs(float(v)):.0f} m'


def _s(v):
    return None if v is None else f'{float(v):.1f} s'


def _facts(*parts):
    """'A; b; c.' of the parts that have a value, or None."""
    parts = [x for x in parts if x]
    return (cap('; '.join(parts))+'.') if parts else None


def _if(value, text):
    return text if value is not None else None


def details(ep, suggestion=None, alternatives=()):
    """Short lines with the numbers behind a moment's words (distances, times, counts, the share of the area in view)
    and the suggestion's reach: what the prose says in words, for a coach who wants the figures."""
    m, kind = ep.get('measures') or {}, ep['kind']
    g = m.get
    side = g('side') or 'their side'
    out = []
    if kind in ('rotated_to_cover', 'covered_advance'):
        moved = g('covererClosedM')
        cover = _if(g('teammateToSpaceM'), f"the covering player {_m(g('teammateToSpaceM'))} from the space behind")
        if cover and moved is not None and moved > 0:
            cover += f', after moving {_m(moved)} towards it'
        out.append(_facts(_if(g('advanceM'), f"full back {_m(g('advanceM'))} higher than the centre-backs on the {side}"),
                          cover, _if(g('opponentToSpaceM'), f"nearest opponent {_m(g('opponentToSpaceM'))} from it")))
        if g('coveredS') is not None:
            out.append(f"Covered for {_s(g('coveredS'))}.")
    elif kind == 'exposed_channel':
        out.append(_facts(_if(g('advanceM'), f"full back {_m(g('advanceM'))} higher than the centre-backs on the {side}"),
                          _if(g('opponentToSpaceM'), f"nearest opponent {_m(g('opponentToSpaceM'))} from the space behind"),
                          _if(g('timeMarginS'), f"about {_s(g('timeMarginS'))} ahead of any team-mate"),
                          _if(g('teammateToSpaceM'), f"nearest team-mate {_m(g('teammateToSpaceM'))} from it")))
        if g('exposedS') is not None:
            out.append(f"Open for {_s(g('exposedS'))}.")
    elif kind in ('stepped_out_open', 'stepped_out_covered'):
        out.append(_facts(_if(g('stepM'), f"stepped {_m(g('stepM'))} out of the line"),
                          _if(g('fillM'), f"nearest team-mate {_m(g('fillM'))} from the space left"),
                          _if(g('opponentToPointM'), f"nearest opponent {_m(g('opponentToPointM'))} from it"),
                          _if(g('ballToPointM'), f"the ball {_m(g('ballToPointM'))} away")))
    elif kind == 'gap_attacker':
        out.append(_facts(_if(g('gapM'), f"defenders {_m(g('gapM'))} apart"),
                          _if(g('opponentToGapM'), f"the attacker unmarked, {_m(g('opponentToGapM'))} from the middle of the gap"),
                          _if(g('ballToPointM'), f"the ball {_m(g('ballToPointM'))} away")))
    elif kind == 'dropped_off':
        out.append(_facts(_if(g('dropM'), f"{_m(g('dropM'))} deeper than the rest of the back line"),
                          'the runner unmarked between them and the line',
                          _if(g('ballToPointM'), f"the ball {_m(g('ballToPointM'))} away")))
    elif kind == 'stepped_up_together':
        who = f"{g('defenders')} defenders" if g('defenders') is not None else 'the defenders'
        out.append(_facts(_if(g('riseM'), f"{who} moved up {_m(g('riseM'))} together and stayed level"),
                          f"the line from {_m(g('lineBeforeM'))} to {_m(g('lineDepthM'))} from their own goal"
                          if g('lineBeforeM') is not None and g('lineDepthM') is not None else None))
    elif kind == 'free_between_lines':
        out.append(_facts(_if(g('freeM'), f"opponent {_m(g('freeM'))} from the nearest player"),
                          _if(g('linesGapM'), f"the lines {_m(g('linesGapM'))} apart"),
                          _if(g('lineDepthM'), f"the back line {_m(g('lineDepthM'))} from their own goal")))
    elif kind in ('press_and_cover', 'double_press_free', 'press_no_cover'):
        free = g('freeOptions')
        cover = _if(g('coverDistanceM'), f"the cover {_m(g('coverDistanceM'))} from the ball, goal-side")
        if cover is None and kind == 'press_no_cover':
            cover = 'no team-mate goal-side close behind'
        out.append(_facts(_if(g('pressDistanceM'), f"presser {_m(g('pressDistanceM'))} from the ball carrier"), cover,
                          f"{free} opponent{'s' if free != 1 else ''} free with an open passing line" if free else None,
                          _if(g('carrierDepthM'), f"the ball {_m(g('carrierDepthM'))} from their own goal")))
    elif kind == 'recovery_run':
        out.append(_facts(_if(g('backM'), f"ran {_m(g('backM'))} back towards goal"),
                          _if(g('sprintS'), f"{_s(g('sprintS'))} of it at sprinting speed"),
                          _if(g('peakSpeed'), f"top speed {float(g('peakSpeed') or 0):.1f} m/s"),
                          _if(g('goalsideAtEnd'), f"{g('goalsideAtEnd')} outfield players goal-side of the ball at the end")))
    elif kind == 'slow_reorganisation':
        out.append(_facts(_if(g('aheadOfBall'), f"{g('aheadOfBall')} players ahead of the ball at the loss"),
                          _if(g('opponentsAdvancing'), f"{g('opponentsAdvancing')} opponents ran forward"),
                          _if(g('goalsideAtEnd'), f"{g('goalsideAtEnd')} outfield players goal-side of the ball afterwards")))
    elif kind in ('run_in_behind', 'created_separation'):
        lane = g('laneOpen')
        out.append(_facts(f"ran {_m(g('runM'))} in {_s(g('runS'))}" if g('runM') is not None and g('runS') is not None else None,
                          _if(g('beyondLastM'), f"finished {_m(g('beyondLastM'))} beyond the last defender")
                          if kind == 'run_in_behind' else None,
                          f"marker {_m(g('separationStartM'))} away at the start, {_m(g('separationEndM'))} at the end"
                          if kind == 'created_separation' and g('separationStartM') is not None else None,
                          'passing line open' if lane else 'passing line blocked' if lane is False else
                          'the ball not seen at the end'))
    elif kind == 'offered_support':
        out.append(_facts(_if(g('movedM'), f"moved {_m(g('movedM'))} into an open passing line"),
                          'the ball carrier under pressure'))
    elif kind == 'carrier_isolated':
        n = g('optionsNear')
        out.append(_facts(_if(n, f"{n} open passing option{'s' if n != 1 else ''} within 20 m"), 'an opponent within 3 m',
                          _if(g('carrierDepthM'), f"the ball {_m(g('carrierDepthM'))} from their own goal")))
    out.append(_facts(_if(g('durationS'), f"seen for {_s(g('durationS'))}"),
                      _if(g('viewShare'), f"{float(g('viewShare') or 0)*100:.0f}% of the area in view")))
    for k, opt in enumerate([suggestion]+list(alternatives or [])):
        if not opt:
            continue
        lead = 'Suggested move' if k == 0 else 'Alternative'
        out.append(_facts(f"{lead}: about {_s(opt['reachS'])} to reach the green area" if opt.get('reachS') is not None else lead,
                          _if(opt.get('budgetS'), f"{_s(opt.get('budgetS'))} available"),
                          'assumes everyone else stayed where they were'))
    return [x for x in out if x]


# ---------------------------------------------------------------- the moment's words
def reliability_text(ep):
    """How clear the video was and how sure the reading of it is, in plain words, ending with what that means for the
    coach ('treat this as likely rather than certain'); that who had the ball is PitchIQ's estimate is said here, once."""
    obs = ep.get('reliability') or 'medium'
    reasons = [r for r in ep.get('reasons') or [] if r in REASON_WORDS]
    seen = [r for r in reasons if r.startswith(OBSERVATION_REASONS)]
    reading = [r for r in reasons if not r.startswith(OBSERVATION_REASONS)]
    words_seen = list(dict.fromkeys(REASON_WORDS[r] for r in seen))[:2]     # calibration / position say the same thing
    words_read = list(dict.fromkeys(REASON_WORDS[r] for r in reading))[:2]
    sure = sureness(ep)
    if sure != 'clear' and not words_read and obs == 'high':
        if ep.get('kind') == 'exposed_channel':
            # wide_cover: own ball (the space matters only if the ball is lost), else a narrow race to the space
            limit = ('the space only mattered if the ball was lost' if (ep.get('phase') or {}).get('state') == 'own'
                     else 'the opponent would only just have got there first')
        else:
            limit = KIND_LIMITS.get(ep.get('kind'), 'the context was not fully clear')
        words_read = [limit]
    if obs == 'high':
        text = 'Everyone involved was clearly visible on the video'+(', but '+join(words_read) if words_read else '')
    else:
        text = 'On the video, '+(join(words_seen+words_read) if (words_seen or words_read) else 'some players were hard to see')
    text += {'clear': '.', 'plausible': ', so treat this as likely rather than certain.',
             'uncertain': ', so treat this as possible rather than certain.'}[sure]
    if (ep.get('phase') or {}).get('state') in ('own', 'opp'):
        text += " Who had the ball is PitchIQ's estimate from the tracking."
    return text


def _suggestion_text(c, opt):
    """One suggested move in words, its players named as a fresh paragraph names them."""
    para = _Para(c.names, c.tk)
    fb = c.pid('focus')
    free = c.pid('opponents', 1) if c.pid('opponents', 1) is not None else c.pid('opponents')
    people = {'mover': (opt['mover'], c.funcs[0] if opt['mover'] == fb else 'team-mate'), 'fb': (fb, c.funcs[0]),
              'opp': (c.pid('opponents'), c.funcs[2]), 'free': (free, 'free player')}
    return cap(para.fill(SUGGEST.get(opt['label'], '{mover} could have moved into the green area.'), people))


def moment_text(ep, names, level, suggestion=None, alternatives=()):
    """{'title', 'finding', 'what', 'why', 'assessment', 'suggestion', 'alternatives', 'pointer', 'reliability', 'after',
    'details'} of one moment (ep: an episode with person indices; names: a Names; level 1-7)."""
    kind = ep['kind']
    c = _Moment(ep, names, level)
    out = {'title': TITLES.get(kind, kind.replace('_', ' ').capitalize())}
    writer = WRITERS.get(kind)
    if writer:
        finding, what, why, assessment = writer(c)
    else:
        finding, what, why, assessment = out['title']+'.', f'See the video at {c.t}.', '', ''
    out.update(finding=finding, what=what, why=why, assessment=assessment)
    out['pointer'] = POINTERS.get(kind, {}).get(c.b, '')
    out['suggestion'] = _suggestion_text(c, suggestion) if suggestion else None
    out['alternatives'] = [_suggestion_text(c, a) for a in alternatives]
    out['reliability'] = reliability_text(ep)
    # the after sentence closes the paragraph: its players as the paragraph names them by then (the opponents first:
    # most 'after' sentences are about them)
    p, players = c.para, ep.get('players') or {}
    o = [p(pid, c.funcs[2] if k == 0 or kind != 'double_press_free' else 'free player')
         for k, pid in enumerate(players.get('opponents') or [])]
    f = [p(pid, c.funcs[0]) for pid in players.get('focus') or []]
    s = [p(pid, c.funcs[1]) for pid in players.get('support') or []]
    out['after'] = after_text(kind, ep.get('outcome') or {}, f, s, o, c.lv,
                              teams=(names.team_name(c.team), names.team_name(c.other)))
    out['details'] = details(ep, suggestion, alternatives)
    return out


def after_text(kind, outc, f, s, o, level, teams=None):
    """What happened in the seconds after (the possession record and the tracked ball), one sentence or None: f, s, o
    are the focus, support and opponents as the paragraph names them by then; teams the team's and the opponents'
    names. It never changes the reading of the decision: a good decision can end badly and a poor one go unpunished."""
    team, other_team = teams or ('the team', 'the opponents')
    opp = o[0] if o else 'the opponent'
    if kind == 'exposed_channel' and outc.get('opponentReachedSpace') is not None:
        return (f'A few seconds later {opp} did get into that space.' if outc['opponentReachedSpace']
                else 'Nothing came of it this time, but the space was there to be used.')
    if kind in ('free_between_lines', 'gap_attacker', 'dropped_off') and outc.get('opponentReceived') is not None:
        return (f'Within a few seconds the ball did reach {opp}.' if outc['opponentReceived']
                else f'The ball did not reach {opp} this time, but the space was there.')
    if kind == 'double_press_free' and outc.get('opponentReceived') is not None:
        free = o[1] if len(o) > 1 else 'the free player'
        return f'The ball did go to {free}.' if outc['opponentReceived'] else f'The ball did not go to {free} this time.'
    if kind in ('press_and_cover', 'press_no_cover', 'stepped_out_covered', 'stepped_out_open') and outc.get('wonBack') is not None:
        return f'{cap(team)} won the ball back within a few seconds.' if outc['wonBack'] else f'{cap(other_team)} kept the ball.'
    if kind in ('offered_support', 'run_in_behind', 'created_separation') and outc.get('received') is not None:
        who = f[0] if f else 'the player'
        return f'The ball reached {who} within a few seconds.' if outc['received'] else f'The ball did not go to {who} this time.'
    if kind == 'carrier_isolated' and outc.get('lost') is not None:
        return f'{cap(team)} lost the ball within a few seconds.' if outc['lost'] else f'{cap(team)} kept the ball.'
    if kind in ('rotated_to_cover', 'covered_advance') and outc.get('lost') is not None:
        return (f'{cap(team)} lost the ball soon after, with the cover already in place.' if outc['lost']
                else f'{cap(team)} kept the ball.')
    return None


def pattern_text(kind, team_word, count, halves, level):
    """(title, text) of a repeated pattern: how often it happened, in words (level 1: 'several times', no count)."""
    title = PATTERN_TITLES.get(kind, kind)
    first, second = halves
    if int(level) <= 1:
        return title, 'This happened several times in the match.'
    text = f'{cap(times(count))} in the match'
    if first and second:
        text += f', {times(first)} in the first half and {times(second)} in the second'
    elif first or second:
        text += f", all in the {'first' if first else 'second'} half"
    return title, text+'.'
