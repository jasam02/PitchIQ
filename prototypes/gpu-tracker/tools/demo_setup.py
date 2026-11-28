"""Make a stand-alone, view-only demo of finished full matches (server.py --demo behind tools/demo_gateway.py).

    python tools/demo_setup.py --out C:/Users/me/PitchIQ-demo --match pro:eb089e931cd2d6b4/20261120-143827-91b01a@135 ^
        --match amateur:5333c76af787e77b/20261114-043617-f7d431@990 --cloudflared C:/path/cloudflared.exe

--match id:VIDEOKEY16/MATCHID[@SECONDS]: a full match of this checkout; @SECONDS is where the demo opens it (a moment of
open play, so that every view starts on the game). A match still being analysed is listed as pending ("being prepared"
on the landing page); run the same command again once it is complete and it is added (the app's code, the matches
already there, the ports and the password stay as they are; the gateway reads demo.json again by itself).

What it writes under --out (never into this checkout's runs/ or uploads/):
    app/                 a copy of this app's code (no runs, uploads, models or tests), the code the demo runs
    app/runs/<video>/    each chosen match's folder, copied, with the video's settings
    app/uploads/         each match's video as a HARD LINK to this checkout's upload (no copy, same volume needed)
                         and an index.json naming only those videos
    demo.json            the gateway's configuration (ports, titles); edit the titles there
    password.txt         the demo password (made here unless it exists; share it only with your audience)
    start_demo.cmd       starts one view-only server per match, the gateway, the public link (cloudflared) and the warm-up
    README.txt           how to start, find the link and stop
The matches' layers (the identity evidence, the people, possession) are made by tools/demo_prebuild.py before sharing,
and tools/demo_warm.py asks for every view once (key moments, team shape) so that visitors never wait.
"""
import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {'runs', 'uploads', 'models', '.venv', 'tests', '__pycache__', 'settings', '.pytest_cache'}
FIRST_PORT = 8781
TITLES = {
    'pro': ('Professional match', 'Barcelona v Real Madrid', 'LaLiga tactical-wide broadcast camera, full 90 minutes',
            ['Players and ball tracked through the whole match', '2D match view and team shape',
             'Player heatmaps, trails and possession', 'Coaching report with key moments']),
    'amateur': ('Amateur match', 'Youth match filmed with a Veo camera', 'One wide-angle camera, full match',
                ['Players and ball on single-camera amateur footage', 'Goals, kick-offs and the 2D match view',
                 'Player analytics and possession', 'Coaching report with key moments']),
}


def app_files():
    """The app's files: what git tracks under this folder plus untracked, not ignored files, minus SKIP_DIRS."""
    out = []
    for args in (['ls-files'], ['ls-files', '--others', '--exclude-standard']):
        listed = subprocess.run(['git', *args, '-z', '--', '.'], cwd=ROOT, capture_output=True, check=True).stdout
        for name in listed.decode('utf-8').split('\0'):
            if name and not (set(Path(name).parts) & SKIP_DIRS) and (ROOT/name).is_file():
                out.append(name)
    return sorted(set(out))


def parse_spec(spec):
    """'id:KEY16/MATCHID[@SECONDS]' -> (id, key16, match id, start seconds or None)."""
    mid, _, rest = spec.partition(':')
    rest, _, at = rest.partition('@')
    key16, _, match_id = rest.partition('/')
    if not (mid and key16 and match_id):
        raise SystemExit(f'--match {spec}: expected id:VIDEOKEY16/MATCHID[@SECONDS]')
    try:
        start = float(at) if at else None
    except ValueError:
        raise SystemExit(f'--match {spec}: @{at} is not a number of seconds')
    return mid, key16, match_id, start


def match_state(key16, match_id):
    """(manifest, 'complete' | its state | 'missing') of a full match of this checkout."""
    path = ROOT/'runs'/key16/'matches'/match_id/'manifest.json'
    if not path.is_file():
        return None, 'missing'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    return manifest, manifest.get('state') or 'unknown'


def copy_match(app, key16, match_id):
    """The match's folder, the video's settings and a hard link to the video, into the demo app."""
    dst_runs = app/'runs'/key16
    shutil.copytree(ROOT/'runs'/key16/'matches'/match_id, dst_runs/'matches'/match_id)
    for name in ('settings.json', 'coaching_settings.json', 'kits.json'):
        if (ROOT/'runs'/key16/name).is_file() and not (dst_runs/name).exists():
            shutil.copy2(ROOT/'runs'/key16/name, dst_runs/name)
    video_dst = app/'uploads'/f'{key16}.mp4'
    if not video_dst.exists():
        os.link(ROOT/'uploads'/f'{key16}.mp4', video_dst)              # a hard link: no copy of the video


