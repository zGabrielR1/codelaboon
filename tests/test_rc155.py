import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from codelaboon import __version__, model_health
from codelaboon.web import provider_failure
from tests.release_version import VERSION


def failed(status, content):
    response = requests.Response()
    response.status_code, response._content = status, content
    return requests.HTTPError('x', response=response)


class ProviderFailureTests(unittest.TestCase):
    def test_the_providers_reason_is_shown(self):
        for content in (b'{"error":{"message":"Paid model. Add credits."}}', b'{"detail":"Paid model. Add credits."}'):
            self.assertEqual(provider_failure(failed(402, content)),
                             'The provider answered HTTP 402: Paid model. Add credits.')

    def test_the_key_never_appears(self):
        provider = SimpleNamespace(api_key='plainkeyvalue123')
        text = provider_failure(failed(401, b'{"error":{"message":"Bad key plainkeyvalue123"}}'), provider)
        self.assertNotIn('plainkeyvalue123', text)
        self.assertIn('401', text)

    def test_an_error_page_is_not_repeated(self):
        text = provider_failure(failed(502, b'<!DOCTYPE html><h1>Bad gateway</h1>'))
        self.assertEqual(text, 'The provider answered HTTP 502. Try another model or retry later.')

    def test_without_a_response_the_general_message_stays(self):
        self.assertIn('Check credentials', provider_failure(requests.ConnectionError('secret host detail')))
        self.assertNotIn('secret host detail', provider_failure(requests.ConnectionError('secret host detail')))

    def test_a_paid_model_is_not_a_rejected_key(self):
        self.assertEqual(model_health.classify(402), 'payment_required')
        self.assertEqual(model_health.classify(401), 'auth_required')

    def test_the_model_list_says_what_was_seen_and_puts_working_models_first(self):
        seen = {'paid': 'payment_required', 'good': 'working', 'down': 'unavailable'}
        with patch.object(model_health, 'record', lambda name, provider, model: {'status': seen[model]} if model in seen else None):
            models, names = model_health.describe('x', None, ['paid', 'new', 'down', 'good'])
        self.assertEqual(models, ['good', 'new', 'paid', 'down'])
        self.assertEqual(names, {'good': 'good (works)', 'paid': 'paid (needs credits)', 'down': 'down (not answering)'})

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
