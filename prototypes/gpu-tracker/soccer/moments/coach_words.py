"""Coaching Intelligence V5: the words of the action moments (detectors offball, pressing, ballwin, transition).

Every moment reads as one coach explaining a clip, in the order the V5 spec asks for:
    positive     what the player did -> why it was good -> what happened next -> what to keep doing
    improvement  what happened -> why it was a problem -> what could have been better -> how to practise it
The fields are the V2 moment's (finding, what, why, after, assessment, pointer, details, reliability), so the page and
the report stay one structure: 'what' + 'why' + 'after' + 'assessment' read as one paragraph, the pointer is the
practical point, the numbers are only in 'details'.

Players are named through voice.py (a confident role, a confirmed roster number, a line, or 'a Team A player'; never an
unconfirmed number) and named again more briefly in the same paragraph. Decision and outcome are kept apart
(decision['class']): a good run the ball never came to is still a good run ('The idea was right, even though the pass
didn't arrive'), a press that did not win the ball but stopped the forward pass did its job, and a turnover that
followed a press is never said to have been caused by it ('the pressure was on when ...'). What the tracking cannot
show (a tackle, the passer's view, intent) is never claimed; where it matters the words say so.
"""
from . import language as lg
from . import voice as vc

KINDS = {'run_found', 'run_unrewarded', 'run_not_found', 'support_found', 'support_unused', 'press_won',
         'press_forced_back', 'press_delayed', 'press_exposed', 'press_overcommit', 'interception', 'tackle_won',
         'recovery_sprint', 'slow_recovery', 'quick_attack', 'lost_again'}

POINTERS = {
    'run_found': {'development': 'Keep running into space when a team-mate has the ball, and keep passing to the runner.',
                  'intermediate': 'Keep timing the run for when the passer can look up, and play the ball into the runner\'s path.',
                  'advanced': 'Keep attacking the space behind on the blind side, with the pass played as the runner sets off.'},
    'run_unrewarded': {'development': 'Keep looking for space when a team-mate has the ball, even if the pass does not always come.',
                       'intermediate': 'Keep making these runs: time them for when the player on the ball has time to look up.',
                       'advanced': 'Keep attacking the space behind or between defenders; time the run to the passer\'s first touch.'},
    'run_not_found': {'development': 'Look up before you pass: a team-mate running forward may be free.',
                      'intermediate': 'Practise spotting forward runs early: look up before receiving and play the runner when the lane opens.',
                      'advanced': 'Scan before receiving so a forward run can be played on the first touch, before the lane closes.'},
    'support_found': {'development': 'When a team-mate is under pressure, move to give them an easy pass.',
                      'intermediate': 'Keep giving the player under pressure an angle: close enough for a pass and not behind an opponent.',
                      'advanced': 'Keep offering the angle early, before the pressure arrives, so the ball can move on first time.'},
    'support_unused': {'development': 'Under pressure, look for the free team-mate and pass early.',
                       'intermediate': 'Practise decisions under pressure: scan before receiving and use the free team-mate early.',
                       'advanced': 'Under pressure, release the ball early to the free player; the dribble out is the last option.'},
    'press_won': {'development': 'Keep closing down the player with the ball, with a team-mate ready to help.',
                  'intermediate': 'Keep pressing as a pair: one goes to the ball, the next player covers the nearest pass.',
                  'advanced': 'Keep pressing on the trigger together, with the cover cutting off the next pass.'},
    'press_forced_back': {'development': 'Keep closing down quickly so the player with the ball cannot go forward.',
                          'intermediate': 'Keep pressing to stop the forward pass: curve the run to cut off the way forward.',
                          'advanced': 'Press with a curved run that shuts the forward lane and forces play back.'},
    'press_delayed': {'development': 'If you cannot win the ball, stay in front of the player and slow them down.',
                      'intermediate': 'When you cannot win it, delay: stay goal-side and on your feet while team-mates get back.',
                      'advanced': 'Delay and show the carrier away from goal until the team is back in its shape.'},
    'press_exposed': {'development': 'When one player goes to the ball, a team-mate stays close behind to help.',
                      'intermediate': 'Work on pressure and cover: the first player presses, the nearest team-mate covers the space behind.',
                      'advanced': 'Press only with the cover behind set; otherwise hold and delay.'},
    'press_overcommit': {'development': 'Only one player goes to the ball; the others mark someone.',
                         'intermediate': 'One presses, one covers: the second player cuts off the nearest pass instead of joining the press.',
                         'advanced': 'Second player: screen the free receiver rather than double the ball.'},
    'interception': {'development': 'Watch where the ball is going and step in when you can get there first.',
                     'intermediate': 'Keep reading the passer\'s options and step into the passing line when you can get there first.',
                     'advanced': 'Keep anticipating the pass from the passer\'s body shape and step in front of the receiver.'},
    'tackle_won': {'development': 'Keep closing the player down and win the ball when they lose control.',
                   'intermediate': 'Keep pressing quickly and pick the moment the carrier takes a heavy touch.',
                   'advanced': 'Keep timing the challenge to the carrier\'s touch, staying on your feet.'},
    'recovery_sprint': {'development': 'When the ball is lost, run back towards your own goal straight away.',
                        'intermediate': 'Keep reacting the moment the ball is lost: sprint back goal-side and protect the middle.',
                        'advanced': 'Keep the immediate recovery run; aim for the goal-side lane the attack wants to use.'},
    'slow_recovery': {'development': 'When the ball is lost, everyone runs back to help.',
                      'intermediate': 'Practise the reaction to losing the ball: the nearest press, the rest sprint back goal-side.',
                      'advanced': 'Work on the defensive transition: counter-press near the ball, recover goal-side away from it.'},
    'quick_attack': {'development': 'When you win the ball, look forward straight away.',
                     'intermediate': 'Keep looking forward the moment the ball is won: the opponents are most open right then.',
                     'advanced': 'Keep attacking the transition: the first pass forward before the opponents recover their shape.'},
    'lost_again': {'development': 'After winning the ball, pass it to a free team-mate.',
                   'intermediate': 'After winning the ball, make the first pass a safe one to a free team-mate.',
                   'advanced': 'Secure the first pass after a regain unless the forward pass is clearly on.'},
}
PASS_POINTERS = {'development': 'Pass into the space in front of a running team-mate, softly enough for them to reach it.',
                 'intermediate': "Play the ball into the runner's path, weighted so they take it in their stride.",
                 'advanced': "Through-ball weight: the ball should die into the runner's stride, before the keeper or the cover can get to it."}
