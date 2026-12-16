"""Full match analysis: how a team played across the whole valid match timeline, in eight categories, each rated only
from enough reliable, repeated evidence, with the evidence kept so the rating can be explained and reproduced.

    scan(engine, rec2)                           -> the measurements (cached per analysis key, no rating in it)
    analyse(engine, scan, team, prof, ...)       -> the section for one team and coaching profile (cheap: a level change
                                                    re-rates the same scan)

HOW EVERY CATEGORY IS RATED (rubric version RUBRIC_VERSION):
1. ELIGIBLE SITUATIONS. Sample-based categories look at one sample a second (every STEP-th sample of the 5 Hz MatchData)
   of LIVE play only: the match state in play (no stoppage, set piece setup or halftime), the frame calibrated, the
   attacking direction known, plus the category's own conditions (the phase as possession v2 names it, the ball or a
   named carrier, enough of the team in view). Consecutive eligible seconds are one SITUATION (gaps of JOIN_S or less
   joined, at most SITUATION_MAX_S long), so a long spell does not count as dozens of independent examples. Event
   categories take one situation per event: a possession spell (ball control), a change of possession (transitions).
2. Each sample or event is POSITIVE, CONCERN or NEUTRAL by the category's rule for the coaching band (development /
   intermediate / advanced: soccer/moments/language.BANDS); a situation is positive or concern by the majority of its
   decided samples, else neutral.
3. A situation's WEIGHT is its reliability (the share of the team's ten outfield players in view) times its relevance
   (nearer the team's own goal for a defensive category, nearer the opponents' for an attacking one).
4. SCORE = 100 x weighted positive / weighted (positive + concern) situations: the share of decided situations the
   rule calls good. Shown when MIN_DECIDED or more situations were decided over MIN_ELIGIBLE_S or more seconds; 'low
   confidence' under CONFIDENT_DECIDED decided situations or with an 80% interval wider than WIDE_INTERVAL points;
   otherwise NOT ENOUGH DATA and no number at all (never a default).
5. EVIDENCE: the counts (eligible, positive, concern, neutral), the seconds, the coverage of the team's live time, the
   80% Wilson interval of the positive share, the indicators behind it, example times (the clearest positive and
   concern situations, a minute or more apart, each with a diagram), the key-moment episodes of the category and the
   goals whose breakdown is evidence for it (goal_story.CATEGORY). Goals are examples only: they never change a score.

The bands (Needs work 0-39, Inconsistent 40-59, Solid 60-74, Strong 75-89, Excellent 90-100) and every threshold are
PitchIQ proposals, not validated standards: there are no expert-labelled matches to tune them on, and a score is the
share of situations the rule calls good, never a comparison with professional numbers. Possession share is shown as a
fact and never scored. A beginner team is not judged against formation discipline: the development band rates
spreading out, going to the ball with help, someone staying back and getting back after losing the ball.

THE WORDS. The narrative (a category's summary, why, positives, concerns, pointers and example texts; the overview's
text and items) reads like a coach reviewing the video, written through voice.py: how consistently in words
(voice.often of the score, the weighted share), what the team did well and where it went wrong in football terms (the
reasons of its decided situations: _reason, WORDS), the clearest times to watch, one practical thing to work on,
tentative wording for a low-confidence rating and a plain 'too few clear situations' when there is no rating; a goal
named as evidence in words by its finding's type (GOAL_WORDS), its players named as voice.Ref names them. No count,
distance, share or raw player label: the numbers stay where a coach who wants them looks, in whyDetail (counts,
weighting, the 80% range and the rule), examples[].detail, overview.detail, the metrics, the confidence record and the
category's goals.

Not measured (no data for it): passes and passing decisions, body orientation, communication, pressing triggers,
effort or intent; areas the camera did not show are never judged.
"""
import math
import re
from collections import Counter

import numpy as np

from . import context as cx
from . import geometry as geo
from . import overlay as ov
from . import voice as vc
from .detectors import common as cm
from .detectors import pressure as pr

SCAN_VERSION = '3'
CLOCK_RE = re.compile(r'(?<![\d:])(\d{1,3}:\d{2})(?![\d:])')   # a clock quoted in a sentence: '03:44', '102:18'
PRESS_FROM_S = 1.0          # pressure after a loss counts from this long after it (the loser stands next to the ball)
OBSERVED_MIN_S = .4         # a spell possession v2 observed (not only inferred) this long can be judged a cheap loss
NEAR_GOAL_M = 25.0          # the ball nearer its goal than this: players in the penalty area, not goal-side, count
REST_BEHIND_M = 5.0         # a rest defender is this far or more behind the ball
RUBRIC_VERSION = '2'         # 2: no rating for a category seen in less than MIN_COVERAGE of the live play; no numbers in the
                            # overview's words
STEP = 5                    # every 5th sample: one a second
JOIN_S, SITUATION_MAX_S = 2.0, 10.0
MIN_DECIDED, CONFIDENT_DECIDED = 12, 30
MIN_ELIGIBLE_S = 30.0
MIN_COVERAGE = .10          # a positional category judged over less than this share of the live play is not rated: BAR-RMA's
                            # 'Strongest: team balance (100)' rested on 4% of it, the amateur's 'Excellent' ones on 1% (audit COA-26)
WIDE_INTERVAL = 30.0
WILSON_Z = 1.2816           # 80%
EXAMPLE_SPACING_S = 60.0
TR_FORWARD_M = 20.0         # after a gain, 'moved the ball forward quickly': this far forward in 5 s, the ball kept (10 m,
                            # walking pace, was praised as quick: BAR-RMA 08:45, 12 m in 5 s with play still in midfield)
MAX_EXAMPLES = 3
LABELS = ((90, 'Excellent'), (75, 'Strong'), (60, 'Solid'), (40, 'Inconsistent'), (0, 'Needs work'))
CATEGORIES = (('team_shape', 'Team shape'), ('defensive_organisation', 'Defensive organisation'), ('team_balance', 'Team balance'),
              ('ball_control', 'Ball control'), ('attacking_support', 'Attacking support'), ('transitions', 'Transitions'),
              ('positional_coordination', 'Positional coordination'), ('pressing_cover', 'Pressing and cover'))
BAND_KEYS = ('development', 'intermediate', 'advanced')

# ---------------------------------------------------------------- the rubric (PitchIQ proposals, per band)
T = {
    'shape_len_good': (45, 40, 36), 'shape_len_bad': (60, 52, 46),          # out of possession: length (m)
    'shape_gap_good': (16, 13, 11), 'shape_gap_bad': (26, 21, 18),          # back line to midfield (m)
    'shape_wid_good': (30, 36, 40), 'shape_wid_bad': (18, 24, 28),          # in possession: width (m)
    'shape_len_own_bad': (70, 62, 58),                                       # in possession: length (m)
    'def_goal_side_good': (4, 5, 6), 'def_goal_side_bad': (2, 3, 3),         # outfield players between ball and goal
    'def_central_good': (1, 2, 2),                                           # ... of them central, ball near goal
    'def_box_good': (3, 4, 5), 'def_box_bad': (1, 2, 2),                     # ball within NEAR_GOAL_M: players in the box
    'bal_rest_good': (1, 2, 3), 'bal_rest_min': (1, 2, 2),                   # outfield players 10 m+ behind the ball
    'sup_options_good': (1, 2, 3),                                           # open options around the carrier
    'tr_goal_side_good': (3, 4, 5), 'tr_goal_side_bad': (1, 2, 3),           # goal-side 5 s after losing the ball
    'bc_retain_s': (5, 8, 10),                                               # a spell kept this long
    'coord_spread_good': (12, 9, 7), 'coord_spread_bad': (20, 15, 12),       # back line depth spread (m)
}
MEASURES = {
    'team_shape': {'development': 'Whether the team spreads out with the ball and gets closer together without it.',
                   'intermediate': 'Compactness without the ball (length, back line to midfield) and width with it.',
                   'advanced': 'Phase-specific shape: a compact block without the ball, width and connected units with it.'},
    'defensive_organisation': {'development': 'Whether players get between the ball and their own goal when the other team has it.',
                               'intermediate': 'Players goal-side of the ball and the centre protected when the opponents attack.',
                               'advanced': 'Numbers behind the ball and central protection by phase, relative to the danger.'},
    'team_balance': {'development': 'Whether someone stays back when the team attacks.',
                     'intermediate': 'Cover behind the attack: two or more players behind the ball, one of them central.',
                     'advanced': 'Rest defence: numbers and a central screen behind the ball against the opponents left forward.'},
    'ball_control': {'development': 'Keeping the ball together and moving forward with it.',
                     'intermediate': 'How long possession lasts, whether it moves forward, and quick losses in the own half.',
                     'advanced': 'Retention and progression of possession spells; cheap losses in the own half. Possession share is not scored.'},
    'attacking_support': {'development': 'Whether the player with the ball has a team-mate to pass to.',
                          'intermediate': 'Open support options around the ball carrier, and carriers left isolated under pressure.',
                          'advanced': 'Support angles around the carrier including a forward option; isolation under pressure.'},
    'transitions': {'development': 'Running back after losing the ball, and going forward after winning it.',
                    'intermediate': 'Getting goal-side or pressing within 5 s of a loss; moving the ball forward after a gain.',
                    'advanced': 'Counter-pressing or recovering goal-side after a loss; forward play and support after a gain.'},
    'positional_coordination': {'development': 'Spreading out instead of everyone chasing the ball.',
                                'intermediate': 'The back line level as a unit, and not crowding the ball.',
                                'advanced': 'The back line moving as one unit relative to the ball, and space kept between team-mates.'},
    'pressing_cover': {'development': 'Going to the ball, with a team-mate helping behind.',
                       'intermediate': 'Pressure on the ball carrier with a covering player behind the presser.',
                       'advanced': 'Collective pressure: no presser without cover, no two pressing one while an option is free.'},
}
RULES = {
    'team_shape': 'Without the ball: positive when the team is no longer than {shape_len_good} m and its back line and midfield '
                  'are within {shape_gap_good} m; a concern from {shape_len_bad} m long or {shape_gap_bad} m between them. With the '
                  'ball: positive at {shape_wid_good} m wide or more; a concern under {shape_wid_bad} m or from {shape_len_own_bad} m long.',
    'defensive_organisation': 'Opponents on the ball within 70 m of the goal: positive with {def_goal_side_good}+ outfield players '
                              'goal-side (and {def_central_good}+ of them central when the ball is within 40 m); a concern with '
                              '{def_goal_side_bad} or fewer in the own half, or nobody central within 35 m. With the ball within 25 m '
                              '(where nobody can be goal-side): positive with {def_box_good}+ in the penalty area, a concern with '
                              '{def_box_bad} or fewer.',
    'team_balance': 'Team on the ball 40 m+ from its own goal: positive with {bal_rest_good}+ outfield players 5 m or more behind the '
                    'ball (one central above the development band); a concern with fewer than {bal_rest_min} while more opponents '
                    'stand behind the ball.',
    'ball_control': 'Each possession spell: positive when kept {bc_retain_s} s or more or moved 15 m+ towards goal; a concern when lost '
                    'within 3 s in the own half (only a spell PitchIQ saw, not one it only inferred). Direct play lost in the '
                    'opponents\u2019 half is neutral.',
    'attacking_support': 'Named carrier 30 m+ from the own goal: positive with {sup_options_good}+ open options 5-25 m away (a forward '
                         'one at the advanced band); a concern with none while pressed (above the development band: one or none '
                         'while pressed, or none at all).',
    'transitions': 'After a loss (not judged when the ball went 20 m+ away from goal): positive when pressing the ball 1 to 3 s after it or {tr_goal_side_good}+ goal-side 5 s later; a concern with '
                   '{tr_goal_side_bad} or fewer as the ball advances 15 m. After a gain: positive when the ball moves 20 m+ forward '
                   'in 5 s or two players run forward; a concern when lost again within 3 s in the own half.',
    'positional_coordination': 'Development band: positive with one to three team-mates within 8 m of the ball and space between '
                               'players; a concern with 5+ crowding it. Otherwise: the back line within {coord_spread_good} m '
                               'deep without the ball (a concern from {coord_spread_bad} m with the ball in front), and crowding.',
    'pressing_cover': 'Each moment a player pressed the carrier: positive with cover behind (goal-side, 4-15 m); a concern with '
                      'no cover within 55 m of the own goal, or two pressing one while an opponent stood free (not at the '
                      'development band). Not pressing is not judged.',
}
# Key-moment detectors whose episodes are examples for a category, and the drill skill kind (report._drill) per category.
EPISODE_KINDS = {
    'team_shape': ('free_between_lines',),
    'defensive_organisation': ('gap_attacker', 'stepped_out_open', 'stepped_out_covered', 'dropped_off', 'stepped_up_together',
                               'free_between_lines'),
    'team_balance': ('exposed_channel', 'covered_advance', 'rotated_to_cover'),
    'ball_control': ('carrier_isolated', 'offered_support'),
    'attacking_support': ('offered_support', 'carrier_isolated', 'run_in_behind', 'created_separation'),
    'transitions': ('recovery_run', 'slow_reorganisation'),
    'positional_coordination': ('stepped_up_together', 'stepped_out_open', 'dropped_off'),
    'pressing_cover': ('press_and_cover', 'press_no_cover', 'double_press_free'),
}
DRILL_KIND = {'team_shape': 'free_between_lines', 'defensive_organisation': 'gap_attacker', 'team_balance': 'exposed_channel',
              'ball_control': 'offered_support', 'attacking_support': 'offered_support', 'transitions': 'slow_reorganisation',
              'positional_coordination': 'stepped_up_together', 'pressing_cover': 'press_no_cover'}
