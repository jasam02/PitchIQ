"""A second server on a port already in use refuses to start (audit REL-31): server.port_in_use. A second PitchIQ
used to load the models again, mark the first one's running match 'stopped' and share the port with it (waitress sets
SO_REUSEADDR). No server is started here: the check alone, against a socket the test opens on a free port.

Run:  python -m unittest test_single_instance          (from this directory)
"""
import socket
import tempfile
import unittest

from test_footage import load_server


class SecondLaunch(unittest.TestCase):
    def test_a_port_someone_listens_on_is_in_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = load_server(tmp)
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            try:
                self.assertTrue(server.port_in_use(port))
            finally:
                listener.close()
            self.assertFalse(server.port_in_use(port))


if __name__ == '__main__':
    unittest.main()
