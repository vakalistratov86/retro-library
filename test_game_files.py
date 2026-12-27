"""Synthetic NAS data only. Device writes go to FakeDAV in memory."""
import json
import os
import unittest
from unittest.mock import patch

import service as s
import test_service


class GameFilesTest(unittest.TestCase):
    dos = 'downloads/Library/DOS/'
    wolf = dos + 'Wolfenstein 3D (ECWolf)/'
    spear = dos + 'Spear of Destiny - Ultimate Challenge (ECWolf)/'
    original = dos + 'Wolfenstein 3D.dosz'
    pk3 = 'system/ecwolf.pk3'
    core = ':/Frameworks/ecwolf.libretro.framework'
    parts = ('gamemaps', 'maphead', 'vswap', 'audiohed', 'audiot', 'vgadict', 'vgagraph', 'vgahead')

    def setUp(self):
        fixture = test_service.ServiceTest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        self.file = fixture.file
        self.enterContext(patch.object(s, 'DAV', test_service.FakeDAV))
        self.enterContext(patch.dict(os.environ, RETROARCH_BUILD='unknown'))
        self.device = test_service.FakeDAV.data
        self.playlist = s.ROOT / 'playlists/DOS.lpl'
        self.file(self.original)
        s.add_playlist_entry('DOS', 'Wolfenstein 3D.dosz')

    def add_bundle(self, folder, ext, uppercase=False):
        names = [name + ('.sod' if ext == '.sd3' else ext) for name in self.parts]
        if ext == '.sd3':
            names += ['vswap.sd3', 'gamemaps.sd3', 'maphead.sd3']
        if uppercase:
            names = [name.upper() for name in names]
        launch = folder + (names[8] if ext == '.sd3' else names[0])
        files = {folder + name for name in names} | {self.pk3}
        for path in files:
            self.file(path, path.encode())
        data = s.read_json(self.playlist, {})
        data['items'].append({'path': '~/Library/Caches/RetroArch/' + launch,
                              'label': folder.split('/')[-2], 'core_path': self.core,
                              'core_name': 'Wolfenstein 3D (ECWolf)'})
        s.atomic_json(self.playlist, data)
        return launch, files

    def test_spear_includes_sod_sd3_and_shared_pk3_despite_old_flags(self):
        launch, files = self.add_bundle(self.spear, '.sd3')
        s.atomic_json(s.STATE / 'selection.json', {path: path == launch for path in files})
        original, spear = s.catalog()
        self.assertEqual(original['dependencies'], [])
        self.assertEqual(spear['path'], self.spear + 'vswap.sd3')
        self.assertEqual(set(spear['dependencies']), files - {launch})
        self.assertEqual(len(spear['dependencies']), 11)
        self.assertEqual(spear['missing_files'], [])
        s.scan_once()
        self.assertEqual(set(self.device), files | {self.original, 'playlists/DOS.lpl'})
        self.assertEqual(s.progress_snapshot()['progress']['games'], 2)

    def test_selection_is_per_game_and_pk3_is_shared(self):
        wolf, parts = self.add_bundle(self.wolf, '.wl6', uppercase=True)
        spear, mission = self.add_bundle(self.spear, '.sd3')
        self.assertEqual(set(s.disc_dependencies(wolf)), parts - {wolf})
        self.file(self.wolf + 'config.wl6')
        self.file(self.wolf + 'ecwolf.cfg')
        self.file(self.spear + 'saves/quick.sav')
        s.set_selection([wolf], False)
        s.scan_once()
        self.assertEqual(set(self.device), mission | {self.original, 'playlists/DOS.lpl'})
        self.assertEqual(len(json.loads(self.device['playlists/DOS.lpl'])['items']), 2)
        s.set_selection([spear], False)
        self.assertEqual(set(s.sync_sources()), {self.original, 'playlists/DOS.lpl'})
        self.assertEqual(len(s.read_json(self.playlist, {})['items']), 3)
        s.set_selection([wolf], True)
        self.assertEqual(set(s.sync_sources()), parts | {self.original, 'playlists/DOS.lpl'})

    def test_loose_raw_data_does_not_bypass_playlist_selection(self):
        self.file(self.wolf + 'gamemaps.wl6')
        self.file(self.pk3)
        self.file('system/test.bin')
        self.assertEqual(set(s.sync_sources()), {self.original, 'system/test.bin', 'playlists/DOS.lpl'})

    def test_partial_bundle_holds_back_transfer_and_playlist_until_complete(self):
        launch, files = self.add_bundle(self.spear, '.sd3')
        for path in [launch, self.spear + 'audiohed.sod', self.pk3, self.spear + 'maphead.sd3']:
            with self.subTest(path=path):
                local = s.ROOT / path
                if path == self.pk3:
                    local.write_bytes(b'')
                else:
                    local.unlink()
                self.assertEqual(s.catalog()[1]['missing_files'], [path])
                s.scan_once()
                self.assertEqual(set(self.device), {self.original})
                self.assertEqual(s.progress_snapshot()['progress']['games'], 1)
                self.file(path, path.encode())
        s.scan_once()
        self.assertEqual(set(self.device), files | {self.original, 'playlists/DOS.lpl'})

    def test_compatibility_is_scoped_to_the_configured_build(self):
        self.add_bundle(self.wolf, '.wl6')
        original, mod = s.catalog()
        self.assertEqual(mod['core_path'], self.core)
        self.assertEqual(mod['core_name'], 'Wolfenstein 3D (ECWolf)')
        self.assertEqual(mod['compatibility'], 'unknown')
        self.assertIn('DOSBox', original['core_name'])
        with patch.dict(os.environ, RETROARCH_BUILD='app-store-1.22.2'):
            original, mod = s.catalog()
            self.assertEqual(original['compatibility'], 'unknown')
            self.assertEqual(mod['compatibility'], 'unsupported')
            self.assertIn('ECWolf', mod['compatibility_reason'])
            self.assertTrue(mod['selected'])
        with patch.dict(os.environ, RETROARCH_BUILD='other'):
            self.assertEqual(s.catalog()[1]['compatibility'], 'unknown')

    def test_multidisc_nested_tracks_missing_and_repaired(self):
        folder = 'downloads/Library/PlayStation/'
        self.file(folder + 'set.m3u', b' # disc 1\nDisc 1/game.cue\nDisc 1/game.cue\nDisc 2/next.chd\n')
        self.file(folder + 'Disc 1/game.cue', b'REM FILE "skip.bin"\nFILE "first track.bin" BINARY\nFILE audio.bin BINARY\n')
        self.file(folder + 'Disc 1/first track.bin')
        self.file(folder + 'Disc 2/next.chd')
        s.add_playlist_entry('PlayStation', 'set.m3u')
        game = s.catalog()[0]
        missing = folder + 'Disc 1/audio.bin'
        self.assertEqual(game['missing_files'], [missing])
        self.assertEqual(len(game['dependencies']), 4)
        s.scan_once()
        self.assertNotIn(game['path'], self.device)
        self.assertNotIn('playlists/Sony - PlayStation.lpl', self.device)
        self.file(missing)
        s.scan_once()
        self.assertTrue(set(game['dependencies']) <= self.device.keys())
        self.assertIn('playlists/Sony - PlayStation.lpl', self.device)

    def test_bad_disc_lists_cannot_silently_count_as_complete(self):
        path = 'downloads/Library/PlayStation/set.m3u'
        self.file(path, b'# no discs\n')
        s.add_playlist_entry('PlayStation', 'set.m3u')
        self.assertEqual(s.catalog()[0]['missing_files'], [path])
        self.file(path, b'disc.m3u\n')
        disc = 'downloads/Library/PlayStation/disc.m3u'
        self.file(disc, b'set.m3u\n')
        self.assertEqual(set(s.catalog()[0]['missing_files']), {path, disc})
        s.scan_once()
        self.assertNotIn(path, self.device)
        self.assertNotIn(disc, self.device)
        for invalid in [b'../outside.cue\n', b'/outside.cue\n']:
            self.file(path, invalid)
            with self.assertRaises(ValueError):
                s.disc_dependencies(path)

    def test_bad_selection_rejects_batch_without_changing_original(self):
        with self.assertRaises(ValueError):
            s.set_selection([self.original, {}], False)
        self.assertTrue(s.catalog()[0]['selected'])
