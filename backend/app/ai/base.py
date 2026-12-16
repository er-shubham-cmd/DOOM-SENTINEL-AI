from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, List, Optional


class AIProviderError(Exception):
    """Sanitized AI provider exception that never exposes API keys."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass
class AIReviewOutput:
    provider_used: str
    is_ai_generated: bool
    suspicions: List[Dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    error: Optional[str] = None


@dataclass
class AIExplainOutput:
    provider_used: str
    is_ai_generated: bool
    simple_english: str
    detailed_technical: str
    bengali_explanation: Optional[str] = None
    edge_cases: List[str] = field(default_factory=list)
    efficiency_notes: str = ""
    improvement_tips: List[str] = field(default_factory=list)


@dataclass
class AIFixOutput:
    provider_used: str
    is_ai_generated: bool
    suggested_code: str
    explanation: str
    expected_improvement: str


@dataclass
class AIOptimizeOutput:
    provider_used: str
    is_ai_generated: bool
    optimized_code: str
    explanation: str
    complexity_before: str
    complexity_after: str
    trade_offs: List[str] = field(default_factory=list)


@dataclass
class AITestGenOutput:
    provider_used: str
    is_ai_generated: bool
    test_code: str
    cases: List[Dict[str, str]] = field(default_factory=list)


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Extract and parse a JSON object from an LLM response, tolerating markdown fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            cleaned = cleaned[first_brace : last_brace + 1]
    return json.loads(cleaned)


class BaseLLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if credentials or endpoint are configured."""

    @abstractmethod
    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> Dict[str, Any]:
        """Execute a chat/generation completion and return parsed JSON."""
