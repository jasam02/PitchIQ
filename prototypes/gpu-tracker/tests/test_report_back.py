"""Back to the coaching report: the button the stage shows after the report sent the coach to the video, and the
report's place when the coach comes back.

A key moment's Watch, ANALYZE GOAL, a finding's time or "Mark who had the ball" takes the coach from the Coaching report
to the video (or the 2D match). The stage then shows "Back to coaching report" above the picture (over its corner in
full screen), in place of the moment chip's Report. Back, like the Coaching tab, shows the report scrolled so that the
control the coach clicked (or, left by a tab, the report's first line under the header) stands where it stood, even
when the report grew above it meanwhile. The place is held for 8 s after the return, with the browser's scroll
anchoring off: a report drawn again (its answer asked again, drawn shorter for a moment) or growing under it is put
back, and so is a scroll the coach did not make, once it settles (the stage's smooth scroll from the jump still
running, the browser's own on a busy machine), until the coach scrolls, touches, clicks (the scroll bar too: it fires
pointerdown) or types. Back leaves full screen first, pauses the video and ends the moment or the goal analysis. A jump
from Analytics (Match stats, Attacking) has its own way back in the chip and shows no bar; the chip's Report, for a
moment not opened from the report, shows that moment's card as before. A finding's chip, absolute over the picture,
sits under the bar.

Checked here: the markup, style and wiring in index.html (static), and the page's own code (the views controller, the
back-to-report block cut out of index.html, the chip's Report button and coachChipPlace) run in node (skipped without
node) on a fake page whose layout the test sets: offsets, the window's scroll clamped to the page as a browser clamps
it, scroll events delivered after the task that scrolled, the clock and its timers, the observers and the coach's
events.

Measured in Chromium (Playwright and the in-app browser on a test server with the amateur full match, Dec 14): Watch,
ANALYZE GOAL, the 2D view, full screen and a 390 px phone came back to the pixel; the report drawn again while away came
back to the pixel; its answer asked again on return (a shorter page for a moment) came back to the pixel with the hold
(926 px short without it). With frames starved (a game sharing the machine: 2 frames a second) returns came back up to
575 px off, or at the stage, until the anchoring and settle rules; with them all 18 tried came back to the pixel (Back
0.3 to 3.5 s after the jump, a redraw while away, the answer asked again, 3 goals, the tab). The old chip Report button
scrolled 1,931 px away (a different section). Each of 34 single-rule mutants of index.html (every rule this file
pins broken alone, on a scratch copy, Dec 14) fails this test.

Run:  python -m unittest test_report_back          (from this directory)
"""
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, 'index.html')
NODE = shutil.which('node')

BLOCK_START = 'var reportPlace=null'
BLOCK_END = 'is undone once it settles'
CHIP_START = "if($('coachChipBack'))$('coachChipBack').onclick="
CHIP_END = 'coaching.revealMoment(id);};'


def page():
    with open(PAGE, encoding='utf-8') as handle:
        return handle.read()


def page_script(text):
    return '\n'.join(re.findall(r'<script>(.*?)</script>', text, re.S))


def span(src, start, end_marker):
    a = src.index(start)
    return src[a:src.index(end_marker, a) + len(end_marker)]


def js_function(src, name):
    start = src.index(f'function {name}(')
    depth = 0
    for k in range(src.index('{', start), len(src)):
        depth += {'{': 1, '}': -1}.get(src[k], 0)
        if depth == 0:
            return src[start:k + 1]
    raise ValueError(name)


def node(script):
    # on stdin, not '-e': the page blocks outgrow a Windows command line
    done = subprocess.run([NODE, '-'], input=script, capture_output=True, text=True, encoding='utf-8', timeout=120)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


