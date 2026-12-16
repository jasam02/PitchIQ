"""The broadcast look of the annotations (coaching.js, Dec 2): rings on the pitch through the frame's homography, the
partial ring without a key, the grass key that cuts the people out of the ground layer, the foot contact, ribbons and
their dashes, the labels' placement, the smoothing of the people followed, the coach's style, the pill budget, and the
space a run attacked drawn as an area on the pitch (Dec 15). coaching.js runs in node (skipped without node) on synthetic
geometry and pictures; no server, no video."""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which('node')

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const round = (x) => typeof x === 'number' ? Math.round(x * 100) / 100 : typeof x === 'string' ? x : null;
function recorder(log) {
  return new Proxy({}, {get: (o, k) => k in o ? o[k] : k === 'measureText' ? (s) => ({width: String(s).length * 6}) : (...a) => { log.push([k, ...a.map(round)]); },
                        set: (o, k, v) => { o[k] = v; log.push(['set', k, typeof v === 'string' ? v : round(v)]); return true; }});
}
const store = {};
const sandbox = {console, Map, Set, JSON, Math, Uint8Array, devicePixelRatio: 1,
                 localStorage: {getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }},
                 document: {createElement: () => ({getContext: () => null}), createElementNS: () => ({setAttribute() {}, append() {}})}};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(input.file, 'utf8'), sandbox);
