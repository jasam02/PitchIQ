"""The goal analysis (soccer/moments/goals.py) on synthetic scenes (moments_synth.Scene), with hand-made match states
(GOAL events, the timeline's stops, restart events) and possession v2 records:

- a counter-attack: the ball won in the middle third, carried 50 m and struck into the goal; the start is the gain, the
  end the strike (the goal time estimated from it), the scoring side gets where it won the ball and how far it moved
  it, the conceding side where it lost it; three attackers against the keeper in the box come out for both sides, and
  the keeper 10 m off the line when the ball was struck; the state's goal time 2 s late with the conceding team on
  the ball after the strike (picking it out of the net): that possession is not the start;
- the conceding team pushed up with two players goal-side: 'only 2 of the 10'; the same with three of them out of view,
  or with the attack starting near goal: nothing claimed (the camera does not show everyone, nobody can be goal-side
  near goal);
- the ball carrier not tracked (no attacker in the box): no box finding;
- a corner (set piece), a penalty (the ball still on the mark before the restart), a goal two seconds after a restart
  that ended a long stop with no ball placed (a penalty or a direct free kick, not told apart);
- a penalty told by the players' layout (law 14) with no ball, the goal time after the kick, the play that won it
  (the scoring team's last loss of the ball before it, in the penalty area); the layout held too short, or a defender
  inside the penalty area: no penalty;
- a goal with no positions: a note, no tracking findings; a goal whose scorer is unknown: not analysed;
- the conceding team on the ball one second before the goal after the scoring team's last gain: the start is that loss;
  the conceding team's possession followed by the scoring team's with no change recorded: a turnover there;
- a goal with nothing placed before it: kind 'unknown', the scoring team's last possession named;
- removed goals are left out, the signature follows the coach's corrections, for_team() splits scored and conceded,
  assemble() carries the section;
- every finding reads as a coach's sentence (voice.audit: no raw label, no measurement, no robotic phrase; players by
  voice.Ref, 'Team B's Player 8') and keeps the numbers it stands for in 'detail'.

Run: python -m unittest test_moments_goals        (from this directory)
"""
import unittest

import numpy as np

import moments_synth as ms
from soccer.moments import counter as ct
from soccer.moments import engine as en
from soccer.moments import goals as gl
from soccer.moments import language as lg
from soccer.moments import report as rp
from soccer.moments import voice as vc


def rec2(runs, changes=()):
    """A possession v2 record from (t0, t1, team or None, possessor id or None) runs."""
    people, idx = [], {}
    cols = {k: [] for k in ('t0', 't1', 'state', 'designation', 'confidence', 'possessor', 'ballSeen', 'decoded')}
    for t0, t1, team, who in runs:
        cols['t0'].append(float(t0))
        cols['t1'].append(float(t1))
        cols['state'].append({'A': 0, 'B': 1, None: 4}[team])
        cols['designation'].append(1 if team else 0)
        cols['confidence'].append(90 if team else -1)
        if who is not None and who not in idx:
            idx[who] = len(people)
            people.append({'id': who, 'label': who})
        cols['possessor'].append(idx[who] if who is not None else -1)
        cols['ballSeen'].append(100)
        cols['decoded'].append(-1)
    cols['people'] = people
    return {'timeline': cols, 'changes': list(changes)}


def change(frm, to, lost_at, won_at, lost_by=None, won_by=None):
    return {'from': frm, 'to': to, 'kind': 'open', 'lostAt': lost_at, 'wonAt': won_at, 'supported': True,
            'confidence': 'high', 'lostBy': lost_by, 'lostByLabel': lost_by, 'wonBy': won_by, 'wonByLabel': won_by}


def match_state(goals, timeline=None, events=()):
    """A match state: GOAL events [(t, team)] (a team of None: unknown), the timeline (IN_PLAY throughout by default)."""
    ev = [{'type': 'GOAL', 't': float(t), 'team': team, 'confidence': 'high', 'status': 'detected'} for t, team in goals]
    return {'events': ev + list(events), 'timeline': timeline if timeline is not None else
            [{'t0': ms.T0, 't1': ms.T0+120.0, 'state': 'IN_PLAY'}]}


def analyse(s, state, record=None, eps=()):
    data = s.build()
    engine = en.Engine(data)
    return gl.analyse(data, engine, list(eps), state, record), data


def words(goal, data, side):
    """The finding texts of one side ('scored' / 'conceded') of a goal."""
    return [f['text'] for f in findings(goal, data, side)]


def findings(goal, data, side):
    """The findings of one side of a goal: [{'text', 't', 'source', 'sure', 'detail'}]."""
    names = lg.Names(data, goal.team, {'A': 'white', 'B': 'red'}, {})
    return goal.record(names, lg.clock)[side]


def named(data, person_id):
    """How the findings name a person of the scene (voice.Ref's first mention: 'Team B's Player 8')."""
    return lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {}).ref(data.index_of[person_id]).first()


