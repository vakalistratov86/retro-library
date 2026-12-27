"""Isolated playlist conflict checks. The device is an in-memory FakeDAV."""
import json
import threading
import unittest
from unittest.mock import patch

import playlist_conflicts as conflicts
import service as s
import test_service


class PlaylistConflictsTest(unittest.TestCase):
    def setUp(self):
        fixture = test_service.ServiceTest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.file = fixture.file
        self.dav = test_service.FakeDAV
        self.enterContext(patch.object(s, 'DAV', self.dav))
        self.enterContext(patch.object(s, 'wake', threading.Event()))
        self.enterContext(patch.dict(s.status, online=None, last_success=None, files={}))
        self.path = 'playlists/DOS.lpl'
        self.rom = 'downloads/Library/DOS/local.dosz'
        self.dav.data[self.rom] = self.file(self.rom).read_bytes()
        s.add_playlist_entry('DOS', 'local.dosz')
        self.device = s.read_json(s.ROOT / self.path, {})
        self.device['items'][0]['core_name'] = 'Other core'
        self.device['items'][0]['core_path'] = 'DETECT'
        self.device['items'].append({'path': 'downloads/other.dosz', 'label': 'Other'})
        self.device['right_thumbnail_mode'] = 1
        self.dav.data[self.path] = json.dumps(self.device).encode()

    def test_compare_selection_add_remove_core_and_settings_without_writes(self):
        for name in ('second.dosz', 'skipped.dosz'):
            path = 'downloads/Library/DOS/' + name
            self.file(path)
            s.add_playlist_entry('DOS', name)
        s.set_selection([path], False)
        self.dav.data['downloads/Library/DOS/second.dosz'] = b'ROM content'
        before = self.dav.data.copy()
        report = conflicts.preview(s, self.path)
        self.assertEqual((report['device_count'], report['nas_count']), (2, 2))
        self.assertEqual(report['added'], ['second'])
        self.assertEqual(report['removed'], ['Other'])
        self.assertEqual(report['changed_count'], 1)
        self.assertIn('Other core', report['changed'][0])
        self.assertIn('core_path', report['changed'][0])
        self.assertIn('right_thumbnail_mode', report['settings'][0])
        self.assertTrue(report['can_apply'])
        self.assertEqual(self.dav.data, before)
        self.assertFalse((s.STATE / 'acknowledged.json').exists())
        self.assertFalse((s.STATE / 'playlist-history').exists())
        self.assertFalse(self.dav.publishes)

    def test_acknowledge_only_verified_replacement_with_byte_exact_rollback(self):
        old = self.dav.data[self.path]
        self.file('downloads/Library/DOS/unused.dosz')
        s.add_playlist_entry('DOS', 'unused.dosz')
        s.set_selection(['downloads/Library/DOS/unused.dosz'], False)
        s.scan_once()
        self.assertEqual(s.progress_snapshot()['progress']['conflicts'], 1)
        token = conflicts.preview(s, self.path)['token']
        s.wake.clear()
        reply = conflicts.resolve(s, self.path, token)
        self.assertTrue(reply['applied'])
        self.assertEqual((s.STATE / 'playlist-history' / reply['backup']).read_bytes(), old)
        self.assertEqual(self.dav.publishes, [(self.path, True)])
        self.assertEqual(self.dav.data[self.path], s.sync_sources()[self.path].read_bytes())
        self.assertEqual(len(json.loads(self.dav.data[self.path])['items']), 1)
        self.assertEqual(len(s.catalog()), 2)
        self.assertEqual(s.read_json(s.STATE / 'acknowledged.json', {})[self.path],
                         self.dav().remote_hash(self.path)[0])
        self.assertTrue(s.wake.is_set())
        self.assertEqual(s.progress_snapshot()['progress']['conflicts'], 0)
        with self.assertRaises(ValueError):
            conflicts.resolve(s, self.path, token)
        self.assertEqual(len(self.dav.publishes), 1)

    def test_reject_stale_device_and_nas_revisions_even_if_size_matches(self):
        token = conflicts.preview(s, self.path)['token']
        original = self.dav.data[self.path]
        self.dav.data[self.path] = original.replace(b'Other', b'Delta')
        with self.assertRaises(ValueError):
            conflicts.resolve(s, self.path, token)
        self.dav.data[self.path] = original
        s.set_selection([self.rom], False)
        with self.assertRaises(ValueError):
            conflicts.resolve(s, self.path, token)
        self.assertFalse(self.dav.publishes)
        self.assertFalse((s.STATE / 'playlist-history').exists())

    def test_missing_or_changed_dependency_invalidates_confirmation(self):
        key = 'playlists/' + s.SYSTEMS['PlayStation'][0] + '.lpl'
        root = 'downloads/Library/PlayStation/'
        for name, data in [('game.m3u', b'game.cue'), ('game.cue', b'FILE "game.bin" BINARY'),
                           ('game.bin', b'ABCD')]:
            self.dav.data[root + name] = self.file(root + name, data).read_bytes()
        s.add_playlist_entry('PlayStation', 'game.m3u')
        self.dav.data[key] = b'{"items":[]}'
        token = conflicts.preview(s, key)['token']
        track = root + 'game.bin'
        for invalid in [None, b'AB', b'ABCE']:
            with self.subTest(data=invalid):
                if invalid is None:
                    self.dav.data.pop(track)
                else:
                    self.dav.data[track] = invalid
                report = conflicts.preview(s, key)
                self.assertFalse(report['can_apply'])
                self.assertIn(track, report['blocked'][0])
                with self.assertRaises(ValueError):
                    conflicts.resolve(s, key, token)
        self.dav.data[track] = b'ABCD'
        s.status['files'][track] = {'state': 'conflict'}
        self.assertFalse(conflicts.preview(s, key)['can_apply'])
        s.status['files'].clear()
        (s.ROOT / track).unlink()
        report = conflicts.preview(s, key)
        self.assertFalse(report['can_apply'])
        self.assertEqual(report['blocked_count'], 1)
        self.assertIn(track, report['blocked'][0])
        self.assertFalse(self.dav.publishes)

    def test_selected_ecwolf_mission_requires_the_full_package(self):
        prefix = 'downloads/Library/DOS/Mission/'
        for suffix, stems in [('sod', 'audiohed audiot gamemaps maphead vgadict vgagraph vgahead vswap'),
                              ('sd3', 'gamemaps maphead vswap')]:
            for name in stems.split():
                rel = prefix + name + '.' + suffix
                self.dav.data[rel] = self.file(rel).read_bytes()
        s.add_playlist_entry('DOS', 'Mission/vswap.sd3')
        report = conflicts.preview(s, self.path)
        self.assertEqual(report['blocked_count'], 1)
        self.assertIn('system/ecwolf.pk3', report['blocked'][0])
        self.assertFalse(report['can_apply'])
        self.dav.data['system/ecwolf.pk3'] = self.file('system/ecwolf.pk3').read_bytes()
        token = conflicts.preview(s, self.path)['token']
        self.dav.data.pop(prefix + 'maphead.sod')
        with self.assertRaisesRegex(ValueError, 'maphead.sod'):
            conflicts.resolve(s, self.path, token)
        self.assertFalse(self.dav.publishes)

    def test_invalid_inputs_busy_and_offline_cannot_publish(self):
        for path in ('playlists/../../system/test', 'playlists/Unknown.lpl', 'system/test.bin', [], None):
            with self.assertRaises(ValueError):
                conflicts.preview(s, path)
        for value in (None, '', {}, 'ü' * 64, '0' * 64):
            with self.assertRaises(ValueError):
                conflicts.resolve(s, self.path, value)
        with s.sync_lock:
            with self.assertRaises(ValueError):
                conflicts.preview(s, self.path)
        self.dav.fail = True
        with self.assertRaises(ConnectionError):
            conflicts.preview(s, self.path)
        self.dav.fail = False
        for raw in (b'{', b'{}', b'{"items":[{}]}'):
            self.dav.data[self.path] = raw
            with self.assertRaises(ValueError):
                conflicts.preview(s, self.path)
        self.assertFalse(s.sync_lock.locked())
        self.assertFalse(self.dav.publishes)

    def test_last_moment_device_edit_is_not_overwritten(self):
        class ConcurrentEdit(self.dav):
            def publish(self, rel, local, **kwargs):
                self.data[rel] = b'{"items":[]}'
                super().publish(rel, local, **kwargs)

        token = conflicts.preview(s, self.path)['token']
        with patch.object(s, 'DAV', ConcurrentEdit):
            with self.assertRaises(RuntimeError):
                conflicts.resolve(s, self.path, token)
        self.assertEqual(self.dav.data[self.path], b'{"items":[]}')
        self.assertFalse(self.dav.publishes)
        self.assertFalse((s.STATE / 'acknowledged.json').exists())

    def test_selection_change_while_reading_remote_aborts_the_apply(self):
        test = self

        class ConcurrentSelection(self.dav):
            def remote_hash(self, rel, destination=None):
                if rel == test.path:
                    s.set_selection([test.rom], False)
                return super().remote_hash(rel, destination)

        token = conflicts.preview(s, self.path)['token']
        with patch.object(s, 'DAV', ConcurrentSelection):
            with self.assertRaises(ValueError):
                conflicts.resolve(s, self.path, token)
        self.assertFalse(self.dav.publishes)
        self.assertFalse((s.STATE / 'playlist-history').exists())

    def test_stale_success_does_not_hide_equal_size_patch(self):
        s.scan_once()
        token = conflicts.preview(s, self.path)['token']
        self.dav.data[self.rom] = b'X' * len(self.dav.data[self.rom])
        record = s.STATE / 'integrity.json'
        checks = s.read_json(record, {})
        checks['files'][self.rom]['time'] = 0
        s.atomic_json(record, checks)
        with self.assertRaisesRegex(ValueError, 'контрольная сумма'):
            conflicts.resolve(s, self.path, token)
        self.assertFalse(self.dav.publishes)

    def test_failed_post_write_check_keeps_backup_and_never_acknowledges(self):
        class ChangedAfterPublish(self.dav):
            def publish(self, rel, local, **kwargs):
                super().publish(rel, local, **kwargs)
                self.data[rel] = b'{"items":[]}'

        old = self.dav.data[self.path]
        token = conflicts.preview(s, self.path)['token']
        with patch.object(s, 'DAV', ChangedAfterPublish):
            with self.assertRaises(RuntimeError):
                conflicts.resolve(s, self.path, token)
        self.assertFalse((s.STATE / 'acknowledged.json').exists())
        backups = list((s.STATE / 'playlist-history').glob('*.lpl'))
        self.assertEqual([p.read_bytes() for p in backups], [old])
