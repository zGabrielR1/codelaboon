import os
import unittest
from unittest.mock import patch

from codelaboon import __version__
from codelaboon.external_engines import choose_model
from tests.release_version import VERSION


def picked(wanted, local_only=False):
    config = {'compaction': {'auto': True}}
    with patch.dict(os.environ, {'CODELABOON_TASK_CHAT_MODEL': wanted}):
        choose_model(config, [{'id': 'local/first'}], local_only)
    return config['model'], config['small_model'], config['compaction']['auto']


class KiloModelTests(unittest.TestCase):
    def test_the_chosen_model_is_used(self):
        self.assertEqual(picked('mock/m'), ('codelaboon/mock/m', 'codelaboon/mock/m', True))

    def test_without_a_choice_nothing_changes(self):
        self.assertEqual(picked('')[0], 'codelaboon/free')
        self.assertEqual(picked('', local_only=True)[0], 'codelaboon/local/first')

    def test_a_task_conversation_is_not_compacted(self):
        self.assertEqual(picked('task/abc'), ('codelaboon/task/abc', 'codelaboon/free', False))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