SET_PIECE_WORDS = {'CORNER_KICK': 'corner', 'FREE_KICK': 'free kick', 'THROW_IN': 'throw-in'}   # counter.SET_PIECE_WORDS
TITLE_BY_FEATURE = (('between', 'Run between two defenders'), ('behind', 'Run in behind the defence'),
                    ('overlap', 'Overlapping run'), ('underlap', 'Run inside the ball carrier'),
                    ('betweenLines', 'Run into space between the lines'), ('option', 'Run that opened a passing option'))
TITLES_EXTRA = {'press_won': ('Pressed and won the ball back', 'Coordinated press won the ball back')}
TITLES = {'run_not_found': 'A forward run that was not found', 'support_found': 'Moved to help a team-mate under pressure',
          'support_unused': 'Lost the ball with a team-mate free', 'press_forced_back': 'Pressure that forced the ball back',
          'press_delayed': 'Slowed the attack down', 'press_exposed': 'Pressed with nobody covering',
          'press_overcommit': 'Two players pressing one', 'interception': 'Read the pass and cut it out',
          'tackle_won': 'Won the ball from the carrier', 'recovery_sprint': 'Sprinted back after losing the ball',
          'slow_recovery': 'Slow to get back after losing the ball', 'quick_attack': 'Quick attack after winning the ball',
          'lost_again': 'Gave the ball straight back'}
PATTERN_TITLES = {'run_found': 'Runs found by a pass', 'run_unrewarded': 'Good runs the ball did not reach',
                  'run_not_found': 'Forward runs not found', 'support_found': 'Support for a team-mate under pressure',
                  'support_unused': 'Ball lost with support available', 'press_won': 'Pressing that won the ball back',
                  'press_forced_back': 'Pressure that stopped forward passes', 'press_delayed': 'Delaying attacks',
                  'press_exposed': 'Pressing without cover', 'press_overcommit': 'Two players pressing one',
                  'interception': 'Reading passes and cutting them out', 'tackle_won': 'Winning the ball from the carrier',
                  'recovery_sprint': 'Recovery runs after losing the ball', 'slow_recovery': 'Slow reactions after losing the ball',
                  'quick_attack': 'Quick attacks after winning the ball', 'lost_again': 'Giving the ball straight back'}
PATTERN_TEXT = {
    'run_found': '{team}\'s players made runs that a team-mate found with a pass.',
    'run_unrewarded': '{team}\'s players kept making useful runs into space, even when the pass did not arrive.',
    'run_not_found': 'Good forward runs were on, but the ball went elsewhere.',
    'support_found': 'Players moved to help a team-mate under pressure, and the ball went to them.',
    'support_unused': 'The ball was lost under pressure while a team-mate had moved into space to help.',
    'press_won': '{team} pressed together and won the ball back.',
    'press_forced_back': '{team}\'s pressure stopped the opponents playing forward.',
    'press_delayed': '{team} slowed attacks down while team-mates got back.',
    'press_exposed': 'Players went to press without a team-mate covering behind, and the opponents played past.',
    'press_overcommit': 'Two players went to the same opponent, leaving a free player.',
    'interception': '{team} read passes and stepped in to cut them out.',
    'tackle_won': '{team} closed carriers down and came away with the ball.',
    'recovery_sprint': 'Players sprinted back goal-side straight after losing the ball.',
    'slow_recovery': 'After losing the ball, players were slow to get back while the opponents attacked.',
    'quick_attack': '{team} attacked quickly after winning the ball.',
    'lost_again': '{team} gave the ball straight back after winning it.',
}
SUMMARY_GOOD = {'run_found': 'combining runs and passes', 'run_unrewarded': 'making runs into space, even when the pass did not come',
                'support_found': 'helping team-mates under pressure', 'press_won': 'pressing together to win the ball back',
                'press_forced_back': 'pressing to stop the forward pass', 'press_delayed': 'slowing attacks while team-mates got back',
                'interception': 'reading passes and cutting them out', 'tackle_won': 'winning the ball from the carrier',
                'recovery_sprint': 'sprinting back after losing the ball', 'quick_attack': 'attacking quickly after winning the ball'}
SUMMARY_WORK = {'run_not_found': 'spotting forward runs earlier', 'support_unused': 'using the free team-mate under pressure',
                'press_exposed': 'covering behind the player who presses', 'press_overcommit': 'one player pressing, one covering',
                'slow_recovery': 'reacting faster after losing the ball', 'lost_again': 'keeping the ball after winning it'}
LIMITS = {'run_not_found':"the passer's view and the pressure from behind them can't be seen in the tracking",
          'support_unused': "whether the player on the ball could see the free team-mate can't be seen in the tracking",
          'press_forced_back': 'the tracking shows the ball going back, not why',
          'press_delayed': 'the tracking shows the attack slowing, not why',
          'slow_recovery': 'the tracking shows where players went, not why',
          'lost_again': "whether the player on the ball could see the free team-mate can't be seen in the tracking",
          'press_overcommit': 'the tracking shows where players went, not why'}


