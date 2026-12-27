import copy
import hashlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import service as s


class FakeDAV:
    data = {}
    fail = False
    publishes = []

    def listing(self, rel):
        if self.fail:
            raise ConnectionError('offline')
        prefix = rel.strip('/') + '/' if rel else ''
        return [{'name': p[len(prefix):], 'path': '/' + p, 'size': len(content)} for p, content in self.data.items() if p.startswith(prefix) and '/' not in p[len(prefix):]]

    def remote_hash(self, rel, destination=None):
        content = self.data[rel]
        if destination:
            destination.write_bytes(content)
        return hashlib.sha256(content).hexdigest(), len(content)

    def publish(self, rel, local, overwrite=False, progress=None, expected_remote=None):
        if expected_remote is not None and self.remote_hash(rel)[0] != expected_remote:
            raise RuntimeError('Remote changed during transfer')
        if rel in self.data and not overwrite:
            raise RuntimeError('overwrite refused')
        self.data[rel] = local.read_bytes()
        self.publishes.append((rel, overwrite))


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patches = [patch.object(s, 'ROOT', self.root / 'library'), patch.object(s, 'STATE', self.root / 'state'),
                        patch.object(s, 'recovery', None)]
        for p in self.patches:
            p.start()
        s.ROOT.mkdir()
        s.STATE.mkdir()
        s.hash_cache.clear()
        s.status.update(files={}, events=[], backup={}, online=None)
        FakeDAV.data = {}
        FakeDAV.fail = False
        FakeDAV.publishes = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.temp.cleanup()

    def file(self, rel, data=b'ROM content'):
        p = s.ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_restore_missing_without_touching_conflicts(self):
        self.file('downloads/Library/NES/new.nes')
        self.file('system/custom.bin', b'our bios')
        FakeDAV.data['system/custom.bin'] = b'other existing bios'
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertEqual(FakeDAV.data['downloads/Library/NES/new.nes'], b'ROM content')
        self.assertEqual(FakeDAV.data['system/custom.bin'], b'other existing bios')
        self.assertEqual(s.status['files']['system/custom.bin']['state'], 'conflict')
        FakeDAV.data.pop('downloads/Library/NES/new.nes')
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertIn('downloads/Library/NES/new.nes', FakeDAV.data)

    def test_offline_does_not_publish(self):
        self.file('downloads/Library/NES/new.nes')
        FakeDAV.fail = True
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertFalse(s.status['online'])
        self.assertEqual(FakeDAV.publishes, [])
        self.assertIsNone(s.progress_snapshot()['progress'])

    def test_home_summary_is_historical_and_bound_to_one_target(self):
        self.file('downloads/Library/NES/new.nes')
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
            prior = s.previous_summary()
            self.assertEqual(prior['files'], 1)
            self.assertEqual(prior, s.progress_snapshot()['last_sync_summary'])
            FakeDAV.fail = True
            s.scan_once()
            self.assertEqual(s.status['phase'], 'waiting')
            self.assertEqual(prior, s.previous_summary())
        with patch.object(s, 'TARGET', 'other-host'):
            self.assertIsNone(s.previous_summary())
        with patch.object(s, 'recovery', None):
            self.assertIsNone(s.progress_snapshot()['progress'])
        (s.STATE / 'last-sync-summary.json').write_text('invalid', 'utf-8')
        self.assertIsNone(s.previous_summary())

    def test_home_summary_distinguishes_files_playlists_and_save_slots(self):
        results = {'saves/one.srm': {'state': 'present'}, 'states/two.state': {'state': 'conflict'},
                   'playlists/NES.lpl': {'state': 'present'}, 'playlists/DOS.lpl': {'state': 'update', 'size': 1}}
        s1 = s.sync_summary('time', s.Recovery([], results).counts, results)
        self.assertEqual((s1['games_total'], s1['files'], s1['files_total']), (0, 2, 4))
        self.assertEqual((s1['saves'], s1['saves_total']), (1, 2))
        self.assertEqual((s1['playlists'], s1['playlists_total']), (1, 2))

    def test_bad_optional_theme_cannot_fail_library_sync(self):
        self.file('downloads/Library/NES/new.nes')
        with patch.object(s, 'DAV', FakeDAV), patch.object(s.themes, 'sync_art', side_effect=ValueError('bad card')):
            s.scan_once()
        self.assertIn('downloads/Library/NES/new.nes', FakeDAV.data)
        self.assertEqual(s.status['phase'], 'idle')
        self.assertFalse(s.status['error'])
        self.assertIn('bad card', str(s.status['events']))

    def test_progress_for_nested_discs_art_and_selection(self):
        prefix = 'downloads/Library/PlayStation/'
        self.file(prefix + 'set.m3u', b'disc.cue\n')
        self.file(prefix + 'disc.cue', b'FILE "track.bin" BINARY\n')
        self.file(prefix + 'track.bin')
        self.file('system/test.bin')
        self.file('downloads/Library/NES/skip.nes')
        s.add_playlist_entry('PlayStation', 'set.m3u')
        s.add_playlist_entry('NES', 'skip.nes')
        s.set_selection(['downloads/Library/NES/skip.nes'], False)
        art = 'thumbnails/' + s.SYSTEMS['PlayStation'][0] + '/Named_Snaps/set.png'
        self.file(art)
        snapshots = {}

        class ObservedDAV(FakeDAV):
            def publish(self, rel, local, overwrite=False, progress=None):
                snapshots[rel] = s.progress_snapshot()['progress']
                super().publish(rel, local, overwrite)

        with patch.object(s, 'DAV', ObservedDAV):
            s.scan_once()
        first = next(iter(snapshots.values()))
        self.assertEqual(first['queue'], dict(downloads=3, thumbnails=1, system=1, playlists=2))
        self.assertEqual(first['games_total'], 1)
        for path in (prefix + 'track.bin', art):
            self.assertEqual(snapshots[path]['current']['game'], prefix + 'set.m3u')
        self.assertEqual(snapshots[prefix + 'track.bin']['games'], 0)
        self.assertEqual(snapshots[art]['games'], 1)
        last = s.progress_snapshot()['progress']
        self.assertEqual((last['files'], last['files_total'], sum(last['queue'].values())), (7, 7, 0))
        self.assertIsNone(last['current'])

    def test_progress_rates_pause_and_conflicts(self):
        results = {'downloads/test.bin': dict(state='missing', size=1000),
                   'system/test.bin': dict(state='conflict', size=10)}
        with patch('recovery.time.monotonic', side_effect=[0, 0, 0, 1, 1, 7, 8, 8, 9, 9, 9]):
            tracker = s.Recovery([], results)
            tracker.start('downloads/test.bin')
            tracker.measure('send', 0)
            tracker.measure('send', 500)
            send = tracker.snapshot('syncing')['current']
            self.assertEqual((send['speed'], send['eta'], send['queue_eta']), (500, 1, 3))
            self.assertIsNone(tracker.snapshot('syncing')['current']['speed'])
            tracker.measure('send', 1000)
            tracker.measure('verify', 0)
            tracker.measure('verify', 250)
            verify = tracker.snapshot('syncing')['current']
            self.assertEqual((verify['speed'], verify['eta'], verify['queue_eta']), (250, 3, 3))
            self.assertIsNone(tracker.snapshot('waiting')['current']['queue_eta'])
        self.assertEqual(tracker.counts['conflicts'], 1)
        self.assertEqual(sum(tracker.counts['queue'].values()), 1)

    def test_streamed_put_readback_and_failed_verification(self):
        data = b'x' * (512 * 1024 + 17)
        local = self.file('downloads/test.bin', data)
        dav = s.DAV()
        samples = []
        requests = []

        class Device(s.BaseHTTPRequestHandler):
            def do_PUT(self):
                requests.append(self.command)
                self.server.data = self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(201)
                self.end_headers()

            def do_GET(self):
                requests.append(self.command)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.server.data + self.server.extra)

            def do_MOVE(self):
                requests.append(self.command)
                self.send_response(201)
                self.end_headers()

            server_version = 'RetroArch'

        with s.ThreadingHTTPServer(('127.0.0.1', 0), Device) as device:
            device.extra = b''
            threading.Thread(target=device.serve_forever, daemon=True).start()
            connection = http.client.HTTPConnection
            def connect(host, port, timeout):
                return connection('127.0.0.1', device.server_port, timeout=timeout)
            try:
                with patch.object(dav, 'mkdirs'), patch.object(http.client, 'HTTPConnection', connect):
                    dav.publish('downloads/test.bin', local, progress=lambda *part: samples.append(part))
                    self.assertEqual(device.data, data)
                    self.assertEqual(samples, [(stage, n) for stage in ('send', 'verify')
                                              for n in (0, 262144, 524288, len(data))])
                    device.extra = b'corrupt'
                    with self.assertRaises(RuntimeError):
                        dav.publish('downloads/test.bin', local)
                    self.assertEqual(requests, ['PUT', 'GET', 'MOVE', 'PUT', 'GET'])
            finally:
                device.shutdown()

    def test_progress_endpoint_works_during_upload_and_on_failure(self):
        self.file('downloads/test.nes')
        ready = threading.Event()
        release = threading.Event()

        class PausedDAV(FakeDAV):
            def publish(self, rel, local, overwrite=False, progress=None):
                progress('send', 0)
                progress('send', 2)
                ready.set()
                release.wait(5)
                raise ConnectionError('lost connection')

        with patch.object(s, 'DAV', PausedDAV), s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            worker = threading.Thread(target=s.scan_once)
            worker.start()
            try:
                self.assertTrue(ready.wait(3))
                conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=2)
                conn.request('GET', '/api/progress')
                snapshot = json.loads(conn.getresponse().read())
                conn.close()
                self.assertEqual(snapshot['progress']['current']['done'], 2)
                self.assertNotIn('games', snapshot)
            finally:
                release.set()
                worker.join()
                server.shutdown()
        failed = s.progress_snapshot()
        self.assertEqual(failed['phase'], 'error')
        self.assertIsNone(failed['progress']['current']['speed'])
        self.assertEqual(failed['progress']['queue']['downloads'], 1)
        self.assertEqual(failed['progress']['files'], 0)

    def test_only_acknowledged_playlist_can_update(self):
        self.file('downloads/Library/NES/first.nes')
        s.add_playlist_entry('NES', 'first.nes')
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
            self.file('downloads/Library/NES/second.nes')
            s.add_playlist_entry('NES', 'second.nes')
            s.scan_once()
        playlist = 'playlists/' + s.SYSTEMS['NES'][0] + '.lpl'
        self.assertEqual(len(json.loads(FakeDAV.data[playlist])['items']), 2)
        self.assertEqual(FakeDAV.publishes[-1], (playlist, True))
        FakeDAV.data[playlist] = b'user edited playlist'
        self.file('downloads/Library/NES/third.nes')
        s.add_playlist_entry('NES', 'third.nes')
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertEqual(FakeDAV.data[playlist], b'user edited playlist')

    def test_paths_and_symlinks(self):
        for rel in ('../escape', '/absolute', 'a/../../escape', 'a\\evil', '.hidden', 'a/.hidden'):
            with self.assertRaises(ValueError):
                s.safe_path(s.ROOT, rel)
        outside = self.root / 'outside'
        outside.mkdir()
        try:
            (s.ROOT / 'link').symlink_to(outside, target_is_directory=True)
        except OSError:
            return
        with self.assertRaises(ValueError):
            s.safe_path(s.ROOT, 'link/escape')

    def test_existing_directories_do_not_require_mkcol(self):
        dav = s.DAV()
        directories = {'': [{'name': 'downloads', 'path': '/downloads/'}], 'downloads': []}
        with patch.object(dav, 'listing', side_effect=lambda p: directories.get(p, [])), patch.object(dav, 'request', return_value=(201, b'')) as request:
            dav.mkdirs('downloads/new')
            request.assert_called_once_with('MKCOL', '/downloads/new', allow=(405, 500))
        dav = s.DAV()
        with patch.object(dav, 'listing', return_value=[]), patch.object(dav, 'request', return_value=(500, b'')):
            with self.assertRaises(RuntimeError):
                dav.mkdirs('new')

    def test_backup_is_complete_and_detects_corruption(self):
        self.file('downloads/Library/NES/one.nes', b'unique-rom-test-content')
        s.make_backup('download', capture=False)
        self.assertEqual(s.status['backup']['phase'], 'complete')
        p = s.STATE / 'backups' / s.status['backup']['name']
        manifest = s.verify_archive(p)
        self.assertIn('library/downloads/Library/NES/one.nes', manifest['files'])
        content = p.read_bytes().replace(b'unique-rom-test-content', b'broken-rom-test-content')
        p.write_bytes(content)
        with self.assertRaises(ValueError):
            s.verify_archive(p)

    def test_restore_missing_and_changed_with_rollback(self):
        first = self.file('downloads/Library/NES/one.nes', b'old content')
        second = self.file('system/custom.bin', b'original bios')
        s.make_backup('download', capture=False)
        name = s.status['backup']['name']
        first.unlink()
        second.write_bytes(b'changed bios')
        self.file('downloads/Library/NES/keep.nes', b'keep new game')
        s.prepare_restore(name)
        self.assertEqual(s.status['restore']['add'], 1)
        self.assertEqual(s.status['restore']['replace'], 1)
        s.restore_backup(name)
        self.assertEqual(s.status['restore']['phase'], 'complete')
        self.assertEqual(s.status['restore']['restored'], 2)
        self.assertEqual(first.read_bytes(), b'old content')
        self.assertEqual(second.read_bytes(), b'original bios')
        old = Path(s.status['restore']['rollback']) / 'library/system/custom.bin'
        self.assertEqual(old.read_bytes(), b'changed bios')
        self.assertTrue((s.ROOT / 'downloads/Library/NES/keep.nes').exists())
        for name in ('library/../outside', 'library/config/evil.cfg', 'apple-tv/../../outside', 'apple-tv/downloads/evil.nes'):
            with self.assertRaises(ValueError):
                s.restore_member(name)
        self.assertEqual(s.restore_member('service/service.py')[0], 'skip')

    def test_restore_saves_is_opt_in_and_preserves_current_version(self):
        save = s.STATE / 'captures/first/saves/game.srm'
        save.parent.mkdir(parents=True)
        save.write_bytes(b'old game progress')
        s.atomic_json(s.STATE / 'capture-latest.json', {'directory': 'first', 'captured': s.now(), 'files': 1})
        self.file('downloads/Library/NES/one.nes')
        s.make_backup('download', capture=False)
        name = s.status['backup']['name']
        FakeDAV.data['saves/game.srm'] = b'new game progress'
        (s.STATE / 'capture-latest.json').unlink()
        with patch.object(s, 'DAV', FakeDAV):
            s.restore_backup(name, restore_saves=False)
            self.assertEqual(FakeDAV.data['saves/game.srm'], b'new game progress')
            pointer = s.read_json(s.STATE / 'capture-latest.json', {})
            self.assertTrue((s.STATE / 'captures' / pointer['directory'] / 'saves/game.srm').is_file())
            s.restore_backup(name, restore_saves=True)
        self.assertEqual(s.status['restore']['phase'], 'complete')
        self.assertEqual(FakeDAV.data['saves/game.srm'], b'old game progress')
        old = Path(s.status['restore']['rollback']) / 'apple-tv/saves/game.srm'
        self.assertEqual(old.read_bytes(), b'new game progress')

    def test_http_upload_and_csrf_and_cue_order(self):
        server = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def upload(name, content, system='NES', token=s.csrf):
            conn = http.client.HTTPConnection('127.0.0.1', server.server_port)
            conn.request('POST', '/api/upload?' + urlencode({'name': name, 'kind': 'rom', 'system': system}), body=content, headers={'X-CSRF-Token': token})
            response = conn.getresponse()
            data = json.loads(response.read())
            conn.close()
            return response.status, data
        try:
            self.assertEqual(upload('a.nes', b'rom', token='bad')[0], 403)
            self.assertEqual(upload('../a.nes', b'rom')[0], 400)
            self.assertEqual(upload('a.nes', b'rom')[0], 200)
            self.assertTrue(upload('a.nes', b'rom')[1]['duplicate'])
            self.assertEqual(upload('a.nes', b'other')[0], 400)
            cue = b'FILE "disc.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n'
            self.assertEqual(upload('disc.cue', cue, 'PlayStation')[0], 400)
            self.assertEqual(upload('disc.bin', b'CD track', 'PlayStation')[0], 200)
            self.assertEqual(upload('disc.cue', cue, 'PlayStation')[0], 200)
            self.assertEqual(len(s.catalog()), 2)
            self.assertEqual((s.ROOT / 'downloads/Library/NES/a.nes').read_bytes(), b'rom')
        finally:
            server.shutdown()
            server.server_close()

    def test_archive_http_import_and_invalid_archive(self):
        self.file('downloads/Library/NES/one.nes')
        s.make_backup('download', capture=False)
        archive = (s.STATE / 'backups' / s.status['backup']['name']).read_bytes()
        server = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for content, expected in ((b'not an archive', 400), (archive, 200)):
                conn = http.client.HTTPConnection('127.0.0.1', server.server_port)
                conn.request('POST', '/api/backup/import', body=content, headers={'X-CSRF-Token': s.csrf})
                response = conn.getresponse()
                data = json.loads(response.read())
                self.assertEqual(response.status, expected, data)
                conn.close()
            self.assertEqual(s.status['restore']['phase'], 'ready')
            self.assertEqual(s.status['restore']['unchanged'], 1)
            self.assertEqual(len(s.read_json(s.STATE / 'backups.json', [])), 2)
        finally:
            server.shutdown()
            server.server_close()

    def test_selection_filters_device_playlist_and_preserves_nas(self):
        self.file('downloads/Library/NES/one.nes')
        self.file('downloads/Library/NES/two.nes')
        s.add_playlist_entry('NES', 'one.nes')
        s.add_playlist_entry('NES', 'two.nes')
        s.set_selection(['downloads/Library/NES/two.nes'], False)
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        playlist = 'playlists/' + s.SYSTEMS['NES'][0] + '.lpl'
        self.assertEqual(len(json.loads(FakeDAV.data[playlist])['items']), 1)
        self.assertEqual(len(s.read_json(s.ROOT / playlist, {})['items']), 2)
        self.assertNotIn('downloads/Library/NES/two.nes', FakeDAV.data)
        s.set_selection(['downloads/Library/NES/two.nes'], True)
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertIn('downloads/Library/NES/two.nes', FakeDAV.data)
        self.assertEqual(len(json.loads(FakeDAV.data[playlist])['items']), 2)
        s.set_selection(['downloads/Library/NES/two.nes'], False)
        with patch.object(s, 'DAV', FakeDAV):
            s.scan_once()
        self.assertIn('downloads/Library/NES/two.nes', FakeDAV.data)

    def test_selected_cue_keeps_shared_track(self):
        self.file('downloads/Library/PlayStation/track.bin')
        for name in ('one.cue', 'two.cue'):
            self.file('downloads/Library/PlayStation/' + name, b'FILE "track.bin" BINARY\n TRACK 01 MODE2/2352\n')
            s.add_playlist_entry('PlayStation', name)
        s.set_selection(['downloads/Library/PlayStation/one.cue'], False)
        s.atomic_json(s.STATE / 'selection.json', {'downloads/Library/PlayStation/one.cue': False, 'downloads/Library/PlayStation/track.bin': False})
        self.assertIn('downloads/Library/PlayStation/track.bin', s.sync_sources())
        s.set_selection(['downloads/Library/PlayStation/two.cue'], False)
        self.assertNotIn('downloads/Library/PlayStation/track.bin', s.sync_sources())

    def test_backup_delete_only_registered_archive_and_busy_guard(self):
        self.file('downloads/Library/NES/one.nes')
        s.make_backup('download', capture=False)
        name = s.status['backup']['name']
        archive = s.backup_path(name)
        with self.assertRaises(ValueError):
            s.delete_backup('../library/downloads/Library/NES/one.nes')
        s.backup_lock.acquire()
        try:
            with self.assertRaises(ValueError):
                s.delete_backup(name)
        finally:
            s.backup_lock.release()
        self.assertTrue(archive.exists())
        s.delete_backup(name)
        self.assertFalse(archive.exists())
        self.assertEqual(s.read_json(s.STATE / 'backups.json', []), [])
        self.assertTrue((s.ROOT / 'downloads/Library/NES/one.nes').exists())

    def test_canonical_name_and_artwork_are_applied_together(self):
        import metadata
        self.file('downloads/Library/NES/game-file.nes')
        s.add_playlist_entry('NES', 'game-file.nes')
        manager = metadata.MetadataManager(s)
        game = s.catalog()[0]
        manager.apply_canonical(game, {'title': 'Canonical Game (USA)', 'state': 'ready'}, {'Named_Boxarts': b'cover bytes'})
        updated = s.catalog()[0]
        self.assertEqual(updated['label'], 'Canonical Game (USA)')
        self.assertEqual(updated['path'], 'downloads/Library/NES/game-file.nes')
        self.assertTrue(updated['cover'].endswith('/Canonical Game (USA).png'))
        self.assertEqual((s.ROOT / updated['cover']).read_bytes(), b'cover bytes')
        self.assertTrue(updated['metadata']['canonical_applied'])

    def test_metadata_enrichment_and_retry_keep_existing_facts(self):
        import metadata
        self.file('downloads/Library/NES/game.nes')
        s.add_playlist_entry('NES', 'game.nes')
        manager = metadata.MetadataManager(s)
        path = s.catalog()[0]['path']
        index = {'records': [{'title': 'Game (USA)', 'crcs': [], 'genre': 'Action'}], 'sources': [], 'warnings': []}
        with patch.object(manager.provider, 'index', return_value=index), patch.object(manager.provider, 'artwork', return_value=(None, None)), patch.object(manager.provider, 'description', return_value={'wikidata_id': 'Q1'}), patch.object(manager.provider, 'identify', return_value='Q1'), patch.object(manager.provider, 'facts', return_value=({'year': '2000', 'genre': 'Racing', 'developer': 'Studio'}, 'https://www.wikidata.org/wiki/Q1')):
            manager.process(path)
        record = s.catalog()[0]['metadata']
        self.assertEqual((record['year'], record['genre'], record['developer']), ('2000', 'Action', 'Studio'))
        self.assertEqual(record['metadata_version'], metadata.METADATA_VERSION)
        with patch.object(manager.provider, 'index', return_value=index), patch.object(manager.provider, 'artwork', return_value=(None, None)), patch.object(manager.provider, 'description', side_effect=OSError('offline')), patch.object(manager.provider, 'identify', side_effect=OSError('offline')), patch.object(manager.provider, 'facts', side_effect=OSError('offline')):
            manager.process(path)
        record = s.catalog()[0]['metadata']
        self.assertEqual((record['year'], record['developer']), ('2000', 'Studio'))
        self.assertIn('https://www.wikidata.org/wiki/Q1', record['sources'])

    def test_metadata_without_article_and_due_retry_are_automatic(self):
        import metadata
        self.file('downloads/Library/NES/game.nes')
        s.add_playlist_entry('NES', 'game.nes')
        manager = metadata.MetadataManager(s)
        path = s.catalog()[0]['path']
        index = {'records': [{'title': 'Game (USA)', 'crcs': []}], 'sources': [], 'warnings': []}
        facts = dict(year='1990', genre='Platform', developer='Studio', publisher='Publisher')
        with patch.object(manager.provider, 'index', return_value=index), patch.object(manager.provider, 'artwork', return_value=(None, None)), patch.object(manager.provider, 'description', return_value=None), patch.object(manager.provider, 'identify', return_value='Q1'), patch.object(manager.provider, 'entity_description', return_value=None), patch.object(manager.provider, 'facts', return_value=(facts, 'https://www.wikidata.org/wiki/Q1')):
            manager.process(path)
        record = s.catalog()[0]['metadata']
        self.assertEqual(record['state'], 'ready')
        self.assertEqual(record['missing_fields'], [])
        self.assertIsNone(record['next_retry'])
        manager.enqueue_due()
        self.assertTrue(manager.queue.empty())
        record.update(state='partial', publisher=None, next_retry=1)
        manager.save(path, record)
        manager.enqueue_due()
        manager.enqueue_due()
        self.assertEqual(manager.queue.qsize(), 1)

    def test_reviewed_mission_pack_can_be_filled_without_art_catalog_match(self):
        import metadata
        name = 'Spear of Destiny - Ultimate Challenge.dosz'
        self.file('downloads/Library/DOS/' + name)
        s.add_playlist_entry('DOS', name)
        manager = metadata.MetadataManager(s)
        path = s.catalog()[0]['path']
        index = {'records': [{'title': 'Spear of Destiny', 'crcs': []}], 'sources': [], 'warnings': []}
        with patch.object(manager.provider, 'index', return_value=index), patch.object(manager.provider, 'artwork', return_value=(None, None)), patch.object(manager.provider, 'description', return_value=None), patch.object(manager.provider, 'identify') as identify:
            manager.process(path)
            identify.assert_not_called()
        record = s.catalog()[0]['metadata']
        self.assertEqual((record['state'], record['year'], record['developer']), ('ready', '1994', 'FormGen'))
        self.assertEqual(record['match'], 'verified')


if __name__ == '__main__':
    unittest.main()
