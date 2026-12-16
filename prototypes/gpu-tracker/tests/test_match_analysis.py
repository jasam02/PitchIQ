"""The full match analysis (soccer/moments/performance.py): the rubric engine on hand-made measurements (the scan's own
row shapes) and the scan on a synthetic scene (moments_synth.Scene).

- repeated cover behind an attacking team gives a positive team balance; repeated exposure a low one;
- high possession with cheap losses in the own half does not give an excellent ball control (and possession share is a
  fact, not a score); a counter-attacking team with little possession is not rated poorly for it;
- a development team is not judged on formation discipline: its rules are about spreading out, and a shape the advanced
  band calls stretched is not a concern there;
- too few situations: NOT ENOUGH DATA, no number (never a default 50); a few more: low confidence;
- the same measurements and settings give the same result; a level change re-rates the same scan;
- goals are examples only: they never change a score;
- the scan counts the players behind the ball of a synthetic attack, and situations group consecutive seconds;
- the words (WordsTests): the narrative reads like a coach, with no count, distance, share or raw player label at any
  level; how consistently in words, said of the kind of situation it is about; tentative for a low-confidence rating,
  plainly "too few" for none; positive and negative tones; each category its own sentences and one practical thing to
  work on; goal findings in words with players named as voice.Ref names them; the numbers kept in whyDetail,
  examples[].detail and overview.detail.

Run:  python -m unittest test_match_analysis        (from this directory)
"""
import copy
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import moments_synth as ms  # noqa: E402
from soccer.moments import context as cx  # noqa: E402
from soccer.moments import engine as en  # noqa: E402
from soccer.moments import language as lg  # noqa: E402
from soccer.moments import performance as pf  # noqa: E402
from soccer.moments import voice as vc  # noqa: E402


def scene_engine(seconds=600):
    s = ms.Scene(seconds, 'A')
    s.add_team('A')
    s.add_team('B')
    data = s.build()
    return data, en.Engine(data)


DATA, ENGINE = scene_engine()


def empty_cols(live=600.0):   # the 600 s scene: its situations cover 10% or more of it (performance.MIN_COVERAGE)
    return {'shape': [], 'defence': [], 'balance': [], 'support': [], 'press': [], 'coord': [], 'spells': [], 'transitions': [],
            'liveSeconds': live, 'possession': {'share': .5, 'namedOfLive': .6}}


def rows(n, make, gap=20.0, length=3):
    """n situations of `length` consecutive seconds, `gap` seconds apart: make(t, s) -> a row."""
    out = []
    for k in range(n):
        for j in range(length):
            t = ms.T0+5+k*gap+j
            out.append(make(round(t, 2), DATA.sample_at(t)))
    return out


def mixed(parts, length=3, gap=20.0):
    """Situations of several kinds spread through the match in turn: parts [(n, make(t, s))], each situation `length`
    consecutive seconds, `gap` seconds apart."""
    queues = [[make]*n for n, make in parts]
    seq = []
    while any(queues):
        for q in queues:
            if q:
                seq.append(q.pop())
    out = []
    for k, make in enumerate(seq):
        for j in range(length):
            t = ms.T0+5+k*gap+j
            out.append(make(round(t, 2), DATA.sample_at(t)))
    return out


def section(cols, level=7, goals=None, team='A', eps=()):
    prof = {'level': level, 'band': lg.band(level)}
    return pf.analyse(ENGINE, {'version': pf.SCAN_VERSION, 'teams': {team: cols}}, team, prof, eps, goals,
                      lg.Names(DATA, team, {'A': 'white', 'B': 'red'}, {}), lg.clock)


def cat(sec, cid):
    return next(c for c in sec['categories'] if c['id'] == cid)


