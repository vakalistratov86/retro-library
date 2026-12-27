import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zipfile
import zlib

import metadata as m


class MetadataTests(unittest.TestCase):
    def test_reviewed_description_is_bilingual_platform_specific_and_non_destructive(self):
        old = {'state': 'ready', 'title': 'RoboCop 3 (USA)', 'developer': 'Ocean Software',
               'description': {'language': 'en', 'text': 'Computer release'},
               'translations': {'ru': {'description': {'text': 'Другая платформа'}}}}
        game = {'system': 'NES', 'label': 'RoboCop 3 (USA) [RUS]', 'metadata': old}
        before = json.dumps(old)
        record = m.with_translations(m.card_record(game))
        self.assertEqual(record['developer'], 'Probe Software')
        self.assertEqual(record['region'], 'USA')
        for language in ('ru', 'en'):
            text = record['translations'][language]['description']
            self.assertEqual(text['language'], language)
            self.assertGreater(len(text['text']), len(text['summary']))
            self.assertTrue(text['url'].endswith('.pdf'))
        self.assertEqual(json.dumps(game['metadata']), before)
        self.assertEqual(m.card_record(dict(game, system='DOS')), old)
        self.assertEqual(m.card_record(dict(game, metadata=dict(old, manual=True)))['developer'], old['developer'])

    @staticmethod
    def claim(value, platform=None, rank='normal'):
        result = {'rank': rank, 'mainsnak': {'snaktype': 'value', 'datavalue': {'value': value}}}
        if platform:
            result['qualifiers'] = {'P400': [{'datavalue': {'value': {'id': platform}}}]}
        return result

    def test_wikidata_fills_four_fields_and_resolves_labels(self):
        claims = {prop: [self.claim({'id': 'Q2'})] for prop in ('P136', 'P178', 'P123')}
        claims['P577'] = [self.claim({'time': '+2000-00-00T00:00:00Z', 'precision': 9})]
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            responses = [json.dumps({'entities': {'Q1': {'claims': claims}}}).encode(), json.dumps({'entities': {'Q2': {'labels': {'en': {'value': 'Example'}}}}}).encode()]
            with patch.object(provider, 'fetch', side_effect=responses) as fetch:
                facts, source = provider.facts({'wikidata_id': 'Q1'}, 'PlayStation')
            self.assertEqual(facts, dict(year='2000', genre='Example', developer='Example', publisher='Example'))
            self.assertEqual(source, 'https://www.wikidata.org/wiki/Q1')
            self.assertEqual(fetch.call_count, 2)

    def test_platform_specific_claims_and_deprecated_values(self):
        claims = {'P178': [self.claim({'id': 'Q1'}), self.claim({'id': 'Q2'}, 'Q10677'), self.claim({'id': 'Q3'}, 'Q1406', 'preferred'), self.claim({'id': 'Q4'}, 'Q10677', 'deprecated')]}
        self.assertEqual(m.claim_values(claims, 'P178', 'PlayStation'), [{'id': 'Q2'}])
        self.assertEqual(m.claim_values(claims, 'P178', 'NES'), [{'id': 'Q1'}])

    def test_fallback_preserves_existing_values_and_tracks_sources(self):
        record = {'year': '1999', 'genre': 'Action', 'sources': []}
        m.merge_facts(record, {'year': '2000', 'genre': 'Racing', 'developer': 'Studio', 'publisher': 'Company'}, 'https://www.wikidata.org/wiki/Q1')
        self.assertEqual(record['year'], '1999')
        self.assertEqual(record['genre'], 'Action')
        self.assertEqual(record['developer'], 'Studio')
        self.assertEqual(set(record['field_sources']), {'developer', 'publisher'})
        self.assertEqual(len(record['sources']), 1)
        m.merge_facts(record, {}, None)
        self.assertEqual(record['publisher'], 'Company')

    def test_migration_runs_once_even_if_provider_has_missing_fields(self):
        record = {'state': 'ready', 'canonical_applied': True}
        self.assertTrue(m.needs_enrichment(record))
        record['metadata_version'] = m.METADATA_VERSION
        self.assertFalse(m.needs_enrichment(record))
        self.assertTrue(m.needs_enrichment({'state': 'needs_review'}))
        self.assertFalse(m.needs_enrichment({'state': 'needs_review', 'metadata_version': m.METADATA_VERSION}))

    def test_retry_schedule_is_persistent_bounded_and_stops_when_complete(self):
        record = {'canonical_applied': True, 'year': '2000'}
        with patch.object(m.time, 'time', return_value=1000):
            m.schedule_metadata(record)
            self.assertEqual(record['state'], 'partial')
            self.assertEqual(record['missing_fields'], ['genre', 'developer', 'publisher'])
            self.assertEqual(record['next_retry'], 1000 + 7 * 86400)
            self.assertFalse(m.needs_enrichment(record))
            for _ in range(20):
                m.schedule_metadata(record, failed=True)
            self.assertEqual(record['next_retry'], 1000 + 86400)
        with patch.object(m.time, 'time', return_value=1000 + 86400):
            self.assertTrue(m.needs_enrichment(record))
        record.update(genre='Action', developer='Studio', publisher='Publisher')
        m.schedule_metadata(record)
        self.assertEqual(record['state'], 'ready')
        self.assertIsNone(record['next_retry'])
        self.assertFalse(m.needs_enrichment(record))

    def test_page_detection_accepts_genre_wording_but_rejects_series(self):
        page = {'title': 'Super Mario Bros.', 'extract': 'Super Mario Bros. is a 1985 platform game.', 'pageprops': {'wikibase-shortdesc': '1985 video game'}}
        self.assertTrue(m.Provider.is_game_page(page))
        page['title'] = 'Diablo (series)'
        self.assertFalse(m.Provider.is_game_page(page))
        page['title'] = 'Diablo'
        page['pageprops']['disambiguation'] = ''
        self.assertFalse(m.Provider.is_game_page(page))

    def test_wikipedia_outage_tries_next_language(self):
        data = {'query': {'pages': [{'title': 'Example', 'extract': 'A computer game.', 'pageprops': {'wikibase_item': 'Q1'}}]}}
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            with patch.object(provider, 'fetch', side_effect=[OSError('offline'), json.dumps(data).encode()]):
                self.assertEqual(provider.description('Example')['language'], 'en')

    def test_entity_search_requires_exact_title_unique_platform_match(self):
        hits = {'search': [{'id': 'Q1', 'label': 'Example'}, {'id': 'Q2', 'label': 'Example'}, {'id': 'Q3', 'label': 'Example II'}]}
        entities = {'Q1': {'claims': {'P400': [self.claim({'id': 'Q10677'})]}}, 'Q2': {'claims': {'P400': [self.claim({'id': 'Q1406'})]}}}
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            with patch.object(provider, 'fetch', return_value=json.dumps(hits).encode()), patch.object(provider, 'entities', return_value=entities) as fetch_entities:
                self.assertEqual(provider.identify('Example (USA)', 'PlayStation'), 'Q1')
                self.assertEqual(fetch_entities.call_args.args[0], ['Q1', 'Q2'])
                self.assertIsNone(provider.identify('Example', 'NES'))
                entities['Q2'] = entities['Q1']
                self.assertIsNone(provider.identify('Example', 'PlayStation'))

    def test_reviewed_corrections_are_scoped_to_title_and_platform(self):
        self.assertEqual(m.correction_for('Diablo (USA) [RUS]', 'PlayStation')['facts']['year'], '1998')
        self.assertFalse(m.correction_for('Diablo II', 'PlayStation'))
        self.assertFalse(m.correction_for('Diablo', 'DOS'))
        self.assertEqual(m.correction_for('Spear of Destiny - Ultimate Challenge', 'DOS')['facts']['developer'], 'FormGen')
        self.assertFalse(m.correction_for('Spear of Destiny', 'DOS'))

    def test_no_unlinked_or_malformed_entity_lookup(self):
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            with patch.object(provider, 'fetch') as fetch:
                for description in (None, {}, {'wikidata_id': '../Q1'}, {'wikidata_id': 'Q1|Q2'}):
                    self.assertEqual(provider.facts(description, 'NES'), ({}, None))
                fetch.assert_not_called()

    def test_description_keeps_entity_link(self):
        data = {'query': {'pages': [{'title': 'Example', 'extract': 'Example is a video game.', 'pageprops': {'wikibase_item': 'Q1'}}]}}
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            with patch.object(provider, 'fetch', return_value=json.dumps(data).encode()):
                self.assertEqual(provider.description('Example (USA)')['wikidata_id'], 'Q1')

    def test_dat_parser_handles_parentheses_and_crc(self):
        text = 'clrmamepro ( name "Example" )\ngame (\n comment "Adventure (USA)"\n genre "Action"\n rom ( crc ABCD1234 )\n)\n'
        self.assertEqual(m.parse_dat(text, 'genre'), [{'title': 'Adventure (USA)', 'genre': 'Action', 'crcs': ['ABCD1234']}])

    def test_matching_prefers_checksum_and_never_auto_accepts_fuzzy(self):
        index = {'records': [{'title': 'Adventure (USA)', 'crcs': ['ABCD1234'], 'genre': 'Action'}, {'title': 'Adventure II (USA)', 'crcs': []}]}
        record, kind, _ = m.Provider.choose(index, 'my_random_file', ['ABCD1234'])
        self.assertEqual((record['title'], kind), ('Adventure (USA)', 'crc32'))
        self.assertEqual(m.Provider.choose(index, 'Adventure 2 (RUS)')[0]['title'], 'Adventure II (USA)')
        record, kind, candidates = m.Provider.choose(index, 'Adventur')
        self.assertIsNone(record)
        self.assertTrue(candidates)
        with self.assertRaises(ValueError):
            m.Provider.choose(index, 'Adventure', chosen='made up title')

    def test_ines_header_and_single_rom_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            data = b'NES\x1a' + b'\x00' * 12 + b'ROM payload'
            rom = root / 'game.nes'
            rom.write_bytes(data)
            expected = f'{zlib.crc32(b"ROM payload"):08X}'
            self.assertIn(expected, m.rom_crcs(rom))
            archive = root / 'game.zip'
            with zipfile.ZipFile(archive, 'w') as f:
                f.writestr('game.nes', data)
            self.assertIn(expected, m.rom_crcs(archive))
            with zipfile.ZipFile(archive, 'a') as f:
                f.writestr('another.nes', data)
            self.assertEqual(m.rom_crcs(archive), [])

    def test_provider_rejects_arbitrary_hosts_and_plain_http(self):
        for url in ('http://raw.githubusercontent.com/libretro-thumbnails/a', 'https://127.0.0.1/', 'https://example.com/', 'https://raw.githubusercontent.com/other/repo/file', 'https://en.wikipedia.org:8443/w/api.php'):
            self.assertFalse(m.allowed_url(url))
        self.assertTrue(m.allowed_url('https://en.wikipedia.org/w/api.php?action=query'))

    def test_images_are_decoded_and_converted_to_png(self):
        from PIL import Image
        data = io.BytesIO()
        Image.new('RGB', (10, 12), 'blue').save(data, 'GIF')
        with tempfile.TemporaryDirectory() as folder:
            provider = m.Provider(folder)
            index = {'repo': 'Example', 'art': {'adventure': {'Named_Boxarts': ['Named_Boxarts/Adventure.png']}}}
            with patch.object(provider, 'fetch', return_value=data.getvalue()):
                image, url = provider.artwork(index, 'Adventure', 'Named_Boxarts')
            self.assertTrue(image.startswith(b'\x89PNG\r\n\x1a\n'))
            self.assertIn('/libretro-thumbnails/', url)


