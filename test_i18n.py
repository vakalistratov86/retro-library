"""Offline checks for the language bundle and static UI."""
from html.parser import HTMLParser
import json
import re
import unittest

import service as s


class Labels(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = set()

    def handle_data(self, data):
        if re.search('[а-яё]', data, re.I):
            self.labels.add(data.strip())

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if name in ('alt', 'title', 'placeholder', 'aria-label') and value:
                self.handle_data(value)


class LanguageTests(unittest.TestCase):
    def setUp(self):
        script = s.language_script().decode('utf-8')
        data, _, code = script.partition(';\n')
        self.assertIn('window.RL =', code)
        self.catalogs = json.loads(data.removeprefix('window.retroStrings='))
        self.dictionary = {}
        for catalog in self.catalogs.values():
            self.dictionary.update(catalog)

    def test_dictionary_keys_and_placeholders_agree(self):
        for name, catalog in self.catalogs.items():
            self.assertTrue(catalog, name)
            for key, value in catalog.items():
                self.assertEqual(value, self.dictionary[key], key)
                self.assertTrue(value.strip(), key)
                self.assertCountEqual(re.findall(r'\{\w+\}', key), re.findall(r'\{\w+\}', value), key)

    def test_labels_and_script_order(self):
        html = (s.APP / 'index.html').read_text('utf-8')
        self.assertLess(html.index('/i18n.js'), html.index('/app.js'))
        parser = Labels()
        parser.feed(html)
        self.assertFalse(parser.labels - self.dictionary.keys(), parser.labels - self.dictionary.keys())
        for script in s.APP.glob('*.js'):
            keys = re.findall(r"(?:\bt|tr|msg)\('([^'\n]+)'", script.read_text('utf-8'))
            for key in keys:
                if re.search('[а-яё]', key, re.I):
                    self.assertIn(key, self.dictionary, f'{script.name} / {key}')

    def test_offline_image_includes_dictionaries(self):
        dockerfile = (s.APP / 'Dockerfile').read_text('utf-8')
        ignore = (s.APP / '.dockerignore').read_text('utf-8')
        self.assertIn('COPY locales/ ./locales/', dockerfile)
        self.assertIn('!locales/**', ignore)
        self.assertIn('!i18n.js', ignore)