class _W:
    """One moment being worded: its facts, its paragraph's mentions, the level band."""

    def __init__(self, ep, names, level):
        self.ep, self.names, self.level = ep, names, level
        self.band = lg.band(level)
        self.team = ep['team']
        self.other = 'B' if self.team == 'A' else 'A'
        self.T, self.O = names.team_name(self.team), names.team_name(self.other)
        self.t = float(ep['tKey'])
        self.clock = lg.clock(self.t)
        self.f = ep.get('facts') or {}
        self.para = names.mentions(self.t)

    def pid(self, ref):
        if not ref:
            return None
        g, i = ref
        group = (self.ep.get('players') or {}).get(g) or []
        return group[i] if 0 <= i < len(group) else None

    def who(self, key, func=None, start=False, para=None):  # noqa: D401
        """The person of facts[key], named as `para` (default: the moment's paragraph) names them by now."""
        p = self.pid(self.f.get(key))
        para = para if para is not None else self.para
        if p is None:
            text = f'a {self.T} player' if key not in ('carrier', 'loser') or self.ep['kind'] not in (
                'press_won', 'press_forced_back', 'press_delayed', 'press_exposed', 'press_overcommit') else f'the {self.O} player on the ball'
            return vc.cap(text) if start else text
        return para(p, func=func, start=start)

    def at(self, key):
        v = self.f.get(key)
        return lg.clock(v) if v is not None else self.clock

    def band_pick(self, development, intermediate, advanced=None):
        return {'development': development, 'intermediate': intermediate}.get(self.band, advanced or intermediate)

    def fresh(self):
        return self.names.mentions(self.t)


# ---------------------------------------------------------------- runs
SHORT_WHERE = (('between', 'between two defenders'), ('behind', 'in behind the defence'),
               ('betweenLines', 'between the lines'), ('option', 'ahead of the ball'))


def _where(w):
    feats = w.f.get('features') or []
    if 'between' in feats:
        return f"between two of {w.O}'s defenders"
    if 'behind' in feats:
        return f"in behind {w.O}'s back line"
    if w.f.get('overlap') == 'overlap':
        return 'round the outside of the team-mate on the ball'
    if w.f.get('overlap') == 'underlap':
        return 'inside the team-mate on the ball'
    if 'betweenLines' in feats:
        return f"into the space between {w.O}'s midfield and defence"
    if w.f.get('direction') == 'back':
        return 'back towards the ball into an open passing lane'
    return 'into an open passing lane ahead of the ball'


def _w_run_pass(w, pa, where, one):
    """A good run and the pass played into it that did not reach the runner (offball.py, passing.attempt): into the
    space ahead of them and too hard (the right pass, the weight off), or cut out; and where the pass should have gone
    (facts['option'], passing.best_target) when that was somewhere else."""
    opt = w.f.get('option') if isinstance(w.f.get('option'), dict) else {}
    right = pa.get('right')
    feet_by = w.who('feetBy', 'defender') if w.f.get('feetBy') else None
    by = w.who('by', 'opponent') if w.f.get('by') else None
    runner, passer = w.who('runner', 'runner'), w.who('carrier', 'passer')
    if pa.get('outcome') == 'overhit' and pa.get('aim') == 'space':
        hard = 'just a touch too hard' if pa.get('touch') else 'too hard'
        # 'the right pass' only when the best target (passing.best_target) was a ball into the space too: otherwise the
        # model found no safe target (right None) or a better one at the feet (right False), and the words stay neutral
        finding = (f"{w.who('runner', 'runner', True, one)} ran {where} and {w.who('carrier', 'passer', para=one)} "
                   + ('made the right pass, into the space ahead of them' if right else
                      'played the ball into the space ahead of them') + f"; it was {hard}.")
        what = (f"At {w.clock}, {runner} ran {where}. {vc.cap(passer)} played the ball into the space ahead of them"
                + (f" rather than to their feet, where {feet_by} could have cut it out" if feet_by and right else '')
                + f". The ball ran on ahead of {runner}" + (f" and {by} got to it first." if by else '.'))
        if right:
            why = w.band_pick('A pass into the space in front of a running team-mate is the right pass.',
                              "Passing into the space ahead of the runner, not to their feet, is what puts a runner through: "
                              "the idea was right.",
                              "The through ball into the runner's path was the right option; only the weight was off.")
            assessment = 'The right run and the right pass: only the weight was off. A touch softer and the runner is through.'
        elif right is False:
            why = 'A ball into the space can put a runner through, but here a pass to their feet was the safer option.'
            assessment = 'A good run. The pass into the space was a touch too hard; a pass to their feet was also on.'
        else:
            why = w.band_pick('A pass into the space in front of a running team-mate can put them through.',
                              'A ball into the space ahead of the runner can put them through; this one ran a little too far.',
                              "A ball into the runner's path can beat the line; this one was weighted a little too far.")
            assessment = 'A good run, and the ball went into the space ahead of them: only the weight was off.'
        after = (f"{vc.cap(by)} got to the ball before {runner}." if by else f"The ball ran away from {runner}.")
        return finding, what, why, after, assessment
    if pa.get('outcome') == 'behind':
        # the ball went where the runner had been (passing.behind): the pass, not the run, is the point; the suggested
        # pass (facts['option']) shows where it should have gone
        ahead = opt.get('kind') == 'space'
        finding = (f"{w.who('runner', 'runner', True, one)} ran {where}, but {w.who('carrier', 'passer', para=one)}'s "
                   f"pass went behind them.")
        what = (f"At {w.clock}, {runner} ran {where}. {vc.cap(passer)} played the ball behind them, where they had been, so "
                f"they could not take it on the run" + (f", and {by} got to it first." if by else '.')
                + (' A pass into the space ahead of them was on.' if ahead else ''))
        why = w.band_pick('The run gave the player on the ball a forward pass; the pass needed to go in front of the runner.',
                          "The run created the forward option; the pass had to lead the runner, into the space they were "
                          "running into.",
                          "The run opened the line; the ball had to go into the runner's stride, not behind it.")
        after = (f"{vc.cap(by)} got to the ball." if by else f'{w.O} had the ball.')
        assessment = 'A good run; the pass went behind the runner. Lead the runner: pass into the space they are running into.'
        return finding, what, why, after, assessment
    # cut out
    into = 'into the space ahead of them' if pa.get('aim') == 'space' else 'to their feet'
    finding = (f"{w.who('runner', 'runner', True, one)} ran {where}; {w.who('carrier', 'passer', para=one)}'s pass {into} "
               f"was cut out" + (f" by {by}." if by else '.'))
    better = ''
    if pa.get('aim') == 'feet' and opt.get('kind') == 'space':
        better = ' A pass into the space ahead of the runner was on, where the defender could not reach it.'
    what = (f"At {w.clock}, {runner} ran {where} and {passer} played the ball {into}, but "
            + (f"{by} got to it first." if by else 'the other team got to it first.') + better)
    why = w.band_pick('The run gave the player on the ball a forward pass.',
                      'The run created the forward option; the pass did not get through.',
                      'The run opened the line; the pass into it was read.')
    after = f'{w.O} had the ball.'
    assessment = ('A good run. The pass to the feet was the one the defender could reach: the space ahead was the better ball.'
                  if better else 'A good run; the pass into it did not get through this time.')
    return finding, what, why, after, assessment


