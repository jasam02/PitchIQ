"""One password-protected link in front of PitchIQ's view-only demo servers (server.py --demo), one server per match.

Why one server per match: the review server has one open video for every visitor, so two visitors watching two matches
on one server would swap each other's video. Here every match has its own server (pinned to its video, view-only) on a
local port, and this gateway routes each visitor to the match they chose (a cookie), behind one password.

    python tools/demo_gateway.py --config DEMO_DIR/demo.json

demo.json (written by tools/demo_setup.py):
    {"port": 8780, "passwordFile": "password.txt", "title": "PitchIQ demo",
     "matches": [{"id": "pro", "title": "...", "subtitle": "...", "details": ["...", "..."], "port": 8781}, ...]}
    A match marked "pending": true (still being analysed) is listed as being prepared.

- Every request needs the password (HTTP Basic: any user name, the password in passwordFile). The browser asks once.
- /__demo/home: the landing page, one card per match; /__demo/choose?m=<id> remembers the choice (a cookie) and opens it.
  A match whose server is not running (or pending) shows as being prepared and cannot be chosen.
- Everything else goes, streamed and unchanged (video ranges, gzip match views), to the chosen match's server; the
  visitor's password and cookie are not passed on, and the Host and Origin are the local server's own.
- demo.json is read again when it changes: a match added later appears on the same link without a restart.
- Only 127.0.0.1 is listened on: a tunnel (cloudflared) gives the public https link.
- While it runs, Windows does not idle-sleep (the screen may still turn off): the link needs this computer awake.
  --allow-sleep turns that off; closing the gateway ends it.
"""
import argparse
import base64
import hmac
import html
import http.client
import json
import socket
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs

COOKIE = 'pitchiq_demo'
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'transfer-encoding',
       'upgrade'}
DROP = {'host', 'origin', 'referer', 'cookie', 'authorization', 'x-forwarded-for', 'x-forwarded-proto', 'cf-connecting-ip',
        'cdn-loop', 'cf-ray', 'cf-visitor', 'cf-ipcountry', 'cf-warp-tag-id'}
CHUNK = 64*1024
COUNT = {1: 'One full match', 2: 'Two full matches', 3: 'Three full matches', 4: 'Four full matches'}


def load_config(path):
    path = Path(path)
    config = json.loads(path.read_text(encoding='utf-8'))
    pw_path = Path(config.get('passwordFile', 'password.txt'))
    if not pw_path.is_absolute():
        pw_path = path.parent/pw_path
    config['password'] = pw_path.read_text(encoding='utf-8').strip()
    if len(config['password']) < 8:
        raise SystemExit('The demo password must have at least 8 characters.')
    config['byId'] = {m['id']: m for m in config['matches']}
    return config


