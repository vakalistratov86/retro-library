"""Offline integration tests. No real device, no game data."""
import json
from pathlib import PurePosixPath
import tempfile
import unittest
from unittest.mock import patch

import library_v2
import save_sync
import service as s
import test_service


class Device(test_service.FakeDAV):
    def listing(self, rel):
        rows = super().listing(rel)
        prefix = rel.strip('/') + '/' if rel else ''
        dirs = {p[len(prefix):].split('/')[0] for p in self.data
                if p.startswith(prefix) and '/' in p[len(prefix):]}
        return rows + [dict(name=name, path='/' + prefix + name + '/') for name in sorted(dirs)]


class ProgressTests(unittest.TestCase):
    file = test_service.ServiceTest.file
    path = 'downloads/Library/NES/Foo (RU).nes'
    state = 'states/Nestopia/Foo (RU).state1'
    ram = 'saves/Foo (RU).srm'

    def setUp(self):
        test_service.ServiceTest.setUp(self)
        self.enterContext(patch.object(s, 'DAV', Device))
        self.enterContext(patch.object(s, 'status', {**s.status, 'save_sync': {}}))
        self.file(self.path)
        s.add_playlist_entry('NES', PurePosixPath(self.path).name)
        self.tv = Device.data

    def tearDown(self):
        test_service.ServiceTest.tearDown(self)

    def sync(self):
        s.scan_once()
        self.assertEqual(s.status['phase'], 'idle', s.status['error'])
        self.assertFalse(s.status['save_sync'].get('errors'), s.status['save_sync'])

    def slots(self):
        return {x['path']: x for x in save_sync.describe(s, self.path)['slots']}

    def value(self, path, key='local'):
        return save_sync.checked(s, self.slots()[path][key]).read_bytes()

    def legacy(self, slot, content):
        p = s.STATE / 'captures' / 'old' / slot
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        s.atomic_json(s.STATE / 'capture-latest.json', dict(directory='old', captured=s.now(), files=1))

    def test_auto_pull_slot_history_select_and_queue_order(self):
        self.tv.update({self.ram:b'RAM1', self.state:b'LEVEL 1', self.state+'.png': b'ignore',
                        'states/Foo (RU).state.auto':b'auto', 'saves/Unknown.sav':b'ignore'})
        self.sync()
        self.assertEqual(len(self.slots()), 3)
        self.assertEqual(s.state_snapshot()['games'][0]['save_count'], 3)
        self.tv[self.ram] = b'RAM2'
        self.sync()
        self.assertEqual(self.value(self.ram), b'RAM2')
        self.assertEqual(len(self.slots()[self.ram]['history']), 1)
        self.sync()
        self.assertEqual(s.status['save_sync']['pulled'], 0)
        s.set_selection([self.path], False)
        self.sync()
        self.assertIn(self.state, self.tv)
        self.tv.clear()
        self.sync()
        self.assertNotIn(self.state, self.tv)
        Device.publishes.clear()
        s.set_selection([self.path], True)
        self.sync()
        self.assertEqual(self.tv[self.state], b'LEVEL 1')
        self.assertEqual(self.tv[self.ram], b'RAM2')
        self.assertEqual(Device.publishes[0][0], self.path)
        self.assertTrue(Device.publishes[-1][0].startswith('playlists/'))
        self.assertEqual(s.status['save_sync']['sent'], 3)

    def test_legacy_migration_and_manual_overwrite_has_backup(self):
        self.legacy(self.state, b'previous')
        self.tv[self.state] = b'new data'
        self.tv[self.ram] = b'fresh'
        self.sync()
        self.assertEqual(self.slots()[self.state]['status'], 'conflict')
        self.assertEqual(self.value(self.ram), b'fresh')
        slot = self.slots()[self.state]
        body = dict(path=self.path, slot=self.state, local=slot['local']['sha256'],
                    remote=slot['remote']['sha256'], choice='nas')
        self.tv[self.state] = b'different'
        with self.assertRaises(ValueError):
            save_sync.resolve(s, body)
        self.assertEqual(self.tv[self.state], b'different')
        self.tv[self.state] = b'new data'
        save_sync.resolve(s, body)
        self.assertEqual(self.tv[self.state], b'previous')
        self.assertEqual(self.slots()[self.state]['history'][0]['sha256'], body['remote'])
        with self.assertRaises(ValueError):
            save_sync.resolve(s, body)
        body.update(selected=True, version=body['remote'], remote=body['local'])
        save_sync.resolve(s, body, restore=True)
        self.assertEqual(self.tv[self.state], b'new data')
        self.assertEqual(self.value(self.state), b'new data')

    def test_tv_choice_and_unrelated_remote_path_rejected(self):
        self.legacy(self.ram, b'one')
        self.tv[self.ram] = b'two'
        self.sync()
        slot = self.slots()[self.ram]
        body = dict(path=self.path, slot=self.ram, local=slot['local']['sha256'],
                    remote=slot['remote']['sha256'], choice='tv')
        with self.assertRaises(ValueError):
            save_sync.resolve(s, dict(body, slot='saves/../config/Foo (RU).srm'))
        save_sync.resolve(s, body)
        self.assertEqual(self.value(self.ram), b'two')
        self.assertEqual(self.slots()[self.ram]['history'][0]['sha256'], body['local'])

    def test_changed_game_or_core_does_not_receive_a_state(self):
        self.tv[self.state] = b'level'
        self.sync()
        self.tv.clear()
        self.file(self.path, b'another game')
        self.sync()
        self.assertNotIn(self.state, self.tv)
        self.assertEqual(self.slots()[self.state]['status'], 'blocked')
        p = next((s.ROOT / 'playlists').glob('*.lpl'))
        pl = s.read_json(p, {})
        pl['items'][0]['core_path'] = 'DETECT'
        s.atomic_json(p, pl)
        self.sync()
        self.assertNotIn(self.state, self.tv)

    def test_ambiguous_stems_never_copy(self):
        self.file('downloads/Library/NES/Foo (RU).zip')
        s.add_playlist_entry('NES','Foo (RU).zip')
        self.tv[self.ram] = b'which one?'
        self.sync()
        self.assertEqual(self.slots(), {})
        self.assertTrue(all(g['save_warning'] for g in s.state_snapshot()['games']))

    def test_read_only_deep_does_not_repair_or_capture(self):
        self.tv[self.state] = b'first'
        self.sync()
        self.tv.pop(self.state)
        self.tv[self.ram] = b'second'
        before = Device.publishes.copy()
        s.scan_once(verify_path=self.path)
        self.assertEqual(Device.publishes, before)
        self.assertNotIn(self.ram, self.slots())
        self.assertIn(self.state, s.status['verification']['problems'])

    def test_damaged_and_interrupted_remote_read_does_not_replace_good(self):
        self.tv[self.state] = b'good'
        self.sync()
        self.tv[self.state] = b''
        s.scan_once()
        self.assertEqual(self.value(self.state), b'good')
        self.assertEqual(self.slots()[self.state]['status'], 'error')
        self.tv[self.state] = b'next'
        class Interrupted(Device):
            def remote_hash(self, path, destination=None):
                if path == ProgressTests.state:
                    raise ConnectionError('interrupted')
                return super().remote_hash(path, destination)
        with patch.object(s, 'DAV', Interrupted):
            s.scan_once()
        self.assertEqual(self.value(self.state), b'good')
        self.sync()
        self.assertEqual(self.value(self.state), b'next')

    def test_conflict_after_import_keeps_both_and_favorites(self):
        self.tv[self.state] = b'original'
        self.sync()
        self.tv[self.state] = b'latest'
        self.sync()
        library_v2.favorite(s, dict(path=self.path, favorite=True))
        s.make_backup('download', False)
        name = s.status['backup']['name']
        src = s.backup_path(name)
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'STATE', s.STATE / 'other'), patch.object(s, 'ROOT', s.ROOT / 'other'):
            import shutil
            s.ROOT.mkdir()
            (s.STATE / 'backups').mkdir(parents=True)
            shutil.copyfile(src, s.STATE / 'backups' / name)
            s.atomic_json(s.STATE / 'backups.json', [dict(name=name, destination='download')])
            self.tv.clear()
            s.restore_backup(name, False)
            self.assertEqual(s.status['restore']['phase'], 'complete', s.status['restore'])
            self.assertEqual(self.value(self.state), b'latest')
            self.assertEqual(len(self.slots()[self.state]['history']), 1)
            self.assertIn(self.path, s.state_snapshot()['favorites'])
            self.sync()
            self.assertNotIn(self.state, self.tv)
            s.set_selection([self.path], True)
            self.sync()
            self.assertEqual(self.tv[self.state], b'latest')

    def test_preferences_disabled_and_favorites_persist(self):
        library_v2.configure(s, {'pull_saves':False, 'push_saves':False, 'interval':80})
        self.tv[self.state] = b'new'
        self.sync()
        self.assertFalse(self.slots())
        self.assertEqual(s.state_snapshot()['interval'], 80)
        with self.assertRaises(ValueError):
            library_v2.configure(s, dict(interval=True))
        with self.assertRaises(ValueError):
            library_v2.favorite(s, dict(path='unlisted', favorite=True))
        library_v2.configure(s, {'pull_saves':True})
        self.sync()
        self.assertEqual(self.value(self.state), b'new')
        del self.tv[self.state]
        self.sync()
        self.assertNotIn(self.state, self.tv)

    def test_metadata_languages_stay_out_of_playlists_and_preserve_manual_edits(self):
        record = {'title': 'Foo', 'genre': 'Экшен', 'description': {'text': 'Описание'},
                  'translations': {'en': {'description': {'language': 'en', 'text': 'Details'}}}}
        path = s.STATE / 'metadata.json'
        s.atomic_json(path, {self.path: record})
        before = {p: p.read_bytes() for p in (s.ROOT / 'playlists').glob('*.lpl')}
        item = s.state_snapshot()['games'][0]
        self.assertEqual(item['metadata']['translations']['en']['genre'], 'Action')
        self.assertEqual(s.read_json(path, {})[self.path], record)
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        library_v2.edit(s, {'path': self.path, 'label': item['label'], 'year': 1991})
        en = s.state_snapshot()['games'][0]['metadata']['translations']['en']
        self.assertEqual(en['description']['text'], 'Details')
        library_v2.edit(s, {'path': self.path, 'label': item['label'], 'description': 'Custom'})
        edited = s.state_snapshot()['games'][0]['metadata']
        self.assertEqual(edited['description']['text'], 'Custom')
        self.assertNotIn('description', edited['translations']['en'])

    def test_manual_card_edit_keeps_save_binding_and_renames_art(self):
        self.tv[self.state] = b'level'
        art = library_v2.art_paths(s, s.catalog()[0])[0]
        self.file(art, b'old cover')
        banner = art.replace('Named_Boxarts', 'Named_Banners')
        self.file(banner, b'landscape')
        self.sync()
        library_v2.edit(s, dict(path=self.path, label='Новая игра', year=1993, genre='Аркада',
                                language='RU', description='Пример.'))
        game = s.state_snapshot()['games'][0]
        self.assertEqual(game['metadata']['description']['text'],'Пример.')
        self.assertEqual(game['label'],'Новая игра')
        self.assertEqual((s.ROOT / game['cover']).read_bytes(), b'old cover')
        self.assertNotIn('banner', game)
        self.assertEqual((s.ROOT / banner).read_bytes(), b'landscape')
        self.assertFalse((s.ROOT / game['cover'].replace('Named_Boxarts', 'Named_Banners')).exists())
        self.assertFalse(any('Named_Banners' in file for file in s.sync_sources()))
        self.assertIn('library/' + banner, dict((key, path) for path, key in s.backup_files()))
        del self.tv[self.state]
        self.sync()
        self.assertEqual(self.tv[self.state], b'level')

    def test_pull_disabled_does_not_store_remote_or_republish_stale_progress(self):
        self.tv[self.ram] = b'first'
        self.sync()
        library_v2.configure(s, {'pull_saves': False})
        self.tv[self.ram] = b'other'
        self.sync()
        self.assertEqual(self.value(self.ram), b'first')
        self.assertEqual(self.slots()[self.ram]['status'], 'remote')
        objects = s.STATE / 'save-v2/objects'
        self.assertEqual([p.read_bytes() for p in objects.iterdir()], [b'first'])
        del self.tv[self.ram]
        self.sync()
        self.assertNotIn(self.ram, self.tv)
        self.assertTrue(self.slots()[self.ram]['missing_after_conflict'])

    def test_unknown_core_folder_is_not_an_automatic_match(self):
        wrong = self.state.replace('Nestopia', 'FCEUmm')
        self.tv[wrong] = b'wrong core'
        self.sync()
        self.assertFalse(self.slots())
        self.assertTrue(s.state_snapshot()['games'][0]['save_warning'])

    def test_slot_moved_to_other_directory_is_not_duplicated(self):
        self.tv[self.ram] = b'a'
        self.sync()
        other = self.ram.replace('saves/', 'saves/Nestopia/')
        self.tv[other] = self.tv.pop(self.ram)
        self.sync()
        self.assertNotIn(self.ram, self.tv)
        self.assertEqual(self.slots()[self.ram]['status'], 'blocked')

    def test_device_reset_after_directory_move_requires_explicit_slot_choice(self):
        other = self.ram.replace('saves/', 'saves/Nestopia/')
        self.tv[self.ram] = b'first'
        self.sync()
        self.tv[self.ram] = b'second'
        self.sync()
        del self.tv[self.ram]
        self.tv[other] = b'third'
        self.sync()
        self.tv.clear()
        self.sync()
        self.sync()
        self.assertNotIn(self.ram, self.tv)
        self.assertNotIn(other, self.tv)
        rows = self.slots()
        for path in (self.ram, other):
            self.assertTrue(rows[path]['missing_after_conflict'])
            self.assertIsNone(rows[path]['remote'])
        self.assertEqual(self.value(self.ram), b'second')
        self.assertEqual(save_sync.checked(s, rows[self.ram]['history'][0]).read_bytes(), b'first')
        key = rows[other]['local']['sha256']
        save_sync.resolve(s, dict(path=self.path, slot=other, local=key, remote=None,
                                 version=key, selected=True), restore=True)
        self.sync()
        self.assertEqual(self.tv[other], b'third')
        self.assertNotIn(self.ram, self.tv)
        self.assertFalse(self.slots()[self.ram].get('missing_after_conflict'))

    def test_cached_rom_replaced_same_size_cannot_supply_new_progress(self):
        self.file(self.path, b'GOOD')
        self.tv[self.ram] = b'first'
        self.sync()
        self.tv[self.path] = b'BAD!'
        self.tv[self.ram] = b'other'
        self.sync()
        self.assertEqual(self.value(self.ram), b'first')
        self.assertEqual(self.slots()[self.ram]['history'], [])
        self.assertEqual(s.status['files'][self.path]['state'], 'conflict')
        self.assertEqual([p.read_bytes() for p in (s.STATE / 'save-v2/objects').iterdir()], [b'first'])

    def test_cached_rom_replaced_same_size_cannot_receive_missing_progress(self):
        self.file(self.path, b'GOOD')
        self.tv[self.ram] = b'first'
        self.sync()
        self.tv[self.path] = b'BAD!'
        del self.tv[self.ram]
        self.sync()
        self.assertNotIn(self.ram, self.tv)
        self.assertEqual(s.status['files'][self.path]['state'], 'conflict')
        self.assertEqual(self.value(self.ram), b'first')
        self.tv[self.path] = b'GOOD'
        self.sync()
        self.assertEqual(self.tv[self.ram], b'first')

    def test_confirm_game_once_per_pass_only_when_saves_change(self):
        self.tv.update({self.ram:b'RAM1', self.state:b'LEVEL 1'})
        self.sync()
        with patch.object(Device, 'remote_hash', wraps=Device().remote_hash) as read:
            self.sync()
            self.assertNotIn(self.path, [call.args[0] for call in read.call_args_list])
            self.tv.update({self.ram:b'RAM2', self.state:b'LEVEL 2'})
            self.sync()
            self.assertEqual([call.args[0] for call in read.call_args_list].count(self.path), 1)
        self.assertEqual(self.value(self.ram), b'RAM2')
        self.assertEqual(self.value(self.state), b'LEVEL 2')

    def test_move_seen_with_pull_disabled_still_blocks_stale_reupload(self):
        self.tv[self.ram] = b'first'
        self.sync()
        library_v2.configure(s, {'pull_saves': False})
        del self.tv[self.ram]
        self.tv[self.ram.replace('saves/', 'saves/Nestopia/')] = b'other'
        self.sync()
        self.tv.clear()
        self.sync()
        self.assertNotIn(self.ram, self.tv)
        self.assertTrue(self.slots()[self.ram]['missing_after_conflict'])

    def test_cached_track_replacement_blocks_save_even_if_cue_matches(self):
        base = 'downloads/Library/PlayStation/'
        slot = 'saves/Album.srm'
        self.file(base + 'Album.cue', b'FILE "Album.bin" BINARY')
        self.file(base + 'Album.bin', b'GOOD')
        s.add_playlist_entry('PlayStation', 'Album.cue')
        self.tv[slot] = b'first'
        self.sync()
        self.tv[base + 'Album.bin'] = b'BAD!'
        self.tv[slot] = b'other'
        self.sync()
        row = save_sync.describe(s, base + 'Album.cue')['slots'][0]
        self.assertEqual(save_sync.checked(s, row['local']).read_bytes(), b'first')
        self.assertEqual(s.status['files'][base + 'Album.bin']['state'], 'conflict')

    def test_manual_backup_keeps_wrong_revision_out_of_verified_history(self):
        self.file(self.path, b'GOOD')
        self.tv[self.ram] = b'first'
        self.sync()
        self.tv[self.path] = b'BAD!'
        self.tv[self.ram] = b'other'
        s.make_backup('download', capture=True)
        self.assertEqual(s.status['backup']['phase'], 'complete', s.status['backup'])
        self.assertEqual(self.value(self.ram), b'first')
        self.assertEqual(self.slots()[self.ram]['history'], [])
        self.assertTrue(save_sync.describe(s, self.path)['warning'])
        latest = s.read_json(s.STATE / 'capture-latest.json', {})
        self.assertEqual((s.STATE / 'captures' / latest['directory'] / self.ram).read_bytes(), b'other')

    def test_new_path_cannot_inherit_an_old_save(self):
        self.tv[self.ram] = b'owned'
        self.sync()
        path = self.path.replace('.nes', '.zip')
        self.file(path)
        next((s.ROOT / 'playlists').glob('*.lpl')).unlink()
        s.add_playlist_entry('NES', 'Foo (RU).zip')
        self.sync()
        self.assertEqual(save_sync.describe(s, path)['slots'], [])
        self.assertTrue(save_sync.describe(s, path)['warning'])

    def test_first_save_requires_more_than_a_size_match(self):
        import integrity
        self.tv[self.path] = b'BAD!'
        self.file(self.path, b'GOOD')
        self.tv[self.ram] = b'unrelated'
        with patch.object(integrity, 'AUTO_LIMIT', 2):
            self.sync()
        self.assertFalse(self.slots())
        self.assertEqual(s.status['files'][self.path]['state'], 'conflict')
        self.assertIn('проверьте', s.state_snapshot()['games'][0]['save_warning'])

    def test_offline_archive_hold_not_lost_by_earlier_scan(self):
        self.legacy(self.state, b'held')
        save_sync.migrate(s)
        snapshot = save_sync.ledger(s)
        snapshot['games'][self.path][self.state]['hold'] = True
        save_sync.commit(s, snapshot)
        s.set_selection([self.path], True)
        save_sync.commit(s, snapshot, preserve_selection=True)
        self.assertFalse(self.slots()[self.state].get('hold'))

    def test_disappearing_conflict_and_delayed_restore(self):
        self.legacy(self.state, b'previous')
        self.tv[self.state] = b'different'
        self.sync()
        del self.tv[self.state]
        self.sync()
        slot = self.slots()[self.state]
        self.assertNotIn(self.state, self.tv)
        self.assertTrue(slot['missing_after_conflict'])
        self.assertEqual(len(slot['history']), 1)
        body = dict(path=self.path, slot=self.state, local=slot['local']['sha256'],
                    remote=None, version=slot['history'][0]['sha256'], selected=False)
        with self.assertRaises(ValueError):
            save_sync.resolve(s, body, restore=True)
        self.assertNotIn(self.state, self.tv)
        save_sync.resolve(s, dict(body, selected=True), restore=True)
        self.assertEqual(self.tv[self.state], b'different')
        self.assertEqual(self.value(self.state), b'different')
        self.assertEqual(s.progress_snapshot()['progress']['conflicts'], 0)
        self.assertFalse(self.slots()[self.state].get('disputed'))

    def test_changed_during_second_read_is_retried_without_loss(self):
        self.tv[self.ram] = b'old'
        self.sync()
        self.tv[self.ram] = b'new'

        class Active(Device):
            def remote_hash(self, path, destination=None):
                key = super().remote_hash(path, destination)
                if path == ProgressTests.ram and destination:
                    self.data[path] = b'now'
                return key

        with patch.object(s, 'DAV', Active):
            s.scan_once()
        self.assertEqual(self.value(self.ram), b'old')
        self.assertTrue(s.status['save_sync']['errors'])
        self.sync()
        self.assertEqual(self.value(self.ram), b'now')

    def test_manual_backup_updates_saved_progress_and_keeps_history(self):
        self.tv[self.ram] = b'previous'
        self.sync()
        self.tv[self.ram] = b'new'
        s.make_backup('download', capture=True)
        self.assertEqual(s.status['backup']['phase'], 'complete', s.status['backup'])
        self.assertEqual(self.value(self.ram), b'new')
        self.assertEqual(len(self.slots()[self.ram]['history']), 1)
        self.assertEqual(self.tv[self.ram], b'new')

    def test_manual_mode_ignores_background_wakeups(self):
        import threading
        library_v2.configure(s, {'auto':False})
        wake = threading.Event()
        wake.set()
        manual = threading.Event()
        with patch.object(s,'wake',wake), patch.object(s,'manual_scan',manual), \
                patch.object(wake,'wait',side_effect=InterruptedError):
            self.tv[self.ram] = b'save'
            with self.assertRaises(InterruptedError):
                s.sync_loop()
            self.assertNotIn(self.path, self.tv)
            manual.set()
            with self.assertRaises(InterruptedError):
                s.sync_loop()
            self.assertEqual(self.value(self.ram), b'save')

    def test_explicit_archive_restore_updates_slot_and_preserves_previous(self):
        self.tv[self.ram] = b'older'
        self.sync()
        s.make_backup('download', capture=True)
        name = s.status['backup']['name']
        self.assertEqual(s.status['backup']['save_slots'], 1)
        self.tv[self.ram] = b'latest'
        self.sync()
        s.restore_backup(name, restore_saves=True)
        self.assertEqual(s.status['restore']['phase'], 'complete', s.status['restore'])
        self.assertEqual(self.value(self.ram), b'older')
        self.assertEqual(self.tv[self.ram], b'older')
        versions = self.slots()[self.ram]['history']
        self.assertEqual([save_sync.checked(s, v).read_bytes() for v in versions], [b'latest'])
        self.sync()
        self.assertEqual(self.value(self.ram), b'older')