# The fake page: a sticky 60 px header, the views' panels from 300 px down, the coaching panel a column of report rows
# (400 px each unless a test says otherwise) with a Watch button 150 px into each row, 200 px below the views, a 900 px
# window. The page's own code (VIEWS, BLOCK, CHIPREPORT) is pasted into make()'s scope, as in the page's one script.
HARNESS = r"""
const out = {};
function make(opts) {
  opts = opts || {};
  let now = 1000, pendingScroll = false, rows = [], timerId = 0;
  const calls = [], timers = [], mutations = [], resizes = [], winListeners = {};
  const performance = {now: () => now};
  const setTimeout = (f, ms) => { timers.push({id: ++timerId, at: now + (+ms || 0), f}); return timerId; };
  const clearTimeout = (id) => { const k = timers.findIndex((t) => t.id === id); if (k >= 0) timers.splice(k, 1); };
  const later = (ms) => {
    // the clock moves on ms: each timer due meanwhile runs at its own time, in their order
    const end = now + ms;
    for (;;) {
      let next = null;
      for (const t of timers) if (t.at <= end && (!next || t.at < next.at)) next = t;
      if (!next) break;
      timers.splice(timers.indexOf(next), 1); now = Math.max(now, next.at); next.f();
    }
    now = end;
  };
  const localStorage = {setItem() {}};
  const getComputedStyle = () => ({transform: 'none', getPropertyValue: () => '420'});
  function MutationObserver(f) { this.observe = (target) => mutations.push({target, f}); }
  function ResizeObserver(f) { this.observe = (target) => resizes.push({target, f}); }
  const pageTop = (n) => { let y = 0; for (let e = n; e; e = e.offsetParent) y += e.offsetTop; return y; };
  const el = (id, props) => {
    const n = Object.assign({id, hidden: false, dataset: {}, style: {transition: '', height: ''}, listeners: {}, parent: null, offsetParent: null,
                             offsetTop: 0, offsetHeight: 40, offsetWidth: 80, offsetLeft: 0, clientTop: 0, isConnected: true, textContent: '',
                             classes: new Set()}, props || {});
    n.classList = {add: (...c) => c.forEach((x) => n.classes.add(x)), remove: (...c) => c.forEach((x) => n.classes.delete(x)),
                   toggle: (c, on) => { if (on === undefined ? !n.classes.has(c) : on) n.classes.add(c); else n.classes.delete(c); },
                   contains: (c) => n.classes.has(c)};
    n.setAttribute = () => {};
    n.addEventListener = (t, f) => { (n.listeners[t] = n.listeners[t] || []).push(f); };
    n.removeEventListener = (t, f) => { const l = n.listeners[t] || [], i = l.indexOf(f); if (i >= 0) l.splice(i, 1); };
    n.contains = (x) => { for (let e = x; e; e = e.parent) if (e === n) return true; return false; };
    n.getBoundingClientRect = () => { const top = pageTop(n) - win.scrollY; return {left: 0, top, width: 1200, right: 1200, height: n.offsetHeight, bottom: top + n.offsetHeight}; };
    n.click = () => { if (n.onclick) n.onclick({target: n}); };
    return n;
  };
  const header = el('header');
  header.getBoundingClientRect = () => ({left: 0, top: 0, width: 1200, right: 1200, height: 60, bottom: 60});
  const panels = {tracking: el('viewTracking', {offsetTop: 300, offsetHeight: 900}), board: el('viewBoard', {offsetTop: 300, offsetHeight: 900}),
                  analytics: el('viewAnalytics', {offsetTop: 300, offsetHeight: 3000}), coaching: el('viewCoaching', {offsetTop: 300})};
  const coachingPanel = panels.coaching;
  Object.defineProperty(coachingPanel, 'offsetHeight', {get: () => rows.reduce((a, r) => a + r.offsetHeight, 0)});
  const crMain = el('crMain', {parent: coachingPanel, offsetParent: coachingPanel});
  const layout = () => { let y = 0; for (const r of rows) { r.offsetTop = y; y += r.offsetHeight; } };
  const build = (heights) => heights.map((h, k) => {
    const row = el('row' + k, {offsetHeight: h, parent: crMain, offsetParent: coachingPanel});
    const watch = el('watch' + k, {offsetHeight: 30, parent: row, offsetParent: coachingPanel});
    Object.defineProperty(watch, 'offsetTop', {get: () => row.offsetTop + 150, configurable: true});
    row.watch = watch;
    return row;
  });
  rows = build(opts.heights || Array(12).fill(400)); layout();
  const order = ['tracking', 'board', 'analytics', 'coaching'];
  const tabs = order.map((v) => el('tab-' + v, {dataset: {view: v}})), seg = el('seg');
  const els = {};
  for (const id of ['carousel', 'reportBack', 'reportBackBtn', 'coachChipBack', 'viewNext', 'viewPrev', 'stageWrap', 'segInd', 'stageLabel']) els[id] = el(id);
  els.reportBack.hidden = true; els.viewCoaching = coachingPanel; els.crMain = crMain;
  const $ = (id) => els[id] || null;
  const current = () => { try { return views.active; } catch (e) { return 'tracking'; } };
  const pageHeight = () => 300 + (els.carousel.style.height ? parseFloat(els.carousel.style.height) : panels[current()].offsetHeight) + 200;
  const maxScroll = () => Math.max(0, pageHeight() - 900);
  const win = {scrollX: 0, scrollY: 0, innerHeight: 900, matchMedia: () => ({matches: !!opts.reduced}),
               addEventListener(t, f) { (winListeners[t] = winListeners[t] || []).push(f); },
               scrollTo(x, y) { const v = Math.max(0, Math.min(maxScroll(), y)); calls.push('scrollTo'); if (v !== win.scrollY) { win.scrollY = v; pendingScroll = true; } }};
  const doc = {documentElement: {get scrollHeight() { return pageHeight(); }, clientHeight: 900, style: {overflowAnchor: ''}}, fullscreenElement: null,
               exitFullscreen() { calls.push('exitFullscreen'); doc.fullscreenElement = null; return Promise.resolve(); },
               querySelector(s) { const m = s.match(/^\.view\[data-view="(\w+)"\]$/); if (m) return panels[m[1]]; return s === '.seg' ? seg : s === '.app-header' ? header : null; },
               querySelectorAll(s) { return s === '.seg [role=tab]' ? tabs : []; },
               elementFromPoint(x, y) { const py = y + win.scrollY; for (const r of rows) for (const n of [r.watch, r]) if (n.isConnected && pageTop(n) <= py && py < pageTop(n) + n.offsetHeight) return n; return null; }};
  const window = win, document = doc;
  const coaching = {setActive(on) { calls.push('setActive:' + on); }, goalExit() { calls.push('goalExit'); }, revealMoment(id) { calls.push('reveal:' + id); }};
  const video = {paused: false, pause() { video.paused = true; calls.push('pause'); }};
  let coachMark = null;
  function clearCoachMark() { calls.push('clear'); coachMark = null; }
  function leaveFullscreen() { calls.push('leaveFullscreen'); }
  function fitStage() {}
  var coachChipReady = true;
  function coachChipPlace() { calls.push('chipPlace'); }
VIEWS
BLOCK
CHIPREPORT
  return {
    views, $, win, doc, panels, tabs, calls, video,
    get rows() { return rows; }, get place() { return reportPlace; }, get mark() { return coachMark; }, set mark(m) { coachMark = m; },
    reportFrom: () => reportFrom(),
    now: () => now, later, anchoring: () => doc.documentElement.style.overflowAnchor,
    y: () => win.scrollY, watchTop: (k) => pageTop(rows[k].watch) - win.scrollY,
    frame() { if (pendingScroll) { pendingScroll = false; (winListeners.scroll || []).forEach((f) => f({type: 'scroll'})); } },
    fire(t) { (winListeners[t] || []).forEach((f) => f({type: t})); },
    finish() { later(540); },                                    // the turn's own timer: --view-ms 420 + 120 ms
    click(target) { (coachingPanel.listeners.click || []).forEach((f) => f({target})); },
    relayout() { layout(); const m = maxScroll(); if (win.scrollY > m) { win.scrollY = m; pendingScroll = true; } },
    mutate() { mutations.forEach((o) => o.f([])); },
    resize() { resizes.forEach((o) => o.f([])); },
    redraw(heights) { for (const r of rows) { r.isConnected = false; r.watch.isConnected = false; } rows = build(heights); layout(); },
    observed: () => ({mutations: mutations.map((o) => o.target.id), resizes: resizes.map((o) => o.target.id)}),
  };
}

function place(opts) {
  // coachChipPlace on its own: a finding's chip (absolute over the picture) or a moment's (in the flow)
  const chip = {hidden: false, style: {}, offsetHeight: 80, classes: new Set()};
  chip.classList = {toggle: (c, on) => { if (on) chip.classes.add(c); else chip.classes.delete(c); }, contains: (c) => chip.classes.has(c)};
  chip.parentElement = {classList: {contains: () => false}};
  const screen = {getBoundingClientRect: () => ({top: 0, bottom: 500})}, wrap = {getBoundingClientRect: () => ({top: 0, bottom: 700})};
  const els = {reportBack: {hidden: !opts.bar, offsetTop: 16, offsetHeight: 32}, screen, stageWrap: wrap};
  const $ = (id) => els[id] || null;
  const coachChip = chip, coachMark = opts.mark, innerWidth = 1440;
  const document = {fullscreenElement: null, querySelector: () => screen};
  const coachFocusPoint = () => opts.pt;
PLACE
  coachChipPlace();
  return {top: chip.style.top, flow: chip.classes.has('flow'), right: chip.classes.has('at-right')};
}

(async () => {
  const H = Array(12).fill(400);
  {
    // Watch on row 7 (its button 250 px from the top of the window), the video, the report growing above it, Back
    const r = make();
    out.observed = r.observed();
    r.views.show('coaching'); out.firstTurn = r.$('carousel').style.transition; r.finish(); r.frame();
    r.win.scrollTo(0, 3000); r.frame();
    r.click(r.rows[7].watch); r.reportFrom(); r.views.show('tracking');
    const left = {y: r.place.y, top: r.place.top, anchor: r.place.el === r.rows[7].watch, bar: r.$('reportBack').hidden, chipBack: r.$('coachChipBack').hidden};
    r.finish(); r.relayout(); r.frame(); r.win.scrollTo(0, 240); r.frame();
    r.rows[2].offsetHeight += 350; r.relayout();
    r.later(5000); r.calls.length = 0;
    r.$('reportBackBtn').click();
    const turning = {y: r.y(), watchTop: r.watchTop(7), transition: r.$('carousel').style.transition, active: r.views.active,
                     bar: r.$('reportBack').hidden, chipBack: r.$('coachChipBack').hidden, paused: r.video.paused,
                     anchoring: r.anchoring()};
    const calls = r.calls.filter((c) => c === 'leaveFullscreen' || c === 'pause' || c === 'goalExit' || c === 'clear' || c === 'exitFullscreen');
    r.rows[0].offsetHeight += 100; r.relayout();                 // a picture above loads while the report turns in
    r.finish(); r.frame();
    const done = {y: r.y(), watchTop: r.watchTop(7), transition: r.$('carousel').style.transition, anchoring: r.anchoring()};
    // the answer asked again: the report drawn shorter for a moment (the window held at the bottom), then whole again
    r.redraw([1000]); r.relayout(); r.frame();                   // the browser's clamp, and its scroll event, before the observer
    const short = {y: r.y(), held: r.place.hold >= r.now()};
    r.mutate(); r.frame();
    const grown = H.slice(); grown[0] += 100; grown[2] += 350;
    r.redraw(grown); r.mutate(); r.frame();
    const whole = {y: r.y(), watchTop: r.watchTop(7), held: r.place.hold >= r.now()};
    // the coach's wheel ends the hold: neither its scroll nor a redraw after it is undone
    r.fire('wheel'); r.win.scrollTo(0, 2000); r.frame(); r.redraw(grown); r.mutate(); r.resize(); r.frame(); r.later(200);
    out.back = {left, turning, calls, done, short, whole, afterWheel: r.y(), wheelAnchoring: r.anchoring()};
  }
  {
    // the hold's ends: the scroll bar dragged (it fires pointerdown first), the coach's own click, and 8 s
    const r = make();
    r.views.show('coaching'); r.finish(); r.frame(); r.win.scrollTo(0, 3000); r.frame();
    const trip = () => { r.click(r.rows[7].watch); r.reportFrom(); r.views.show('tracking'); r.finish(); r.relayout(); r.frame();
                         r.$('reportBackBtn').click(); r.finish(); r.frame(); return r.y(); };
    const y1 = trip();
    r.fire('pointerdown'); r.win.scrollTo(0, 1200); r.frame(); r.later(200);
    const dragged = {ended: !(r.place.hold >= r.now())};
    r.rows[0].offsetHeight += 50; r.relayout(); r.resize(); r.frame(); r.later(200); dragged.y = r.y();
    r.win.scrollTo(0, 3000); r.frame();
    const y2 = trip();
    r.later(7000); r.rows[1].offsetHeight += 80; r.relayout(); r.resize(); r.frame(); const in7 = r.y();
    r.later(1001); r.rows[1].offsetHeight += 80; r.relayout(); r.resize(); r.frame(); const after8 = r.y();
    // the coach's own click (no scroll) ends it at once: the report growing after it no longer moves the window
    r.win.scrollTo(0, 3000); r.frame(); const y3 = trip();
    r.fire('pointerdown'); r.rows[1].offsetHeight += 80; r.relayout(); r.resize(); r.frame(); const afterClick = r.y();
    out.hold = {y1, dragged, y2, in7, after8, y3, afterClick};
  }
  {
    // left by the Tracking tab after reading (the last click, on a control that stayed, 3 s before): the first line under
    // the header is the anchor; no bar
    const r = make();
    r.views.show('coaching'); r.finish(); r.frame(); r.click(r.rows[1].watch); r.win.scrollTo(0, 2100); r.frame(); r.later(3000);
    r.tabs[0].listeners.click[0]();
    const left = {anchor: r.rows.indexOf(r.place.el), top: r.place.top, bar: r.$('reportBack').hidden, chipBack: r.$('coachChipBack').hidden};
    r.finish(); r.relayout(); r.frame();
    r.rows[1].offsetHeight += 200; r.relayout();
    r.tabs[3].listeners.click[0](); r.finish(); r.frame();
    out.tab = {left, y: r.y()};
  }
  {
    // the bar follows the views: tracking and board after a jump from the report; never from Analytics
    const r = make();
    const seen = (label) => [label, r.$('reportBack').hidden, r.$('coachChipBack').hidden];
    r.views.show('coaching'); r.finish(); r.frame();
    r.reportFrom(); r.views.show('tracking'); r.finish(); const s = [seen('tracking')];
    r.views.show('analytics'); r.finish(); s.push(seen('analytics'));
    r.views.show('board'); r.finish(); s.push(seen('board'));
    r.views.show('analytics'); r.finish(); r.reportFrom(); r.views.show('tracking'); r.finish(); s.push(seen('tracking after Match stats'));
    r.views.show('coaching'); r.finish(); r.reportFrom(); r.views.show('board'); r.finish(); s.push(seen('board'));
    r.views.show('coaching'); r.finish(); s.push(seen('coaching'));
    r.views.show('tracking'); r.finish(); s.push(seen('tracking by its tab'));
    out.views = s;
  }
  {
    // Back from a goal analysis in full screen: full screen ends first, then the goal analysis, the mark and the video
    const r = make();
    r.views.show('coaching'); r.finish(); r.frame(); r.win.scrollTo(0, 1500); r.frame();
    r.click(r.rows[3].watch); r.reportFrom(); r.views.show('tracking'); r.finish(); r.relayout(); r.frame();
    r.mark = {goal: true}; r.doc.fullscreenElement = r.$('stageWrap'); r.calls.length = 0;
    r.$('reportBackBtn').click();
    const sync = r.calls.filter((c) => c !== 'scrollTo');
    await new Promise((res) => setImmediate(res));
    r.finish(); r.frame();
    out.goal = {sync, after: r.calls.filter((c) => c !== 'scrollTo' && c !== 'chipPlace' && !c.startsWith('setActive')), active: r.views.active,
                mark: r.mark, y: r.y(), fullscreen: r.doc.fullscreenElement};
  }
  {
    // reduced motion: no turn, the place at once
    const r = make({reduced: true});
    r.views.show('coaching'); r.frame(); r.win.scrollTo(0, 3000); r.frame();
    r.click(r.rows[7].watch); r.reportFrom(); r.views.show('tracking'); r.relayout(); r.frame();
    r.rows[2].offsetHeight += 350; r.relayout();
    r.$('reportBackBtn').click();
    out.reduced = {y: r.y(), watchTop: r.watchTop(7), transition: r.$('carousel').style.transition};
  }
  {
    // within the hold, a scroll the coach did not make (the stage's smooth scroll from the jump still running, the
    // browser's own on a busy machine) is undone once it settles (150 ms without a scroll); the page's own scroll back is
    // not taken for one
    const r = make();
    r.views.show('coaching'); r.finish(); r.frame(); r.win.scrollTo(0, 3000); r.frame();
    r.click(r.rows[7].watch); r.reportFrom(); r.views.show('tracking'); r.finish(); r.relayout(); r.frame();
    r.$('reportBackBtn').click(); r.finish(); r.frame();
    const back = r.y(), steps = [];
    for (const y of [2400, 1700, 1200]) { r.win.scrollTo(0, y); r.frame(); r.later(50); steps.push(r.y()); }
    r.later(90); const moving = r.y();                           // 140 ms after the last step
    r.later(20); const settled = r.y();                          // 160 ms after it
    const n = r.calls.length; r.frame(); r.later(1000);
    out.settle = {back, steps, moving, settled, held: r.place.hold >= r.now(), quiet: r.calls.length - n, anchoring: r.anchoring()};
  }
  {
    // the browser's scroll anchoring: off from a return until its hold ends (8 s, or the coach's input); a return within
    // an earlier hold keeps it off past that hold's end, until its own
    const r = make(), a = [];
    r.views.show('coaching'); r.finish(); r.frame(); a.push(r.anchoring());
    r.win.scrollTo(0, 3000); r.frame();
    const trip = () => { r.click(r.rows[7].watch); r.reportFrom(); r.views.show('tracking'); r.finish(); r.frame(); r.$('reportBackBtn').click(); };
    trip(); a.push(r.anchoring()); r.finish(); r.frame();
    r.later(7000); a.push(r.anchoring());
    r.later(600); a.push(r.anchoring());
    trip(); r.finish(); r.frame(); r.later(2000);
    r.fire('pointerdown'); a.push(r.anchoring());
    trip(); r.finish(); r.frame(); a.push(r.anchoring());
    r.later(6000); a.push(r.anchoring());
    r.later(3000); a.push(r.anchoring());
    out.anchoring = a;
  }
  {
    // the chip's own Report (a moment not opened from the report): the moment's card brought into view, as before; no place
    const r = make();
    r.views.show('coaching'); r.finish(); r.frame(); r.win.scrollTo(0, 3000); r.frame(); r.later(3000);
    r.tabs[0].listeners.click[0](); r.finish(); r.frame();
    r.mark = {moment: {id: 'mo-1'}}; r.calls.length = 0;
    const shown = {chipBack: r.$('coachChipBack').hidden, bar: r.$('reportBack').hidden}, y0 = r.y();
    r.$('coachChipBack').click();
    const transition = r.$('carousel').style.transition;
    r.finish(); r.frame(); r.later(1000);
    out.chipReport = {shown, transition, place: r.place && {y: r.place.y, held: r.place.hold > 0}, active: r.views.active, moved: r.y() - y0, anchoring: r.anchoring(),
                      calls: r.calls.filter((c) => c === 'pause' || c === 'scrollTo' || c.startsWith('reveal'))};
  }
  out.chip = {
    finding: place({bar: true, mark: {view: 'tracking'}, pt: [0.7, 0.8]}),
    findingNoBar: place({bar: false, mark: {view: 'tracking'}, pt: [0.7, 0.8]}),
    moment: place({bar: true, mark: {view: 'tracking', moment: {}}, pt: [0.7, 0.8]}),
    topHalf: place({bar: true, mark: {view: 'tracking'}, pt: [0.3, 0.2]}),
  };
  process.stdout.write(JSON.stringify(out));
})();
"""