def counter_attack(pushed_up=False, hidden=(), carrier_tracked=True, keeper_out=False, won=(50, 0)):
    """A attacks right. B keeps the ball until 40 s; A's left central midfielder wins it in the middle of the pitch (A
    depth 50) and carries it 50 m in 6 s; A's strikers arrive in the box; the ball is in the goal at 47 s.
    pushed_up: B's outfield players high up the pitch when the ball is lost, two centre backs still goal-side."""
    s = ms.Scene(60, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    s.place(a['LCM'], 39, won[0], won[1])
    s.place(b['RCM'], 39, 105-won[0], -won[1])           # B's coordinates: 55 m from B's goal is A's 50, B's right A's left
    if pushed_up:
        for role in ('LB', 'RB', 'LM', 'LCM', 'RM', 'LS', 'RS'):
            s.place(b[role], 39, 70+ms.F442[role][0]/4, ms.F442[role][1])
        s.place(b['LCB'], 39, 40, 8)
        s.place(b['RCB'], 39, 40, -8)
    s.possession('B', 10, 40, carrier=b['RCM'])
    s.ball_with(b['RCM'], 10, 40)
    s.possession('A', 40, 47, carrier=a['LCM'])
    s.move(a['LCM'], 40, 46, 100, 0)
    s.ball_with(a['LCM'], 40, 46.4)
    s.ball[s.k(46.4):s.k(48)] = [105.5, 34.0]
    s.move(a['LS'], 40, 46, 92, 6)
    s.move(a['RS'], 40, 46, 92, -6)
    if not carrier_tracked:
        s.hide(a['LCM'], 44, 48)
        s.hide(a['LS'], 40, 48)
        s.hide(a['RS'], 40, 48)
    for role in hidden:
        s.hide(b[role], 38, 48)
    if keeper_out:
        s.move(b['GK'], 43, 46, 10, 0)                  # B's keeper 10 m off the line when the ball is struck
    pid = {p: s.people[i]['id'] for p, i in (('a7', a['LCM']), ('b8', b['RCM']))}
    record = rec2([(10, 40, 'B', pid['b8']), (40, 47, 'A', pid['a7'])],
                  [change('B', 'A', 39.8, 40.0, lost_by=pid['b8'], won_by=pid['a7'])])
    return s, record, pid


class CounterAttackTests(unittest.TestCase):
    def test_the_gain_starts_the_attack_and_both_sides_are_told(self):
        s, record, pid = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        # won 54 m from goal, shot 6 s later, 45 m towards goal all forward: a counter-attack (counter.py), started where B
        # lost it
        self.assertEqual((g.kind, g.start_kind, g.start), ('counter_attack', 'turnover', 39.8))
        self.assertEqual((g.counter['kind'], g.counter['zone'], g.counter['reasons']), ('counter_attack', 'own_half', []))
        self.assertGreaterEqual(g.counter['paceMS'], ct.PACE_MIN_MS)
        self.assertAlmostEqual(g.t_strike, 46.2, places=3)        # the ball's last fast move towards goal (24.5 m/s)
        self.assertAlmostEqual(g.t_in, 46.4, places=3)            # it was in the goal at the next sample
        self.assertEqual(g.quality['placed'], 1.0)
        self.assertEqual((g.facts['startZone']['third'], g.facts['startZone']['channel']), ('middle third', 'centre'))
        self.assertGreater(g.facts['progressionM'], 45)
        self.assertEqual(g.facts['lastOnBall']['id'], pid['a7'])
        self.assertEqual(g.facts['box']['attackers'], 3)
        self.assertEqual(g.facts['box']['defenders'], 1)
        scored, conceded = words(g, data, 'scored'), words(g, data, 'conceded')
        self.assertIn('Scored from a counter-attack: won the ball in central midfield and scored about seven seconds later, '
                      'before Team B could get back into shape.', scored)   # an estimate: 'about'
        self.assertIn('Moved the ball about half the length of the pitch towards goal in seven seconds.', scored)
        self.assertIn('Got numbers into the box: three Team A players in and around it when the ball was struck towards goal, '
                      'against one defender, counting the goalkeeper.', scored)
        self.assertIn(f"Conceded from a counter-attack: lost the ball in central midfield; by PitchIQ's estimate of who had the "
                      f"ball, {named(data, pid['b8'])} had it last, and Team A scored about seven seconds later.", conceded)
        self.assertTrue(any(t.startswith('Outnumbered in the box: one defender, counting the goalkeeper, against three attackers')
                            for t in conceded), conceded)
        # the numbers behind the words stay in the details
        details = {f['text'][:12]: f['detail'] for f in findings(g, data, 'conceded')}
        self.assertEqual(details['Conceded fro'], 'Lost the ball in the middle third (centre), about 54 m from its own goal; '
                                                  'Team A scored 6 s after winning it (possession estimate).')
        self.assertEqual(details['Outnumbered '], '3 Team A players and 1 defender (keeper included) in and around the box at 00:46.')
        # B's back four and three midfielders goal-side (7 of 10): no 'only N' claim
        self.assertEqual(g.facts['goalSideStart']['goalSide'], 7)
        self.assertFalse(any('between the ball and goal when the attack began' in t for t in conceded), conceded)

    def test_each_side_hears_the_place_in_its_own_direction(self):
        s, record, pid = counter_attack(won=(75, 15))       # A's attacking third, on A's left: B's own third, on B's right
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        scored, conceded = findings(g, data, 'scored'), findings(g, data, 'conceded')
        # won 29 m from goal and scored 6 s later: a high turnover (counter.py), high up the pitch for A, near B's own goal
        self.assertTrue(any(f['text'].startswith('Scored after winning the ball back high up the pitch: won the ball in the '
                                                 'final third on the left')
                            and 'the attacking third (left), about 29 m from goal' in f['detail'] for f in scored), scored)
        self.assertTrue(any(f['text'].startswith('Conceded after losing the ball close to their own goal: lost the ball in '
                                                 'their own third on the right')
                            and 'its own third (right), about 29 m from its own goal' in f['detail'] for f in conceded), conceded)

    def test_a_record_carries_the_window_to_watch_and_the_sources(self):
        s, record, _ = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        r = g.record(lg.Names(data, 'A', {}, {}), lg.clock)
        self.assertEqual((r['id'], r['team'], r['conceding'], r['kind'], r['startKind']),
                         ('goal-47.0', 'A', 'B', 'counter_attack', 'turnover'))
        self.assertEqual(r['counter']['kind'], 'counter_attack')
        # the breakdown's window: 2 s before the attack began to 2 s after the ball crossed the line (no celebrations)
        self.assertEqual(r['watch'], {'t0': 37.8, 't1': 48.4})
        self.assertEqual(r['tEstimated'], 46.4)
        for f in r['scored']+r['conceded']:
            self.assertIn(f['source'], ('tracking', 'possession estimate', 'match state', 'key moment'))
            self.assertIn(f['sure'], ('measured', 'estimated', 'fairly sure', 'clear', 'plausible', 'uncertain'))
            self.assertTrue(f['t'] is None or 37.8 <= f['t'] <= 48.4, f)
        self.assertNotIn('pid', str(r['facts']))

    def test_a_pushed_up_defence_is_named_only_when_enough_of_it_is_in_view(self):
        s, record, _ = counter_attack(pushed_up=True)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertEqual((g.facts['goalSideStart']['goalSide'], g.facts['goalSideStart']['outfield']), (2, 10))
        conceded = findings(g, data, 'conceded')
        self.assertTrue(any(f['text'] == "Only two Team B outfield players were between the ball and goal when the attack began, "
                                         "with the ball still in Team A's half; five seconds later there were none."
                            and f['detail'].startswith('2 of the 10 outfield players in view goal-side') for f in conceded), conceded)
        s, record, _ = counter_attack(pushed_up=True, hidden=('LM', 'RM', 'LS'))
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertEqual(g.facts['goalSideStart']['outfield'], 7)
        self.assertFalse(any('between the ball and goal when the attack began' in t for t in words(g, data, 'conceded')))

    def test_no_goal_side_claim_when_the_attack_starts_near_goal(self):
        s, record, _ = counter_attack(pushed_up=True)
        late = rec2([(10, 45, 'B', None), (45, 47, 'A', None)], [change('B', 'A', 44.8, 45.0)])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), late)
        self.assertEqual(g.start, 44.8)
        self.assertLess(g.facts['goalSideStart']['ballFromGoalM'], gl.GOAL_SIDE_FROM_M)
        self.assertFalse(any('between the ball and goal when the attack began' in t for t in words(g, data, 'conceded')))

    def test_the_keeper_off_the_line_at_the_strike_is_said(self):
        s, record, _ = counter_attack(keeper_out=True)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertEqual(g.facts['strike']['keeperOffLineM'], 10.0)
        self.assertGreater(g.facts['strike']['nearestDefenderM'], 20)
        conceded = words(g, data, 'conceded')
        self.assertIn('The goalkeeper appears to have been well off the goal line when the ball was struck towards goal.', conceded)
        # an estimate (the tracked ball at the strike) worded tentatively, the distance as what it means
        self.assertIn('Nobody appears to have closed the ball down: the nearest Team B outfield player was well away from it when '
                      'it was struck towards goal.', conceded)
        self.assertIn('Keeper about 10 m off the goal line when the ball was struck.', [f['detail'] for f in findings(g, data, 'conceded')])
        s, record, _ = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertFalse(any('off the goal line' in t for t in words(g, data, 'conceded')), 'a keeper on the line is not mentioned')

    def test_play_after_the_strike_is_not_the_attack(self):
        # the state's goal time 2 s late (the ball last seen in the net) and B on the ball after the strike (picking it out)
        s, _, pid = counter_attack()
        late = rec2([(10, 40, 'B', pid['b8']), (40, 46.3, 'A', pid['a7']), (47.0, 48.0, 'B', pid['b8'])],
                    [change('B', 'A', 39.8, 40.0, lost_by=pid['b8'], won_by=pid['a7'])])
        (g,), data = analyse(s, match_state([(48.5, 'A')]), late)
        self.assertEqual((g.start_kind, g.start), ('turnover', 39.8))
        self.assertAlmostEqual(g.t_in, 46.4, places=3)
        self.assertEqual(g.facts['seconds'], 6.6)

    def test_a_ball_loose_long_before_it_was_won_starts_the_attack_when_won(self):
        s, _, pid = counter_attack()
        loose = rec2([(10, 34, 'B', pid['b8']), (40, 47, 'A', pid['a7'])], [change('B', 'A', 34.0, 40.0, lost_by=pid['b8'], won_by=pid['a7'])])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), loose)
        self.assertEqual((g.start_kind, g.start), ('turnover', 40.0))

    def test_the_conceding_teams_possession_then_the_scoring_teams_is_a_turnover(self):
        s, _, pid = counter_attack()
        implied = rec2([(10, 39.5, 'B', pid['b8']), (40, 47, 'A', pid['a7'])])    # no change recorded between them
        (g,), data = analyse(s, match_state([(47.0, 'A')]), implied)
        self.assertEqual((g.start_kind, g.start), ('turnover', 39.5))
        self.assertTrue(g.facts['gain']['implied'])
        self.assertEqual((g.facts['gain']['lostBy'], g.facts['gain']['wonBy']), (pid['b8'], pid['a7']))
        self.assertTrue(any(t.startswith('Scored from a counter-attack: won the ball in central midfield')
                            for t in words(g, data, 'scored')))
        self.assertTrue(any(f"{named(data, pid['b8'])} had it last" in t for t in words(g, data, 'conceded')))

    def test_a_short_possible_stoppage_does_not_split_the_scoring_teams_possession(self):
        # BAR-RMA 62:55: a defender sat on the grass while play went on, read as a possible stoppage of 2.2 s; the card
        # said the scoring team 'had the ball for twelve seconds' of a 30 s spell
        s, _, pid = counter_attack()

        def spell(maybe_s):
            r = rec2([(5, 30, 'A', pid['a7']), (30, 30+maybe_s, None, None), (30+maybe_s, 47, 'A', pid['a7'])])
            r['timeline']['state'][1] = gl.POSSIBLE_STOP
            (g,), _ = analyse(s, match_state([(47.0, 'A')]), r)
            return g.start_kind, g.start
        self.assertEqual(spell(2.2), ('possession', 5.0))
        self.assertEqual(spell(4.0), ('possession', 34.0), 'a longer one still ends it')

    def test_an_untracked_ball_carrier_gives_no_box_count(self):
        s, record, _ = counter_attack(carrier_tracked=False)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertEqual(g.facts['box']['attackers'], 0)
        for side in ('scored', 'conceded'):
            self.assertFalse(any('the box' in t for t in words(g, data, side)))