def _short_where(w):
    feats = w.f.get('features') or []
    return next((text for key, text in SHORT_WHERE if key in feats), 'in space')


def _run_title(ep):
    facts = ep.get('facts') or {}
    feats = set(facts.get('features') or [])
    if facts.get('direction') == 'back':
        return 'Dropped in to offer a passing option'
    tail = ''
    pa = facts.get('pass') if isinstance(facts.get('pass'), dict) else None
    if ep['kind'] == 'run_unrewarded' and pa:
        # the pass played into the run (passing.attempt)
        if pa.get('outcome') == 'overhit':
            tail = ', through ball a touch too hard' if pa.get('touch') and pa.get('aim') == 'space' else ', pass too hard'
        elif pa.get('outcome') == 'cut_out':
            tail = ', pass cut out'
        elif pa.get('outcome') == 'behind':
            tail = ', pass played behind them'
    for key, text in TITLE_BY_FEATURE:
        if key in feats or facts.get('overlap') == key:
            if ep['kind'] == 'run_found':
                if facts.get('freeAtReception') is False:
                    text = text.replace(' into space', '')       # marked as the ball arrived (audit CVP-07)
                return text.replace('Run ', 'Run and pass ', 1) if text.startswith('Run ') else text+', found by a pass'
            return text+tail
    return 'Run into space'+tail


