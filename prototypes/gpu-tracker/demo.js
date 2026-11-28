/* PitchIQ view-only demo (server.py --demo; tools/demo_gateway.py puts a password and one link in front of one server per
   match). Loaded only in demo mode, after the page's own scripts:
   - a banner: which match this is, that the demo is view-only, a link back to the demo's home (the other match);
   - the controls that upload, analyse or change anything are hidden (the server refuses those requests anyway);
   - the full match of the video is opened as soon as the page offers it, so a visitor lands in the match. */
(function () {
  'use strict';
  const config = window.PITCHIQ_DEMO || {};
  const HIDE = ['newMatchBtn', 'editTrackingBtn', 'advancedBtn', 'welcomeUpload', 'welcomeOpen', 'dock', 'changeVideo',
                'upload', 'crSetup', 'matchBack'];
  // the corrections a coach makes inside the views (they would only answer "view-only"): a goal review's coach review,
  // its added moments and approval; team-shape direction, line-up and formation labels; the earlier report's feedback
  // and area adjustment
  // The earlier coaching report ("Previous report (team-shape checks)") is hidden too: on a full match it cannot be built
  // yet (its schema refuses the match's person ids, 'A-P002'), so it would only show that error.
  const HIDE_INSIDE = ['.gr-rev', '.km-gr-add', '.km-gr-foot', '.ts-form', '.cr-fb', '.legend .match-edit',
                       'button[title^="Move or resize the suggested area"]', '.km-prev'];
  const style = document.createElement('style');
  style.textContent = [
    HIDE.map((id) => `#${id}`).concat(HIDE_INSIDE).join(',') + '{display:none !important}',
    '.demo-banner{position:sticky;top:0;z-index:60;display:flex;flex-wrap:wrap;align-items:center;gap:6px 14px;',
    'padding:8px 16px;background:#0f1a14;border-bottom:1px solid #1f3a2a;color:#cfe9d8;font:13px/1.4 system-ui,sans-serif}',
    '.demo-banner b{color:#fff;font-weight:600}.demo-banner .demo-tag{font-size:11px;letter-spacing:.06em;text-transform:uppercase;',
    'color:#5fd38d;border:1px solid #2f6b47;border-radius:999px;padding:1px 8px}.demo-banner a{color:#5fd38d;margin-left:auto}',
    '.demo-banner span.demo-note{color:#9bb7a6}'
  ].join('');
  document.head.appendChild(style);

  function banner() {
    if (document.querySelector('.demo-banner')) return;
    const bar = document.createElement('div');
    bar.className = 'demo-banner';
    bar.setAttribute('role', 'note');
    const tag = document.createElement('span');
    tag.className = 'demo-tag';
    tag.textContent = 'Demo';
    const title = document.createElement('b');
    title.textContent = config.title || 'Analysed match';
    const note = document.createElement('span');
    note.className = 'demo-note';
    note.textContent = 'A finished analysis, view-only: play the match, switch views, open the analytics and the coaching report.';
    const home = document.createElement('a');
    home.href = config.home || '/__demo/home';
    home.textContent = 'Choose another match';
    bar.append(tag, title, note, home);
    document.body.insertBefore(bar, document.body.firstChild);
  }

  let opened = false;
  function openMatch() {
    // the page shows "Open full match" in the hero when the video has an assembled match: open it once, at the demo's
    // start (config.start, a moment of open play) so that every view begins on the game, not before the kick-off; the
    // match opens wherever the video is when that is inside the match
    if (opened) return true;
    const button = document.getElementById('heroOpenMatch');
    const hero = document.getElementById('heroMatch');
    const video = document.getElementById('video');
    const start = Number(config.start);
    if (!button || !hero || hero.hidden || button.disabled) return false;
    if (Number.isFinite(start) && start > 0 && video) {
      if (video.readyState < 1) return false;            // its duration first: then the time can be set
      if (video.currentTime < 1 && start < video.duration) video.currentTime = start;
    }
    opened = true;
    button.click();
    return true;
  }

  function start() {
    banner();
    let tries = 0;
    const timer = setInterval(() => {
      tries += 1;
      if (openMatch() || tries > 120) clearInterval(timer);
    }, 500);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
