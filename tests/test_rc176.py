import unittest

from codelaboon import __version__
from tests.release_version import VERSION


class VersionTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