def _w_run(w):
    kind = w.ep['kind']
    feats = w.f.get('features') or []
    where = _where(w)
    one = w.fresh()
    if kind == 'run_found':
        if w.f.get('freeAtReception') is False:
            where = where.replace('into the space between', 'between')   # marked as the ball arrived (audit CVP-07)
        finding = f"{w.who('runner', 'runner', True, one)} ran {where} and {w.who('carrier', 'passer', para=one)} found the run with a pass."
        what = f"At {w.clock}, {w.who('runner', 'runner')} spotted the space and ran {where}, and {w.who('carrier', 'passer')} played the ball into the run."
        why = w.band_pick(
            'The run gave the player on the ball a forward pass, and the pass used it.',
            'The run created the option and the pass arrived while the runner was still moving: the kind of combination that gets a team past a defence.',
            'Run and pass were timed together, so the ball beat the defenders before they could react to the run.')
        # 'in space' only with nobody within 3 m at the reception (audit CVP-07: said with a defender 1-2 m away)
        place = ('beyond ' + w.O + chr(39) + 's defence') if 'behind' in feats else \
            ('in space away from ' + w.O + chr(39) + 's defenders') if w.f.get('freeAtReception') else None
        after = f"{w.who('runner', 'runner', start=True)} {'took the ball ' + place if place else 'received the ball'}."
        return finding, what, why, after, 'A good decision from both the runner and the passer, and well executed.'
    pa = w.f.get('pass') if isinstance(w.f.get('pass'), dict) else None
    if kind == 'run_unrewarded' and pa and pa.get('outcome') in ('overhit', 'cut_out', 'behind'):
        return _w_run_pass(w, pa, where, one)
    if kind == 'run_unrewarded':
        if w.f.get('direction') == 'back':
            finding = f"{w.who('runner', 'runner', True, one)} dropped into an open lane to give the player on the ball an option."
        else:
            # 'option' only when the lane was open (audit COA-06: said of runs whose lane never opened)
            finding = (f"{w.who('runner', 'runner', True, one)} made a run {where}; the pass did not come"
                       f"{', but it was a good attacking option' if 'option' in feats else ''}.")
        if w.f.get('carrier'):
            what = f"At {w.clock}, with {w.who('carrier', 'ball carrier')} on the ball, {w.who('runner', 'runner')} recognised the space and ran {where}."
        else:
            what = f"At {w.clock}, {w.who('runner', 'runner')} recognised the space and ran {where}."
        if 'between' in feats:
            why = w.band_pick('Running between two defenders makes it hard for them to stop you.',
                              'Splitting two defenders gave the player on the ball a forward option and left the defenders to decide who went with the run.',
                              'Attacking the gap between two defenders forces a decision: track the run and open space behind, or let it go.')
        elif 'behind' in feats:
            why = w.band_pick('A run behind the defenders gives your team-mate a chance to pass forward.',
                              'A run in behind stretches the defence and gives the player on the ball a chance to play forward.',
                              'Running in behind pins the back line deep and opens space between the lines for team-mates.')
        elif w.f.get('overlap'):
            why = w.band_pick('Running past your team-mate gives them someone to pass to.',
                              'The overlap gave the player on the ball a second option and made the defender choose who to stop.',
                              'The overlap created a two-against-one on the side and pulled the defender out of position.')
        elif 'betweenLines' in feats:
            why = w.band_pick('Finding space between the opponents gives your team-mate an easy forward pass.',
                              'Finding space between the midfield and the defence gave the team a way to play forward.',
                              'Receiving between the lines lets the team turn and attack the back line directly.')
        elif w.f.get('direction') == 'back':
            why = 'Coming towards the ball into a free lane gave the player under pressure a way out.'
        else:
            why = w.band_pick('It gave your team-mate a forward pass.',
                              'The run opened a forward passing lane: it gave the player on the ball a real option.',
                              'The run opened a forward lane and moved a defender, creating an option to progress.')
        still = ', but the run was still a useful option' if 'option' in feats else ''
        if w.f.get('carrier'):
            after = f"{w.who('carrier', 'ball carrier', start=True)} played the ball elsewhere this time{still}."
        else:
            after = f'{w.T} played the ball elsewhere this time{still}.'
        return finding, what, why, after, "The idea was right, even though the pass didn't arrive."
    # run_not_found
    nxt = w.f.get('next')
    if nxt == 'lost':
        finding = (f"{w.who('runner', 'runner', True, one)} was free {_short_where(w)}, but the ball was not played to them "
                   f'and {w.T} lost it.')
    else:
        away = {'back': 'backwards', 'sideways': 'sideways'}.get(nxt, 'elsewhere')
        finding = f"{w.who('runner', 'runner', True, one)} was free {_short_where(w)}, but the ball went {away} instead."
    opt = w.f.get('option') if isinstance(w.f.get('option'), dict) else {}
    if opt.get('kind') == 'space':
        # the suggested pass goes ahead of the runner (passing.best_target), and the words say so
        what = (f"At {w.clock}, {w.who('runner', 'runner')} made a good run {where}. For a moment a pass from "
                f"{w.who('carrier', 'ball carrier')}, who had nobody close to them, into the space ahead of the runner looked on.")
    else:
        what = (f"At {w.clock}, {w.who('runner', 'runner')} made a good run {where}. For a moment the passing lane from "
                f"{w.who('carrier', 'ball carrier')}, who had nobody close to them, looked open.")
    instead = {'back': 'going back', 'sideways': 'playing it short and sideways', 'lost': 'losing the ball'}.get(nxt, 'the other choice')
    why = w.band_pick('A forward pass to the runner could have set up an attack.',
                      f'A forward pass into that run could have put the team through; {instead} gave the opponents time to recover.',
                      'The forward pass would have broken the line; the delay let the defence reset.')
    if nxt == 'back':
        after = f"{w.who('carrier', 'ball carrier', start=True)} played the ball back instead."
    elif nxt == 'sideways':
        after = f"{w.who('carrier', 'ball carrier', start=True)} played a short pass sideways instead."
    else:
        after = f'{w.T} lost the ball soon after.'
    return finding, what, why, after, ('The run was good, and the forward pass may have been on. It is worth asking whether '
                                       'it could have been seen earlier; the passer may have had reasons the tracking cannot show.')


# ---------------------------------------------------------------- support
def _w_support(w):
    kind = w.ep['kind']
    one = w.fresh()
    prog = w.f.get('progressive')
    if kind == 'support_found':
        finding = (f"{w.who('supporter', 'supporter', True, one)} moved into space to help {w.who('carrier', 'ball carrier', para=one)} "
                   'under pressure, and the pass went to them.')
        what = (f"At {w.clock}, {w.who('carrier', 'ball carrier')} was under pressure from {w.who('presser', 'presser')}. "
                f"{w.who('supporter', 'supporter', start=True)} moved {'forward ' if prog else ''}into a gap where the pass was on.")
        why = w.band_pick('That gave the team-mate an easy pass out of trouble.',
                          'That gave the player under pressure a way out, and the team kept the ball.',
                          'The angle was offered before the pressure closed the ball in, so the team could play out of it.')
        after = f"The pass went to {w.who('supporter', 'supporter')} and {w.T} kept the ball."
        return finding, what, why, after, 'Good movement and a good choice of pass.'
    finding = (f"{w.who('carrier', 'ball carrier', True, one)} lost the ball under pressure while "
               f"{w.who('supporter', 'supporter', para=one)} had moved into space to help.")
    what = (f"At {w.clock}, {w.who('carrier', 'ball carrier')} had the ball with {w.who('presser', 'presser')} pressing. "
            f"{w.who('supporter', 'supporter', start=True)} moved into an open passing lane nearby, but the ball stayed with "
            f"{w.who('carrier', 'ball carrier')}.")
    why = w.band_pick('Under pressure, an early pass to the free team-mate is usually the safer choice.',
                      'Under pressure, a quick pass to the free team-mate would usually keep the ball.',
                      'Holding the ball under pressure with a free outlet available invites the turnover.')
    return finding, what, why, f'{w.O} won the ball.', ('The support movement was good; the decision on the ball is worth '
                                                         'reviewing. The tracking cannot show whether the free team-mate could be seen.')


