import time
from typing import Any, Dict, List, Optional

import httpx

from app.ai.base import AIProviderError, BaseLLMProvider, extract_json_object
from app.core.config import settings


class GeminiProvider(BaseLLMProvider):
    name = "gemini"

    def __init__(self) -> None:
        self.api_key = settings.GEMINI_API_KEY.strip()
        self.model = settings.GEMINI_MODEL.strip() or "gemini-3.5-flash-lite"

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> Dict[str, Any]:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        headers = {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
            },
        }
        resp: Optional[httpx.Response] = None
        last_error: Optional[AIProviderError] = None
        for attempt in range(2):
            try:
                with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
                    resp = client.post(url, headers=headers, json=payload)
            except httpx.TimeoutException as exc:
                last_error = AIProviderError("network_error", "Gemini API request timed out.")
                if attempt == 0:
                    time.sleep(1.2)
                    continue
                raise last_error from exc
            except httpx.RequestError as exc:
                last_error = AIProviderError("network_error", "Network error connecting to Gemini API.")
                if attempt == 0:
                    time.sleep(1.2)
                    continue
                raise last_error from exc

            if resp.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                time.sleep(1.5)
                continue
            break

        assert resp is not None

        if resp.status_code in {401, 403}:
            raise AIProviderError("invalid_api_key", "Gemini API key was rejected or lacks permission.")
        if resp.status_code == 400:
            body_lower = resp.text.lower()
            if "api_key" in body_lower or "api key" in body_lower:
                raise AIProviderError("invalid_api_key", "Gemini API key is invalid.")
            raise AIProviderError("provider_error", "Gemini API rejected the request payload.")
        if resp.status_code == 429:
            raise AIProviderError("quota_exceeded", "Gemini API quota or rate limit exceeded.")
        if resp.status_code == 404:
            raise AIProviderError("model_unavailable", f"Gemini model '{self.model}' is unavailable.")
        if resp.status_code >= 400:
            raise AIProviderError("provider_error", f"Gemini API returned HTTP {resp.status_code}.")

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise AIProviderError("invalid_response", "Gemini returned no response candidates.")
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(part.get("text", "") for part in parts)
        try:
            return extract_json_object(text)
        except ValueError as exc:
            raise AIProviderError("invalid_response", "Gemini returned non-JSON output.") from exc


class OpenAIProvider(BaseLLMProvider):
    name = "openai"

    def __init__(self) -> None:
        self.api_key = settings.OPENAI_API_KEY.strip()
        self.model = settings.OPENAI_MODEL.strip() or "gpt-4o-mini"
        self.base_url = settings.OPENAI_BASE_URL.rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> Dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise ValueError("OpenAI returned no choices")
        content = (choices[0].get("message") or {}).get("content", "")
        return extract_json_object(content)


class AnthropicProvider(BaseLLMProvider):
    name = "anthropic"

    def __init__(self) -> None:
        self.api_key = settings.ANTHROPIC_API_KEY.strip()
        self.model = settings.ANTHROPIC_MODEL.strip() or "claude-3-5-sonnet-latest"

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> Dict[str, Any]:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        blocks = data.get("content") or []
        text = "".join(block.get("text", "") for block in blocks if block.get("type") == "text")
        return extract_json_object(text)


class OllamaProvider(BaseLLMProvider):
    name = "ollama"

    def __init__(self) -> None:
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL.strip() or "qwen2.5-coder:7b"

    def is_configured(self) -> bool:
        return settings.AI_PROVIDER.lower() == "ollama"

    def is_reachable(self) -> bool:
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> Dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2, "num_predict": max_tokens},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        content = (data.get("message") or {}).get("content", "")
        return extract_json_object(content)


def get_provider_registry() -> Dict[str, BaseLLMProvider]:
    return {
        "gemini": GeminiProvider(),
        "openai": OpenAIProvider(),
        "anthropic": AnthropicProvider(),
        "ollama": OllamaProvider(),
    }


def resolve_active_provider(preferred: Optional[str] = None) -> Optional[BaseLLMProvider]:
    choice = (preferred or settings.AI_PROVIDER or "auto").strip().lower()
    if choice == "offline":
        return None
    registry = get_provider_registry()
    if choice in registry:
        provider = registry[choice]
        if choice == "ollama":
            return provider if isinstance(provider, OllamaProvider) and provider.is_reachable() else None
        return provider if provider.is_configured() else None

    # auto mode: check cloud keys in order, then local Ollama if running
    for name in ("gemini", "openai", "anthropic"):
        if registry[name].is_configured():
            return registry[name]
    ollama = registry["ollama"]
    if isinstance(ollama, OllamaProvider) and ollama.is_reachable():
        return ollama
    return None


def get_supported_provider_names() -> List[str]:
    return ["auto", "gemini", "openai", "anthropic", "ollama", "offline"]
