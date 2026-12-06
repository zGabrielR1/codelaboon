"""Hermes (Nous Portal) provider for codelaboon.

Nous Portal models are served by the OpenAI-compatible inference API
(`https://inference-api.nousresearch.com/v1`). Credentials, in precedence
order: the ``hermes`` config table / ``HERMES_API_KEY``/``NOUS_API_KEY``, then
the ``codelaboon login hermes`` session (device-code OAuth, auto-refreshed),
then a still-valid token imported read-only from an existing Hermes Agent
login (`~/.hermes/auth.json`). See `codelaboon/hermes_auth.py`.

Portal billing terms apply to the signed-in account; this provider is not on
the free Auto lane — pick `hermes/<model>` explicitly. Embedding-only ids in
the Portal catalog are filtered out of the picker.
"""
import os
from typing import Any, Dict, List, Optional

import requests

from providers.base import BaseProvider
from codelaboon import hermes_auth

DEFAULT_BASE_URL = hermes_auth.DEFAULT_INFERENCE_URL
LISTING_TIMEOUT = 15
TURN_TIMEOUT = 300


class HermesProvider(BaseProvider):
    """Provider for Nous Portal models via Hermes sign-in."""

    def __init__(
        self,
        api_key: str,
        models: List[str] = None,
        base_url: Optional[str] = None,
    ):
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        super().__init__(api_key, models)
        self.default_models: List[str] = []

    def _credential(self) -> tuple[str, str]:
        """Return ``(token, source)``; source is configured, account, or ''."""
        value = (self.api_key or "").strip()
        if value:
            return value, "configured"
        for name in ("HERMES_API_KEY", "NOUS_API_KEY"):
            value = os.environ.get(name, "").strip()
            if value:
                return value, "configured"
        token = hermes_auth.token()
        return (token, "account") if token else ("", "")

    def credential(self) -> str:
        return self._credential()[0]

    def _effective_base(self, source: str) -> str:
        # Account tokens are Portal-issued for the production inference host;
        # a configured base_url only applies to an explicitly configured key.
        if source == "account":
            return hermes_auth.inference_base_url()
        return self.base_url

    def validate_api_key(self) -> bool:
        return bool(self._credential()[0])

    def list_models(self) -> List[str]:
        token, source = self._credential()
        if token:
            try:
                response = requests.get(
                    f"{self._effective_base(source)}/models",
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                             "user-agent": "codelaboon"},
                    timeout=LISTING_TIMEOUT,
                )
                if response.status_code == 200:
                    payload = response.json()
                    rows = payload.get("data") if isinstance(payload, dict) else payload
                    models = []
                    if isinstance(rows, list):
                        for row in rows:
                            if not isinstance(row, dict):
                                continue
                            model_id = row.get("id")
                            if isinstance(model_id, str) and model_id.strip() \
                                    and "embed" not in model_id.lower() and model_id not in models:
                                models.append(model_id)
                    self.live_models = list(models)
                    self.discovery_error = None
                    return models
                self.discovery_error = "http_" + str(response.status_code)
            except (requests.RequestException, ValueError) as error:
                self.discovery_error = type(error).__name__
        if self.models:
            return self.models
        return self.default_models.copy()

    def chat(self, model: str, messages: List[Dict[str, Any]], **kwargs) -> str:
        token, source = self._credential()
        if not token:
            raise ValueError(
                "Hermes is not signed in. Run `codelaboon login hermes`, sign in with "
                "`hermes portal login`, or set HERMES_API_KEY.")
        data: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "temperature": kwargs.get("temperature", 0.7),
            "max_tokens": kwargs.get("max_tokens", 1000),
        }
        response = requests.post(
            f"{self._effective_base(source)}/chat/completions",
            json=data,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "user-agent": "codelaboon"},
            timeout=kwargs.get("timeout", TURN_TIMEOUT),
        )
        if response.status_code != 200:
            detail = response.text[:300].replace(token, "[redacted]") if token else response.text[:300]
            raise ValueError(f"Hermes request failed ({response.status_code}): {detail}")
        payload = response.json()
        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError("Hermes response had no message content") from error
        if isinstance(content, list):
            return "".join(str(part.get("text", "") if isinstance(part, dict) else part) for part in content)
        return str(content or "")