# ---------------------------------------------------------------- pressing
def _w_press(w):
    kind = w.ep['kind']
    one = w.fresh()
    if kind == 'press_won':
        how, read = w.f.get('how'), w.f.get('read')
        by_presser = w.f.get('winner') == ['focus', 0]
        lead = f"{w.who('presser', 'presser', True, one)} closed down {w.who('carrier', 'ball carrier', para=one)}"
        finding = lead+(' and won the ball back.' if by_presser else ', and with the pressure on, a team-mate won the ball back.')
        what = f"At {w.clock}, {w.who('presser', 'presser')} closed down {w.who('carrier', 'ball carrier')} quickly"
        what += f", with {w.who('cover', 'cover')} covering behind." if w.f.get('cover') else '.'
        why = w.band_pick('Getting close quickly gave the player on the ball no time.',
                          'The pressure took away the time to look up and pick a pass.',
                          'The press arrived on the touch and the cover cut off the escape pass, so the carrier had no clean option.')
        if by_presser:
            after = f"{w.who('presser', 'presser', start=True)} came away with the ball."
        elif how == 'cut_out':
            after = (f"The next pass was cut out by {w.who('winner')}." if read
                     else f"The next pass went straight to {w.who('winner')}.")
        else:
            after = f"The pressure was still on when {w.who('winner')} won the ball."
        return finding, what, why, after, ('Good pressing, and it was rewarded.' if by_presser
                                           else 'Good pressing, and the team was set up to benefit from it.')
    if kind == 'press_forced_back':
        finding = f"{w.who('presser', 'presser', True, one)} pressed {w.who('carrier', 'ball carrier', para=one)} and stopped the forward pass."
        what = f"At {w.clock}, {w.who('presser', 'presser')} closed down {w.who('carrier', 'ball carrier')} quickly."
        why = w.band_pick(f"{w.who('carrier', 'ball carrier', start=True)} could not go forward.",
                          f"With no time to turn, {w.who('carrier', 'ball carrier')} had to pass backwards and {w.O}'s attack lost its momentum.",
                          f"The press shut the forward option and forced {w.O} to play back: the attack had to restart.")
        return finding, what, why, f'{w.O} kept the ball, but had to go back and start again.', \
            "The press didn't win the ball, but it did its job."
    if kind == 'press_delayed':
        finding = (f"{w.who('presser', 'presser', True, one)} stayed in front of {w.who('carrier', 'ball carrier', para=one)} "
                   'and slowed the attack while team-mates got back.')
        what = f"At {w.clock}, {w.who('presser', 'presser')} got in front of {w.who('carrier', 'ball carrier')} and stayed there."
        why = w.band_pick(f'That gave {w.T} time to run back and help.',
                          f"{w.O}'s attack could not go forward, and more of {w.T} got back behind the ball.",
                          f'Delaying bought {w.T} the time to recover its shape behind the ball.')
        return finding, what, why, f'A few seconds later more of {w.T} were back behind the ball.', \
            'Staying goal-side to slow the attack was the right decision, even without winning the ball.'
    if kind == 'press_exposed':
        finding = (f"{w.who('presser', 'presser', True, one)} went to press {w.who('carrier', 'ball carrier', para=one)}, but "
                   f'nobody covered behind and {w.O} played past.')
        what = (f"At {w.clock}, {w.who('presser', 'presser')} went to press {w.who('carrier', 'ball carrier')} with no team-mate "
                'covering the space behind.')
        why = w.band_pick('Once the opponents got past, there was nobody behind to help.',
                          f'Once {w.O} got past the press, there was open space to attack behind it.',
                          'Without cover, one pass beat the press and opened the space behind it.')
        return finding, what, why, f'{w.O} moved the ball forward into that space.', \
            'Pressing was a reasonable idea; it needed a team-mate covering behind.'
    second = (w.f.get('second') or [None])[0]
    finding = f"Two of {w.T}'s players went to the same opponent, and {w.O} found the free player."
    presser = w.who('presser', 'presser')
    mate = w.para(w.pid(second), func='team-mate') if second else 'a team-mate'
    what = (f"At {w.clock}, {presser} and {mate} both went to {w.who('carrier', 'ball carrier')}, leaving "
            f"{w.who('free', 'free player')} free nearby.")
    after = f"The ball went to {w.who('free', 'free player')} and {w.O} moved forward."
    return finding, what, 'With two players on the ball, the free opponent had space to receive.', after, \
        'One player pressing and the second covering the free opponent would have kept that pass marked.'


# ---------------------------------------------------------------- winning the ball
def _w_win(w):
    kind = w.ep['kind']
    one = w.fresh()
    place = {'own_third': ' close to their own goal', 'middle': ' in midfield', 'high': ' high up the pitch'}.get(w.f.get('where'), '')
    if kind == 'interception':
        finding = f"{w.who('winner', None, True, one)} read the pass from {w.who('loser', 'passer', para=one)} and stepped in to cut it out."
        what = f"At {w.clock}, {w.who('loser', 'passer')} played a pass and {w.who('winner')} moved into its path to win the ball{place}."
        why = w.band_pick('Stepping in early won the ball for the team.',
                          f"Reading the pass early stopped {w.O}'s move and gave {w.T} the ball.",
                          'Anticipating the pass let the team win it in front of the receiver and attack straight away.')
        assessment = f"Good anticipation from {w.who('winner')}: into the passing lane before the receiver got there."
    else:
        finding = f"{w.who('winner', None, True, one)} closed down {w.who('loser', 'ball carrier', para=one)} and came away with the ball{place}."
        what = f"At {w.clock}, {w.who('winner')} got close to {w.who('loser', 'ball carrier')} and won the ball{place}."
        why = w.band_pick('Winning the ball back stopped the other team attacking.',
                          f"Winning it there stopped {w.O}'s attack before it could build.",
                          'An early regain like this stops the attack before the team has to defend its box.')
        assessment = 'A well-timed challenge (the challenge itself cannot be judged from the tracking).'
    after = f'{w.T} kept the ball and moved it forward.' if w.f.get('progressed') else f'{w.T} kept the ball afterwards.'
    return finding, what, why, after, assessment


