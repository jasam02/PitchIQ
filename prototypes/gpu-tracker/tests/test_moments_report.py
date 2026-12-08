"""The key-moments report (soccer/moments/report.assemble) on synthetic scenes: its sections and their references, a
moment's coaching structure (title, players, time, what / why / assessment, suggestion, pointer, reliability, the
evidence the page draws), the suggested area (a reachable zone, never the player on the ball, the simplest answer at the
youngest levels), the drills chosen from the library by level, and the possession wording (an estimate, said once per
moment).

The coach's voice (soccer/moments/language.py through voice.py): no prose field at any level carries a raw tracking
label, a measurement or a robotic phrase (voice.audit over every one of them); the numbers are in the moment's
'details' (level 7 metres there, never in 'what'); players are named by role ("the left back"), never by label; the
suggestion keeps its caveat in the details; a tentative reading is softened ('may have'), a clear one stated plainly;
moments of one kind open in more than one way; patterns and the summary count in words.

Run: python -m unittest test_moments_report        (from this directory)
"""
import re
import unittest
from unittest import mock

import moments_synth as ms
from soccer.moments import engine as en
from soccer.moments import language as lg
from soccer.moments import report as rp
from soccer.moments import value as vl
from soccer.moments import voice as vc
from soccer.moments.detectors import detect_all

PROSE = ('title', 'finding', 'what', 'why', 'assessment', 'after', 'pointer')


def prose(r):
    """Every prose field of a built report: the moments' words, suggestions, alternatives and reliability lines, the
    summary, the patterns and the training priorities."""
    out = [r['summary']['text']]
    for m in r['moments'].values():
        out += [m[k] for k in PROSE if m.get(k)]
        if m.get('suggestion'):
            out.append(m['suggestion']['text'])
            out += [a['text'] for a in m['suggestion'].get('alternatives') or []]
        out.append(m['reliability']['text'])
    for p in r['patterns']:
        out += [p['title'], p['text']]
    for t in r['training']:
        out += [t['title'], t['objective']]
    return out


def scene():
    """Team A: an exposed channel behind its advanced left back (own ball, 50-90 s) and, earlier, pressure with cover on
    B's carrier; team B: nothing special."""
    s = ms.Scene(80, 'A')
    a, b = s.add_team('A'), s.add_team('B')
    s.possession('B', 10, 50, carrier=b['RCM'])
    s.place(b['RCM'], 20, 105-40, 0)
    s.place(a['LCM'], 20, 41.5, 1)
    s.place(a['RCB'], 20, 32, -2)
    s.place(a['LCM'], 34, 44, 7)
    s.place(a['RCB'], 34, 30, -8)
    s.place(b['RCM'], 34, 44, -7)
    s.ball_with(b['RCM'], 10, 50)                      # after the moves: the ball stays with its carrier
    s.possession('A', 50, 90, carrier=a['LB'])
    s.move(a['LB'], 50, 56, 55, 26)
    s.ball_with(a['LB'], 50, 90)
    s.move(b['RM'], 50, 56, 105-34, -21)
    return s, a, b


def build(level, team='A', rotation_in_reach=False):
    s, a, b = scene()
    if rotation_in_reach:
        s.place(a['LCM'], 50, 38, 16)                  # the left central midfielder close enough to rotate behind
    data = s.build()
    engine = en.Engine(data)
    eps = [rp._episode_ids(e, data) for e in detect_all(engine)]
    prof = rp._profile({'level': level, 'ageGroup': 'Adult', 'format': '11v11'})
    # the scene stands everyone still but its few movers, which the coaching-value gate's in-play check (median player
    # speed, audit CVA-14; tested in test_coaching_v5) reads as a dead ball: off here, where the report's sections are tested
    with mock.patch.object(vl, 'IN_PLAY_MS', 0.0):
        return rp.assemble(data, engine, eps, team, prof, {'A': 'white', 'B': 'red'}, {}, 'test'), s, a, b


