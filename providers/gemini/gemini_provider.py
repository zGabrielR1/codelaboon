"""Google Gemini provider for codelaboon: a Google AI Studio API key only.

Google account sign-in belongs to Google's own Antigravity CLI
(``codelaboon antigravity``). Codelaboon never holds or replays that token.
"""

import os
from typing import Any, Dict, List, Optional

import requests

from providers.base import BaseProvider

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
CLOUDCODE_BASE_URL = "https://daily-cloudcode-pa.googleapis.com"
API_VERSION = "v1internal"

DEFAULT_MODELS = [
    "gemini-4-argon",
    "gemini-3.8-flash",
    "gemini-3.1-pro-preview",
    "gemini-3.5-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
]

# Model families the chat catalogue should not advertise.
_EXCLUDED = ("embedding", "imagen", "image", "veo", "aqa", "tts", "audio")


class GeminiProvider(BaseProvider):
    """Provider for Google Gemini models."""

    def __init__(
        self,
        api_key: str,
        models: List[str] = None,
        base_url: Optional[str] = None,
    ):
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        super().__init__(api_key, models)
        self.default_models = list(DEFAULT_MODELS)
        self.model_names: Dict[str, str] = {}

    def validate_api_key(self) -> bool:
        return bool(self._key())

    def _key(self) -> str:
        return (self.api_key.strip()
                or os.environ.get("GEMINI_API_KEY", "").strip()
                or os.environ.get("GOOGLE_API_KEY", "").strip())

    def _credential(self) -> tuple[str, str]:
        """Return ``(key, "api_key")``."""
        key = self._key()
        if not key:
            raise ValueError("Gemini needs a Google AI Studio API key. To use a Google "
                             "account, run codelaboon antigravity.")
        return key, "api_key"

    @staticmethod
    def _headers(token: str, mode: str = "api_key") -> Dict[str, str]:
        return {"content-type": "application/json", "x-goog-api-key": token}

    @staticmethod
    def _catalogue_rows(rows: Any) -> tuple[List[str], Dict[str, str]]:
        """Normalize a catalogue response into ``(ids, display names)``."""
        models: List[str] = []
        names: Dict[str, str] = {}
        if isinstance(rows, dict):
            rows = [
                {"name": key, **value}
                for key, value in rows.items()
                if isinstance(value, dict)
            ]
        if not isinstance(rows, list):
            return models, names
        for row in rows:
            if not isinstance(row, dict):
                continue
            identifier = row.get("name") or row.get("id") or row.get("model")
            if not isinstance(identifier, str) or not identifier.strip():
                continue
            identifier = identifier.strip()
            if identifier.startswith("models/"):
                identifier = identifier[len("models/") :]
            if not identifier or any(part in identifier.lower() for part in _EXCLUDED):
                continue
            methods = row.get("supportedGenerationMethods")
            if isinstance(methods, list) and methods and "generateContent" not in methods:
                continue
            if identifier not in models:
                models.append(identifier)
                display = row.get("displayName") or row.get("display_name")
                if isinstance(display, str) and display.strip():
                    names[identifier] = display.strip()
        return models, names

    def _fallback_models(self) -> List[str]:
        return list(self.models or self.default_models)

    def list_models(self) -> List[str]:
        """List models visible to the account, with an offline fallback."""
        if not self.validate_api_key():
            return []
        token, mode = self._credential()

        try:
            response = requests.get(
                f"{self.base_url}/models",
                headers=self._headers(token, mode),
                params={"pageSize": 1000},
                timeout=20,
            )
            if response.status_code == 200:
                data = response.json()
                rows = data.get("models") if isinstance(data, dict) else None
                models, names = self._catalogue_rows(rows)
                if models:
                    self.model_names = names
                    return models
            raise ValueError(
                "Gemini model discovery failed. Check the API key and retry."
            )
        except requests.RequestException as error:
            raise ValueError(
                "Cannot reach Gemini model discovery. "
                "Check your connection and retry."
            ) from error

    @staticmethod
    def _split_messages(
        messages: List[Dict[str, str]],
    ) -> tuple[str, List[Dict[str, Any]]]:
        """Split system instructions from Gemini's user/model turns."""
        system_parts: List[str] = []
        contents: List[Dict[str, Any]] = []
        for message in messages:
            role = message.get("role")
            content = message.get("content", "")
            if role == "system":
                if isinstance(content, str) and content.strip():
                    system_parts.append(content)
                continue
            gemini_role = "model" if role == "assistant" else "user"
            if not isinstance(content, str):
                content = str(content)
            # Gemini expects alternating turns; merge adjacent same-role turns.
            if contents and contents[-1]["role"] == gemini_role:
                contents[-1]["parts"].append({"text": content})
            else:
                contents.append(
                    {"role": gemini_role, "parts": [{"text": content}]}
                )
        return "\n\n".join(system_parts), contents

    def chat(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        if not self.validate_api_key():
            raise ValueError("Invalid or missing Gemini credential")
        token, mode = self._credential()

        model = model.strip()
        if model.startswith("models/"):
            model = model[len("models/") :]

        system, contents = self._split_messages(messages)
        request: Dict[str, Any] = {"contents": contents}
        if system:
            request["systemInstruction"] = {"parts": [{"text": system}]}

        generation: Dict[str, Any] = {}
        max_tokens = kwargs.get("max_tokens")
        if max_tokens:
            generation["maxOutputTokens"] = int(max_tokens)
        temperature = kwargs.get("temperature")
        if temperature is not None:
            generation["temperature"] = temperature
        top_p = kwargs.get("top_p")
        if top_p is not None:
            generation["topP"] = top_p
        if generation:
            request["generationConfig"] = generation

        url, body = f"{self.base_url}/models/{model}:generateContent", request

        try:
            response = requests.post(
                url,
                headers=self._headers(token, mode),
                json=body,
                timeout=kwargs.get("timeout", (15, 300)),
            )
        except requests.RequestException as error:
            raise ValueError(
                "Cannot reach Gemini. Check your connection and retry."
            ) from error

        if response.status_code != 200:
            if response.status_code in (401, 403):
                raise ValueError(
                    f"Gemini rejected this API key. (HTTP {response.status_code})"
                )
            if response.status_code == 429:
                raise ValueError(
                    "Gemini free-tier quota reached. Wait for the window to "
                    "reset or switch models."
                )
            raise ValueError(
                f"Gemini request failed (HTTP {response.status_code})."
            )
        return self._parse_response(response.json())

    def _make_request(self, model: str, messages: List[Dict[str, str]], **kwargs) -> str:
        return self.chat(model, messages, **kwargs)

    def _parse_response(self, response_data: Any) -> str:
        if not isinstance(response_data, dict):
            raise ValueError("Invalid response format: expected an object")
        # Cloud Code wraps the public GenerateContent response.
        payload = response_data.get("response")
        if isinstance(payload, dict) and "candidates" not in response_data:
            response_data = payload

        candidates = response_data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            feedback = response_data.get("promptFeedback")
            if isinstance(feedback, dict) and feedback.get("blockReason"):
                raise ValueError(
                    f"Gemini blocked the prompt ({feedback['blockReason']})."
                )
            raise ValueError("Invalid response format: no candidates")

        candidate = candidates[0]
        content = candidate.get("content") if isinstance(candidate, dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            raise ValueError("Invalid response format: no content parts")

        chunks: List[str] = []
        for part in parts:
            if not isinstance(part, dict) or part.get("thought"):
                continue
            text = part.get("text")
            if isinstance(text, str):
                chunks.append(text)
        if not chunks:
            raise ValueError("Gemini returned no text content")
        return "".join(chunks)