class BalanceTests(unittest.TestCase):
    def test_cover_behind_the_attack_is_a_strength(self):
        c = empty_cols()
        c['balance'] = rows(25, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])           # 3 behind the ball, one central
        b = cat(section(c), 'team_balance')
        self.assertEqual((b['score'], b['status'], b['label']), (100, 'low_confidence', 'Excellent'))
        c['balance'] = rows(40, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        b = cat(section(c), 'team_balance')
        self.assertEqual(b['status'], 'scored')
        self.assertEqual(b['confidence']['positive'], 40)
        self.assertTrue(b['examples'] and all(x['kind'] == 'positive' for x in b['examples']))

    def test_a_category_judged_over_too_little_of_the_match_is_not_rated(self):
        # audit COA-26: BAR-RMA's 'Strongest: team balance (100)' rested on 4% of the live play
        c = empty_cols(live=3000.0)
        c['balance'] = rows(40, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])           # 120 s of 3000: 4%
        b = cat(section(c), 'team_balance')
        self.assertEqual((b['score'], b['status']), (None, 'not_enough_data'))
        self.assertIn('of the live play', b['whyDetail'])
        c['balance'] = rows(40, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        self.assertEqual(cat(section(empty_cols(live=600.0) | {'balance': c['balance']}), 'team_balance')['status'], 'scored')

    def test_repeated_exposure_rates_low(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 0, 0, 3, 75.0, 10]) + rows(6, lambda t, s: [t, s, 3, 1, 1, 70.0, 10], gap=30.0)
        c['balance'].sort(key=lambda r: r[0])
        b = cat(section(c), 'team_balance')
        self.assertLess(b['score'], 40)
        self.assertEqual(b['label'], 'Needs work')
        self.assertTrue(any(x['kind'] == 'concern' for x in b['examples']))
        self.assertTrue(b['pointers'])


class BallControlTests(unittest.TestCase):
    def test_high_possession_with_cheap_losses_is_not_excellent(self):
        c = empty_cols()
        c['possession'] = {'share': .68, 'namedOfLive': .7}
        c['spells'] = [[10.0+20*k, 12.0+20*k, 2.0, 30.0, 2.0, 'lost', 32.0] for k in range(30)]
        c['spells'] += [[700.0+20*k, 720.0+20*k, 20.0, 40.0, 5.0, 'stop', 45.0] for k in range(10)]
        b = cat(section(c), 'ball_control')
        self.assertLess(b['score'], 60)
        share = [m for m in b['metrics'] if m['label'].startswith('Possession share')]
        self.assertEqual(share[0]['value'], 68)                              # a fact, shown as such ...
        self.assertIn('not a score', share[0]['label'])                     # ... and said not to be a score

    def test_a_counter_attacking_team_is_not_rated_poorly_for_little_possession(self):
        c = empty_cols()
        c['possession'] = {'share': .3, 'namedOfLive': .6}
        # short spells that go forward fast and are lost in the opponents' half (direct play)
        c['spells'] = [[10.0+30*k, 14.0+30*k, 4.0, 40.0, 25.0, 'lost', 80.0] for k in range(35)]
        b = cat(section(c), 'ball_control')
        self.assertGreaterEqual(b['score'], 75)
        self.assertEqual(b['confidence']['concern'], 0)


class LevelTests(unittest.TestCase):
    def test_a_development_team_is_not_judged_on_formation_discipline(self):
        c = empty_cols()
        c['shape'] = rows(40, lambda t, s: [t, s, cx.OPP, 50.0, 40.0, 15.0, 10])    # 50 m long without the ball
        adv, dev = cat(section(c, 7), 'team_shape'), cat(section(c, 1), 'team_shape')
        self.assertEqual(adv['confidence']['concern'], 40)                   # stretched for the advanced band
        self.assertEqual(dev['confidence']['concern'], 0)                    # not a concern for beginners
        for level in (1, 2, 3):
            for c_ in section(c, level)['categories']:
                self.assertNotIn('formation', c_['rubric']['rule'].lower())
                self.assertNotIn('formation', c_['measures'].lower())

    def test_spreading_out_is_what_counts_for_beginners(self):
        c = empty_cols()
        c['coord'] = rows(35, lambda t, s: [t, s, 'crowd', 2, 9.0, 9])
        dev = cat(section(c, 2), 'positional_coordination')
        self.assertEqual((dev['score'], dev['status']), (100, 'scored'))
        c['coord'] = rows(35, lambda t, s: [t, s, 'crowd', 6, 3.0, 9])           # everyone chasing the ball
        dev = cat(section(c, 2), 'positional_coordination')
        self.assertEqual(dev['score'], 0)

    def test_a_level_change_re_rates_the_same_measurements(self):
        c = empty_cols()
        c['support'] = rows(40, lambda t, s: [t, s, 2, 0, 0, 60.0, 10])          # two open options, none forward
        self.assertEqual(cat(section(c, 4), 'attacking_support')['score'], 100)
        self.assertEqual(cat(section(c, 7), 'attacking_support')['confidence']['positive'], 0)   # the advanced band wants 3 + a forward one


