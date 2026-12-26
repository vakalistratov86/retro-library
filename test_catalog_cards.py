"""Local XMB catalogs, pinned card archives and backwards-compatible schema 2."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import theme_catalog as catalog


class CardCatalogTests(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(tempfile.TemporaryDirectory())
        self.s = SimpleNamespace(
            STATE=Path(state), now=lambda: 'today', event=Mock(),
            digest=lambda p: hashlib.sha256(p.read_bytes()).hexdigest(),
            read_json=lambda p, default: json.loads(p.read_bytes()) if p.is_file() else default,
            atomic_json=lambda p, obj: p.write_text(json.dumps(obj), encoding='utf-8'))
        self.network = self.enterContext(patch.object(catalog.urllib.request, 'urlopen',
                                                     side_effect=AssertionError('unexpected network request')))
        self.store = self.s.STATE / 'theme-store'
        self.marker = self.store / 'catalog.json'
        image = io.BytesIO()
        Image.new('RGB', (160, 90), 'navy').save(image, 'PNG')
        self.png = image.getvalue()
        digest = hashlib.sha256(self.png).hexdigest()
        self.row = dict(catalog.BUILTIN[0], id='ocean', name='Ocean', preview=digest, pack='a'*64)
        self.doc = dict(schema=2, themes=[self.row], cards={'a'*64: 'b'*64}, wallpapers={'a'*64: 'c'*64})
        self.preview = self.store / 'catalog' / 'ocean' / f'preview-{digest}.png'
        self.preview.parent.mkdir(parents=True)

    def tearDown(self):
        self.network.assert_not_called()

    def refresh(self):
        self.marker.write_text(json.dumps(self.doc), encoding='utf-8')
        catalog.refresh(self.s)
        return catalog.public(self.s)

    def test_local_preview_pinning_and_version_change(self):
        self.preview.write_bytes(self.png)
        index = self.refresh()
        self.assertEqual(catalog.local_store(self.s), self.store)
        self.assertFalse(index['error'])
        self.assertNotIn('cards', index)
        pinned = catalog.find(self.s, 'ocean')
        self.assertEqual(pinned, dict(self.row, cards='b'*64, wallpapers='c'*64))
        self.assertEqual(catalog.asset(self.s, pinned, 'preview').read_bytes(), self.png)
        self.preview.unlink()
        self.doc['cards'][self.row['pack']] = 'd'*64
        updated = self.refresh()
        self.assertNotEqual(updated['themes'][0]['version'], index['themes'][0]['version'])
        self.assertEqual(catalog.find(self.s, 'ocean')['cards'], 'd'*64)
        self.assertEqual(pinned['cards'], 'b'*64)
        catalog.validate_selection(pinned)
        self.s.event.assert_not_called()  # The verified preview cache still works.

    def test_invalid_archive_maps_and_queued_items(self):
        for invalid in (None, [], {'d'*64: 'e'*64}, {'a'*64: 'A'*64}, {'a'*64: 'a'*64},
                        {'a'*64: 'c'*64}, {'a'*64: '../unsafe'}, {'a'*64: 42}):
            with self.subTest(mapping=invalid), self.assertRaises(ValueError):
                catalog.validate(dict(self.doc, cards=invalid))
        for invalid in (None, [], {}, 'a'*64, 'c'*64, '../file.zip', 'https://example.invalid'):
            with self.subTest(pinned=invalid), self.assertRaises(ValueError):
                catalog.validate_selection(dict(self.row, cards=invalid, wallpapers='c'*64))
        with self.assertRaises(ValueError):
            catalog.validate(dict(schema=2, themes=[dict(self.row, cards='b'*64)]))

    def test_invalid_store_keeps_previous_index_without_network_fallback(self):
        original = self.refresh()
        self.assertTrue(self.s.event.called)  # Missing preview does not hide the index.
        with self.assertRaises(FileNotFoundError):
            catalog.asset(self.s, self.row, 'preview')
        self.preview.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            catalog.asset(self.s, self.row, 'preview')
        for broken in (b'{', b' ' * (512 * 1024 + 1)):
            self.marker.write_bytes(broken)
            catalog.refresh(self.s)
            index = catalog.public(self.s)
            self.assertTrue(index['error'])
            self.assertEqual(index['themes'], original['themes'])

    def test_legacy_and_online_catalog_without_marker(self):
        self.assertIsNone(catalog.local_store(self.s))
        with patch.object(catalog, 'fetch', side_effect=[json.dumps(self.doc).encode(), self.png]) as fetch:
            catalog.refresh(self.s)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(catalog.find(self.s, 'ocean')['cards'], 'b'*64)
        old = dict(themes=[self.row])
        self.s.atomic_json(self.s.STATE / 'theme-index-v2.json', old)
        self.assertEqual(catalog.find(self.s, 'ocean'), self.row)
        catalog.validate_selection(self.row)

    def test_explicit_offline_without_store_never_fetches(self):
        with patch.dict(catalog.os.environ, THEME_CATALOG_ONLINE='false'):
            catalog.refresh(self.s)
            self.assertEqual(catalog.local_store(self.s), self.store)
            with self.assertRaises(FileNotFoundError):
                catalog.asset(self.s, self.row, 'preview')
            self.s.event.assert_not_called()
            self.preview.write_bytes(self.png)
            self.assertFalse(self.refresh()['error'])

    def test_store_rejects_traversal_and_oversize(self):
        self.marker.write_bytes(b'1234')
        self.assertEqual(catalog.read_local(self.store, 'catalog.json', 4), b'1234')
        with self.assertRaises(ValueError):
            catalog.read_local(self.store, 'catalog.json', 3)
        for path in ('../outside', '/root', 'C:/root', r'catalog\escape', 'catalog/../outside',
                     'catalog//ocean', 'catalog/./ocean', 'catalog', 'http://example.invalid'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                catalog.read_local(self.store, path, 4)

    def test_linked_markers_and_previews_fail_closed(self):
        outside = self.s.STATE / 'outside'
        outside.write_bytes(self.png)
        try:
            self.marker.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f'Symlinks unavailable: {exc}')
        catalog.refresh(self.s)
        self.assertTrue(catalog.public(self.s)['error'])
        self.marker.unlink()
        self.preview.symlink_to(outside)
        self.refresh()
        with self.assertRaises(ValueError):
            catalog.asset(self.s, self.row, 'preview')


if __name__ == '__main__':
    unittest.main()