def write_scripts(out, app, matches, cloudflared, gateway_port):
    python = Path(sys.executable)
    lines = ['@echo off', 'rem PitchIQ view-only demo: one server per match, the password gateway, the public link and the warm-up.',
             f'set PY="{python}"', f'set APP="{app}"', 'cd /d %~dp0']
    for m in matches:
        if m.get('pending'):
            lines.append(f'rem {m["id"]}: still being analysed (pending) - run tools\\demo_setup.py again once it is complete')
            continue
        start = f' --demo-start {m["start"]:g}' if m.get('start') else ''
        lines.append(f'start "PitchIQ demo {m["id"]}" /min %PY% %APP%\\server.py --demo --port {m["port"]} '
                     f'--video %APP%\\{m["video"].replace("/", chr(92))} --demo-title "{m["kind"]}: {m["title"]}"{start}')
    lines.append('start "PitchIQ demo gateway" /min %PY% %APP%\\tools\\demo_gateway.py --config "%~dp0demo.json"')
    lines.append(f'start "PitchIQ demo link" "{cloudflared}" tunnel --no-autoupdate --url http://127.0.0.1:{gateway_port} '
                 '--logfile "%~dp0link.log"')
    # not the earlier coaching report: demo.js hides it (on a full match it cannot be built yet: person ids)
    lines.append('start "PitchIQ demo warm-up" /min %PY% %APP%\\tools\\demo_warm.py "%~dp0demo.json" --no-previous-report '
                 '--log "%~dp0warm.log"')
    lines.append('echo The link appears in the "PitchIQ demo link" window (and in link.log): https://....trycloudflare.com')
    lines.append('echo Close the "PitchIQ demo" windows to stop the demo.')
    (out/'start_demo.cmd').write_text('\r\n'.join(lines)+'\r\n', encoding='utf-8')
    readme = [
        'PitchIQ view-only demo',
        '',
        'Start:  double-click start_demo.cmd. Minimised windows open: one server per match, the gateway, the link and a',
        '        warm-up that asks for every view once (it closes by itself; warm.log says what it did).',
        'Link:   the "PitchIQ demo link" window (and link.log) shows https://<words>.trycloudflare.com - a new one each start.',
        'Login:  any user name, the password in password.txt. Share it only with the people you demo to.',
        'Stop:   close the "PitchIQ demo" windows (or end their processes). The link stops working at once.',
        'Needs:  this computer on and awake; each viewer streams the 1080p video from it (about 5 Mbit/s).',
        'Later:  a match listed as pending is added by running tools\\demo_setup.py again with the same --match options',
        '        once it is complete; then start its server (the line in start_demo.cmd) and run tools\\demo_warm.py.',
        '',
        'View-only: the servers refuse uploads, runs and corrections; nothing in your real PitchIQ folder is used or changed',
        '(the matches here are copies, the videos hard links to your uploads).',
    ]
    (out/'README.txt').write_text('\r\n'.join(readme)+'\r\n', encoding='utf-8')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--match', action='append', required=True, help='id:VIDEOKEY16/MATCHID[@SECONDS] (repeat)')
    ap.add_argument('--cloudflared', required=True, help='the cloudflared executable for the public link')
    ap.add_argument('--gateway-port', type=int, default=8780)
    a = ap.parse_args(argv)
    out = Path(a.out)
    app = out/'app'
    earlier = {}
    if (out/'demo.json').is_file():
        earlier = {m['id']: m for m in json.loads((out/'demo.json').read_text(encoding='utf-8'))['matches']}
    if app.exists() and not earlier:
        sys.exit(f'{app} exists but {out/"demo.json"} does not: remove it or choose another --out.')
    copied = 0
    if not app.exists():
        files = app_files()
        for name in files:
            target = app/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT/name, target)
        copied = len(files)
    (app/'uploads').mkdir(parents=True, exist_ok=True)
    index_path = app/'uploads'/'index.json'
    index = json.loads(index_path.read_text(encoding='utf-8')) if index_path.is_file() else {}
    used = {m.get('port') for m in earlier.values()}
    matches, changes = [], []
    for spec in a.match:
        mid, key16, match_id, start = parse_spec(spec)
        before = earlier.get(mid)
        if before and (before.get('match'), before.get('video')) != (match_id, f'uploads/{key16}.mp4'):
            sys.exit(f'{mid} is already {before.get("video")} {before.get("match")} in this demo: choose another id.')
        port = before['port'] if before else next(p for p in range(FIRST_PORT, FIRST_PORT+100) if p not in used)
        used.add(port)
        manifest, state = match_state(key16, match_id)
        if state == 'missing':
            sys.exit(f'No full match at {ROOT/"runs"/key16/"matches"/match_id}.')
        kind, title, subtitle, details = TITLES.get(mid, ('Match', manifest['video'].get('name') or key16, '', []))
        entry = {'id': mid, 'kind': kind, 'title': title, 'subtitle': subtitle, 'details': details, 'port': port,
                 'video': f'uploads/{key16}.mp4', 'match': match_id,
                 'start': start if start is not None else (before or {}).get('start')}
        for k in ('kind', 'title', 'subtitle', 'details'):            # titles edited in demo.json stay
            if before and before.get(k):
                entry[k] = before[k]
        here = (app/'runs'/key16/'matches'/match_id/'manifest.json').is_file()
        if here:
            pass
        elif state == 'complete':
            copy_match(app, key16, match_id)
            changes.append(f'{mid}: match {match_id} added')
        else:
            entry['pending'] = True
            changes.append(f'{mid}: match {match_id} is {state}: listed as being prepared')
        matches.append(entry)
        if not entry.get('pending'):
            index[f'{key16}.mp4'] = f"{entry['title']}.mp4"          # the page's heading: the match's demo title
    index_path.write_text(json.dumps(index, indent=1), encoding='utf-8')
    config = {'port': a.gateway_port, 'passwordFile': 'password.txt', 'title': 'PitchIQ demo', 'matches': matches}
    (out/'demo.json').write_text(json.dumps(config, indent=1), encoding='utf-8')
    if not (out/'password.txt').exists():
        (out/'password.txt').write_text(secrets.token_urlsafe(9)+'\n', encoding='utf-8')
    write_scripts(out, app, matches, Path(a.cloudflared).resolve(), a.gateway_port)
    print(json.dumps({'app files copied': copied, 'changes': changes,
                      'matches': [f"{m['id']} (port {m['port']}{', pending' if m.get('pending') else ''})" for m in matches],
                      'out': str(out)}, indent=1))


if __name__ == '__main__':
    main()
