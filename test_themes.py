import base64
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from card_engine import CardEngine, carousel, fit_window, DEFAULT_LAYOUT
import profiles
import service as s
import themes
import theme_catalog as catalog
from PIL import Image
from test_profiles import SettingsDAV


def png(color='navy', size=(160, 90)):
    image = io.BytesIO()
    Image.new('RGB', size, color).save(image, 'PNG')
    return image.getvalue()


def archive(entries):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, 'w') as pack:
        for name, data in entries:
            pack.writestr(name, data)
    return raw.getvalue()


class ThemeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dav = SettingsDAV()
        self.path = 'config/retroarch.cfg'
        self.dav.data[self.path] += b'xmb_theme = "0"\nmenu_driver = "xmb"\n'
        for key, value in [('ROOT', Path(temp.name) / 'library'), ('STATE', Path(temp.name) / 'state'),
                           ('DAV', lambda: self.dav), ('status', dict(events=[], restore={}, backup={}))]:
            change = patch.object(s, key, value)
            change.start()
            self.addCleanup(change.stop)
        s.ROOT.mkdir()
        s.STATE.mkdir()
        self.icon = themes.ICONS + '/clock.png'
        self.resources = patch.object(themes, 'resources', return_value=[(self.icon, b'icon')])
        self.resources.start()
        self.addCleanup(self.resources.stop)
        self.start = profiles.handle(s, 'refresh', {})

    def send(self, info, choice='night-air', op='theme'):
        return profiles.handle(s, op, dict(theme=choice, revision=info['revision'],
                                          version=profiles.version(catalog.find(s, choice))))

    def test_round_trip(self):
        original = dict(self.dav.data)
        info = self.send(self.start)
        self.assertEqual(info['theme'], 'night-air')
        self.assertEqual(self.dav.writes, [self.icon, self.path])
        self.assertEqual(self.send(info)['verifiedAssets'], 1)
        self.assertEqual(len(self.dav.writes), 2)
        with self.assertRaises(ValueError):
            profiles.handle(s, 'delete', {'id': info['themeBase']})
        self.dav.data[self.path] += b'volume = "5"\n'
        info = self.send(profiles.handle(s, 'refresh', {}), 'original')
        self.assertEqual(info['theme'], 'original')
        original[self.path] += b'volume = "5"\n'
        self.assertEqual(original, {p: self.dav.data[p] for p in original})

    def test_foreign_file_and_changed_settings(self):
        self.dav.data[self.icon] = b'personal'
        with self.assertRaises(ValueError):
            self.send(self.start)
        self.dav.data[self.path] += b'xmb_theme = "2"\n'
        with self.assertRaises(ValueError):
            self.send(self.start)
        self.assertEqual(self.dav.writes, [])

    def test_bad_archive(self):
        row = catalog.BUILTIN[0]
        (s.STATE / 'theme-packs').mkdir()
        (s.STATE / 'theme-packs' / (row['pack'] + '.zip')).write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            themes.package(s, row)
        self.assertEqual(self.dav.writes, [])

    def test_deferred_and_cancel(self):
        with patch.object(themes, 'package'):
            self.send(self.start, op='theme-queue')
            profiles.handle(s, 'theme-cancel', {})
            themes.run_pending(s, self.dav)
            self.assertFalse(self.dav.writes)
            self.send(self.start, op='theme-queue')
            self.dav.data[self.path] += b'audio_sync = "false"\n'
            themes.run_pending(s, self.dav)
            self.assertFalse(themes.pending(s))
            self.assertIn(b'audio_sync = "false"', self.dav.data[self.path])
            self.assertEqual(self.dav.writes, [self.icon, self.path])

    def test_deferred_conflict(self):
        with patch.object(themes, 'package'):
            self.send(self.start, op='theme-queue')
        self.dav.data[self.path] += b'xmb_theme = "3"\n'
        themes.run_pending(s, self.dav)
        self.assertFalse(self.dav.writes)
        self.assertFalse(themes.pending(s))

    def test_interrupted_upload_never_changes_config(self):
        self.dav.fail = self.icon
        with self.assertRaises(ConnectionError):
            self.send(self.start)
        self.assertFalse(self.dav.writes)

    def load_catalog(self, wallpapers=None):
        raw = png()
        digest = hashlib.sha256(raw).hexdigest()
        rows = [dict(t, preview=digest) for t in catalog.BUILTIN[:2]]
        rows.append(dict(rows[0], id='ocean', name='Океан', style='Море', color='aa55ff', pack='a'*64))
        doc = dict(schema=2, themes=rows)
        if wallpapers is not None:
            doc['wallpapers'] = {rows[-1]['pack']: hashlib.sha256(wallpapers).hexdigest()}
        with patch.object(catalog, 'fetch', side_effect=lambda path, _: json.dumps(doc).encode()
                          if path == 'catalog.json' else raw):
            catalog.refresh(s)
        self.assertEqual(len(catalog.public(s)['themes']), 3)
        return catalog.public(s)['themes'][-1]

    def test_theme_to_theme_and_original(self):
        original = self.dav.data[self.path]
        info = self.send(self.start)
        row = self.load_catalog()
        with self.assertRaises(ValueError):
            profiles.handle(s, 'theme', dict(theme='ocean', revision=info['revision']))
        changed = self.api_theme(info, row)
        self.assertEqual(changed['theme'], 'ocean')
        self.assertEqual(changed['themeBase'], info['themeBase'])
        cfg = profiles.parse(self.dav.data[self.path])
        self.assertEqual(cfg['menu_dynamic_wallpaper_enable'], 'true')
        self.assertEqual(cfg['menu_font_color_red'], '170')
        self.assertIn('xmb/ocean/', cfg['menu_wallpaper'])
        self.send(changed, 'original')
        self.assertEqual(self.dav.data[self.path], original)

    def api_theme(self, info, item, op='theme'):
        return profiles.handle(s, op, dict(theme=item['id'], revision=info['revision'], version=item['version']))

    def wallpaper_download(self):
        # Exercise the real resource selection and preflight with a tiny base pack.
        self.resources.stop()
        base = archive([('font.ttf', b'font'), ('OFL.txt', b'license'),
                        ('menu.png', png('black')), ('playlist.png', png())])
        self.enterContext(patch.object(themes, 'package', side_effect=lambda *_: zipfile.ZipFile(io.BytesIO(base))))
        return self.enterContext(patch.object(themes.urllib.request, 'urlopen'))

    def test_playlist_wallpapers_and_legacy_fallback(self):
        original = self.dav.data[self.path]
        download = self.wallpaper_download()
        nes = s.SYSTEMS['NES'][0] + '.png'
        scenes = {nes: png('red'), 'DOS.png': png('green'), 'Nintendo - Game Boy.png': png('blue')}
        raw = archive(scenes.items())
        download.return_value = io.BytesIO(raw)
        row = self.load_catalog(raw)
        info = self.api_theme(self.start, row)
        release = row['release']
        self.assertEqual(download.call_args.args[0], f'{themes.RELEASES}/v{release}/ocean-wallpapers-{release}.zip')
        opts = profiles.parse(self.dav.data[self.path])
        folder = themes.folder(row) + '/wallpapers/' + hashlib.sha256(raw).hexdigest()[:16]
        self.assertEqual(opts['dynamic_wallpapers_directory'], themes.ROOT + folder)
        self.assertEqual(opts['menu_dynamic_wallpaper_enable'], 'true')
        self.assertEqual(self.dav.data[opts['menu_wallpaper'].removeprefix(themes.ROOT)], png('black'))
        for name in {db + '.png' for db, *_ in s.SYSTEMS.values()} | set(scenes):
            self.assertEqual(self.dav.data[folder + '/' + name], scenes.get(name, png()))
        self.assertFalse(any(path.startswith(themes.BASE + '/') for path in self.dav.writes))
        self.assertFalse(any(path.startswith(themes.folder(row) + '/wallpapers/')
                             and not path.startswith(folder + '/') for path in self.dav.writes))
        writes = list(self.dav.writes)
        self.api_theme(info, row)
        self.assertEqual(self.dav.writes, writes)
        legacy = self.send(info)
        download.assert_called_once()
        old = profiles.parse(self.dav.data[self.path])['dynamic_wallpapers_directory']
        self.assertEqual(old, themes.ROOT + themes.folder(catalog.BUILTIN[0]) + '/wallpapers')
        self.assertEqual(self.dav.data[old.removeprefix(themes.ROOT) + '/' + nes], png())
        self.send(legacy, 'original')
        self.assertEqual(self.dav.data[self.path], original)

    def test_tvos_rewriting_wallpaper_directory_keeps_playlist_scenes(self):
        download = self.wallpaper_download()
        old = profiles.update(self.dav.data[self.path], themes.SETTINGS)
        self.dav.data[self.path] = old
        shared = themes.BASE + '/wallpapers/'
        playlists = {db + '.png' for db, *_ in s.SYSTEMS.values()}
        themes.install(s, self.dav, [(shared + name, png('grey')) for name in playlists])
        self.dav.data[shared + 'Atari - 2600.png'] = b'personal'
        bonus = 'Nintendo - Game Boy.png'
        scenes = {'DOS.png': png('red'), s.SYSTEMS['NES'][0] + '.png': png('green'), bonus: png('blue')}
        raw = archive(scenes.items())
        download.return_value = io.BytesIO(raw)
        row = self.load_catalog(raw)
        self.api_theme(profiles.handle(s, 'refresh', {}), row)
        tagged = shared + hashlib.sha256(raw).hexdigest()[:16] + '/'
        self.assertEqual(profiles.parse(self.dav.data[self.path])['dynamic_wallpapers_directory'],
                         themes.ROOT + tagged.rstrip('/'))

        # tvOS may save the configuration it had in memory when the app exits.
        self.dav.data[self.path] = old
        for name in sorted(playlists | {bonus}):
            expected = scenes.get(name, png())
            self.assertEqual(self.dav.data[tagged + name], expected, tagged + name)
            self.assertEqual(self.dav.data[shared + name], expected, shared + name)

        self.send(profiles.handle(s, 'refresh', {}))
        self.assertEqual(self.dav.data[shared + bonus], png())
        self.assertEqual(self.dav.data[shared + 'Atari - 2600.png'], b'personal')

    def test_queued_wallpapers_pin_the_verified_archive(self):
        download = self.wallpaper_download()
        raw = archive([('DOS.png', png('red'))])
        row = self.load_catalog(raw)
        download.return_value = io.BytesIO(raw)
        self.api_theme(self.start, row, 'theme-queue')
        self.assertFalse(self.dav.writes)
        digest = hashlib.sha256(raw).hexdigest()
        self.assertEqual(themes.pending(s)['theme']['wallpapers'], digest)
        self.assertEqual((s.STATE / 'theme-packs' / (digest + '.zip')).read_bytes(), raw)
        updated = self.load_catalog(archive([('DOS.png', png('blue'))]))
        self.assertNotEqual(row['version'], updated['version'])
        download.side_effect = ConnectionError('offline')
        themes.run_pending(s, self.dav)
        download.assert_called_once()
        folder = profiles.parse(self.dav.data[self.path])['dynamic_wallpapers_directory']
        self.assertEqual(self.dav.data[folder.removeprefix(themes.ROOT) + '/DOS.png'], png('red'))

    def test_bad_wallpapers_rejected_before_transfer(self):
        download = self.wallpaper_download()
        good = ('DOS.png', png())
        with self.assertWarns(UserWarning):
            duplicate = archive([good, good])
        cases = {'empty': archive([]), 'duplicate': duplicate,
                 'nested': archive([good, ('../DOS.png', png())]),
                 'unknown': archive([('unknown.png', png())]),
                 'corrupt': archive([('DOS.png', b'broken')]),
                 'square': archive([('DOS.png', png(size=(80, 80)))])}
        for case, raw in cases.items():
            with self.subTest(case=case):
                row = self.load_catalog(raw)
                download.return_value = io.BytesIO(raw)
                with self.assertRaises((ValueError, OSError)):
                    self.api_theme(self.start, row)
                self.assertFalse(self.dav.writes)
        row = self.load_catalog(archive([good]))
        download.return_value = io.BytesIO(b'wrong digest')
        with self.assertRaises(ValueError):
            self.api_theme(self.start, row, 'theme-queue')
        self.assertFalse(themes.pending(s))
        self.assertFalse(self.dav.writes)

    def test_queued_choice_survives_catalog_changes(self):
        row = self.load_catalog()
        with patch.object(themes, 'package'):
            self.api_theme(self.start, row, 'theme-queue')
        (s.STATE / 'theme-index-v2.json').unlink()
        themes.run_pending(s, self.dav)
        self.assertEqual(themes.active(self.dav.data), 'ocean')

    def test_legacy_queue(self):
        files = profiles.decode(s.read_json(s.STATE / 'profile-device.json', {})['files'])
        s.atomic_json(s.STATE / 'theme-request.json', dict(target=s.TARGET, signature=themes.signature(files)))
        themes.run_pending(s, self.dav)
        self.assertFalse(self.dav.writes)
        self.assertFalse(themes.pending(s))

    def test_offline_cache_and_favorites(self):
        row = self.load_catalog(archive([('DOS.png', png())]))
        catalog.favorite(s, dict(id='ocean', starred=True))
        with patch.object(catalog, 'fetch', side_effect=ConnectionError('offline')):
            catalog.refresh(s)
            self.assertTrue(catalog.asset(s, row, 'preview').is_file())
        self.assertTrue(catalog.public(s)['error'])
        self.assertEqual(catalog.public(s)['favorites'], ['ocean'])
        self.assertEqual(catalog.public(s)['themes'][-1], row)
        self.assertEqual(catalog.favorite(s, dict(id='ocean', starred=False)), [])
        # A schema 2 cache from an older client still works without the new map.
        index = s.read_json(s.STATE / 'theme-index-v2.json', {})
        index.pop('wallpapers')
        s.atomic_json(s.STATE / 'theme-index-v2.json', index)
        self.assertNotIn('wallpapers', catalog.find(s, 'ocean'))

    def test_clean_offline_catalog_has_no_image_requests_or_version_changes(self):
        network = self.enterContext(patch.object(catalog, 'fetch', side_effect=AssertionError('network')))
        expected = catalog.cached(s)['themes']
        with patch.dict(catalog.os.environ, THEME_CATALOG_ONLINE='false'):
            catalog.refresh(s)
            rows = catalog.public(s)['themes']
            self.assertEqual(len(rows), 6)
            for item, original in zip(rows, expected):
                self.assertFalse(item['preview_available'])
                self.assertEqual(item['preview'], original['preview'])
                self.assertEqual(item['version'], profiles.version(original))
                self.assertEqual(catalog.find(s, item['id']), original)
                catalog.validate_selection(original)
        with patch.dict(catalog.os.environ, THEME_CATALOG_ONLINE='true'):
            s.atomic_json(s.STATE / 'preferences.json', {'themes_online': False})
            self.assertFalse(any(row['preview_available'] for row in catalog.public(s)['themes']))
            s.atomic_json(s.STATE / 'preferences.json', {'themes_online': True})
            self.assertTrue(all(row['preview_available'] for row in catalog.public(s)['themes']))
        network.assert_not_called()
        self.assertFalse(self.dav.writes)

    def test_offline_preview_tracks_mirror_cache_and_digest_changes(self):
        network = self.enterContext(patch.object(catalog, 'fetch', side_effect=AssertionError('network')))
        store = s.STATE / 'theme-store'
        raw = png()
        key = hashlib.sha256(raw).hexdigest()
        original = dict(catalog.BUILTIN[0], preview=key)
        image = store / 'catalog' / original['id'] / f'preview-{key}.png'
        image.parent.mkdir(parents=True)
        marker = store / 'catalog.json'
        s.atomic_json(marker, dict(schema=2, themes=[original]))
        catalog.refresh(s)
        def row():
            return catalog.public(s)['themes'][0]
        self.assertFalse(row()['preview_available'])
        image.write_bytes(raw)
        self.assertTrue(row()['preview_available'])
        catalog.refresh(s)
        image.unlink()
        self.assertTrue(row()['preview_available'])
        self.assertEqual(row()['version'], profiles.version(original))
        revised = dict(original, preview=hashlib.sha256(png('red')).hexdigest())
        s.atomic_json(marker, dict(schema=2, themes=[revised]))
        catalog.refresh(s)
        self.assertFalse(row()['preview_available'])
        self.assertEqual(row()['version'], profiles.version(revised))
        cache = s.STATE / 'theme-assets' / (revised['preview'] + '.png')
        cache.write_bytes(b'wrong')
        self.assertFalse(row()['preview_available'])
        cache.write_bytes(png('red'))
        self.assertTrue(row()['preview_available'])
        self.assertEqual(row()['version'], profiles.version(revised))
        network.assert_not_called()

    def test_failed_catalog_fetch_without_local_previews(self):
        with patch.dict(catalog.os.environ, THEME_CATALOG_ONLINE='true'), \
                patch.object(catalog, 'fetch', side_effect=ConnectionError('offline')):
            catalog.refresh(s)
            data = catalog.public(s)
            self.assertTrue(data['error'])
            self.assertTrue(data['themes'])
            self.assertFalse(any(row['preview_available'] for row in data['themes']))

    def test_catalog_allowlist(self):
        self.load_catalog()
        rows = catalog.cached(s)['themes']
        for invalid in [dict(id='../file'), dict(id='original'), dict(url='http://invalid.local/'),
                        dict(color='bad'), dict(pack='invalid'), dict(release='../bad'), dict(name='a\nb')]:
            with self.assertRaises(ValueError):
                catalog.validate(dict(schema=2, themes=rows[:2] + [dict(rows[-1], **invalid)]))
        pack = rows[0]['pack']
        for invalid in [[], {'b'*64: 'd'*64}, {pack: '../file'}, {pack: None}, {pack: pack}]:
            with self.assertRaises(ValueError):
                catalog.validate(dict(schema=2, themes=rows, wallpapers=invalid))

    def test_corrupt_png_stops_before_upload(self):
        row = self.load_catalog()
        catalog.asset(s, row, 'preview').unlink()
        with patch.object(catalog, 'fetch', return_value=b'wrong'), self.assertRaises(ValueError):
            catalog.asset(s, row, 'preview')
        self.assertFalse(self.dav.writes)

    def test_icon_upgrade_and_user_edits(self):
        themes.install(s, self.dav, [(self.icon, b'first')])
        themes.install(s, self.dav, [(self.icon, b'second')])
        self.assertEqual(self.dav.data[self.icon], b'second')
        self.dav.data[self.icon] = b'personal edit'
        other = themes.ICONS + '/folder.png'
        with self.assertRaises(ValueError):
            themes.install(s, self.dav, [(other, b'new'), (self.icon, b'third')])
        self.assertNotIn(other, self.dav.data)
        self.assertEqual(self.dav.data[self.icon], b'personal edit')

    def test_selected_covers_and_placeholder(self):
        db = s.SYSTEMS['NES'][0]
        root = s.ROOT / 'thumbnails' / db
        for kind in ('Named_Boxarts', 'Named_Titles'):
            (root / kind).mkdir(parents=True)
            (root / kind / 'game.png').write_bytes(b'art')
        games = [dict(system='NES', label='game', selected=True),
                 dict(system='NES', label='empty', selected=True),
                 dict(system='NES', label='hidden', selected=False)]
        entries = list(themes.artwork(s, games))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0][3].parent.name, 'Named_Boxarts')
        self.assertIsNone(entries[1][3])
        self.assertEqual(len(themes.sources(s, games)), 2)

    def test_six_themes_original_is_separate(self):
        self.assertEqual(len(catalog.public(s)['themes']), 6)
        after = catalog.find(s, 'after-credits')
        self.assertEqual(after['wallpapers'], catalog.DEFAULTS['wallpapers'][after['pack']])
        self.assertNotIn('wallpapers', catalog.find(s, 'night-air'))
        self.assertEqual(catalog.find(s, 'original'), catalog.ORIGINAL)
        with self.assertRaises(ValueError):
            catalog.find(s, 'amber')

    def test_existing_tvos_paths_survive_config_rewrite(self):
        path = self.path
        self.dav.data[path] = profiles.update(self.dav.data[path], themes.SETTINGS)
        old = dict(self.dav.data)
        info = profiles.handle(s, 'refresh', {})
        result = self.send(info, 'neon-sunset')
        self.assertEqual(result['theme'], 'neon-sunset')
        self.assertEqual(themes.active(old, s), 'neon-sunset')
        opts = profiles.parse(self.dav.data[path])
        self.assertEqual(opts['thumbnails_directory'], themes.ART + 'thumbnails')
        self.assertEqual(opts['xmb_font'], themes.ART + 'font.ttf')
        self.assertEqual(themes.active({path: b'menu_driver = "ozone"\n'}, s), 'original')

    def test_carousel_modes_and_missing_art(self):
        shell = Image.new('RGBA', (120, 110), 'navy')
        capture = Image.new('RGBA', (80, 60), 'red')
        title = Image.new('RGBA', (80, 60), 'blue')
        frames = [capture, title, None]
        style = dict(accent='#61faff', edge='#331037', radius=17)
        pages = [carousel(shell, frames, style, DEFAULT_LAYOUT, n) for n in range(3)]
        self.assertEqual(pages[0].size, (1000, 1152))
        self.assertEqual(pages[0].getpixel((273, 939)), (0, 0, 255, 255))
        self.assertEqual(pages[0].getpixel((727, 939)), (255, 0, 0, 255))
        self.assertEqual(pages[1].getpixel((500, 780)), (255, 0, 0, 255))
        self.assertEqual(pages[2].getpixel((500, 780)), (0, 0, 255, 255))
        self.assertIs(carousel(shell, [None]*3, style, DEFAULT_LAYOUT, 0), shell)

    def test_playlist_cycle_is_only_for_device_copy(self):
        db = s.SYSTEMS['NES'][0]
        rel = 'playlists/' + db + '.lpl'
        path = s.ROOT / rel
        path.parent.mkdir()
        original = dict(items=[], right_thumbnail_mode=4, left_thumbnail_mode=2)
        s.atomic_json(path, original)
        flag = s.STATE / 'theme-art.json'
        s.atomic_json(flag, dict(carousel=True))
        copy = s.read_json(s.sync_sources([])[rel], {})
        self.assertEqual((copy['right_thumbnail_mode'], copy['left_thumbnail_mode']), (0, 1))
        self.assertEqual(s.read_json(path, {}), original)
        flag.unlink()
        self.assertEqual(s.read_json(s.sync_sources([])[rel], {}), original)

    def test_new_snap_refreshes_the_cartridge(self):
        db = s.SYSTEMS['NES'][0]
        games = [dict(system='NES', label='game', selected=True)]
        before = themes.sources(s, games)
        dest = s.ROOT / 'thumbnails' / db / 'Named_Snaps' / 'game.png'
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b'screenshot')
        self.assertNotEqual(before, themes.sources(s, games))

    def test_preflight_does_not_depend_on_container_tmpfs(self):
        with patch.object(tempfile, 'tempdir', str(s.STATE / 'no-system-temp')):
            themes.install(s, self.dav, [(self.icon, b'icon')])
        self.assertEqual(self.dav.data[self.icon], b'icon')
        self.assertFalse(list(s.STATE.glob('.xmb-*')))

    def test_portrait_labels_and_custom_geometry(self):
        shell = Image.new('RGBA', (976, 896), 'navy')
        nes = (382, 92, 364, 570)
        self.assertEqual(fit_window(shell, nes, 'stretch-width', 1536/2100)[2:], (416, 570))
        self.assertEqual(fit_window(shell, nes, 'contain', .72), nes)
        self.assertEqual(fit_window(shell, nes, 'stretch-width', 1.5), nes)
        for ratio in (512/601, 512/801, 2/3):
            result = fit_window(shell, (248, 322, 480, 472), 'extend-top', ratio)
            self.assertEqual(result, (248, 308, 480, 486))

    def card_pair(self, **overrides):
        base = archive([('labels.json', json.dumps({'DOS': [16, 20, 86, 64]})),
                        ('shells/DOS.png', png(size=(128, 112)))])
        digest = hashlib.sha256(base).hexdigest()
        style = dict(accent='#ff2020', edge='#440000', radius=5, shadows=False)
        doc = dict(schema=1, pack=digest, systems={'DOS': dict(fit='contain')},
                   style=style, layout=DEFAULT_LAYOUT)
        doc.update(overrides)
        recipe = archive([('cards.json', json.dumps(doc))])
        row = dict(catalog.BUILTIN[0], id='custom', pack=digest,
                   cards=hashlib.sha256(recipe).hexdigest())
        return row, base, recipe

    def test_projection_is_supplied_by_data_for_any_name_and_size(self):
        system = dict(fit='contain', inverse=[1, 0, -8, 0, 1, 0, 0, 0])
        row, base, recipe = self.card_pair(systems={'DOS': system})
        doc = zipfile.ZipFile(io.BytesIO(recipe)).read('cards.json')
        mask = io.BytesIO()
        Image.new('L', (128, 112), 255).save(mask, 'PNG')
        plate = io.BytesIO()
        Image.new('RGBA', (128, 112), 'red').save(plate, 'PNG')
        layers = archive([('cards.json', doc), ('mask/DOS.png', mask.getvalue()),
                          ('body/DOS.png', plate.getvalue())])
        source = s.ROOT / 'box.png'
        source.write_bytes(png('lime', size=(86, 64)))
        with zipfile.ZipFile(io.BytesIO(base)) as pack, zipfile.ZipFile(io.BytesIO(layers)) as cards:
            flat = CardEngine(pack).thumbnail('DOS', 'test', source)
            engine = CardEngine(pack, cards)
            self.assertFalse(engine.style['shadows'])
            tilted = engine.thumbnail('DOS', 'test', source)
            self.assertEqual(flat.getpixel((17, 48)), (0, 255, 0, 255))
            self.assertEqual(tilted.getpixel((17, 48)), (0, 0, 128, 255))
            self.assertEqual(tilted.getpixel((25, 48)), (0, 255, 0, 255))
        self.assertEqual(source.read_bytes(), png('lime', size=(86, 64)))

    def test_untrusted_or_unpaired_card_data_never_installs(self):
        for kwargs in [dict(schema=9), dict(pack='a'*64), dict(layout={}), dict(style={}),
                       dict(systems={'DOS': {'fit': 'unknown'}}),
                       dict(systems={'DOS': {'fit': 'contain', 'inverse': [1]*8}})]:
            row, base, recipe = self.card_pair(**kwargs)
            with self.subTest(kwargs=kwargs), zipfile.ZipFile(io.BytesIO(base)) as pack:
                with patch.object(themes.urllib.request, 'urlopen', return_value=io.BytesIO(recipe)):
                    with self.assertRaises(ValueError), themes.compositor(s, row, pack):
                        pass
        row, base, raw = self.card_pair()
        with zipfile.ZipFile(io.BytesIO(raw)) as cards:
            bad = archive([('cards.json', cards.read('cards.json')), ('unsafe.py', b'')])
        with zipfile.ZipFile(io.BytesIO(base)) as pack, zipfile.ZipFile(io.BytesIO(bad)) as cards:
            with self.assertRaises(ValueError):
                CardEngine(pack, cards)
        self.assertFalse(self.dav.writes)

    def test_offline_card_download_and_cached_queue(self):
        row, base, recipe = self.card_pair()
        store = s.STATE / 'theme-store'
        cards = store / 'catalog' / 'cards' / (row['cards'] + '.zip')
        cards.parent.mkdir(parents=True)
        cards.write_bytes(recipe)
        (store / 'catalog.json').write_text('{}')
        local = store / f"custom-{row['release']}.zip"
        local.write_bytes(base)
        with patch.object(themes.urllib.request, 'urlopen', side_effect=AssertionError('network')):
            with themes.archive(s, row, True) as pack, themes.compositor(s, row, pack) as engine:
                self.assertEqual(engine.systems, {'DOS'})
            cards.unlink()
            local.unlink()
            with themes.archive(s, row, False) as pack, themes.compositor(s, row, pack):
                pass
            with self.assertRaises(FileNotFoundError):
                themes.archive(s, dict(row, cards='1'*64), True, kind='cards')
        cached = s.STATE / 'theme-packs' / (row['cards'] + '.zip')
        cached.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            themes.archive(s, row, True, kind='cards')

    def test_ready_files_sync_verbatim_and_only_when_changed(self):
        row, _, _ = self.card_pair()
        games = [dict(system='DOS', label='game', selected=True)]
        state = s.STATE / 'theme-art.json'
        root = themes.folder(row)
        self.dav.data[self.path] = profiles.update(self.dav.data[self.path], dict(
            thumbnails_directory=themes.ROOT + root + '/thumbnails'))
        old = dict(row)
        del old['cards']
        s.atomic_json(state, dict(theme=old, files={'DOS/game.png': [None]*3 + ['old']}, carousel=True))
        themes.sync_art(s, self.dav, games)
        self.assertFalse(self.dav.writes)
        s.atomic_json(s.STATE / 'theme-index-v2.json', dict(themes=[old], cards={row['pack']: row['cards']}))
        dest = s.STATE / 'theme-ready' / row['cards'] / 'thumbnails' / 'DOS'
        for kind in themes.KINDS:
            (dest / kind).mkdir(parents=True)
            (dest / kind / 'game.png').write_bytes(png('lime'))
        with patch.object(themes, 'package', side_effect=AssertionError('no base needed')):
            themes.sync_art(s, self.dav, games)
            self.assertEqual(s.read_json(state, {})['theme'], row)
            self.assertEqual(len(self.dav.writes), 3)
            themes.sync_art(s, self.dav, games)
            self.assertEqual(len(self.dav.writes), 3)
            (dest / 'Named_Boxarts' / 'game.png').write_bytes(png('red'))
            themes.sync_art(s, self.dav, games)
            self.assertEqual(len(self.dav.writes), 4)
            self.assertEqual(self.dav.data[root + '/thumbnails/DOS/Named_Boxarts/game.png'], png('red'))
            (dest / 'Named_Boxarts' / 'game.png').unlink()
            with self.assertRaises(ValueError):
                themes.sync_art(s, self.dav, games)
            self.assertEqual(len(self.dav.writes), 4)

    def test_card_stamp_has_no_theme_name_or_camera_dependency(self):
        games = [dict(system='DOS', label='test', selected=True)]
        row, _, _ = self.card_pair()
        old = themes.sources(s, games, row)
        self.assertEqual(old, themes.sources(s, games, dict(row, id='renamed')))
        self.assertNotEqual(old, themes.sources(s, games, dict(row, cards='a'*64)))

    def test_older_index_cannot_flatten_a_pinned_installation(self):
        row = catalog.find(s, 'night-air')
        saved = dict(theme=dict(row, cards='b'*64), carousel=True, files={})
        s.atomic_json(s.STATE / 'theme-art.json', saved)
        with self.assertRaises(ValueError):
            self.send(self.start)
        with self.assertRaises(ValueError):
            self.send(self.start, op='theme-queue')
        self.assertFalse(themes.pending(s))
        self.assertFalse(self.dav.writes)
        self.assertEqual(s.read_json(s.STATE / 'theme-art.json', {}), saved)

    def test_platform_art_is_available_offline(self):
        sheet = (s.APP / 'platforms.css').read_text('utf-8')
        self.assertEqual(len(themes.PLATFORM_ICONS), 107)
        self.assertEqual(len(themes.SHELLS), 5)
        for db in catalog.DEFAULTS['platforms']:
            self.assertIn(f'data-platform="{db}"', sheet)
        for db, *_ in s.SYSTEMS.values():
            self.assertIn(db, themes.SHELLS)
        self.assertIn('png/Nintendo - Game Boy Advance.png', themes.PLATFORM_ICONS)
        self.assertIn('png/Sega - Dreamcast.png', themes.PLATFORM_ICONS)
        self.assertIn('png/Sony - PlayStation Portable.png', themes.PLATFORM_ICONS)

    def test_cover_badge_ratios_match_bundled_artwork(self):
        sheet = (s.APP / 'platforms.css').read_text('utf-8')
        entries = re.findall(r'data-platform="([^"]+)"[^\n]*?--mark-ratio:(\d+)/(\d+);'
                             r'background-image:url\(data:image/png;base64,([^)]+)\)', sheet)
        self.assertCountEqual([e[0] for e in entries], catalog.DEFAULTS['platforms'])
        for name, width, height, data in entries:
            with self.subTest(platform=name):
                with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as image:
                    self.assertEqual(image.size, (int(width), int(height)))

    def test_new_platform_without_shell_preserves_its_art(self):
        info = ('Nintendo - Game Boy', 'gambatte', 'Game Boy', {'.gb'})
        row = dict(system='GB', label='sample', selected=True)
        with patch.dict(s.SYSTEMS, {'GB': info}):
            path = themes.picture_paths(s, info[0], 'sample.png')[-1]
            path.parent.mkdir(parents=True)
            Image.new('RGB', (160, 144), 'navy').save(path)
            images = list(themes.images(s, CardEngine(None), 'test', [row], catalog.BUILTIN[0]))
            self.assertEqual(len(images), 3)
            self.assertIn('/Nintendo - Game Boy/', images[0][0])

    def test_english_catalog_localizes_only_known_ids(self):
        self.assertEqual(catalog.BUILTIN[0]['name'], 'Ночной эфир')
        item = dict(id='test', name='Forest', style='Nature')
        self.assertEqual(catalog.localized(item), item)
