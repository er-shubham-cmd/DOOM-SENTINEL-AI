from fastapi.testclient import TestClient

from app.ai.base import BaseLLMProvider


class _MockValidProvider(BaseLLMProvider):
    name = "mock-gemini"

    def is_configured(self) -> bool:
        return True

    def complete_json(self, system_prompt: str, user_prompt: str, max_tokens: int) -> dict:
        if "simple_english" in system_prompt:
            return {
                "simple_english": "Checks user value safely.",
                "detailed_technical": "Uses Python equality check.",
                "bengali_explanation": "এটি কোডটি পরীক্ষা করে।",
                "edge_cases": ["None input"],
                "efficiency_notes": "O(1)",
                "improvement_tips": ["Use is None"],
            }
        if "suggested_code" in system_prompt:
            return {
                "suggested_code": "def check(val):\n    if val is None:\n        return False\n    return True\n",
                "explanation": "Replaced == None with is None.",
                "expected_improvement": "Eliminates identity comparison issue.",
            }
        return {
            "summary": "Review complete.",
            "suspicions": [
                {
                    "title": "Possible unvalidated negative value",
                    "category": "Logical Errors",
                    "severity": "Medium",
                    "line_number": 999,  # Out-of-bounds line must be clamped cleanly
                    "description": "Negative numbers are not guarded.",
                    "why_it_matters": "Unexpected input domain.",
                    "suggested_fix": "Check val >= 0",
                    "confidence": 0.72,
                }
            ],
        }


def test_offline_explain_and_deterministic_fix_validation(client: TestClient, auth_headers: dict[str, str]):
    code = "def check(val):\n    if val == None:\n        return False\n    try:\n        return True\n    except:\n        return False\n"
    exp = client.post(
        "/api/ai/explain",
        headers=auth_headers,
        json={"code": code, "language": "python", "question": "What does this code do?", "include_bengali": True},
    )
    assert exp.status_code == 200
    exp_data = exp.json()
    assert exp_data["is_ai_generated"] is False
    assert exp_data["bengali_explanation"]
    assert "check" in exp_data["simple_english"]

    fix = client.post(
        "/api/ai/fix",
        headers=auth_headers,
        json={"code": code, "language": "python", "filename": "check.py"},
    )
    assert fix.status_code == 200
    fix_data = fix.json()
    assert "is None" in fix_data["suggested_code"]
    assert "except Exception" in fix_data["suggested_code"]
    assert fix_data["validation"]["passed"] is True
    assert fix_data["validation"]["resolved_issues"] >= 1


def test_mocked_llm_provider_distinguishes_ai_suspicions_and_clamps_lines(
    client: TestClient, auth_headers: dict[str, str], monkeypatch
):
    from app.ai import service as ai_service

    monkeypatch.setattr(ai_service, "resolve_active_provider", lambda _p=None: _MockValidProvider())

    res = client.post(
        "/api/analyze",
        headers=auth_headers,
        json={
            "code": "def check(val):\n    if val == None:\n        return False\n    return True\n",
            "language": "python",
            "filename": "check.py",
            "include_ai": True,
        },
    )
    assert res.status_code == 200
    issues = res.json()["issues"]
    ai_issues = [i for i in issues if i["detection_source"] == "ai_suspicion"]
    static_issues = [i for i in issues if i["detection_source"] == "static_analyzer"]
    assert len(ai_issues) == 1
    assert ai_issues[0]["line_number"] <= 4  # Out-of-bounds 999 clamped to file length
    assert len(static_issues) >= 1
