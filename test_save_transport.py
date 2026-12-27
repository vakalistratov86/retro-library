"""Run the real DAV save transfers against an isolated loopback HTTP fixture."""
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
from socketserver import TCPServer
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urlsplit

import save_sync
import service as s


class MemoryDAV(BaseHTTPRequestHandler):
    server_version = 'RetroArch/fixture'

    def log_message(self, *args):
        pass

    def reply(self, status, data=b''):
        self.server.requests.append((self.command, self.path, status))
        self.send_response(status)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != '/list':
            value = self.server.files.get(unquote(url.path).lstrip('/'))
            return self.reply(404) if value is None else self.reply(200, value)
        root = parse_qs(url.query)['path'][0].strip('/')
        if root not in self.server.dirs:
            return self.reply(404)
        rows = []
        for path in sorted(self.server.dirs | self.server.files.keys()):
            parent, _, name = path.rpartition('/')
            if path and parent == root:
                row = dict(name=name, path='/' + path)
                if path in self.server.files:
                    row['size'] = len(self.server.files[path])
                else:
                    row['path'] += '/'
                rows.append(row)
        self.reply(200, json.dumps(rows, ensure_ascii=False).encode())

    def do_MKCOL(self):
        path = unquote(self.path).lstrip('/')
        if path.rpartition('/')[0] not in self.server.dirs:
            return self.reply(409)
        if path in self.server.dirs:
            return self.reply(405)
        self.server.dirs.add(path)
        self.reply(201)

    def do_PUT(self):
        path = unquote(self.path).lstrip('/')
        if path.rpartition('/')[0] not in self.server.dirs:
            return self.reply(409)
        if self.headers.get('Content-Type') != 'application/octet-stream':
            return self.reply(415)
        data = self.rfile.read(int(self.headers['Content-Length']))
        self.server.files[path] = data
        # Simulate another writer during the upload without timing-dependent sleeps.
        self.server.files.update(self.server.after_put)
        self.reply(201)

    def do_MOVE(self):
        source = unquote(self.path).lstrip('/')
        destination = self.headers['Destination']
        overwrite = self.headers['Overwrite']
        self.server.moves.append((destination, overwrite))
        target = urlsplit(destination)
        if target.netloc != '127.0.0.1:8080' or target.scheme != 'http' or overwrite not in ('F', 'T'):
            return self.reply(400)
        path = unquote(target.path).lstrip('/')
        if path.rpartition('/')[0] not in self.server.dirs:
            return self.reply(409)
        if overwrite == 'F' and path in self.server.files:
            return self.reply(412)
        self.server.files[path] = self.server.files.pop(source)
        self.reply(204)


class SaveTransportTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.temp / 'fixture.state1'
        self.enterContext(patch.object(s, 'STATE', self.temp))
        self.enterContext(patch.object(s, 'hash_cache', {}))
        server = self.server = self.enterContext(TCPServer(('127.0.0.1', 0), MemoryDAV))
        server.dirs, server.files, server.after_put = {''}, {}, {}
        server.requests, server.moves = [], []
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

        # Only service sees this factory. The virtual ports never reach the socket.
        self.ports = []

        def loopback(host, port, timeout):
            self.assertEqual(host, '127.0.0.1')
            self.assertIn(port, (80, 8080))
            self.ports.append(port)
            return HTTPConnection(*server.server_address, timeout=3)

        self.enterContext(patch.object(s, 'TARGET', '127.0.0.1'))
        self.enterContext(patch.object(s, 'http', SimpleNamespace(client=SimpleNamespace(HTTPConnection=loopback))))
        self.dav = s.DAV()

    def test_round_trip_nested_state_with_literal_escapes(self):
        folder = 'states/Тест %20 + 100%'
        slot = folder + '/Уровень %2F & бонус.state1'
        content = bytes(range(256)) * 2050
        self.source.write_bytes(content)
        self.assertIsNone(self.dav.listing(folder))
        self.dav.publish(slot, self.source)
        self.assertEqual(self.server.files, {slot: content})
        self.assertIn(('MKCOL', '/' + quote(folder), 201), self.server.requests)
        self.assertEqual(self.server.moves, [('http://127.0.0.1:8080/' + quote(slot), 'F')])
        self.assertEqual(save_sync.remote_slots(s, self.dav), {slot: len(content)})
        self.assertIn(('GET', '/list?path=' + quote('/' + folder + '/', safe=''), 200), self.server.requests)
        dest = self.temp / 'received'
        progress = []
        result = self.dav.remote_hash(slot, dest, lambda kind, n: progress.append((kind, n)))
        self.assertEqual(result, (sha256(content).hexdigest(), len(content)))
        self.assertEqual(dest.read_bytes(), content)
        self.assertEqual(progress[-1], ('verify', len(content)))
        self.assertGreater(len(progress), 1)
        self.assertEqual(self.ports, [80 if path.startswith('/list?') else 8080
                                      for _, path, _ in self.server.requests])

    def test_create_refuses_existing_then_verified_overwrite(self):
        slot = 'saves/Пример 50%.srm'
        self.server.dirs.add('saves')
        self.server.files[slot] = b'first'
        self.source.write_bytes(b'other')
        with self.assertRaisesRegex(RuntimeError, 'HTTP 412'):
            self.dav.publish(slot, self.source)
        self.assertEqual(self.server.files[slot], b'first')
        self.dav.publish(slot, self.source, overwrite=True, expected_remote=sha256(b'first').hexdigest())
        target = 'http://127.0.0.1:8080/' + quote(slot)
        self.assertEqual(self.server.moves, [(target, 'F'), (target, 'T')])
        self.assertEqual(self.server.files, {slot: b'other'})
        staging = '/downloads/RetroArch-Sync-Temp/' + sha256(slot.encode()).hexdigest() + '.part'
        self.assertEqual(self.server.requests[-4:], [
            ('PUT', staging, 201), ('GET', staging, 200),
            ('GET', '/' + quote(slot), 200), ('MOVE', staging, 204)])

    def test_changed_remote_during_put_prevents_move(self):
        slot = 'saves/Game.srm'
        self.server.dirs.add('saves')
        self.server.files[slot] = b'first'
        self.server.after_put[slot] = b'newer'
        self.source.write_bytes(b'other')
        with self.assertRaises(RuntimeError):
            self.dav.publish(slot, self.source, overwrite=True, expected_remote=sha256(b'first').hexdigest())
        self.assertEqual(self.server.requests[-1], ('GET', '/' + slot, 200))
        self.assertEqual(self.server.moves, [])
        self.assertEqual(self.server.files[slot], b'newer')

    def test_damaged_staging_never_reaches_destination(self):
        slot = 'saves/Game.srm'
        staging = 'downloads/RetroArch-Sync-Temp/' + sha256(slot.encode()).hexdigest() + '.part'
        self.server.after_put[staging] = b'wrong'
        self.source.write_bytes(b'valid')
        with self.assertRaisesRegex(RuntimeError, 'Контрольная сумма'):
            self.dav.publish(slot, self.source)
        self.assertEqual(self.server.moves, [])
        self.assertNotIn(slot, self.server.files)
