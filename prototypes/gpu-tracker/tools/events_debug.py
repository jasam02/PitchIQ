"""The event layer's decisions for one full match, to check by eye: every shot candidate (counted, possible or rejected,
with the reason), the corners (with their signals) and the corner groups rejected, the key passes and assists, the
most important passes, and the offsides with the candidates rejected (soccer/events, analyse(debug=True)).

    python tools/events_debug.py MATCH_FOLDER [--json OUT.json] [--from MM:SS] [--to MM:SS]
                                 [--only shots,corners,passes,offsides] [--rejected]

MATCH_FOLDER is a full-match folder whose match state is built (the Analytics page has been opened once). Times are
video times (MM:SS or seconds); each row also shows the match clock. --rejected lists the rejected shot candidates too
(there are hundreds: every fast ball towards goal). --json writes the whole analysis with its debug part.

It reads the match the way the Attacking build does (fullmatch/attacking.prepared): like opening the page, that may
write the match's caches (the state, the frame table) into the folder when they are missing; it writes nothing else
there. CPU only.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def seconds(text):
    if text is None:
        return None
    text = str(text).strip()
    if ':' in text:
        m, s = text.split(':', 1)
        return int(m)*60+float(s)
    return float(text)


def mmss(t):
    t = float(t)
    return f'{int(t // 60):02d}:{t % 60:05.2f}'


def clock_text(e):
    c = e.get('clock') or {}
    return c.get('text') or '?'


def label(person):
    return (person or {}).get('label') or '-'


def load(folder):
    from fullmatch import attacking as fa, intel, possession_match as pm
    snap = intel.snapshot(folder)
    if snap is None or not snap.get('state'):
        raise SystemExit('The match state is not built yet: open the match on the Analytics page first.')
    T, _ = pm.frame_table(folder, snap['index'])
    data, engine = fa.prepared(folder, snap)
    return snap, T, data, engine


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('folder')
    ap.add_argument('--json', help='write the whole analysis (with its debug part) here')
    ap.add_argument('--from', dest='t0', help='video time to start at (MM:SS or seconds)')
    ap.add_argument('--to', dest='t1', help='video time to end at (MM:SS or seconds)')
    ap.add_argument('--only', default='shots,corners,passes,offsides')
    ap.add_argument('--rejected', action='store_true', help='list the rejected shot candidates too')
    a = ap.parse_args(argv)
    from soccer import events as ev
    folder = Path(a.folder)
    started = time.perf_counter()
    snap, T, data, engine = load(folder)
    loaded = time.perf_counter()
    out = ev.analyse(T, data, engine, snap['state'], debug=True)
    done = time.perf_counter()
    t0, t1 = seconds(a.t0), seconds(a.t1)

    def inside(t):
        return (t0 is None or t >= t0) and (t1 is None or t <= t1)
    only = {x.strip() for x in a.only.split(',') if x.strip()}
    print(f'{folder.name}: read in {loaded-started:.1f} s, events in {done-loaded:.1f} s ({out["xgModel"]["label"]}: '
          f'{out["xgModel"].get("name") or out["xgModel"].get("model")})')
    for team in ('A', 'B'):
        s = out['summary'][team]
        print(f'  {team}: {s["goals"]} goals, {s["shots"]} shots (on {s["onTarget"]}, off {s["offTarget"]}, blocked '
              f'{s["blocked"]}, unclassified {s["unclassified"]}; {s["possible"]} possible), xG {s["xg"]}, key passes '
              f'{s["keyPasses"]}, assists {s["assists"]}, corners {s["corners"]}, offsides {s["offsides"]} '
              f'(+{s["offsidesPossible"]} possible)')
    dbg = out.get('debug') or {}
    shots = {round(float(s['t']), 2): s for s in out['shots']+out['possibleShots']}
    if 'shots' in only:
        print('\nSHOT CANDIDATES (decision, why)')
        for r in dbg.get('shotCandidates', []):
            t = float(r['t'])
            if not inside(t) or (r.get('decision') == 'rejected' and not a.rejected):
                continue
            rec = shots.get(round(t, 2))
            extra = ''
            if rec is not None:
                extra = (f" | {rec['outcome']}, xG {rec['xg']}, by {label(rec['shooter'])}"
                         f"{', ' + rec['setPiece'] if rec.get('setPiece') else ''}; {rec['evidence']}")
            print(f"  {mmss(t)} [{clock_text(rec) if rec else '':>6}] {r.get('team')} {r.get('decision'):9} "
                  f"{r.get('kind') or '':6} {float(r.get('speed') or 0):5.1f} m/s {float(r.get('dist') or 0):5.1f} m  "
                  f"{r.get('why') or ''}{extra}")
    if 'corners' in only:
        print('\nCORNERS (signals, the kick from, outcome, awarded = when the ball went out)')
        for c in out['corners']:
            if not inside(float(c['t'])):
                continue
            aw = c.get('awarded') or {}
            kinds = ', '.join(k for k in ('short', 'quick', 'consecutive') if c.get(k))
            print(f"  {mmss(c['t'])} [{clock_text(c):>6}] {c['team']} {c.get('side') or '':5} {'+'.join(c['src']):18} "
                  f"kick {c.get('kickFrom') or '-':6} conf {c['conf']:.2f}  {c['outcome']:10} awarded {mmss(aw['t']) + ' (' + aw['source'] + ')' if aw else '-'}"
                  f"{'  ' + kinds if kinds else ''}")
        for g in dbg.get('cornerGroupsRejected', []):
            if inside(float(g['t'])):
                print(f"  {mmss(g['t'])}          rejected  {'+'.join(g.get('src') or [])}: {g.get('why')}")
    if 'passes' in only:
        print('\nKEY PASSES AND ASSISTS (of counted shots; * a possible shot)')
        for k in out['keyPasses']:
            if not inside(float(k['t'])):
                continue
            pl = k.get('players') or {}
            print(f"  {mmss(k['t'])} [{clock_text(k):>6}] {k['team']} {'/'.join(k['roles']):22} {k.get('passType') or '':12} "
                  f"{label(pl.get('passer'))} -> {label(pl.get('receiver'))}  shot {mmss(k['shotT'])} {k['shotOutcome']}"
                  f"{'' if k.get('shotCounted', True) else ' *'}  ({k.get('evidence')})")
        print('\nMOST IMPORTANT PASSES')
        for team in ('A', 'B'):
            for p in out['importantPasses'].get(team, []):
                if not inside(float(p['t'])):
                    continue
                pl = p.get('players') or {}
                print(f"  {team} #{p.get('rank')} {mmss(p['t'])} [{clock_text(p):>6}] score {p.get('score')} "
                      f"{label(pl.get('passer'))} -> {label(pl.get('receiver'))}: {p.get('why')}")
    if 'offsides' in only:
        print('\nOFFSIDES (estimates, not the referee\'s call)')
        for o in out['offsides']:
            if inside(float(o['t'])):
                cf = o.get('confirm') or {}
                print(f"  {mmss(o['t'])} [{clock_text(o):>6}] {o['team']} {o['status']:9} margin {o['margin']} m, "
                      f"{label((o.get('players') or {}).get('offside'))}"
                      f"{', restart ' + mmss(cf['t']) + ' (' + cf.get('source', '') + ')' if cf else ''}; line: {o['how']}")
        for r in dbg.get('offsideCandidatesRejected', []):
            if inside(float(r['t'])):
                print(f"  {mmss(r['t'])}          {r['team']} rejected  margin {r['margin']} m: {r['why']}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1, allow_nan=False), encoding='utf-8')
        print(f'\nwritten {a.json}')


if __name__ == '__main__':
    main()