class ReportTests(unittest.TestCase):
    def test_sections_and_references(self):
        r, s, a, b = build(7)
        self.assertEqual((r['kind'], r['version'], r['team'], r['teamLabel']), ('coaching-moments', 1, 'A', 'Team A (white)'))
        for key in ('summary', 'strengths', 'improvements', 'keyMoments', 'patterns', 'training', 'metrics', 'coverage',
                    'moreMoments', 'moments', 'runtime', 'counts', 'profile'):
            self.assertIn(key, r)
        for key in ('strengths', 'improvements', 'keyMoments', 'moreMoments'):
            for i in r[key]:
                self.assertIn(i, r['moments'])
        self.assertTrue(r['improvements'], r['counts'])
        self.assertTrue(r['strengths'], r['counts'])
        times = [r['moments'][i]['time'] for i in r['keyMoments']]
        self.assertEqual(times, sorted(times))

    def test_a_moment_has_the_coaching_structure_and_its_evidence(self):
        r, s, a, b = build(7)
        m = r['moments'][r['improvements'][0]]
        self.assertEqual(m['kind'], 'exposed_channel')
        for key in ('title', 'finding', 'what', 'why', 'assessment', 'pointer', 'clock', 'half', 'players', 'roles'):
            self.assertTrue(m[key], key)
        self.assertEqual(m['players']['focus'], ['A-02'])
        self.assertEqual(m['roles']['A-02'], 'left back')
        self.assertIn(m['clock'], m['what'])
        self.assertIn("Team A's left back", m['what'], 'named by the role the positions support, never by the label')
        self.assertTrue(m['details'], 'the numbers behind the words')
        ev = m['evidence']
        self.assertLess(ev['window']['t0'], ev['window']['key'])
        self.assertLess(ev['window']['key'], ev['window']['t1'])
        self.assertAlmostEqual(ev['window']['key']-ev['window']['t0'], 8.0, delta=4.01)
        types = [e['type'] for e in ev['diagram']['elements']]
        for t in ('focus', 'channel', 'caption', 'player'):
            self.assertIn(t, types)
        self.assertEqual(ev['follow']['focus'][0]['id'], 'A-02')
        self.assertEqual(ev['tier'], 'image')                # no homography in the synthetic data: boxes only on video
        self.assertIn('estimate', m['reliability']['text'])

    def test_the_suggestion_is_a_reachable_zone_and_never_the_player_on_the_ball(self):
        # level 5: a rotation into the channel (started with the run), by a player who is not on the ball, in time
        r, s, a, b = build(5)
        m = r['moments'][r['improvements'][0]]
        sug = m['suggestion']
        self.assertEqual(sug['label'], 'rotate_cover')
        self.assertNotEqual(sug['mover'], 'A-02')          # the left back has the ball
        self.assertLessEqual(sug['reachS'], sug['budgetS'])
        self.assertIn('as the left back went forward', sug['text'])
        self.assertNotIn('A-02', sug['text'])
        # level 2: the simplest answer, the decision before the run (hold a deeper position)
        r2, *_ = build(2)
        sug2 = r2['moments'][r2['improvements'][0]]['suggestion']
        self.assertEqual((sug2['label'], sug2['mover']), ('hold_deeper', 'A-02'))
        for x, y in sug['zone']:
            self.assertTrue(-.05 <= x <= 1.05 and -.05 <= y <= 1.05)
        self.assertIn('suggestedZone', [e['type'] for e in m['evidence']['diagram']['elements']])
        # the one-mover caveat and the reach are in the details, not in the suggestion's words
        self.assertNotIn('Assuming', sug['text'])
        self.assertRegex(sug['text'], r'^[^\d]*$')
        self.assertTrue(any('assumes everyone else stayed where they were' in d and re.search(r'\d+\.\d s', d)
                            for d in m['details']), m['details'])

    def test_no_level_puts_numbers_in_the_words_and_the_details_keep_them(self):
        r1, *_ = build(1)
        r7, *_ = build(7)
        m1 = r1['moments'][r1['improvements'][0]]
        m7 = r7['moments'][r7['improvements'][0]]
        for m in (m1, m7):
            for key in ('what', 'finding', 'why', 'assessment'):
                body = re.sub(r'\d\d:\d\d', '', m[key])
                self.assertIsNone(re.search(r'\d', body), m[key])
        self.assertNotRegex(m7['what'], r'\d+ m')
        self.assertTrue(any(re.search(r'\d+ m\b', d) for d in m7['details']), m7['details'])
        facts = lambda m: [d for d in m['details'] if not d.startswith(('Suggested move', 'Alternative'))]   # noqa: E731
        self.assertEqual(facts(m1), facts(m7), 'the same facts at every level (the suggestion is chosen by level)')
        self.assertEqual(m1['measures'], m7['measures'])
        self.assertNotEqual(m1['pointer'], m7['pointer'])
        self.assertEqual(r1['profile']['band'], 'development')

    def test_every_prose_field_reads_without_labels_measurements_or_robotic_words(self):
        # voice.audit over every narrative field of the report, both teams, levels 1, 5 and 7
        for team in 'AB':
            for level in (1, 5, 7):
                r, *_ = build(level, team=team)
                texts = prose(r)
                self.assertTrue(texts)
                found = vc.audit(texts)
                with self.subTest(team=team, level=level):
                    self.assertEqual(found['labels'], [])
                    self.assertEqual(found['measures'], [])
                    self.assertEqual(found['robotic'], [])
                    for t in texts:
                        for word in ('observed', 'reading', 'episode', 'algorithm', 'eligible'):
                            self.assertNotIn(word, t.lower(), t)

    def test_a_tentative_reading_is_softened_and_a_clear_one_stated_plainly(self):
        s, a, b = scene()
        data = s.build()
        engine = en.Engine(data)
        ep = next(e for e in detect_all(engine) if e['kind'] == 'exposed_channel' and e['team'] == 'A')
        names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {}, engine)
        sure = lg.moment_text(dict(ep, reliability='high', interpretation='clear', reasons=[]), names, 5)
        unsure = lg.moment_text(dict(ep, reliability='high', interpretation='uncertain', reasons=['phase_unknown']), names, 5)
        self.assertTrue(sure['finding'].startswith('Nobody covered the space behind'), sure['finding'])
        self.assertIn('may have', unsure['finding'])
        self.assertIn('may have', unsure['assessment'])
        self.assertNotIn('may', sure['finding']+sure['assessment'])
        self.assertTrue(sure['reliability'].startswith('Everyone involved was clearly visible'), sure['reliability'])
        self.assertIn('not clear which team had the ball', unsure['reliability'])
        self.assertIn('possible rather than certain', unsure['reliability'])
        self.assertEqual(sure['details'], unsure['details'], 'how sure changes the words, never the facts')
        # a medium observation says what was hard to see and that the reading is likely, not certain
        medium = lg.moment_text(dict(ep, reliability='medium', interpretation='clear', reasons=['identity_medium']), names, 5)
        self.assertIn("one player's identity was not certain", medium['reliability'])
        self.assertIn('likely rather than certain', medium['reliability'])

    def test_moments_of_one_kind_open_in_more_than_one_way(self):
        s, a, b = scene()
        data = s.build()
        engine = en.Engine(data)
        ep = next(e for e in detect_all(engine) if e['kind'] == 'exposed_channel' and e['team'] == 'A')
        names = lg.Names(data, 'A', {'A': 'white', 'B': 'red'}, {}, engine)
        texts = [lg.moment_text(dict(ep, id=f'mo-{k:012x}'), names, 5)['what'] for k in range(6)]
        self.assertGreaterEqual(len({t.split(',')[0] for t in texts}), 2, texts)
        for t in texts:
            self.assertIn(lg.clock(ep['tKey']), t)
            self.assertIn("Team B's right winger", t)

    def test_patterns_and_the_summary_count_in_words(self):
        title, text = lg.pattern_text('press_and_cover', 'Team A', 5, (2, 3), 5)
        self.assertEqual(text, 'Five times in the match, twice in the first half and three times in the second.')
        self.assertEqual(lg.pattern_text('press_and_cover', 'Team A', 4, (0, 4), 5)[1], 'Four times in the match, all in the second half.')
        self.assertEqual(lg.pattern_text('press_and_cover', 'Team A', 4, (3, 1), 1)[1], 'This happened several times in the match.')
        r, *_ = build(5)
        self.assertNotRegex(r['summary']['text'], r'\d')
        self.assertIn('Team A (white)', r['summary']['text'])

    def test_training_takes_a_library_drill_for_the_level(self):
        r7, *_ = build(7)
        r2, *_ = build(2)
        d7 = [t['drill'] for t in r7['training'] if t['drill']]
        d2 = [t['drill'] for t in r2['training'] if t['drill']]
        self.assertTrue(d7 and d2)
        self.assertTrue(any(7 in d['levels'] or 6 in d['levels'] for d in d7), d7)
        self.assertTrue(all(min(abs(2-v) for v in d['levels']) <= 1 for d in d2), d2)

    def test_every_person_a_moment_involves_has_its_label(self):
        # report.labels: the page shows a full match's person ids by these (its own label map holds one view's people)
        rep, s, a, b = build(7)
        ids = {i for m in rep['moments'].values() for group in m['players'].values() for i in group}
        self.assertTrue(ids)
        self.assertEqual(set(rep['labels']), ids)
        shown = {p['id']: p['display'] for p in s.people}
        self.assertEqual(rep['labels'], {i: shown[i] for i in ids})

    def test_the_other_teams_report_has_none_of_this_teams_moments(self):
        r, *_ = build(7, team='B')
        self.assertTrue(all(m['team'] == 'B' for m in r['moments'].values()))
        self.assertEqual(r['teamLabel'], 'Team B (red)')