# How much a category matters for a coaching band when choosing the overview's strengths and priorities (not the score).
RELEVANCE = {
    'development': {'team_shape': .8, 'defensive_organisation': .9, 'team_balance': 1.0, 'ball_control': .7,
                    'attacking_support': 1.0, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': 1.0},
    'intermediate': {'team_shape': .9, 'defensive_organisation': 1.0, 'team_balance': 1.0, 'ball_control': .8,
                     'attacking_support': .9, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': .9},
    'advanced': {'team_shape': 1.0, 'defensive_organisation': 1.0, 'team_balance': 1.0, 'ball_control': .8,
                 'attacking_support': .9, 'transitions': 1.0, 'positional_coordination': .9, 'pressing_cover': 1.0},
}
POINTERS = {
    'team_shape': {'development': 'Spread out towards the touchlines when we have the ball, come closer together when we lose it.',
                   'intermediate': 'Without the ball, keep the back line and midfield close together; with it, use the width.',
                   'advanced': 'Without the ball, keep the block compact, the back line close to the midfield; with it, give the '
                               'team width and depth.'},
    'defensive_organisation': {'development': 'When they have the ball, get goal-side, between the ball and our goal.',
                               'intermediate': 'Get goal-side quickly and keep the middle closed when the ball comes near our goal.',
                               'advanced': 'Get numbers behind the ball and close the central lane before pressing outward.'},
    'team_balance': {'development': 'When we attack, someone stays back goal-side of the ball.',
                     'intermediate': 'Keep two players behind the ball while attacking, one of them central.',
                     'advanced': 'Set the rest defence, with a central screen behind the ball, before committing players forward.'},
    'ball_control': {'development': 'Keep the ball with a team-mate close by and pass to them when you are pressed.',
                     'intermediate': 'Keep the ball longer before risking it in our own half.',
                     'advanced': 'Secure the ball in our own half; take the risks further up the pitch.'},
    'attacking_support': {'development': 'Give the player with the ball someone to pass to.',
                          'intermediate': 'Make sure the player on the ball always has two open team-mates to pass to.',
                          'advanced': 'Offer passes at different distances, always including one forward option.'},
    'transitions': {'development': 'When the ball is lost, run back goal-side; when it is won, go forward.',
                    'intermediate': 'When we lose the ball, press it or get goal-side within five seconds; when we win it, look '
                                    'forward first.',
                    'advanced': 'Counter-press immediately or recover the inside line; after a regain, play forward first.'},
    'positional_coordination': {'development': 'Find your own space: one or two press the ball, not everyone.',
                                'intermediate': 'The back line moves together and stays level, and only one or two players '
                                                'go to the ball.',
                                'advanced': 'The back line and midfield move together relative to the ball, with the distances between '
                                            'them kept.'},
    'pressing_cover': {'development': 'One player presses the ball and the next one helps behind.',
                       'intermediate': 'The second defender covers behind and inside the first, on the way to goal.',
                       'advanced': 'No press without a cover player on the line to goal.'},
}

# ---------------------------------------------------------------- the words (see the module doc: THE WORDS)
# Per category: 'lead' (doing it well, after the team's name), 'scarce' (no rating: too few clear situations; str or by
# band), 'keep' (by band: what to keep doing when nothing went wrong) and per REASON (_reason: what a decided situation's
# measurements say): 'core' + 'ctx' (short and joinable: 'stayed compact' + 'without the ball'), 'say' (a full statement
# after the team's name; str or by band), 'sub' (the kind of situation it happens in, when a category has several:
# with or without the ball, after a loss or a gain...) and, for a concern, 'fix' (by band: the one practical thing to
# work on); 'none' says that no lapse stood out. {T} is the team, {O} the opponents. No number anywhere: the numbers
# stay in whyDetail and the examples' detail.
WORDS = {
    'team_shape': {
        'lead': 'kept a good shape',
        'none': 'No clear spell stood out where {T} lost their shape.',
        'scarce': 'There were too few clear spells with most of {T} in view to judge their shape.',
        'keep': {'development': 'Keep spreading out with the ball and coming back together when the team has lost the ball.',
                 'intermediate': 'Keep that shape: the back line and midfield close together without the ball, the width '
                                 'used with it.',
                 'advanced': 'Keep the back line and midfield that compact without the ball, and keep the width in possession.'},
        'reasons': {
            'compact': {'core': 'stayed compact', 'ctx': 'without the ball', 'sub': 'opp',
                        'say': 'stayed compact without the ball, short from the back line to the front'},
            'wide': {'core': 'spread wide', 'ctx': 'with the ball', 'sub': 'own', 'say': 'spread wide when they had the ball'},
            'long': {'core': 'got stretched from back to front', 'ctx': 'without the ball', 'sub': 'opp',
                     'say': 'got stretched from back to front without the ball',
                     'fix': {'development': 'When the team has lost the ball, everyone should come back closer together '
                                            'instead of staying spread out.',
                             'intermediate': 'When the ball goes back or is lost, the back line should step up and the front '
                                             'players drop in, so the team stays short.',
                             'advanced': 'Squeeze the block as the ball goes back: the back line steps up and the front line '
                                         'drops in, so the distance from back to front stays short.'}},
            'split': {'core': 'left a big space between the back line and midfield', 'ctx': 'without the ball', 'sub': 'opp',
                      'say': 'left a big space between the back line and the midfield without the ball',
                      'fix': {'development': 'The defenders should move up behind the midfielders so there is no big space '
                                             'between them.',
                              'intermediate': 'The back line should push up behind the midfield so no opponent can receive the '
                                              'ball in the space between them.',
                              'advanced': 'Keep the distance between the back line and the midfield short, so there is no room '
                                          'to receive between the lines.'}},
            'narrow': {'core': 'stayed narrow', 'ctx': 'with the ball', 'sub': 'own', 'say': 'stayed narrow when they had the ball',
                       'fix': {'development': 'When the team has the ball, players should spread out towards both touchlines.',
                               'intermediate': 'With the ball, the wide players should hold their positions near the '
                                               'touchlines to stretch the opponents.',
                               'advanced': 'In possession, keep width on both sides so the opponents have to spread their '
                                           'block.'}},
            'deep': {'core': 'got stretched long', 'ctx': 'with the ball', 'sub': 'own',
                     'say': 'got stretched long when they had the ball, with the back line deep behind the attack',
                     'fix': {'development': 'When the team attacks, the defenders should move up the pitch too.',
                             'intermediate': 'When the team attacks, the back line should move up behind it so the team stays '
                                             'connected.',
                             'advanced': 'In possession, push the back line up behind the ball to keep the units connected.'}},
        }},
    'defensive_organisation': {
        'lead': 'stayed organised when {O} attacked',
        'none': 'No clear moment stood out where {T} were short of players goal-side.',
        'scarce': 'There were too few clear {O} attacks on {T}\'s goal to judge how well {T} defended as a group.',
        'keep': {'development': 'Keep getting goal-side whenever the other team attacks.',
                 'intermediate': 'Keep getting back goal-side and keeping the centre closed.',
                 'advanced': 'Keep the numbers behind the ball and the central lane closed.'},
        'reasons': {
            'back': {'core': 'got enough players goal-side', 'ctx': '',
                     'say': 'got enough players goal-side of the ball when {O} attacked'},
            'box': {'core': 'had enough bodies in the box', 'ctx': 'with the ball near goal', 'sub': 'box',
                    'say': 'had enough players back in the penalty area when the ball came close to goal'},
            'few': {'core': 'had too few players goal-side', 'ctx': 'with the ball in their own half',
                    'say': 'had too few players goal-side with the ball in their own half',
                    'fix': {'development': 'When the other team has the ball in our half, run back between the ball and our '
                                           'goal.',
                            'intermediate': 'When the opponents bring the ball into our half, the players ahead of it should '
                                            'sprint back goal-side first.',
                            'advanced': 'Get numbers behind the ball first: the players ahead of it recover goal-side before '
                                        'anyone steps out to press.'}},
            'open_middle': {'core': 'left the centre open', 'ctx': 'with the ball near goal',
                            'say': 'left nobody covering the centre with the ball near their goal',
                            'fix': {'development': 'When the ball is near our goal, someone always stays central, right in '
                                                   'front of it.',
                                    'intermediate': 'With the ball near our goal, keep a player central in front of it before '
                                                    'anyone goes wide.',
                                    'advanced': 'Close the central lane first when the ball is near the box, then press '
                                                'outward.'}},
            'box_short': {'core': 'were short of players in the box', 'ctx': 'with the ball near goal', 'sub': 'box',
                          'say': 'had too few players in the penalty area when the ball came close to goal',
                          'fix': {'development': 'When the ball is near our goal, everyone nearby gets back into the box to '
                                                 'help.',
                                  'intermediate': 'When the ball gets close to our goal, get players back into the penalty '
                                                  'area.',
                                  'advanced': 'With the ball near the box, recover into the penalty area and defend it with '
                                              'numbers.'}},
        }},
    'team_balance': {
        'lead': 'kept their balance when attacking',
        'none': 'No clear attack left {T} short of cover behind the ball.',
        'scarce': 'There were too few clear {T} attacks, with enough of the team in view, to judge the cover they left '
                  'behind the ball.',
        'keep': {'development': 'Keep leaving someone goal-side whenever the team attacks.',
                 'intermediate': 'Keep two players behind the ball while attacking, one of them central.',
                 'advanced': 'Keep the rest defence and its central screen in place as players join the attack.'},
        'reasons': {
            'cover': {'core': 'kept cover behind the attack', 'ctx': '',
                      'say': {'development': 'kept a player goal-side of the ball while attacking',
                              'intermediate': 'kept players goal-side of the ball while attacking, one of them in the centre',
                              'advanced': 'kept a rest defence behind the ball while attacking, with a central screen'}},
            'exposed': {'core': 'left too few players behind the ball', 'ctx': '',
                        'say': 'left too few players behind the ball while attacking, with more opponents than defenders '
                               'waiting there',
                        'fix': {'development': 'When the team attacks, someone should always stay goal-side of the ball.',
                                'intermediate': 'Before players push on, make sure two stay behind the ball, one of them '
                                                'central.',
                                'advanced': 'Set the rest defence before committing players forward: enough numbers and a '
                                            'central screen behind the ball.'}},
        }},
    'ball_control': {
        'lead': 'looked after the ball',
        'none': 'No spell stood out where {T} lost the ball cheaply in their own half.',
        'scarce': 'There were too few clear spells of {T} possession to judge how well they kept the ball.',
        'keep': {'development': 'Keep the ball close to a team-mate in our own half.',
                 'intermediate': 'Keep looking after the ball in our own half before taking risks.',
                 'advanced': 'Keep securing the ball in our own half and taking the risks higher up.'},
        'reasons': {
            'kept': {'core': 'kept the ball for long spells', 'ctx': '', 'say': 'kept the ball for long spells'},
            'forward': {'core': 'moved the ball well up the pitch', 'ctx': '',
                        'say': 'moved the ball well forward during their spells on it'},
            'cheap': {'core': 'lost the ball within moments', 'ctx': 'in their own half',
                      'say': 'lost the ball within moments of getting it in their own half',
                      'fix': {'development': 'In our own half, keep the ball with a team-mate close by before trying to go '
                                             'forward.',
                              'intermediate': 'In our own half, keep the ball a little longer and take the safe pass before '
                                              'taking a risk.',
                              'advanced': 'Secure possession in our own half and save the riskier passes for further up the '
                                          'pitch.'}},
        }},
    'attacking_support': {
        'lead': 'supported the player on the ball',
        'none': 'No clear moment stood out where the player on the ball was left without a pass.',
        'scarce': 'There were too few clear moments of a {T} player on the ball, with team-mates in view, to judge the '
                  'support around them.',
        'keep': {'development': 'Keep giving the player with the ball someone to pass to.',
                 'intermediate': 'Keep two open passing options around the ball.',
                 'advanced': 'Keep offering passes at different distances, including one forward.'},
        'reasons': {
            'options': {'core': 'gave the player on the ball someone to pass to', 'ctx': '',
                        'say': 'gave the player on the ball open team-mates to pass to'},
            'isolated': {'core': 'left the player on the ball with nobody to pass to', 'ctx': 'under pressure',
                         'say': 'left the player on the ball under pressure with nobody open to pass to',
                         'fix': {'development': 'When a team-mate has the ball, get close and free so they can pass to you.',
                                 'intermediate': 'When a team-mate is pressed, move into a space where the pass to you is '
                                                 'open, close enough to help.',
                                 'advanced': 'Give a pressed team-mate two options on different lines, with the passing '
                                             'lanes open.'}},
            'one_option': {'core': 'left the player on the ball with only one pass', 'ctx': 'under pressure',
                           'say': 'left the player on the ball under pressure with only one passing option',
                           'fix': {'development': 'Help the player with the ball: be close and free for a pass.',
                                   'intermediate': 'Get a second player close to a pressed team-mate, so there is more than '
                                                   'one pass on.',
                                   'advanced': 'Around a pressed team-mate, offer a second option on a different line so the '
                                               'press can be played through.'}},
            'no_option': {'core': 'left the player on the ball with nobody to pass to', 'ctx': '',
                          'say': 'left the player on the ball with nobody open to pass to',
                          'fix': {'development': 'Move away from your marker so the player with the ball can pass to you.',
                                  'intermediate': 'Move off your marker into an open lane so the player on the ball always '
                                                  'has a pass.',
                                  'advanced': 'Make the passing lanes: move off markers so the ball can always be played '
                                              'on.'}},
        }},
    'transitions': {
        'lead': 'reacted well when the ball changed hands',
        'none': 'No change of possession stood out where {T} were slow to react.',
        'scarce': 'There were too few clear changes of possession to judge how {T} reacted when they won the ball or lost '
                  'the ball.',
        'keep': {'development': 'Keep reacting the same way: back when the team has lost the ball, forward when it has won '
                                'the ball.',
                 'intermediate': 'Keep that speed of reaction, with the nearest player pressing as soon as the ball is lost.',
                 'advanced': 'Keep counter-pressing or recovering at once on a loss, and playing forward quickly after a '
                             'regain.'},
        'reasons': {
            'press': {'sub': 'loss', 'core': 'pressed the ball straight away', 'ctx': 'after a loss',
                      'say': 'pressed the ball straight after losing it'},
            'recover': {'sub': 'loss', 'core': 'got goal-side quickly', 'ctx': 'after a loss',
                        'say': 'got players back goal-side within seconds of losing the ball'},
            'forward': {'sub': 'gain', 'core': 'went forward quickly', 'ctx': 'once they won the ball',
                        'say': 'moved the ball forward quickly once they had won the ball'},
            'support_run': {'sub': 'gain', 'core': 'had players running forward', 'ctx': 'once they won the ball',
                            'say': 'had players running forward as soon as they won the ball'},
            'slow': {'sub': 'loss', 'core': 'were slow to get goal-side', 'ctx': 'after a loss',
                     'say': 'were slow to get back goal-side after losing the ball, as the opponents broke forward',
                     'fix': {'development': 'When the team has lost the ball, run back towards our goal straight away.',
                             'intermediate': 'Once the ball is lost, the nearest player presses it and everyone else gets '
                                             'goal-side within five seconds.',
                             'advanced': 'On a loss, decide at once: counter-press the ball or recover goal-side on the '
                                         'inside line.'}},
            'gave_back': {'sub': 'gain', 'core': 'gave the ball straight back', 'ctx': 'after winning it in their own half',
                          'say': 'lost the ball again straight after winning it in their own half',
                          'fix': {'development': 'When the team has won the ball, keep it first with a short pass to a '
                                                 'team-mate.',
                                  'intermediate': 'After winning the ball in our own half, make the first pass a safe one.',
                                  'advanced': 'After a regain, secure the first pass before looking to play forward.'}},
        }},
    'positional_coordination': {
        'lead': {'development': 'spread out instead of all chasing the ball', 'intermediate': 'moved together as a unit',
                 'advanced': 'moved together as a unit'},
        'none': 'No clear moment stood out where the back line split or players crowded the ball.',
        'scarce': {'development': 'There were too few clear moments with enough of {T} in view to judge how they spread out '
                                  'around the ball.',
                   'intermediate': 'There were too few clear moments with {T}\'s back line in view to judge how they moved '
                                   'as a unit.',
                   'advanced': 'There were too few clear moments with {T}\'s back line in view to judge how they moved as '
                               'a unit.'},
        'keep': {'development': 'Keep finding your own space, with only one or two pressing the ball.',
                 'intermediate': 'Keep the back line moving together and level.',
                 'advanced': 'Keep the back line and the other units moving together relative to the ball.'},
        'reasons': {
            'level': {'core': 'kept the back line level', 'ctx': '',
                      'say': 'kept the back line level, moving up and back together'},
            'spaced': {'sub': 'crowd', 'core': 'spread out around the ball', 'ctx': '',
                       'say': 'spread out, with only a few players going to the ball'},
            'uneven': {'core': 'let the back line split', 'ctx': '',
                       'say': 'let the back line split, with defenders at different heights while the ball was in front '
                              'of them',
                       'fix': {'development': 'The defenders should stay in a line together.',
                               'intermediate': 'The back line should move up and back together and stay level.',
                               'advanced': 'Move the back line as one unit relative to the ball, keeping the distances '
                                           'between defenders.'}},
            'crowded': {'sub': 'crowd', 'core': 'crowded around the ball', 'ctx': '',
                        'say': 'crowded too many players around the ball',
                        'fix': {'development': 'When the ball comes near, only the closest one or two go to it; everyone '
                                               'else stays spread out, ready for a pass.',
                                'intermediate': 'One or two players go to the ball; the others hold their positions and keep '
                                                'the passing lanes open.',
                                'advanced': 'Hold the distances between team-mates: only the nearest players engage the '
                                            'ball, the rest keep the shape and the passing lanes.'}},
        }},
    'pressing_cover': {
        'lead': 'backed up their pressing with cover',
        'none': 'No press stood out without a team-mate covering behind it.',
        'scarce': 'There were too few clear moments of {T} pressing the ball to judge the cover behind the presser.',
        'keep': {'development': 'Keep helping behind a team-mate who presses the ball.',
                 'intermediate': 'Keep the second player covering behind the first whenever the team presses.',
                 'advanced': 'Keep every press supported by a cover player on the line to goal.'},
        'reasons': {
            'covered': {'core': 'pressed with a team-mate covering behind', 'ctx': '',
                        'say': 'pressed the ball with a team-mate covering behind'},
            'alone': {'core': 'pressed without cover', 'ctx': '', 'say': 'pressed the ball with nobody covering behind',
                      'fix': {'development': 'When a team-mate presses the ball, the next player helps behind them.',
                              'intermediate': 'When one player presses, the next should take a covering position behind '
                                              'and inside them, on the way to goal.',
                              'advanced': 'No press without cover: the second player sits behind the presser on the line '
                                          'to goal.'}},
            'doubled': {'core': 'sent two players to the same opponent', 'ctx': '',
                        'say': 'sent two players to the same opponent and left another one free',
                        'fix': {'development': 'One player presses the ball, the other helps behind.',
                                'intermediate': 'One presses and the next covers: two on the ball leaves an opponent free.',
                                'advanced': 'Pressing roles: one presses, the next covers the nearest passing option.'}},
        }},
}
# A goal whose breakdown is evidence for a category, in words, by the breakdown finding's type: (stated plainly, worded
# with care for a finding the breakdown only estimated or None). {T} the team, {O} the opponents, {goal} the goal's
# clock, {at} ' at mm:ss' of the finding (or nothing), {who} / {Who} the player it names (never a raw label).
GOAL_WORDS = {
    'scored': {
        'quick_transition': ("{T}'s goal at {goal} came from a quick break, scored soon after they won the ball and before "
                             "{O} could get back.",
                             "{T}'s goal at {goal} appears to have come from a quick break, scored soon after they won the "
                             "ball and before {O} could get back."),
        'direct_progression': ("{T}'s goal at {goal} came from a direct attack that moved the ball quickly towards goal.", None),
        'carry': ("{Who} carried the ball well forward{at}, in the build-up to their goal at {goal}.",
                  "{Who} appears to have carried the ball well forward{at}, in the build-up to their goal at {goal}."),
        'sustained': ("{T}'s goal at {goal} came at the end of a long spell on the ball.",
                      "{T}'s goal at {goal} appears to have come at the end of a long spell on the ball."),
        'run_beyond': ("{Who} made a forward run{at}, in the build-up to their goal at {goal}.", None),
        'numbers': ("At the decisive moment of {T}'s goal at {goal}, they had at least as many players around the ball as "
                    "{O}.", None),
        'space_strike': ("{T}'s goal at {goal} was struck with no {O} outfield player close to the ball.",
                         "{T}'s goal at {goal} seems to have been struck with no {O} outfield player close to the ball."),
        'support_options': ("In the build-up to {T}'s goal at {goal}, the player on the ball had team-mates open to pass to.",
                            "In the build-up to {T}'s goal at {goal}, the player on the ball appears to have had team-mates "
                            "open to pass to."),
        'width': ("The attack that led to {T}'s goal at {goal} used the width of the pitch.", None),
        'penalty_won': ("The penalty for {T}'s goal at {goal} came from an attack that was stopped{at}; watch the challenge "
                        "there on the video.", None),
        'won_loose_ball': ("{T}'s goal at {goal} began with {who} winning a loose ball{at}.",
                           "{T}'s goal at {goal} appears to have begun with {who} winning a loose ball{at}."),
    },
    'conceded': {
        'rest_defence': ("When {T} lost the ball before {O}'s goal at {goal}, too few of their players were behind it.", None),
        'slow_recovery': ("After {T} lost the ball before {O}'s goal at {goal}, their recovery runs did not catch up.", None),
        'no_pressure': ("There was little pressure on the ball as {O} built the attack for their goal at {goal}.", None),
        'cover_beaten': ("{T}'s cover broke down{at}, before {O}'s goal at {goal}: defenders who had been goal-side ended "
                         "up behind the ball.", None),
        'untracked_run': ("A run by {who} was not followed{at}, before {O}'s goal at {goal}.", None),
        'strike_not_closed': ("The shot for {O}'s goal at {goal} was not closed down: no {T} outfield player was close to "
                              "the ball.",
                              "The shot for {O}'s goal at {goal} seems not to have been closed down, with no {T} outfield "
                              "player close to the ball."),
        'outnumbered': ("At the decisive moment of {O}'s goal at {goal}, {T} were outnumbered or only matched around the "
                        "ball.", None),
        'penalty_conceded': ("The penalty for {O}'s goal at {goal} was given away when their attack was stopped{at}; "
                             "PitchIQ cannot see the contact, so watch the challenge on the video.", None),
        'organised_beaten': ("{O}'s goal at {goal} beat an organised {T} defence: the tracking shows no clear breakdown, so "
                             "credit the attack.", None),
        'loose_ball_lost': ("Before {O}'s goal at {goal}, {who} got close to a loose ball{at} but did not keep it or clear "
                            "it.", None),
        'caught_high': ("{T} were caught too far forward before {O}'s goal at {goal}, with hardly anyone between the ball "
                        "and their goal when {O} won it.", None),
    },
}
# A key moment named by a goal's breakdown: what its focus player did ('who', the detector's focus is the actor) or what
# happened ('clause', the focus is not the one the words are about).
MOMENT_WORDS = {
    'run_in_behind': ('who', 'ran in behind the defence'),
    'created_separation': ('who', 'got away from a marker into space'),
    'offered_support': ('who', 'moved to give the player on the ball a passing option'),
    'free_between_lines': ('clause', "an opponent was left free between {T}'s defence and midfield"),
    'press_and_cover': ('who', 'pressed the ball with a team-mate covering behind'),
    'stepped_up_together': ('clause', "{T}'s back line stepped up together"),
    'stepped_out_covered': ('who', 'stepped out of the back line with cover behind'),
    'rotated_to_cover': ('who', 'went forward while a team-mate rotated to cover the space behind'),
    'covered_advance': ('who', 'pushed on with the space behind covered'),
    'recovery_run': ('who', 'made a recovery run'),
    'gap_attacker': ('clause', "a gap opened in {T}'s back line with an attacker in it"),
    'stepped_out_open': ('who', 'stepped out of the back line and nobody filled the space behind'),
    'dropped_off': ('who', 'dropped deeper than the rest of the back line with a runner in front'),
    'carrier_isolated': ('who', 'was pressed on the ball with no team-mate close enough to help'),
    'exposed_channel': ('who', 'pushed on and left the channel behind open'),
    'unseen_channel': ('who', 'pushed on and may have left the channel behind open (partly out of view)'),
    'press_no_cover': ('who', 'pressed the ball with nobody covering behind'),
    'double_press_free': ('clause', "two {T} players pressed the same opponent and left another one free"),
}
# ---------------------------------------------------------------- the goals in the overview
# Goals never change a rating, but the overview and a category's summary never contradict them: a category the breakdowns
# of GOALS_NAMED_MIN or more of a team's conceded goals point to (or of its only one) is among its priorities and never
# among its strengths, and what the goals had in common is said in words (amateur: 'no clear weakness' and transitions
# 'excellent' for a team that lost 0-4, three of the goals straight after it lost a loose ball in midfield; Canada v
# Iceland: Iceland's transitions 'too few to judge', both its goals from them).
GOALS_NAMED_MIN = 2
GOAL_NEUTRAL = ('organised_beaten', 'space_strike')     # 'credit the attack', 'space for the finish': no team action
GOAL_THEMES = {     # by the breakdown finding's type; 'they' is the team
    'scored': {
        'won_loose_ball': 'began with a loose ball they won',
        'quick_transition': 'came from going forward as soon as they won the ball',
        'direct_progression': 'came from a direct attack',
        'carry': 'had a player carrying the ball well forward',
        'run_beyond': 'had a run beyond the defence',
        'support_options': 'had team-mates open to pass to around the ball',
        'numbers': 'had at least as many of their players around the ball as the defence',
        'sustained': 'came from a long spell on the ball',
        'width': 'used the width of the pitch',
        'penalty_won': 'came from a penalty they won',
    },
    'conceded': {
        'loose_ball_lost': 'began with a loose ball they did not keep or clear',
        'rest_defence': 'came when they lost the ball with too few players behind it',
        'caught_high': 'caught them too far forward',
        'slow_recovery': 'came after recovery runs that did not catch up',
        'no_pressure': 'came with little pressure on the ball',
        'cover_beaten': 'got past their last cover',
        'untracked_run': 'came from a run nobody followed',
        'outnumbered': 'found them outnumbered around the ball',
        'strike_not_closed': 'came from a shot nobody closed down',
        'penalty_conceded': 'came from a penalty they gave away',
    },
}
NO_WEAKNESS = ("PitchIQ's rules found no clear weakness in what they could measure; goals, chances and set pieces are not "
               "part of these judgements.")
NO_WEAKNESS_MOMENTS = ("PitchIQ's ratings found no clear weakness in the situations they measure, but the featured moments "
                       "still show things to work on; goals, chances and set pieces are not part of the ratings.")


def _goal_items(goals_section, group):
    """[(goal id, category, finding type)] of the findings in the breakdowns of a team's scored goals (their positives) or
    conceded goals (their improvements), without those that say nothing of the team's own play (GOAL_NEUTRAL)."""
    side = 'positives' if group == 'scored' else 'improvements'
    return [(g.get('id'), it['category'], it.get('type')) for g in (goals_section or {}).get(group) or []
            for it in (g.get('breakdown') or {}).get(side) or [] if it.get('category') and it.get('type') not in GOAL_NEUTRAL]


def _goals_named(goals_section, group):
    """{category: how many of the team's scored or conceded goals point to it}, for the categories they name: by
    GOALS_NAMED_MIN of them or more, or by the only one."""
    n = len((goals_section or {}).get(group) or [])
    by = {}
    for gid, cat, _ in _goal_items(goals_section, group):
        by.setdefault(cat, set()).add(gid)
    return {cat: len(ids) for cat, ids in by.items() if n and len(ids) >= min(GOALS_NAMED_MIN, n)}


def _goal_story(goals_section, group, team, cat=None):
    """What the team's scored or conceded goals had in common, in one sentence: their two most common findings at most,
    each in GOALS_NAMED_MIN of the goals or more (or in the only one); only the findings of category cat with one. ''
    without."""
    n, themes = len((goals_section or {}).get(group) or []), GOAL_THEMES[group]
    by = {}
    for gid, c, kind in _goal_items(goals_section, group):
        if kind in themes and (cat is None or c == cat):
            by.setdefault(kind, set()).add(gid)
    order = list(themes)
    top = sorted(((k, len(v)) for k, v in by.items() if len(v) >= min(GOALS_NAMED_MIN, n)),
                 key=lambda kv: (-kv[1], order.index(kv[0])))[:2]
    if not n or not top:
        return ''
    (k1, c1), rest = top[0], top[1:]
    if n == 1:
        return f"{'The goal '+team+' conceded' if group == 'conceded' else team+chr(39)+'s goal'} {themes[k1]}."
    whole = 'both' if n == 2 else f'all {vc.count(n)}'
    if group == 'conceded':
        head = f"{vc.cap(whole)} goals {team} conceded" if c1 == n else f"{vc.cap(vc.count(c1))} of the {vc.count(n)} goals {team} conceded"
    else:
        head = f"{vc.cap(whole)} of {team}'s goals" if c1 == n else f"{vc.cap(vc.count(c1))} of {team}'s {vc.count(n)} goals"
    text = f"{head} {themes[k1]}"
    if rest:
        k2, c2 = rest[0]
        text += f", and {whole if c2 == n else vc.count(c2)} {themes[k2]}"
    return text+'.'


def _goal_said(cat, score, goals_section, team):
    """What the goals say of a category, added to its summary: the conceded goals that name it ('Even so, ...' after a
    good rating), then the scored ones; '' when they do not name it."""
    out = []
    for group in ('conceded', 'scored'):
        if cat in _goals_named(goals_section, group):
            text = _goal_story(goals_section, group, team, cat)
            if text and group == 'conceded' and score is not None and score >= 60:
                text = 'Even so, '+text[0].lower()+text[1:]
            if text:
                out.append(text)
    return ' '.join(out)


def with_moments(sec):
    """The section with its 'no clear weakness' sentence saying that the featured moments still show things to work on
    (the report calls it when it features improvements: BAR-RMA, 'no clear weakness' next to six of them)."""
    ov = (sec or {}).get('overview') if isinstance(sec, dict) else None
    if not isinstance(ov, dict) or NO_WEAKNESS not in (ov.get('text') or ''):
        return sec
    return dict(sec, overview=dict(ov, text=ov['text'].replace(NO_WEAKNESS, NO_WEAKNESS_MOMENTS)))


def _band_index(band):
    return BAND_KEYS.index(band) if band in BAND_KEYS else 1


def _th(name, band):
    return T[name][_band_index(band)]


def label_of(score):
    for lo, word in LABELS:
        if score >= lo:
            return word
    return LABELS[-1][1]


def wilson(pos, n, z=WILSON_Z):
    if n <= 0:
        return None
    p = pos/n
    den = 1+z*z/n
    mid = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return [round(100*max(0.0, mid-half), 1), round(100*min(1.0, mid+half), 1)]


# ---------------------------------------------------------------- scan (measurements only)
def _gap_dm(engine, team, pids, dep, s):
    """Median depth of the central midfielders (DM / CM) minus that of the defenders (role line D), or None."""
    dd, mm = [], []
    for k, p in enumerate(pids):
        r = engine.role(team, int(p), s)
        if not r or r.get('confidence') == 'low':
            continue
        if r['line'] == 'D':
            dd.append(float(dep[k]))
        elif r['role'] in ('DM', 'CM'):
            mm.append(float(dep[k]))
    if len(dd) >= 3 and len(mm) >= 2:
        return float(np.median(mm)-np.median(dd)), [float(x) for x in dd]
    return None, ([float(x) for x in dd] if len(dd) >= 3 else None)


def _scan_team(engine, team):
    d, ctx = engine.data, engine.ctx[team]
    code = 1 if team == 'A' else 2
    cols = {k: [] for k in ('shape', 'defence', 'balance', 'support', 'press', 'coord')}
    live = engine.live(team)
    grid = live[live % STEP == 0]
    for s in grid:
        s = int(s)
        t = round(float(d.t[s]), 2)
        phase = int(ctx.phase[s])
        settled = bool(ctx.settled[s])
        rows, pids = ctx.players(s)
        orows, opids = ctx.opponents(s)
        n = len(rows)
        if n < 4:
            continue
        dep, lat = ctx.depth(d.x[rows], s), ctx.lateral(d.y[rows], s)
        odep = ctx.depth(d.x[orows], s) if len(orows) else np.zeros(0)
        ball = cm.ball_at(d, s)
        bd = bl = None
        if ball:
            bd, bl = float(ctx.depth(ball[0], s)), float(ctx.lateral(ball[1], s))
        if n >= 8 and phase in (cx.OWN, cx.OPP):
            gap, line = _gap_dm(engine, team, pids, dep, s)
            cols['shape'].append([t, s, phase, round(float(dep.max()-dep.min()), 1), round(float(lat.max()-lat.min()), 1),
                                  None if gap is None else round(gap, 1), n])
            if phase == cx.OPP and line is not None and bd is not None:
                cols['coord'].append([t, s, 'line', round(max(line)-min(line), 1), round(bd-max(line), 1), n])
        if bd is not None and n >= 6:
            near = int(np.sum(np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1]) <= 8.0))
            if n >= 2:
                xy = np.stack([d.x[rows], d.y[rows]], 1)
                dist = np.hypot(xy[:, None, 0]-xy[None, :, 0], xy[:, None, 1]-xy[None, :, 1])
                np.fill_diagonal(dist, np.inf)
                nt = float(np.median(dist.min(axis=1)))
            else:
                nt = None
            cols['coord'].append([t, s, 'crowd', near, None if nt is None else round(nt, 1), n])
        if phase == cx.OPP and settled and bd is not None and n >= 6 and bd <= 70:
            if bd < NEAR_GOAL_M:
                box = int(np.sum((dep <= 18.5) & (np.abs(lat) <= 22.0)))
                cols['defence'].append([t, s, None, box, round(bd, 1), n])
            else:
                gs = dep < bd
                central = int(np.sum(gs & (np.abs(lat) <= 12.0))) if bd <= 40 else None
                cols['defence'].append([t, s, int(gs.sum()), central, round(bd, 1), n])
        if phase == cx.OWN and settled and bd is not None and n >= 8 and bd >= 40:
            rest = dep <= bd-REST_BEHIND_M
            cols['balance'].append([t, s, int(rest.sum()), int(np.sum(rest & (np.abs(lat) <= 15.0))),
                                    int(np.sum(odep < bd-REST_BEHIND_M)) if len(odep) else 0, round(bd, 1), n])
        if phase == cx.OWN and settled:
            c = int(d.possCarrier[s])
            if c >= 0 and d.team_of[c] == code:
                ci = cm.row_of(d, s, c)
                if ci >= 0:
                    cxp, cyp = float(d.x[ci]), float(d.y[ci])
                    b = d.ball[s]
                    ok = not (np.all(np.isfinite(b)) and d.ballState[s] == 1 and math.hypot(b[0]-cxp, b[1]-cyp) > pr.BALL_M)
                    cdep = float(ctx.depth(cxp, s))
                    if ok and cdep >= 30:
                        ox, oy = d.x[orows], d.y[orows]
                        opts = fwd = 0
                        for i, p in zip(rows, pids):
                            if int(p) == c:
                                continue
                            dist = math.hypot(float(d.x[i])-cxp, float(d.y[i])-cyp)
                            if 5.0 <= dist <= 25.0 and not geo.lane_blocked(ox, oy, cxp, cyp, float(d.x[i]), float(d.y[i]), width=2.5):
                                opts += 1
                                fwd += int(float(ctx.depth(float(d.x[i]), s)) > cdep+2)
                        pressed = bool(len(orows) and float(np.min(np.hypot(ox-cxp, oy-cyp))) <= 3.0)
                        cols['support'].append([t, s, opts, fwd, int(pressed), round(cdep, 1), n])
        if phase == cx.OPP and settled:
            got = pr._sample(engine, team, s)
            if got:
                rec = got[0][1]
                cols['press'].append([t, s, rec['kind'], round(rec['carrierDepth'], 1), n])
            else:
                kind = _pressing_neutral(engine, team, s)
                if kind:
                    cols['press'].append([t, s, kind[0], round(kind[1], 1), n])
    return cols