def set_piece_scene():
    s = ms.Scene(60, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    for role in ('LS', 'RS', 'LCB'):
        s.place(a[role], 49, 96, ms.F442[role][1])
    for role in ('LCB', 'RCB'):
        s.place(b[role], 49, 6, ms.F442[role][1])
    return s, a, b


class RestartTests(unittest.TestCase):
    def test_a_corner(self):
        s, a, b = set_piece_scene()
        s.ball[s.k(50):s.k(55)] = [104.0, 1.0]
        timeline = [{'t0': 10.0, 't1': 40.0, 'state': 'IN_PLAY'}, {'t0': 40.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        corner = {'type': 'CORNER_KICK', 't': 50.0, 'team': 'A', 'status': 'detected'}
        (g,), data = analyse(s, match_state([(55.0, 'A')], timeline, [corner]))
        self.assertEqual((g.kind, g.start_kind, g.restart['type']), ('set_piece', 'restart', 'CORNER_KICK'))
        self.assertIn('Scored five seconds after a corner.', words(g, data, 'scored'))
        self.assertIn('Conceded five seconds after defending a corner.', words(g, data, 'conceded'))
        self.assertEqual(findings(g, data, 'scored')[0]['detail'], 'Goal 5 s after the corner at 00:50.')

    def test_a_corner_the_match_state_missed_is_taken_from_the_goal_review(self):
        # PSG v Bayern 32:34: players walking into the box for a corner were read as play; the review saw the ball still
        # at the flag and the corner taken (its creation): the goal is that corner, not open play
        s, a, b = set_piece_scene()
        s.ball[s.k(44):s.k(50)] = [104.0, 1.0]
        s.ball_state[s.k(44):s.k(50)] = 1
        (g,), data = analyse(s, match_state([(55.0, 'A')]))
        self.assertNotEqual(g.kind, 'set_piece')
        made = {'how': 'set_piece', 't': 50.0, 'team': 'A', 'corner': True}
        self.assertFalse(g._from_restart({'restartCreation': dict(made, team='B')}), "the other team's restart")
        self.assertFalse(g._from_restart({'restartCreation': dict(made, how='goalkeeper')}))
        self.assertFalse(g._from_restart({'restartCreation': None}))
        self.assertFalse(g._from_restart({'restartCreation': dict(made, t=56.0)}), 'after the goal')
        self.assertTrue(g._from_restart({'restartCreation': made}))
        self.assertEqual((g.kind, g.start, g.start_kind, g.gain, g.counter), ('set_piece', 50.0, 'restart', None, None))
        self.assertEqual(g.restart, {'t': 50.0, 'type': 'CORNER_KICK', 'team': 'A', 'how': 'frames'})
        self.assertFalse(g._from_restart({'restartCreation': made}), 'once')
        f = findings(g, data, 'scored')[0]
        self.assertEqual((f['text'], f['source']), ('Scored five seconds after a corner.', 'tracking'))
        self.assertEqual(f['detail'], 'Goal 5 s after the corner at 00:50 (seen on the frames: the match state missed the stop).')

    def test_a_throw_in_read_as_a_ball_won_is_no_counter_attack(self):
        # PSG v Bayern 76:58: a throw-in the match state missed was read as Bayern losing the ball, and the goal 16 s
        # later was told as a counter-attack: the attack began with the scoring team's own throw-in (open play after it,
        # more than SET_PIECE_S before the goal)
        s, a, b = set_piece_scene()
        (g,), data = analyse(s, match_state([(55.0, 'A')]))
        g.kind, g.counter = 'counter_attack', {'kind': 'counter_attack'}
        self.assertTrue(g._from_restart({'restartCreation': {'how': 'throw_in', 't': 39.0, 'team': 'A', 'corner': False}}))
        self.assertEqual((g.kind, g.start, g.start_kind, g.counter), ('open_play', 39.0, 'restart', None))
        self.assertEqual(g.restart['type'], 'THROW_IN')
        f = findings(g, data, 'scored')[0]
        self.assertEqual((f['text'], f['source']), ("The goal came about 15 seconds after Team A's own throw-in.", 'tracking'))
        # within SET_PIECE_S of the goal: a set piece
        (g,), data = analyse(s, match_state([(55.0, 'A')]))
        self.assertTrue(g._from_restart({'restartCreation': {'how': 'throw_in', 't': 45.0, 'team': 'A', 'corner': False}}))
        self.assertEqual(g.kind, 'set_piece')
        self.assertIn('Scored ten seconds after a throw-in.', words(g, data, 'scored'))

    def test_record_is_made_again_when_the_review_finds_the_set_piece(self):
        from soccer.moments import goal_review as grv
        s, a, b = set_piece_scene()
        (g,), data = analyse(s, match_state([(55.0, 'A')]))
        calls, real = [], grv.review

        def fake(goal, story, *args, **kw):
            calls.append((goal.kind, story.attack['kind'] if story.attack else None))
            return {'restartCreation': {'how': 'set_piece', 't': 50.0, 'team': 'A', 'corner': False}}
        grv.review = fake
        try:
            names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {})
            r = g.record(names, lg.clock)
        finally:
            grv.review = real
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], ('set_piece', 'restart'))
        self.assertEqual((r['kind'], r['start'], r['restart']['type']), ('set_piece', 50.0, 'FREE_KICK'))
        self.assertEqual(r['breakdown']['phases'][0]['text'], 'The attack began with a Team A free kick at 00:50.')

    def test_no_pressure_on_the_ball_is_claimed_for_a_set_piece_kick(self):
        # nobody may stand near the ball at a corner: the pressure over a set piece's build-up starts after the kick
        s, a, b = set_piece_scene()
        s.ball[s.k(45):s.k(50)] = [104.0, 1.0]                     # at the flag, then crossed into the box
        fly = slice(s.k(50), s.k(51.8))
        s.ball[fly] = np.linspace([104.0, 1.0], [99.0, 32.0], fly.stop-fly.start)
        s.ball_state[s.k(45):s.k(51.8)] = 1
        timeline = [{'t0': 10.0, 't1': 40.0, 'state': 'IN_PLAY'}, {'t0': 40.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        corner = {'type': 'CORNER_KICK', 't': 50.0, 'team': 'A', 'status': 'detected'}
        (g,), data = analyse(s, match_state([(51.8, 'A')], timeline, [corner]))
        self.assertEqual(g.kind, 'set_piece')
        self.assertNotIn('pressureM', g.facts, 'four samples after the kick: too few')
        self.assertFalse([w for w in words(g, data, 'conceded') if w.startswith('Little pressure on the ball')])

    def test_the_opponents_corner_before_a_goal_is_no_set_piece(self):
        s, a, b = set_piece_scene()
        timeline = [{'t0': 10.0, 't1': 40.0, 'state': 'IN_PLAY'}, {'t0': 40.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        corner = {'type': 'CORNER_KICK', 't': 50.0, 'team': 'B', 'status': 'detected'}
        (g,), data = analyse(s, match_state([(58.0, 'A')], timeline, [corner]))
        self.assertEqual((g.kind, g.start_kind), ('open_play', 'restart'))
        self.assertIn('The goal came eight seconds after an opposition corner: Team A won the ball after it.', words(g, data, 'scored'))
        self.assertIn('Conceded eight seconds after their own corner: they lost the ball after the restart.', words(g, data, 'conceded'))

    def test_a_penalty_is_the_ball_still_on_the_mark(self):
        s, a, b = set_piece_scene()
        s.ball[s.k(45):s.k(50)] = [105.0-gl.PENALTY_MARK_M, 34.0]
        timeline = [{'t0': 10.0, 't1': 30.0, 'state': 'IN_PLAY'}, {'t0': 30.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        restart = {'type': 'UNKNOWN_RESTART', 't': 50.0, 'team': None, 'status': 'detected'}
        (g,), data = analyse(s, match_state([(51.5, 'A')], timeline, [restart]))
        self.assertEqual((g.kind, g.restart['type']), ('penalty', 'PENALTY_KICK'))
        self.assertIn('Scored from the penalty spot: the ball was still on the penalty mark before the kick.', words(g, data, 'scored'))
        # the play that won it: when play stopped for it (the stop before the restart; audit COA-12)
        self.assertTrue(words(g, data, 'conceded')[0].startswith('Gave away a penalty around 00:30, when play stopped.'),
                        words(g, data, 'conceded'))
        # the ball still on the mark at the other end (the scoring team's own penalty area): no penalty
        s, a, b = set_piece_scene()
        s.ball[s.k(45):s.k(50)] = [gl.PENALTY_MARK_M, 34.0]
        (g,), data = analyse(s, match_state([(51.5, 'A')], timeline, [restart]))
        self.assertNotEqual(g.kind, 'penalty')

    def test_a_goal_straight_after_a_long_stop_with_no_ball_is_a_penalty_or_a_direct_free_kick(self):
        s, a, b = set_piece_scene()
        timeline = [{'t0': 10.0, 't1': 20.0, 'state': 'IN_PLAY'}, {'t0': 20.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        restart = {'type': 'UNKNOWN_RESTART', 't': 50.0, 'team': None, 'status': 'detected'}
        (g,), data = analyse(s, match_state([(52.0, 'B')], timeline, [restart]))
        self.assertEqual((g.kind, g.restart['stopSeconds']), ('direct_set_piece', 30.0))
        first = findings(g, data, 'scored')[0]
        self.assertTrue(first['text'].startswith('Scored two seconds after play restarted following a long stoppage: straight '
                                                 'from a penalty or a direct free kick'), first['text'])
        self.assertEqual(first['detail'], 'Goal 2 s after a restart that ended a stop of 30 s.')
        # the same restart six seconds before the goal: an ordinary restart, nothing about a penalty
        (g,), data = analyse(s, match_state([(56.0, 'B')], timeline, [restart]))
        self.assertNotEqual(g.kind, 'direct_set_piece')
        self.assertFalse(any('penalty' in t for t in words(g, data, 'scored')))


def penalty_scene(held=(40.0, 45.0), defender_in_box=False):
    """A attacks right. A's left striker stands 3 m behind the penalty mark of B's goal, B's keeper on the goal line,
    everyone else where the formation puts them (outside the penalty area) during `held`; then A's right striker runs
    into the box (the layout breaks). The ball is never placed."""
    s = ms.Scene(60, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    s.place(a['LS'], held[0], 105-gl.PENALTY_MARK_M-3, 0)
    s.place(b['GK'], held[0], .5, 0)
    s.place(a['RS'], held[1]+.2, 97, 6)
    if defender_in_box:
        s.place(b['LCB'], held[0], 8, 12)
    return s, a, b


class Moving:
    """Ten outfield players a side at 5 Hz from 0 to 200 s, each at `speed(t)` m/s; the ball at `ball(t)`; possession v2's
    carrier `carrier(t)` (a person index or -1)."""

    def __init__(self, speed, ball=lambda t: (50.0, 34.0), carrier=lambda t: -1):
        self.t = np.arange(0.0, 200.0, .2)
        n, k = len(self.t), 20
        self._rows = [slice(i*k, (i+1)*k) for i in range(n)]
        self.pid = np.tile(np.arange(k), n)
        sp = np.repeat([speed(t) for t in self.t], k)
        self.vx, self.vy = sp, np.zeros_like(sp)
        self.is_keeper = np.zeros(k, bool)
        self.team_of = np.array([1]*10+[2]*10)
        self.people = [{'id': f"{'A' if i < 10 else 'B'}-P{i:03d}", 'display': None} for i in range(k)]
        self.ball = np.array([ball(t) for t in self.t], float)
        self.calibrated = np.ones(n, bool)
        self.possCarrier = np.array([carrier(t) for t in self.t], int)
        self.length, self.width = 105.0, 68.0

    def rows(self, s):
        return self._rows[s]

    def sample_at(self, t):
        return int(np.clip(round(float(t)/.2), 0, len(self.t)-1))


class QuietStopTests(unittest.TestCase):
    """goals.quiet_timeline: players standing in a 'possible stoppage' of the match state (Bosnia 98:28-98:50, a corner
    set up after a save, read as a regain in the box)."""

    TIMELINE = [{'t0': 0.0, 't1': 120.0, 'state': 'IN_PLAY'}, {'t0': 120.0, 't1': 150.0, 'state': 'POSSIBLE_STOPPAGE'},
                {'t0': 150.0, 't1': 200.0, 'state': 'IN_PLAY'}]

    def test_a_spell_of_standing_players_in_a_possible_stoppage_is_a_dead_ball(self):
        d = Moving(lambda t: .3 if 128.0 <= t <= 146.0 else 2.2)
        rows = gl.quiet_timeline(d, self.TIMELINE)
        quiet = [r for r in rows if r.get('quiet')]
        self.assertEqual(len(quiet), 1)
        self.assertAlmostEqual(quiet[0]['t0'], 128.0, delta=.5)
        self.assertAlmostEqual(quiet[0]['t1'], 146.0, delta=.5)
        self.assertEqual([r['state'] for r in rows], ['IN_PLAY', 'POSSIBLE_STOPPAGE', 'POSSIBLE_STOPPAGE', 'POSSIBLE_STOPPAGE',
                                                      'IN_PLAY'])
        self.assertEqual(gl._restart_before(rows, [], 160.0, 60.0), (quiet[0]['t1'], None))
        self.assertEqual(gl._restart_before(self.TIMELINE, [], 160.0, 60.0), (None, None), 'the match state alone: play')

    def test_players_moving_in_it_or_standing_too_briefly_are_not(self):
        for speed in (lambda t: 2.0, lambda t: .3 if 130.0 <= t <= 134.0 else 2.2):
            self.assertFalse([r for r in gl.quiet_timeline(Moving(speed), self.TIMELINE) if r.get('quiet')])

    def test_standing_in_play_is_left_to_the_match_state(self):
        rows = [{'t0': 0.0, 't1': 200.0, 'state': 'IN_PLAY'}]
        self.assertEqual(gl.quiet_timeline(Moving(lambda t: .3 if 128.0 <= t <= 146.0 else 2.2), rows), rows)


class LongBallTests(unittest.TestCase):
    """goals.Goal._settled: a change of possession across a long kick is won where the scoring team first had the ball
    (Bosnia 30:30: Qatar's keeper kicking long from his six-yard box, read as Bosnia winning it 8 m from goal)."""

    def goal(self, d):
        g = gl.Goal.__new__(gl.Goal)
        g.data, g.team = d, 'B'
        return g

    def test_the_win_is_where_the_scoring_team_first_had_the_ball(self):
        kick = lambda t: (100.0, 34.0) if t < 60.0 else (55.0, 10.0) if t >= 63.0 else (100.0-15*(t-60), 34.0-8*(t-60))  # noqa
        d = Moving(lambda t: 2.0, kick, lambda t: 12 if t >= 64.0 else 1 if t < 60.0 else -1)
        gain = {'lostAt': 60.0, 'wonAt': 60.4, 'lostBy': 'A-P001', 'wonBy': None, 'confidence': 'uncertain'}
        out = self.goal(d)._settled(gain)
        self.assertEqual((out['wonAt'], out['settled'], out['wonBy'], out['lostAt']), (64.0, True, 'B-P012', 60.0))

    def test_a_change_where_it_was_lost_stays(self):
        near = lambda t: (60.0, 34.0) if t < 60.0 else (66.0, 30.0)     # noqa: E731
        d = Moving(lambda t: 2.0, near, lambda t: 12 if t >= 60.6 else 1 if t < 60.0 else -1)
        self.assertIsNone(self.goal(d)._settled({'lostAt': 60.0, 'wonAt': 60.4, 'wonBy': None}))


class LateWhistleTests(unittest.TestCase):
    """goals.whistle_spans / stop_late_whistles: play stopped at the whistle, before the match state saw the stop (PSG v
    Bayern 15:14 foul, its stop at 15:35; 87:12, at 87:30: a pressing win featured from the free kick's set-up)."""

    def state(self, why, events=()):
        return {'timeline': [{'t0': 0.0, 't1': 120.0, 'state': 'IN_PLAY'},
                             {'t0': 120.0, 't1': 140.0, 'state': 'OUT_OF_PLAY', 'why': why},
                             {'t0': 140.0, 't1': 200.0, 'state': 'IN_PLAY'}], 'events': list(events)}

    def test_the_wait_after_a_whistle_is_no_open_play(self):
        d = Moving(lambda t: .6 if 100.0 <= t < 140.0 else 2.2)
        d.open_play = np.ones(len(d.t), bool)
        spans = gl.stop_late_whistles(d, self.state('free kick'))
        self.assertEqual(len(spans), 1)
        self.assertAlmostEqual(spans[0][0], 100.0, delta=.5)
        self.assertEqual(spans[0][1], 120.0)
        self.assertFalse(d.open_play[(d.t >= 101.0) & (d.t < 120.0)].any())
        self.assertTrue(d.open_play[d.t < 99.0].all() and d.open_play[d.t >= 120.0].all())
        call = {'type': 'FOUL_OR_WHISTLE_STOPPAGE', 't': 120.0}
        self.assertEqual(len(gl.whistle_spans(d, self.state('unknown restart', [call]))), 1, 'the whistle event')

    def test_a_ball_out_or_play_up_to_the_stop_is_left_alone(self):
        slow = Moving(lambda t: .6 if 100.0 <= t < 140.0 else 2.2)
        self.assertEqual(gl.whistle_spans(slow, self.state('throw in')), [], 'the ball went out when the state says')
        lively = Moving(lambda t: .6 if 120.0 <= t < 140.0 else 2.2)
        self.assertEqual(gl.whistle_spans(lively, self.state('free kick')), [], 'they played until the stop')


class PenaltyLayoutTests(unittest.TestCase):
    def test_the_layout_tells_a_penalty_and_the_goal_comes_after_the_kick(self):
        s, a, b = penalty_scene()
        (g,), data = analyse(s, match_state([(45.8, 'A')]))
        self.assertEqual((g.kind, g.restart['type'], g.restart['how']), ('penalty', 'PENALTY_KICK', 'layout'))
        self.assertEqual((g.start, g.restart['t'], g.t_in), (40.0, 45.0, 45.0))
        self.assertIn('Scored from the penalty spot: PitchIQ saw the players line up for the kick.', words(g, data, 'scored'))
        self.assertTrue(words(g, data, 'conceded')[0].startswith('Gave away a penalty. The tracking did not show the play'))
        # the state's goal time can come before the kick (its stop began while the players stood for the penalty)
        (g,), data = analyse(s, match_state([(43.0, 'A')]))
        self.assertEqual((g.kind, g.t_in), ('penalty', 45.0))

    def test_the_play_that_won_it_is_the_scoring_teams_last_loss_of_the_ball(self):
        s, a, b = penalty_scene()
        s.ball[s.k(24):s.k(26)] = [100.0, 30.0]            # in B's penalty area, 5 m from the goal line
        taker = s.people[a['LS']]['id']
        record = rec2([(10, 25, 'A', taker)], [change('A', 'B', 25.0, 27.0, lost_by=taker)])
        (g,), data = analyse(s, match_state([(45.8, 'A')]), record)
        self.assertEqual(g.foul['t'], 25.0)
        self.assertEqual(g.foul['ball'], {'fromGoalM': 5.0, 'lateralM': 4.0, 'inBox': True})
        won = [f for f in findings(g, data, 'scored') if f['text'].startswith('Won a penalty')]
        self.assertEqual([f['text'] for f in won], [f"Won a penalty: by PitchIQ's estimate of who had the ball, the attack that "
                                                    f"earned it stopped around 00:25 with {named(data, taker)} on the ball deep "
                                                    f"in the box."])
        self.assertEqual(won[0]['detail'], 'The attack stopped at 00:25 in the penalty area, about 6 m from goal (possession '
                                           'estimate).')                 # 5 m out, 4 m wide: about 6 m from the goal itself
        names = lg.Names(data, 'B', {'A': 'white', 'B': 'red'}, {})
        conceded = [f['text'] for f in g.record(names, lg.clock)['conceded']]
        self.assertEqual(conceded, [f"Gave away a penalty around 00:25: by PitchIQ's estimate of who had the ball, the attack "
                                    f"stopped there with {named(data, taker)} on the ball deep in the box. The contact itself "
                                    f"can't be seen on the tracking, so it's worth checking on the video."])

    def test_the_kick_is_when_the_ball_leaves_the_mark(self):
        # the layout stops being seen at 45 s (the striker runs into the box) but the ball stays on the mark until 47 s:
        # the kick is when it leaves (amateur 76:38: 76:31 was said, the ball left the mark at 76:37.5; audit COA-12)
        s, a, b = penalty_scene()
        on = slice(s.k(40.0), s.k(47.2))
        s.ball[on] = [105.0-gl.PENALTY_MARK_M, 34.0]
        s.ball_state[on] = 1
        fly = slice(s.k(47.2), s.k(47.8))
        s.ball[fly] = np.linspace([97.0, 34.0], [104.5, 34.5], fly.stop-fly.start)
        s.ball_state[fly] = 1
        (g,), data = analyse(s, match_state([(47.8, 'A')]))
        self.assertEqual((g.kind, g.restart['how']), ('penalty', 'layout'))
        self.assertAlmostEqual(g.restart['t'], 47.0, delta=.21)
        self.assertEqual(g.t_in, g.restart['t'])
        self.assertEqual(g.start, 40.0, 'the players lined up from 40 s')
        # the ball not seen on the mark: the layout's end, as before
        s, a, b = penalty_scene()
        (g,), data = analyse(s, match_state([(47.8, 'A')]))
        self.assertEqual(g.restart['t'], 45.0)

    def test_the_foul_is_when_play_stopped_for_it(self):
        # play stopped at 27 s; a short spell the state calls IN_PLAY while the players line up (39-45 s) does not hide
        # it; the scoring team's last loss 85 s earlier is not the foul (amateur: 74:06 said, play stopped at 75:31.3)
        timeline = [{'t0': 10.0, 't1': 27.0, 'state': 'IN_PLAY'}, {'t0': 27.0, 't1': 39.0, 'state': 'POSSIBLE_STOPPAGE'},
                    {'t0': 39.0, 't1': 45.2, 'state': 'IN_PLAY'}, {'t0': 45.2, 't1': 70.0, 'state': 'OUT_OF_PLAY'}]
        s, a, b = penalty_scene()
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline))
        self.assertEqual((g.foul['t'], g.foul['how'], g.foul['who']), (27.0, 'stoppage', None))
        self.assertIn('Won a penalty: play stopped for it around 00:27.', words(g, data, 'scored'))
        self.assertTrue(words(g, data, 'conceded')[0].startswith('Gave away a penalty around 00:27, when play stopped.'),
                        words(g, data, 'conceded'))
        # a loss of the ball by the scoring team just before play stopped names the foul, as before
        taker = s.people[a['LS']]['id']
        record = rec2([(10, 25, 'A', taker)], [change('A', 'B', 25.0, 27.0, lost_by=taker)])
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline), record)
        self.assertEqual((g.foul['t'], g.foul.get('how')), (25.0, None))
        # ... but not one long before it
        record = rec2([(10, 12, 'A', taker)], [change('A', 'B', 12.0, 14.0, lost_by=taker)])
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline), record)
        self.assertEqual((g.foul['t'], g.foul['how']), (27.0, 'stoppage'))

    def test_the_stoppage_reaches_back_three_minutes_at_most(self):
        # CAN-ISL 69:40: a low-confidence 'possible stoppage' row from 65:11 over open play, then replays from 68:02 to
        # the layout at 69:35.4 (play stopped at about 67:53): the foul is put at 68:02, not 4.4 minutes back
        rows = [{'t0': 3800.0, 't1': 3911.0, 'state': 'IN_PLAY'}, {'t0': 3911.0, 't1': 4082.0, 'state': 'POSSIBLE_STOPPAGE'},
                {'t0': 4082.0, 't1': 4175.4, 'state': 'UNKNOWN'}, {'t0': 4175.4, 't1': 4180.4, 'state': 'OUT_OF_PLAY'}]
        self.assertEqual(gl.Goal._stop_before(rows, 4175.4), 4082.0)
        self.assertEqual(gl.Goal._stop_before(rows[:2]+[{'t0': 4082.0, 't1': 4175.4, 'state': 'IN_PLAY'}], 4175.4), None,
                         'a stoppage that ended over 20 s before')
        self.assertEqual(gl.Goal._stop_before([{'t0': 0.0, 't1': 100.0, 'state': 'IN_PLAY'},
                                               {'t0': 100.0, 't1': 105.0, 'state': 'OUT_OF_PLAY'}], 106.0), None, 'too short')

    def test_a_second_of_play_inside_the_stoppage_does_not_end_it(self):
        # PSG v Bayern 15:59.6: 1 s the state called play in a 90 s wait for the penalty decision; 3 s still ends it
        rows = [{'t0': 0.0, 't1': 100.0, 'state': 'IN_PLAY'}, {'t0': 100.0, 't1': 130.0, 'state': 'OUT_OF_PLAY'},
                {'t0': 130.0, 't1': 131.0, 'state': 'IN_PLAY'}, {'t0': 131.0, 't1': 180.0, 'state': 'POSSIBLE_STOPPAGE'}]
        self.assertEqual(gl.Goal._stop_before(rows, 175.0), 100.0)
        rows[2]['t1'] = rows[3]['t0'] = 133.0
        self.assertEqual(gl.Goal._stop_before(rows, 175.0), 133.0)

    def _stood_still_from(self, t_still):
        """The penalty scene with every outfield player running across (about 4 m/s) until t_still and standing after
        it; the state calls it play until 27 s, the ball seen in B's penalty area until t_still and then 'seen' at a
        spare ball by the touchline."""
        s, a, b = penalty_scene()
        for team, ids in (('A', a), ('B', b)):
            for role, pid in ids.items():
                if role == 'GK' or (team == 'A' and role in ('LS', 'RS')):
                    continue
                d, lat = ms.F442[role]
                t, out = 10.0, True
                while t < t_still-1e-6:                    # 8 m legs of 2 s, out and back
                    s.move(pid, t, min(t+2.0, t_still), d+8.0 if out else d, lat)
                    t, out = t+2.0, not out
        s.ball[s.k(15):s.k(t_still)] = [97.0, 30.0]
        s.ball_state[s.k(15):s.k(t_still)] = 1
        s.ball[s.k(t_still):s.k(39)] = [50.0, 66.0]
        s.ball_state[s.k(t_still):s.k(39)] = 1
        return s, a, b

    def test_the_foul_is_when_the_players_stopped_playing(self):
        # PSG v Bayern 15:13: the foul in the box, the players standing from 15:15 while the match state read play until
        # 15:35; a 'ball' after it is a spare ball by the touchline (the penalty is not won 53 m from goal)
        timeline = [{'t0': 10.0, 't1': 27.0, 'state': 'IN_PLAY'}, {'t0': 27.0, 't1': 39.0, 'state': 'POSSIBLE_STOPPAGE'},
                    {'t0': 39.0, 't1': 45.2, 'state': 'IN_PLAY'}, {'t0': 45.2, 't1': 70.0, 'state': 'OUT_OF_PLAY'}]
        s, a, b = self._stood_still_from(20.0)
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline))
        self.assertEqual((g.foul['how'], g.foul['who']), ('stoppage', None))
        self.assertAlmostEqual(g.foul['t'], 20.0, delta=.61)
        self.assertEqual(g.foul['ball']['inBox'], True)
        self.assertIn('Won a penalty: play stopped for it around 00:20 with the ball deep in the box.',
                      words(g, data, 'scored'))
        # play right up to the state's stop: the stop itself, as before
        s, a, b = self._stood_still_from(27.0)
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline))
        self.assertAlmostEqual(g.foul['t'], 27.0, delta=.21)

    def test_a_burst_of_movement_in_the_wait_is_not_play(self):
        # amateur 76:02: players standing after the foul, a jog of under half a second at 76:16 (to the referee, a ball
        # knocked back): the stop is still when play ended, not after the jog
        timeline = [{'t0': 10.0, 't1': 27.0, 'state': 'IN_PLAY'}, {'t0': 27.0, 't1': 39.0, 'state': 'POSSIBLE_STOPPAGE'},
                    {'t0': 39.0, 't1': 45.2, 'state': 'IN_PLAY'}, {'t0': 45.2, 't1': 70.0, 'state': 'OUT_OF_PLAY'}]
        s, a, b = self._stood_still_from(20.0)
        for team, ids in (('A', a), ('B', b)):
            for role, pid in ids.items():
                if role == 'GK' or (team == 'A' and role in ('LS', 'RS')):
                    continue
                d, lat = ms.F442[role]
                s.move(pid, 24.0, 24.4, d+10.0, lat)    # 2 m in 0.4 s, then standing again
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline))
        self.assertAlmostEqual(g.foul['t'], 20.0, delta=.61)
        self.assertEqual(g.foul['ball']['inBox'], True)

    def test_a_ball_seen_off_the_pitch_is_not_where_the_foul_was(self):
        # amateur 76:01: in a goalmouth scramble the camera could not follow, 'sightings' behind the goal line
        timeline = [{'t0': 10.0, 't1': 27.0, 'state': 'IN_PLAY'}, {'t0': 27.0, 't1': 39.0, 'state': 'POSSIBLE_STOPPAGE'},
                    {'t0': 39.0, 't1': 45.2, 'state': 'IN_PLAY'}, {'t0': 45.2, 't1': 70.0, 'state': 'OUT_OF_PLAY'}]
        s, a, b = self._stood_still_from(20.0)
        s.ball[s.k(19.0):s.k(20.0)] = [110.0, 25.0]           # 5 m behind B's goal line
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline))
        self.assertAlmostEqual(g.foul['t'], 20.0, delta=.61)
        self.assertEqual(g.foul['ball']['inBox'], True)
        self.assertGreater(g.foul['ball']['fromGoalM'], 0)

    def test_no_penalty_when_the_layout_is_short_or_a_defender_is_in_the_box(self):
        s, a, b = penalty_scene(held=(44.6, 45.0))
        (g,), data = analyse(s, match_state([(45.8, 'A')]))
        self.assertNotEqual(g.kind, 'penalty')
        s, a, b = penalty_scene(defender_in_box=True)
        (g,), data = analyse(s, match_state([(45.8, 'A')]))
        self.assertNotEqual(g.kind, 'penalty')


