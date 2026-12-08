/* PitchIQ · Player analytics: heatmap, average positions and movement trail of the finalized tracking, drawn on
   the same pitch as the 2D match view (tactical.js draws the board; this file draws one layer over it).

   Data. Nothing is computed here: the page asks the server (/api/analytics, soccer/analytics.py) for one selection
   (player, time range, scope) and caches the answer per result; the server computes from the saved result with the
   validity rules documented there (observed samples only, a registration the pitch model rates MEDIUM or HIGH,
   confirmed identities of the final roster, time-weighted). Each answer says how much of its observed time rests on a
   MEDIUM registration; the status line says so when that is most of it. The same normalized pitch coordinates as the
   board: x 0..1 left goal line to right goal line, y 0..1 far touchline to near touchline.

   The <video> element is the clock for the "current 5 minutes" range and for the marker that follows the trail.

   The heatmap colours only the busiest cells holding the answer's heatmap.area.share of the observed time (80%,
   soccer/analytics.busiest_cells): where the player played, not every place he passed, which over a whole match was
   nearly the whole pitch; brighter is more time. Every tab asks for the attacking frame (orient=attack): over a full
   match each team is laid out attacking to the right in both halves, and a range over both halves is drawn as two maps
   side by side, first half and second half: on the heatmap tab the half's heatmap with the share of time in each third
   under it, on the average tab the half's average positions of the players the scope draws, on the trail tab the
   half's observed path with the dot that follows the video on the map of the half it is in. A segment has no such
   frame (the answer says frame 'pitch') and is drawn as the camera sees it. Only the trail tab's answer carries the
   trail (trail=1): a whole match's is megabytes. */