def _pressing_neutral(engine, team, s):
    """('pressure_other', carrier depth) when the team pressed the opponents' named carrier at s but the pressure detector
    named no kind (cover in the wider cone, or the carrier far from goal): eligible and neutral; else None."""
    d, ctx = engine.data, engine.ctx[team]
    c = int(d.possCarrier[s])
    if c < 0 or d.team_of[c] != (2 if team == 'A' else 1):
        return None
    ci = cm.row_of(d, s, c)
    if ci < 0:
        return None
    cxp, cyp = float(d.x[ci]), float(d.y[ci])
    b = d.ball[s]
    if np.all(np.isfinite(b)) and d.ballState[s] == 1 and math.hypot(b[0]-cxp, b[1]-cyp) > pr.BALL_M:
        return None
    idx, _ = ctx.players(s)
    if len(idx) < 4:
        return None
    dist = np.hypot(d.x[idx]-cxp, d.y[idx]-cyp)
    k = int(np.argmin(dist))
    vx, vy = np.nan_to_num(d.vx[idx[k]]), np.nan_to_num(d.vy[idx[k]])
    closing = (vx*(cxp-d.x[idx[k]])+vy*(cyp-d.y[idx[k]]))/max(float(dist[k]), 1e-6)
    if not (dist[k] <= pr.PRESS_M or (dist[k] <= pr.CLOSING_M and closing >= pr.CLOSING_V)):
        return None
    pts = geo.disc_points(cxp, cyp, pr.VIEW_RADIUS_M)
    if geo.visible_share(d.view[s], pts[0], pts[1], d.length, d.width) < pr.VIEW_SHARE:
        return None
    return 'pressure_other', float(ctx.depth(cxp, s))


