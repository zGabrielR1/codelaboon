import unittest

from codelaboon import __version__


class VersionTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, '1.0.0rc178')


if __name__ == '__main__':
    unittest.main()
