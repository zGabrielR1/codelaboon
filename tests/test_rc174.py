import json
import unittest
from unittest.mock import MagicMock

from codelaboon import __version__
from codelaboon.responses_bridge import ResponsesResponse, flat_name, to_chat
from tests.release_version import VERSION

BODY = {'model': 'm', 'input': [
    {'type': 'function_call', 'call_id': 'c0', 'namespace': 'mcp__agents', 'name': 'agents_list', 'arguments': '{}'},
    {'type': 'function_call_output', 'call_id': 'c0', 'output': 'none'}],
    'tools': [{'type': 'function', 'name': 'exec_command'},
              {'type': 'namespace', 'name': 'mcp__agents', 'tools': [{'type': 'function', 'name': 'agents_list'}]},
              {'type': 'web_search'}]}
CALL = {'index': 0, 'id': 'c1', 'function': {'name': 'mcp__agents__agents_list', 'arguments': '{}'}}


class NamespacedToolTests(unittest.TestCase):
    def test_namespaced_tools_and_history_reach_the_model(self):
        chat = to_chat(BODY)
        self.assertEqual([t['function']['name'] for t in chat['tools']], ['exec_command', 'mcp__agents__agents_list'])
        self.assertEqual(chat['messages'][0]['tool_calls'][0]['function']['name'], 'mcp__agents__agents_list')

    def test_long_names_fit_and_stay_distinct(self):
        first, second = flat_name('mcp__' + 'x' * 60, 'one'), flat_name('mcp__' + 'x' * 60, 'two')
        self.assertLessEqual(len(first), 64)
        self.assertNotEqual(first, second)

    def test_a_call_is_returned_with_its_namespace(self):
        upstream = MagicMock(status_code=200)
        upstream.json.return_value = {'choices': [{'message': {'tool_calls': [CALL]}}]}
        item = ResponsesResponse(upstream, BODY).json()['output'][0]
        self.assertEqual((item['namespace'], item['name']), ('mcp__agents', 'agents_list'))

    def test_a_streamed_call_is_returned_with_its_namespace(self):
        chunks = [{'choices': [{'delta': {'tool_calls': [CALL]}, 'finish_reason': None}]},
                  {'choices': [{'delta': {}, 'finish_reason': 'tool_calls'}]}]
        upstream = MagicMock(status_code=200)
        lines = ''.join('data: ' + json.dumps(c) + '\\n\\n' for c in chunks) + 'data: [DONE]\\n\\n'
        upstream.iter_content.return_value = [lines.encode()]
        upstream.iter_lines.return_value = lines.encode().split(b'\\n')
        events = [json.loads(e.decode().split('data: ', 1)[1])
                  for e in ResponsesResponse(upstream, dict(BODY, stream=True)).iter_content()]
        items = [e['item'] for e in events if e['type'].startswith('response.output_item.')]
        self.assertEqual([(i['namespace'], i['name']) for i in items], [('mcp__agents', 'agents_list')] * 2)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