def _spells(engine, team, rec2):
    """The team's possession spells (possession v2 runs joined over gaps of 3 s or less in which nobody is named) in
    play: [t0, t1, named seconds, start depth, best progression, end ('lost' / 'stop' / 'end'), loss depth, observed
    seconds, after a stop]. A spell is split into its open-play pieces (the context's DEAD phase: a stoppage, a set piece
    being taken, the wait after a whistle the match state saw late): a piece that ends where play stopped ends 'stop', one
    that began after a stop says so (it is never a ball won and lost at once: Barcelona v Real Madrid 03:03 was lost 8 s
    after a free kick), and a spell with no open play is left out (PSG v Bayern 15:18: 'lost within moments' was the
    ball picked up in the wait after a foul)."""
    from . import goals as gl
    p = gl._possession(rec2)
    if p is None:
        return None
    cols, _ = p
    d, ctx = engine.data, engine.ctx[team]
    code, other = (0, 1) if team == 'A' else (1, 0)
    st, t0, t1 = cols['state'].astype(int), cols['t0'], cols['t1']
    design = cols['designation'].astype(int) if len(cols.get('designation', [])) == len(st) else np.zeros(len(st), int)
    out, i, n = [], 0, len(st)
    while i < n:
        if st[i] != code:
            i += 1
            continue
        a, named, j, gap, seen = float(t0[i]), 0.0, i, 0.0, 0.0
        last = i
        while j < n:
            c = st[j]
            if c == code:
                named += float(t1[j]-t0[j])
                if design[j] == 1:
                    seen += float(t1[j]-t0[j])
                last, gap = j, 0.0
            elif c in (2, 3, 4):
                gap += float(t1[j]-t0[j])
                if gap > 3.0:
                    break
            else:
                break
            j += 1
        b = float(t1[last])
        nxt = st[j] if j < n else None
        end = 'lost' if nxt == other else ('stop' if nxt is not None and nxt >= 5 else 'end')
        s0, s1 = d.sample_at(a), d.sample_at(b)
        live = (ctx.phase[s0:s1+1] != cx.DEAD).astype(np.int8)
        edges = np.flatnonzero(np.diff(np.concatenate(([0], live, [0]))))
        for p0, p1 in zip(edges[::2], edges[1::2]-1):       # each run of open play in the spell: its first, last sample
            k0, k1 = s0+int(p0), s0+int(p1)
            pa, pb = (a if k0 == s0 else max(a, float(d.t[k0]))), (b if k1 == s1 else min(b, float(d.t[k1])))
            if k0 == s0 and k1 == s1:
                pn, ps = named, seen
            else:
                pn = sum(max(0.0, min(float(t1[k]), pb)-max(float(t0[k]), pa)) for k in range(i, last+1) if st[k] == code)
                ps = sum(max(0.0, min(float(t1[k]), pb)-max(float(t0[k]), pa)) for k in range(i, last+1)
                         if st[k] == code and design[k] == 1)
            deps = []
            for s in range(k0, k1+1, 2):
                ball = cm.ball_at(d, s)
                if ball and d.calibrated[s] and ctx.dir[s] != 0:
                    deps.append(float(ctx.depth(ball[0], s)))
            if pn >= 1.0:
                out.append([round(pa, 2), round(pb, 2), round(pn, 1), round(deps[0], 1) if deps else None,
                            round(max(deps)-deps[0], 1) if len(deps) >= 2 else None, end if k1 == s1 else 'stop',
                            round(deps[-1], 1) if deps else None, round(ps, 2), bool(k0 > s0)])
        i = j if j > i else i+1
    return out


