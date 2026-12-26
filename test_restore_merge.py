"""Local-only upgrade and recovery tests. No actual device or game files."""
from pathlib import Path
import unittest
from unittest.mock import patch

import service as s
import test_service


class RestoreMergeTest(unittest.TestCase):
    def setUp(self):
        fixture = test_service.ServiceTest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.file = fixture.file
        self.first = 'downloads/Library/NES/first.nes'
        self.second = 'downloads/Library/NES/second.nes'
        self.playlist = 'playlists/' + s.SYSTEMS['NES'][0] + '.lpl'
        self.file(self.first)
        s.add_playlist_entry('NES', 'first.nes')
        # A restore without the separate device opt-in must perform no network I/O.
        dav = patch.object(s, 'DAV', side_effect=AssertionError('unexpected network'))
        self.dav = dav.start()
        self.addCleanup(dav.stop)

    def backup(self):
        s.make_backup('download', capture=False)
        self.assertEqual(s.status['backup']['phase'], 'complete', s.status['backup'])
        return s.status['backup']['name']

    def test_merge_games_cards_and_selection_with_rollback(self):
        handpicked = {'state': 'ready', 'title': 'First', 'match': 'manual', 'canonical_applied': True,
                      'year': '1991', 'description': {'text': 'Info', 'wikidata_id': None},
                      'metadata_version': 3, 'next_retry': None}
        s.atomic_json(s.STATE / 'metadata.json', {self.first: handpicked})
        s.atomic_json(s.STATE / 'selection.json', {self.first: False})
        s.atomic_json(s.STATE / 'theme-favorites.json', ['after-credits'])
        cover = self.file('thumbnails/' + s.SYSTEMS['NES'][0] + '/Named_Boxarts/first.png', b'cover1')
        name = self.backup()
        self.file(self.second)
        s.add_playlist_entry('NES', 'second.nes')
        playlist = s.read_json(s.ROOT / self.playlist, {})
        playlist['items'][0].update(path=self.first, label='New label')
        playlist['items'][1]['core_name'] = 'Alternate core'
        s.atomic_json(s.ROOT / self.playlist, playlist)
        current = {self.first: {'title': 'Automatic'}, self.second: {'match': 'manual', 'title': 'Second'}}
        s.atomic_json(s.STATE / 'metadata.json', current)
        s.atomic_json(s.STATE / 'selection.json', {self.first: True, self.second: False})
        s.atomic_json(s.STATE / 'theme-favorites.json', ['moon-base'])
        s.atomic_json(s.STATE / 'theme-art.json', {'slot': 'current-device'})
        cover.write_bytes(b'current cover')
        s.prepare_restore(name)
        preview = s.status['restore']
        self.assertEqual(preview['phase'], 'ready', preview)
        self.assertEqual(preview['games_preserved'], 1)
        self.assertEqual(preview['metadata_count'], 1)
        self.assertEqual(preview['favorites_count'], 1)
        self.assertEqual(preview['replace'], 2)
        self.assertEqual(s.read_json(s.STATE / 'metadata.json', {}), current)
        s.restore_backup(name)
        result = s.status['restore']
        self.assertEqual(result['phase'], 'complete', result)
        self.assertEqual(result['games_preserved'], 1)
        self.assertEqual(result['restored'], 5)
        self.assertEqual(cover.read_bytes(), b'cover1')
        self.assertEqual(s.read_json(s.STATE / 'metadata.json', {}), {**current, self.first: handpicked})
        self.assertEqual(s.read_json(s.STATE / 'selection.json', {}), {self.first: False, self.second: False})
        self.assertEqual(s.read_json(s.STATE / 'theme-favorites.json', []), ['after-credits', 'moon-base'])
        self.assertEqual(s.read_json(s.STATE / 'theme-art.json', {}), {'slot': 'current-device'})
        self.assertEqual([x['path'] for x in s.catalog()], [self.first, self.second])
        self.assertEqual(s.read_json(s.ROOT / self.playlist, {})['items'][1], playlist['items'][1])
        history = Path(result['rollback'])
        self.assertEqual(s.read_json(history / 'state/metadata.json', {}), current)
        self.assertEqual(s.read_json(history / 'library' / self.playlist, {}), playlist)
        s.prepare_restore(name)
        self.assertEqual(s.status['restore']['replace'], 0)
        s.restore_backup(name)
        self.assertEqual(s.status['restore']['restored'], 0)
        self.assertEqual(len(s.catalog()), 2)
        self.dav.assert_not_called()

    def test_legacy_archive_keeps_newer_games_even_if_added_after_preview(self):
        name = self.backup()
        s.prepare_restore(name)
        self.assertEqual(s.status['restore']['games_preserved'], 0)
        self.file(self.second)
        s.add_playlist_entry('NES', 'second.nes')
        s.restore_backup(name)
        self.assertEqual(s.status['restore']['phase'], 'complete', s.status['restore'])
        self.assertEqual(s.status['restore']['games_preserved'], 1)
        self.assertEqual([x['path'] for x in s.catalog()], [self.first, self.second])

    def test_clean_install_recovers_manual_match_and_keeps_settings_local(self):
        manual = {'title': 'Example', 'match': 'manual', 'sources': [], 'field_sources': {},
                  'candidates': [{'title': 'Example', 'score': 0.9}], 'year': 1990}
        s.atomic_json(s.STATE / 'metadata.json', {self.first: manual})
        s.atomic_json(s.STATE / 'theme-favorites.json', ['moon-base'])
        s.atomic_json(s.STATE / 'acknowledged.json', {'example': 'device-1'})
        name = self.backup()
        for path in (s.ROOT / self.first, s.ROOT / self.playlist, s.STATE / 'metadata.json',
                     s.STATE / 'theme-favorites.json', s.STATE / 'acknowledged.json'):
            path.unlink()
        s.restore_backup(name)
        self.assertEqual(s.status['restore']['phase'], 'complete', s.status['restore'])
        self.assertEqual(s.catalog()[0]['metadata'], manual)
        self.assertEqual(s.read_json(s.STATE / 'theme-favorites.json', []), ['moon-base'])
        self.assertFalse((s.STATE / 'acknowledged.json').exists())
        self.assertFalse((s.STATE / 'theme-art.json').exists())

    def test_invalid_portable_records_abort_before_any_write(self):
        for filename, content in (
                ('metadata.json', {'../outside': {'title': 'unsafe'}}),
                ('metadata.json', {self.first: {'next_retry': 'bad'}}),
                ('metadata.json', {self.first: {'sources': {}}}),
                ('theme-favorites.json', ['../wrong']),
                ('selection.json', {self.first: 1}),
                ('selection.json', {'../outside': True})):
            with self.subTest(filename=filename, content=content):
                (s.ROOT / self.first).write_bytes(b'archive')
                s.atomic_json(s.STATE / filename, content)
                name = self.backup()
                (s.STATE / filename).unlink()
                (s.ROOT / self.first).write_bytes(b'new ROM')
                s.prepare_restore(name)
                self.assertEqual(s.status['restore']['phase'], 'error')
                s.restore_backup(name)
                self.assertEqual(s.status['restore']['phase'], 'error')
                self.assertEqual((s.ROOT / self.first).read_bytes(), b'new ROM')
                self.assertFalse((s.STATE / filename).exists())

    def test_reject_unsafe_playlist_reference_and_preserve_good_catalog(self):
        path = s.ROOT / self.playlist
        before = path.read_bytes()
        s.atomic_json(path, {'items': [{'path': 'downloads/../state/metadata.json', 'label': 'Wrong'}]})
        name = self.backup()
        path.write_bytes(before)
        s.restore_backup(name)
        self.assertEqual(s.status['restore']['phase'], 'error')
        self.assertEqual(path.read_bytes(), before)

    def test_local_failure_rolls_back_replacements_and_additions_before_sync(self):
        extra = self.file('system/extra.bin')
        metadata = s.STATE / 'metadata.json'
        s.atomic_json(metadata, {self.first: {'title': 'Archive'}})
        name = self.backup()
        extra.unlink()
        current = self.file(self.first, b'new copy')
        metadata.unlink()
        replace = s.os.replace

        def fail_on_metadata(source, target):
            if target == metadata:
                # The earlier ROM and system writes must already have happened.
                self.assertEqual(current.read_bytes(), b'ROM content')
                self.assertTrue(extra.exists())
                raise OSError('simulated write failure')
            replace(source, target)

        with patch.object(s.os, 'replace', side_effect=fail_on_metadata):
            s.restore_backup(name)
        result = s.status['restore']
        self.assertEqual(result['phase'], 'error', result)
        self.assertIn('simulated write failure', result['error'])
        journal = s.read_json(Path(result['rollback']) / 'restore.json', {})
        self.assertTrue(journal['rolled_back'])
        self.assertEqual(current.read_bytes(), b'new copy')
        self.assertFalse(extra.exists())
        self.assertFalse(metadata.exists())
        self.dav.assert_not_called()