class EvidenceTests(unittest.TestCase):
    def test_too_few_situations_give_no_number(self):
        c = empty_cols()
        c['press'] = rows(5, lambda t, s: [t, s, 'press_and_cover', 40.0, 10])
        p = cat(section(c), 'pressing_cover')
        self.assertIsNone(p['score'])
        self.assertEqual((p['status'], p['label']), ('not_enough_data', 'Not enough data'))
        self.assertEqual(p['confidence']['level'], 'none')
        self.assertFalse(p['pointers'])
        empty = cat(section(empty_cols()), 'transitions')
        self.assertIsNone(empty['score'])
        self.assertNotIn('50', empty['summary'])

    def test_the_same_measurements_give_the_same_result(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        c['press'] = rows(30, lambda t, s: [t, s, 'press_no_cover' if t % 2 else 'press_and_cover', 30.0, 10])
        a, b = section(c), section(copy.deepcopy(json.loads(json.dumps(c))))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_goals_never_change_a_score(self):
        c = empty_cols()
        c['balance'] = rows(30, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])
        goals = {'scored': [], 'conceded': [{'id': 'goal-100.0', 't': 100.0, 'breakdown': {
            'improvements': [{'type': 'rest_defence', 'category': 'team_balance', 'text': 'Few players behind the ball.', 't': 95.0}]}}]}
        without, with_goal = cat(section(c), 'team_balance'), cat(section(c, goals=goals), 'team_balance')
        self.assertEqual(without['score'], with_goal['score'])
        self.assertEqual(with_goal['goals'], [{'goal': 'goal-100.0', 't': 100.0, 'group': 'conceded',
                                               'text': 'Few players behind the ball.', 'at': 95.0}])
        # the concern says it in words, by the finding's type; the breakdown's own text stays in 'goals'
        self.assertIn("When Team A lost the ball before Team B's goal at 01:40, too few of their players were behind it.",
                      with_goal['concerns'])

    def test_situations_join_consecutive_seconds_and_cap_their_length(self):
        samples = [(float(t), None, 1, 1.0, None) for t in range(0, 25)] + [(40.0, None, -1, 1.0, None)]
        sits = pf.situations(samples)
        self.assertEqual([round(b-a) for a, b, *_ in sits], [9, 9, 4, 0])     # 10 s at most, a gap ends one
        self.assertEqual(pf.label_of(39), 'Needs work')
        self.assertEqual(pf.label_of(75), 'Strong')
        self.assertEqual(pf.wilson(0, 0), None)

    def test_the_overview_never_pads(self):
        sec = section(empty_cols(live=3000.0))
        self.assertEqual(sec['overview']['strengths'], [])
        self.assertEqual(sec['overview']['priorities'], [])
        self.assertEqual(sec['overview']['text'], 'Over about 50 minutes of live play there were too few clear moments to '
                                                  "rate any part of Team A (white)'s game.")
        self.assertIn('0 of 8 categories', sec['overview']['detail'])      # the numbers, for whoever wants them


