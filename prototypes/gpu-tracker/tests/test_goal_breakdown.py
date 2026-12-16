"""The goal breakdown (soccer/moments/goal_story.py) on synthetic scenes (moments_synth.Scene) with hand-made match
states and possession v2 records (the helpers of test_moments_goals): the ten situations the goal analysis must handle.

- a short counter-attack: four phases in order, contiguous, inside the attack, the finish ending at the goal (nothing
  after it), the quick transition and the run behind among the positives, an annotated key frame per phase;
- a long possession build-up: the start where the scoring team's possession began (60 s look-back), extended up to
  120 s while that possession runs on, and said to be estimated;
- a set piece: the build-up begins with the team's own corner;
- a rebound: the finish starts at the second strike;
- a defensive mistake: few players behind the ball when it was lost is the conceding team's first point;
- an organised defence: no criticism forced; the breakdown says the defence was organised and beaten;
- too little of the ball tracked: phases split by time and said so, no progression claimed;
- an unknown scorer: two attackers equally near the ball when it was struck: nobody named;
- a goal over a segment boundary and a goal after half-time (the other attacking direction);
- a penalty: the attack that won it, the stoppage after it, the kick as the finish, the player at the mark by label,
  never a claim about the contact;
- a loose ball the conceding team came within a metre of without winning it or clearing it is its first point (and the
  scoring team's win of it a positive); a ball a player was dribbling is no loose ball; a team with nobody between the
  ball and its goal when the ball was won was caught too far forward, with the player who chased back named;
- no text names a pass, an assist or a shirt number;
- the words are a coach's (voice.py): voice.audit finds no raw label, no measurement and no robotic phrase in any
  phase, item, note, pointer or player line of any scene; players are named as voice.Ref names them ("Team B's Player
  7"), two players never read alike in one paragraph; 'estimated' items are worded tentatively; every phase and item
  keeps the numbers its words stand for in 'detail'.

Run:  python -m unittest test_goal_breakdown        (from this directory)
"""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import moments_synth as ms  # noqa: E402
from soccer.moments import goal_story as gs  # noqa: E402
from soccer.moments import goals as gl  # noqa: E402
from soccer.moments import language as lg  # noqa: E402
from soccer.moments import voice as vc  # noqa: E402
from test_moments_goals import analyse, change, counter_attack, match_state, penalty_scene, rec2  # noqa: E402

KEYS = ['buildup', 'development', 'decisive', 'finish']
FORBIDDEN = (' pass', 'passed', 'assist', 'shirt', 'number ')
PRONOUNS = (' he ', ' him', ' his ', 'He ')


def breakdown(g, data, band='intermediate'):
    names = lg.Names(data, g.team, {'A': 'white', 'B': 'red'}, {})
    return g.record(names, lg.clock, band)['breakdown']


def texts(b):
    out = [ph['text'] for ph in b['phases']]
    out += [x['text'] for x in b['positives']+b['improvements']]
    return out


def prose(b):
    """Every sentence of a breakdown a coach reads: the phases, what went well and could improve, the notes, the
    pointers and the players' lines."""
    return (texts(b) + list(b.get('notes') or []) + [p['text'] for p in (b.get('pointers') or {}).values()]
            + [p['what'] for p in b.get('players') or []])


def named(data, person_id, team):
    """How the report names a person of the scene in prose (voice.Ref's first mention)."""
    return lg.Names(data, team, {'A': 'white', 'B': 'red'}, {}).ref(data.index_of[person_id]).first()