# ---------------------------------------------------------------- transitions
def _w_transition(w):
    kind = w.ep['kind']
    one = w.fresh()
    if kind == 'recovery_sprint':
        finding = f"After {w.T} lost the ball, {w.who('runner', 'runner', para=one)} sprinted back and got goal-side."
        others = int(w.f.get('others') or 0)
        what = (f"{w.T} lost the ball at {w.at('lostAt')}. {w.who('runner', 'runner', start=True)}, who was ahead of the ball, "
                f"sprinted back and got between the ball and the goal{' (other team-mates got back too)' if others else ''}.")
        why = w.band_pick('Getting back quickly helps the team defend.',
                          'That protected the space behind and kept the team balanced after losing possession.',
                          'An immediate recovery run closes the goal-side lane before the attack can use it.')
        after = f'{w.T} won the ball back soon after.' if w.f.get('regained') else f"{w.O}'s attack did not get close to goal."
        return finding, what, why, after, 'The right reaction, even without making a tackle.'
    if kind == 'slow_recovery':
        refs = (w.f.get('players') or [])[:2]
        named = [w.para(w.pid(r), func='player') for r in refs if w.pid(r) is not None]
        group = ' and '.join(named) if named else 'several players'
        finding = f'After {w.T} lost the ball, players ahead of it were slow to get back while {w.O} attacked.'
        what = (f"{w.T} lost the ball at {w.at('lostAt')}. {vc.cap(group)}, who {'were' if len(named) != 1 else 'was'} ahead of "
                f"the ball, did not get back quickly, and {w.O} moved the ball towards goal.")
        why = w.band_pick('With players left ahead of the ball, the other team had more space.',
                          f'With players caught ahead of the ball, {w.O} had more space to attack.',
                          'The slow reaction left the team short behind the ball as the attack developed.')
        return finding, what, why, f"{w.O} got the ball close to {w.T}'s goal by {w.at('dangerAt')}.", \
            'This looks like a slow reaction to losing the ball; the tracking shows where players went, not why.'
    if kind == 'quick_attack':
        place = {'own_third': ' in their own third', 'middle': ' in midfield', 'high': ' high up the pitch'}.get(w.f.get('where'), '')
        c = w.f.get('counter') if isinstance(w.f.get('counter'), dict) else {}
        sp = SET_PIECE_WORDS.get(c.get('afterSetPiece'))
        frm = f" from {w.O}'s {sp}" if sp else ''
        if c.get('kind') == 'counter_attack':
            # the counter-attack rule (counter.py, the goals' rule): a fast, direct attack from a regain
            finding = f"{w.who('winner', None, True, one)} won the ball{place}{frm} and {w.T} broke forward on the counter-attack."
            what = f"At {w.clock}, {w.who('winner')} won the ball{frm} and {w.T} went straight forward on the counter"
        elif c.get('kind') == 'high_turnover':
            finding = f"{w.who('winner', None, True, one)} won the ball high up the pitch{frm} and {w.T} attacked straight away."
            what = f"At {w.clock}, {w.who('winner')} won the ball close to {w.O}'s goal{frm} and {w.T} attacked at once"
        else:
            finding = f"{w.who('winner', None, True, one)} won the ball{place} and {w.T} attacked quickly before {w.O} could reorganise."
            what = f"At {w.clock}, {w.who('winner')} won the ball and {w.T} moved it forward quickly"
        what += f", with {w.who('mover', 'team-mate')} taking it on." if w.f.get('mover') else '.'
        if sp:
            why = w.band_pick(f"Going forward straight away caught {w.O} with players still up for their {sp}.",
                              f"Attacking straight away caught {w.O} with players still forward from their {sp}.",
                              f"Countering at once exploited {w.O}'s players committed to their {sp} before they could recover.")
        else:
            why = w.band_pick('Going forward straight away caught the other team out.',
                              f'Attacking straight away caught {w.O} before they could get back into shape.',
                              'Attacking the transition beat the opponents before their rest defence could organise.')
        return finding, what, why, f'{w.T} had the ball well up the pitch within seconds.', \
            f'Attacking the moment {w.T} won the ball was the right decision.'
    place = {'own_third': ' near their own goal', 'middle': ' in midfield', 'high': ' high up the pitch'}.get(w.f.get('where'), '')
    finding = (f"{w.T} won the ball{place}, but {w.who('carrier', 'player', para=one)} gave it straight back "
               'with a team-mate free nearby.')
    what = (f"At {w.at('wonAt')}, {w.T} won the ball, but {w.who('carrier', 'player')} lost it again soon after. "
            f"{w.who('free', 'free player', start=True)} was free nearby with the passing lane open.")
    why = w.band_pick('Giving the ball straight back means the other team attacks again.',
                      f"Giving the ball straight back wastes {w.T}'s work in winning it and catches the team out of shape.",
                      'A lost first action after a regain gives the opponents a transition against an unset team.')
    return finding, what, why, f'{w.O} had the ball again.', ('The first decision after winning the ball is worth reviewing; '
                                                              'the tracking cannot show whether the free team-mate could be seen.')


WRITERS = {'run_found': _w_run, 'run_unrewarded': _w_run, 'run_not_found': _w_run, 'support_found': _w_support,
           'support_unused': _w_support, 'press_won': _w_press, 'press_forced_back': _w_press, 'press_delayed': _w_press,
           'press_exposed': _w_press, 'press_overcommit': _w_press, 'interception': _w_win, 'tackle_won': _w_win,
           'recovery_sprint': _w_transition, 'slow_recovery': _w_transition, 'quick_attack': _w_transition,
           'lost_again': _w_transition}