class LimitTests(unittest.TestCase):
    def test_no_positions_gives_a_note_and_no_tracking_findings(self):
        s = ms.Scene(60, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        for pid in list(a.values())+list(b.values()):
            s.hide(pid, 10, 70)                         # nobody placed over the whole 60 s look-back
        (g,), data = analyse(s, match_state([(50.0, 'B')]))
        self.assertEqual((g.start_kind, g.start), ('sustained', 10.0))          # LOOKBACK_S (60 s) back, at most to the start
        self.assertEqual(g.quality['placed'], 0.0)
        self.assertTrue(any('too little to analyse' in n for n in g.notes), g.notes)
        self.assertEqual(words(g, data, 'scored'), [])
        self.assertEqual(words(g, data, 'conceded'), [])
        self.assertNotIn('box', g.facts)
        self.assertEqual(g.kind, 'unknown')

    def test_a_goal_not_seen_names_the_scoring_teams_last_possession(self):
        s = ms.Scene(60, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        for pid in list(a.values())+list(b.values()):
            s.hide(pid, 15, 70)
        s.ball[s.k(13):s.k(14.4)] = [10.0, 34.0]            # B attacks left: 10 m from A's goal, in the penalty area
        carrier = s.people[b['LS']]['id']
        (g,), data = analyse(s, match_state([(50.0, 'B')]), rec2([(12, 14, 'B', carrier)]))
        self.assertEqual(g.kind, 'unknown')
        self.assertEqual((g.facts['lastSeen']['t'], g.facts['lastSeen']['gapS']), (14.0, 36.0))
        line = (f"PitchIQ did not see the play before this goal (the tracking placed too little of it). By PitchIQ's estimate of "
                f"who had the ball, Team B last had it around 00:14, about 35 seconds before the goal, with {named(data, carrier)} "
                f"on it deep in the box.")
        names = lg.Names(data, 'B', {'A': 'white', 'B': 'red'}, {})
        r = g.record(names, lg.clock)
        self.assertEqual(([f['text'] for f in r['scored']], [f['text'] for f in r['conceded']]), ([line], [line]))
        self.assertEqual(r['scored'][0]['detail'], 'Last on the ball at 00:14 in the penalty area, about 10 m from goal, 36 s '
                                                   'before the goal (possession estimate).')

    def test_an_unknown_scorer_is_not_analysed(self):
        s, record, _ = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, None)]), record)
        self.assertIsNone(g.team)
        self.assertTrue(g.notes[0].startswith('Which team scored is not known'))
        r = g.record(lg.Names(data, 'A', {}, {}), lg.clock)
        self.assertEqual((r['scored'], r['conceded'], r['kind']), ([], [], 'unknown'))

    def test_a_loss_after_the_last_gain_starts_the_attack(self):
        s, record, pid = counter_attack()
        loss = rec2([(10, 20, 'A', None), (20, 45, 'B', pid['b8']), (45, 47, None, None)], [change('A', 'B', 19.8, 20.0)])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), loss)
        self.assertEqual((g.start_kind, g.start), ('loss', 45.0))
        # lost 13 m from B's goal and scored a second later: a high turnover (counter.py)
        self.assertEqual(words(g, data, 'scored')[0], "Scored after winning the ball back high up the pitch: Team A scored about "
                                                      "a second after Team B lost control of the ball, by PitchIQ's estimate of "
                                                      "who had the ball; how Team A won it is not clear from the tracking.")
        self.assertTrue(words(g, data, 'conceded')[0].startswith('Lost control of the ball about a second before the goal'))

    def test_a_ball_win_the_review_saw_starts_an_attack_the_card_saw_no_win_for(self):
        # amateur 16:41: the card's start was Team A losing control 35 s before the goal, how Team B won it 'not clear';
        # the goal review saw the tackle on the frames 8 s before it
        from soccer.moments import goal_review as grv
        s, record, pid = counter_attack()
        loss = rec2([(10, 25, 'B', pid['b8']), (25, 47, None, None)], [])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), loss)
        self.assertEqual((g.start_kind, g.start), ('loss', 25.0))
        calls, real = [], grv.review

        def fake(goal, story, *args, **kw):
            calls.append((goal.start_kind, goal.start))
            return {'wonCreation': {'how': 'challenge', 't': 40.0, 'team': 'A', 'by': pid['a7'], 'from': pid['b8']}}
        grv.review = fake
        try:
            r = g.record(lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {}), lg.clock)
        finally:
            grv.review = real
        self.assertEqual(calls, [('loss', 25.0), ('turnover', 40.0)])
        self.assertEqual((r['start'], r['startKind'], r['facts']['gain']['wonAt'], r['facts']['gain']['confidence']),
                         (40.0, 'turnover', 40.0, 'frames'))
        self.assertEqual(r['kind'], 'counter_attack')               # won in midfield, scored 7 s later
        self.assertFalse([f['text'] for f in r['scored'] if 'not clear' in f['text']])
        # a win the review saw within WIN_LATER_S of the start, or a start that already saw the win: nothing changes
        (g,), data = analyse(s, match_state([(47.0, 'A')]), loss)
        self.assertFalse(g._from_win({'wonCreation': {'how': 'won', 't': 28.0, 'team': 'A'}}))
        self.assertFalse(g._from_win({'wonCreation': {'how': 'won', 't': 40.0, 'team': 'B'}}))
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertEqual(g.start_kind, 'turnover')
        self.assertFalse(g._from_win({'wonCreation': {'how': 'won', 't': 45.0, 'team': 'A'}}))

    def test_the_findings_read_as_prose_with_the_numbers_in_detail(self):
        scenes = [(counter_attack(), 47.0), (counter_attack(pushed_up=True), 47.0), (counter_attack(keeper_out=True), 47.0)]
        for (s, record, _), t in scenes:
            (g,), data = analyse(s, match_state([(t, 'A')]), record)
            for side in ('scored', 'conceded'):
                items = findings(g, data, side)
                found = vc.audit([f['text'] for f in items])
                self.assertEqual((found['labels'], found['measures'], found['robotic']), ([], [], []), items)
                for f in items:
                    self.assertIsInstance(f['detail'], str)
                    self.assertNotIn('(possession estimate', f['text'])
                    self.assertNotIn(' s ', f['text'] + ' ')               # seconds as words ('seven seconds'), never '7 s'
                self.assertTrue(any(vc.MEASURE.search(f['detail']) for f in items), items)