class Markup(unittest.TestCase):
    """index.html: the bar, its icon and style, and every way from the report noting that it was left that way."""

    @classmethod
    def setUpClass(cls):
        cls.page = page()
        cls.src = page_script(cls.page)

    def test_the_bar_is_the_stages_first_child(self):
        p = self.page
        self.assertIn('<div class="stage" id="stageWrap"><div class="report-back" id="reportBack" hidden><button type="button" id="reportBackBtn" ', p)
        self.assertIn('<svg aria-hidden="true"><use href="#i-back"/></svg>Back to coaching report</button></div>'
                      '<div class="coach-chip" id="coachChip"', p)
        self.assertIn('<symbol id="i-back" viewBox="0 0 24 24">', p)
        self.assertLess(p.index('<symbol id="i-back"'), p.index('</defs>'))

    def test_style(self):
        p = self.page
        self.assertIn('.report-back[hidden]{display:none}', p, 'hidden means gone (the rule sets display:flex)')
        self.assertIn('.stage:fullscreen .report-back,.stage.full .report-back{position:absolute;top:16px;left:16px;', p,
                      'over the picture\'s corner in full screen')

    def test_every_way_from_the_report_notes_it(self):
        for name in ('watchMoment', 'jumpToEvidence', 'goalBegin'):
            body = js_function(self.src, name)
            self.assertIn('reportFrom();views.show(view);', body, name)
            self.assertEqual(body.count('views.show('), 1, name)
        self.assertIn('show:v=>{reportFrom();views.show(v);}}', self.src, 'the marking bar ("Mark who had the ball")')

    def test_the_chips_report_button_and_back(self):
        self.assertIn('if(m&&m.back){const go=m.back.go;video.pause();clearCoachMark();go();return;}if(reportReturn){reportBack();return;}'
                      "const id=m?m.id:null;if(id){video.pause();reportPlace=null;}views.show('coaching');", self.src,
                      'a jump from Match stats or Attacking keeps its own way back; one from the report goes back to its place; '
                      'any other moment shows its card (no place to put back)')
        self.assertIn("if($('reportBackBtn'))$('reportBackBtn').onclick=reportBack;", self.src)

    def test_the_views_controller_keeps_and_restores(self):
        views = span(self.src, 'const views=(()=>{', '})();')
        self.assertIn("if(typeof reportBackSync==='function')reportBackSync(active);};", views, 'the bar follows every change of view')
        keep = views.index("if(active==='coaching'&&typeof reportPlaceKeep==='function')reportPlaceKeep();")
        self.assertLess(views.index('if(animating){queued=name;return;}'), keep)
        self.assertLess(keep, views.index('active=name;mark();'), 'kept before anything moves')
        self.assertIn("back=name==='coaching'&&typeof reportPlaceRestore==='function'&&!!reportPlace;", views)
        self.assertIn("if(back)carousel.style.transition='none';", views)
        self.assertIn("carousel.style.height=h1+'px';if(back)reportPlaceRestore();", views)
        self.assertIn("inn.classList.add('is-active');if(back)reportPlaceRestore();return;}", views, 'reduced motion too')
        self.assertIn("carousel.style.transition='';animating=null;fitStage();if(active==='coaching'&&typeof reportPlaceRestore==='function')"
                      "reportPlaceRestore(true);", views)

    def test_ascii_and_crlf(self):
        with open(PAGE, 'rb') as handle:
            raw = handle.read()
        self.assertEqual(raw.count(b'\n'), raw.count(b'\r\n'), 'CRLF only')
        block = span(self.src, BLOCK_START, BLOCK_END)
        self.assertTrue(block.isascii())
        self.assertIn('REPORT_HOLD_MS=8000,REPORT_SETTLE_MS=150;', block)


