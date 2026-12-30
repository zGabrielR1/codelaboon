import io
import json
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_mcp, agent_sessions
from tests.release_version import VERSION


class ParallelToolTests(unittest.TestCase):
    def test_a_long_call_does_not_hold_up_the_others(self):
        released = threading.Event()

        def call(name, given):
            if name == 'run_status':
                return 'first' if released.wait(5) else 'timed out'
            released.set()
            return 'second'

        requests = [{'jsonrpc': '2.0', 'id': number, 'method': 'tools/call', 'params': {'name': name}}
                    for number, name in ((1, 'run_status'), (2, 'agents_list'))]
        sink = io.BytesIO()
        with patch.object(agent_mcp, 'call', call):
            agent_mcp.serve(io.BytesIO('\n'.join(map(json.dumps, requests)).encode()), sink)
        replies = {row['id']: row['result']['content'][0]['text']
                   for row in map(json.loads, sink.getvalue().splitlines())}
        self.assertEqual(replies, {1: 'first', 2: 'second'})

    def test_a_call_to_another_agent_says_who_and_what(self):
        line = agent_sessions._tool_line('mcp__codelaboon-agents__agent_send',
                                         {'input': {'agent': 'kilo', 'message': 'run the tests\nthen report'}})
        self.assertEqual(line['detail'], 'kilo: run the tests')

    def test_the_source_package_leaves_out_tests_and_old_notes(self):
        manifest = (Path(__file__).parents[1] / 'MANIFEST.in').read_text(encoding='utf-8')
        self.assertIn('prune tests', manifest)
        self.assertNotIn('RELEASE-RC', manifest)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