class MetadataLanguageTests(unittest.TestCase):
    """Worker tests use temporary JSON files and allow no unmocked requests."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = 'downloads/Library/NES/example.nes'
        self.file = root / 'metadata.json'

        def read(path, default):
            return json.loads(path.read_text('utf-8')) if path.is_file() else default

        def write(path, data):
            path.write_text(json.dumps(data), 'utf-8')

        service = SimpleNamespace(STATE=root, ROOT=root, SYSTEMS={'NES': ('Test',)},
            lock=threading.RLock(), read_json=read, atomic_json=write, now=lambda: 'now',
            wake=threading.Event(), event=lambda message: None,
            safe_path=lambda folder, path: folder / path,
            catalog=lambda: [dict(path=self.path, system='NES', label='Example',
                                  metadata=read(self.file, {}).get(self.path, {}))])
        self.worker = m.MetadataManager(service)
        guard = patch.object(self.worker.provider.opener, 'open',
                             side_effect=AssertionError('unexpected network request'))
        guard.start()
        self.addCleanup(guard.stop)

    @staticmethod
    def article(language, entity='Q1'):
        return {'title': 'Example' if language == 'ru' else 'Example (video game)',
                'pageprops': {'wikibase_item': entity},
                'extract': 'Example — компьютерная игра.' if language == 'ru' else 'Example is a video game.'}

    def response(self, url, **kwargs):
        req = urlsplit(url)
        query = parse_qs(req.query)
        if req.hostname == 'www.wikidata.org':
            self.assertEqual(query['props'], ['sitelinks'])
            self.assertEqual(query['ids'], ['Q1'])
            data = {'entities': {'Q1': {'sitelinks': {
                lang + 'wiki': {'title': self.article(lang)['title']} for lang in m.LANGUAGES}}}}
        else:
            self.assertIn(req.hostname, ('en.wikipedia.org', 'ru.wikipedia.org'))
            language = req.hostname[:2]
            if language == 'en':
                self.assertEqual(query['titles'], ['Example (video game)'])
            data = {'query': {'pages': [self.article(language)]}}
        return json.dumps(data).encode()

    def test_normal_lookup_retains_two_separately_attributed_excerpts(self):
        playlist = self.worker.s.ROOT / 'playlists' / 'Test.lpl'
        playlist.parent.mkdir()
        self.worker.s.atomic_json(playlist, {'items': [{'path': self.path, 'label': 'Example'}]})
        index = {'records': [dict(title='Example', crcs=[], genre='Action / Platform',
                                  releaseyear='1990', developer='Studio', publisher='Example Corp')],
                 'sources': [], 'warnings': []}
        provider = self.worker.provider
        with patch.object(provider, 'fetch', side_effect=self.response) as fetch, \
                patch.object(provider, 'index', return_value=index), \
                patch.object(provider, 'artwork', return_value=(None, None)):
            self.worker.process(self.path)
        self.assertEqual(fetch.call_count, 3)
        record = self.worker.s.catalog()[0]['metadata']
        self.assertEqual(record['description']['language'], 'ru')
        self.assertEqual(record['genre'], 'Action / Platform')
        self.assertEqual(record['translations']['ru']['genre'], 'Экшен / Платформер')
        for language in m.LANGUAGES:
            desc = record['translations'][language]['description']
            self.assertEqual(desc['text'], self.article(language)['extract'])
            self.assertEqual(desc['wikidata_id'], 'Q1')
            self.assertEqual(desc['license'], 'CC BY-SA 4.0')
            self.assertEqual(urlsplit(desc['url']).hostname, language + '.wikipedia.org')
        self.worker.complete_translations(record)  # No second lookup.

    def test_migration_preserves_existing_card_even_if_english_source_is_offline(self):
        old = dict(state='ready', metadata_version=3, canonical_applied=True,
                   title='Example', year='1990', developer='Studio', publisher='Company',
                   genre='Шутер от первого лица', artwork_sources={'Named_Boxarts': 'local'},
                   description=m.Provider.page_description(self.article('ru'), 'ru'))
        self.worker.save(self.path, old)
        with patch.object(self.worker.provider, 'fetch', side_effect=OSError('offline')):
            self.worker.process(self.path)
        updated = self.worker.s.catalog()[0]['metadata']
        self.assertEqual(updated['state'], 'ready')
        self.assertTrue(updated['next_retry'])
        self.assertTrue(updated['translation_retry'])
        self.assertEqual(updated['description'], old['description'])
        with patch.object(self.worker.provider, 'fetch', side_effect=self.response):
            self.worker.process(self.path)
        record = self.worker.s.catalog()[0]['metadata']
        for key in ('title', 'genre', 'year', 'developer', 'publisher', 'description', 'artwork_sources'):
            self.assertEqual(record[key], old[key])
        self.assertEqual(record['translations']['en']['genre'], 'First-person shooter')
        self.assertIsNone(record['next_retry'])
        self.assertFalse((self.worker.s.ROOT / 'playlists').exists())

    def test_alternate_article_must_be_about_the_same_title(self):
        record = dict(title='Example', description=m.Provider.page_description(self.article('ru'), 'ru'))
        wrong = {'query': {'pages': [self.article('en', 'Q2')]}}
        provider = self.worker.provider
        with patch.object(provider, 'entities', return_value={'Q1': {'sitelinks': {
                'enwiki': {'title': 'Example (video game)'}}}}), \
                patch.object(provider, 'fetch', return_value=json.dumps(wrong).encode()):
            self.worker.complete_translations(record)
        self.assertNotIn('en', record['translations'])
        self.assertEqual(record['description']['language'], 'ru')

    def test_wikidata_labels_are_reused_without_extra_requests(self):
        claims = {'P136': [MetadataTests.claim({'id': 'Q2'})],
                  'P178': [MetadataTests.claim({'id': 'Q3'})]}
        labels = {'Q2': {'labels': {'ru': {'value': 'Головоломка'}, 'en': {'value': 'Puzzle'}}},
                  'Q3': {'labels': {'ru': {'value': 'Студия'}, 'en': {'value': 'Studio'}}}}
        translations = {}
        provider = self.worker.provider
        with patch.object(provider, 'entities', side_effect=[{'Q1': {'claims': claims}}, labels]) as get:
            facts, _ = provider.facts({'wikidata_id': 'Q1'}, 'NES', translations=translations)
        self.assertEqual(get.call_count, 2)
        self.assertEqual(facts, {'genre': 'Головоломка', 'developer': 'Студия'})
        self.assertEqual(translations['en'], {'genre': 'Puzzle', 'developer': 'Studio'})

    def test_manual_edits_override_cached_translations_and_do_not_trigger_requests(self):
        previous = dict(genre='Puzzle', developer='Студия', description={'text': 'Было'},
                        translations={'en': {'genre': 'Puzzle', 'developer': 'Studio',
                                             'description': {'language': 'en', 'text': 'Old'}}})
        record = dict(previous, genre='Авторский жанр', description={'text': 'Написано вручную'}, manual=True)
        m.clear_changed_translations(previous, record)
        self.assertEqual(m.with_translations(record)['translations'], {'en': {'developer': 'Studio'}})
        self.assertEqual(previous['translations']['en']['description']['text'], 'Old')
        self.worker.save(self.path, record)
        self.worker.enqueue_due()
        self.assertFalse(self.worker.enqueue(self.path))
        self.assertTrue(self.worker.queue.empty())
        self.worker.process(self.path)
        self.assertEqual(self.worker.s.catalog()[0]['metadata'], record)
        self.assertTrue(self.worker.enqueue(self.path, explicit=True))

    def test_offline_projection_preserves_unknown_genres_and_ignores_invalid_translations(self):
        self.assertEqual(m.with_translations({}), {})
        self.assertEqual(m.localized_genre('Гонки / Unknown', 'en'), 'Racing / Unknown')
        self.assertEqual(m.localized_genre('Action / Novel game', 'ru'), 'Экшен / Novel game')
        self.assertEqual(m.with_translations({'translations': {'en': {'description': [1]}}}), {})
        self.assertEqual(m.with_translations({'translations': [1]}), {})
        with self.assertRaises(ValueError):
            self.worker.provider.description('Example', language='unsupported')


if __name__ == '__main__':
    unittest.main()