def rich():
    """Measurements with something to praise and something to fix in most categories (the scan's own row shapes)."""
    c = empty_cols()
    c['shape'] = mixed([(18, lambda t, s: [t, s, cx.OPP, 30.0, 40.0, 10.0, 10]),       # compact without the ball
                        (5, lambda t, s: [t, s, cx.OWN, 40.0, 20.0, None, 10])])      # narrow with it
    c['defence'] = mixed([(16, lambda t, s: [t, s, 7, 3, 30.0, 10]), (6, lambda t, s: [t, s, 1, 0, 30.0, 10])])
    c['balance'] = mixed([(10, lambda t, s: [t, s, 3, 1, 2, 70.0, 10]), (24, lambda t, s: [t, s, 0, 0, 3, 75.0, 10])])
    c['support'] = mixed([(32, lambda t, s: [t, s, 3, 1, 0, 60.0, 10])])                # enough for a firm rating
    c['press'] = mixed([(10, lambda t, s: [t, s, 'press_and_cover', 40.0, 10]), (10, lambda t, s: [t, s, 'press_no_cover', 40.0, 10])])
    c['coord'] = mixed([(18, lambda t, s: [t, s, 'line', 5.0, 10.0, 10]), (1, lambda t, s: [t, s, 'line', 16.0, 10.0, 10]),
                        (12, lambda t, s: [t, s, 'crowd', 6, 3.0, 10])])
    c['spells'] = ([[10.0+20*k, 22.0+20*k, 12.0, 30.0, 20.0, 'stop', 50.0] for k in range(20)]
                   + [[420.0+20*k, 422.0+20*k, 2.0, 30.0, 2.0, 'lost', 32.0] for k in range(6)])
    c['transitions'] = ([['loss', 30.0+30*k, {'g0': 3, 'g5': 6, 'advance': 5.0, 'press': k % 2 == 0, 'n': 10, 'depth': 40.0}]
                         for k in range(12)]
                        + [['gain', 400.0+30*k, {'progress': 0.0, 'kept': False, 'movers': 0, 'n': 10, 'depth': 30.0}]
                           for k in range(4)])
    return c


def narrative(sec):
    """Every narrative text of a section (not the details, the rubric or the goals' own texts)."""
    ov = sec['overview']
    out = [ov['text']] + [x[k] for side in ('strengths', 'priorities') for x in ov[side] for k in ('text', 'pointer') if x.get(k)]
    for c in sec['categories']:
        out += [c['summary'], c['why']] + c['positives'] + c['concerns'] + c['pointers'] + [e['text'] for e in c['examples']]
    return out


