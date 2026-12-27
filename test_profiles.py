"""Profile operations use only synthetic, in-memory Apple TV files."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import unquote

import profiles as p
import service as s


class SettingsDAV:
    def __init__(self):
        self.data = {
            'config/retroarch.cfg': b'audio_latency = "64"\naudio_sync = "true"\npassword = "sensitive_value"\n',
            'config/Nestopia/Example.cfg': b'audio_latency = "96"\ncustom = "1"\n',
            'config/Nestopia/Nestopia.opt': b'nestopia_audio_type = "stereo"\n',
            'config/DOSBox-pure/Future Wars.opt': b'dosbox_pure_cycles = "auto"\n',
            'config/remaps/Nestopia/user.rmp': b'remap',
            'autoconfig/mfi/controller.cfg': b'controller',
            'saves/Nestopia/game.srm': b'saved game',
        }
        self.fail = None
        self.writes = []

    def listing(self, folder):
        prefix = folder + '/' if folder else ''
        items = {}
        for path, data in self.data.items():
            if path.startswith(prefix):
                name, rest, _ = path[len(prefix):].partition('/')
                items[name] = dict(name=name) if rest else dict(name=name, size=len(data))
        return list(items.values())

    def remote_hash(self, path, destination=None):
        data = self.data[path]
        if destination:
            destination.write_bytes(data)
        return hashlib.sha256(data).hexdigest(), len(data)

    def publish(self, path, local, overwrite=False):
        if self.fail == path:
            raise ConnectionError('interrupted')
        if not overwrite and path in self.data:
            raise ValueError('conflict')
        self.writes.append(path)
        self.data[path] = local.read_bytes()

    def request(self, method, path):
        if method != 'DELETE':
            raise ValueError(method)
        del self.data[unquote(path[1:])]


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dav = SettingsDAV()
        for key, value in [('ROOT', Path(temp.name) / 'library'), ('STATE', Path(temp.name) / 'state'),
                           ('DAV', lambda: self.dav), ('status', dict(events=[], restore={}, backup={}))]:
            change = patch.object(s, key, value)
            change.start()
            self.addCleanup(change.stop)
        s.ROOT.mkdir()
        s.STATE.mkdir()
        p.seed(s)

    def api(self, op, **args):
        return p.handle(s, op, args)

    def send(self, info, item):
        return self.api('send', id=item['id'], revision=info['revision'], version=item['version'])

    def test_presets_are_idempotent_and_core_scoped(self):
        p.seed(s)
        info = self.api('refresh')
        self.assertEqual(len(info['profiles']), 6)
        self.assertNotIn('sensitive_value', json.dumps(info))
        original = self.dav.data.copy()
        nes = next(row for row in info['profiles'] if row['system'] == 'NES')
        self.assertFalse(any(row['key'] == 'audio_sync' for row in nes['changes']))
        result = self.send(info, nes)
        self.assertEqual(result['active'], nes['id'])
        self.assertTrue(all(path.startswith('config/Nestopia/') for path in self.dav.writes))
        self.assertIn(b'custom = "1"', self.dav.data['config/Nestopia/Example.cfg'])
        self.assertIn(b'"128"', self.dav.data['config/Nestopia/Example.cfg'])
        undo = next(row for row in result['profiles'] if row['id'] == result['undo'])
        self.send(result, undo)
        self.assertEqual(self.dav.data, original)

    def test_combined_preserves_saves_and_rechecks(self):
        info = self.api('refresh')
        combined = info['profiles'][0]
        self.assertEqual(combined['system'], 'all')
        self.dav.data['config/retroarch.cfg'] += b'other = "1"\n'
        with self.assertRaises(ValueError):
            self.send(info, combined)
        self.assertFalse(self.dav.writes)
        info = self.api('refresh')
        result = self.send(info, combined)
        self.assertEqual(result['active'], combined['id'])
        for core, *_ in p.PRESETS.values():
            self.assertIn(f'config/{core}/{core}.opt', self.dav.data)
        self.assertIn(b'"1320"', self.dav.data['config/DOSBox-pure/Future Wars.opt'])
        self.assertEqual(self.dav.data['saves/Nestopia/game.srm'], b'saved game')
        self.assertEqual(self.dav.data['autoconfig/mfi/controller.cfg'], b'controller')

    def test_partial_write_has_complete_rollback(self):
        info = self.api('refresh')
        original = self.dav.data.copy()
        self.dav.fail = 'config/Nestopia/Nestopia.opt'
        with self.assertRaises(RuntimeError):
            self.send(info, info['profiles'][0])
        self.assertTrue(self.dav.writes)
        self.dav.fail = None
        info = self.api('refresh')
        self.send(info, next(row for row in info['profiles'] if row['id'] == info['undo']))
        self.assertEqual(self.dav.data, original)

    def test_snapshot_crud_and_guards(self):
        saved = self.api('save', name='Settings')
        ident = saved['selected']
        self.assertEqual(ident, saved['active'])
        with self.assertRaises(ValueError):
            self.api('save', name='settings')
        with self.assertRaises(ValueError):
            self.api('delete', id='../selection')
        with s.sync_lock, self.assertRaises(ValueError):
            self.api('refresh')
        with s.backup_lock, self.assertRaises(ValueError):
            self.api('delete', id=ident)
        self.api('edit', id=ident, name='Changed')
        self.assertEqual(self.api('list')['profiles'][0]['name'], 'Changed')
        self.api('delete', id=ident)
        self.assertEqual(len(self.api('list')['profiles']), 6)
        self.assertFalse(self.dav.writes)

    def test_backup_restores_all_profiles_and_selection(self):
        ident = self.api('save', name='Original')['selected']
        selection = {'downloads/Library/NES/game.nes': False}
        s.atomic_json(s.STATE / 'selection.json', selection)
        s.make_backup('download', capture=True)
        name = s.status['backup']['name']
        manifest = s.verify_archive(s.backup_path(name))
        self.assertIn('apple-tv/autoconfig/mfi/controller.cfg', manifest['files'])
        self.assertIn('apple-tv/config/remaps/Nestopia/user.rmp', manifest['files'])
        self.assertEqual(s.restore_plan(manifest)['profiles'], 7)
        self.api('delete', id=ident)
        (s.STATE / 'selection.json').unlink()
        self.dav.data['config/retroarch.cfg'] = b'changed config'
        s.restore_backup(name, False)
        self.assertEqual(s.status['restore']['phase'], 'complete', s.status['restore'])
        self.assertEqual(s.read_json(s.STATE / 'selection.json', {}), selection)
        self.assertEqual(len(p.records(s)), 7)
        if os.name == 'posix':
            profile = s.STATE / 'profiles' / (ident + '.json')
            self.assertEqual(profile.stat().st_mode & 0o077, 0)
            capture = next((s.STATE / 'captures').glob('restored-*'))
            self.assertEqual(capture.stat().st_mode & 0o077, 0)
        self.assertFalse(self.dav.writes)
        info = self.api('refresh')
        self.send(info, next(row for row in info['profiles'] if row['id'] == ident))
        self.assertIn(b'audio_latency', self.dav.data['config/retroarch.cfg'])

    def test_offline_backup_includes_rollback_and_capture_can_be_imported_alone(self):
        info = self.api('refresh')
        self.send(info, info['profiles'][0])
        s.make_backup('download', capture=False)
        plan = s.restore_plan(s.verify_archive(s.backup_path(s.status['backup']['name'])))
        self.assertEqual((plan['profiles'], plan['saves']), (7, 0))
        s.make_backup('download', capture=True)
        s.restore_backup(s.status['backup']['name'])
        self.assertEqual(s.status['restore']['phase'], 'complete')
        self.assertTrue(any(x['name'].startswith('Из архива') for x in p.records(s)))

    def test_reject_unsafe_restore_members_and_settings(self):
        for path in ('../retroarch.cfg', 'config/../another.cfg', 'downloads/a.cfg',
                     'config/tool.py', 'saves/game.srm', 'config//test.opt', 'config/.hidden.cfg'):
            self.assertFalse(p.allowed(path))
            with self.assertRaises(ValueError):
                p.decode(p.encode({'config/retroarch.cfg': b'cfg', path: b'bad'}))
        with self.assertRaises(ValueError):
            s.restore_member('state/profiles/../selection.json')

    def test_http_list_and_csrf(self):
        with s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                for token, code in [('wrong', 403), (s.csrf, 200)]:
                    client = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                    # This endpoint accepts an empty POST. A rejected request closes
                    # immediately, so avoid racing a second TCP packet on Windows.
                    client.request('POST', '/api/profiles/list', headers={'X-CSRF-Token': token})
                    response = client.getresponse()
                    payload = json.loads(response.read())
                    client.close()
                    self.assertEqual(response.status, code, payload)
                    if code == 200:
                        self.assertEqual(len(payload['profiles']), 6)
            finally:
                server.shutdown()