def _transitions(engine, team, rec2):
    """[kind ('loss' / 'gain'), t, measurements] at possession v2's supported changes involving the team, in play."""
    d, ctx = engine.data, engine.ctx[team]
    out = []
    for c in (rec2 or {}).get('changes') or []:
        if not c.get('supported', True):
            continue
        if c.get('from') == team:
            kind, t = 'loss', c.get('lostAt')
        elif c.get('to') == team:
            kind, t = 'gain', c.get('wonAt')
        else:
            continue
        if not isinstance(t, (int, float)):
            continue
        s0, s5 = d.sample_at(float(t)), d.sample_at(float(t)+5.0)
        if s5 <= s0 or not (d.calibrated[s0] and d.calibrated[s5]) or ctx.dir[s0] == 0 or ctx.phase[s0] == cx.DEAD:
            continue
        b0, b5 = cm.ball_at(d, s0), cm.ball_at(d, s5)
        r0, _ = ctx.players(s0)
        r5, _ = ctx.players(s5)
        if not (b0 and b5) or len(r0) < 6 or len(r5) < 6:
            continue
        d0, d5 = float(ctx.depth(b0[0], s0)), float(ctx.depth(b5[0], s5))
        if kind == 'loss':
            g0 = int(np.sum(ctx.depth(d.x[r0], s0) < d0))
            g5 = int(np.sum(ctx.depth(d.x[r5], s5) < d5))
            press = False
            for s in range(d.sample_at(float(t)+PRESS_FROM_S), min(d.samples-1, d.sample_at(float(t)+3.0))+1):
                b = cm.ball_at(d, s)
                rr, _ = ctx.players(s)
                if b and len(rr) and float(np.min(np.hypot(d.x[rr]-b[0], d.y[rr]-b[1]))) <= 3.5:
                    press = True
                    break
            out.append(['loss', round(float(t), 2), {'g0': g0, 'g5': g5, 'advance': round(d0-d5, 1), 'press': press,
                                                     'n': int(min(len(r0), len(r5))), 'depth': round(d0, 1)}])
        else:
            kept = _kept(rec2, team, float(t), 3.0)
            if not kept:
                d5 = d0                                 # what the ball did after the team lost it again is not its progress
            movers = 0
            _, p0 = ctx.players(s0)
            pos0 = {int(p): float(ctx.depth(float(d.x[i]), s0)) for i, p in zip(r0, p0)}
            _, p5 = ctx.players(s5)
            for i, p in zip(r5, p5):
                if int(p) in pos0 and float(ctx.depth(float(d.x[i]), s5))-pos0[int(p)] >= 8.0:
                    movers += 1
            out.append(['gain', round(float(t), 2), {'progress': round(d5-d0, 1), 'kept': kept, 'movers': movers,
                                                     'n': int(min(len(r0), len(r5))), 'depth': round(d0, 1)}])
    return out


def _kept(rec2, team, t, seconds):
    """Did possession v2 keep naming the team (no run of the other team) for `seconds` after t?"""
    from . import goals as gl
    p = gl._possession(rec2)
    if p is None:
        return False
    cols, _ = p
    other = 1 if team == 'A' else 0
    sel = (cols['state'] == other) & (cols['t1'] > t+.2) & (cols['t0'] < t+seconds)
    return not bool(np.any(sel))


def scan(engine, rec2):
    """Every measurement the ratings use, both teams (no rating, no level): see the module doc."""
    data = engine.data
    out = {'version': SCAN_VERSION, 'teams': {}}
    for team in 'AB':
        ctx = engine.ctx[team]
        live = engine.live(team)
        cols = _scan_team(engine, team)
        cols['spells'] = _spells(engine, team, rec2)
        cols['transitions'] = _transitions(engine, team, rec2)
        step = float(np.median(np.diff(data.t))) if data.samples > 1 else .2
        cols['liveSeconds'] = round(len(live)*step, 1)
        named = (ctx.phase == cx.OWN) | (ctx.phase == cx.OPP)
        own = float(np.sum(ctx.phase == cx.OWN))
        cols['possession'] = {'share': round(own/max(1.0, float(named.sum())), 3) if named.sum() else None,
                              'namedOfLive': round(float(named.sum())/max(1, int(np.sum(ctx.phase != cx.DEAD))), 3)}
        out['teams'][team] = cols
    return out


# ---------------------------------------------------------------- rating
def _status_samples(cat, cols, band):
    """[(t, s, status +1 / -1 / 0, weight, note)] of a sample-based category's eligible samples for the band."""
    th = {k: _th(k, band) for k in T}
    out = []
    if cat == 'team_shape':
        for t, s, phase, length, width, gap, n in cols['shape']:
            rel = min(1.0, n/10)
            if phase == cx.OPP:
                if length >= th['shape_len_bad'] or (gap is not None and gap >= th['shape_gap_bad']):
                    st = -1
                elif length <= th['shape_len_good'] and (gap is None or gap <= th['shape_gap_good']):
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('opp', length, width, gap)))
            else:
                if width <= th['shape_wid_bad'] or length >= th['shape_len_own_bad']:
                    st = -1
                elif width >= th['shape_wid_good']:
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('own', length, width, gap)))
    elif cat == 'defensive_organisation':
        for t, s, g, central, bd, n in cols['defence']:
            rel = min(1.0, n/10)*(1.5 if bd <= 35 else 1.0 if bd <= 52.5 else .6)
            if g is None:                     # the ball near the goal: players in the penalty area (central = that count)
                st = -1 if central <= th['def_box_bad'] else (1 if central >= th['def_box_good'] else 0)
            elif (g <= th['def_goal_side_bad'] and bd <= 52.5) or (central is not None and bd <= 35 and central == 0):
                st = -1
            elif g >= th['def_goal_side_good'] and (central is None or central >= th['def_central_good']):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (g, central, bd)))
    elif cat == 'team_balance':
        for t, s, rest, central, opp_high, bd, n in cols['balance']:
            rel = min(1.0, n/10)*(1.3 if bd >= 70 else 1.0)
            if rest < th['bal_rest_min'] and opp_high >= rest+1:
                st = -1
            elif rest >= th['bal_rest_good'] and (band == 'development' or central >= 1):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (rest, central, opp_high, bd)))
    elif cat == 'attacking_support':
        for t, s, opts, fwd, pressed, cdep, n in cols['support']:
            rel = min(1.0, n/10)*(1.3 if cdep >= 70 else 1.0)
            if (opts == 0 and pressed) or (band != 'development' and opts <= 1 and (pressed or opts == 0)):
                st = -1
            elif opts >= th['sup_options_good'] and (band != 'advanced' or fwd >= 1):
                st = 1
            else:
                st = 0
            out.append((t, s, st, rel, (opts, fwd, pressed, cdep)))
    elif cat == 'pressing_cover':
        for t, s, kind, cdep, n in cols['press']:
            rel = min(1.0, n/10)*(1.3 if cdep <= 35 else 1.0)
            if kind == 'press_and_cover':
                st = 1
            elif kind == 'press_no_cover' or (kind == 'double_press_free' and band != 'development'):
                st = -1
            else:
                st = 0
            out.append((t, s, st, rel, (kind, cdep)))
    elif cat == 'positional_coordination':
        for t, s, kind, a, b, n in cols['coord']:
            rel = min(1.0, n/10)
            if kind == 'crowd':
                near, nt = a, b
                if near >= 5:
                    st = -1
                elif band == 'development' and 1 <= near <= 3 and nt is not None and nt >= 6:
                    st = 1
                else:
                    st = 0
                if band != 'development' and st == 0:
                    continue                          # above the development band crowding only counts against
                out.append((t, s, st, rel, ('crowd', near, nt)))
            elif band != 'development':
                spread, ahead = a, b
                if spread >= th['coord_spread_bad'] and ahead >= 5:
                    st = -1
                elif spread <= th['coord_spread_good']:
                    st = 1
                else:
                    st = 0
                out.append((t, s, st, rel, ('line', spread, ahead)))
    return out


def _status_events(cat, cols, band):
    """[(t, None, status, weight, note)] of an event category's events for the band."""
    th = {k: _th(k, band) for k in T}
    out = []
    if cat == 'ball_control':
        for t0, t1, named, d0, prog, end, d_end, *rest in cols.get('spells') or []:
            dur = t1-t0
            seen = rest[0] if rest else named
            restarted = len(rest) > 1 and bool(rest[1])         # began after a stop: never 'won it and lost it at once'
            rel = 1.0 if named >= .7*dur else .7
            if (end == 'lost' and dur <= 3.0 and d_end is not None and d_end <= 52.5 and seen >= OBSERVED_MIN_S
                    and not restarted):
                st = -1
            elif dur >= th['bc_retain_s'] or (prog is not None and prog >= 15):
                st = 1
            else:
                st = 0
            out.append((t0, None, st, rel, (round(dur, 1), prog, end, d_end)))
    elif cat == 'transitions':
        for kind, t, m in cols.get('transitions') or []:
            rel = min(1.0, m['n']/10)
            if kind == 'loss':
                if m['advance'] <= -20 and not m['press']:
                    continue                           # the ball went 20 m+ away from goal: nothing to recover from
                if m['press'] or m['g5'] >= th['tr_goal_side_good']:
                    st = 1
                elif m['g5'] <= th['tr_goal_side_bad'] and m['advance'] >= 15:
                    st = -1
                else:
                    st = 0
            else:
                if not m['kept'] and m['depth'] <= 52.5:
                    st = -1
                elif (m['progress'] >= TR_FORWARD_M and m['kept']) or m['movers'] >= 2:
                    st = 1
                else:
                    st = 0
            out.append((t, None, st, rel, (kind, m)))
    return out


