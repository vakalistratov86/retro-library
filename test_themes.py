from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import profiles
import service as s
import themes
from test_profiles import SettingsDAV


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
        resources = patch.object(themes, 'resources', return_value=[(self.icon, b'icon')])
        resources.start()
        self.addCleanup(resources.stop)
        self.start = profiles.handle(s, 'refresh', {})

    def send(self, info, choice='night-air', op='theme'):
        return profiles.handle(s, op, dict(theme=choice, revision=info['revision']))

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
        (s.STATE / themes.PACK).write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            themes.package(s)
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
