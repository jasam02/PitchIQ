"""Coaching Intelligence V5 (soccer/moments: actions.py, detectors offball / pressing / ballwin / transition, value.py,
coach_words.py) on synthetic scenes (moments_synth.Scene), with the spec's NEGATIVE CONTROLS - the situations where no
strong coaching finding may come out:

- the action layer: a pass between two team-mates; one person on two tracks is never a pass; a pass cut out by a player
  who stepped into its line ('read'); a pass played straight to an opponent (not anticipation); a duel next to the passer
  is not an interception; one sighting of the ball near an opponent is a blip, not two turnovers;
- runs: a run between two defenders and in behind with the lane open is a good run even when the pass never comes
  ('run_unrewarded'), the same run found by a pass ('run_found'); the option missed only when the carrier had the ball
  unpressed and went back ('run_not_found'), never when the carrier was pressed; a run into occupied space and a run
  whose end is off camera give nothing;
- pressing: closing down a carrier and a team-mate cutting out the next pass ('press_won'); a press that forced the ball
  back; a press without cover that the opponents played past ('press_exposed'); a defender already standing next to
  the carrier is not pressing; a loss with nobody near is an unforced error, credited to nobody;
- the coaching-value gate: a static geometric situation never reaches the main lists, a weak consequence neither; one
  situation is shown once; at most two moments of one kind; nothing is padded;
- the words: no raw labels or measurements, decision kept apart from outcome, a turnover never 'caused' by a press.

Run: python -m unittest test_coaching_v5        (from this directory)
"""
import unittest

import numpy as np

import moments_synth as ms
from soccer.moments import actions as am
from soccer.moments import coach_words as cw
from soccer.moments import engine as en
from soccer.moments import language as lg
from soccer.moments import value as vl
from soccer.moments import voice as vc
from soccer.moments.detectors import ballwin, offball, pressing


def fly(s, t0, t1, a, b):
    """The tracked ball travelling in a straight line from point a (at t0) to point b (at t1)."""
    i, j = s.k(t0), s.k(t1)
    w = np.linspace(0, 1, max(1, j-i)+1)[:, None]
    seg = np.array(a)*(1-w)+np.array(b)*w
    s.ball[i:j+1] = seg[:len(s.ball[i:j+1])]
    s.ball_state[i:j+1] = 1


def at(s, pid, t):
    return tuple(s.pos[pid][s.k(t)])


def kinds(eps, team=None):
    return sorted(e['kind'] for e in eps if team is None or e['team'] == team)