def situations(samples, event=False):
    """Samples grouped into situations (consecutive within JOIN_S, at most SITUATION_MAX_S): [(t0, t1, key sample index
    into samples, status, weight, n samples)]; an event is its own situation."""
    out = []
    if event:
        for k, (t, s, st, w, note) in enumerate(samples):
            out.append((t, t, k, st, w, 1))
        return out
    cur = []

    def close(group):
        pos = sum(1 for k in group if samples[k][2] > 0)
        con = sum(1 for k in group if samples[k][2] < 0)
        st = 1 if pos > con else (-1 if con > pos else 0)
        decided = [k for k in group if samples[k][2] == st] or group
        key = decided[len(decided)//2]
        out.append((samples[group[0]][0], samples[group[-1]][0], key, st, float(np.mean([samples[k][3] for k in group])), len(group)))
    for k, smp in enumerate(samples):
        if cur and (smp[0]-samples[cur[-1]][0] > JOIN_S or smp[0]-samples[cur[0]][0] >= SITUATION_MAX_S):
            close(cur)
            cur = []
        cur.append(k)
    if cur:
        close(cur)
    return out


def _example_text(cat, note, positive):
    """What was measured at an example, in words."""
    if cat == 'team_shape':
        phase, length, width, gap = note
        if phase == 'opp':
            g = f", back line to midfield {gap:.0f} m" if gap is not None else ''
            return (f"{'Compact' if positive else 'Stretched'} without the ball: {length:.0f} m from back to front{g}.")
        return f"{'Spread' if positive else 'Narrow or stretched'} with the ball: {width:.0f} m wide, {length:.0f} m long."
    if cat == 'defensive_organisation':
        g, central, bd = note
        if g is None:
            return f"{central} outfield player{'s' if central != 1 else ''} in the penalty area with the ball {bd:.0f} m from goal."
        c = f", {central} of them central" if central is not None else ''
        return f"{g} outfield player{'s' if g != 1 else ''} goal-side{c} with the ball {bd:.0f} m from goal."
    if cat == 'team_balance':
        rest, central, opp_high, bd = note
        return (f"{rest} player{'s' if rest != 1 else ''} behind the ball ({central} central) against {opp_high} "
                f"opponent{'s' if opp_high != 1 else ''} left forward, ball {bd:.0f} m out.")
    if cat == 'attacking_support':
        opts, fwd, pressed, cdep = note
        return f"{opts} open option{'s' if opts != 1 else ''} for the carrier ({fwd} forward){', under pressure' if pressed else ''}."
    if cat == 'pressing_cover':
        kind, cdep = note
        return {'press_and_cover': 'Pressure on the carrier with a covering player behind.',
                'press_no_cover': 'Pressure on the carrier with nobody covering behind.',
                'double_press_free': 'Two players pressed the carrier while an opponent stood free nearby.'}.get(kind, 'Pressure on the carrier.')
    if cat == 'positional_coordination':
        if note[0] == 'crowd':
            return f"{note[1]} team-mate{'s' if note[1] != 1 else ''} within 8 m of the ball."
        return f"Back line {note[1]:.0f} m deep from its deepest to its highest defender."
    if cat == 'ball_control':
        dur, prog, end, d_end = note[:4]
        p = f", {prog:.0f} m forward" if prog is not None and prog >= 5 else ''
        e = {'lost': ', then lost', 'stop': ', until play stopped', 'end': ''}[end]
        where = f" {d_end:.0f} m from the own goal" if end == 'lost' and d_end is not None else ''
        return f"Possession kept {dur:.0f} s{p}{e}{where}."
    if cat == 'transitions':
        kind, m = note
        if kind == 'loss':
            if m['press']:
                return f"After losing the ball: pressure on it within 3 s ({m['g5']} goal-side 5 s later)."
            move = (f"as the ball moved {m['advance']:.0f} m towards goal" if m['advance'] >= 1 else
                    f"as the ball went {-m['advance']:.0f} m away from goal" if m['advance'] <= -1 else 'with the ball where it was')
            return f"After losing the ball: {m['g5']} goal-side 5 s later {move}."
        if not m['kept']:
            return f"After winning the ball: lost again within 3 s, {m['depth']:.0f} m from the own goal."
        prog = m['progress']
        moved = (f"{prog:.0f} m forward in 5 s" if prog >= 1 else f"the ball {-prog:.0f} m back after 5 s" if prog <= -1 else
                 'the ball no further forward after 5 s')
        return f"After winning the ball: {moved}, {m['movers']} player{'s' if m['movers'] != 1 else ''} running forward."
    return ''


def _fmt(text, tw, ow):
    """A WORDS text with {T} the team and {O} the opponents (plain replace: no other brace is read)."""
    return text.replace('{T}', tw).replace('{O}', ow)


def _by_band(value, band):
    return (value.get(band) or value.get('intermediate')) if isinstance(value, dict) else value


def _mmss(t):
    t = max(0.0, float(t))
    return f'{int(t//60):02d}:{int(t % 60):02d}'


def _and(items, word='and'):
    """'a', 'a and b', 'a, b and c'."""
    items = [x for x in items if x]
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}" if items else ''


def _reason(cat, note, st, band):
    """What a decided sample's measurements say, by the same rule that decided it: a key of WORDS[cat]['reasons'] (None
    for a neutral sample)."""
    if not st or note is None:
        return None
    if cat == 'team_shape':
        phase, length, width, gap = note
        if phase == 'opp':
            return 'compact' if st > 0 else ('long' if length >= _th('shape_len_bad', band) else 'split')
        return 'wide' if st > 0 else ('narrow' if width <= _th('shape_wid_bad', band) else 'deep')
    if cat == 'defensive_organisation':
        g, central, bd = note
        if g is None:
            return 'box' if st > 0 else 'box_short'
        if st > 0:
            return 'back'
        return 'few' if g <= _th('def_goal_side_bad', band) and bd <= 52.5 else 'open_middle'
    if cat == 'team_balance':
        return 'cover' if st > 0 else 'exposed'
    if cat == 'ball_control':
        prog = note[1]
        return ('forward' if prog is not None and prog >= 15 else 'kept') if st > 0 else 'cheap'
    if cat == 'attacking_support':
        opts, fwd, pressed, cdep = note
        if st > 0:
            return 'options'
        return 'isolated' if opts == 0 and pressed else ('one_option' if pressed else 'no_option')
    if cat == 'transitions':
        kind, m = note
        if kind == 'loss':
            return ('press' if m['press'] else 'recover') if st > 0 else 'slow'
        return ('forward' if m['progress'] >= TR_FORWARD_M and m['kept'] else 'support_run') if st > 0 else 'gave_back'
    if cat == 'positional_coordination':
        if note[0] == 'crowd':
            return 'spaced' if st > 0 else 'crowded'
        return 'level' if st > 0 else 'uneven'
    if cat == 'pressing_cover':
        return 'covered' if st > 0 else ('doubled' if note[0] == 'double_press_free' else 'alone')
    return None


def _zone(depth):
    """Where the team had the ball, from its distance to the team's own goal (m), in words."""
    if depth is None:
        return ''
    return ('close to their own box' if depth < 20 else 'deep in their own half' if depth < 35 else 'in their own half'
            if depth <= 52.5 else "in the opponents' half" if depth < 70 else 'in the attacking third')


def _ball_where(bd, ow):
    """Where the opponents had the ball, from its distance to the defending team's goal (m), in words."""
    return ('with the ball close to their box' if bd < 25 else 'with the ball in their defensive third' if bd <= 35 else
            'with the ball in their own half' if bd <= 52.5 else f'with {ow} still in their own half')


def _example_words(cat, note, positive, band, ow='the opponents', tw='the team'):
    """An example in words: examples[].text and the caption its evidence carries (the numbers: _example_text)."""
    if cat == 'team_shape':
        phase, length, width, gap = note
        if phase == 'opp':
            if positive:
                return ('Compact without the ball, the back line close behind the midfield.' if gap is not None else
                        'Compact without the ball, short from the back line to the front.')
            return ('Stretched without the ball, a long way from the back line to the front.'
                    if length >= _th('shape_len_bad', band) else
                    'A big space between the back line and the midfield without the ball.')
        if positive:
            return 'Spread wide with the ball, out towards the touchlines.'
        return ('Narrow with the ball, with little width on the wings.' if width <= _th('shape_wid_bad', band) else
                'Stretched long with the ball, the back line deep behind the attack.')
    if cat == 'defensive_organisation':
        g, central, bd = note
        if g is None:
            return f"{'Enough' if positive else 'Too few'} players back in the penalty area with the ball close to goal."
        where = _ball_where(bd, ow)
        if positive:
            return f"Players goal-side of the ball{' and the centre covered' if central is not None else ''}, {where}."
        if g <= _th('def_goal_side_bad', band) and bd <= 52.5:
            return f'Too few players goal-side, {where}.'
        return f'Nobody covering the centre, {where}.'
    if cat == 'team_balance':
        rest, central, opp_high, bd = note
        if positive:
            return ('Cover kept behind the attack, one player central.' if central and band != 'development' else
                    'A player kept goal-side of the ball during the attack.')
        return 'Too few players behind the ball, with more opponents waiting there.'
    if cat == 'attacking_support':
        opts, fwd, pressed, cdep = note
        if positive:
            return ('Open passing options around the player on the ball' + (', one of them further forward' if fwd else '')
                    + (', even under pressure' if pressed else '') + '.')
        if opts == 0:
            return 'Under pressure with nobody open to pass to.' if pressed else 'Nobody open to pass to.'
        return 'Under pressure with only one passing option.'
    if cat == 'pressing_cover':
        kind, cdep = note
        where = ', in their defensive third' if cdep <= 35 else ''
        return {'press_and_cover': f'Pressure on the ball with a team-mate covering behind{where}.',
                'press_no_cover': f'Pressure on the ball with nobody covering behind{where}.',
                'double_press_free': f'Two players pressed the same opponent and left another free{where}.'}.get(
                    kind, f'Pressure on the ball{where}.')
    if cat == 'positional_coordination':
        if note[0] == 'crowd':
            return (f'A few {tw} players near the ball, the rest in their own space.' if positive else
                    f'Too many {tw} players crowded around the ball.')
        return ('Back line level, moving as one unit.' if positive else
                'Back line split, defenders at different heights with the ball in front.')
    if cat == 'ball_control':
        dur, prog, end, d_end = note[:4]
        where = _zone(d_end)
        if not positive:
            return f"Lost the ball within moments{', ' + where if where else ''}."
        lead = 'Moved the ball well up the pitch' if prog is not None and prog >= 15 else 'Kept the ball for a long spell'
        if where and end == 'lost':
            return f'{lead}, then lost it {where}.'
        if where and end == 'stop':
            return f'{lead}, until it went out of play {where}.'
        return f'{lead}, ending {where}.' if where else f'{lead}.'
    if cat == 'transitions':
        kind, m = note
        if kind == 'loss':
            if positive:
                return ('Pressure on the ball straight after losing it.' if m['press'] else
                        'Players back goal-side within seconds of losing the ball.')
            return 'Too few players back goal-side as the opponents broke forward after a loss.'
        if positive:
            return ('Moved the ball forward quickly once the team won the ball.' if m['progress'] >= 10 and m['kept'] else
                    'Players ran forward as soon as the team won the ball.')
        where = _zone(m.get('depth'))
        return f"Lost the ball again moments after winning it{', ' + where if where else ''}."
    return ''


def _often(subject, pred, share, front=False):
    """How consistently, in words where a coach puts them: 'Team A almost always kept ...', 'Team A kept ... most of
    the time', or (front) 'Most of the time, Team A kept ...'."""
    w = vc.often(share)
    if w in ('almost always', 'rarely'):
        return f'{subject} {w} {pred}'
    return f'{vc.cap(w)}, {subject} {pred}' if front else f'{subject} {pred} {w}'


def _often_pred(pred, share):
    """The same without a subject (after 'and', 'but', 'though they')."""
    w = vc.often(share)
    return f'{w} {pred}' if w in ('almost always', 'rarely') else f'{pred} {w}'


def _tentative(sentence):
    """A low-confidence claim: 'From the little we could see, Team A ...'."""
    head = sentence if sentence.startswith('Team ') else sentence[:1].lower()+sentence[1:]
    return f'From the little we could see, {head}'


def _join(parts, word='and'):
    """Short statements ((core, context) pairs) joined as a coach says them: two in the same situation as alternatives
    ('pressed the ball straight away or got goal-side quickly after a loss'), two different ones with word ('stayed
    compact without the ball and spread wide with the ball')."""
    parts = list(dict.fromkeys(parts))
    if not parts:
        return ''
    if len(parts) == 1:
        return ' '.join(x for x in parts[0] if x)
    (c1, x1), (c2, x2) = parts[:2]
    if c1 == c2:
        return c1                                          # the same thing in two situations: said once
    if x1 == x2:
        w1, w2 = c1.split(), c2.split()
        k = 0
        while k < min(len(w1), len(w2))-1 and w1[k] == w2[k]:
            k += 1
        core = f"{c1} or {' '.join(w2[k:])}" if k >= 2 else f'{c1} or {c2}'
        return f'{core} {x1}'.strip()
    return f'{c1} {x1}'.strip() + f' {word} ' + f'{c2} {x2}'.strip()


def _top(counts):
    """The reasons worth naming: the commonest, and the next when it was a real part of the picture."""
    ranked = counts.most_common()
    if not ranked:
        return []
    total = sum(counts.values())
    return [ranked[0][0]] + ([ranked[1][0]] if len(ranked) > 1 and ranked[1][1] >= max(2, .2*total) else [])


def _clocks(ts, clock, most=2):
    return [clock(t) for t in sorted(ts)[:most]] if clock else []