class WordsTests(unittest.TestCase):
    """The narrative reads like a coach reviewing the video (soccer/moments/voice.py), the numbers stay in the details."""

    def test_no_count_distance_share_or_label_at_any_level(self):
        for level in (2, 5, 7):
            sec = section(rich(), level)
            texts = narrative(sec)
            found = vc.audit(texts)
            self.assertEqual((found['labels'], found['measures'], found['robotic']), ([], [], []), level)
            for text in texts:      # only clock times, 'about N minutes' and a confirmed player's number
                self.assertNotRegex(re.sub(r'\b\d{1,2}:\d{2}\b|about \d+ minutes?|Player \d+', '', text), r'\d', text)

    def test_the_numbers_are_kept_in_the_details(self):
        sec = section(rich(), 5)
        shape = cat(sec, 'team_shape')
        self.assertIn('positive and', shape['whyDetail'])
        self.assertIn('Rule: Without the ball', shape['whyDetail'])
        self.assertIn('of 8 categories', sec['overview']['detail'])
        for c in sec['categories']:
            self.assertIsInstance(c['whyDetail'], str)
            self.assertTrue(all(isinstance(e['detail'], str) and e['detail'] for e in c['examples']))
        ex = shape['examples'][0]
        self.assertEqual(ex['text'], 'Compact without the ball, the back line close behind the midfield.')
        self.assertEqual(ex['detail'], 'Compact without the ball: 30 m from back to front, back line to midfield 10 m.')
        self.assertEqual(ex['evidence']['diagram']['title'], ex['text'])      # the caption is the words too

    def test_how_consistently_is_said_in_words_about_the_kind_of_situation(self):
        p = cat(section(rich(), 5), 'positional_coordination')
        self.assertEqual(p['summary'], 'Team A moved together as a unit more often than not, but crowded around the ball '
                                       'some of the time.')
        # the back line was level in almost every line situation; the misses were crowding, a different kind
        self.assertTrue(p['why'].startswith('Team A almost always kept the back line level. Some of the time, though, '
                                            'they crowded around the ball, as at '), p['why'])
        self.assertIn('about half the time', cat(section(rich(), 5), 'pressing_cover')['summary'])

    def test_positive_and_negative_tones_differ(self):
        sec = section(rich(), 5)
        good, bad = cat(sec, 'attacking_support'), cat(sec, 'team_balance')
        self.assertEqual(good['summary'], 'Team A almost always supported the player on the ball.')
        self.assertIn('No clear moment stood out where the player on the ball was left without a pass.', good['why'])
        self.assertLess(bad['score'], 40)
        self.assertEqual(bad['summary'], 'Team A left too few players behind the ball more often than not.')
        first, second = vc.sentences(bad['why'])[:2]
        self.assertTrue(first.startswith('More often than not, Team A left too few players behind the ball'), first)
        self.assertTrue(second.startswith('Some of the time, though, they kept cover behind the attack'), second)

    def test_each_category_has_its_own_words_and_one_practical_thing(self):
        for level in (2, 5, 7):
            sec = section(rich(), level)
            band = lg.band(level)
            rated = [c for c in sec['categories'] if c['score'] is not None]
            whys = [s for c in sec['categories'] for s in vc.sentences(c['why'])]
            self.assertEqual(len(whys), len(set(whys)), level)
            self.assertEqual(len({c['summary'] for c in sec['categories']}), len(sec['categories']), level)
            for c in rated:
                w = pf.WORDS[c['id']]
                practical = [pf._fmt(r['fix'][band], 'Team A', 'Team B') for r in w['reasons'].values() if 'fix' in r]
                practical.append(pf._fmt(w['keep'][band], 'Team A', 'Team B'))
                self.assertTrue(any(c['why'].endswith(x) for x in practical), (level, c['id'], c['why']))

    def test_thin_evidence_is_said_plainly_and_tentatively(self):
        c = empty_cols()
        c['balance'] = rows(25, lambda t, s: [t, s, 3, 1, 2, 70.0, 10])          # low confidence (BalanceTests)
        c['press'] = rows(5, lambda t, s: [t, s, 'press_and_cover', 40.0, 10])    # not enough data
        sec = section(c, 5)
        low, none = cat(sec, 'team_balance'), cat(sec, 'pressing_cover')
        self.assertEqual(low['status'], 'low_confidence')
        self.assertTrue(low['summary'].startswith('From the little we could see, Team A'), low['summary'])
        self.assertTrue(low['why'].startswith('From the little we could see, Team A'), low['why'])
        self.assertEqual(none['summary'], 'There were too few clear moments of Team A pressing the ball to judge the cover '
                                          'behind the presser.')
        self.assertIn("That is too little to rate Team A's pressing and cover, so no rating is given.", none['why'])
        self.assertTrue(all(x.startswith('In the few clear moments, ') for x in none['positives']))

    def test_goal_findings_are_told_in_words_with_players_named_as_the_report_names_them(self):
        c = empty_cols()
        c['support'] = rows(20, lambda t, s: [t, s, 3, 1, 0, 60.0, 10])
        goals = {'scored': [{'id': 'goal-200.0', 't': 200.0, 'breakdown': {'positives': [
                    {'type': 'run_beyond', 'category': 'attacking_support', 't': 196.0, 'sure': 'measured', 'players': ['A-02'],
                     'text': "A-02's run: about 18 m towards goal at 7 m/s, ending beyond the last outfield defender."},
                    {'type': 'episode', 'category': 'pressing_cover', 't': 190.0, 'sure': 'clear', 'players': ['A-03'],
                     'moment': 'mo-1', 'text': 'A-03: pressed the ball with cover behind (key moment at 03:10).'}]}}],
                 'conceded': [{'id': 'goal-400.0', 't': 400.0, 'breakdown': {'improvements': [
                     {'type': 'untracked_run', 'category': 'defensive_organisation', 't': 396.0, 'sure': 'measured',
                      'players': ['B-05'], 'text': "B-05's run was not followed: when it ended no Team A player was within 6 m."},
                     {'type': 'a_new_kind', 'category': 'team_shape', 't': 395.0, 'players': ['A-04'],
                      'text': 'A-04 was 30 m away.'}]}}]}
        sec = section(c, 5, goals, eps=[{'id': 'mo-1', 'kind': 'press_and_cover', 'team': 'A'}])
        self.assertIn("Team A's Player 2 made a forward run at 03:16, in the build-up to their goal at 03:20.",
                      cat(sec, 'attacking_support')['positives'])
        self.assertIn("Team A's Player 3 pressed the ball with a team-mate covering behind at 03:10, in the build-up to their "
                      "goal at 03:20.", cat(sec, 'pressing_cover')['positives'])
        self.assertIn("A run by Team B's Player 5 was not followed at 06:36, before Team B's goal at 06:40.",
                      cat(sec, 'defensive_organisation')['concerns'])
        self.assertIn("Team B's goal at 06:40 is another example of this; its breakdown has the details.",
                      cat(sec, 'team_shape')['concerns'])
        found = vc.audit(narrative(sec))
        self.assertEqual((found['labels'], found['measures']), ([], []))
        self.assertEqual(cat(sec, 'team_shape')['goals'][0]['text'], 'A-04 was 30 m away.')   # the breakdown's own words kept

    def test_possession_share_is_a_fact_in_words(self):
        c = empty_cols()
        c['possession'] = {'share': .3, 'namedOfLive': .6}
        c['spells'] = [[10.0+30*k, 14.0+30*k, 4.0, 40.0, 25.0, 'lost', 80.0] for k in range(35)]
        b = cat(section(c, 5), 'ball_control')
        self.assertIn('Team A had less of the ball than Team B, which is a fact rather than part of this rating.', b['why'])


