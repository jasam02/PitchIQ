"""The static demo's builder (tools/demo_static.py), its pure parts on a synthetic match: the clip spec, the clean
labels, the segments a clip spans, the frames the page draws (compact: renamed people, the ball, the pitch outline
kept only where it was measured), joined fragments' 2D positions merged, the 2D roster's labels, the possession around
the clip, the key moments kept (polish.json), the goal ends, the data scripts and the board's team names.

Run:  python -m unittest test_demo_static          (from this directory)
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools import demo_static as ds  # noqa: E402

ZW = '\u200b'


def person(pid, team, box, state='confirmed', role='PLAYER', display=None):
    return {'id': pid, 'display': display or pid, 'team': team, 'role': role, 'state': state, 'track': 1, 'box': list(box), 'pitch': [.5, .5]}


def view(times):
    frames = []
    for i, t in enumerate(times):
        people = [person('A-35', 'A', (.1, .2, .02, .07)),                      # aliased to the person A-P001
                  person('A-36', 'A', (.3, .2, .02, .07)),                      # a fragment of A-P001 too (joined)
                  person('B-07', 'B', (.5, .2, .02, .07)),                      # excluded by the coach
                  person('B-08', 'B', (.6, .2, .02, .07), role='REFEREE'),
                  person(None, 'A', (.7, .2, .02, .07), state='uncertain', display='A-?'),
                  person('GK-1', 'B', (.9, .4, .02, .07), role='GOALKEEPER'),
                  person('A-40', 'A', (.2, .5, .02, .07), state='nontarget'),
                  person('A-41', 'A', (.25, .5, .02, .07))]                   # a person without a slot: 'A-?'
        pitch = None
        if i == 0:
            pitch = {'reliable': True, 'source': 'model', 'level': 'MEDIUM', 'polygon': [[0, .2], [1, .2], [1, 1], [0, 1]]}
        elif i == 2:
            pitch = {'reliable': False, 'source': 'model', 'level': 'LOW', 'polygon': [[0, .2], [1, .2], [1, 1]]}
        frames.append({'time': t, 'calibrated': True, 'people': people, 'view': [[0, 0], [1, 0], [1, 1]], 'pitch': pitch,
                       'ball': {'state': 'TRACKED', 'center': [.5, .5], 'box': [.49, .49, .02, .02], 'confidence': .9,
                                'pitch': [.4, .6], 'pitchConfidence': .8}})
    n = len(frames)
    stab = {'method': 'rts', 'frameTimes': [f['time'] for f in frames], 'ids': {
        'A-35': {'team': 'A', 'x': [.1, None, None, .13][:n], 'y': [.5, None, None, .5][:n], 'kind': ['O', 'U', 'U', 'O'][:n],
                 'sigma': [[.1, .2], None, None, [.1, .1]][:n]},
        'A-36': {'team': 'A', 'x': [.2, .21, .22, .23][:n], 'y': [.5]*n, 'kind': ['P', 'O', 'I', 'O'][:n], 'sigma': [[2, 3]]*n},
        'B-07': {'team': 'B', 'x': [.5]*n, 'y': [.5]*n, 'kind': ['O']*n, 'sigma': [None]*n}},
        'anonymous': {'5': {'team': 'A', 'x': [.7]*n, 'y': [.4]*n, 'kind': ['O']*n}}}
    return {'frames': frames, 'stabilized': stab}


INDEX = {
    'aliases': {'A-35': 'A-P001', 'A-36': 'A-35', 'GK-1': 'B-P009', 'A-41': 'A-P020'},
    'roster': [{'matchId': 'A-P001', 'display': 'A-07?', 'team': 'A', 'role': 'PLAYER'},
               {'matchId': 'B-P009', 'display': 'GK-B', 'team': 'B', 'role': 'GOALKEEPER'},
               {'matchId': 'A-P020', 'display': 'A-?', 'team': 'A', 'role': 'PLAYER'},
               {'matchId': 'B-07', 'display': 'B-07', 'team': 'B', 'role': 'PLAYER', 'excluded': True}],
    'excluded': ['B-07'],
    'teamOverrides': {},
    'segments': [{'index': 0, 'start': 0.0, 'end': 10.08}, {'index': 1, 'start': 10.08, 'end': 20.0}],
    'directionPeriods': [{'start': 0, 'end': 100, 'attacksRight': 'B'}, {'start': 100, 'end': 200, 'attacksRight': 'A'}],
}


class Spec(unittest.TestCase):
    def test_clip_spec(self):
        self.assertEqual(ds.parse_clip('pro@5335-5920'), ('pro', 5335.0, 5920.0))
        self.assertEqual(ds.parse_clip('amateur@960.5-1040'), ('amateur', 960.5, 1040.0))
        for bad in ('pro@2240-2150', 'Pro@1-2', 'pro@1', 'pro2150-2240'):
            with self.assertRaises(ValueError):
                ds.parse_clip(bad)

    def test_clean_labels(self):
        self.assertEqual(ds.clean_label('A-07?'), 'A-07')
        self.assertEqual(ds.clean_label('GK-A?'), 'GK-A')
        self.assertEqual(ds.clean_label('B-10'), 'B-10')
        self.assertEqual(ds.clean_label('A-?'), '')
        self.assertEqual(ds.clean_label('?'), '')

    def test_aliases_are_followed(self):
        self.assertEqual(ds.resolve(INDEX['aliases'], 'A-36'), 'A-P001')
        self.assertEqual(ds.resolve(INDEX['aliases'], 'B-08'), 'B-08')
        self.assertIn(ds.resolve({'a': 'b', 'b': 'a'}, 'a'), ('a', 'b'))   # a loop ends

    def test_segments_a_clip_spans(self):
        spans = ds.segment_spans(INDEX, 5.0, 12.0)
        self.assertEqual([(s['index'], lo, hi, last) for s, lo, hi, last in spans], [(0, 5.0, 10.08, False), (1, 10.08, 12.0, True)])
        with self.assertRaises(SystemExit):
            ds.segment_spans(INDEX, 30.0, 40.0)

    def test_goal_ends(self):
        self.assertEqual(ds.goal_ends(INDEX, 50), {'left': 'B', 'right': 'A'})
        self.assertEqual(ds.goal_ends(INDEX, 150), {'left': 'A', 'right': 'B'})
        self.assertEqual(ds.goal_ends({}, 50), {})


class Frames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        v = view((10.0, 10.04, 10.08, 10.12))
        cls.data = ds.clip_data([(v, 10.0, 10.12, True)], INDEX, 10.0, 10.12)

    def test_names_as_the_page_renames_them(self):
        people = self.data['people']
        shown = {(p['id'], p['display'], p['team'], p['role']) for p in people}
        self.assertIn(('A-P001', 'A-07', 'A', 'PLAYER'), shown, 'the provisional mark is dropped')
        self.assertIn(('B-P009', 'GK-B', 'B', 'GOALKEEPER'), shown)
        self.assertIn(('A-P020', '', 'A', 'PLAYER'), shown, 'a person without a slot is unlabelled')
        self.assertFalse(any(p['id'] in ('B-07', 'B-08', 'A-40') for p in people), 'excluded, referees and non-targets are left out')
        self.assertTrue(any(p['id'] is None and p['team'] == 'A' and p['display'] == '' for p in people), 'an unidentified box stays, unlabelled')
        self.assertEqual(self.data['t'], [0, 40, 80, 120])
        rows = self.data['p'][0]
        self.assertEqual(len(rows) % 6, 0)
        self.assertEqual(len(rows) // 6, 5)            # A-35, A-36 (both A-P001), the '?', the goalkeeper, A-41
        self.assertEqual(people[rows[0]]['id'], 'A-P001')
        self.assertEqual(rows[1:6], [100, 200, 20, 70, ds.STATE['confirmed']])
        self.assertEqual(self.data['b'][0], [1, 500, 500, 20, 90, 400, 600, 80])
        self.assertEqual(self.data['cal'], '1111')

    def test_the_outline_only_where_measured(self):
        pg = {o[0]: o for o in self.data['pg']}
        self.assertEqual(pg[0][:3], [0, 'm', 'M'])
        self.assertEqual(pg[0][3][:2], [0, 200])
        self.assertNotIn(1, pg, 'no measurement: the page keeps the latest outline')
        self.assertEqual(pg[2], [2], 'an unreliable measurement hides the earlier outline')

    def test_joined_fragments_merge_their_positions(self):
        ids = self.data['stab']['ids']
        self.assertEqual(set(ids), {'A-P001'}, 'the excluded fragment is left out')
        self.assertEqual(ids['A-P001']['runs'], [[0, 'OOIO', [100, 210, 220, 130], [500, 500, 500, 500]]])
        self.assertEqual(ids['A-P001']['sig'], [[2, 3]], 'the estimates keep their sigma')
        self.assertEqual(list(self.data['stab']['anonymous']), ['0:5'])

    def test_the_2d_roster_has_no_internal_ids(self):
        match = self.data['match']
        self.assertEqual(match['goalkeepers'], [{'id': 'B-P009', 'display': 'GK-B', 'team': 'B'}])
        displays = {p['id']: p['display'] for p in match['players']}
        self.assertEqual(displays['A-P001'], 'A-07')
        self.assertEqual(displays['A-P020'], ZW, "tactical.js labels 'display || id': an invisible label")

    def test_a_clip_over_two_segments(self):
        first, second = view((10.0, 10.04, 10.08, 10.12)), view((10.04, 10.08, 10.12, 10.16))
        spans = [(first, 10.0, 10.08, False), (second, 10.08, 10.16, True)]
        data = ds.clip_data(spans, INDEX, 10.0, 10.16)
        self.assertEqual(data['t'], [0, 40, 80, 120, 160], "each segment's own frames, none twice")
        runs = data['stab']['ids']['A-P001']['runs']
        self.assertEqual(sum(len(r[1]) for r in runs), 5)

    def test_hidden_anonymous_markers(self):
        v = view((10.0, 10.04))
        data = ds.clip_data([(v, 10.0, 10.04, True)], INDEX, 10.0, 10.04, {'hideAnonymous': True})
        self.assertEqual(data['stab']['anonymous'], {})
        self.assertTrue(any(p['id'] is None for p in data['people']), 'the boxes stay')


class Possession(unittest.TestCase):
    def test_runs_changes_and_spells_around_the_clip(self):
        record = {'available': True, 't0': 0, 't1': 200, 'fps': 25,
                  'timeline': [{'t0': 0, 't1': 5, 'team': 'A', 'state': 'control', 'carrier': 'A-36'},
                               {'t0': 9, 't1': 12, 'team': 'B', 'state': 'flight', 'carrier': None},
                               {'t0': 50, 't1': 60, 'team': 'A', 'state': 'control', 'carrier': 'A-35'}],
                  'changes': [{'wonAt': 11.0, 'toTeam': 'B', 'wonBy': 'GK-1', 'confidence': 'low'}, {'wonAt': 70.0, 'toTeam': 'A'}],
                  'deadSpells': [{'t0': 12.5, 't1': 13, 'restartTeam': 'A'}]}
        p = ds.possession_near(record, INDEX, 10, 12)
        self.assertEqual([(r['t0'], r['team']) for r in p['runs']], [(9, 'B')])
        self.assertEqual(p['changes'][0]['wonBy'], 'GK-B')
        self.assertEqual(p['spells'], [{'t0': 12.5, 't1': 13, 'restartTeam': 'A'}])
        self.assertIsNone(ds.possession_near({'available': False}, INDEX, 10, 12))
        near = ds.possession_near(dict(record, timeline=[{'t0': 9, 't1': 12, 'team': 'A', 'state': 'control', 'carrier': 'A-41'}]), INDEX, 10, 12)
        self.assertIsNone(near['runs'][0]['carrier'], 'a carrier without a slot is not named')


class Moments(unittest.TestCase):
    REPORT = {'strengths': ['mo-1'], 'improvements': [], 'keyMoments': ['mo-1'], 'moreMoments': ['mo-2', 'mo-3'],
              'moments': {
                  'mo-1': {'id': 'mo-1', 'time': 100.0, 'category': 'positive', 'title': 'Press', 'finding': 'f', 'clock': '01:40',
                           'evidence': {'time': 100.0, 'seek': 100.02, 'window': {'t0': 96.0, 't1': 104.0, 'key': 100.0},
                                        'videoOverlay': {'width': 1920, 'height': 1080, 'elements': []}, 'follow': {'focus': []}}},
                  'mo-2': {'id': 'mo-2', 'time': 101.0, 'category': 'improvement', 'title': 'Gap', 'finding': 'g',
                           'evidence': {'time': 101.0, 'frame': 2525, 'fps': 25, 'window': {'t0': 90.0, 't1': 105.0}}},
                  'mo-3': {'id': 'mo-3', 'time': 300.0, 'category': 'positive', 'title': 'Later', 'finding': 'h',
                           'evidence': {'time': 300.0, 'window': {'t0': 296.0, 't1': 304.0}}}}}

    def test_every_moment_in_the_clip_without_a_list(self):
        out = ds.moment_payloads({'A': self.REPORT, 'B': None}, 95.0, 200.0, {})
        self.assertEqual([m['id'] for m in out], ['mo-1', 'mo-2'])
        self.assertEqual(out[0]['window'], {'t0': 96.0, 't1': 104.0, 'key': 100.0})
        self.assertEqual(out[0]['seek'], 100.02)
        self.assertTrue(out[0]['featured'])
        self.assertEqual(out[1]['window']['t0'], 95.0, 'the lead-up starts inside the clip')
        self.assertAlmostEqual(out[1]['seek'], 2525.5/25)

    def test_the_lists_of_polish_json(self):
        out = ds.moment_payloads({'A': self.REPORT}, 95.0, 400.0, {'moments': {'A': ['mo-1']}, 'more': {'A': ['mo-3']}})
        self.assertEqual([(m['id'], m['more']) for m in out], [('mo-1', False), ('mo-3', True)])


class Files(unittest.TestCase):
    def test_data_as_a_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'x.js'
            ds.script(path, 'pro/clip', {'html': '<b>a</b></script><p>'})
            text = path.read_text(encoding='utf-8')
            prefix = 'window.PITCHIQ_STATIC=window.PITCHIQ_STATIC||{};window.PITCHIQ_STATIC["pro/clip"]='
            self.assertTrue(text.startswith(prefix))
            self.assertNotIn('</script>', text, 'a snapshot cannot end the script')
            body = text[len(prefix):].rstrip().rstrip(';')
            self.assertEqual(json.loads(body), {'html': '<b>a</b></script><p>'})

    def test_the_board_takes_the_page_team_names(self):
        src = ds.patched_tactical()
        self.assertIn('PITCHIQ_TEAM_NAMES', src)
        self.assertIn('${teamName(ends.left)} goal', src)
        self.assertNotIn('`Team ${ends.left} goal`', src)

    def test_one_player_per_slot(self):
        # the people of one slot over the match are one player of the analytics; a person without a slot is none
        snap = {'people': {'people': {'A-P1': {'display': 'A-02?', 'slot': 1, 'team': 'A', 'fragments': ['f1', 'f2']},
                                      'A-P2': {'display': 'A-02', 'slot': 1, 'team': 'A', 'fragments': ['f3']},
                                      'A-P3': {'display': 'A-?', 'slot': None, 'team': 'A', 'fragments': ['f4']},
                                      'B-P1': {'display': 'GK-B', 'slot': 0, 'team': 'B', 'keeper': True, 'fragments': ['f5']}}}}
        slot_of, entries = ds.slot_people(snap)
        self.assertEqual(slot_of, {'A-P1': 'A-02', 'A-P2': 'A-02', 'B-P1': 'GK-B'})
        self.assertEqual(sorted(entries), ['A-02', 'GK-B'])
        self.assertEqual(entries['A-02']['fragments'], 3)
        self.assertEqual(entries['GK-B']['role'], 'GOALKEEPER')

    def test_answers_on_the_video_clock(self):
        answer = {'range': {'t0': 5335.0, 't1': 5920.0, 'segment': [15.0, 6004.0]}, 'player': {'id': 'A-02', 'display': 'A-02'},
                  'trail': {'segments': [{'t': [5340.0, 5341.0]}], 'start': {'t': 5340.0, 'x': .5}, 'breaks': 3},
                  'formation': {'periods': [{'t0': 5300.0, 't1': 5400.0, 'clipped': [5335.0, 5400.0], 'label': '4-4-2'}]},
                  'coverage': {'low': True, 'samples': 12}}
        out = ds.shift_times(answer, 5335.0)
        self.assertEqual(out['range'], {'t0': 0.0, 't1': 585.0, 'segment': [-5320.0, 669.0]})
        self.assertEqual(out['trail']['segments'][0]['t'], [5.0, 6.0])
        self.assertEqual(out['trail']['start'], {'t': 5.0, 'x': .5})
        self.assertEqual(out['formation']['periods'][0]['clipped'], [0.0, 65.0])
        self.assertEqual(out['coverage'], {'low': True, 'samples': 12}, 'what is not a time is left as it is')
        self.assertEqual(out['trail']['breaks'], 3)

    def test_compact_answer(self):
        answer = {'player': {'id': 'A-02'}, 'heatmap': {'grid': [[0.0, 2.0], [4.0, 1.0]], 'max': 4.0, 'cell': 1},
                  'trail': {'segments': [{'t': [0.0, 0.1, 0.2, 1.0, 1.1, 2.0], 'x': [.1] * 6, 'y': [.2] * 6}],
                            'breaks': [{'from': 1.0, 'to': 2.0}, {'from': 3.0, 'to': 4.0}], 'metres': 10.0},
                  'averages': [{'id': 'A-02'}]}
        out = ds.compact_answer(answer, 1.0)
        self.assertEqual(out['heatmap']['q'], [[0, 500], [1000, 250]])
        self.assertNotIn('grid', out['heatmap'])
        self.assertEqual(out['trail']['segments'][0]['t'], [0.0, 1.0, 2.0], 'one sample a second, the last kept')
        self.assertEqual(out['trail']['segments'][0]['x'], [100, 100, 100])
        self.assertEqual(out['trail']['breaks'], 2, 'the gaps are counted, not listed')
        self.assertNotIn('averages', out)

    def test_the_field_outline_is_the_grass_cut_by_the_lines(self):
        # the grass below the boards out to the frame's edges; the far touchline a little below the boards' edge and a
        # near touchline above the frame's bottom cut it; a stale (long carried) line does not
        grass = [[0.0, .2], [1.0, .2], [1.0, 1.0], [0.0, 1.0]]
        pitch = {'grass': grass, 'lines': [{'side': 'far', 'a': [0.0, .25], 'b': [1.0, .25], 'age': 0.0},
                                           {'side': 'near', 'a': [0.0, .9], 'b': [1.0, .9], 'age': 0.0},
                                           {'side': 'right', 'a': [.8, .2], 'b': [.8, 1.0], 'age': 5.0}]}
        poly = ds.field_outline(pitch)
        ys = sorted({round(y, 3) for _, y in poly})
        self.assertEqual(ys, [.25, .9])
        self.assertEqual(max(x for x, _ in poly), 1.0, 'the stale goal line is not used')
        # a goal line given explicitly (held through a short miss) cuts the side beyond it
        poly = ds.field_outline(pitch, [{'side': 'right', 'a': [.8, .2], 'b': [.8, 1.0]}])
        self.assertAlmostEqual(max(x for x, _ in poly), .8)
        self.assertIsNone(ds.field_outline({'grass': [], 'lines': []}))

    def test_the_field_outline_in_the_clip_data_holds_a_missed_line(self):
        # polish 'fieldOutline': the outline is the grass cut by the lines, drawn as the detector's own; a line missed
        # once is still used, so the outline does not flicker
        far = {'side': 'far', 'a': [0.0, .3], 'b': [1.0, .3], 'age': 0.0}
        def measured(lines):
            return {'reliable': True, 'source': 'model', 'level': 'MEDIUM', 'polygon': [[0, .5], [1, 0], [1, 1]],
                    'grass': [[0.0, .2], [1.0, .2], [1.0, 1.0], [0.0, 1.0]], 'lines': lines}
        v = view([0.0, .04, .08])
        for f, lines in zip(v['frames'], ([far], [], [])):
            f['pitch'] = measured(lines)
        data = ds.clip_data([(v, 0.0, .08, True)], INDEX, 0.0, .08, {'fieldOutline': 'grass'})
        self.assertEqual([o[1:3] for o in data['pg']], [['o', 'H']]*3)
        tops = [min(o[3][1::2]) for o in data['pg']]
        self.assertEqual(tops, [300, 300, 300], 'the far line is held through the two misses')
        plain = ds.clip_data([(v, 0.0, .08, True)], INDEX, 0.0, .08, {})
        self.assertEqual(plain['pg'][0][1:3], ['m', 'M'], 'without the polish the outline is the one the run made')

    def test_the_2d_from_corrected_camera_fits(self):
        # a camera fit of 10 px per metre: a foot point at pixel (525, 340) is the centre spot; a goalkeeper 52 m from
        # the goal his team defends is someone else and is left out; the 2D, the footprint and the flags follow the fits
        import numpy as np
        W, H = 1920, 1080
        fit = np.diag([10.0, 10.0, 1.0]).ravel()
        homs = np.array([fit, fit, [np.nan]*9])

        def row(person, fx, fy):
            w, h = .01, .05
            return [person, ds.q(fx/W - w/2), ds.q(fy/H - h), ds.q(w), ds.q(h), ds.STATE['confirmed']]
        data = {'t': [0, 40, 80], 'people': [{'id': 'A-P1', 'display': 'A-01', 'team': 'A', 'role': 'PLAYER'},
                                              {'id': 'B-P9', 'display': 'GK-B', 'team': 'B', 'role': 'GOALKEEPER'}],
                'p': [row(0, 525, 340) + row(1, 525, 340), row(0, 525, 340) + row(1, 1000, 340), row(0, 525, 340)],
                'b': [[1, ds.q(525/W), ds.q(340/H), 10, 90, -1, -1, 0], 0, 0], 'v': [0, 0, 0], 'cal': '000',
                'stab': {'method': 'run', 'ids': {}, 'anonymous': {}}}
        out = ds.reregister(data, homs, W, H, {'left': 'A', 'right': 'B'}, smooth=0)
        self.assertEqual(out['cal'], '110')
        self.assertTrue(out['v'][0] and out['v'][2] == 0)
        near = lambda got, want: self.assertTrue(all(abs(g - w) <= 2 for g, w in zip(got, want)) and len(got) == len(want), (got, want))
        near(out['b'][0][5:7], [500, 500])       # the ball at the centre spot (thousandths, rounded inputs)
        player = out['stab']['ids']['A-P1']
        self.assertEqual([(r[0], r[1]) for r in player['runs']], [(0, 'OO')], 'seen where it stands; no fit, no position')
        near(player['runs'][0][2] + player['runs'][0][3], [500, 500, 500, 500])
        keeper = out['stab']['ids']['B-P9']
        self.assertEqual([(r[0], r[1]) for r in keeper['runs']], [(1, 'O')], 'the keeper only where he is near his goal')
        near(keeper['runs'][0][2] + keeper['runs'][0][3], [952, 500])
        positions = ds.clip_positions(out, 10.0)
        self.assertEqual(sorted(positions), ['A-P1', 'B-P9'])
        self.assertEqual(list(positions['A-P1'][0]), [10.0, 10.04])

    def test_the_pitch_outline_from_a_camera_fit(self):
        # 10 px per metre: the 105 x 68 m pitch is the frame's top-left 1050 x 680 pixels; a fit that shows the pitch
        # larger than the frame is cut at the frame's edges (a margin beyond them)
        import numpy as np
        from soccer import field
        poly = ds.fit_outline(np.diag([10.0, 10.0, 1.0]), field.PitchSize(), 1920, 1080)
        xs, ys = [x for x, _ in poly], [y for _, y in poly]
        self.assertAlmostEqual(min(xs), 0.0, places=3)
        self.assertAlmostEqual(max(xs), 1050/1920, places=3)
        self.assertAlmostEqual(max(ys), 680/1080, places=3)
        self.assertLessEqual(len(poly), 6, 'simplified')
        big = ds.fit_outline(np.diag([40.0, 40.0, 1.0]), field.PitchSize(), 1920, 1080)
        self.assertAlmostEqual(max(x for x, _ in big), 1.02, places=3)
        self.assertAlmostEqual(max(y for _, y in big), 1.02, places=3)

    def test_the_goal_replays_of_the_clip(self):
        # one replay per goal (the scorer's and the conceder's report carry the same review), its key moments in time
        # order without the removed ones; a goal outside the clip or without a ready review gives none
        def goal(gid, t, state='ready'):
            return {'id': gid, 't': t, 'team': 'B', 'review': {
                'state': state, 'window': {'t0': t - 20, 't1': t + 2, 'end': t},
                'replayConfiguration': {'start': t - 20, 'end': t + 2, 'goal': t + .5},
                'summary': {'developed': 'Team B scored.'},
                'keyMoments': [{'id': 'k2', 't': t - 1, 'popup': {'title': 'The finish', 'tone': 'good', 'category': 'Good technical action'},
                                'annotation': {'videoOverlay': {'elements': []}, 'window': {'t0': t - 3, 't1': t}}},
                               {'id': 'k1', 't': t - 8, 'popup': {'title': 'Ball won', 'tone': 'good'}},
                               {'id': 'k0', 't': t - 9, 'removed': True}]}}
        reports = {'A': {'goals': {'conceded': [goal('goal-100', 100.0)]}},
                   'B': {'goals': {'scored': [goal('goal-100', 100.0), goal('goal-900', 900.0), goal('goal-150', 150.0, 'building')]}}}
        out = ds.goal_replays(reports, 50.0, 200.0)
        self.assertEqual([g['id'] for g in out], ['goal-100'])
        g = out[0]
        self.assertEqual((g['start'], g['end'], g['goal']), (80.0, 102.0, 100.5))
        self.assertEqual([m['id'] for m in g['moments']], ['k1', 'k2'])
        self.assertEqual(g['moments'][1]['title'], 'The finish')
        self.assertEqual(g['moments'][1]['window'], {'t0': 97.0, 't1': 100.0})
        self.assertEqual(g['developed'], 'Team B scored.')

    def test_corrected_tracks(self):
        import numpy as np

        class Samples:
            length, width, cap, fps = 105.0, 68.0, .5, 25.0
            people = {'A-02': {'id': 'A-02'}, 'B-01': {'id': 'B-01'}}
            tracks = {'A-02': 'the run positions'}
        t = np.array([10.08, 10.0, 10.04])
        positions = {'A-P1': (t, np.array([.52, .5, .51]), np.full(3, .5)), 'A-P2': (np.array([10.0]), np.array([.9]), np.array([.9])),
                     'A-P7': (t, t*0, t*0)}
        out = ds.corrected_tracks(Samples(), positions, keep=lambda times: times < 10.07, key_of={'A-P1': 'A-02', 'A-P2': 'A-02'}.get)
        self.assertEqual(sorted(out.tracks), ['A-02'], 'a person without a slot gives none')
        tr = out.tracks['A-02']
        self.assertEqual(list(tr['t']), [10.0, 10.04], 'in time order, one sample a time, the left-out times out')
        self.assertEqual(list(tr['rawX']), [.5, .51])


if __name__ == '__main__':
    unittest.main()
