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

    def test_cover_and_personal_banner_remain_editable(self):
        path = s.catalog()[0]['path']
        plain = self.art('card', path=path)
        self.assertIsNone(self.art('hero', path=path))
        cover, _, _, banner = library_v2.art_paths(s, s.catalog()[0])
        data = BytesIO()
        Image.new('RGB', (110, 150), '#c86829').save(data, 'PNG')
        self.file(cover, data.getvalue())
        self.file(banner, data.getvalue())
        custom = self.art('card', path=path)
        self.assertNotEqual(custom, plain)
        self.assertNotEqual(custom, data.getvalue())
        self.assertEqual(self.art('hero', path=path), data.getvalue())
        self.assertEqual(custom, self.art('card', path=path, theme='night-air'))
        self.assertIsNone(self.art('banner', system='../menu'))