def conceded(n, typ, category, scored=()):
    """A goals section: n conceded goals, each with one breakdown finding of type typ in category, and scored goals with
    (type, category) findings."""
    def goal(t, side, items):
        return {'id': f'goal-{t:.1f}', 't': t, 'breakdown': {side: [{'type': ty, 'category': ca, 'text': 'x', 't': t-20.0,
                                                                      'players': []} for ty, ca in items]}}
    return {'conceded': [goal(100.0*(k+1), 'improvements', [(typ, category)]) for k in range(n)],
            'scored': [goal(150.0*(k+1), 'positives', [item]) for k, item in enumerate(scored)]}


class GoalsInTheOverviewTests(unittest.TestCase):
    """Goals never change a rating, but the overview and a category's summary never contradict them (amateur: 'no clear
    weakness' and transitions 'excellent' for a team that lost 0-4, most of the goals straight after a lost loose ball)."""

    def test_a_category_the_conceded_goals_point_to_leads_the_priorities_and_is_no_strength(self):
        plain = section(rich(), 5)
        self.assertIn('attacking_support', [x['category'] for x in plain['overview']['strengths']])
        goals = conceded(3, 'rest_defence', 'attacking_support')     # a category only to see a strength lose its place
        sec = section(rich(), 5, goals=goals)
        ov = sec['overview']
        self.assertNotIn('attacking_support', [x['category'] for x in ov['strengths']])
        self.assertEqual((ov['priorities'][0]['category'], ov['priorities'][0]['fromGoals']), ('attacking_support', True))
        self.assertIn('The main areas for Team A to work on are attacking support and team balance.', ov['text'])
        self.assertIn('All three goals Team A conceded came when they lost the ball with too few players behind it.', ov['text'])
        support = cat(sec, 'attacking_support')
        self.assertEqual(support['score'], cat(plain, 'attacking_support')['score'])       # never a rating
        self.assertEqual(support['summary'], 'Team A almost always supported the player on the ball. Even so, all three '
                                             'goals Team A conceded came when they lost the ball with too few players behind it.')
        self.assertTrue(support['concerns'][0].startswith("When Team A lost the ball before Team B's goal at 01:40"),
                        support['concerns'])
        self.assertTrue(support['pointers'])
        self.assertEqual(vc.audit(narrative(sec))['measures'], [])

    def test_one_goal_conceded_names_its_category_and_two_of_four_do(self):
        one = section(empty_cols(), 5, goals=conceded(1, 'no_pressure', 'pressing_cover'))
        self.assertIn('The main area for Team A to work on is pressing and cover. The goal Team A conceded came with '
                      'little pressure on the ball.', one['overview']['text'])
        self.assertNotIn('pressing and cover', one['overview']['text'].split('too few clear moments to rate')[-1].split('.')[0])
        goals = conceded(4, 'loose_ball_lost', 'transitions')
        goals['conceded'][2]['breakdown']['improvements'][0].update(type='no_pressure', category='pressing_cover')
        goals['conceded'][3]['breakdown']['improvements'][0].update(type='organised_beaten', category='defensive_organisation')
        sec = section(empty_cols(), 5, goals=goals)
        self.assertEqual([x['category'] for x in sec['overview']['priorities']], ['transitions'])   # 2 of 4; 1 of 4 is not
        self.assertIn('Two of the four goals Team A conceded began with a loose ball they did not keep or clear.',
                      sec['overview']['text'])

    def test_the_scored_goals_are_said_and_no_category_they_name_is_called_too_few_to_judge(self):
        goals = conceded(0, None, None, scored=[('won_loose_ball', 'transitions'), ('won_loose_ball', 'transitions')])
        sec = section(empty_cols(), 5, goals=goals)
        self.assertIn("Both of Team A's goals began with a loose ball they won.", sec['overview']['text'])
        self.assertIn("Both of Team A's goals began with a loose ball they won.", cat(sec, 'transitions')['summary'])

    def test_no_clear_weakness_says_the_featured_moments_still_show_things_to_work_on(self):
        c = empty_cols()
        c['support'] = mixed([(32, lambda t, s: [t, s, 3, 1, 0, 60.0, 10])])
        sec = section(c, 5)
        self.assertIn(pf.NO_WEAKNESS, sec['overview']['text'])
        out = pf.with_moments(sec)
        self.assertIn(pf.NO_WEAKNESS_MOMENTS, out['overview']['text'])
        self.assertNotIn(pf.NO_WEAKNESS, out['overview']['text'])
        self.assertIn(pf.NO_WEAKNESS, sec['overview']['text'])                  # a copy: the section is not changed
        self.assertIs(pf.with_moments(None), None)