const C = sandbox.Coaching, out = {};
// a camera 30 m from the touchline, 12 m up, looking at the pitch: pitch metres -> 1920 x 1080 pixels (z = 0 plane)
function camera() {
  const f = 1400, cx = 960, cy = 540, pos = [52.5, -30, 12], tilt = Math.atan2(12, 64);
  // rows of R: x right along the touchline, y down, z forward (into the pitch)
  const ct = Math.cos(tilt), st = Math.sin(tilt), R = [[1, 0, 0], [0, -st, -ct], [0, ct, -st]];
  // a pitch point (X, Y, 0) -> camera: R (P - pos); pixel = K [R | -R pos]
  const t = R.map(r => -(r[0] * pos[0] + r[1] * pos[1] + r[2] * pos[2]));
  const H = [[f * R[0][0] + cx * R[2][0], f * R[0][1] + cx * R[2][1], f * t[0] + cx * t[2]],
             [f * R[1][0] + cy * R[2][0], f * R[1][1] + cy * R[2][1], f * t[1] + cy * t[2]],
             [R[2][0], R[2][1], t[2]]];
  return [].concat(...H);
}
const H = camera(), G = C.groundOf(H, 1, 1);
const px = (X, Y) => { const p = G.project(X, Y); return [p[0], p[1]]; };
for (const job of input.jobs) {
  if (job === 'ring') {
    const near = px(52.5, 10), far = px(52.5, 50);
    const box = (p, hM) => { const s = Math.hypot(px(52.5 + .5, p.Y)[0] - px(52.5 - .5, p.Y)[0], 0); return [p.x - .3 * s, p.y - hM * s, .6 * s, hM * s]; };
    const nb = box({x: near[0], y: near[1], Y: 10}, 1.8), fb = box({x: far[0], y: far[1], Y: 50}, 1.8);
    const rn = C.ringGeometry(near, nb, G, .85, 16), rf = C.ringGeometry(far, fb, G, .85, 16);
    const bad = C.ringGeometry(near, [nb[0], nb[1] + nb[3] * .7, nb[2], nb[3] * .3], G, .85, 16);   // a box far smaller than the homography says
    const none = C.ringGeometry(near, nb, null, .85, 16);
    const back = rn.pts.filter(p => p[1] < rn.cy), front = rn.pts.filter(p => p[1] >= rn.cy);
    out.ring = {near: {ground: rn.ground, rx: round(rn.rx), ry: round(rn.ry), aspect: round(rn.ry / rn.rx), boxW: round(nb[2])},
                far: {ground: rf.ground, rx: round(rf.rx), aspect: round(rf.ry / rf.rx)},
                backDepth: round(Math.max(...back.map(p => rn.cy - p[1]))), frontDepth: round(Math.max(...front.map(p => p[1] - rn.cy))),
                bad: {ground: bad.ground, aspect: round(bad.ry / bad.rx)}, none: {ground: none.ground, aspect: round(none.ry / none.rx)}};
    const runs = C.ringRuns(rn, nb[2] * .42);
    out.runs = {n: runs.length, frontPts: runs.filter(r => !r.back).reduce((a, r) => a + r.pts.length, 0),
                backInGap: runs.filter(r => r.back).some(r => r.pts.some(p => p[1] < rn.cy - .5 && Math.abs(p[0] - rn.cx) < nb[2] * .42 - .5)),
                backPts: runs.filter(r => r.back).reduce((a, r) => a + r.pts.length, 0)};
  }
  if (job === 'mask') {
    // 40 x 30 picture: grass (60, 140, 50) with a stripe (75, 155, 65), a white-kit 'player' in columns 16..23, rows 4..26,
    // black boots in rows 24..26; the box is columns 15..24, rows 3..27
    const W = 40, Hh = 30, data = new Uint8Array(W * Hh * 4);
    for (let y = 0; y < Hh; y++) for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4, stripe = x > 30;
      let c = stripe ? [75, 155, 65] : [60, 140, 50];
      if (x >= 16 && x < 24 && y >= 4 && y < 24) c = [235, 238, 236];
      if (x >= 17 && x < 23 && y >= 24 && y < 27) c = [18, 18, 20];
      data[i] = c[0]; data[i + 1] = c[1]; data[i + 2] = c[2]; data[i + 3] = 255;
    }
    const outA = new Uint8Array(W * Hh * 4);
    const ok = C.personMask(data, W, 12, 2, 28, 29, 15, 25, 28, outA);
    const at = (x, y) => outA[(y * W + x) * 4 + 3] === 255;
    let person = 0, grass = 0;
    for (let y = 2; y < 29; y++) for (let x = 12; x < 28; x++) { if (at(x, y)) person++; }
    for (let y = 2; y < 29; y++) for (let x = 12; x < 28; x++) { const inBody = x >= 15 && x <= 24 && y >= 3 && y <= 27; if (at(x, y) && !inBody) grass++; }
    // a grey artificial surface: nothing green to key against
    const grey = new Uint8Array(W * Hh * 4).map((v, i) => i % 4 === 3 ? 255 : 120);
    out.mask = {ok, body: at(20, 10), boot: at(20, 25), edge: at(15, 10), grassFar: at(13, 20), outside: grass, person,
                grey: C.personMask(grey, W, 12, 2, 28, 29, 15, 25, 28, new Uint8Array(W * Hh * 4))};
  }
  if (job === 'feet') {
    // a 40 x 60 copy: grass with a white-kit player whose boots end at row 40; his box runs 6 rows lower (to row 46)
    const W = 40, Hh = 60, data = new Uint8Array(W * Hh * 4);
    for (let y = 0; y < Hh; y++) for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4, body = x >= 15 && x < 25 && y >= 6 && y < 41;
      const c = body ? (y >= 37 ? [20, 20, 22] : [235, 238, 236]) : [60, 140, 50];
      data[i] = c[0]; data[i + 1] = c[1]; data[i + 2] = c[2]; data[i + 3] = 255;
    }
    const frame = {sig: 'f1', x0: 0, y0: 0, x1: W, y1: Hh, sx: 1, sy: 1, W, H: Hh, data}, st = new Map(), box = [14, 6, 12, 40];
    const y1 = C.footOf(frame, 'A-01', box, st), y2 = C.footOf(frame, 'A-01', box, st);
    out.feet = {foot: round(y1), again: round(y2), boxBottom: box[1] + box[3], none: C.footOf(null, 'A-01', box, st)};
  }
  if (job === 'labels') {
    const items = [{key: 'a', size: [60, 20], box: [100, 100, 20, 50]}, {key: 'b', size: [60, 20], box: [104, 104, 20, 50]}];
    const st = new Map();
    C.placeLabels(items, {obstacles: [], bounds: [0, 0, 400, 300], state: st, gap: 6});
    const r = items.map(i => i.rect), ov = Math.max(0, Math.min(r[0][0] + 60, r[1][0] + 60) - Math.max(r[0][0], r[1][0])) * Math.max(0, Math.min(r[0][1] + 20, r[1][1] + 20) - Math.max(r[0][1], r[1][1]));
    // the next frame: the player moved 2 px; an obstacle now touches the chosen spot a little: the spot is kept
    const again = [{key: 'a', size: [60, 20], box: [102, 100, 20, 50]}];
    C.placeLabels(again, {obstacles: [[again[0].box[0] - 20, 90, 10, 6, 1]], bounds: [0, 0, 400, 300], state: st, gap: 6});
    out.labels = {overlap: ov, aAbove: r[0][1] + 20 <= 100, kept: st.get('a') === 0 && again[0].rect[1] + 20 <= 100};
  }
  if (job === 'smooth') {
    const frames = [];
    for (let k = 0; k < 30; k++) {
      const jitter = (k % 2 ? 1 : -1) * .004;                 // +-0.4% of the picture's width every other frame
      const people = k === 15 ? [] : [{id: 'A-01', box: [.3 + k * .002 + jitter, .4, .02, .08]}];   // a detection dropped at frame 15
      if (k >= 20) people.push({id: 'A-02', box: [.6, .4, .02, .08]});
      frames.push({people});
    }
    const xs = [];
    for (let k = 3; k < 27; k++) { const b = C.smoothPeople(frames, k, ['A-01'], 3).get('A-01'); xs.push(b ? b[0] + b[2] / 2 : null); }
    const raw = frames.slice(3, 27).map(f => { const p = f.people.find(q => q.id === 'A-01'); return p ? p.box[0] + p.box[2] / 2 : null; });
    const jerk = a => { let m = 0; for (let k = 2; k < a.length; k++) if (a[k] !== null && a[k - 1] !== null && a[k - 2] !== null) m = Math.max(m, Math.abs(a[k] - 2 * a[k - 1] + a[k - 2])); return m; };
    out.smooth = {rawJerk: round(jerk(raw) * 1920), smoothJerk: round(jerk(xs) * 1920), gapFilled: xs[15 - 3] !== null,
                  notYet: C.smoothPeople(frames, 17, ['A-02'], 3).has('A-02'), there: C.smoothPeople(frames, 21, ['A-02'], 3).has('A-02')};
  }
  if (job === 'style') {
    const seen = [];
    const off = C.onAnnotationStyle((s) => seen.push(s.opacity));
    const a = C.setAnnotationStyle({opacity: 5, thickness: .1, scale: 9, labels: false, bogus: 1});
    const stored = JSON.parse(store['pitchiq.annotationStyle.v1']);
    const b = C.setAnnotationStyle(null);
    off();
    C.setAnnotationStyle({opacity: .5});
    out.style = {clamped: [a.opacity, a.thickness, a.scale, a.labels, 'bogus' in a], stored: stored.opacity, reset: [b.opacity, b.labels, b.cleanView, b.occlusion],
                 heard: seen, defaults: Object.keys(C.STYLE_DEFAULTS).sort()};
    C.setAnnotationStyle(null);
  }
  if (job === 'path') {
    // a 30 m run across the pitch, from near the camera to far from it, drawn as a ribbon on the pitch
    const q = [px(30, 5), px(40, 20), px(50, 35)], log = [], pen = {poly: (pts, s) => log.push({pts, s}), circle() {}, ellipse() {}, rect() {}, text() {}, round() {}};
    C.telePath(pen, q, {colour: '#5ef2c8', width: 2.3, head: true}, {u: 1, t: 1, a: 1, G});
    const ribbons = log.filter(e => e.s.fill === '#5ef2c8' && e.pts.length > 6), head = log.filter(e => e.s.fill === '#5ef2c8' && e.pts.length === 4);
    const width = (poly, i) => { const n = poly.length / 2; return Math.hypot(poly[i][0] - poly[poly.length - 1 - i][0], poly[i][1] - poly[poly.length - 1 - i][1]); };
    const r0 = ribbons[0] ? ribbons[0].pts : [];
    const dlog = [], dpen = {poly: (pts, s) => dlog.push({pts, s})};
    C.telePath(dpen, q, {colour: '#7dffb0', width: 2.3, dash: true}, {u: 1, t: 1, a: 1, G});
    const slog = [], spen = {poly: (pts, s) => slog.push({pts, s})};
    C.telePath(spen, [[500, 500], [510, 502]], {colour: '#7dffb0', head: true}, {u: 1, t: 1, a: 1});
    out.path = {ribbons: ribbons.length, heads: head.length, nearWidth: round(width(r0, 1)), farWidth: round(width(r0, Math.floor(r0.length / 2) - 2)),
                dashes: dlog.filter(e => e.s.fill === '#7dffb0').length, short: slog.length};
  }
  if (job === 'pills') {
    // four people named at once over the video: the reviewed player and three involved: at most TELE.pills names, the
    // reviewed one first and readable ('Player 3'), never the raw label
    const els = [{type: 'focus', id: 'A-03', x: 500, y: 600, box: [490, 520, 20, 80], tone: 'review'}];
    for (const [k, x] of [[4, 560], [5, 700], [6, 900]]) els.push({type: 'player', id: `B-0${k}`, x, y: 600, box: [x - 10, 520, 20, 80], kind: 'O', emphasis: true});
    els.push({type: 'focus', id: 'A-08', x: 1500, y: 600, box: [1490, 520, 20, 80], tone: 'strength', secondary: true});   // a second reviewed player, far away
    const log = [];
    C.drawVideo(recorder(log), {width: 1920, height: 1080, tier: 'world', elements: els}, 1920, 1080, {A: '#b98cff', B: '#f6b564'},
                new Map([['A-03', 'A-03'], ['A-08', 'A-08'], ['B-04', 'B-04'], ['B-05', 'B-05'], ['B-06', 'B-06']]));
    const texts = log.filter(c => c[0] === 'fillText').map(c => c[1]);
    out.pills = {texts, raw: texts.some(t => /^[AB]-0\d$/.test(t))};
  }
  if (job === 'space') {
    // the space a run attacked, over the video: a 12 x 10 m area in front of the camera (pitch metres 46..58 x 14..24)
    const c = '#5ef2c8', M = [[46, 14], [58, 14], [58, 24], [46, 24]], q = M.map(p => px(p[0], p[1])), frameArea = 1920 * 1080;
    const draw = (pts, o) => {
      const log = [], pen = {poly: (p, s) => log.push({pts: p, s})};
      const edge = C.teleSpace(pen, pts, c, Object.assign({u: 1, t: 1, a: 1, frameArea}, o));
      const fills = log.filter(e => e.s.fill === c);
      return {log, edge, bands: fills.filter(e => e.s.hole), inner: fills.filter(e => !e.s.hole), strokes: log.filter(e => e.s.stroke)};
    };
    const metres = pts => pts.map(p => G.ground(p[0], p[1]));
    const bbox = pts => [Math.min(...pts.map(p => p[0])), Math.min(...pts.map(p => p[1])), Math.max(...pts.map(p => p[0])), Math.max(...pts.map(p => p[1]))].map(round);
    const cut = (pts, corners) => corners.map(k => round(Math.min(...pts.map(p => Math.hypot(p[0] - k[0], p[1] - k[1])))));
    const area = pts => { let s = 0; for (let i = 0; i < pts.length; i++) { const a = pts[i], b = pts[(i + 1) % pts.length]; s += a[0] * b[1] - b[0] * a[1]; } return Math.abs(s) / 2; };
    const a = draw(q, {G, grow: 1}), g = metres(a.edge), last = a.inner[0];
    const nested = a.bands.length > 0 && !!last && a.bands[0].pts === a.edge && a.bands.every((b, i) => b.s.hole === (i + 1 < a.bands.length ? a.bands[i + 1].pts : last.pts));
    const e = draw(q, {G, grow: 1, exposed: true}), big = draw(q, {G, grow: 1, frameArea: area(a.edge) / .1}), z = draw(q, {G, grow: 0});
    const pq = [[400, 700], [700, 700], [700, 900], [400, 900]], p = draw(pq, {});
    const hq = [[400, 100], [700, 100], [700, 900], [400, 900]], h = draw(hq, {G});   // its top above the horizon (row 277)
    const lq = [[400, 400], [800, 400], [800, 500], [550, 500], [550, 700], [400, 700]], l = draw(lq, {frameArea: 0});
    const sq = [0, 2, 4, 1, 3].map(k => [600 + 150 * Math.cos(2 * Math.PI * k / 5 - Math.PI / 2), 500 + 150 * Math.sin(2 * Math.PI * k / 5 - Math.PI / 2)]);
    const st = draw(sq, {frameArea: 0});   // a five-pointed star: every corner turns the same way, but it goes round twice
    const none = [draw([[1, 1], [200, 200]], {}), draw([[100, 100], [200, 200], [300, 300]], {}), draw([[NaN, 1], [2, 2], [300, 4]], {})];
    const video = els => { const log = []; C.drawVideo(recorder(log), {width: 1920, height: 1080, tier: 'world', elements: els}, 1920, 1080, {A: '#b98cff', B: '#f6b564'}, new Map(), {H}); return log; };
    const evenodd = log => log.filter(k => k[0] === 'fill' && k[1] === 'evenodd').length;
    const vs = video([{type: 'channel', semantic: 'space', polygon: q}]), vz = video([{type: 'zone', polygon: q}]);
    out.space = {inside: g.every(m => m[0] > 45.98 && m[0] < 58.02 && m[1] > 13.98 && m[1] < 24.02), box: bbox(g), cutM: cut(g, M), cutPx: cut(a.edge, q),
                 bands: a.bands.length, alphas: a.bands.map(b => b.s.fillOpacity), inner: a.inner.map(b => b.s.fillOpacity), nested,
                 innerBox: last ? bbox(metres(last.pts)) : null,
                 strokes: a.strokes.map(k => ({stroke: k.s.stroke, alpha: round(k.s.strokeOpacity), width: round(k.s.width), dash: !!k.s.dash, glow: round(k.s.glow || 0), edge: k.pts === a.edge})),
                 exposed: round(e.bands[0].s.fillOpacity / a.bands[0].s.fillOpacity), exposedEdge: round(e.strokes[1].s.strokeOpacity),
                 large: round(big.bands[0].s.fillOpacity / a.bands[0].s.fillOpacity), grown0: bbox(metres(z.edge)),
                 pxBox: bbox(p.edge), pxCut: cut(p.edge, pq), pxBands: p.bands.length,
                 horizonBox: h.edge ? bbox(h.edge) : null, horizonCut: h.edge ? cut(h.edge, hq) : null,
                 lShape: {fills: l.inner.length, holes: l.bands.length, alpha: l.inner[0] ? round(l.inner[0].s.fillOpacity) : null, strokes: l.strokes.length, edgePts: l.edge ? l.edge.length : 0},
                 star: {fills: st.inner.length, holes: st.bands.length, alpha: st.inner[0] ? round(st.inner[0].s.fillOpacity) : null},
                 none: none.map(d => [d.edge, d.log.length]),
                 video: {evenodd: evenodd(vs), zoneEvenodd: evenodd(vz), zoneFills: vz.filter(k => k[0] === 'fill').length}};
  }
}
process.stdout.write(JSON.stringify(out));
"""


def run(*jobs):
    done = subprocess.run([NODE, '-e', HARNESS], input=json.dumps({'file': os.path.join(ROOT, 'coaching.js'), 'jobs': list(jobs)}),
                          capture_output=True, text=True, encoding='utf-8', timeout=120)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, 'needs node to run the page scripts')
class Telestration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.out = run('ring', 'mask', 'feet', 'labels', 'smooth', 'style', 'path', 'pills', 'space')

    def test_a_ring_lies_on_the_pitch(self):
        r = self.out['ring']
        self.assertTrue(r['near']['ground'], 'through the homography when it agrees with the box')
        self.assertLess(r['near']['aspect'], .7, 'flattened by the camera angle')
        self.assertGreater(r['near']['aspect'], .1)
        self.assertLess(r['far']['rx'], r['near']['rx'], 'smaller far from the camera')
        self.assertLess(r['far']['aspect'], r['near']['aspect'], 'flatter far from the camera')
        self.assertLess(r['backDepth'], r['frontDepth'], 'the far half is compressed: perspective, not an ellipse')
        self.assertGreater(r['near']['rx'], r['near']['boxW'], 'wider than the player standing in it')

    def test_a_ring_the_homography_cannot_support_is_an_ellipse_sized_by_the_box(self):
        r = self.out['ring']
        self.assertFalse(r['bad']['ground'], 'a box far smaller than the homography says: not the homography')
        self.assertFalse(r['none']['ground'], 'no homography')
        self.assertEqual(r['none']['aspect'], .3)

    def test_without_a_key_the_back_of_the_ring_stays_open_where_the_body_stands(self):
        runs = self.out['runs']
        self.assertGreaterEqual(runs['n'], 2)
        self.assertFalse(runs['backInGap'], 'no back point inside the body\'s width')
        self.assertGreater(runs['backPts'], 0, 'the back is drawn beside the body')
        self.assertGreater(runs['frontPts'], runs['backPts'], 'the front is whole')

    def test_the_grass_key(self):
        m = self.out['mask']
        self.assertTrue(m['ok'])
        self.assertTrue(m['body'] and m['boot'], 'the kit and the black boots are the player\'s')
        self.assertTrue(m['edge'], 'one pixel wider than the body: no green fringe')
        self.assertFalse(m['grassFar'], 'the grass beside him is not')
        self.assertLessEqual(m['outside'], 0, 'nothing outside the body (and its one-pixel edge) is cut')
        self.assertFalse(m['grey'], 'a surface that is not green cannot be keyed (the band fallback is used)')

    def test_the_ring_is_centred_where_the_feet_meet_the_grass(self):
        f = self.out['feet']
        self.assertEqual(f['boxBottom'], 46)
        self.assertAlmostEqual(f['foot'], 41, delta=1, msg='the boots end at row 40: the ring is centred there, not 6 rows lower at the box bottom')
        self.assertEqual(f['again'], f['foot'], 'the same frame drawn again: the same place (no creep while the key frame animates)')
        self.assertIsNone(f['none'], 'no copy of the picture: the box bottom is used')

    def test_labels_do_not_overlap_and_stay_where_they_were(self):
        lab = self.out['labels']
        self.assertEqual(lab['overlap'], 0)
        self.assertTrue(lab['aAbove'], 'the first above its player')
        self.assertTrue(lab['kept'], 'kept from frame to frame unless another spot is clearly better')

    def test_the_people_followed_are_smoothed(self):
        s = self.out['smooth']
        self.assertGreater(s['rawJerk'], 10, 'the synthetic detector jitters (px of a 1920 px picture)')
        self.assertLess(s['smoothJerk'], s['rawJerk'] / 4, 'the ring does not')
        self.assertTrue(s['gapFilled'], 'a dropped detection is bridged')
        self.assertFalse(s['notYet'], 'a player who is not there yet is not drawn')
        self.assertTrue(s['there'])

    def test_the_coach_style(self):
        st = self.out['style']
        self.assertEqual(st['clamped'], [1, .5, 1.6, False, False], 'clamped to the ranges; unknown settings dropped')
        self.assertEqual(st['stored'], 1, 'kept in this browser')
        self.assertEqual(st['reset'], [1, True, True, True], 'Reset: the defaults (labels on, clean view, drawn behind the players)')
        self.assertEqual(st['heard'], [1, 1], 'every change is heard (the page redraws)')
        self.assertEqual(st['defaults'], sorted(['opacity', 'thickness', 'scale', 'labels', 'measures', 'lines', 'areas', 'support', 'cleanView', 'occlusion']))

    def test_a_line_is_a_ribbon_on_the_pitch(self):
        p = self.out['path']
        self.assertEqual((p['ribbons'], p['heads']), (1, 1), 'one solid ribbon and its head')
        self.assertLess(p['farWidth'], p['nearWidth'], 'narrower far from the camera')
        self.assertGreater(p['dashes'], 3, 'a suggestion is dashed: separate pieces')
        self.assertEqual(p['short'], 0, 'a movement shorter than two arrowheads is not drawn')

    def test_at_most_three_readable_names(self):
        p = self.out['pills']
        names = [t for t in p['texts'] if t.startswith('Player')]
        self.assertEqual(len(names), 3, 'TELE.pills')
        self.assertEqual(names[:2], ['Player 3', 'Player 8'], 'the reviewed player, then the second reviewed player (however far)')
        self.assertEqual(names[2], 'Player 4', 'then the involved player nearest to the reviewed one')
        self.assertNotIn('Player 5', names, 'the others are left unnamed')
        self.assertFalse(p['raw'], 'never a raw label')

    # the space a run attacked (a 'channel' over the video), Dec 15: an area on the pitch, no longer a blocky octagon

    def test_the_space_lies_on_the_pitch_with_its_corners_rounded_in_metres(self):
        s = self.out['space']
        self.assertTrue(s['inside'], 'the outline, taken back to the pitch, stays inside the area')
        for got, want in zip(s['box'], [46, 14, 58, 24]):
            self.assertAlmostEqual(got, want, delta=.03, msg='and still reaches its four sides: only the corners are rounded')
        for cut in s['cutM']:
            self.assertAlmostEqual(cut, 3 * (2 ** .5 - 1), delta=.02, msg='every corner the same 3 m circle on the pitch (30% of its 10 m side)')
        self.assertGreater(min(s['cutPx'][:2]), max(s['cutPx'][2:]), 'so in the picture the near corners are rounder than the far ones')

    def test_the_space_is_filled_most_along_its_edge(self):
        s = self.out['space']
        self.assertGreaterEqual(s['bands'], 8, 'an inner glow in many thin bands: no visible steps')
        self.assertTrue(s['nested'], 'each band lies between two outlines (cut even-odd): the bands tile the area, never overlap')
        fades = s['alphas']
        self.assertTrue(all(x > y for x, y in zip(fades, fades[1:])), 'fainter band by band towards the middle')
        self.assertLessEqual(fades[0], .3, 'transparent even at the edge')
        self.assertEqual(len(s['inner']), 1)
        self.assertLessEqual(s['inner'][0], .08, 'the middle nearly clear: the players standing in it stay readable')
        self.assertLess(s['inner'][0], fades[-1])
        for got, want in zip(s['innerBox'], [47.9, 15.9, 56.1, 22.1]):
            self.assertAlmostEqual(got, want, delta=.05, msg='the glow 1.9 m deep on the pitch (38% of the 5 m from its middle to its nearest side)')

    def test_the_space_has_a_thin_bright_solid_edge(self):
        strokes = self.out['space']['strokes']
        self.assertEqual([k['stroke'] for k in strokes], ['#000000', '#5ef2c8'], 'a soft dark line under the bright one, like the rings')
        dark, bright = strokes
        self.assertGreater(dark['width'], bright['width'])
        self.assertGreaterEqual(bright['alpha'], .85)
        self.assertGreater(bright['glow'], 0, 'with a glow like the focus ring')
        self.assertFalse(dark['dash'] or bright['dash'], 'solid: the space was seen (a dashed edge is the mark of a suggestion)')
        self.assertTrue(dark['edge'] and bright['edge'], 'along the outline returned')

    def test_a_space_left_open_is_filled_more_and_a_large_one_less(self):
        s = self.out['space']
        self.assertAlmostEqual(s['exposed'], 1.25, delta=.01, msg='the amber space left open: filled a quarter more')
        self.assertAlmostEqual(s['exposedEdge'], .9, delta=.01, msg='with the same bright edge')
        self.assertAlmostEqual(s['large'], .5, delta=.01, msg='an area over 6% of the picture: filled half as much')

    def test_the_space_grows_in_with_the_key_frame(self):
        for got, want in zip(self.out['space']['grown0'], [46.6, 14.5, 57.4, 23.5]):
            self.assertAlmostEqual(got, want, delta=.03, msg='at the start of the animation: 90% of its size, about its middle')

    def test_without_a_usable_homography_the_corners_are_rounded_in_pixels(self):
        s = self.out['space']
        self.assertIsNotNone(s['pxBox'])
        self.assertIsNotNone(s['horizonBox'], 'an area reaching above the horizon is still drawn')
        for got, want in zip(s['pxBox'] + s['horizonBox'], [400, 700, 700, 900, 400, 100, 700, 900]):
            self.assertAlmostEqual(got, want, delta=.01, msg='no homography (the report pictures), or an area above the horizon: kept in pixels')
        for cut in s['pxCut'] + s['horizonCut']:
            self.assertAlmostEqual(cut, 60 * (2 ** .5 - 1), delta=.2, msg='60 px circles')
        self.assertGreaterEqual(s['pxBands'], 8, 'with the same inner glow')

    def test_a_space_that_is_not_convex_keeps_round_corners_and_is_filled_evenly(self):
        shape = self.out['space']['lShape']
        self.assertEqual((shape['fills'], shape['holes'], shape['strokes']), (1, 0, 2))
        self.assertAlmostEqual(shape['alpha'], .15, delta=.005)
        self.assertGreater(shape['edgePts'], 6 * 3, 'its six corners rounded')
        self.assertEqual(self.out['space']['star'], {'fills': 1, 'holes': 0, 'alpha': .15}, 'nor one that crosses itself (a five-pointed star)')

    def test_nothing_is_drawn_without_an_area(self):
        self.assertEqual(self.out['space']['none'], [[None, 0]] * 3, 'two points, a straight line, a corner that is not a number')

    def test_over_the_video_the_channel_is_this_space_and_a_zone_is_unchanged(self):
        v = self.out['space']['video']
        self.assertGreaterEqual(v['evenodd'], 8, 'the channel over the video: the space, its bands cut even-odd')
        self.assertEqual(v['zoneEvenodd'], 0, 'a team-shape zone keeps its soft area')
        self.assertGreaterEqual(v['zoneFills'], 1)


if __name__ == '__main__':
    unittest.main()