class BuildStepsTests(unittest.TestCase):
    def test_a_build_names_its_steps_in_order(self):
        # The page's build card shows report.STAGES as the build reaches them (fullmatch/routes.py moments_step,
        # coaching.js kmSteps); without a match state there are no goals to analyse and that step is passed.
        s, a, b = scene()
        data = s.build()
        seen = []
        with mock.patch.object(rp.md, 'match_data', lambda folder, progress=None: data),              mock.patch.object(rp, '_corrections', lambda folder: ([], {}, set(), {}, None)),              mock.patch.object(rp, 'possession_record', lambda folder: None), mock.patch.object(vl, 'IN_PLAY_MS', 0.0):
            r = rp.build('no-such-folder', 'A', {'level': 7, 'ageGroup': 'Adult', 'format': '11v11'}, cache=False,
                         match_index={'teams': {}}, stage=seen.append)
        self.assertEqual(r['kind'], 'coaching-moments')
        self.assertTrue(set(seen) <= set(rp.STAGES), seen)
        steps = [x for k, x in enumerate(seen) if not k or seen[k-1] != x]
        self.assertEqual(steps, [rp.STAGES[0], rp.STAGES[1], rp.STAGES[3], rp.STAGES[4]])
        self.assertEqual(len(rp.STAGES), 5)


