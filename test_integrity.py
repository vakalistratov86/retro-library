"""No external devices: real service and fake WebDAV on a temporary filesystem."""
import http.client
import json
import os
import threading
import unittest
from unittest.mock import patch

import integrity
import service as s
import test_service


class IntegrityTests(unittest.TestCase):
    game = 'downloads/Library/NES/test.nes'
    second = 'downloads/Library/NES/next.nes'
    playlist = 'playlists/Nintendo - Nintendo Entertainment System.lpl'

    def setUp(self):
        fixture = test_service.ServiceTest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.file = fixture.file
        self.enterContext(patch.object(s, 'DAV', test_service.FakeDAV))
        self.enterContext(patch.dict(s.status, verification=None))
        self.remote = test_service.FakeDAV.data
        self.writes = test_service.FakeDAV.publishes
        self.rom = self.file(self.game, b'ABCD')
        s.add_playlist_entry('NES', 'test.nes')

    def test_patch_of_equal_length_blocks_game_and_playlist(self):
        self.remote[self.game] = b'DCBA'
        s.scan_once()
        self.assertEqual(self.writes, [])
        self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
        self.assertEqual(s.status['files'][self.game]['verification'], 'sha256')
        self.assertEqual(s.progress_snapshot()['progress']['games'], 0)
        self.assertEqual(self.remote[self.game], b'DCBA')

    def test_deep_reads_only_does_not_run_pending_themes_or_publish(self):
        self.file('system/test.bin', b'data')
        self.remote['system/test.bin'] = b'aaaa'
        with patch.object(s.themes, 'run_pending') as themes, patch.object(s.themes, 'sync_art') as art:
            s.scan_once(verify_path='')
        themes.assert_not_called()
        art.assert_not_called()
        self.assertEqual(self.writes, [])
        self.assertEqual(set(s.status['verification']['problems']), {self.game, self.playlist, 'system/test.bin'})
        self.assertEqual(s.status['verification']['done'], 0)

    def test_one_game_detects_silent_same_size_replacement_and_preserves_others(self):
        self.file(self.second, b'1234')
        s.add_playlist_entry('NES', 'next.nes')
        s.scan_once()
        self.writes.clear()
        self.remote[self.game] = b'ABCE'
        prior = s.status['files'][self.second].copy()
        with patch.object(test_service.FakeDAV, 'remote_hash', wraps=test_service.FakeDAV().remote_hash) as read:
            s.scan_once(verify_path=self.game)
        self.assertEqual({call.args[0] for call in read.call_args_list}, {self.playlist, self.game})
        self.assertEqual(self.writes, [])
        self.assertEqual(s.status['verification']['problems'], [self.game])
        self.assertEqual(s.status['files'][self.second], prior)
        self.assertEqual(s.progress_snapshot()['progress']['games'], 1)
        s.scan_once()
        self.assertEqual(s.status['files'][self.game]['state'], 'conflict')

    def test_large_files_quick_check_is_explicit_and_never_clears_confirmed_mismatch(self):
        with patch.object(integrity, 'AUTO_LIMIT', 2):
            self.remote[self.game] = b'ABCE'
            s.scan_once(verify_path='')
            self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
            self.assertNotIn(self.playlist, self.remote)
            self.remote[self.game] = b'ABCD'
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['state'], 'present')
            self.assertIn(self.playlist, self.remote)

    def test_large_same_size_changed_source_requires_hash(self):
        with patch.object(integrity, 'AUTO_LIMIT', 2):
            self.remote[self.game] = b'ABCD'
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['verification'], 'size')
            self.rom.write_bytes(b'ABCF')
            os.utime(self.rom, (1234567000, 1234567000))
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
            self.assertEqual(self.remote[self.game], b'ABCD')

    def test_large_conflict_survives_deselection_and_size_changes(self):
        self.remote[self.game] = b'WXYZ'
        with patch.object(integrity, 'AUTO_LIMIT', 2):
            s.scan_once(verify_path='')
            s.set_selection([self.game], False)
            s.scan_once()
            s.set_selection([self.game], True)
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
            self.remote[self.game] = b'12345'
            s.scan_once()
            self.remote[self.game] = b'WXYZ'
            s.scan_once()
            self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
            self.assertEqual(json.loads(self.remote[self.playlist])['items'], [])

    def test_conflicting_track_holds_only_exclusive_files(self):
        base = 'downloads/Library/PlayStation/'
        for track in ('shared.bin','other.bin','problem.bin'):
            self.file(base + track, b'TEST')
        self.file(base + 'a.cue', b'FILE "shared.bin" BINARY\nFILE "other.bin" BINARY\nFILE "problem.bin" BINARY')
        self.file(base + 'b.cue', b'FILE "shared.bin" BINARY')
        for cue in ('a.cue', 'b.cue'):
            s.add_playlist_entry('PlayStation', cue)
        self.remote[base + 'problem.bin'] = b'XXXX'
        s.scan_once()
        self.assertIn(base + 'shared.bin', self.remote)
        self.assertIn(base + 'b.cue', self.remote)
        self.assertNotIn(base + 'a.cue', self.remote)
        self.assertNotIn(base + 'other.bin', self.remote)
        self.assertEqual(s.status['files'][base + 'other.bin']['state'], 'held')
        self.assertNotIn('playlists/Sony - PlayStation.lpl', self.remote)

    def test_same_size_change_before_playlist_publish_defers_update(self):
        self.file('system/test.bin')
        mock = self

        class ChangingDevice(test_service.FakeDAV):
            def publish(self, rel, local, **kwargs):
                super().publish(rel, local, **kwargs)
                if rel == 'system/test.bin':
                    mock.rom.write_bytes(b'ABCE')
                    os.utime(mock.rom, (1234567000, 1234567000))

        with patch.object(s, 'DAV', ChangingDevice):
            s.scan_once()
        self.assertNotIn(self.playlist, self.remote)
        self.assertTrue(s.wake.is_set())
        s.scan_once()
        self.assertEqual(s.status['files'][self.game]['state'], 'conflict')
        self.assertNotIn(self.playlist, self.remote)

    def test_offline_deep_is_error_not_success_and_lock_released(self):
        test_service.FakeDAV.fail = True
        s.scan_once(verify_path='')
        self.assertEqual(s.status['verification']['phase'], 'error')
        self.assertFalse(s.sync_lock.locked())
        self.assertFalse(self.writes)
        with s.sync_lock, self.assertRaises(ValueError):
            s.start_verification('')
        with self.assertRaises(ValueError):
            s.start_verification('not-selected')
        self.assertFalse(s.sync_lock.locked())

    def test_multipart_missing_file_is_explicit_and_not_in_game_count(self):
        cue = 'downloads/Library/PlayStation/disc.cue'
        self.file(cue, b'FILE "absent.bin" BINARY')
        s.add_playlist_entry('PlayStation', 'disc.cue')
        s.scan_once()
        self.assertNotIn(cue, self.remote)
        self.assertEqual(s.status['files'][cue.replace('disc.cue', 'absent.bin')]['state'], 'blocked')
        self.assertEqual(s.progress_snapshot()['progress']['games'], 1)
        self.assertEqual(s.progress_snapshot()['progress']['games_total'], 2)
        snap = s.state_snapshot()
        self.assertIn(cue.replace('disc.cue','absent.bin'), [f['path'] for f in snap['inventory'] if f['state']=='blocked'])
        self.assertEqual(len(snap['inventory']), snap['total_files'] + 1)

    def test_http_verify_and_playlist_preview_confirm(self):
        self.remote[self.game] = b'ABCD'
        self.remote[self.playlist] = b'{"items":[]}'
        httpd = s.ThreadingHTTPServer(('127.0.0.1', 0), s.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        conn = http.client.HTTPConnection(*httpd.server_address, timeout=5)
        self.addCleanup(conn.close)

        def post(path, body, code=200):
            conn.request('POST', '/api/' + path, json.dumps(body), {'X-CSRF-Token': s.csrf})
            res = conn.getresponse()
            data = json.loads(res.read())
            self.assertEqual(res.status, code, data)
            return data

        post('verify', {'path': self.game}, 202)
        self.assertTrue(s.sync_lock.acquire(timeout=4))
        s.sync_lock.release()
        self.assertEqual(s.status['verification']['problems'], [self.playlist])
        changes = post('playlists/preview', {'path': self.playlist})
        self.assertEqual(changes['added_count'], 1)
        self.assertFalse(self.writes)
        post('playlists/resolve', {'path': self.playlist}, 400)
        self.assertFalse(self.writes)
        post('playlists/resolve', {'path': self.playlist, 'token': changes['token']})
        self.assertEqual(self.writes, [(self.playlist, True)])
        self.assertEqual(s.status['files'][self.playlist]['state'], 'present')
