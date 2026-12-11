"""RC78: per-model free marking + re-configuring existing compatible endpoints."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from codelaboon import compatible_endpoints as endpoints
from codelaboon import model_health, news
from config import providers as providers_config
from providers.compatible import CustomCompatibleProvider


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeTransport:
    def __init__(self, payload):
        self._payload = payload

    def get(self, url, **kwargs):
        return FakeResponse(self._payload)


CATALOG = {"data": [
    {"id": "vendor/free-model:free"},
    {"id": "vendor/paid-model", "pricing": {"prompt": "0.001", "completion": "0.01"}},
    {"id": "vendor/zero-model", "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "vendor/plain-model"},  # no pricing in catalog (Runcomputer-style)
]}


class ProviderFreeModelTests(unittest.TestCase):
    def make(self, **kwargs):
        provider = CustomCompatibleProvider(
            api_key="k", base_url="https://api.example.com/v1", **kwargs)
        provider.transport = FakeTransport(CATALOG)
        return provider

    def test_detected_free_models_come_from_catalog_only(self):
        checked = self.make().check()
        self.assertEqual(checked["detected_free_models"],
                         ["vendor/free-model:free", "vendor/zero-model"])
        self.assertEqual(checked["free_models"], checked["detected_free_models"])
        self.assertEqual(checked["configured_free_models"], [])

    def test_configured_free_models_are_union_but_paid_stays_paid(self):
        provider = self.make(free_models=["vendor/plain-model"])
        checked = provider.check()
        self.assertEqual(checked["configured_free_models"], ["vendor/plain-model"])
        self.assertNotIn("vendor/plain-model", checked["detected_free_models"])
        self.assertEqual(provider.free_models(), [
            "vendor/free-model:free", "vendor/zero-model", "vendor/plain-model"])
        self.assertNotIn("vendor/paid-model", provider.free_models())

    def test_free_lane_still_means_everything(self):
        provider = self.make(free=True)
        self.assertEqual(len(provider.detected_free_models(
            ["vendor/free-model:free", "vendor/paid-model"])), 2)


class EndpointReconfigureTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        # providers.toml path is an import-time constant in
        # config.providers; patch it (like test_rc70) or the test
        # would write to the developer's real configuration.
        self._patches = [
            patch.object(providers_config, "CONFIG_DIR", root),
            patch.object(providers_config, "PROVIDERS_CONFIG_FILE",
                         root / "providers.toml"),
            patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(root)},
                       clear=True),
        ]
        for item in self._patches:
            item.start()
            self.addCleanup(item.stop)
        endpoints.add_endpoint({
            "name": "Api", "base_url": "https://api.runcomputer.id/v1",
            "api_key": "rc-secret", "free": True})

    def stored(self):
        return endpoints.stored_endpoints()[0]

    def test_find_by_host_label_runcomputer(self):
        found = endpoints.find_endpoint("runcomputer")
        self.assertIsNotNone(found)
        self.assertEqual(found["base_url"], "https://api.runcomputer.id/v1")

    def test_duplicate_add_points_to_reconfigure(self):
        with self.assertRaisesRegex(ValueError, "already exists.*configure"):
            endpoints.add_endpoint({
                "name": "Api", "base_url": "https://api.runcomputer.id/v1",
                "api_key": "rc-secret"})

    def test_cli_configure_marks_only_one_model_free_and_drops_lane(self):
        out = io.StringIO()
        with redirect_stdout(out):
            result = endpoints.main([
                "configure", "runcomputer", "--no-free",
                "--free-models", "deepseek-v4.1-flash-1017"])
        self.assertEqual(result, 0)
        stored = self.stored()
        self.assertNotIn("free", stored)
        self.assertEqual(stored["free_models"], ["deepseek-v4.1-flash-1017"])
        self.assertEqual(stored["api_key"], "rc-secret")  # untouched

    def test_cli_configure_auto_uses_detection(self):
        with patch.object(endpoints, "detect_free_models",
                          return_value=["vendor/free-model:free"]):
            with redirect_stdout(io.StringIO()):
                result = endpoints.main(
                    ["configure", "runcomputer", "--free-models", "auto"])
        self.assertEqual(result, 0)
        self.assertEqual(self.stored()["free_models"], ["vendor/free-model:free"])

    def test_update_blank_key_keeps_saved_key(self):
        updated = endpoints.update_endpoint(
            "runcomputer", {"api_key": "", "free_models": ["m1"]})
        self.assertEqual(updated["api_key"], "rc-secret")
        self.assertEqual(updated["free_models"], ["m1"])

    def test_interactive_reconfigure_existing_endpoint(self):
        with patch("builtins.input", side_effect=[
                "", "", "n", "deepseek-v4.1-flash-1017", "", ""]), \
                patch("getpass.getpass", return_value=""), \
                redirect_stdout(io.StringIO()):
            self.assertTrue(endpoints.interactive_configure("runcomputer"))
        stored = self.stored()
        self.assertNotIn("free", stored)
        self.assertEqual(stored["free_models"], ["deepseek-v4.1-flash-1017"])
        self.assertEqual(stored["api_key"], "rc-secret")

    def test_provider_from_stored_endpoint_carries_free_models(self):
        endpoints.update_endpoint(
            "runcomputer", {"free": False, "free_models": ["deepseek-v4.1-flash-1017"]})
        provider = endpoints.make_provider(self.stored())
        self.assertFalse(provider.free_lane)
        self.assertEqual(provider.configured_free_models,
                         ["deepseek-v4.1-flash-1017"])


class FreeLaneDisplayTests(unittest.TestCase):
    def test_configured_free_models_make_endpoint_eligible_and_filter_catalog(self):
        provider = SimpleNamespace(
            free_lane=False, configured_free_models=["free-m"],
            live_models=["free-m", "paid-m"])
        self.assertTrue(model_health.is_free_provider("runcomputer", provider))
        self.assertEqual(model_health.catalog("runcomputer", provider), ["free-m"])

    def test_no_free_marking_means_not_a_free_provider(self):
        provider = SimpleNamespace(
            free_lane=False, configured_free_models=[], live_models=["paid-m"])
        self.assertFalse(model_health.is_free_provider("runcomputer", provider))


class NewsAddEndpointTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self._patches = [
            patch.object(providers_config, "CONFIG_DIR", root),
            patch.object(providers_config, "PROVIDERS_CONFIG_FILE",
                         root / "providers.toml"),
            patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(root)},
                       clear=True),
        ]
        for item in self._patches:
            item.start()
            self.addCleanup(item.stop)

    def test_label_skips_api_subdomain_and_marks_only_named_models_free(self):
        row = news.add_from_news(
            "https://api.runcomputer.id/v1", "", "https://runcomputer.id",
            free=True, free_models=["deepseek-v4.1-flash-1017"])
        self.assertEqual(row["name"], "Runcomputer")
        self.assertFalse(row["free"])  # not a whole free lane
        self.assertEqual(row["configured_free_models"],
                         ["deepseek-v4.1-flash-1017"])


if __name__ == "__main__":
    unittest.main()