class SectionTests(unittest.TestCase):
    def test_removed_goals_are_left_out_and_the_signature_follows_corrections(self):
        state = match_state([(47.0, 'A'), (60.0, 'B')])
        self.assertEqual([e['t'] for e in gl.goal_events(state)], [47.0, 60.0])
        before = gl.signature(state)
        state['events'][1]['status'] = 'removed'
        self.assertEqual([e['t'] for e in gl.goal_events(state)], [47.0])
        self.assertNotEqual(gl.signature(state), before)
        state['events'][0]['team'] = 'B'
        self.assertEqual(gl.signature(state), [(47.0, 'B', 'detected', False)])

    def test_for_team_splits_scored_and_conceded(self):
        s, record, _ = counter_attack()
        found, data = analyse(s, match_state([(47.0, 'A'), (65.0, 'B')]), record)
        names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {})
        sec = gl.for_team(found, 'A', names, lg.clock)
        self.assertEqual([g['t'] for g in sec['scored']], [47.0])
        self.assertEqual([g['t'] for g in sec['conceded']], [65.0])
        self.assertEqual(sec['scored'][0]['findings'], found[0].record(names, lg.clock)['scored'])
        self.assertNotIn('conceded', sec['scored'][0])
        self.assertNotIn('scored', sec['conceded'][0])
        other = gl.for_team(found, 'B', lg.Names(data, 'B', {}, {}), lg.clock)
        self.assertEqual(([g['t'] for g in other['scored']], [g['t'] for g in other['conceded']]), ([65.0], [47.0]))
        self.assertIn('no pass, scorer or assist is named', sec['note'])

    def test_assemble_carries_the_section(self):
        s, record, _ = counter_attack()
        found, data = analyse(s, match_state([(47.0, 'A')]), record)
        engine = en.Engine(data)
        prof = rp._profile({'level': 4, 'ageGroup': 'Adult', 'format': '11v11'})
        sec = gl.for_team(found, 'A', lg.Names(data, 'A', {}, {}), lg.clock)
        rep = rp.assemble(data, engine, [], 'A', prof, {'A': 'white', 'B': 'red'}, {}, 'test', goals_section=sec)
        self.assertEqual(rep['goals'], sec)
        self.assertIsNone(rp.assemble(data, engine, [], 'A', prof, {}, {}, 'test')['goals'])


if __name__ == '__main__':
    unittest.main()