def title(ep):
    if ep['kind'] in ('run_found', 'run_unrewarded'):
        return _run_title(ep)
    if ep['kind'] == 'quick_attack':
        # the counter-attack rule (counter.py): the goals' words for the same thing
        c = (ep.get('facts') or {}).get('counter')
        c = c if isinstance(c, dict) else {}
        sp = SET_PIECE_WORDS.get(c.get('afterSetPiece'))
        if c.get('kind') == 'counter_attack':
            return f"Counter-attack after defending a {sp}" if sp else 'Counter-attack after winning the ball'
        if c.get('kind') == 'high_turnover':
            return 'Won the ball high up and attacked at once'
    if ep['kind'] == 'press_won':
        coordinated = ep.get('taxonomy') == 'Successful coordinated press'
        return TITLES_EXTRA['press_won'][1 if coordinated else 0]
    return TITLES.get(ep['kind'], ep['kind'].replace('_', ' ').capitalize())


def reliability_text(ep):
    """How well the moment was seen and how sure the reading is, in plain words (language.reliability_text's rules, with
    the V5 evidence reasons and limits); who had the ball is said to come from the ball seen at the players' feet."""
    obs = ep.get('reliability') or 'medium'
    reasons = [r for r in ep.get('reasons') or [] if r in lg.REASON_WORDS or r.startswith('ball_')]
    words = []
    for r in reasons:
        if r.startswith('ball_'):
            words.append('the ball itself was not seen at that moment' if r == 'ball_low' else
                         'the ball was not seen for part of it')
        else:
            words.append(lg.REASON_WORDS[r])
    words = list(dict.fromkeys(words))[:2]
    sure = lg.sureness(ep)
    limit = LIMITS.get(ep['kind'])
    if obs == 'high':
        text = 'Everyone involved was clearly visible on the video'
        if sure != 'clear' and limit:
            text += ', but '+limit
    else:
        text = 'On the video, '+(lg.join(words) if words else 'some players were hard to see')
        if sure != 'clear' and limit:
            text += '; also, '+limit
    text += {'clear': '.', 'plausible': ', so treat this as likely rather than certain.',
             'uncertain': ', so treat this as possible rather than certain.'}[sure]
    src = (ep.get('phase') or {}).get('source')
    if src == 'record':
        text += " Who had the ball is PitchIQ's estimate from the tracking."
    return text


def details(ep):
    """The numbers behind the words (the page's 'In numbers' line)."""
    m = ep.get('measures') or {}
    g = m.get
    parts = []
    names = {'runM': 'run {} m', 'forwardM': '{} m forward', 'runS': 'over {} s', 'openS': 'passing lane open {} s',
             'separationM': 'separation gained {} m', 'nearestEndM': 'nearest opponent {} m at the end', 'gapM': 'defenders {} m apart',
             'movedM': 'moved {} m', 'distanceM': '{} m from the ball carrier', 'pressM': 'presser {} m from the ball carrier',
             'otherOptions': '{} other open options', 'closingMs': 'closing at {} m/s', 'approachS': 'pressure arrived in {} s',
             'consequenceS': 'consequence after {} s', 'backM': 'ball back {} m', 'passM': 'pass of {} m',
             'offLineM': 'stood {} m off the passing line at the pass', 'progressM': 'ball taken {} m forward afterwards',
             'ownDepthM': '{} m from their own goal line', 'othersBack': '{} other players got back', 'seconds': 'within {} s',
             'slowPlayers': '{} players slow to recover', 'heldS': 'ball held {} s after winning it',
             'secondsToLoss': 'lost again after {} s', 'closestToGoalM': 'attack got within {} m of goal', 'passes': '{} passes',
             'passAheadM': 'the pass stayed {} m ahead of the runner at its nearest',
             'passBehindM': 'the pass went {} m behind the runner at its nearest',
             'optionAheadM': 'the suggested pass {} m ahead of the runner'}
    for k, fmt in names.items():
        if g(k) is not None and k != 'viewShare' and not (k in ('progressM', 'openS') and not g(k)):
            parts.append(fmt.format(g(k)))
    out = []
    if parts:
        out.append(vc.cap('; '.join(parts))+'.')
    # the share of the area in view only: the focus player's height on the video in pixels and the internal decision
    # class ('decision: good success') were debug text in the coach's view (audit UIX-13)
    v = g('viewShare')
    if v is not None:
        out.append(vc.cap(f'{float(v)*100:.0f}% of the area in view')+'.')
    return out


def moment_text(ep, names, level):
    """{'title', 'finding', 'what', 'why', 'after', 'assessment', 'pointer', 'suggestion', 'alternatives', 'reliability',
    'details'} of a V5 moment (ep: an episode with person indices)."""
    w = _W(ep, names, level)
    finding, what, why, after, assessment = WRITERS[ep['kind']](w)
    pointer = POINTERS.get(ep['kind'], {}).get(w.band, '')
    pa = (ep.get('facts') or {}).get('pass')
    if ep['kind'] == 'run_unrewarded' and isinstance(pa, dict) and pa.get('outcome') in ('overhit', 'cut_out', 'behind'):
        pointer = PASS_POINTERS.get(w.band, PASS_POINTERS['intermediate'])     # the pass into the run is the point too
    return {'title': title(ep), 'finding': vc.cap(finding), 'what': vc.cap(what), 'why': why, 'after': after,
            'assessment': assessment, 'pointer': pointer, 'suggestion': None,
            'alternatives': [], 'reliability': reliability_text(ep), 'details': details(ep)}


def pattern_text(kind, team_name, count, halves, level):
    """(title, text) of a recurring pattern of V5 moments."""
    t = PATTERN_TITLES.get(kind, kind)
    text = PATTERN_TEXT.get(kind, '').format(team=team_name)
    first, second = halves
    if int(level) > 1:
        how = f' This happened {lg.times(count)} in the match'
        if first and second:
            how += f', {lg.times(first)} in the first half and {lg.times(second)} in the second'
        text += how+'.'
    return t, text.strip()
