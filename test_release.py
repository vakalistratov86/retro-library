import unittest

from scripts.check_release import validate


class ReleaseChecks(unittest.TestCase):
    def test_exact_stable_and_rc_tags(self):
        validate('2.0.0', 'v2.0.0', False)
        validate('1.9.1-rc.1', 'v1.9.1-rc.1', True)

    def test_mismatch_and_unexpected_tags(self):
        for version, tag, rc in [
            ('1.9.1-rc.1', 'v1.9.1-rc.1', False), ('1.9.1', 'v1.9.1', True),
            ('2.0.0', 'v2.0.1', False), ('2.0.0', '2.0.0', False),
            ('2.0.0-rc.0', 'v2.0.0-rc.0', True), ('latest', 'vlatest', False),
            ('2.0.0-rc.01', 'v2.0.0-rc.01', True), ('1.9.1\n', 'v1.9.1\n', False),
        ]:
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                validate(version, tag, rc)