class SpellsInOpenPlayTests(unittest.TestCase):
    """A possession spell counts only its open play (PSG v Bayern 15:18: 'lost the ball within moments' was the ball
    picked up in the wait after a foul the match state saw late)."""

    def test_spells_are_split_into_their_open_play_and_one_with_none_is_left_out(self):
        data, eng = scene_engine(120)
        T, ph = ms.T0, eng.ctx['A'].phase
        for a, b in ((14, 30), (38, 43), (59, 63), (105, 108)):
            ph[(data.t >= T+a-.01) & (data.t < T+b-.01)] = cx.DEAD
        # Team A on the ball 10-20 (play stopped at 14), 40-50 (play from 43), 60-62 (all dead), 80-90 (all play),
        # 100-118 (a stop 105-108 in it); Team B on it after each
        tl = {'t0': [T+10, T+20, T+40, T+50, T+60, T+62, T+80, T+90, T+100, T+118],
              't1': [T+20, T+25, T+50, T+55, T+62, T+65, T+90, T+95, T+118, T+119.5],
              'state': [0, 1]*5, 'designation': [1]*10, 'possessor': [-1]*10, 'people': []}
        got = [(round(r[0]-T, 1), round(r[1]-T, 1), r[2], r[5], r[7], r[8]) for r in pf._spells(eng, 'A', {'timeline': tl})]
        self.assertEqual(got, [(10.0, 13.8, 3.8, 'stop', 3.8, False), (43.0, 50.0, 7.0, 'lost', 7.0, True),
                               (80.0, 90.0, 10.0, 'lost', 10.0, False), (100.0, 104.8, 4.8, 'stop', 4.8, False),
                               (108.0, 118.0, 10.0, 'lost', 10.0, True)])

    def test_a_ball_lost_soon_after_a_restart_is_not_won_and_lost_at_once(self):
        # Barcelona v Real Madrid 03:03: lost 8 s after a free kick, the first 7 of them the set piece being taken
        rows = [[0.0, 2.0, 2.0, 10.0, 0.0, 'lost', 12.0, 2.0, True], [20.0, 22.0, 2.0, 10.0, 0.0, 'lost', 12.0, 2.0, False]]
        self.assertEqual([x[2] for x in pf._status_events('ball_control', {'spells': rows}, lg.band(7))], [0, -1])