def _category_words(cat, title, res, band, tw, ow, pos_ex, con_ex, clock, cols):
    """A category's narrative (see THE WORDS in the module doc): {'summary', 'why', 'positives', 'concerns'}, without a
    number or a raw label. What went well and what went wrong are the reasons (_reason) of its decided situations; how
    consistently is voice.often of the score for the category as a whole, of the share of its kind of situation (with or
    without the ball, after a loss or a gain ...) for what went well, and of the share of all decided situations for what
    went wrong, each weighted like the score; the times are its examples'."""
    W = WORDS[cat]
    R = W['reasons']
    n_pos, n_con, w_pos, w_con = Counter(), Counter(), Counter(), Counter()
    for t0, t1, k, st, w, n in res['situations']:
        r = _reason(cat, res['samples'][k][4], st, band)
        if r in R:
            (n_pos if st > 0 else n_con)[r] += 1
            (w_pos if st > 0 else w_con)[r] += w
    at = {}
    for polarity, items in ((1, pos_ex), (-1, con_ex)):
        for t, s, note in items:
            at.setdefault(_reason(cat, note, polarity, band), []).append(t)
    pos, con = _top(n_pos), _top(n_con)
    c = res['counts']
    total = sum(w_pos.values())+sum(w_con.values())
    few = res['score'] is None

    def kind(r):
        return R[r].get('sub', '')

    def done_well(r):
        """The weighted share of r's kind of situation in which the team did what is named of it (pos)."""
        named = sum(v for x, v in w_pos.items() if kind(x) == kind(r) and x in pos)
        p = sum(v for x, v in w_pos.items() if kind(x) == kind(r))
        q = sum(v for x, v in w_con.items() if kind(x) == kind(r))
        return named/(p+q) if p+q > 0 else 1.0

    def share_of(weights, rs):
        """The weighted share of all decided situations that rs were."""
        return sum(weights[r] for r in rs)/total if total > 0 else 0.0

    def short(rs, word):
        return _fmt(_join([(R[r]['core'], R[r]['ctx']) for r in rs], word), tw, ow)

    def when(rs):
        lists = [sorted(at.get(r, [])) for r in rs]
        ts = [x[0] for x in lists if x]                    # one time for each thing named, then a second
        ts += [t for x in lists for t in x[1:]][:max(0, 2-len(ts))]
        return f', as at {_and(_clocks(ts, clock))}' if ts and clock else ''

    def bullets(top, counts):
        out = []
        for r in (top+[r for r, _ in counts.most_common() if r not in top and at.get(r)])[:2 if few else 3]:
            ts = _clocks(at.get(r, []), clock)
            text = f"{tw} {_fmt(_by_band(R[r]['say'], band), tw, ow)}" + (f" ({', '.join(ts)})" if ts else '') + '.'
            out.append(f'In the few clear moments, {text}' if few else text)
        return out
    words = {'positives': bullets(pos, n_pos), 'concerns': bullets(con, n_con)}
    if few:
        words['summary'] = _fmt(_by_band(W['scarce'], band), tw, ow)
        if pos and con:
            seen = (f"The few there were went both ways: {tw} sometimes {short(pos[:1], 'and')}{when(pos[:1])}, and "
                    f"sometimes {short(con[:1], 'or')}{when(con[:1])}.")
        elif pos or con:
            seen = f"In the few there were, {tw} {short(pos or con, 'and' if pos else 'or')}{when(pos or con)}."
        else:
            seen = ''
        words['why'] = (f"{seen} That is too little to rate {tw}'s {title.lower()}, so no rating is given." if seen
                        else words['summary'])
        return words
    score = res['score']
    share = score/100.0
    level = 'high' if res['status'] == 'scored' else 'low'
    summary = _often(tw, _fmt(_by_band(W['lead'], band), tw, ow), share)
    if con and score < 90:
        bad, bad_share = short(con, 'or'), share_of(w_con, con)
        if score < 40:
            summary = _often(tw, bad, bad_share)
        elif score < 75:
            summary += f', but {_often_pred(bad, bad_share)}'
        elif vc.often(bad_share) != 'rarely':
            summary += f', though they {_often_pred(bad, bad_share)}'
    summary += '.'
    words['summary'] = vc.soft(level, summary, summary, _tentative(summary))
    good = bad = ''
    if pos:
        what = short(pos, 'and')
        if score < 50:                                     # the other side of a weak rating
            gw, at_ = vc.often(share_of(w_pos, pos)), when(pos)
            who = 'they' if at_ else tw
            good = (f'The only good moment came when {who} {what}{at_}.' if c['positive'] == 1 else
                    f'The few good moments came when {who} {what}{at_}.' if gw == 'rarely' else
                    f'{vc.cap(gw)}, though, {who} {what}{at_}.')
        elif len(pos) == 2 and kind(pos[0]) != kind(pos[1]) and vc.often(done_well(pos[0])) != vc.often(done_well(pos[1])):
            good = (f"{_often(tw, short(pos[:1], 'and'), done_well(pos[0]))}, and "
                    f"{_often_pred(short(pos[1:], 'and'), done_well(pos[1]))}.")
        else:                                              # (not fronted after 'From the little we could see,')
            good = _often(tw, what, done_well(pos[0]), front=level == 'high')+'.'
    if con:
        what, cw, at_ = short(con, 'or'), vc.often(share_of(w_con, con)), when(con)
        who = 'they' if at_ and pos else tw
        if score < 50:
            bad = _often(tw, what, share_of(w_con, con), front=level == 'high')+at_+'.'
        elif c['concern'] == 1:
            bad = f'The only lapse came when {who} {what}{at_}.'
        elif cw == 'rarely':
            bad = f'The few lapses came when {who} {what}{at_}.'
        else:
            bad = f'{vc.cap(cw)}, though, {who} {what}{at_}.'
    else:
        bad = _fmt(W['none'], tw, ow)
    parts = [x for x in ((bad, good) if score < 50 else (good, bad)) if x]
    if cat == 'ball_control' and (cols.get('possession') or {}).get('share') is not None:
        p = cols['possession']['share']
        rel = 'less of the ball than' if p < .45 else 'more of the ball than' if p > .55 else 'about as much of the ball as'
        parts.append(f'{tw} had {rel} {ow}, which is a fact rather than part of this rating.')
    parts.append(_fmt(R[con[0]]['fix'][band] if con else W['keep'][band], tw, ow))
    parts[0] = vc.soft(level, parts[0], parts[0], _tentative(parts[0]))
    words['why'] = ' '.join(parts)
    return words


def _who(names, pids, t, fallback):
    """The player a goal's finding names, as the report names people (voice.Ref: never a raw label), else fallback."""
    index = getattr(getattr(names, 'data', None), 'index_of', None) or {}
    for pid in pids or ():
        if pid in index:
            try:
                return names.ref(int(index[pid]), t).first()
            except Exception:   # noqa: BLE001 - a reference that cannot be made is the team's, never a label
                break
    return fallback


def _goal_line(group, item, goal_t, names, when, kinds, tw, ow):
    """One goal's finding as evidence for a category, in words (GOAL_WORDS, MOMENT_WORDS): the goal's breakdown keeps the
    measured version, c['goals'] its text."""
    t = item.get('t')
    at = f' at {when(t)}' if isinstance(t, (int, float)) else ''
    goal = when(math.floor(goal_t+.5))                 # rounded, as the goal cards show it
    pids = item.get('players') or []
    kind = item.get('type')
    who = _who(names, pids, t, f'a {ow} player' if kind == 'untracked_run' else f'a {tw} player')
    if kind == 'loose_ball_lost' and len(pids) > 1:
        who += ' and a team-mate' if len(pids) == 2 else ' and other team-mates'
    if kind == 'won_loose_ball' and who.startswith(f"{tw}'s "):
        who = 'their '+who[len(tw)+3:]                 # "Team A's goal ... began with their striker winning ..."
    end =f", in the build-up to their goal at {goal}." if group == 'scored' else f", before {ow}'s goal at {goal}."
    if kind == 'episode':
        how = MOMENT_WORDS.get(kinds.get(item.get('moment')))
        if how:
            head = f'{vc.cap(who)} {how[1]}' if how[0] == 'who' else vc.cap(_fmt(how[1], tw, ow))
            return f'{head}{at}{end}'
    pair = GOAL_WORDS[group].get(kind)
    if not pair:
        scorer = tw if group == 'scored' else ow
        return f"{scorer}'s goal at {goal} is another example of this; its breakdown has the details."
    text = pair[0] if pair[1] is None else vc.soft(item.get('sure'), pair[0], pair[1])
    for key, value in (('{T}', tw), ('{O}', ow), ('{goal}', goal), ('{at}', at), ('{Who}', vc.cap(who)), ('{who}', who)):
        text = text.replace(key, value)
    return text


def _goal_lines(cat, goals_section, names, clock, kinds, tw, ow):
    """The category's goal evidence in words: ([lines for its positives], [lines for its concerns])."""
    out = {'scored': [], 'conceded': []}
    for group, side in (('scored', 'positives'), ('conceded', 'improvements')):
        for g in (goals_section or {}).get(group) or []:
            for item in (g.get('breakdown') or {}).get(side) or []:
                if item.get('category') == cat:
                    out[group].append(_goal_line(group, item, float(g.get('t') or 0.0), names, clock or _mmss, kinds, tw, ow))
    return out['scored'], out['conceded']


def _examples(cat, samples, sits, polarity):
    """The clearest situations of one polarity, EXAMPLE_SPACING_S apart: [(t, key sample, note)]."""
    picked = []
    for t0, t1, k, st, w, n in sorted((x for x in sits if x[3] == polarity), key=lambda x: -(x[4]*min(3, x[5]))):
        t = samples[k][0]
        if all(abs(t-p[0]) >= EXAMPLE_SPACING_S for p in picked):
            picked.append((t, samples[k][1], samples[k][4]))
        if len(picked) >= MAX_EXAMPLES:
            break
    return sorted(picked)


def _metrics(cat, cols, samples, band):
    """The category's supporting statistics (what is available; nothing invented)."""
    out = []
    pos = [x for x in samples if x[2] > 0]
    con = [x for x in samples if x[2] < 0]

    def med(vals, label, unit):
        vals = [v for v in vals if v is not None]
        if len(vals) >= 10:
            out.append({'label': label, 'value': round(float(np.median(vals)), 1), 'unit': unit, 'samples': len(vals)})
    if cat == 'team_shape':
        med([x[4][1] for x in samples if x[4][0] == 'opp'], 'Length without the ball (median)', 'm')
        med([x[4][3] for x in samples if x[4][0] == 'opp'], 'Back line to midfield without the ball (median)', 'm')
        med([x[4][2] for x in samples if x[4][0] == 'own'], 'Width with the ball (median)', 'm')
    elif cat == 'defensive_organisation':
        med([x[4][0] for x in samples if x[4][0] is not None], 'Outfield players goal-side (median)', '')
        near = [x for x in samples if x[4][2] <= 35]
        if near:
            out.append({'label': 'Time judged with the ball within 35 m of goal', 'value': len(near), 'unit': 's'})
    elif cat == 'team_balance':
        med([x[4][0] for x in samples], 'Players 5 m+ behind the ball while attacking (median)', '')
    elif cat == 'attacking_support':
        med([x[4][0] for x in samples], 'Open options around the carrier (median)', '')
        if samples:
            out.append({'label': 'Carrier moments with a forward option', 'value': round(100*sum(1 for x in samples if x[4][1] >= 1)/len(samples)),
                        'unit': '%', 'samples': len(samples)})
    elif cat == 'pressing_cover':
        if samples:
            out.append({'label': 'Pressing moments with cover', 'value': round(100*len(pos)/len(samples)), 'unit': '%', 'samples': len(samples)})
    elif cat == 'positional_coordination':
        med([x[4][1] for x in samples if x[4][0] == 'line'], 'Back line depth spread without the ball (median)', 'm')
        med([x[4][1] for x in samples if x[4][0] == 'crowd'], 'Team-mates within 8 m of the ball (median)', '')
        med([x[4][2] for x in samples if x[4][0] == 'crowd'], 'Distance to the nearest team-mate (median)', 'm')
    elif cat == 'ball_control':
        spells = cols.get('spells') or []
        if cols.get('possession', {}).get('share') is not None:
            out.append({'label': 'Possession share (where PitchIQ named a team; a fact, not a score)',
                        'value': round(100*cols['possession']['share']), 'unit': '%'})
        if spells:
            out.append({'label': 'Possession spells', 'value': len(spells), 'unit': ''})
            out.append({'label': 'Median spell length', 'value': round(float(np.median([b-a for a, b, *_ in spells])), 1), 'unit': 's'})
            out.append({'label': 'Spells lost within 3 s in the own half', 'value': len(con), 'unit': ''})
    elif cat == 'transitions':
        losses = [x for x in samples if x[4][0] == 'loss']
        gains = [x for x in samples if x[4][0] == 'gain']
        out.append({'label': 'Losses of the ball judged', 'value': len(losses), 'unit': ''})
        out.append({'label': 'Gains of the ball judged', 'value': len(gains), 'unit': ''})
    return out


def _confidence(decided, interval, eligible_s, coverage=None):
    if decided < MIN_DECIDED or eligible_s < MIN_ELIGIBLE_S or (coverage is not None and coverage < MIN_COVERAGE):
        return 'not_enough_data'
    if decided < CONFIDENT_DECIDED or (interval and interval[1]-interval[0] > WIDE_INTERVAL):
        return 'low_confidence'
    return 'scored'


def rate(cat, cols, band, live_s):
    """One category's assessment for a band: score (or None), status, counts, interval, situations and samples."""
    event = cat in ('ball_control', 'transitions')
    samples = _status_events(cat, cols, band) if event else _status_samples(cat, cols, band)
    sits = situations(samples, event=event)
    pos = [x for x in sits if x[3] > 0]
    con = [x for x in sits if x[3] < 0]
    neu = [x for x in sits if x[3] == 0]
    wp, wc = sum(x[4] for x in pos), sum(x[4] for x in con)
    decided = len(pos)+len(con)
    eligible_s = float(len(samples)) if not event else float(sum(1 for _ in samples))*5.0
    interval = wilson(len(pos), decided)
    coverage = round(eligible_s/max(1.0, live_s), 3) if not event else None
    status = _confidence(decided, interval, eligible_s, coverage)
    score = round(100*wp/(wp+wc)) if status != 'not_enough_data' and wp+wc > 0 else None
    if score is None:
        status = 'not_enough_data'
    return {'score': score, 'status': status, 'samples': samples, 'situations': sits,
            'counts': {'eligible': len(sits), 'positive': len(pos), 'concern': len(con), 'neutral': len(neu), 'decided': decided,
                       'samples': len(samples)},
            'interval': interval, 'eligibleSeconds': eligible_s,
            'coverage': coverage, 'thin': coverage is not None and coverage < MIN_COVERAGE}


