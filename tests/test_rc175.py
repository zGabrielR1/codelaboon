import unittest

from codelaboon import __version__
from codelaboon.agent_sessions import CLIJob
from tests.release_version import VERSION

REFUSAL = 'Not inside a trusted directory and --skip-git-repo-check was not specified.\n'


def settled(engine, status, error):
    job = object.__new__(CLIJob)
    job.engine, job.errors = engine, [error]
    return job._settle(status) if engine != 'kilo' else None, ''.join(job.errors)


class CodexFolderTests(unittest.TestCase):
    def test_the_refusal_says_what_to_do(self):
        status, text = settled('codex', 1, REFUSAL)
        self.assertEqual(status, 1)
        self.assertIn('choose a Git folder', text)

    def test_other_errors_are_kept(self):
        self.assertEqual(settled('codex', 1, 'no credits')[1], 'no credits')
        self.assertEqual(settled('omp', 1, REFUSAL)[1], REFUSAL)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
