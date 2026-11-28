"""Warm up a running view-only demo (tools/demo_setup.py, server.py --demo) so that visitors never wait: every view a
visitor can open is asked for once, exactly as the page asks for it, through each match's own server.

    python tools/demo_warm.py DEMO_DIR/demo.json [--only ID ...] [--no-previous-report] [--wait 240] [--log FILE]

Per match (not pending): the match state and possession v2 (built when missing), the key moments of both teams (built
when missing: stored with the match), the earlier coaching report of both teams (unless --no-previous-report; it
measures every segment, a few minutes), and the team shape of both teams (kept in the server's memory only: warm it
again after the servers restart; start_demo.cmd does). Nothing is changed but the demo copy's caches.
"""
import argparse
import http.client
import json
import sys
import time
from urllib.parse import urlencode


class Server:
    def __init__(self, port, timeout=600):
        self.port, self.timeout = int(port), timeout

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=self.timeout)
        try:
            data = None if body is None else json.dumps(body).encode('utf-8')
            headers = {'Content-Type': 'application/json'} if data is not None else {}
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
        finally:
            conn.close()
        try:
            answer = json.loads(raw.decode('utf-8')) if raw else None
        except ValueError:
            answer = None
        return resp.status, answer

    def up(self):
        try:
            return self.call('GET', '/api/status')[0] == 200
        except OSError:
            return False


LOG = []


def say(mid, text):
    line = f'[{time.strftime("%H:%M:%S")}] {mid}: {text}'
    print(line, flush=True)
    for handle in LOG:
        handle.write(line+'\n')
        handle.flush()


def until(check, seconds, step=3.0):
    """check() -> (done, value) every `step` seconds until done or the time is up; the last value."""
    end = time.time()+seconds
    while True:
        done, value = check()
        if done or time.time() > end:
            return done, value
        time.sleep(step)


def warm_match(m, previous=True, wait=240):
    mid, match = m['id'], m['match']
    s = Server(m['port'])
    if not until(lambda: (s.up(), None), wait, 2.0)[0]:
        say(mid, f'its server (port {m["port"]}) did not answer: skipped')
        return False
    q = lambda **kw: urlencode(dict(kw, match=match))
    ok = True

    # the match state (the people, events, masks): made by tools/demo_prebuild.py; built here if it is not
    code, a = s.call('GET', f'/api/match/intel?id={match}')
    if code != 200 or (a or {}).get('state') != 'ready':
        say(mid, 'building the match state')
        s.call('POST', '/api/match/intel/build', {'match': match})
        done, a = until(lambda: (lambda c_a: (c_a[1] is not None and c_a[1].get('state') in ('ready', 'error'), c_a[1]))(
            s.call('GET', f'/api/match/intel?id={match}')), 900)
        if not done or a.get('state') != 'ready':
            say(mid, f'the match state is not ready ({(a or {}).get("state")}): the rest may wait for it')
            ok = False
    s.call('GET', f'/api/match/index?id={match}')
    say(mid, 'match state ready')

    # possession v2 (the Analytics "Ball possession" view)
    code, a = s.call('GET', '/api/possession2?'+q())
    if (a or {}).get('state') != 'ready':
        say(mid, 'building possession v2')
        s.call('POST', '/api/possession2/build', {'match': match})
        done, a = until(lambda: (lambda c_a: (c_a[1] is not None and c_a[1].get('state') in ('ready', 'error'), c_a[1]))(
            s.call('GET', '/api/possession2?'+q())), 900)
        ok &= bool(done and a.get('state') == 'ready')
    say(mid, f'possession v2 {(a or {}).get("state")}')

    # the key moments of both teams (stored with the match: built once)
    for team in ('A', 'B'):
        def moments():
            c, b = s.call('GET', '/api/coaching/moments?'+q(team=team))
            return (b is not None and b.get('state') in ('ready', 'missing'), b)
        done, a = moments()
        if (a or {}).get('state') != 'ready':
            say(mid, f'building the key moments of team {team}')
            started = False
            for _ in range(200):                       # one build at a time on a server: wait for a free turn
                c, b = s.call('POST', '/api/coaching/moments/build?'+q(), {'team': team})
                if (b or {}).get('state') == 'ready' or ((b or {}).get('state') == 'building' and not b.get('busy')):
                    started = True
                    break
                time.sleep(3)
            if started:
                done, a = until(moments, 900)
        say(mid, f'key moments of team {team}: {(a or {}).get("state")}{" - "+str(a.get("error")) if (a or {}).get("error") else ""}')
        ok &= (a or {}).get('state') == 'ready'

    # the team shape (computed over the whole match, kept in the server's memory)
    for team in ('A', 'B'):
        t0 = time.time()
        c, a = s.call('GET', '/api/team-shape?'+urlencode({'team': team, 'mode': 'observed', 'match': match}))
        say(mid, f'team shape of team {team}: HTTP {c} in {time.time()-t0:.0f} s')
        ok &= c == 200
    # the earlier coaching report of both teams ("Previous report (team-shape checks)")
    if previous:
        for team in ('A', 'B'):
            def report():
                c, b = s.call('GET', '/api/coaching?'+q(team=team))      # missing, building, ready, stale or error
                return (b is not None and b.get('state') != 'building', b)
            done, a = report()
            if (a or {}).get('state') != 'ready':
                say(mid, f'building the earlier coaching report of team {team} (a few minutes)')
                for _ in range(200):
                    c, b = s.call('POST', '/api/coaching/build?'+q(), {'team': team})
                    if c != 409:
                        break
                    time.sleep(5)
                done, a = until(report, 1800, 5.0)
            say(mid, f'earlier coaching report of team {team}: {(a or {}).get("state")}')
            ok &= (a or {}).get('state') == 'ready'

    return ok


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('config')
    ap.add_argument('--only', nargs='*', default=None, help='the ids of the matches to warm (default: every ready one)')
    ap.add_argument('--no-previous-report', action='store_true')
    ap.add_argument('--wait', type=float, default=240, help='seconds to wait for each server to answer')
    ap.add_argument('--log', default=None, help='also write the progress to this file')
    a = ap.parse_args(argv)
    if a.log:
        LOG.append(open(a.log, 'w', encoding='utf-8'))
    with open(a.config, encoding='utf-8') as handle:
        config = json.load(handle)
    results = {}
    for m in config['matches']:
        if m.get('pending') or (a.only and m['id'] not in a.only):
            continue
        results[m['id']] = warm_match(m, previous=not a.no_previous_report, wait=a.wait)
    say('done', json.dumps({'warmed': results}))
    return 0 if all(results.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
