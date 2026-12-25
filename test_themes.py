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

import cartridges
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
        pages = [themes.carousel(shell, frames, 'neon-sunset', n) for n in range(3)]
        self.assertEqual(pages[0].size, (1000, 1152))
        self.assertEqual(pages[0].getpixel((273, 939)), (0, 0, 255, 255))
        self.assertEqual(pages[0].getpixel((727, 939)), (255, 0, 0, 255))
        self.assertEqual(pages[1].getpixel((500, 780)), (255, 0, 0, 255))
        self.assertEqual(pages[2].getpixel((500, 780)), (0, 0, 255, 255))
        self.assertIs(themes.carousel(shell, [None]*3, 'night-air', 0), shell)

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
        fitted = themes.fit_window(shell, 'NES', nes, 1536 / 2100)
        self.assertEqual(fitted[2:], (416, 570))
        custom = (22, 44, 160, 280)
        self.assertEqual(themes.fit_window(shell, 'NES', custom, .72), custom)
        self.assertEqual(themes.fit_window(shell, 'NES', nes, 1.5), nes)
        for ratio in (512/601, 512/801, 2/3):
            x, y, w, h = themes.fit_window(shell, 'DOS', (248, 322, 480, 472), ratio)
            self.assertEqual((x, y, w, h), (248, 308, 480, 486))
            cover = Image.new('RGBA', (round(h*ratio), h), 'lime')
            label = themes.dos_label(cover, (w, h), 'sakura')
            self.assertEqual(label.getpixel((4, 4)), (169, 38, 59, 255))
            self.assertEqual(label.crop((w-cover.width, 0, w, h)).tobytes(), cover.tobytes())

    def test_default_label_stamps_keep_square_discs(self):
        games = [dict(system=k, label='test', selected=True) for k in s.SYSTEMS]
        stamps = themes.sources(s, games)
        for system, (db, *_) in s.SYSTEMS.items():
            values = stamps[db + '/test.png']
            if system == 'PlayStation':
                self.assertEqual(values, [None]*3)
            else:
                self.assertEqual(values[-1], 'fitted-label-v1')

    def render_cover(self, system, window, key='after-credits', size=(976, 896)):
        db = s.SYSTEMS[system][0]
        data = archive([('shells/' + db + '.png', png('navy', size)),
                        ('labels.json', json.dumps({db: window}))])
        with zipfile.ZipFile(io.BytesIO(data)) as pack:
            return themes.thumbnail(pack, dict(system=system), db, s.ROOT / 'cover.png', key)

    def test_after_credits_projects_fitted_covers_with_media_depth(self):
        cover = png('lime', (64, 90))
        (s.ROOT / 'cover.png').write_bytes(cover)
        windows = {'NES': (382, 92, 364, 570), 'SNES': (224, 170, 528, 296),
                   'Mega Drive': (198, 178, 580, 452), 'PlayStation': (152, 74, 736, 736),
                   'DOS': (248, 322, 480, 472)}
        rims = {}
        for system, window in windows.items():
            with self.subTest(system=system):
                image = self.render_cover(system, window)
                self.assertEqual((image.mode, image.size), ('RGBA', (976, 896)))
                self.assertEqual(image.getpixel((0, 0))[3], 0)
                self.assertEqual(image.getpixel((500, 350)), (0, 255, 0, 255))
                # The same cover, including the fitted portrait window, must turn with the front.
                flat = self.render_cover(system, window, 'night-air')
                original = flat.copy()
                expected = cartridges.render(flat, system, angle=25)
                self.assertEqual(image, expected)
                self.assertEqual(flat, original)
                # The opaque side continues beyond the blue front, excluding the shadow.
                row = [image.getpixel((x, 448)) for x in range(image.width)]
                front = max(x for x, pixel in enumerate(row) if pixel == (0, 0, 128, 255))
                edge = max(x for x, pixel in enumerate(row) if pixel[3] == 255)
                rims[system] = edge - front
                self.assertGreater(rims[system], 3 if system in ('DOS', 'PlayStation') else 12)
        self.assertEqual(sorted(rims, key=rims.get)[:2], ['DOS', 'PlayStation'])
        self.assertEqual((s.ROOT / 'cover.png').read_bytes(), cover)

    def test_thin_media_keep_physical_depth_and_straight_edges(self):
        for system, width, thickness in [('DOS', 90, 3.3), ('PlayStation', 142, 10.4)]:
            with self.subTest(system=system):
                xs = [x for x, _ in cartridges.SHAPES[system]]
                self.assertEqual(cartridges.DEPTH[system], round((max(xs)-min(xs))*thickness/width))
                solid, _, _ = cartridges.model(system, 25)
                # Stray cartridge grip cuts must not extend beyond the rim.
                body = solid.getchannel('A').point(lambda v: 255 if v >= 220 else 0)
                right = body.crop((0, 448, body.width, 449)).getbbox()[2]
                self.assertEqual(body.crop((0, 250, body.width, 330)).getbbox()[2], right)

    def test_near_right_side_is_larger_than_the_far_left(self):
        # These columns cross both full-height shoulders, inside the outline
        # and clear of any stepped edges. Measure only the front, not its shadow.
        for system, left, right in [('NES', 251, 685), ('SNES', 90, 837), ('Mega Drive', 178, 792),
                                    ('PlayStation', 170, 780), ('DOS', 235, 735)]:
            with self.subTest(system=system):
                _, mask, _ = cartridges.model(system, 25)

                def span(x):
                    column = mask.crop((x, 0, x+1, mask.height))
                    return sum(v >= 128 for v in column.get_flattened_data())

                self.assertGreater(span(left), 500)
                self.assertGreater(span(right), span(left) * 1.08)
                self.assertLess(span(right), span(left) * 1.2)

                # With a level camera, both edges must converge towards the left.
                if system in ('NES', 'PlayStation', 'DOS'):
                    x1, x2 = (196, 754) if system == 'NES' else (left, right)
                    face = mask.point(lambda v: 255 if v >= 128 else 0)
                    far = face.crop((x1, 0, x1+1, mask.height)).getbbox()
                    near = face.crop((x2, 0, x2+1, mask.height)).getbbox()
                    self.assertGreater(far[1], near[1])
                    self.assertLess(far[3], near[3])
                    if system == 'NES':
                        self.assertGreater(near[3]-near[1], (far[3]-far[1]) * 1.18)

    def test_other_themes_and_custom_shells_stay_flat(self):
        (s.ROOT / 'cover.png').write_bytes(png('lime'))
        nes = (382, 92, 364, 570)
        for system, window, key, size in [
                ('NES', nes, 'sakura', (976, 896)),
                ('NES', nes, 'after-credits', (800, 700)),
                ('NES', (80, 90, 190, 280), 'after-credits', (976, 896)),
                ('PlayStation', (152, 74, 736, 736), 'night-air', (976, 896)),
                ('DOS', (248, 322, 480, 472), 'sakura', (976, 896)),
                ('PlayStation', (152, 74, 736, 736), 'after-credits', (960, 896)),
                ('DOS', (248, 322, 456, 472), 'after-credits', (976, 896))]:
            with self.subTest(system=system, window=window, key=key, size=size):
                image = self.render_cover(system, window, key, size)
                x, y, w, h = window
                self.assertEqual(image.size, size)
                self.assertEqual(image.getpixel((0, 0)), (0, 0, 128, 255))
                self.assertEqual(image.getpixel((x+w//2, y+h//2)), (0, 255, 0, 255))

    def test_angle_refresh_only_changes_outdated_after_credits_media(self):
        games = [dict(system=k, label='game', selected=True) for k in s.SYSTEMS]
        old = themes.sources(s, games)
        new = themes.sources(s, games, 'after-credits')
        self.assertEqual(old, themes.sources(s, games, 'sakura'))
        v181 = {name: stamps.copy() for name, stamps in old.items()}
        for system in ('NES', 'SNES', 'Mega Drive'):
            v181[s.SYSTEMS[system][0] + '/game.png'].append('perspective-25-v1')
        row = catalog.find(s, 'after-credits')
        state = s.STATE / 'theme-art.json'
        folder = themes.ROOT + themes.folder(row) + '/thumbnails'
        self.dav.data[self.path] = profiles.update(self.dav.data[self.path], dict(thumbnails_directory=folder))
        for stamps, changed in [(old, list(s.SYSTEMS)), (v181, ['PlayStation', 'DOS'])]:
            with self.subTest(changed=changed):
                s.atomic_json(state, dict(theme=row, files=stamps, carousel=True))
                with patch.object(themes, 'package'), patch.object(themes, 'images', return_value=[]) as render:
                    themes.sync_art(s, self.dav, games)
                    self.assertEqual(s.read_json(state, {})['files'], new)
                    themes.sync_art(s, self.dav, games)
                render.assert_called_once()
                self.assertCountEqual([g['system'] for g in render.call_args.args[3]], changed)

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
            images = list(themes.images(s, None, 'test', [row], catalog.BUILTIN[0]))
            self.assertEqual(len(images), 3)
            self.assertIn('/Nintendo - Game Boy/', images[0][0])

    def test_english_catalog_localizes_only_known_ids(self):
        self.assertEqual(catalog.BUILTIN[0]['name'], 'Ночной эфир')
        item = dict(id='test', name='Forest', style='Nature')
        self.assertEqual(catalog.localized(item), item)
