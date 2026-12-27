"""The web library owns its presentation, even with no XMB packs installed."""
import hashlib
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

import library_v2
import service as s
import test_service


class WebArtworkTests(TestCase):
    file = test_service.ServiceTest.file
    tearDown = test_service.ServiceTest.tearDown

    def setUp(self):
        test_service.ServiceTest.setUp(self)
        for system, suffix in [('NES', '.nes'), ('SNES', '.smc'), ('DOS', '.dosz'),
                               ('Mega Drive', '.gen'), ('PlayStation', '.iso')]:
            name = system + suffix
            self.file('downloads/Library/' + system + '/' + name)
            s.add_playlist_entry(system, name)

    @staticmethod
    def art(kind, **query):
        return library_v2.art(s, kind, {k: [v] for k, v in query.items()})

    def test_cards_do_not_rescan_roms_and_follow_playlist_changes(self):
        game = s.catalog()[0]
        playlist = s.ROOT / 'playlists' / (s.SYSTEMS[game['system']][0] + '.lpl')
        data = s.read_json(playlist, {})
        with patch.object(s, 'catalog', side_effect=AssertionError('unexpected full catalog scan')):
            self.assertEqual(library_v2.playlist_entry(s, game['path'])[1], game['label'])
            original = self.art('card', path=game['path'])
            self.assertEqual(original, self.art('card', path=game['path']))
            data['items'][0]['label'] = 'Renamed game'
            s.atomic_json(playlist, data)
            self.assertNotEqual(original, self.art('card', path=game['path']))
            s.atomic_json(playlist, {'items': []})
            with self.assertRaisesRegex(ValueError, 'Игра не найдена'):
                self.art('card', path=game['path'])

    def test_snapshot_matches_catalog_including_missing_and_empty_files(self):
        games = s.catalog()
        (s.ROOT / games[0]['path']).write_bytes(b'')
        (s.ROOT / games[1]['path']).unlink()
        self.assertEqual(s.catalog(s.inventory()), s.catalog())

    def test_xmb_switch_and_reset_do_not_restyle_the_library(self):
        def web_signature():
            snap = s.state_snapshot()
            frames = [self.art('banner', system=name) for name in ('menu', *s.SYSTEMS)]
            cards = [self.art('card', path=g['path']) for g in snap['games']]
            self.assertEqual(len(set(frames)), 6)
            self.assertEqual(len(set(cards)), 5)
            self.assertTrue(all(b.startswith(b'\x89PNG') for b in frames + cards))
            return (snap['web_art_version'], [g['art_version'] for g in snap['games']],
                    [hashlib.sha256(b).hexdigest() for b in frames + cards])

        saved = s.STATE / 'theme-art.json'
        with patch.object(s.themes, 'archive', side_effect=AssertionError('XMB dependency')):
            start = web_signature()
            for row in s.theme_catalog.BUILTIN:
                s.atomic_json(saved, {'theme': row, 'carousel': True, 'files': {}})
                self.assertEqual(s.state_snapshot()['theme_id'], row['id'])
                self.assertEqual(start, web_signature())
            saved.unlink()
            self.assertEqual(start, web_signature())
        self.assertFalse((s.STATE / 'theme-packs').exists())
        self.assertEqual(len(list((s.STATE / 'card-cache').glob('*.png'))), 5)

    def test_cover_remains_editable_but_legacy_poster_is_ignored(self):
        path = s.catalog()[0]['path']
        plain = self.art('card', path=path)
        self.assertIsNone(self.art('hero', path=path))
        game = s.catalog()[0]
        cover, _, _ = library_v2.art_paths(s, game)
        banner = cover.replace('Named_Boxarts', 'Named_Banners')
        scene = self.art('banner', system=game['system'])
        data = BytesIO()
        Image.new('RGB', (110, 150), '#c86829').save(data, 'PNG')
        self.file(cover, data.getvalue())
        custom = self.art('card', path=path)
        self.assertNotEqual(custom, plain)
        self.assertNotEqual(custom, data.getvalue())
        previous = s.state_snapshot()['games'][0]
        self.file(banner, data.getvalue())
        current = s.state_snapshot()['games'][0]
        self.assertEqual(previous['art_version'], current['art_version'])
        self.assertNotIn('banner', current)
        self.assertIsNone(self.art('hero', path=path))
        self.assertEqual(self.art('banner', system=game['system'], path=path), scene)
        self.assertEqual(self.art('card', path=path), custom)
        self.assertEqual(custom, self.art('card', path=path, theme='night-air'))
        self.assertIsNone(self.art('banner', system='../menu'))

    def test_poster_upload_is_no_longer_supported(self):
        with self.assertRaisesRegex(ValueError, 'Неизвестный тип файла'):
            s.Handler.upload(None, dict(kind=['banner'], name=['test.png'], system=['NES'], label=['NES']), 32)