@unittest.skipUnless(NODE, 'needs node to run the page script')
class Behaviour(unittest.TestCase):
    """The views controller and the back-to-report block of index.html, run in node on a fake page."""

    @classmethod
    def setUpClass(cls):
        src = page_script(page())
        script = (HARNESS.replace('CHIPREPORT', span(src, CHIP_START, CHIP_END))
                  .replace('VIEWS', span(src, 'const views=(()=>{', '})();'))
                  .replace('BLOCK', span(src, BLOCK_START, BLOCK_END) + '\n')
                  .replace('PLACE', js_function(src, 'coachChipPlace')))
        cls.out = node(script)

    def test_back_puts_the_clicked_watch_where_it_stood(self):
        b = self.out['back']
        self.assertEqual(b['left'], {'y': 3000, 'top': 250, 'anchor': True, 'bar': False, 'chipBack': True},
                         'the Watch clicked is the anchor, 250 px from the top; the bar shows, the chip\'s Report hides')
        t = b['turning']
        self.assertEqual((t['y'], t['watchTop']), (3350, 250), 'the report grew 350 px above it: the window follows the Watch')
        self.assertEqual(t['transition'], 'none', 'the report\'s whole height at once, so the window can scroll there as it turns in')
        self.assertEqual((t['active'], t['bar'], t['chipBack'], t['paused']), ('coaching', True, False, True))
        self.assertEqual(t['anchoring'], 'none', 'the browser\'s scroll anchoring off: it moved the restored window as the views swapped')
        self.assertEqual(b['calls'], ['leaveFullscreen', 'pause'], 'no moment or goal analysis to end here')
        self.assertEqual(b['done'], {'y': 3450, 'watchTop': 250, 'transition': '', 'anchoring': 'none'}, 'put back again when the turn ends')

    def test_a_report_drawn_again_is_put_back(self):
        b = self.out['back']
        self.assertEqual(b['short'], {'y': 600, 'held': True}, 'a report drawn shorter holds the window at its bottom: not the coach')
        self.assertEqual(b['whole'], {'y': 3450, 'watchTop': 250, 'held': True},
                         'the Watch is gone (drawn again): the scroll it last asked for, not the scroll at leaving (3000)')
        self.assertEqual((b['afterWheel'], b['wheelAnchoring']), (2000, ''), 'the coach\'s wheel ends the hold, and the anchoring off')

    def test_the_hold_ends_on_the_coachs_input_and_after_8_s(self):
        h = self.out['hold']
        self.assertEqual(h['y1'], 3000)
        self.assertEqual(h['dragged'], {'ended': True, 'y': 1200},
                         'the scroll bar dragged (it fires pointerdown first): the coach\'s place stays')
        self.assertEqual(h['in7'] - h['y2'], 80, 'within 8 s the report growing above the Watch is followed')
        self.assertEqual(h['after8'], h['in7'], 'after 8 s it is not')
        self.assertEqual((h['y3'], h['afterClick']), (3000, 3000), 'nor after the coach\'s own click')

    def test_a_scroll_the_coach_did_not_make_is_undone_once_it_settles(self):
        s = self.out['settle']
        self.assertEqual(s['back'], 3000)
        self.assertEqual(s['steps'], [2400, 1700, 1200], 'not while it is still moving (a step every 50 ms)')
        self.assertEqual((s['moving'], s['settled']), (1200, 3000), 'put back 150 ms after its last step')
        self.assertEqual((s['held'], s['quiet'], s['anchoring']), (True, 0, 'none'), 'the page\'s own scroll back is not undone in turn')

    def test_the_browsers_scroll_anchoring_is_off_while_the_place_is_held(self):
        self.assertEqual(self.out['anchoring'], ['', 'none', 'none', '', '', 'none', 'none', ''],
                         'first opening: on; a return: off, 7.5 s on still off, 8.1 s on again; the coach\'s click: on; a third '
                         'return within the second\'s hold: off past the second\'s 8 s, on after its own')

    def test_left_by_a_tab_the_first_line_is_the_anchor(self):
        t = self.out['tab']
        self.assertEqual(t['left'], {'anchor': 4, 'top': -200, 'bar': True, 'chipBack': False},
                         'the row under the header (72 px), 200 px above the window\'s top; a tab shows no bar')
        self.assertEqual(t['y'], 2300, 'back by the Coaching tab: the row where it stood, 200 px further down the grown report')

    def test_the_bar_follows_the_views(self):
        self.assertEqual(self.out['views'], [
            ['tracking', False, True],
            ['analytics', True, False],
            ['board', False, True],
            ['tracking after Match stats', True, False],
            ['board', False, True],
            ['coaching', True, False],
            ['tracking by its tab', True, False],
        ])

    def test_the_chips_own_report_shows_the_moments_card(self):
        c = self.out['chipReport']
        self.assertEqual(c['shown'], {'chipBack': False, 'bar': True}, 'left by a tab: no bar, the chip\'s Report shows')
        self.assertEqual(c['calls'], ['pause', 'reveal:mo-1'], 'the moment\'s card brought into view, as before: nothing put back')
        self.assertEqual((c['transition'], c['place'], c['active'], c['moved'], c['anchoring']), ('', None, 'coaching', 0, ''))

    def test_back_from_a_goal_analysis_in_full_screen(self):
        g = self.out['goal']
        self.assertEqual(g['sync'], ['exitFullscreen'], 'nothing else until full screen has ended')
        self.assertEqual(g['after'], ['exitFullscreen', 'pause', 'goalExit', 'clear'])
        self.assertEqual((g['active'], g['mark'], g['y'], g['fullscreen']), ('coaching', None, 1500, None))

    def test_reduced_motion(self):
        r = self.out['reduced']
        self.assertEqual((r['y'], r['watchTop'], r['transition']), (3350, 250, ''))

    def test_the_first_opening_keeps_its_height_transition(self):
        self.assertEqual(self.out['firstTurn'], '', 'nothing to come back to yet')
        self.assertEqual(self.out['observed'], {'mutations': ['crMain'], 'resizes': ['crMain']})

    def test_a_findings_chip_sits_under_the_bar(self):
        c = self.out['chip']
        self.assertEqual(c['finding'], {'top': '64px', 'flow': False, 'right': False}, '16 + 32 + 16 px: under the bar')
        self.assertEqual(c['findingNoBar']['top'], '')
        self.assertEqual(c['moment'], {'top': '', 'flow': True, 'right': False}, 'a moment\'s chip is in the flow, under the bar already')
        self.assertEqual(c['topHalf'], {'top': '398px', 'flow': False, 'right': True}, 'the bottom of the picture still wins')


if __name__ == '__main__':
    unittest.main()
