/* PitchIQ static demo: the snapshots of the app's views that tools/demo_static.py packs into the site.

   1. Start the receiver:   python tools/demo_static.py receive --work WORK_DIR
   2. Open a running demo match (tools/demo_setup.py's servers, e.g. http://127.0.0.1:8781/) in a desktop browser about
      1440 x 900 (the canvases are kept at the size they are drawn), wait until the full match is open, then paste
      this file into the browser's console and run, for example:
        await captureAll('pro', {playerA: 'A-P079', playerB: 'B-P216'})
      (the players of the heatmaps: well tracked ones, by their internal ids; leave them out for the page's defaults).
   3. Build:                python tools/demo_static.py build --demo DEMO_DIR --out SITE_DIR --clip pro@START-END ...

   A snapshot is the element's HTML with its canvases' pictures (data-snap), its selects' choices and its inputs'
   values; the receiver writes WORK_DIR/<match>/snap/<name>.html. The names are the ones site.js asks for. */
(function () {
'use strict';
const RECEIVER = 'http://127.0.0.1:8797';
const SKIP = ['overlay', 'coachOverlay', 'tactical'];   // drawn live by the static page
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const $ = (id) => document.getElementById(id);

async function snap(name, el) {
  el = typeof el === 'string' ? document.querySelector(el) : el;
  if (!el) return `${name}: not found`;
  const clone = el.cloneNode(true);
  const sc = [...el.querySelectorAll('canvas')], dc = [...clone.querySelectorAll('canvas')];
  sc.forEach((c, i) => {
    dc[i].setAttribute('width', c.width);
    dc[i].setAttribute('height', c.height);
    if (!SKIP.includes(c.id) && c.width && c.height) { try { dc[i].setAttribute('data-snap', c.toDataURL('image/png')); } catch (e) { /* a tainted canvas stays empty */ } }
  });
  const ss = [...el.querySelectorAll('select')], ds = [...clone.querySelectorAll('select')];
  ss.forEach((s, i) => [...ds[i].options].forEach((o, k) => (k === s.selectedIndex ? o.setAttribute('selected', '') : o.removeAttribute('selected'))));
  const si = [...el.querySelectorAll('input')], di = [...clone.querySelectorAll('input')];
  si.forEach((s, i) => {
    if (s.type === 'checkbox' || s.type === 'radio') { if (s.checked) di[i].setAttribute('checked', ''); else di[i].removeAttribute('checked'); }
    else di[i].setAttribute('value', s.value);
  });
  const html = clone.outerHTML;
  await fetch(`${RECEIVER}/save?name=${encodeURIComponent(name)}`, {method: 'POST', body: html, mode: 'no-cors'});
  return `${name}: ${html.length}`;
}
const choose = async (id, value, ms = 3000) => {
  const s = $(id);
  if (!s || ![...s.options].some((o) => o.value === value)) return false;
  s.value = value;
  s.dispatchEvent(new Event('change', {bubbles: true}));
  await wait(ms);
  return true;
};
const click = async (el, ms = 3000) => { if (el) { el.click(); await wait(ms); } return !!el; };
const tab = (name) => document.querySelector(`#analyticsPanel [data-tab=${name}]`);
const button = (root, text) => [...document.querySelectorAll(`${root} button`)].find((b) => b.textContent.trim() === text);

async function captureAll(match, options = {}) {
  const out = [], video = document.querySelector('video');
  if (video) video.pause();
  out.push(await snap(`${match}/header`, 'header.app-header'), await snap(`${match}/main`, 'main#app'));
  await click($('tabBoard'));
  out.push(await snap(`${match}/possession`, '#possession'));
  await click($('tabAnalytics'), 4000);
  // the Analytics tab opens on Match stats since Dec 8: the player views are taken first, as before
  const player = button('#analyticsPanel .an-cats', 'Player');
  if (player) await click(player, 2500);
  if (options.playerA) await choose('anPlayer', options.playerA, 3500);
  out.push(await snap(`${match}/an_player_heatmap_A`, '#analyticsPanel'));
  await click(tab('trail'));
  out.push(await snap(`${match}/an_player_trail_A`, '#analyticsPanel'));
  await click(tab('average'), 1500);
  await choose('anScope', 'both', 3500);                                  // every player's average position
  out.push(await snap(`${match}/an_player_average_A`, '#analyticsPanel'));
  await choose('anScope', 'selected', 1500);
  await click(tab('heatmap'), 1500);
  await choose('anTeam', 'B', 2500);
  if (options.playerB) await choose('anPlayer', options.playerB, 3500);
  out.push(await snap(`${match}/an_player_heatmap_B`, '#analyticsPanel'));
  await choose('anTeam', 'A', 2000);
  if (options.playerA) await choose('anPlayer', options.playerA, 2000);
  await click(button('#analyticsPanel .an-cats', 'Team shape'), 6000);
  out.push(await snap(`${match}/an_shape_width`, '#analyticsPanel'));
  await click(button('#analyticsPanel', 'Defensive line'), 4000);
  out.push(await snap(`${match}/an_shape_line`, '#analyticsPanel'));
  await click(button('#analyticsPanel', 'Formation'), 4000);
  out.push(await snap(`${match}/an_shape_formation`, '#analyticsPanel'));
  await click(button('#analyticsPanel .an-cats', 'Ball possession'), 5000);
  out.push(await snap(`${match}/an_possession`, '#analyticsPanel'));
  await click($('tabCoaching'), 6000);
  for (const team of ['A', 'B']) {
    if (team === 'B') await choose('crTeam', 'B', 7000);
    out.push(await snap(`${match}/coach_${team}`, '#coachingPanel'));
    const more = [...document.querySelectorAll('#coachingPanel button')].find((b) => /Show \d+ more moments/.test(b.textContent));
    if (more) { await click(more, 2500); out.push(await snap(`${match}/coach_${team}_more`, '#coachingPanel')); }
  }
  await choose('crTeam', 'A', 1000);
  return out;
}
window.captureAll = captureAll;
window.snapView = snap;
})();