class DrawingTests(unittest.TestCase):
    """A drawing intent's point without a pitch position (a ball sample stored as [NaN, NaN], null once cached) is left
    out; it used to stop the whole report (the amateur re-run of 2026-11-23, team B)."""

    def setUp(self):
        self.e = {'players': {'focus': ['A-01'], 'support': [], 'opponents': []}, 'category': 'improvement'}
        self.convert = lambda pts: [[round(x/105.0, 4), round(y/68.0, 4)] for x, y in pts]

    def test_a_ball_path_with_a_sample_without_a_position_is_drawn_from_the_others(self):
        nan = float('nan')
        draw = [{'type': 'ballPath', 'points': [[10.0, 34.0], [20.0, 34.0], [None, None]]},
                {'type': 'defLine', 'points': [[30.0, 10.0], [nan, nan], [30.0, 50.0]]},
                {'type': 'trail', 'who': ['focus', 0], 'points': [[5.0, 5.0], [None, 6.0], [7.0, 7.0]]}]
        out = rp._draw_elements(None, self.e, draw, self.convert)
        self.assertEqual([el['type'] for el in out], ['ballPath', 'defLine', 'arrow'])
        self.assertEqual(out[0]['points'], [[round(10/105, 4), .5], [round(20/105, 4), .5]])
        self.assertEqual(len(out[1]['points']), 2)
        self.assertEqual(len(out[2]['points']), 2)

    def test_an_element_left_with_too_few_known_points_is_not_drawn(self):
        draw = [{'type': 'ballPath', 'points': [[10.0, 34.0], [None, None]]},
                {'type': 'space', 'polygon': [[0.0, 0.0], [10.0, 0.0], [None, None]]},
                {'type': 'lane', 'from': [10.0, 10.0], 'to': [None, None]}]
        self.assertEqual(rp._draw_elements(None, self.e, draw, self.convert), [])


if __name__ == '__main__':
    unittest.main()
