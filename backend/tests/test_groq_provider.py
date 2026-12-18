import httpx
import pytest

from app.ai import providers as providers_module
from app.ai.base import AIProviderError
from app.ai.providers import (
    AnthropicProvider,
    GeminiProvider,
    GroqProvider,
    OllamaProvider,
    OpenAIProvider,
    get_provider_registry,
    get_supported_provider_names,
    resolve_active_provider,
)
from app.core.config import settings


class _DummyResponse:
    def __init__(self, status_code: int, json_data=None, text: str = "") -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.text = text

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            req = httpx.Request("POST", "https://example.invalid")
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)


def _clear_all_provider_keys(monkeypatch) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "AI_PROVIDER", "auto")


def test_groq_provider_initialization_and_missing_key(monkeypatch):
    _clear_all_provider_keys(monkeypatch)
    monkeypatch.setattr(settings, "GROQ_MODEL", "")
    provider = GroqProvider()
    assert provider.name == "groq"
    assert provider.model == "openai/gpt-oss-120b"
    assert provider.is_configured() is False
    assert resolve_active_provider("groq") is None

    monkeypatch.setattr(settings, "GROQ_API_KEY", "  gsk-test-placeholder-key  ")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")
    configured = GroqProvider()
    assert configured.is_configured() is True
    assert configured.api_key == "gsk-test-placeholder-key"
    assert configured.model == "openai/gpt-oss-20b"


def test_groq_complete_json_success(monkeypatch):
    _clear_all_provider_keys(monkeypatch)
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-placeholder-key")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")

    captured = {}

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return _DummyResponse(
                200,
                json_data={
                    "choices": [
                        {"message": {"content": '{"summary": "OK", "suspicions": []}'}}
                    ]
                },
            )

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    provider = GroqProvider()
    result = provider.complete_json("Return JSON.", "Analyze code.", max_tokens=512)

    assert result == {"summary": "OK", "suspicions": []}
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer gsk-test-placeholder-key"
    assert captured["json"]["model"] == "openai/gpt-oss-120b"
    assert captured["json"]["response_format"] == {"type": "json_object"}
    assert captured["json"]["max_tokens"] == 512


@pytest.mark.parametrize("status_code", [401, 403])
def test_groq_authentication_failure(monkeypatch, status_code):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-invalid-key")

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            return _DummyResponse(status_code, text="Unauthorized")

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    provider = GroqProvider()
    with pytest.raises(AIProviderError) as exc_info:
        provider.complete_json("sys", "user", max_tokens=128)
    assert exc_info.value.code == "invalid_api_key"


@pytest.mark.parametrize(
    "status_code,expected_code",
    [
        (400, "provider_error"),
        (404, "model_unavailable"),
        (429, "quota_exceeded"),
        (500, "provider_error"),
    ],
)
def test_groq_http_error_handling(monkeypatch, status_code, expected_code):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-placeholder-key")
    monkeypatch.setattr(providers_module.time, "sleep", lambda _s: None)

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            return _DummyResponse(status_code, text="error")

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    provider = GroqProvider()
    with pytest.raises(AIProviderError) as exc_info:
        provider.complete_json("sys", "user", max_tokens=128)
    assert exc_info.value.code == expected_code


def test_groq_malformed_response_handling(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-placeholder-key")

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            return _DummyResponse(200, json_data={"choices": [{"message": {"content": "not json"}}]})

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    provider = GroqProvider()
    with pytest.raises(AIProviderError) as exc_info:
        provider.complete_json("sys", "user", max_tokens=128)
    assert exc_info.value.code == "invalid_response"


def test_groq_timeout_handling(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-placeholder-key")
    monkeypatch.setattr(providers_module.time, "sleep", lambda _s: None)

    attempts = {"count": 0}

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            attempts["count"] += 1
            raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    provider = GroqProvider()
    with pytest.raises(AIProviderError) as exc_info:
        provider.complete_json("sys", "user", max_tokens=128)
    assert exc_info.value.code == "network_error"
    assert attempts["count"] == 2


def test_registry_supported_names_and_auto_selection(monkeypatch):
    _clear_all_provider_keys(monkeypatch)
    monkeypatch.setattr(OllamaProvider, "is_reachable", lambda _self: False)

    registry = get_provider_registry()
    assert set(registry.keys()) == {"gemini", "openai", "anthropic", "groq", "ollama"}
    assert isinstance(registry["groq"], GroqProvider)

    supported = get_supported_provider_names()
    assert supported == ["auto", "gemini", "openai", "anthropic", "groq", "ollama", "offline"]

    # No keys configured -> None
    assert resolve_active_provider("auto") is None

    # Only Groq configured -> auto picks Groq
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-placeholder-key")
    active_auto = resolve_active_provider("auto")
    assert active_auto is not None
    assert active_auto.name == "groq"

    # Explicit groq selection works
    active_explicit = resolve_active_provider("groq")
    assert active_explicit is not None
    assert active_explicit.name == "groq"

    # Offline mode remains unaffected
    assert resolve_active_provider("offline") is None

    # Earlier provider takes precedence in auto mode when configured
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-placeholder-key")
    active_precedence = resolve_active_provider("auto")
    assert active_precedence is not None
    assert active_precedence.name == "openai"


def test_existing_providers_regression(monkeypatch):
    _clear_all_provider_keys(monkeypatch)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "gem-test-key")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "ant-test-key")

    assert GeminiProvider().is_configured() is True
    assert OpenAIProvider().is_configured() is True
    assert AnthropicProvider().is_configured() is True
    assert OllamaProvider().is_configured() is False

    class _MockClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            if "generativelanguage.googleapis.com" in url:
                return _DummyResponse(
                    200,
                    json_data={"candidates": [{"content": {"parts": [{"text": '{"ok": "gemini"}'}]}}]},
                )
            if "api.anthropic.com" in url:
                return _DummyResponse(
                    200,
                    json_data={"content": [{"type": "text", "text": '{"ok": "anthropic"}'}]},
                )
            return _DummyResponse(
                200,
                json_data={"choices": [{"message": {"content": '{"ok": "openai"}'}}]},
            )

    monkeypatch.setattr(providers_module.httpx, "Client", _MockClient)

    assert GeminiProvider().complete_json("s", "u", 64) == {"ok": "gemini"}
    assert OpenAIProvider().complete_json("s", "u", 64) == {"ok": "openai"}
    assert AnthropicProvider().complete_json("s", "u", 64) == {"ok": "anthropic"}