# ---------------------------------------------------------------- the section
def _evidence(engine, team, cat, t, s, caption, rid):
    """A diagram (and video overlay where the frame's calibration holds) of an example: the people the rule counted."""
    d, ctx = engine.data, engine.ctx[team]
    if s is None:
        s = d.sample_at(t)
    s = int(s)
    spec = {'focus': [], 'support': [], 'opponents': [], 'relations': [], 'arrows': [], 'ballPath': None}
    ball = cm.ball_at(d, s)
    rows, pids = ctx.players(s)
    orows, opids = ctx.opponents(s)
    if ball and len(rows):
        dist = np.hypot(d.x[rows]-ball[0], d.y[rows]-ball[1])
        order = [int(pids[k]) for k in np.argsort(dist)]
        if cat in ('pressing_cover', 'attacking_support', 'positional_coordination'):
            spec['focus'] = [(order[0], 'strength')]
            spec['support'] = order[1:3]
        elif cat in ('team_balance', 'defensive_organisation', 'team_shape'):
            bd = float(ctx.depth(ball[0], s))
            dep = ctx.depth(d.x[rows], s)
            behind = [int(pids[k]) for k in np.argsort(dep) if dep[k] < bd][:3]
            spec['support'] = behind
        if len(orows):
            od = np.hypot(d.x[orows]-ball[0], d.y[orows]-ball[1])
            spec['opponents'] = [int(opids[int(np.argmin(od))])]
    return ov.record(d, team, s, spec, caption, rid, (t-4.0, t+3.0, t))


def _episodes_for(cat, eps, team):
    kinds = EPISODE_KINDS.get(cat, ())
    return [e for e in eps if e.get('team') == team and e.get('kind') in kinds and e.get('reliability') in ('high', 'medium')]


def _goal_refs(cat, goals_section, team):
    out = []
    for group, side in (('scored', 'positives'), ('conceded', 'improvements')):
        for g in (goals_section or {}).get(group) or []:
            for item in (g.get('breakdown') or {}).get(side) or []:
                if item.get('category') == cat:
                    out.append({'goal': g.get('id'), 't': g.get('t'), 'group': group, 'text': item.get('text'), 'at': item.get('t')})
    return out


def _summary_line(title, res, band):
    if res['status'] == 'not_enough_data':
        return f"Not enough reliable situations to rate this ({res['counts']['decided']} decided)."
    c = res['counts']
    share = round(100*c['positive']/max(1, c['decided']))
    word = label_of(res['score']).lower()
    return f"{word.capitalize()}: {c['positive']} of {c['decided']} judged situations went well ({share}%)."


def analyse(engine, scan_out, team, prof, eps=(), goals_section=None, names=None, clock=None, drill=None):
    """The full match analysis section of one team for a coaching profile (see the module doc)."""
    band = prof.get('band') or 'intermediate'
    cols = scan_out['teams'][team]
    live_s = float(cols.get('liveSeconds') or 0.0)
    tw = names.team_name(team) if hasattr(names, 'team_name') else vc.team(team)
    ow = vc.team(vc.other(team))
    kinds = {e.get('id'): e.get('kind') for e in eps or () if isinstance(e, dict)}
    named_con, named_sc = _goals_named(goals_section, 'conceded'), _goals_named(goals_section, 'scored')
    cats = []
    for cat, title in CATEGORIES:
        res = rate(cat, cols, band, live_s)
        rule = RULES[cat].format(**{k: _th(k, band) for k in T})
        pos_ex = _examples(cat, res['samples'], res['situations'], 1)
        con_ex = _examples(cat, res['samples'], res['situations'], -1)
        examples = []
        for polarity, items in ((1, pos_ex), (-1, con_ex)):
            for t, s, note in items:
                text = _example_words(cat, note, polarity > 0, band, ow, tw)
                ev = _evidence(engine, team, cat, t, s, text if len(text) <= 90 else title, f"ev-fm-{cat}-{t:.1f}")
                examples.append({'t': round(float(t), 2), 'kind': 'positive' if polarity > 0 else 'concern', 'text': text,
                                 'detail': _example_text(cat, note, polarity > 0), 'clock': clock(t) if clock else None,
                                 'evidence': ev})
        epis = _episodes_for(cat, eps, team)
        moments = [{'id': e.get('id'), 'kind': e.get('kind'), 'category': e.get('category'), 't': round(float(e['tKey']), 2)}
                   for e in sorted(epis, key=lambda e: -float(e.get('score') or 0))[:4]]
        goals = _goal_refs(cat, goals_section, team)
        c = res['counts']
        words = _category_words(cat, title, res, band, tw, ow, pos_ex, con_ex, clock, cols)
        goal_pos, goal_con = _goal_lines(cat, goals_section, names, clock, kinds, tw, ow)
        said = _goal_said(cat, res['score'], goals_section, tw)       # the goals that name it, first in its lists
        positives = goal_pos+words['positives'] if cat in named_sc else words['positives']+goal_pos
        concerns = goal_con+words['concerns'] if cat in named_con else words['concerns']+goal_con
        if res['status'] == 'not_enough_data' and res.get('thin'):
            detail = (f"Judged over only {100*res['coverage']:.0f}% of the live play (at least {100*MIN_COVERAGE:.0f}% is needed): "
                      "no rating is given.")
        elif res['status'] == 'not_enough_data':
            detail = (f"Only {c['decided']} situation{'s' if c['decided'] != 1 else ''} could be judged with enough of the team in "
                      f"view (at least {MIN_DECIDED} are needed): no rating is given.")
        else:
            iv = res['interval']
            detail = (f"{_summary_line(title, res, band)} "
                      f"{c['positive']} positive and {c['concern']} concern situations ({c['neutral']} neutral) out of {c['eligible']} "
                      f"eligible; weighted for how much of the team was in view and how close to goal, {res['score']}% of the decided "
                      f"ones met the rule (80% range {iv[0]:.0f}-{iv[1]:.0f}%). Rule: {rule}")
        d_rec, d_note = drill(DRILL_KIND.get(cat)) if drill else (None, None)
        cats.append({'id': cat, 'title': title, 'measures': MEASURES[cat][band], 'score': res['score'], 'status': res['status'],
                     'label': label_of(res['score']) if res['score'] is not None else 'Not enough data',
                     'summary': f"{words['summary']} {said}" if said else words['summary'], 'why': words['why'],
                     'whyDetail': detail, 'positives': positives, 'concerns': concerns,
                     'metrics': _metrics(cat, cols, res['samples'], band), 'examples': examples, 'moments': moments, 'goals': goals,
                     'pointers': ([POINTERS[cat][band]] if (res['score'] is not None and (res['score'] < 75 or c['concern'] >= 3))
                                  or cat in named_con else []),
                     'drill': d_rec if (res['score'] is not None and res['score'] < 75) else None, 'drillNote': d_note,
                     'confidence': {'level': {'scored': 'normal', 'low_confidence': 'low', 'not_enough_data': 'none'}[res['status']],
                                    'eligible': c['eligible'], 'decided': c['decided'], 'positive': c['positive'], 'concern': c['concern'],
                                    'neutral': c['neutral'], 'samples': c['samples'], 'seconds': res['eligibleSeconds'],
                                    'coverage': res['coverage'], 'interval': res['interval']},
                     'rubric': {'version': RUBRIC_VERSION, 'band': band, 'rule': rule}})
    overview = _overview(cats, band, names.team_word(team) if names else f'Team {team}', live_s, cols, goals_section)
    return {'kind': 'full-match-analysis', 'version': 1, 'rubricVersion': RUBRIC_VERSION, 'scanVersion': scan_out.get('version'),
            'team': team, 'band': band, 'level': prof.get('level'), 'liveSeconds': live_s, 'overview': overview, 'categories': cats,
            'possession': cols.get('possession'),
            'bands': [{'from': lo, 'label': word} for lo, word in LABELS],
            'note': ('Each rating is the share of clear situations that went the way PitchIQ\u2019s rule for this level asks, with '
                     'more weight on moments when more of the team was in view. The rules are PitchIQ\u2019s proposals, not '
                     'validated standards, and never a comparison with professional numbers. Goals are shown as examples and do '
                     'not change a rating; possession share is a fact, not a score.')}


def _overview(cats, band, team_word, live_s, cols, goals_section=None):
    rated = [c for c in cats if c['score'] is not None]
    rel = RELEVANCE[band]

    def evidence(c):
        sure = .7 if c['status'] == 'low_confidence' else 1.0
        return sure*min(1.0, c['confidence']['decided']/40)*(1.15 if c['moments'] or c['goals'] else 1.0)
    strengths = sorted((c for c in rated if c['score'] >= 60), key=lambda c: -(rel[c['id']]*evidence(c)*(c['score']-50)/50))
    priorities = sorted((c for c in rated if c['score'] < 75),
                        key=lambda c: -(rel[c['id']]*evidence(c)*((75-c['score'])/75+min(.3, c['confidence']['concern']/100))))
    strengths = [c for c in strengths if c not in priorities[:3] or c['score'] >= 75]
    named_con, named_sc = _goals_named(goals_section, 'conceded'), _goals_named(goals_section, 'scored')
    goal_work = sorted((c for c in cats if c['id'] in named_con), key=lambda c: (-named_con[c['id']], -rel[c['id']]))
    strengths = [c for c in strengths if c['id'] not in named_con]
    priorities = goal_work+[c for c in priorities if c['id'] not in named_con]
    lines = []
    minutes = live_s/60
    lines.append(f"{team_word}: about {minutes:.0f} minutes of live play reviewed; {len(rated)} of {len(cats)} categories had enough "
                 f"reliable situations to rate.")
    if strengths:
        lines.append('Strongest: ' + ', '.join(c['title'].lower() for c in strengths[:2]) + '.')
    if priorities:
        lines.append('Most to work on: ' + ', '.join(c['title'].lower() for c in priorities[:2]) + '.')
    missing = [c['title'].lower() for c in cats if c['score'] is None]
    if missing:
        lines.append('Not rated (too little reliable data): ' + ', '.join(missing) + '.')
    team = team_word.split(' (')[0]
    span = vc.minutes(live_s)

    def titles(cs):
        return _and([c['title'].lower() for c in cs])
    story_sc, story_con = _goal_story(goals_section, 'scored', team), _goal_story(goals_section, 'conceded', team)
    if goal_work and not story_con:
        n_con = len((goals_section or {}).get('conceded') or [])
        story_con = f"{'The goal' if n_con == 1 else 'The goals'} {team} conceded point{'s' if n_con == 1 else ''} to {titles(goal_work[:2])}."
    unjudged = [c['title'].lower() for c in cats if c['score'] is None and c['id'] not in named_con and c['id'] not in named_sc]
    work = priorities[:2]

    def work_words():
        return (f"The main {'areas' if len(work) > 1 else 'area'} for {team} to work on {'are' if len(work) > 1 else 'is'} "
                f"{titles(work)}.")
    if not rated:
        words = [f"Over {span} of live play there were too few clear moments to rate any part of {team_word}'s game."]
        words += [x for x in (story_sc, work_words() if work else '', story_con) if x]
    else:
        top, low = strengths[:2], [c for c in strengths[:2] if c['status'] == 'low_confidence']
        words = [f"Over {span} of live play, {team_word} were at their best in {titles(top)}." if top else
                 f"Over {span} of live play, no part of {team_word}'s game stood out as a clear strength."]
        if low:
            words.append(f"{team}'s {titles(low)} rating{'s rest' if len(low) > 1 else ' rests'} on only a few clear moments, so "
                         f"treat {'them' if len(low) > 1 else 'it'} as a first impression.")
        if story_sc:
            words.append(story_sc)
        words.append(work_words() if work else NO_WEAKNESS)
        if story_con:
            words.append(story_con)
        if unjudged:
            words.append(f"There were too few clear moments to judge {team}'s {_and(unjudged, 'or')}.")

    def item(c, side):
        ex = next((x for x in c['examples'] if x['kind'] == ('positive' if side == 'strength' else 'concern')), None)
        text = (c['positives'][0] if side == 'strength' and c['positives'] else c['concerns'][0] if c['concerns'] else c['summary'])
        # the moment its sentence quotes (the category's example with that clock), none when it quotes a moment that is not
        # an example (a goal's), the first example of its side when it quotes none (PSG v Bayern: '(03:44)' gave 02:31)
        quoted = CLOCK_RE.findall(text or '')
        hit = next((x for q in quoted for x in c['examples'] if x.get('clock') == q), None)
        t = hit['t'] if hit is not None else (ex['t'] if ex and not quoted else None)
        return {'category': c['id'], 'title': c['title'], 'score': c['score'], 'label': c['label'], 'text': text,
                'fromGoals': (side == 'priority' and c['id'] in named_con) or None,
                'pointer': c['pointers'][0] if side == 'priority' and c['pointers'] else None,
                't': t, 'confidence': c['confidence']['level']}
    return {'text': ' '.join(words), 'detail': ' '.join(lines), 'strengths': [item(c, 'strength') for c in strengths[:3]],
            'priorities': [item(c, 'priority') for c in priorities[:3]]}