(function (global) {
'use strict';

const TABS = ['heatmap', 'average', 'trail'];
const BUSY = {heatmap: 'Computing the heatmap', average: 'Computing the average position', trail: 'Computing the movement trail'};
const CURRENT_WINDOW = 300;   // s, the server's five-minute block
const THIRD_TEXT = {own: 'own third', middle: 'middle third', final: 'final third'};
const THIRD_LABEL = {own: 'Own third', middle: 'Middle third', final: 'Final third'};
const SIDE_TEXT = {left: 'left side', centre: 'centre', right: 'right side'};
const MOVE_M = 3;             // m: a smaller move of the average position between the halves is "about the same place"
// Observed-time ramp, readable over the green: transparent -> deep purple -> magenta -> orange -> pale yellow.
const RAMP = [[0, 0, 0, 0, 0], [.12, 59, 15, 112, .45], [.4, 182, 54, 121, .7], [.7, 251, 136, 97, .85], [1, 252, 253, 191, .95]];

function ramp(v) {
  v = Math.max(0, Math.min(1, v));
  for (let i = 1; i < RAMP.length; i++) {
    if (v <= RAMP[i][0]) {
      const [a, b] = [RAMP[i - 1], RAMP[i]], u = (v - a[0]) / (b[0] - a[0] || 1);
      return [a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u, a[3] + (b[3] - a[3]) * u, a[4] + (b[4] - a[4]) * u];
    }
  }
  return RAMP[RAMP.length - 1].slice(1);
}

const clock = t => `${Math.floor(t / 60).toString().padStart(2, '0')}:${Math.floor(t % 60).toString().padStart(2, '0')}`;
const seconds = v => v >= 90 ? `${(v / 60).toFixed(1)} min` : `${v.toFixed(1)} s`;
const percent = v => `${Math.round(100 * v)}%`;
const other = team => (team === 'A' ? 'B' : 'A');

// Where most of the time was (analytics.zones: whole percentages of the thirds and of the sides, as the team attacks).
function mostText(z) {
  const top = (o) => Object.keys(o).reduce((a, b) => (o[b] > o[a] ? b : a));
  const t = top(z.thirds), s = top(z.channels);
  return `${THIRD_TEXT[t]} ${z.thirds[t]}% · ${SIDE_TEXT[s]} ${z.channels[s]}%`;
}

// How the average position moved after halftime (analytics.halftime_change, in metres as the team attacks).
function changeText(ch) {
  const parts = [], [a, b] = ch.sides || [];
  if (Math.abs(ch.forward) >= MOVE_M) parts.push(`${Math.round(Math.abs(ch.forward))} m ${ch.forward > 0 ? 'higher up the pitch' : 'deeper'}`);
  if (a && b && a !== b && a !== 'centre' && b !== 'centre') parts.push(`from the ${a} side to the ${b}`);
  else if (Math.abs(ch.wider) >= MOVE_M) parts.push(`${Math.round(Math.abs(ch.wider))} m ${ch.wider > 0 ? 'wider' : 'more central'}`);
  return parts.length ? parts.join(' · ') : 'about the same place';
}

// An average position in words: in the attacking frame, metres from the team's own goal line and from the middle of
// the pitch's width (left or right as the team attacks); in the camera's frame, its board coordinates.
function placeText(p, pitch, attack) {
  if (!attack) return `X ${p[0].toFixed(2)} · Y ${p[1].toFixed(2)}`;
  const length = (pitch && pitch.length) || 105, width = (pitch && pitch.width) || 68, side = (p[1] - .5) * width, off = Math.round(Math.abs(side));
  return `${Math.round(p[0] * length)} m from own goal · ${off ? `${off} m ${side < 0 ? 'left' : 'right'} of centre` : 'central'}`;
}

// The observed point of a trail (soccer/analytics.trail: segments of t, x, y) at time t: a sample within tol seconds of
// it, or null.
function pointOn(tr, t, tol) {
  for (const s of tr.segments) {
    const ts = s.t;
    if (!ts.length || t < ts[0] - tol || t > ts[ts.length - 1] + tol) continue;
    let lo = 0, hi = ts.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (ts[mid] <= t) lo = mid; else hi = mid - 1; }
    const k = Math.abs(ts[lo] - t) <= tol ? lo : lo + 1 < ts.length && Math.abs(ts[lo + 1] - t) <= tol ? lo + 1 : -1;
    if (k >= 0) return {x: s.x[k], y: s.y[k]};
  }
  return null;
}

// A board geometry (tactical.js geometry(): the pitch and its margin) at `scale` pixels per metre with its top-left
// corner at (x, y): one of the two maps of the halves.
function mapGeometry(scale, x, y) {
  const P = global.Tactical.PITCH, ox = x + P.margin * scale, oy = y + P.margin * scale;
  return {scale, ox, oy, metres: (mx, my) => [ox + mx * scale, oy + my * scale],
          toPx: (nx, ny) => [ox + nx * P.length * scale, oy + ny * P.width * scale],
          playerRadius: Math.max(4, Math.min(13, P.length * scale * .011))};
}

// Two maps in a canvas `width` device pixels wide (dpr of them a CSS pixel): side by side, or one above the other when
// the canvas is narrower than STACK_BELOW CSS pixels (stack). Each map's width and height with the board's margin, the
// gap, the scale, the text sizes (11-16 CSS pixels), the title band above a map and under it the thirds strip (`strip`:
// the heatmap's, in the attacking frame) or a margin, where map n's title band starts (at(n)), and the height all that
// takes.
const STACK_BELOW = 600;
function halvesLayout(width, strip, dpr, stack) {
  const P = global.Tactical.PITCH, css = width / dpr, stacked = !!stack && css < STACK_BELOW;
  const font = Math.round(dpr * Math.min(16, Math.max(11, css * (stacked ? .035 : .0145)))), small = Math.round(font * .86);
  const gap = Math.round(stacked ? font * 1.4 : width * .03), mw = stacked ? width : (width - gap) / 2;
  const scale = mw / (P.length + 2 * P.margin), mh = (P.width + 2 * P.margin) * scale;
  const titleH = Math.round(font * 2.9), stripH = strip ? Math.round(font * 2.6) : Math.round(font * .6), block = titleH + mh + stripH;
  const at = (n) => (stacked ? {x: 0, top: n * (block + gap)} : {x: n * (mw + gap), top: 0});
  return {gap, mw, mh, scale, font, small, titleH, stripH, at, height: Math.ceil(stacked ? 2 * block + gap : block)};
}

class AnalyticsView {
  constructor(options) {
    this.canvas = options.canvas;
    this.ctx = this.canvas.getContext('2d');
    this.notice = options.notice;
    this.status = options.status;
    this.busy = options.busy || null;    // {box, text, sub}: the overlay over the board while an answer is computed (shared with team shape)
    this.legend = options.legend;
    this.insights = options.insights || null;   // the insight panel beside the pitch (rows of label / value)
    this.c = options.controls;
    this.api = options.api;              // async (url) => json
    this.video = options.video;
    this.board = options.board;          // the page's TacticalView: team colours
    this.colourInputs = options.colourInputs || [];
    // the heatmap of each half: two maps side by side on a canvas of their own as wide as the panel (without one, they
    // are drawn on the board's canvas)
    this.halvesCanvas = options.halvesCanvas || null;
    this.result = null; this.info = null; this.view = null;
    this.cache = new Map(); this.data = null; this.dataKey = null; this.loading = null; this.seq = 0; this.pitches = null; this.maps = null;
    this.tab = 'heatmap'; this.layer = null; this.layerKey = null; this.markerKey = null; this.block = null;
    this.paused = false;   // true while another analysis (team shape) owns the shared canvas and panel
    this.c.tabs.forEach(b => b.addEventListener('click', () => this.setTab(b.dataset.tab)));
    this.c.team.addEventListener('change', () => { this.fillPlayers(); this.request(); });
    this.c.player.addEventListener('change', () => this.request());
    this.c.range.addEventListener('change', () => { this.c.custom.hidden = this.c.range.value !== 'custom'; this.request(); });
    for (const input of [this.c.t0, this.c.t1]) input.addEventListener('change', () => this.request());
    this.c.scope.addEventListener('change', () => this.request());
    for (const input of this.colourInputs) input.addEventListener('input', () => this.redraw());
    global.addEventListener('resize', () => this.redraw());
    // The canvas is sized from its CSS width; when the layout gives it another width (the view shown, a grid column,
    // a drawer) the board module resizes and clears it, so the layer is drawn again.
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => { if (this.result) setTimeout(() => this.redraw(), 0); }).observe(this.canvas);
    if (this.halvesCanvas && typeof ResizeObserver === 'function') new ResizeObserver(() => { if (this.result) setTimeout(() => this.redraw(), 0); }).observe(this.halvesCanvas);
    this.setTab('heatmap');
  }

  // ---------- selection ----------
  load(result, info) {
    this.result = result; this.info = info; this.cache.clear(); this.data = null; this.dataKey = null; this.layerKey = null; this.pitches = null;
    this.view = result ? Tactical.create({canvas: this.canvas, controls: {}}) : null;
    if (this.view) this.view.load(result, info);
    this.fillPlayers();
    if (!result) { ++this.seq; this.setBusy(null); this.setNotice('Player analytics appear here after a run.'); this.setStatus(''); this.clear(); this.describe(null, 'Player analytics appear here after a run.'); return; }
    this.request();
  }

  players() {
    const r = this.result;
    if (!r || !r.match) return [];
    const out = [];
    for (const [key, role] of [['players', 'PLAYER'], ['goalkeepers', 'GOALKEEPER']])
      for (const e of r.match[key] || []) if ((e.team === 'A' || e.team === 'B') && e.confirmed !== false) out.push({id: e.id, display: e.display || e.id, team: e.team, role});
    out.sort((a, b) => a.team.localeCompare(b.team) || (a.role !== b.role ? (a.role === 'PLAYER' ? -1 : 1) : a.display.localeCompare(b.display)));
    return out;
  }

  fillPlayers() {
    const keep = this.c.player.value, team = this.c.team.value;
    const list = this.players().filter(p => p.team === team);
    this.c.player.replaceChildren(...list.map(p => { const o = document.createElement('option'); o.value = p.id; o.textContent = p.display || p.id; if (p.display && p.display !== p.id) o.title = `${p.display} (internal id ${p.id})`; return o; }));
    if (list.some(p => p.id === keep)) this.c.player.value = keep;
    this.c.player.disabled = !list.length;
  }

  select(id) {
    // The page selected an identity (roster click): follow it when it is analysable.
    const p = this.players().find(q => q.id === id);
    if (!p) return;
    if (this.c.team.value !== p.team) { this.c.team.value = p.team; this.fillPlayers(); }
    this.c.player.value = id;
    this.request();
  }

  setTab(tab) {
    const changed = this.tab !== tab;
    this.tab = TABS.includes(tab) ? tab : 'heatmap';
    this.c.tabs.forEach(b => { b.classList.toggle('active', b.dataset.tab === this.tab); b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(b.dataset.tab === this.tab)); });
    this.c.scopeWrap.hidden = this.tab !== 'average';
    this.layerKey = null;
    if (changed) { this.canvas.style.animation = 'none'; void this.canvas.offsetWidth; this.canvas.style.animation = ''; }
    this.redraw();
    // the trail tab's answer carries the trail, the heatmap and average tabs' does not
    if (this.result && this.dataKey && this.dataKey !== this.key()) this.request();
  }

  // What a tab's answer is asked for: every tab the attacking frame, the trail tab with the trail.
  frameOf(tab) { return tab === 'trail' ? 'attack+trail' : 'attack'; }

  range() {
    const v = this.c.range.value;
    if (v === 'current') {
      const k = Math.floor(Math.max(0, this.video.currentTime) / CURRENT_WINDOW);
      return {range: 'current', t0: k * CURRENT_WINDOW, t1: (k + 1) * CURRENT_WINDOW};
    }
    if (v === 'custom') {
      const a = Number(this.c.t0.value), b = Number(this.c.t1.value);
      if (Number.isFinite(a) && Number.isFinite(b)) return {range: 'custom', t0: Math.min(a, b), t1: Math.max(a, b)};
    }
    return {range: 'full', t0: null, t1: null};
  }

  key(tab = this.tab) {
    const r = this.range();
    return `${this.c.player.value}|${r.range}|${r.t0}|${r.t1}|${this.c.scope.value}|${this.frameOf(tab)}`;
  }

  async request() {
    if (!this.result) return;
    const player = this.c.player.value;
    // a selection answered at once (no player, or the cache) supersedes an answer still on its way, and its overlay
    if (!player) { ++this.seq; this.setBusy(null); this.data = null; this.dataKey = null; this.setNotice('No confirmed player of this team has pitch positions.'); this.setStatus(''); this.clear(); this.describe(null, 'No confirmed player of this team has pitch positions.'); return; }
    const key = this.key();
    if (this.cache.has(key)) { ++this.seq; this.setBusy(null); this.setStatus(''); this.data = this.cache.get(key); this.dataKey = key; this.layerKey = null; this.redraw(); return; }
    const r = this.range(), seq = ++this.seq;
    const params = new URLSearchParams({player, scope: this.c.scope.value});
    if (r.t0 !== null) { params.set('t0', r.t0); params.set('t1', r.t1); }
    params.set('orient', 'attack');
    if (this.tab === 'trail') params.set('trail', '1');
    this.setStatus('Computing…');
    const who = this.players().find(q => q.id === player);
    this.setBusy(BUSY[this.tab] || 'Computing', [who ? who.display || who.id : null, r.range === 'full' ? 'the whole analysed range' : `${clock(r.t0)}\u2013${clock(r.t1)}`].filter(Boolean).join(' \u00b7 '));
    try {
      const data = await this.api('/api/analytics?' + params.toString());
      if (seq !== this.seq) return;   // a newer selection superseded this one
      this.setBusy(null);
      this.cache.set(key, data);
      // an answer that carries the trail (the trail tab's, or a segment's: the camera's frame, which always carries it)
      // serves every tab
      if (data && (data.trail || (Array.isArray(data.halves) && data.halves.some((h) => h.trail)))) for (const tab of TABS) this.cache.set(this.key(tab), data);
      this.data = data; this.dataKey = key; this.layerKey = null;
      this.redraw();
    } catch (error) {
      if (seq !== this.seq) return;
      this.setBusy(null);
      this.data = null; this.dataKey = null; this.setNotice(error.message); this.setStatus(''); this.clear(); this.describe(null, error.message);
    }
  }

  setPaused(paused) {
    // While paused another analysis (team shape) owns the shared canvas, notice, legend, panel and status line: nothing
    // here writes to them. On resuming, everything is shown again from this view's own state.
    if (paused) this.setBusy(null);      // before it stops writing: the overlay is the other analysis' then
    this.paused = !!paused;
    if (this.paused) { this.showHalves(false); return; }   // the other analysis draws on the board's canvas
    this.layerKey = null;
    if (!this.result) { this.setNotice('Player analytics appear here after a run.'); this.setStatus(''); this.clear(); this.describe(null, 'Player analytics appear here after a run.'); return; }
    if (!this.data) { this.request(); return; }
    this.redraw();
  }

  // ---------- drawing ----------
  setNotice(text) { if (this.paused) return; if (this.notice.textContent !== text) { this.notice.textContent = text; this.notice.hidden = !text; } }
  setStatus(text) { if (this.paused) return; if (this.status.textContent !== text) this.status.textContent = text; }
  setBusy(text, sub) {
    // The overlay over the board (index.html #anBusy) while an answer is computed; it fades in after a moment, so a
    // cached or quick answer never shows it. Team shape shares it (box.dataset.owner says whose it is).
    const b = this.busy;
    if (!b || !b.box || this.paused) return;
    if (!text) { if (!b.box.hidden && b.box.dataset.owner === 'player') b.box.hidden = true; return; }
    b.box.dataset.owner = 'player';
    if (b.text && b.text.textContent !== text) b.text.textContent = text;
    if (b.sub && b.sub.textContent !== (sub || '')) b.sub.textContent = sub || '';
    if (b.box.hidden) b.box.hidden = false;
  }
  clear() { if (this.paused) return; this.showHalves(false); if (this.view) { this.view.resize(); const g = this.view.geometry(); this.ctx.clearRect(0, 0, g.width, g.height); this.ctx.drawImage(this.view.drawPitch(g), 0, 0); } else this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height); this.legend.replaceChildren(); }
  colours() { return this.board ? this.board.colours : {A: '#b98cff', B: '#f6b564'}; }

  // The frame the shown tab's positions are laid out in (the answer's: 'attack' or 'pitch'), and the goal ends the board
  // then names: in the attacking frame the drawn team defends the left goal; else the board's own (null).
  frameFor(d) { return !d ? null : this.tab === 'average' ? d.averagesFrame || null : d.frame || null; }
  endsFor(d) {
    const f = this.frameFor(d);
    return f && f.kind === 'attack' && f.attacksRight ? {left: f.attacksRight, right: other(f.attacksRight)} : null;
  }

  // The board's pitch naming these goal ends ({} none, null the board's own), drawn once per size.
  pitchFor(g, ends) {
    const k = `${g.width}x${g.height}|${ends ? `${ends.left || '-'}${ends.right || '-'}` : 'board'}`;
    if (!this.pitches || this.pitches.size > 8) this.pitches = new Map();
    if (!this.pitches.has(k)) this.pitches.set(k, this.view.drawPitch(g, ends || undefined));
    return this.pitches.get(k);
  }

  // The halves' canvas shown in place of the board's (the board then as wide as the panel), or the board's again.
  showHalves(on) {
    const hc = this.halvesCanvas;
    if (!hc || hc.hidden === !on) return;
    hc.hidden = !on; this.canvas.hidden = !!on;
    const board = this.canvas.parentElement;
    if (board && board.classList) board.classList.toggle('halves', !!on);
    this.layerKey = null;
  }

  // Over both halves of a full match each tab is drawn as two maps, one per half (the average and trail tabs need the
  // halves' averages and trails: an answer without them is drawn as one map, as before).
  halvesShown(d) {
    if (!d || !d.player || !Array.isArray(d.halves) || d.halves.length < 2) return false;
    if (this.tab === 'average') return d.halves.every((h) => Array.isArray(h.averages));
    if (this.tab === 'trail') return d.halves.every((h) => h.trail && Array.isArray(h.trail.segments));
    return true;
  }

  redraw() {
    if (!this.view || this.paused) return;
    const d = this.data, ok = !!(d && d.player);
    const halves = ok && this.halvesShown(d);
    this.showHalves(halves);
    if (halves && this.halvesCanvas) { this.redrawHalves(d); return; }
    this.view.resize();
    const g = this.view.geometry(), colours = this.colours();
    const key = `${this.tab}|${this.canvas.width}|${colours.A}|${colours.B}|${d ? `${this.key()}|${this.dataKey}` : 'none'}`;
    if (key !== this.layerKey) {
      this.layerKey = key;
      this.layer = document.createElement('canvas'); this.layer.width = g.width; this.layer.height = g.height;
      const c = this.layer.getContext('2d');
      if (!halves) c.drawImage(this.pitchFor(g, ok ? this.endsFor(d) : null), 0, 0);
      this.legend.replaceChildren();
      this.maps = null;   // the halves' maps (where the trail's dot goes), when they are drawn
      if (ok) {
        if (halves) this.maps = this.drawHalves(c, d, g.width, g.height);
        else if (this.tab === 'heatmap') this.drawHeatmap(c, g, d);
        else if (this.tab === 'average') this.drawAverages(c, g, d);
        else this.drawTrail(c, g, d);
      }
      this.describe(d);
      this.markerKey = null;
    }
    this.ctx.clearRect(0, 0, g.width, g.height);
    this.ctx.drawImage(this.layer, 0, 0);
    if (this.tab === 'trail') this.drawMarker(this.ctx, this.markerAt(this.video.currentTime));
  }

  describe(d, message) {
    if (this.paused) return;
    const panel = this.insights;
    const empty = text => { if (panel) { panel.replaceChildren(); const p = document.createElement('p'); p.className = 'an-empty'; p.textContent = text; panel.append(p); } };
    if (!d && message) { empty(message); return; }
    if (!d) { this.setNotice(this.loading ? '' : 'Choose a player.'); empty('Choose a player to see their observed coverage, duration and samples.'); this.setStatus(''); return; }
    if (!d.player) { this.setNotice('This identity is not analysable (not a confirmed team player or goalkeeper).'); empty('This identity is not a confirmed team player or goalkeeper.'); this.setStatus(''); return; }
    const cov = d.coverage, r = d.range, ex = d.excluded || {};
    const dropped = (ex.lowPitchConfidence || 0) + (ex.offPitch || 0) + (ex.clipped || 0);
    if (panel) {
      panel.replaceChildren();
      const who = document.createElement('div'); who.className = 'who'; who.textContent = d.player.display;
      if (d.player.display !== d.player.id) { const small = document.createElement('small'); small.textContent = d.player.id; who.append(small); }
      const team = document.createElement('div'); team.className = 'team';
      const sw = document.createElement('i'); sw.style.background = this.colours()[d.player.team] || '#8d99a6';
      team.append(sw, document.createTextNode(`Team ${d.player.team} · ${d.player.role === 'GOALKEEPER' ? 'goalkeeper' : 'outfield player'}`));
      panel.append(who, team);
      const rows = [['Selected interval', `${clock(r.t0)} – ${clock(r.t1)}`], ['Observed duration', seconds(cov.observedSeconds)],
                    ['Observed coverage', `${Math.round(cov.coverage * 100)}%`, cov.low], ['Position samples', cov.samples.toLocaleString()]];
      if (this.tab === 'heatmap' && d.heatmap) {
        const hm = d.heatmap, halves = Array.isArray(d.halves) && d.halves.length > 1 ? d.halves : null;
        if (hm.area) rows.push(['Coloured area', halves ? `${percent(hm.area.share)} of each half's time` : `${percent(hm.area.share)} of the time · ${percent(hm.area.pitchShare)} of the pitch`]);
        else rows.push(['Peak occupancy', `${hm.max.toFixed(1)} s per ${hm.cell} m cell`]);
        // per half: how much of it was seen and where most of its time was (thirds and sides as the team attacks)
        for (const h of halves || []) rows.push([`${h.label} seen`, `${seconds(h.coverage.observedSeconds)} · ${percent(h.coverage.coverage)}`, h.coverage.low]);
        for (const h of halves || []) if (h.zones) rows.push([`Most time, ${h.label.toLowerCase()}`, mostText(h.zones)]);
        if (!halves && d.zones) rows.push(['Most time', mostText(d.zones)]);
        if (halves && d.halftimeChange) rows.push(['Average position after halftime', changeText(d.halftimeChange), d.halftimeChange.low]);
        rows.push(['Smoothing', `${hm.sigma} m`]);
      }
      if (this.tab === 'average') {
        // the player's average (in words in the attacking frame), and over both halves each half's with how much of the
        // half he was seen and how his average moved after halftime; how many players each map shows
        const halves = this.halvesShown(d) ? d.halves : null, attack = !!(d.frame && d.frame.kind === 'attack');
        if (d.average && d.average.position) rows.push(['Average position', placeText(d.average.position, d.pitch, attack)]);
        for (const h of halves || []) rows.push([`${h.label} seen`, `${seconds(h.coverage.observedSeconds)} · ${percent(h.coverage.coverage)}`, h.coverage.low]);
        for (const h of halves || []) if (h.average) rows.push([`Average, ${h.label.toLowerCase()}`, placeText(h.average, d.pitch, attack)]);
        if (halves && d.halftimeChange) rows.push(['Average position after halftime', changeText(d.halftimeChange), d.halftimeChange.low]);
        if (halves) rows.push(['Players shown', halves.map((h) => `${(h.averages || []).filter((a) => a.position).length} ${h.label.toLowerCase()}`).join(' · ')]);
        else if (d.average && d.average.position) rows.push(['Players shown', String((d.averages || []).length)]);
      }
      if (this.tab === 'trail' && this.halvesShown(d)) {
        // per half: how much of it was seen, the distance along the drawn path and the gaps left undrawn
        for (const h of d.halves) rows.push([`${h.label} seen`, `${seconds(h.coverage.observedSeconds)} · ${percent(h.coverage.coverage)}`, h.coverage.low]);
        const each = (fn) => d.halves.map((h) => `${fn(h.trail)} ${h.label.toLowerCase()}`).join(' · ');
        rows.push(['Distance observed', each((tr) => `${Math.round(tr.metres).toLocaleString()} m`)],
                  ['Gaps (not drawn)', each((tr) => String(tr.breaks.length))]);
      } else if (this.tab === 'trail' && d.trail) rows.push(['Observed segments', String(d.trail.segments.length)], ['Distance observed', `${d.trail.metres} m`], ['Gaps (not drawn)', `${d.trail.breaks.length} · ${seconds(d.trail.unseenSeconds)} unseen`]);
      // Player Identity V2: how this player was put together from the tracker's fragments, and a confirmed shirt number
      const idt = d.player.identity;
      if (idt && typeof idt === 'object') {
        const how = idt.how === 'joined by you' ? 'joined by you' : idt.how === 'joined automatically' ? 'joined automatically' : 'one fragment';
        const state = {confirmed: 'confirmed by you', high: 'sure', estimate: 'an estimate', unresolved: 'unresolved'}[idt.state] || '';
        rows.push(['Identity', `${idt.fragments > 1 ? `${idt.fragments} fragments, ${how}` : how}${state ? ` · ${state}` : ''}`]);
        if (idt.numberState === 'confirmed' && idt.number) rows.push(['Shirt number', `#${idt.number}`]);
      }
      for (const [label, value, low] of rows) {
        const kv = document.createElement('div'); kv.className = 'kv';
        const l = document.createElement('span'); l.textContent = label;
        const v = document.createElement('b'); v.textContent = value; if (low) v.className = 'low';
        kv.append(l, v); panel.append(kv);
      }
    }
    const notes = [];
    if (!cov.samples) notes.push('Not enough observed positions for this player in the selected range.');
    else if (cov.low) notes.push(`Low coverage: this ${this.tab === 'heatmap' ? 'heatmap' : this.tab === 'average' ? 'average' : 'trail'} describes only the observed ${Math.round(cov.coverage * 100)}% of the interval, not where the player was in between.`);
    // The registration behind the positions (the server's time-weighted shares, soccer/analytics.quality; the average
    // tab speaks for every player it draws): said when a MEDIUM registration holds most of the observed time, with the
    // measured share and nothing more (a run without keyframes is capped at MEDIUM).
    const q = (this.tab === 'average' && d.averagesQuality) || d.quality;
    if (q && q.mostlyMedium) {
      const share = `${Math.round(q.medium * 100)}%`;
      notes.push(`${this.tab === 'average' && d.averagesQuality ? `Of the drawn players' observed time, ${share}` : `${share} of this observed time`} comes from positions the pitch registration places with only medium confidence (not high), so these positions are less certain.`);
    }
    if (this.tab === 'average' && d.average && d.average.position) notes.push('An average is a summary of the observed positions, not a place the player stood.');
    // said in words, without the count of samples (audit UIX-13: 'Samples excluded 1,341' was debug text)
    if (dropped) notes.push('Some positions were left out: PitchIQ could not place them on the pitch reliably.');
    this.setStatus(notes.join(' '));
    this.setNotice(!cov.samples ? 'Not enough observed positions for this player.' : '');
  }

  drawHeatmap(c, g, d) {
    const hm = d.heatmap;
    if (!hm || !hm.max) return;
    this.drawHeat(c, g, d.pitch, hm);
    const f = d.frame;
    if (f && f.kind === 'attack') this.arrow(c, g, 'attacking');
    this.heatLegend(hm, f && f.kind === 'attack' ? `Team ${f.attacksRight} attacking to the right.` : '');
  }

  // The heatmap over the pitch of geometry g. The cells at or above the coloured area's level (hm.area: the busiest
  // cells holding its share of the time) are coloured from clear at that level to the brightest at the map's busiest
  // cell; the rest is left clear. An answer without `area` (an older server) colours every cell on a square-root
  // scale, as before.
  drawHeat(c, g, pitch, hm) {
    const img = document.createElement('canvas'); img.width = hm.cols; img.height = hm.rows;
    const ic = img.getContext('2d'), px = ic.createImageData(hm.cols, hm.rows);
    const level = hm.area ? hm.area.level : null, span = level === null ? hm.max : Math.max(1e-12, hm.max - level);
    for (let j = 0; j < hm.rows; j++) for (let i = 0; i < hm.cols; i++) {
      const v = hm.grid[j][i];
      const u = level === null ? Math.sqrt(v / hm.max) : (v > 0 && v >= level ? (v - level) / span : -1);
      if (u < 0) continue;   // left clear
      const [r, gg, b, a] = ramp(u);
      const k = 4 * (j * hm.cols + i);
      px.data[k] = r; px.data[k + 1] = gg; px.data[k + 2] = b; px.data[k + 3] = Math.round(a * 255);
    }
    ic.putImageData(px, 0, 0);
    const [x0, y0] = g.metres(0, 0), L = pitch.length * g.scale, W = pitch.width * g.scale;
    c.save(); c.imageSmoothingEnabled = true; c.imageSmoothingQuality = 'high';
    c.drawImage(img, 0, 0, hm.cols, hm.rows, x0, y0, L, W);
    c.restore();
  }

  // Legend: the colour ramp and what is coloured (an older answer without `area`: observed time per cell as before).
  heatLegend(hm, note) {
    const bar = document.createElement('div'); bar.className = 'heatbar';
    const stops = RAMP.map(s => `rgba(${Math.round(s[1])},${Math.round(s[2])},${Math.round(s[3])},${Math.max(.15, s[4])}) ${Math.round(s[0] * 100)}%`).join(',');
    bar.style.background = `linear-gradient(90deg, ${stops})`;
    const lo = document.createElement('span'), hi = document.createElement('span'), text = document.createElement('span');
    text.className = 'muted';
    if (hm.area) {
      lo.textContent = 'less time'; hi.textContent = 'more';
      text.textContent = `Coloured: where the player spent ${percent(hm.area.share)} of the observed time. The rest, spread thinly over the pitch, is left clear.${note ? ` ${note}` : ''}`;
    } else {
      lo.textContent = 'less observed time'; hi.textContent = `more (${hm.max.toFixed(1)} s per ${hm.cell} m cell, smoothed ${hm.sigma} m)`;
    }
    this.legend.append(lo, bar, hi);
    if (text.textContent) this.legend.append(text);
  }

  // The attacking direction along the far touchline of the pitch of geometry g (teamshape.js draws the same arrow).
  arrow(c, g, text, size) {
    const [ax, ay] = g.toPx(.43, .035), [bx, by] = g.toPx(.57, .035);
    c.save(); c.strokeStyle = '#ffffffb3'; c.fillStyle = '#ffffffb3'; c.lineWidth = Math.max(1.5, g.scale * .16);
    c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.stroke();
    const ang = Math.atan2(by - ay, bx - ax), head = Math.max(6, g.scale * .9);
    c.beginPath(); c.moveTo(bx, by); c.lineTo(bx - head * Math.cos(ang - .45), by - head * Math.sin(ang - .45)); c.lineTo(bx - head * Math.cos(ang + .45), by - head * Math.sin(ang + .45)); c.closePath(); c.fill();
    c.font = `${size || Math.max(10, Math.round(g.playerRadius * .95))}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'bottom';
    c.fillText(text, (ax + bx) / 2, Math.min(ay, by) - 4);
    c.restore();
  }

  // Two maps side by side, first half and second half (the answer's `halves`), each with its title, its time, the goal
  // ends, and in the attacking frame the arrow and the thirds (drawHalves). The halves on their own canvas: as wide as
  // the panel, as tall as the two maps with their titles and strips; drawn once into a layer, which the trail's dot is
  // drawn over (paintHalves).
  redrawHalves(d) {
    const hc = this.halvesCanvas, dpr = Math.min(3, global.devicePixelRatio || 1), f = this.frameFor(d) || {};
    const width = Math.max(Math.round(280 * dpr), Math.round((hc.clientWidth || this.canvas.clientWidth || 960) * dpr));
    const height = halvesLayout(width, this.tab === 'heatmap' && f.kind === 'attack' && !!f.attacksRight, dpr, true).height;
    if (hc.width !== width || hc.height !== height) { hc.width = width; hc.height = height; this.layerKey = null; }
    const colours = this.colours(), key = `halves|${this.tab}|${width}|${colours.A}|${colours.B}|${this.key()}|${this.dataKey}`;
    if (key !== this.layerKey) {
      this.layerKey = key;
      this.layer = document.createElement('canvas'); this.layer.width = width; this.layer.height = height;
      this.legend.replaceChildren();
      this.maps = this.drawHalves(this.layer.getContext('2d'), d, width, height, true);
      this.describe(d);
      this.markerKey = null;
    }
    this.paintHalves();
  }

  // The halves' canvas: the drawn maps and, on the trail tab, the dot at the video's time on the map of its half.
  paintHalves(t = this.video.currentTime) {
    const hc = this.halvesCanvas, c = hc.getContext('2d');
    c.clearRect(0, 0, hc.width, hc.height);
    c.drawImage(this.layer, 0, 0);
    if (this.tab === 'trail') this.drawMarker(c, this.markerAt(t));
  }

  // The board's pitch at a map's scale, without goal names (the maps name them at their own size): drawn by the board
  // (tactical.js drawPitch, into a layer of the board canvas's size) at the largest scale up to `scale` that fits.
  mapPitch(scale) {
    const P = global.Tactical.PITCH, cw = this.canvas.width || 960, ch = this.canvas.height || 645;
    const s = Math.min(scale, cw / (P.length + 2 * P.margin), ch / (P.width + 2 * P.margin));
    const key = `map|${cw}x${ch}|${s.toFixed(4)}`;
    if (!this.pitches || this.pitches.size > 8) this.pitches = new Map();
    if (!this.pitches.has(key)) this.pitches.set(key, {layer: this.view.drawPitch(mapGeometry(s, 0, 0), {}), w: (P.length + 2 * P.margin) * s, h: (P.width + 2 * P.margin) * s});
    return this.pitches.get(key);
  }

  // Two maps in a canvas width x height, first half and second half (the answer's `halves`; one above the other on a
  // narrow canvas when `stack`), each with its title and time, the goal ends, and in the attacking frame the arrow and
  // the thirds. The heatmap tab draws the half's heatmap, the time the player was seen and under the map the share of
  // that time in each third; the average tab the half's average positions (the scope's players, h.averages) and how
  // many players, or for the player alone the time he was seen; the trail tab the half's observed path (h.trail) and
  // the time he was seen. Returns each map's time range, geometry, trail and mark size (where the trail's dot goes).
  drawHalves(c, d, width, height, stack) {
    const tab = this.tab, average = tab === 'average', halves = d.halves.slice(0, 2), f = this.frameFor(d) || {}, attack = f.kind === 'attack' && !!f.attacksRight;
    const L = halvesLayout(width, attack && tab === 'heatmap', Math.min(3, global.devicePixelRatio || 1), stack), base = Math.max(0, Math.round((height - L.height) / 2));
    const {font, small, mw, mh} = L, blank = this.mapPitch(L.scale), alone = this.c.scope.value === 'selected', maps = [];
    const unseen = (x, y, text) => {
      c.save(); c.fillStyle = '#0d151299'; c.fillRect(x, y, mw, mh);
      c.font = `${font}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillStyle = '#d9e3dc';
      c.fillText(text, x + mw / 2, y + mh / 2); c.restore();
    };
    halves.forEach((h, n) => {
      const {x, top: at} = L.at(n), top = base + at, y = top + L.titleH, gm = mapGeometry(L.scale, x, y);
      const radius = Math.max(gm.playerRadius, Math.round(small * .5));   // a marker's size on the map, readable at any width
      c.drawImage(blank.layer, 0, 0, blank.w, blank.h, x, y, mw, mh);
      const cov = h.coverage || {}, list = average ? (h.averages || []).filter((a) => a.position) : [];
      let sub = `${clock(h.t0)}–${clock(h.t1)} · seen ${seconds(cov.observedSeconds || 0)} (${percent(cov.coverage || 0)})`, low = cov.low;
      maps.push({t0: h.t0, t1: h.t1, g: gm, trail: tab === 'trail' ? h.trail : null, radius});
      if (tab === 'trail') {
        if (attack) this.thirdLines(c, gm, d.pitch);   // under the path
        if (h.trail && h.trail.segments.length) this.drawPath(c, gm, h.trail, this.colours()[d.player.team] || '#8d99a6', radius);
        else unseen(x, y, 'Not seen in this half');
        if (attack) this.arrow(c, gm, 'attacking', small);
      } else if (average) {
        if (attack) this.thirdLines(c, gm, d.pitch);   // under the markers
        // the markers at the map's size: the labels without the coverage (a dashed marker says it is low)
        if (list.length) this.drawMarkers(c, gm, list, d, {radius, font: Math.round(small * .85), plain: true});
        else unseen(x, y, alone ? 'Not seen in this half' : 'No player seen in this half');
        if (attack) this.arrow(c, gm, `Team ${f.attacksRight} attacking`, small);
        if (!alone) {
          const k = list.filter((a) => a.low).length;
          sub = `${clock(h.t0)}–${clock(h.t1)} · ${list.length} player${list.length === 1 ? '' : 's'}${k ? ` · ${k} seen less than half the time` : ''}`;
          low = false;
        }
      } else {
        const hm = h.heatmap;
        if (hm && hm.max > 0) this.drawHeat(c, gm, d.pitch, hm);
        else unseen(x, y, 'Not seen in this half');
        if (attack) { this.thirdLines(c, gm, d.pitch); this.arrow(c, gm, 'attacking', small); }
      }
      const ends = attack ? {left: f.attacksRight, right: other(f.attacksRight)} : (h.ends && h.ends.left ? h.ends : null);
      if (ends) this.endLabels(c, gm, d.pitch, ends, small);
      c.save(); c.textAlign = 'left'; c.textBaseline = 'alphabetic';
      c.font = `600 ${font}px system-ui, sans-serif`; c.fillStyle = '#eef3f0'; c.fillText(h.label, x + 2, top + font);
      c.font = `${small}px system-ui, sans-serif`; c.fillStyle = low ? '#f0b54a' : '#a9b6b0';
      c.fillText(sub, x + 2, top + font + Math.round(small * 1.5));
      c.restore();
      if (tab === 'heatmap' && attack && h.zones) this.drawThirds(c, gm, d.pitch, h.zones.thirds, y + mh + Math.round(font * .4), Math.round(font * 1.9), small);
    });
    if (tab === 'trail') {
      const note = document.createElement('span'); note.className = 'muted';
      const gaps = halves.map((h) => (h.trail ? h.trail.breaks.length : 0));
      note.textContent = `${d.player.display}'s observed path in each half: solid where the player was seen on consecutive frames; nothing is drawn across the ${gaps[0]} gap${gaps[0] === 1 ? '' : 's'} of the first half and the ${gaps[1]} of the second (no route is invented). ` +
        `${attack ? `Both halves are laid out with Team ${f.attacksRight} attacking to the right (where it attacked left, the path is turned round).` : 'Each half is drawn as the camera saw it (which way the teams attacked is not known).'} ` +
        'Arrowheads show the direction; the white dot follows the video on the map of its half.';
      this.legend.append(note);
      return maps;
    }
    if (average) {
      const note = document.createElement('span'); note.className = 'muted';
      const both = this.c.scope.value === 'both';
      note.textContent = `${!attack ? 'Each half is drawn as the camera saw it (which way the teams attacked is not known).' :
        both ? 'Both halves are laid out with Team A attacking to the right and Team B to the left (where a team attacked the other way, its positions are turned round), so the two maps compare like with like.' :
        `Both halves are laid out with Team ${f.attacksRight} attacking to the right (where it attacked left, its positions are turned round), so the two maps compare like with like.`} ` +
        `${alone ? 'Each marker is the player\'s' : 'Each marker is a player\'s'} average position in that half; a dashed one: seen for less than half of the half.`;
      this.legend.append(note);
      return maps;
    }
    const hm = halves.find((h) => h.heatmap && h.heatmap.area);
    if (hm) this.heatLegend(hm.heatmap, attack ? `Both halves are drawn with Team ${f.attacksRight} attacking to the right; the strips under the maps give the share of the seen time in each third.` :
      'Each half is drawn as the camera saw it (which way the teams attacked is not known).');
    return maps;
  }

  // Dashed lines at the thirds of the pitch's length (the attacking frame: own, middle and final third).
  thirdLines(c, g, pitch) {
    c.save(); c.strokeStyle = '#ffffff59'; c.lineWidth = Math.max(1, g.scale * .12); c.setLineDash([g.scale * .9, g.scale * .9]);
    for (const k of [1, 2]) { const [x, y0] = g.metres(pitch.length * k / 3, 0), [, y1] = g.metres(0, pitch.width); c.beginPath(); c.moveTo(x, y0); c.lineTo(x, y1); c.stroke(); }
    c.restore();
  }

  // "Team A goal" under each goal of the pitch of geometry g, at the given text size (tactical.js names them at its own).
  endLabels(c, g, pitch, ends, size) {
    c.save(); c.font = `${size}px system-ui, sans-serif`; c.fillStyle = '#c9d6ce'; c.textAlign = 'center'; c.textBaseline = 'top';
    const y = g.metres(0, pitch.width)[1] + Math.max(2, g.scale * .6);
    if (ends.left) c.fillText(`Team ${ends.left} goal`, g.metres(9, 0)[0], y);
    if (ends.right) c.fillText(`Team ${ends.right} goal`, g.metres(pitch.length - 9, 0)[0], y);
    c.restore();
  }

  // Under a map: the share of the seen time in each third, each under its third of the pitch.
  drawThirds(c, g, pitch, thirds, y, h, size) {
    const [x0] = g.metres(0, 0), third = pitch.length * g.scale / 3;
    c.save(); c.font = `${size}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle';
    ['own', 'middle', 'final'].forEach((key, i) => {
      const v = thirds[key] || 0, x = x0 + i * third;
      c.fillStyle = `rgba(57, 201, 120, ${(.1 + .55 * v / 100).toFixed(3)})`;   // the stronger, the more of the time
      c.fillRect(x + 1, y, third - 2, h);
      let label = `${THIRD_LABEL[key]} ${v}%`;
      if (c.measureText(label).width > third - 8) label = `${v}%`;
      c.fillStyle = '#eef3f0'; c.fillText(label, x + third / 2, y + h / 2);
    });
    c.restore();
  }

  // A player's average-position marker of radius r: dashed and fainter when the coverage is low, ringed when
  // selected, "GK" on a goalkeeper's.
  marker(c, g, a, colour, r, selected) {
    const [x, y] = g.toPx(a.position[0], a.position[1]);
    r *= selected ? 1.15 : 1;
    c.save();
    c.lineWidth = Math.max(1, r * .16); c.fillStyle = a.low ? colour + '99' : colour; c.strokeStyle = '#0d1a24b8';
    if (a.low) c.setLineDash([r * .5, r * .4]);
    c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill(); c.stroke(); c.setLineDash([]);
    if (selected) { c.strokeStyle = '#ffffff'; c.beginPath(); c.arc(x, y, r * 1.5, 0, Math.PI * 2); c.stroke(); }
    if (a.role === 'GOALKEEPER') { c.font = `bold ${Math.round(r * .95)}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillStyle = '#ffffff'; c.fillText('GK', x, y + r * .05); }
    c.restore();
  }

  // The average positions of `list` on the pitch of geometry g (the most seen drawn on top, the selected player ringed
  // and on top of all) and their labels: the selected player's first, then the most seen, each at the first place
  // around its marker (above, below, right, left) that covers no other label or marker, else no other label; left out
  // where every place would cover another label (in a crowd, overlapping labels were unreadable). options: radius and
  // font size in pixels (else from the geometry's player radius); plain: no coverage in the labels.
  drawMarkers(c, g, list, d, options = {}) {
    const colours = this.colours(), r = options.radius || g.playerRadius, size = options.font || Math.max(9, Math.round(r * .95));
    const selected = (a) => a.id === d.player.id && list.length > 1, seen = (a) => a.coverage || 0;
    const at = list.map((a) => g.toPx(a.position[0], a.position[1]));
    const index = list.map((a, i) => i);
    index.slice().sort((i, j) => (selected(list[i]) - selected(list[j])) || (seen(list[i]) - seen(list[j])))
      .forEach((i) => this.marker(c, g, list[i], colours[list[i].team] || '#8d99a6', r, selected(list[i])));
    const dots = at.map(([x, y]) => [x - r, y - r, x + r, y + r]), labels = [];
    const hits = (b, boxes, skip) => boxes.some((o, k) => k !== skip && b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
    c.save(); c.font = `${size}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'alphabetic';
    c.lineWidth = 3; c.strokeStyle = '#07131bcc'; c.fillStyle = '#f4f7f4';
    for (const i of index.slice().sort((i, j) => (selected(list[j]) - selected(list[i])) || (seen(list[j]) - seen(list[i])))) {
      const a = list[i], text = a.display + (a.low && !options.plain ? ` · ${Math.round(a.coverage * 100)}%` : '');
      if (!text) continue;
      const [x, y] = at[i], off = r * (selected(a) ? 1.725 : 1) + 2, w = c.measureText(text).width, h = size;
      const box = ([lx, ly]) => [lx - w / 2 - 1, ly - h * .8, lx + w / 2 + 1, ly + h * .2];   // centre x, baseline y
      const places = [[x, y - off - 1], [x, y + off + h * .85], [x + off + 2 + w / 2, y + h * .35], [x - off - 2 - w / 2, y + h * .35]];
      const spot = places.find((p) => !hits(box(p), labels) && !hits(box(p), dots, i)) || places.find((p) => !hits(box(p), labels));
      if (!spot) continue;
      labels.push(box(spot));
      c.strokeText(text, spot[0], spot[1]); c.fillText(text, spot[0], spot[1]);
    }
    c.restore();
  }

  drawAverages(c, g, d) {
    const list = (d.averages || []).filter(a => a.position);
    if (!list.length) return;
    const f = d.averagesFrame;
    if (f && f.kind === 'attack' && f.attacksRight) {
      // a full match: laid out the same way in both halves (positions turned round where the team attacked left)
      this.arrow(c, g, `Team ${f.attacksRight} attacking`);
      const note = document.createElement('span'); note.className = 'muted';
      note.textContent = this.c.scope.value === 'both' ?
        'Laid out with Team A attacking to the right and Team B to the left in both halves (where a team attacked the other way, its positions are turned round), so an average is a place on the team\'s own pitch, not a mix of the two ends.' :
        `Laid out with Team ${f.attacksRight} attacking to the right in both halves (where it attacked left, its positions are turned round), so an average is a place on the team's own pitch, not a mix of the two ends.`;
      this.legend.append(note);
    }
    this.drawMarkers(c, g, list, d);
    if (list.length === 1 && list[0].id === d.player.id) {
      const lines = [f && f.kind === 'attack' ? `Average position of ${d.player.display}: ${placeText(list[0].position, d.pitch, true)}` :
                     `Average pitch position of ${d.player.display}: X = ${list[0].position[0].toFixed(2)}, Y = ${list[0].position[1].toFixed(2)}`,
                     'A mathematical summary of the observed positions, not a place the player stood.'];
      c.font = `${Math.max(10, g.scale * 1.6)}px system-ui, sans-serif`; c.textAlign = 'left'; c.fillStyle = '#e8edf0';
      lines.forEach((l, i) => c.fillText(l, g.ox, g.oy * .55 + i * g.scale * 1.9));
    }
  }

  // The single map's trail (a range within one half, or a segment): the observed path, and in the attacking frame the
  // direction of play.
  drawTrail(c, g, d) {
    const tr = d.trail;
    if (!tr || !tr.segments.length) return;
    this.drawPath(c, g, tr, this.colours()[d.player.team] || '#8d99a6');
    const f = d.frame, attack = !!(f && f.kind === 'attack' && f.attacksRight);
    if (attack) this.arrow(c, g, 'attacking');
    const note = document.createElement('span'); note.className = 'muted';
    note.textContent = `${d.player.display}'s observed path: solid where the player was seen on consecutive frames; nothing is drawn across the ${tr.breaks.length} gap${tr.breaks.length === 1 ? '' : 's'} (no route is invented). ` +
      `${attack ? `Laid out with Team ${f.attacksRight} attacking to the right (where it attacked left, the path is turned round). ` : ''}Arrowheads show the direction; the white dot follows the video.`;
    this.legend.append(note);
  }

  // An observed path on the pitch of geometry g: its segments (nothing drawn across a gap), arrowheads every ~8 m, a
  // hollow dot at each end of a segment, START and END (radius: the size of the marks in pixels, else the geometry's
  // player radius).
  drawPath(c, g, tr, colour, radius) {
    const r = radius || g.playerRadius, width = Math.max(2, r * .45);
    c.save(); c.lineJoin = 'round'; c.lineCap = 'round';
    for (const s of tr.segments) {
      if (s.x.length < 2) { const [x, y] = g.toPx(s.x[0], s.y[0]); c.fillStyle = colour; c.beginPath(); c.arc(x, y, width, 0, Math.PI * 2); c.fill(); continue; }
      c.beginPath();
      s.x.forEach((sx, i) => { const [x, y] = g.toPx(sx, s.y[i]); if (i) c.lineTo(x, y); else c.moveTo(x, y); });
      c.lineWidth = width + 3; c.strokeStyle = '#0b1520aa'; c.stroke();
      c.lineWidth = width; c.strokeStyle = colour; c.stroke();
      // Direction ticks every ~8 m along the segment.
      let since = 0;
      for (let i = 1; i < s.x.length; i++) {
        const [ax, ay] = g.toPx(s.x[i - 1], s.y[i - 1]), [bx, by] = g.toPx(s.x[i], s.y[i]);
        since += Math.hypot(bx - ax, by - ay);
        if (since < 8 * g.scale) continue;
        since = 0;
        const angle = Math.atan2(by - ay, bx - ax), h = width * 1.6;
        c.fillStyle = '#ffffffdd'; c.beginPath();
        c.moveTo(bx, by); c.lineTo(bx - h * Math.cos(angle - .5), by - h * Math.sin(angle - .5)); c.lineTo(bx - h * Math.cos(angle + .5), by - h * Math.sin(angle + .5)); c.closePath(); c.fill();
      }
      // The ends of a segment next to a gap: a small hollow dot where the player was last and next seen.
      for (const k of [0, s.x.length - 1]) {
        const [x, y] = g.toPx(s.x[k], s.y[k]);
        c.lineWidth = Math.max(1, width * .5); c.strokeStyle = '#ffffffbb'; c.fillStyle = '#0b1520';
        c.beginPath(); c.arc(x, y, width * .9, 0, Math.PI * 2); c.fill(); c.stroke();
      }
    }
    const mark = (p, text, fill) => {
      const [x, y] = g.toPx(p.x, p.y);
      c.lineWidth = Math.max(1.5, r * .18); c.fillStyle = fill; c.strokeStyle = '#ffffff';
      c.beginPath(); c.arc(x, y, r * .95, 0, Math.PI * 2); c.fill(); c.stroke();
      c.font = `bold ${Math.round(r * .9)}px system-ui, sans-serif`; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillStyle = '#ffffff'; c.fillText(text, x, y + r * .05);
      c.font = `${Math.max(9, Math.round(r * .85))}px system-ui, sans-serif`; c.textBaseline = 'alphabetic';
      const label = `${text === 'S' ? 'START' : 'END'} ${clock(p.t)}`;
      c.lineWidth = 3; c.strokeStyle = '#07131bcc'; c.strokeText(label, x, y - r - 4); c.fillStyle = '#f4f7f4'; c.fillText(label, x, y - r - 4);
    };
    mark(tr.start, 'S', '#2f9e5b'); mark(tr.end, 'E', '#c04a4a');
    c.restore();
  }

  // The player's observed position at the video time on the drawn trail, nothing when there is no observation then:
  // {x, y, g, r}, the geometry and size of the dot: on the map of the half the time is in when the halves are drawn.
  markerAt(t) {
    const d = this.data;
    if (!d) return null;
    const tol = (this.info && this.info.video && this.info.video.fps ? 1 / this.info.video.fps : .04) * 1.6;
    if (this.maps) {
      for (const m of this.maps) {
        if (!m.trail || t < m.t0 - tol || t > m.t1 + tol) continue;
        const p = pointOn(m.trail, t, tol);
        if (p) return {x: p.x, y: p.y, g: m.g, r: m.radius * .75};
      }
      return null;
    }
    const p = d.trail ? pointOn(d.trail, t, tol) : null;
    if (!p) return null;
    const g = this.view.geometry();
    return {x: p.x, y: p.y, g, r: g.playerRadius * .75};
  }

  // The white dot of markerAt on canvas c.
  drawMarker(c, m) {
    if (!m) return;
    const [x, y] = m.g.toPx(m.x, m.y), r = m.r;
    c.save(); c.lineWidth = Math.max(1.5, r * .3); c.fillStyle = '#ffffff'; c.strokeStyle = '#0b1520';
    c.beginPath(); c.arc(x, y, r, 0, Math.PI * 2); c.fill(); c.stroke(); c.restore();
  }

  // Every animation frame from the page: the current-time marker and the "current 5 minutes" block.
  tick(t) {
    if (!this.result || !this.data || this.paused) return;
    if (this.c.range.value === 'current') {
      const k = Math.floor(Math.max(0, t) / CURRENT_WINDOW);
      if (k !== this.block) { this.block = k; this.request(); return; }
    }
    if (this.tab !== 'trail' || !this.layer) return;
    const m = this.markerAt(t), key = m ? `${m.x}|${m.y}|${m.g.ox}|${m.g.oy}` : 'none';
    if (key === this.markerKey) return;
    this.markerKey = key;
    if (this.halvesCanvas && !this.halvesCanvas.hidden) { this.paintHalves(t); return; }
    const g = this.view.geometry();
    this.ctx.clearRect(0, 0, g.width, g.height);
    this.ctx.drawImage(this.layer, 0, 0);
    this.drawMarker(this.ctx, m);
  }
}

global.Analytics = {create: (options) => new AnalyticsView(options), ramp};
})(window);
