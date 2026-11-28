"""The view-only demo: server.py --demo (refuses every change, injects demo.js, never trains a model) and
tools/demo_gateway.py (one password, a landing page, the visitor's match chosen by a cookie, requests streamed to that
match's server unchanged: ranges, gzip bodies; the visitor's password, cookie and origin not passed on).

Run:  python -m unittest test_demo          (from this directory)
"""
import base64
import gzip
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from tools import demo_gateway  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Backend(http.server.BaseHTTPRequestHandler):
    """A stand-in match server: echoes what it was sent; /blob answers byte ranges; /gz a gzip body."""
    seen = []
    BLOB = bytes(range(256))*40

    def log_message(self, *a):
        pass

    def do_GET(self):
        Backend.seen.append({'path': self.path, 'headers': dict(self.headers)})
        if self.path == '/blob':
            rng = self.headers.get('Range')
            if rng:
                a, b = (int(x) for x in rng.split('=')[1].split('-'))
                part = self.BLOB[a:b+1]
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {a}-{b}/{len(self.BLOB)}')
            else:
                part = self.BLOB
                self.send_response(200)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(len(part)))
            self.end_headers()
            self.wfile.write(part)
            return
        if self.path == '/gz':
            body = gzip.compress(b'{"frames": [1, 2, 3]}')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        body = json.dumps({'path': self.path, 'host': self.headers.get('Host')}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Gateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend_port = free_port()
        cls.backend = http.server.ThreadingHTTPServer(('127.0.0.1', cls.backend_port), Backend)
        threading.Thread(target=cls.backend.serve_forever, daemon=True).start()
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        (d/'password.txt').write_text('correct-horse\n', encoding='utf-8')
        (d/'demo.json').write_text(json.dumps({'port': 0, 'passwordFile': 'password.txt', 'title': 'Test demo',
                                               'matches': [{'id': 'pro', 'kind': 'Professional match', 'title': 'Pro <b>',
                                                            'port': cls.backend_port},
                                                           {'id': 'amateur', 'title': 'Amateur', 'port': free_port()}]}),
                                   encoding='utf-8')
        cls.config_path = d/'demo.json'
        cls.config = demo_gateway.LiveConfig(cls.config_path)
        cls.gw_port = free_port()
        from waitress.server import create_server
        cls.gw = create_server(demo_gateway.app_for(cls.config), host='127.0.0.1', port=cls.gw_port, threads=4)
        threading.Thread(target=cls.gw.run, daemon=True).start()
        time.sleep(.3)

    @classmethod
    def tearDownClass(cls):
        cls.gw.close()
        cls.backend.shutdown()
        cls.tmp.cleanup()

    def get(self, path, password='correct-horse', cookie=None, headers=None):
        req = urllib.request.Request(f'http://127.0.0.1:{self.gw_port}{path}', headers=dict(headers or {}))
        if password is not None:
            req.add_header('Authorization', 'Basic '+base64.b64encode(f'anyone:{password}'.encode()).decode())
        if cookie:
            req.add_header('Cookie', cookie)

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            r = opener.open(req, timeout=10)
            return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def test_the_password_is_needed_for_everything(self):
        for path in ('/', '/__demo/home', '/api/status'):
            code, headers, _ = self.get(path, password=None)
            self.assertEqual(code, 401, path)
            self.assertIn('Basic', {k.lower(): v for k, v in headers.items()}.get('www-authenticate', ''))
        self.assertEqual(self.get('/', password='wrong')[0], 401)

    def test_the_landing_page_lists_the_matches_escaped(self):
        code, _, body = self.get('/')
        self.assertEqual(code, 200)
        text = body.decode()
        self.assertIn('/__demo/choose?m=pro', text)
        self.assertIn('Pro &lt;b&gt;', text)
        self.assertNotIn('Pro <b>', text)

    def test_choosing_sets_a_cookie_and_the_match_is_proxied(self):
        code, headers, _ = self.get('/__demo/choose?m=pro')
        self.assertEqual(code, 302)
        self.assertIn('pitchiq_demo=pro', headers.get('Set-Cookie', ''))
        self.assertEqual(self.get('/__demo/choose?m=nope')[1].get('Location'), '/__demo/home')
        Backend.seen.clear()
        code, _, body = self.get('/api/status?x=1', cookie='pitchiq_demo=pro',
                                 headers={'Origin': 'https://example.trycloudflare.com', 'X-Forwarded-For': '1.2.3.4'})
        self.assertEqual(code, 200)
        answer = json.loads(body)
        self.assertEqual(answer['path'], '/api/status?x=1')
        self.assertEqual(answer['host'], f'127.0.0.1:{self.backend_port}')
        sent = {k.lower(): v for k, v in Backend.seen[-1]['headers'].items()}
        for gone in ('authorization', 'cookie', 'origin', 'x-forwarded-for'):
            self.assertNotIn(gone, sent)

    def test_ranges_and_gzip_pass_through_unchanged(self):
        code, headers, body = self.get('/blob', cookie='pitchiq_demo=pro', headers={'Range': 'bytes=100-199'})
        self.assertEqual(code, 206)
        self.assertEqual(body, Backend.BLOB[100:200])
        self.assertEqual(headers.get('Content-Range'), f'bytes 100-199/{len(Backend.BLOB)}')
        code, headers, body = self.get('/gz', cookie='pitchiq_demo=pro')
        self.assertEqual(headers.get('Content-Encoding'), 'gzip')
        self.assertEqual(json.loads(gzip.decompress(body)), {'frames': [1, 2, 3]})

    def test_without_a_choice_the_page_is_the_landing_page(self):
        code, _, body = self.get('/')
        self.assertIn(b'Pick a match', body)
        code, _, body = self.get('/api/status')
        self.assertEqual(code, 409)

    def test_a_server_that_is_down_is_a_bad_gateway(self):
        code, _, body = self.get('/api/status', cookie='pitchiq_demo=amateur')
        self.assertEqual(code, 502)

    def test_a_match_without_its_server_is_being_prepared(self):
        # amateur's server is not running: its card is not a link, it cannot be chosen, and its page goes home
        text = self.get('/')[2].decode()
        self.assertIn('/__demo/choose?m=pro', text)
        self.assertNotIn('/__demo/choose?m=amateur', text)
        self.assertIn('Being prepared', text)
        code, headers, _ = self.get('/__demo/choose?m=amateur')
        self.assertEqual((code, headers.get('Location')), (302, '/__demo/home'))
        self.assertNotIn('Set-Cookie', headers)
        code, headers, _ = self.get('/', cookie='pitchiq_demo=amateur')
        self.assertEqual((code, headers.get('Location')), (302, '/__demo/home'))

    def test_a_match_added_later_appears_without_a_restart(self):
        import json as _json
        original = self.config_path.read_text(encoding='utf-8')
        try:
            config = _json.loads(original)
            config['matches'].append({'id': 'later', 'kind': 'Amateur match', 'title': 'Added later', 'pending': True,
                                      'port': self.backend_port})
            self.config_path.write_text(_json.dumps(config), encoding='utf-8')
            text = self.get('/')[2].decode()
            self.assertIn('Added later', text)
            self.assertIn('Three full matches', text)
            self.assertNotIn('/__demo/choose?m=later', text, 'a pending match is being prepared even with a server')
            self.assertEqual(self.get('/__demo/choose?m=later')[1].get('Location'), '/__demo/home')
            config['matches'][-1].pop('pending')
            self.config_path.write_text(_json.dumps(config, indent=1), encoding='utf-8')
            self.assertIn('/__demo/choose?m=later', self.get('/')[2].decode())
            self.config_path.write_text('{broken', encoding='utf-8')
            self.assertIn('/__demo/choose?m=later', self.get('/')[2].decode(), 'a broken edit keeps the last configuration')
        finally:
            self.config_path.write_text(original, encoding='utf-8')
        self.assertNotIn('Added later', self.get('/')[2].decode())


class ServerDemoMode(unittest.TestCase):
    """server.py --demo as a real process on a tiny generated video (slow: the server imports torch), run from a
    temporary copy of the app (as tools/demo_setup.py makes it): never from this checkout, whose runs/ a server reads
    and writes."""

    @classmethod
    def setUpClass(cls):
        import cv2
        import numpy as np
        import shutil
        from tools import demo_setup
        cls.tmp = tempfile.TemporaryDirectory()
        cls.app = Path(cls.tmp.name)/'app'
        for name in demo_setup.app_files():
            (cls.app/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(os.path.join(ROOT, name), cls.app/name)
        video = Path(cls.tmp.name)/'tiny.mp4'
        w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*'mp4v'), 25, (64, 48))
        for k in range(10):
            w.write(np.full((48, 64, 3), k*20, np.uint8))
        w.release()
        cls.port = free_port()
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        env.pop('CUDA_VISIBLE_DEVICES', None)   # set to -1 in this process by the coaching tools' tests; the server needs the GPU
        cls.proc = subprocess.Popen([sys.executable, str(cls.app/'server.py'), '--demo', '--port', str(cls.port),
                                     '--video', str(video), '--demo-title', 'Test match </script>', '--demo-start', '12.5'],
                                    cwd=str(cls.app), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        deadline = time.time()+120
        while time.time() < deadline:
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{cls.port}/api/status', timeout=2).read()
                break
            except (urllib.error.URLError, ConnectionError, OSError):
                if cls.proc.poll() is not None:
                    raise RuntimeError(cls.proc.stdout.read().decode(errors='replace'))
                time.sleep(.5)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.proc.stdout.close()
        cls.tmp.cleanup()

    def request(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', data=data,
                                     headers={'Content-Type': 'application/json'} if data else {})
        try:
            r = urllib.request.urlopen(req, timeout=20)
            return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_changes_are_refused(self):
        for path, body in (('/api/run', {}), ('/api/correction', {'kind': 'exclude'}), ('/api/open', {'file': 'x.mp4'}),
                           ('/api/match/start', {}), ('/api/match/correction', {}), ('/api/coaching/settings', {}),
                           ('/api/team-shape/settings', {})):
            code, answer = self.request(path, body)
            self.assertEqual(code, 403, path)
            self.assertIn('view-only demo', json.loads(answer)['error'])

    def test_compute_only_builds_are_let_through(self):
        for path in ('/api/match/intel/build', '/api/possession2/build', '/api/coaching/build',
                     '/api/coaching/moments/build'):
            code, answer = self.request(path, {'match': 'none', 'team': 'A'})
            self.assertNotEqual(code, 403, path)

    def test_the_page_carries_the_demo_script(self):
        code, page = self.request('/')
        self.assertEqual(code, 200)
        text = page.decode('utf-8')
        self.assertIn('window.PITCHIQ_DEMO={"title": "Test match \\u003c/script>"', text)
        self.assertIn('"start": 12.5}', text)
        self.assertEqual(text.count('</script>'), text.count('<script'), 'the title cannot close the script')
        self.assertIn('<script src="/demo.js"></script></body>', text)
        code, script = self.request('/demo.js')
        self.assertEqual(code, 200)
        self.assertIn(b'heroOpenMatch', script)
        self.assertIn(b"'.km-prev'", script, 'the earlier coaching report (not buildable on a full match) is hidden')


class Setup(unittest.TestCase):
    """tools/demo_setup.py: the match spec and the start script (pending matches are not started; the start time)."""

    def test_the_match_spec(self):
        from tools import demo_setup
        self.assertEqual(demo_setup.parse_spec('pro:eb089e931cd2d6b4/20261120-143827-91b01a@135'),
                         ('pro', 'eb089e931cd2d6b4', '20261120-143827-91b01a', 135.0))
        self.assertEqual(demo_setup.parse_spec('a:k/m'), ('a', 'k', 'm', None))
        for bad in ('pro', 'pro:k', 'pro:k/m@soon'):
            with self.assertRaises(SystemExit):
                demo_setup.parse_spec(bad)

    def test_the_start_script(self):
        from tools import demo_setup
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            matches = [{'id': 'pro', 'kind': 'Professional match', 'title': 'Pro', 'port': 8781, 'video': 'uploads/k1.mp4',
                        'match': 'm1', 'start': 135.0},
                       {'id': 'amateur', 'kind': 'Amateur match', 'title': 'Am', 'port': 8782, 'video': 'uploads/k2.mp4',
                        'match': 'm2', 'start': None, 'pending': True}]
            demo_setup.write_scripts(out, out/'app', matches, 'C:/tools/cloudflared.exe', 8780)
            raw = (out/'start_demo.cmd').read_bytes()
            self.assertEqual(raw.count(b'\r\n'), raw.count(b'\n'), 'CRLF for cmd.exe')
            lines = raw.decode('utf-8').splitlines()
            servers = [x for x in lines if 'server.py --demo' in x]
            self.assertEqual(len(servers), 1, 'the pending match has no server yet')
            self.assertIn('--port 8781', servers[0])
            self.assertIn('--demo-start 135', servers[0])
            self.assertIn('--demo-title "Professional match: Pro"', servers[0])
            self.assertTrue(any(x.startswith('rem amateur: still being analysed') for x in lines))
            self.assertTrue(any('demo_gateway.py' in x for x in lines))
            self.assertTrue(any('tunnel --no-autoupdate --url http://127.0.0.1:8780' in x for x in lines))
            warm = [x for x in lines if 'demo_warm.py' in x]
            self.assertEqual(len(warm), 1)
            self.assertIn('--log', warm[0])
            self.assertIn('--no-previous-report', warm[0], 'the earlier report is hidden in the demo')
            self.assertNotIn('cmd /c', warm[0])


if __name__ == '__main__':
    unittest.main()