class OverviewMomentTests(unittest.TestCase):
    """An overview line opens the moment it quotes (PSG v Bayern: 'pressed the ball straight after losing it (03:44)'
    opened the category's first example, 02:31)."""

    @staticmethod
    def one(text, examples):
        c = {'id': 'transitions', 'title': 'Transitions', 'score': 90, 'status': 'scored', 'label': 'Excellent',
             'positives': [text], 'concerns': [], 'summary': text, 'examples': examples, 'moments': [], 'goals': [],
             'pointers': [], 'confidence': {'level': 'normal', 'decided': 40, 'concern': 0}}
        return pf._overview([c], lg.band(7), 'Team A (white)', 600.0, {})['strengths'][0]['t']

    def test_the_line_opens_the_moment_it_quotes(self):
        ex = [{'kind': 'positive', 'clock': '02:31', 't': 151.4}, {'kind': 'positive', 'clock': '03:44', 't': 224.08}]
        self.assertEqual(self.one('Team A pressed the ball straight after losing it (03:44).', ex), 224.08)
        self.assertEqual(self.one('Team A moved the ball forward quickly (02:31, 03:44).', ex), 151.4)
        self.assertIsNone(self.one("Before Team B's goal at 79:39, Team A's striker got close to it.", ex))   # not an example
        self.assertEqual(self.one('Team A almost always reacted well.', ex), 151.4)                           # none quoted


class ScanTests(unittest.TestCase):
    def test_the_scan_counts_the_players_behind_the_ball(self):
        s = ms.Scene(40, 'A')
        a, b = s.add_team('A'), s.add_team('B')
        for role in ('LB', 'RB', 'LM', 'RM', 'LCM', 'RCM', 'LS', 'RS'):
            s.place(a[role], 10, 80, ms.F442[role][1])                     # everyone pushed up but the centre-backs
        s.place(a['LCB'], 10, 60, 8)
        s.place(a['RCB'], 10, 60, -8)
        s.possession('A', 10, 48, carrier=a['LCM'])
        s.ball_with(a['LCM'], 10, 48)
        data = s.build()
        sc = pf.scan(en.Engine(data), None)
        bal = sc['teams']['A']['balance']
        self.assertTrue(bal)
        self.assertTrue(all(r[2] == 2 and r[3] == 2 for r in bal), bal[:3])  # the two centre-backs, both central
        self.assertEqual(sc['version'], pf.SCAN_VERSION)


if __name__ == '__main__':
    unittest.main()