# ---------------------------------------------------------------- the action layer
class ActionLayer(unittest.TestCase):
    def test_a_pass_between_two_team_mates(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.ball_with(a['RB'], 10, 14)                               # (the synthetic 4-4-2 puts B's strikers on A's midfield)
        fly(s, 14, 14.8, at(s, a['RB'], 14), at(s, a['RM'], 14.8))
        s.ball_with(a['RM'], 14.8, 18)
        A = am.Actions(s.build(), en.Engine(s.build()).ctx)
        passes = [x for x in A.transfers if x.kind == 'pass']
        self.assertEqual(len(passes), 1, A.transfers)
        self.assertEqual((passes[0].a.pid, passes[0].b.pid), (a['RB'], a['RM']))
        self.assertEqual(passes[0].evidence, 'observed')

    def test_one_person_on_two_tracks_is_never_a_pass(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        twin = s.add('A', 44.0, 7.5, name='A-?s1t2')              # a new track where the same player stands
        s.hide(twin, 10, 14.4)
        s.hide(a['LCM'], 14.4, 50)
        s.ball_with(a['LCM'], 10, 14.4)
        s.ball_with(twin, 14.4, 18)
        data = s.build()
        A = am.Actions(data, en.Engine(data).ctx)
        self.assertFalse([x for x in A.transfers if x.kind == 'pass'], A.transfers)

    def interception_scene(self, read):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.ball_with(b['LCM'], 10, 14)
        start = at(s, b['LCM'], 14)
        target = (52.6, 34.0)
        if read:
            s.place(a['LCM'], 10, 50.0, 6.0)                       # off the line at the pass, steps into it
            s.move(a['LCM'], 13.4, 14.6, 52.6, 0.0)
        else:
            s.place(a['LCM'], 10, 52.6, 0.0)                       # standing in the pass's way already
        fly(s, 14, 14.6, start, target)
        s.ball_with(a['LCM'], 14.6, 18)
        data = s.build()
        return s, a, b, data

    def test_a_pass_cut_out_by_stepping_into_its_line_is_read(self):
        s, a, b, data = self.interception_scene(read=True)
        A = am.Actions(data, en.Engine(data).ctx)
        cut = [x for x in A.transfers if x.kind == 'cut_out']
        self.assertEqual(len(cut), 1, A.transfers)
        self.assertTrue(cut[0].read)
        self.assertEqual(kinds(ballwin.detect(en.Engine(data)), 'A'), ['interception'])

    def test_a_pass_played_straight_to_an_opponent_is_not_anticipation(self):
        s, a, b, data = self.interception_scene(read=False)
        A = am.Actions(data, en.Engine(data).ctx)
        cut = [x for x in A.transfers if x.kind == 'cut_out']
        self.assertEqual(len(cut), 1, A.transfers)
        self.assertFalse(cut[0].read)
        self.assertEqual(kinds(ballwin.detect(en.Engine(data))), [])

    def test_a_duel_next_to_the_passer_is_not_an_interception(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.ball_with(b['LCM'], 10, 14)
        s.place(a['LCM'], 10, 59.0, -7.0)                          # two metres from the carrier (x 61), on their line
        start = at(s, b['LCM'], 14)
        fly(s, 14, 15, start, (start[0]+6.5, start[1]))           # the ball pokes 6.5 m on ...
        s.move(a['LCM'], 14, 15, 59.0+8.0, -7.0)                  # ... and the defender goes with it and wins it
        s.ball_with(a['LCM'], 15, 18)
        data = s.build()
        A = am.Actions(data, en.Engine(data).ctx)
        self.assertFalse([x for x in A.transfers if x.kind == 'cut_out'], A.transfers)

    def test_one_sighting_of_the_ball_near_an_opponent_is_a_blip(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.ball_with(a['LCM'], 10, 14)
        k = s.k(14.2)
        s.ball[k] = at(s, b['RS'], 14.2)                           # one sample near an opponent
        s.ball_state[k] = 1
        s.ball_with(a['LCM'], 14.4, 18)
        data = s.build()
        A = am.Actions(data, en.Engine(data).ctx)
        self.assertFalse([x for x in A.transfers if x.turnover], A.transfers)


# ---------------------------------------------------------------- runs
def run_scene(pass_to_runner=False, back_pass=False, press_carrier=False, crowd=False, camera=None):
    """A attacks right; A's right central midfielder holds the ball centrally; A's left striker runs from level with B's
    midfield between B's two centre-backs to 7 m behind them (20 to 24 s, about 5.5 m/s)."""
    s = ms.Scene(40, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    s.place(a['RCM'], 10, 55.0, 0.0)
    carry_to = 30
    if pass_to_runner:
        carry_to = 24
    if back_pass:
        carry_to = 25
    s.ball_with(a['RCM'], 10, carry_to)
    s.move(a['LS'], 20, 24, 82.0, 0.0)
    if pass_to_runner:
        fly(s, 24, 24.8, at(s, a['RCM'], 24), at(s, a['LS'], 24.8))
        s.ball_with(a['LS'], 24.8, 28)
    if back_pass:
        fly(s, 25, 26.5, at(s, a['RCM'], 25), at(s, a['LCB'], 26.5))
        s.ball_with(a['LCB'], 26.5, 30)
    if press_carrier:
        s.place(b['RCM'], 18, 105-56.5, 0.0)                       # an opponent right next to the carrier
    if crowd:
        s.place(a['LM'], 19, 81.0, 2.0)
        s.place(a['RS'], 19, 83.0, -2.0)
    if camera:
        s.see_only(10, 40, *camera)
    return s, a, b


class Runs(unittest.TestCase):
    def test_a_good_run_the_ball_never_came_to_is_still_a_good_run(self):
        s, a, b = run_scene()
        eps = offball.detect(en.Engine(s.build()))
        runs = [e for e in eps if e['team'] == 'A' and e['kind'].startswith('run_')]
        self.assertEqual([e['kind'] for e in runs], ['run_unrewarded'], kinds(eps))
        e = runs[0]
        self.assertEqual(e['players']['focus'], [a['LS']])
        self.assertEqual(e['category'], 'positive')
        self.assertIn('between', e['facts']['features'])
        self.assertIn('behind', e['facts']['features'])
        self.assertEqual(e['decision']['class'], 'good_unrewarded')
        self.assertTrue(any(d['type'] == 'lane' and d.get('suggested') for d in e['draw']))   # drawn as an option

    def test_the_same_run_found_by_a_pass(self):
        s, a, b = run_scene(pass_to_runner=True)
        eps = offball.detect(en.Engine(s.build()))
        runs = [e for e in eps if e['team'] == 'A' and e['kind'].startswith('run_')]
        self.assertEqual([e['kind'] for e in runs], ['run_found'], kinds(eps))
        self.assertEqual(runs[0]['players']['support'], [a['RCM']])
        self.assertEqual(runs[0]['decision']['class'], 'good_success')

    def test_the_option_is_missed_only_when_the_carrier_was_free_and_went_back(self):
        s, a, b = run_scene(back_pass=True)
        eps = offball.detect(en.Engine(s.build()))
        self.assertIn('run_not_found', kinds(eps, 'A'), kinds(eps))
        e = [e for e in eps if e['kind'] == 'run_not_found'][0]
        self.assertEqual(e['category'], 'improvement')
        self.assertEqual(e['facts']['next'], 'back')
        self.assertEqual(e['interpretation'], 'plausible')          # never 'clear': the passer's view is not seen

    def test_a_pressed_carrier_is_never_blamed_for_the_run(self):
        s, a, b = run_scene(back_pass=True, press_carrier=True)
        eps = offball.detect(en.Engine(s.build()))
        self.assertNotIn('run_not_found', kinds(eps), kinds(eps))

    def test_a_run_into_occupied_space_gives_nothing(self):
        s, a, b = run_scene(crowd=True)
        eps = offball.detect(en.Engine(s.build()))
        self.assertFalse([e for e in eps if e['kind'].startswith('run_') and e['players']['focus'] == [a['LS']]], kinds(eps))

    def test_a_run_whose_end_is_off_camera_gives_nothing(self):
        s, a, b = run_scene(camera=(0, 0, 66, 68))                   # the camera stops before B's back line
        eps = offball.detect(en.Engine(s.build()))
        self.assertFalse([e for e in eps if e['kind'].startswith('run_')], kinds(eps))


# ---------------------------------------------------------------- pressing
def press_scene(after, approach=True, cover=False):
    """B attacks left; B's left central midfielder has the ball (10-14 s) at x 61; A's right central midfielder closes
    them down from x 50 (12 s) to 1.5 m away (13.6 s). after: 'cut_out' (A's left central midfielder steps into the next
    pass), 'back' (B passes back to their centre-back) or 'forward' (B passes 16 m forward past the presser)."""
    s = ms.Scene(40, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    if approach:
        s.place(a['RCM'], 10, 50.0, -7.0)
        s.move(a['RCM'], 12, 13.6, 59.5, -7.0)
    else:
        s.place(a['RCM'], 10, 59.5, -7.0)                            # next to the carrier from the start
    if not cover:
        s.place(a['LCM'], 10, 40.0, 25.0)                            # far from the ball: nobody covers
    s.ball_with(b['LCM'], 10, 14)
    start = at(s, b['LCM'], 14)
    if after == 'cut_out':
        s.place(a['LCM'], 10, 50.0, 6.0)
        s.move(a['LCM'], 13.4, 14.6, 52.6, 0.0)
        fly(s, 14, 14.6, start, (52.6, 34.0))
        s.ball_with(a['LCM'], 14.6, 18)
    elif after == 'back':
        fly(s, 14, 15, start, at(s, b['LCB'], 15))
        s.ball_with(b['LCB'], 15, 18)
    elif after == 'forward':
        fly(s, 14, 14.8, start, at(s, b['LS'], 14.8))
        s.ball_with(b['LS'], 14.8, 18)
    return s, a, b


class Pressing(unittest.TestCase):
    def test_a_press_and_a_team_mate_cutting_out_the_next_pass(self):
        s, a, b = press_scene('cut_out')
        eps = pressing.detect(en.Engine(s.build()))
        won = [e for e in eps if e['team'] == 'A' and e['kind'] == 'press_won']
        self.assertEqual(len(won), 1, kinds(eps))
        e = won[0]
        self.assertEqual(e['players']['focus'], [a['RCM']])
        self.assertIn(a['LCM'], e['players']['support'])
        self.assertEqual(e['taxonomy'], 'Successful coordinated press')
        self.assertFalse(e['consequence']['byPresser'])

    def test_a_press_that_forced_the_ball_back(self):
        s, a, b = press_scene('back')
        self.assertEqual(kinds(pressing.detect(en.Engine(s.build())), 'A'), ['press_forced_back'])

    def test_a_press_without_cover_played_past(self):
        s, a, b = press_scene('forward')
        eps = pressing.detect(en.Engine(s.build()))
        self.assertEqual(kinds(eps, 'A'), ['press_exposed'], kinds(eps))
        self.assertEqual(eps[0]['category'], 'improvement')

    def test_standing_next_to_the_carrier_is_not_a_press(self):
        s, a, b = press_scene('cut_out', approach=False)
        self.assertEqual([e for e in pressing.detect(en.Engine(s.build())) if e['players']['focus'] == [a['RCM']]], [])

    def test_an_unforced_loss_is_credited_to_nobody(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.ball_with(b['LCM'], 10, 14)
        s.place(a['LCM'], 10, 52.6, 0.0)                              # nobody near the carrier; the pass goes straight to A
        fly(s, 14, 14.6, at(s, b['LCM'], 14), (52.6, 34.0))
        s.ball_with(a['LCM'], 14.6, 18)
        eng = en.Engine(s.build())
        self.assertEqual(kinds(pressing.detect(eng)+ballwin.detect(eng)), [])


# ---------------------------------------------------------------- the coaching-value gate
class FakeData:
    """Just enough of a MatchData for value.assess (the focus player's box on the video)."""
    index_of = {}
    meta = {'videoSize': [1920, 1080]}
    pid = np.zeros(0, np.int32)
    box = np.zeros((0, 4))

    def rows(self, s):
        return slice(0, 0)


def ep(kind, t, team='A', category='positive', v5=True, strength=.8, people=('p1',), dimension='defensive_action'):
    out = {'id': f'{kind}-{t}', 'kind': kind, 'team': team, 'category': category, 'tKey': float(t), 'sKey': 0,
           'reliability': 'high', 'interpretation': 'clear', 'score': 1.0,
           'players': {'focus': list(people), 'support': [], 'opponents': []}, 'outcome': {}}
    if v5:
        out.update(v5=True, dimension=dimension, action={'type': 'press'}, context={'ball': 'observed', 'view': 1.0},
                   consequence={'type': 'won_ball', 'strength': strength})
    return out


def run_select(eps):
    return vl.select(eps, FakeData(), 'intermediate', lambda k: True, lambda k: True)


class Gate(unittest.TestCase):
    def test_static_geometry_never_reaches_the_main_lists(self):
        strengths, improvements, more, counts = run_select([ep('stepped_up_together', 10, v5=False)])
        self.assertEqual((strengths, improvements), ([], []))
        self.assertEqual(counts['rejectedStatic'], 1)

    def test_a_risk_the_opponents_used_is_a_coaching_point(self):
        e = ep('free_between_lines', 10, category='improvement', v5=False)
        e['outcome'] = {'opponentReceived': True}
        strengths, improvements, more, counts = run_select([e])
        self.assertEqual([x['kind'] for x in improvements], ['free_between_lines'])
        e2 = ep('free_between_lines', 10, category='improvement', v5=False)
        e2['outcome'] = {'opponentReceived': False}
        self.assertEqual(run_select([e2])[1], [])

    def test_a_weak_consequence_is_not_featured(self):
        strengths, _, _, _ = run_select([ep('press_delayed', 10, strength=.3)])
        self.assertEqual(strengths, [])

    def test_one_situation_is_shown_once(self):
        strengths, _, _, _ = run_select([ep('press_won', 10), ep('interception', 12)])   # same player, 2 s apart
        self.assertEqual(len(strengths), 1)

    def test_at_most_two_of_a_kind_and_nothing_padded(self):
        eps = [ep('press_won', 100*i, people=(f'p{i}',)) for i in range(5)]+[ep('interception', 1000, people=('q',))]
        strengths, improvements, _, _ = run_select(eps)
        self.assertEqual(sum(1 for e in strengths if e['kind'] == 'press_won'), 2)
        self.assertIn('interception', [e['kind'] for e in strengths])
        self.assertEqual(len(strengths), 3)
        self.assertEqual(improvements, [])

    def test_superseded_v2_kinds_are_never_featured(self):
        e = ep('offered_support', 10, v5=False)
        self.assertEqual(run_select([e])[0], [])


# ---------------------------------------------------------------- the words
class Words(unittest.TestCase):
    def setUp(self):
        s, a, b = run_scene(back_pass=True)
        self.data = s.build()
        self.engine = en.Engine(self.data)
        self.names = lg.Names(self.data, 'A', {}, {}, self.engine)

    def text(self, e):
        w = cw.moment_text(e, self.names, 5)
        return w, ' '.join(str(w[k]) for k in ('finding', 'what', 'why', 'after', 'assessment', 'pointer'))

    def test_every_moment_reads_without_labels_or_measurements(self):
        eps = offball.detect(self.engine)+pressing.detect(self.engine)
        self.assertTrue(eps)
        for e in eps:
            w, all_text = self.text(e)
            found = vc.audit([all_text])
            self.assertEqual((found['labels'], found['measures'], found['robotic']), ([], [], []), (e['kind'], all_text))
            self.assertTrue(w['details'])                            # the numbers are in the details

    def test_decision_and_outcome_are_kept_apart(self):
        s, a, b = run_scene()
        eng = en.Engine(s.build())
        names = lg.Names(eng.data, 'A', {}, {}, eng)
        e = [x for x in offball.detect(eng) if x['kind'] == 'run_unrewarded'][0]
        w = cw.moment_text(e, names, 5)
        self.assertIn("didn't arrive", w['assessment'])
        s, a, b = press_scene('cut_out')
        eng = en.Engine(s.build())
        names = lg.Names(eng.data, 'A', {}, {}, eng)
        e = [x for x in pressing.detect(eng) if x['kind'] == 'press_won'][0]
        w = cw.moment_text(e, names, 5)
        all_text = ' '.join(str(w[k]) for k in ('finding', 'what', 'why', 'after', 'assessment'))
        self.assertNotIn('caused', all_text)
        self.assertIn('with the pressure on', w['finding'])


if __name__ == '__main__':
    unittest.main()