class LiveConfig:
    """demo.json, read again when it changes (a match added by tools/demo_setup.py later); a broken edit keeps the
    configuration that was read last."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.stamp = None
        self.value = load_config(self.path)
        self.stamp = self._stamp()

    def _stamp(self):
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def __call__(self):
        stamp = self._stamp()
        with self.lock:
            if stamp is not None and stamp != self.stamp:
                try:
                    self.value = load_config(self.path)
                    print(f'demo.json read again: {", ".join(m["id"] for m in self.value["matches"])}', flush=True)
                except (OSError, ValueError, KeyError, SystemExit) as error:
                    print(f'demo.json not read again ({error}): the earlier configuration stays', flush=True)
                self.stamp = stamp
            return self.value


def authorised(environ, password):
    header = environ.get('HTTP_AUTHORIZATION', '')
    if not header.startswith('Basic '):
        return False
    try:
        _, _, given = base64.b64decode(header[6:]).decode('utf-8').partition(':')
    except (ValueError, UnicodeDecodeError):
        return False
    return hmac.compare_digest(given.encode('utf-8'), password.encode('utf-8'))


def chosen(environ, config):
    for part in environ.get('HTTP_COOKIE', '').split(';'):
        name, _, value = part.strip().partition('=')
        if name == COOKIE and value in config['byId']:
            return config['byId'][value]
    return None


def running(match, timeout=.3):
    """Whether the match can be opened: not pending and its server answers on its port."""
    if match.get('pending') or not match.get('port'):
        return False
    try:
        with socket.create_connection(('127.0.0.1', int(match['port'])), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def landing(config, available=None):
    available = available if available is not None else {m['id']: running(m) for m in config['matches']}
    cards = []
    for m in config['matches']:
        details = ''.join(f'<li>{html.escape(d)}</li>' for d in m.get('details') or [])
        inner = f'''<span class="kind">{html.escape(m.get('kind', ''))}</span>
  <h2>{html.escape(m['title'])}</h2>
  <p>{html.escape(m.get('subtitle', ''))}</p>
  <ul>{details}</ul>'''
        if available.get(m['id']):
            cards.append(f'''<a class="card" href="/__demo/choose?m={html.escape(m['id'])}">
  {inner}
  <span class="open">Open the match &rarr;</span>
</a>''')
        else:
            cards.append(f'''<div class="card off" aria-disabled="true">
  {inner}
  <span class="open">Being prepared &middot; check back soon</span>
</div>''')
    title = html.escape(config.get('title', 'PitchIQ demo'))
    count = COUNT.get(len(config['matches']), f"{len(config['matches'])} full matches")
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{color-scheme:dark}}
body{{margin:0;background:#0b0f0d;color:#dfeee5;font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:980px;margin:0 auto;padding:48px 16px}}
.kicker{{color:#5fd38d;letter-spacing:.08em;text-transform:uppercase;font-size:12px;font-weight:600}}
h1{{font-size:30px;margin:6px 0 8px;color:#fff}} .lede{{color:#9bb7a6;max-width:720px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px;margin-top:28px}}
.card{{display:flex;flex-direction:column;gap:6px;padding:20px;border:1px solid #1f3a2a;border-radius:12px;background:#111a15;
      color:inherit;text-decoration:none;transition:border-color .15s,transform .15s}}
.card:hover{{border-color:#5fd38d;transform:translateY(-2px)}}
.card.off{{opacity:.6;cursor:default}} .card.off:hover{{border-color:#1f3a2a;transform:none}} .card.off .open{{color:#9bb7a6}}
.card h2{{margin:0;font-size:20px;color:#fff}} .card p{{margin:0;color:#9bb7a6}}
.card ul{{margin:6px 0 0;padding-left:18px;color:#bcd3c5;font-size:14px}}
.kind{{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:#5fd38d}}
.open{{margin-top:auto;padding-top:10px;color:#5fd38d;font-weight:600}}
.note{{margin-top:28px;color:#7f9a8a;font-size:13px}}
</style></head>
<body><main>
<div class="kicker">PitchIQ Studio &middot; demo</div>
<h1>{title}</h1>
<p class="lede">{count} analysed by PitchIQ on one computer, from the video alone: player and ball tracking, the 2D match,
player analytics, team shape, possession and a coaching report with key moments. Pick a match.</p>
<div class="grid">{''.join(cards)}</div>
<p class="note">View-only: nothing can be uploaded or changed in this demo. The video streams from the analysing computer,
so the first seconds of playback can take a moment.</p>
</main></body></html>'''


def app_for(config):
    """The gateway's WSGI app. config: the configuration (load_config) or a function returning it (LiveConfig)."""
    current = config if callable(config) else (lambda: config)

    def app(environ, start_response):
        cfg = current()
        path = environ.get('PATH_INFO', '/') or '/'
        if not authorised(environ, cfg['password']):
            start_response('401 Unauthorized', [('WWW-Authenticate', 'Basic realm="PitchIQ demo", charset="UTF-8"'),
                                                ('Content-Type', 'text/plain; charset=utf-8')])
            return [b'This demo needs the password you were given.']
        if path == '/__demo/home' or (path == '/' and chosen(environ, cfg) is None):
            return page(start_response, landing(cfg))
        if path == '/__demo/choose':
            m = (parse_qs(environ.get('QUERY_STRING', '')).get('m') or [''])[0]
            if m not in cfg['byId'] or not running(cfg['byId'][m]):
                return redirect(start_response, '/__demo/home')
            secure = '; Secure' if environ.get('HTTP_X_FORWARDED_PROTO') == 'https' else ''
            return redirect(start_response, '/', [('Set-Cookie', f'{COOKIE}={m}; Path=/; HttpOnly; SameSite=Lax{secure}')])
        match = chosen(environ, cfg)
        if match is None:
            start_response('409 Conflict', [('Content-Type', 'application/json')])
            return [json.dumps({'error': 'Choose a match first: open /__demo/home.'}).encode('utf-8')]
        return proxy(environ, start_response, match)

    def page(start_response, text):
        body = text.encode('utf-8')
        start_response('200 OK', [('Content-Type', 'text/html; charset=utf-8'), ('Cache-Control', 'no-store'),
                                  ('Content-Length', str(len(body)))])
        return [body]

    def redirect(start_response, where, extra=()):
        start_response('302 Found', [('Location', where), ('Cache-Control', 'no-store'), *extra])
        return [b'']

    def proxy(environ, start_response, match):
        target = environ.get('PATH_INFO', '/') or '/'
        if match.get('pending') or not match.get('port'):
            return unavailable(environ, start_response, target, 'This match is still being prepared.')
        port = int(match['port'])
        if environ.get('QUERY_STRING'):
            target += '?'+environ['QUERY_STRING']
        headers = {}
        for key, value in environ.items():
            if key.startswith('HTTP_'):
                name = key[5:].replace('_', '-').lower()
                if name in HOP or name in DROP:
                    continue
                headers[name] = value
        if environ.get('CONTENT_TYPE'):
            headers['content-type'] = environ['CONTENT_TYPE']
        body = None
        length = int(environ.get('CONTENT_LENGTH') or 0)
        if length:
            body = environ['wsgi.input'].read(length)
            headers['content-length'] = str(len(body))
        headers['host'] = f'127.0.0.1:{port}'
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=300)
        try:
            conn.request(environ['REQUEST_METHOD'], target, body=body, headers=headers)
            resp = conn.getresponse()
        except OSError as error:
            conn.close()
            return unavailable(environ, start_response, target, f'The match server is not reachable ({error}).')
        out = [(k, v) for k, v in resp.getheaders() if k.lower() not in HOP]
        start_response(f'{resp.status} {resp.reason}', out)

        def stream():
            try:
                while True:
                    chunk = resp.read(CHUNK)
                    if not chunk:
                        break
                    yield chunk
            finally:
                conn.close()
        return stream()

    def unavailable(environ, start_response, target, why):
        # the page itself goes back to the landing page (where the match shows as being prepared); a request of the
        # page's scripts gets a plain error
        if environ.get('REQUEST_METHOD') in ('GET', 'HEAD') and target == '/':
            return redirect(start_response, '/__demo/home')
        start_response('502 Bad Gateway', [('Content-Type', 'application/json')])
        return [json.dumps({'error': why}).encode('utf-8')]
    return app


def keep_awake():
    """Ask Windows not to idle-sleep while this process runs (ES_CONTINUOUS | ES_SYSTEM_REQUIRED, without
    ES_DISPLAY_REQUIRED: the screen may still turn off). It ends with the process; no setting is changed."""
    if sys.platform != 'win32':
        return False
    import ctypes
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True)
    ap.add_argument('--allow-sleep', action='store_true', help='let the computer idle-sleep while the demo runs')
    args = ap.parse_args(argv)
    config = LiveConfig(args.config)
    if not args.allow_sleep and keep_awake():
        print('Keeping this computer awake while the demo runs (the screen may turn off; --allow-sleep to let it sleep).',
              flush=True)
    from waitress import serve
    cfg = config()
    print(f"PitchIQ demo gateway on http://127.0.0.1:{cfg['port']} for "
          + ', '.join(f"{m['id']} (port {m.get('port')}{', pending' if m.get('pending') else ''})" for m in cfg['matches']),
          flush=True)
    serve(app_for(config), host='127.0.0.1', port=int(cfg['port']), threads=16, channel_timeout=300,
          connection_limit=200, asyncore_use_poll=True)


if __name__ == '__main__':
    sys.exit(main())