class ShortCounterTests(unittest.TestCase):
    def test_four_phases_in_order_inside_the_attack(self):
        s, record, pid = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        keys = [ph['key'] for ph in b['phases']]
        self.assertEqual(keys, [k for k in KEYS if k in keys])
        self.assertEqual(keys[0], 'buildup')
        self.assertEqual(keys[-2:], ['decisive', 'finish'])
        self.assertAlmostEqual(b['phases'][0]['t0'], g.start, places=2)
        for a, c in zip(b['phases'][:-2], b['phases'][1:-1]):
            self.assertAlmostEqual(a['t1'], c['t0'], places=2)                 # contiguous up to the strike
        for ph in b['phases']:
            self.assertLessEqual(ph['t0'], ph['tKey'] + 1e-6)
            self.assertLessEqual(ph['tKey'], ph['t1'] + 1e-6)
            self.assertLessEqual(ph['t1'], g.t_in + 1e-6)                    # nothing after the goal (celebrations)
            self.assertIn(ph['evidence']['tier'], ('world', 'pinned', 'image'))
            self.assertTrue(ph['evidence']['diagram']['elements'])
        self.assertAlmostEqual(b['phases'][-1]['t1'], round(g.t_in, 2), places=2)
        self.assertEqual(b['sequence']['startKind'], 'turnover')
        self.assertTrue(b['sequence']['startCertain'])
        self.assertLessEqual(b['watch']['t1'], g.t_in + 2.01)

    def test_the_transition_leads_the_positives_and_the_texts_name_no_pass(self):
        s, record, pid = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        types = [x['type'] for x in b['positives']]
        self.assertEqual(types[0], 'quick_transition')
        self.assertLessEqual(len(b['positives']), gs.TOP)
        self.assertLessEqual(len(b['improvements']), gs.TOP_IMPROVEMENTS)
        self.assertTrue(all(x['category'] for x in b['positives']+b['improvements']))
        for t in texts(b):
            for word in FORBIDDEN:
                self.assertNotIn(word, t.lower(), t)
        self.assertIn('scoring', b['pointers'])

    def test_a_defensive_mistake_is_the_conceding_teams_first_point(self):
        s, record, pid = counter_attack(pushed_up=True)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertEqual(b['improvements'][0]['type'], 'rest_defence', b['improvements'])
        self.assertEqual(b['improvements'][0]['text'], "Team B had few players back when they lost the ball: only two outfield "
                                                       "players were behind it, with the ball still in Team A's half.")
        self.assertEqual(b['improvements'][0]['detail'], '2 of 10 outfield players in view goal-side when the ball was lost, '
                                                         '54 m from goal.')       # the numbers stay in the detail
        self.assertEqual(b['improvements'][0]['category'], 'team_balance')
        self.assertFalse(b['defendedWell'])

    def test_the_phases_read_as_a_coach_tells_the_play(self):
        s, record, pid = counter_attack()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        ph = {p['key']: p for p in b['phases']}
        # the build-up: where and when the ball was won and by whom, in words (the possession estimate said once)
        self.assertEqual(ph['buildup']['text'], f"Team A won the ball in central midfield around 00:40; by PitchIQ's estimate of "
                                                f"who had the ball, {named(data, pid['b8'], 'A')} had it last and "
                                                f"{named(data, pid['a7'], 'A')} came away with it.")
        self.assertEqual(ph['buildup']['detail'], 'Won the ball in the middle third (centre), about 54 m from goal at 00:40 '
                                                  '(possession estimate).')
        # the development: the ball's way forward, the run off the ball, the defenders behind the ball, as what they mean
        self.assertIn('moved the ball forward quickly through the middle', ph['development']['text'])
        self.assertIn('made a long run forward off the ball at pace', ph['development']['text'])
        self.assertIn('Team B had four players behind the ball at 00:41.', ph['development']['text'])
        self.assertIn('4 Team B outfield players goal-side at 00:41 (10 in view)', ph['development']['detail'])
        # the decisive moment: the cover beaten and the players it beat, by name
        self.assertIn("Team B's cover was beaten at 00:43", ph['decisive']['text'])
        self.assertIn('were left on the wrong side of the ball', ph['decisive']['text'])
        self.assertTrue(ph['decisive']['text'].count("Team B's Player") >= 2)
        # the finish: where the ball was struck from, the player nearest it, the keeper as a fact
        self.assertTrue(ph['finish']['text'].startswith('The ball was struck towards goal from close range at 00:46;'), ph['finish'])
        self.assertIn('the keeper about 4 m off the line (a fact, not judged)', ph['finish']['detail'])

    def test_the_words_carry_no_label_measure_or_robotic_phrase_and_the_details_keep_the_numbers(self):
        scenes = [counter_attack(), counter_attack(pushed_up=True), organised_scene()+(None,), loose_ball_scene(),
                  loose_ball_scene(all_forward=True)]
        for s, record, _ in scenes:
            (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
            b = breakdown(g, data)
            words = prose(b)
            found = vc.audit(words)
            self.assertEqual((found['labels'], found['measures'], found['robotic']), ([], [], []), words)
            for t in words:
                self.assertFalse(any(p in f' {t}' for p in PRONOUNS), t)              # they / them, never he / him
                self.assertNotIn('possession estimate)', t)                            # said in words, not as a tag
                self.assertLessEqual(t.count("PitchIQ's estimate"), 1, t)
            for x in b['phases']+b['positives']+b['improvements']:
                self.assertIsInstance(x.get('detail'), str, x)
            self.assertTrue(any(vc.MEASURE.search(x['detail']) for x in b['phases']+b['positives']+b['improvements']))

    def test_estimated_items_are_worded_tentatively(self):
        s, record = organised_scene()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        carry = [x for x in b['positives'] if x['type'] == 'carry']
        self.assertTrue(carry, b['positives'])
        self.assertEqual(carry[0]['sure'], 'estimated')
        self.assertTrue(carry[0]['text'].startswith("By PitchIQ's estimate of who had the ball, "), carry[0]['text'])
        self.assertIn('carried it a long way forward', carry[0]['text'])
        self.assertIn('28 m', carry[0]['detail'])
        # the story's own sentence for a tracking estimate: what it appears to be, never a verdict
        x = {'type': 'strike_not_closed', 't': 46.2, 'sure': 'estimated', 'params': {'metres': 6.0}, 'side': 'conceded'}
        text, detail = gs.Story(g)._item_words(x, lg.Names(data, 'A', {}, {}), lg.clock)
        self.assertTrue(text.startswith('The strike does not appear to have been closed down'), text)
        self.assertEqual(detail, 'No Team B outfield player within 6 m of the ball when it was struck.')
        text, _ = gs.Story(g)._item_words(dict(x, sure='measured'), lg.Names(data, 'A', {}, {}), lg.clock)
        self.assertTrue(text.startswith('Nobody closed the strike down'), text)

    def test_two_players_with_one_role_never_read_alike(self):
        class Data:
            people = [{'id': 'B-P1', 'display': 'B-01?', 'team': 'B'}, {'id': 'B-P2', 'display': 'B-02?', 'team': 'B'},
                      {'id': 'B-P3', 'display': 'B-03?', 'team': 'B'}]
        roles = {0: {'role': 'CM', 'confidence': 'high'}, 1: {'role': 'CM', 'confidence': 'high'},
                 2: {'role': 'ST', 'confidence': 'high'}}
        players = vc.Players(Data(), roles)
        m = gl.Speaker(vc.Mentions(players))
        self.assertEqual((m(players.ref(0)), m(players.ref(1)), m(players.ref(0)), m(players.ref(1))),
                         ("Team B's central midfielder", 'another Team B central midfielder', 'the central midfielder',
                          'the other central midfielder'))
        m = gl.Speaker(vc.Mentions(players))
        self.assertEqual(gl.people(m, [players.ref(i) for i in (0, 1, 2)], 'Team B'),
                         "two Team B central midfielders and Team B's striker")
        self.assertEqual(m(players.ref(1)), 'one of the central midfielders')


def organised_scene():
    """A attacks right; B keeps eight outfield players between the ball and its goal and closes the ball down: A's left
    central midfielder carries the ball from A's 60 m to 88 m (B's 17 m) and strikes it in with a B centre-back 1.5 m away."""
    s = ms.Scene(60, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    for role in ('LB', 'LCB', 'RCB', 'RB'):
        s.place(b[role], 10, 9, ms.F442[role][1]/2)
    for role in ('LM', 'LCM', 'RCM', 'RM'):
        s.place(b[role], 10, 22, ms.F442[role][1]/2)
    s.place(a['LCM'], 10, 60, 0)
    s.possession('A', 30, 46, carrier=a['LCM'])
    s.move(a['LCM'], 40, 45, 88, 0)
    s.move(b['LCB'], 40, 45, 15.5, 1.5)
    s.place(b['LCM'], 30, 105-62, -2.0)                       # a B midfielder tracks the carrier 2 m away (B's coordinates)
    s.move(b['LCM'], 40, 45, 105-86, -2.0)
    s.ball_with(a['LCM'], 30, 45.4)
    # the strike: about 29 m/s from the carrier's feet into the goal (a step of the track over MAX_STEP_MS is no strike)
    s.ball[s.k(45.4)], s.ball[s.k(45.6)] = [94.5, 34.0], [100.4, 34.0]
    s.ball[s.k(45.8):s.k(48)] = [105.5, 34.0]
    who = s.people[a['LCM']]['id']
    return s, rec2([(10, 30, 'B', None), (30, 46, 'A', who)], [change('B', 'A', 29.8, 30.0, won_by=who)])


class DefendingTests(unittest.TestCase):
    def test_an_organised_defence_is_not_forced_into_a_criticism(self):
        s, record = organised_scene()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertTrue(b['defendedWell'], b['improvements'])
        self.assertEqual([x['type'] for x in b['improvements']], ['organised_beaten'])
        self.assertTrue(b['improvements'][0]['text'].startswith("Team B's defence was in place and still got beaten: they had "),
                        b['improvements'][0]['text'])
        self.assertIn("The tracking shows no clear defensive mistake, so the credit goes to Team A's attack.",
                      b['improvements'][0]['text'])
        self.assertIn('outfield players goal-side at the decisive moment', b['improvements'][0]['detail'])


class BuildUpTests(unittest.TestCase):
    def test_a_long_possession_starts_where_it_began_and_extends(self):
        s = ms.Scene(130, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        who = s.people[a['LCM']]['id']
        s.possession('A', 15, 136, carrier=a['LCM'])
        s.move(a['LCM'], 120, 129, 95, 0)
        s.ball_with(a['LCM'], 15, 129.4)
        s.ball[s.k(129.4):s.k(131)] = [105.5, 34.0]
        # A's possession is named from 15 s with short unnamed gaps (passes in flight), never B's
        record = rec2([(15, 50, 'A', who), (50, 52, None, None), (52, 100, 'A', who), (100, 101.5, None, None), (101.5, 131, 'A', who)])
        (g,), data = analyse(s, match_state([(131.0, 'A')], [{'t0': ms.T0, 't1': ms.T0+130, 'state': 'IN_PLAY'}]), record)
        self.assertEqual(g.start_kind, 'possession')
        self.assertTrue(g.extended)                                 # more than 60 s back
        self.assertAlmostEqual(g.start, max(15.0, g.t_end-gl.EXTEND_S), places=2)
        b = breakdown(g, data)
        self.assertFalse(b['sequence']['startCertain'])
        self.assertIn('start_estimated', b['confidence']['reasons'])
        self.assertIn("by PitchIQ's estimate of who had the ball; how they won it is not clear from the tracking",
                      b['phases'][0]['text'])
        self.assertIn('They had it for longer than this review shows.', b['phases'][0]['text'])
        # a possession of 30 s: no extension, the start where it was first named
        record = rec2([(10, 99, 'B', None), (100, 131, 'A', who)])
        (g,), data = analyse(s, match_state([(131.0, 'A')], [{'t0': ms.T0, 't1': ms.T0+130, 'state': 'IN_PLAY'}]), record)
        self.assertEqual((g.start_kind, g.extended), ('turnover', False))

    def test_a_set_piece_build_up_begins_with_the_corner(self):
        s = ms.Scene(60, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        s.place(a['LS'], 49, 99, 4)
        s.ball[s.k(50):s.k(52)] = [104.0, 1.0]
        s.ball[s.k(52):s.k(54)] = [99.5, 30.0]
        s.ball[s.k(54):s.k(56)] = [105.5, 34.0]
        timeline = [{'t0': 10.0, 't1': 40.0, 'state': 'IN_PLAY'}, {'t0': 40.0, 't1': 50.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 50.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        corner = {'type': 'CORNER_KICK', 't': 50.0, 'team': 'A', 'status': 'detected'}
        (g,), data = analyse(s, match_state([(55.0, 'A')], timeline, [corner]))
        b = breakdown(g, data)
        self.assertEqual(g.kind, 'set_piece')
        self.assertEqual(b['phases'][0]['text'], 'The attack began with a Team A corner at 00:50.')

    def test_a_rebound_is_finished_from_the_second_strike(self):
        s, record, pid = counter_attack()
        # the first strike comes back off the keeper at 46.4 s, the second goes in
        s.ball[s.k(46.4):s.k(46.8)] = [104.5, 34.0]
        s.ball[s.k(46.8):s.k(47.4)] = [99.0, 34.0]
        s.ball[s.k(47.4):s.k(48)] = [105.5, 34.0]
        s.ball_state[s.k(46.4):s.k(48)] = 1                         # the rebound seen at the striker's feet (1 m away)
        (g,), data = analyse(s, match_state([(48.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertGreater(g.t_strike, 46.6)                         # the strike that went in, not the first one
        finish = b['phases'][-1]
        # the finish holds the second strike; its key frame is the ball at the striker's feet, the sample before
        self.assertTrue(g.t_strike-.45 <= finish['t0'] <= g.t_strike, finish)
        self.assertTrue(g.t_strike-.45 <= finish['evidence']['time'] < g.t_strike, finish['evidence']['time'])

    def test_too_little_ball_splits_the_phases_by_time_and_claims_no_progression(self):
        s, record, pid = counter_attack()
        s.ball[s.k(39):s.k(46.2)] = float('nan')
        s.ball_state[s.k(39):s.k(46.2)] = 0
        for span in s.spans:
            span['carrier'] = None                                   # nobody named on the ball either
        record = rec2([(10, 40, 'B', pid['b8']), (40, 47, 'A', None)], [change('B', 'A', 39.8, 40.0, lost_by=pid['b8'])])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertEqual(b['timing'], 'time')
        self.assertTrue(any('split by time' in n for n in b['notes']))
        self.assertNotIn('direct_progression', [x['type'] for x in b['positives']])
        self.assertIn('phases_by_time', b['confidence']['reasons'])

    def test_an_unknown_scorer_is_not_named(self):
        s, record, pid = counter_attack()
        a = {p['id']: i for i, p in enumerate(s.people)}
        # A's two strikers both 1 m from the ball when it is struck: nobody is named
        s.move(a['A-10'], 40, 46, 99.5, 1.0)
        s.move(a['A-11'], 40, 46, 99.5, -1.0)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertFalse(any(p['role'] == 'struck' for p in b['players']))
        self.assertNotIn(' by ', b['phases'][-1]['text'].split(' at ')[0])


class BoundaryTests(unittest.TestCase):
    def test_a_goal_over_a_segment_boundary(self):
        s, record, pid = counter_attack()
        data = s.build()
        data.segment[data.sample_at(43.0):] = 1                      # the attack crosses into the next segment's frames
        from soccer.moments import engine as en
        (g,) = gl.analyse(data, en.Engine(data), [], match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertEqual(b['phases'][0]['key'], 'buildup')
        self.assertEqual(b['phases'][-1]['key'], 'finish')
        self.assertEqual(b['timing'], 'play')

    def test_a_goal_after_half_time_attacking_the_other_way(self):
        s = ms.Scene(60, 'B')                                         # B attacks right: A attacks left (a second half)
        a, b = s.add_team('A'), s.add_team('B')
        s.place(a['LCM'], 39, 50, 0)
        s.place(b['RCM'], 39, 55, 0)
        s.possession('B', 10, 40, carrier=b['RCM'])
        s.ball_with(b['RCM'], 10, 40)
        s.possession('A', 40, 47, carrier=a['LCM'])
        s.move(a['LCM'], 40, 46, 100, 0)
        s.ball_with(a['LCM'], 40, 46.4)
        s.ball[s.k(46.4):s.k(48)] = [-.5, 34.0]                       # into the LEFT goal
        a7, b8 = s.people[a['LCM']]['id'], s.people[b['RCM']]['id']
        record = rec2([(10, 40, 'B', b8), (40, 47, 'A', a7)], [change('B', 'A', 39.8, 40.0, lost_by=b8, won_by=a7)])
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b_ = breakdown(g, data)
        self.assertIsNotNone(g.t_strike)
        self.assertEqual(b_['positives'][0]['type'], 'quick_transition')
        self.assertIn('won the ball in central midfield', b_['phases'][0]['text'])
        self.assertIn('the middle third', b_['phases'][0]['detail'])


def loose_ball_scene(dribbled=False, all_forward=False):
    """A attacks right. B's right central midfielder loses the ball at 38 s (B's possession observed until then); the ball
    runs loose 12 m and B's left central midfielder passes within a metre of it at 39 s without winning it; A's left
    central midfielder collects it at 40 s (A's 50 m) and scores at 47 s. dribbled: B's left central midfielder has the
    ball at his feet the whole time instead (no loose ball). all_forward: every B outfield player ahead of the ball when A
    wins it, and B's left centre-back sprints back."""
    s = ms.Scene(60, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    s.place(a['LCM'], 37, 50, 0)
    s.place(b['RCM'], 37, 105-38, 0)                     # B's coordinates: A's 38 m
    s.place(b['LCM'], 37, 105-44, .8)
    s.possession('B', 10, 38, carrier=b['RCM'])
    s.ball_with(b['RCM'], 10, 38)
    if dribbled:
        s.ball_with(b['LCM'], 38, 40, offset=(-.5, 0.0))
    else:
        k0, k1 = s.k(38), s.k(40)
        for j, k in enumerate(range(k0, k1)):                 # the ball rolls from A's 38 m to A's 50 m
            s.ball[k] = [38+12*j/max(1, k1-k0-1), 34.0]
        s.ball_state[k0:k1] = 1
    if all_forward:
        for role in ('LB', 'LCB', 'RCB', 'RB', 'LM', 'LCM', 'RM', 'LS', 'RS'):
            s.place(b[role], 37, 105-30+ms.F442[role][0]/10, ms.F442[role][1])   # all nearer A's goal than the ball
        s.move(b['LCB'], 40, 46, 20, 6)                      # sprints back towards B's goal
    s.possession('A', 40, 47, carrier=a['LCM'])
    s.move(a['LCM'], 40, 46, 100, 0)
    s.ball_with(a['LCM'], 40, 46.4)
    s.ball[s.k(46.4):s.k(48)] = [105.5, 34.0]
    ids = {k: s.people[v]['id'] for k, v in (('a7', a['LCM']), ('b8', b['RCM']), ('b7', b['LCM']), ('b4', b['LCB']))}
    record = rec2([(10, 38, 'B', ids['b8']), (38, 40, None, None), (40, 47, 'A', ids['a7'])],
                  [change('B', 'A', 38.0, 40.0, lost_by=ids['b8'], won_by=ids['a7'])])
    return s, record, ids


class LooseBallTests(unittest.TestCase):
    def test_a_loose_ball_not_won_is_the_conceding_teams_first_point(self):
        s, record, ids = loose_ball_scene()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        loose = [x for x in b['improvements'] if x['type'] == 'loose_ball_lost']
        self.assertTrue(loose, b['improvements'])
        self.assertEqual(b['improvements'][0]['type'], 'loose_ball_lost')
        self.assertIn(ids['b7'], loose[0]['players'])
        self.assertEqual(loose[0]['text'], f"{named(data, ids['b7'], 'A')} was right next to a loose ball at 00:38 but did not "
                                           f"keep it or clear it, and Team A came away with it by 00:40.")
        self.assertEqual(loose[0]['detail'], '1 m from the loose ball at 00:38; Team A had it by 00:40 (possession estimate).')
        won = [x for x in b['positives'] if x['type'] == 'won_loose_ball']
        self.assertTrue(won, b['positives'])
        self.assertIn('won the loose ball around 00:40, even though', won[0]['text'])
        self.assertIn(f"Just before, {named(data, ids['b7'], 'A')} had been right next to the loose ball without keeping it.",
                      b['phases'][0]['text'])

    def test_a_dribbled_ball_is_not_a_loose_ball(self):
        s, record, ids = loose_ball_scene(dribbled=True)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        self.assertNotIn('loose_ball_lost', [x['type'] for x in b['improvements']])

    def test_a_team_with_nobody_behind_the_ball_was_caught_too_far_forward(self):
        s, record, ids = loose_ball_scene(all_forward=True)
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        b = breakdown(g, data)
        caught = [x for x in b['improvements'] if x['type'] == 'caught_high']
        self.assertTrue(caught, b['improvements'])
        self.assertTrue(caught[0]['text'].startswith('Team B got caught too far forward: when Team A won the ball'), caught[0]['text'])
        self.assertIn('no Team B outfield player was between the ball and their own goal (as far as the camera showed)',
                      caught[0]['text'])
        self.assertIn(f"{named(data, ids['b4'], 'A')} chased back at full speed but could not get close enough to challenge.",
                      caught[0]['text'])                                    # the one who chased back, by name
        self.assertIn('a chaser ran back at up to', caught[0]['detail'])
        self.assertIn(ids['b4'], caught[0]['players'])                     # the one who chased back
        self.assertEqual(caught[0]['category'], 'team_balance')
        # the standard scene keeps B's defence goal-side: not caught
        s, record, ids = loose_ball_scene()
        (g,), data = analyse(s, match_state([(47.0, 'A')]), record)
        self.assertNotIn('caught_high', [x['type'] for x in breakdown(g, data)['improvements']])


class PenaltyTests(unittest.TestCase):
    def test_the_attack_that_won_it_the_stoppage_and_the_kick(self):
        s, a, b = penalty_scene()
        s.ball[s.k(20):s.k(26)] = [[80.0+4*k/30, 30.0] for k in range(s.k(26)-s.k(20))]
        taker = s.people[a['LS']]['id']
        record = rec2([(15, 25, 'A', taker)], [change('B', 'A', 14.8, 15.0, won_by=taker), change('A', 'B', 25.0, 27.0, lost_by=taker)])
        timeline = [{'t0': 10.0, 't1': 25.2, 'state': 'IN_PLAY'}, {'t0': 25.2, 't1': 45.0, 'state': 'OUT_OF_PLAY'},
                    {'t0': 45.0, 't1': 70.0, 'state': 'IN_PLAY'}]
        (g,), data = analyse(s, match_state([(45.8, 'A')], timeline), record)
        b = breakdown(g, data)
        self.assertEqual(g.kind, 'penalty')
        self.assertEqual(b['sequence']['end'], 'foul')
        self.assertAlmostEqual(b['sequence']['t1'], 25.0, places=2)
        self.assertEqual(b['gap']['t0'], 25.0)
        self.assertEqual(b['phases'][-1]['key'], 'finish')
        self.assertAlmostEqual(b['phases'][-1]['t0'], 40.0, places=2)   # the players set out at 40 s
        self.assertIn('kickWatch', b)
        self.assertIn('penalty_won', [x['type'] for x in b['positives']])
        conceded = [x for x in b['improvements'] if x['type'] == 'penalty_conceded']
        self.assertTrue(conceded and "the contact itself can't be seen on the tracking" in conceded[0]['text'], conceded)
        self.assertIn('The foul, in the box, may have come a moment earlier.', conceded[0]['text'])   # the stop placed outside it
        self.assertEqual(conceded[0]['detail'], 'The attack stopped at 00:25 about 22 m from goal (possession estimate).')
        decisive = next(p for p in b['phases'] if p['key'] == 'decisive')
        self.assertIn("The attack stopped around 00:25 and the penalty was given. The contact itself can't be seen on the "
                      "tracking, so it's worth checking on the video.", decisive['text'])
        finish = b['phases'][-1]
        self.assertEqual(finish['text'], f"The players lined up for the penalty at 00:40, with {named(data, taker, 'A')} at the "
                                         f"penalty mark, and the kick at 00:45 went in.")
        self.assertTrue(any(p['role'] == 'at the mark' and p['id'] == taker for p in b['players']))
        for t in texts(b):
            self.assertNotIn('fouled', t)
        found = vc.audit(prose(b))
        self.assertEqual((found['labels'], found['measures'], found['robotic']), ([], [], []))



class OneOnTheBallTests(unittest.TestCase):
    """Story._held: one player named on the ball through a phase 'was on it' only when the estimate had them on it for
    ON_IT_SHARE of the phase (Bosnia 98:54-98:58: 'Player 7 was on it', several players touching it on the video)."""

    def story(self):
        st = gs.Story.__new__(gs.Story)
        st.team = 'B'
        st.g = types.SimpleNamespace(rec2={'timeline': {
            't0': [10.0, 13.0, 14.0], 't1': [13.0, 14.0, 15.0], 'state': [1, 3, 1], 'designation': [1, 0, 1],
            'possessor': [0, -1, 1], 'people': [{'id': 'B-P007'}, {'id': 'B-P004'}]}})
        return st

    def test_the_share_of_the_phase_they_held_it(self):
        st = self.story()
        self.assertEqual(st._held('B-P007', 10.0, 14.0), 3.0)
        self.assertGreaterEqual(st._held('B-P007', 10.0, 14.0), gs.ON_IT_SHARE*4.0, 'on it for most of 10-14')
        self.assertLess(st._held('B-P007', 10.0, 16.0), gs.ON_IT_SHARE*6.0, 'not for most of 10-16')
        self.assertEqual(st._held('B-P004', 10.0, 16.0), 1.0)

if __name__ == '__main__':
    unittest.main()
