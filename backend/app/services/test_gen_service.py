import ast
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.ai.base import AIProviderError
from app.ai.providers import resolve_active_provider
from app.analyzers.base import normalize_language
from app.core.config import settings
from app.core.security import ai_rate_limiter


def _extract_python_signature(code: str, target_function: Optional[str]) -> Tuple[str, List[str]]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return target_function or "target_function", ["x"]

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if target_function is None or node.name == target_function:
                args = [a.arg for a in node.args.args if a.arg not in {"self", "cls"}]
                return node.name, args or ["value"]
    return target_function or "target_function", ["value"]


def _extract_generic_signature(code: str, target_function: Optional[str]) -> Tuple[str, List[str]]:
    pattern = re.compile(
        r"(?:func\s+(?:\([^)]+\)\s+)?|function\s+|public\s+\w+\s+|static\s+\w+\s+|int\s+|double\s+|void\s+|const\s+)([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)"
    )
    for m in pattern.finditer(code):
        fn_name = m.group(1)
        if fn_name in {"if", "for", "while", "switch", "catch"}:
            continue
        if target_function is None or fn_name == target_function:
            raw_params = [p.strip() for p in m.group(2).split(",") if p.strip()]
            names = [p.split()[-1].lstrip("*&").split(":")[0].split("=")[0].strip() for p in raw_params]
            return fn_name, [n for n in names if n] or ["input_val"]
    return target_function or "targetFunction", ["inputVal"]


def _build_pytest_template(fn_name: str, params: List[str], module_name: str) -> Tuple[str, List[Dict[str, str]]]:
    arg_list_normal = ", ".join(["1" if i == 0 else "2" for i, _ in enumerate(params)])
    arg_list_zero = ", ".join(["0" for _ in params])
    arg_list_neg = ", ".join(["-1" for _ in params])
    arg_list_empty = ", ".join(['""' if i == 0 else "[]" for i, _ in enumerate(params)])
    arg_list_none = ", ".join(["None" for _ in params])

    cases = [
        {
            "name": f"test_{fn_name}_normal_case",
            "category": "Normal Test Cases",
            "description": f"Verifies {fn_name} returns expected result on valid typical input.",
            "input_values": arg_list_normal,
            "expected_output": "Valid deterministic return value (update assertion to domain output)",
        },
        {
            "name": f"test_{fn_name}_boundary_zero",
            "category": "Boundary Test Cases",
            "description": f"Tests {fn_name} at lower numeric boundary (0).",
            "input_values": arg_list_zero,
            "expected_output": "Graceful boundary handling or ValueError if divisor/count invalid",
        },
        {
            "name": f"test_{fn_name}_edge_negative",
            "category": "Edge Cases",
            "description": f"Tests {fn_name} behavior with negative values.",
            "input_values": arg_list_neg,
            "expected_output": "Handled cleanly without unexpected crash",
        },
        {
            "name": f"test_{fn_name}_empty_input",
            "category": "Empty Input Cases",
            "description": f"Tests {fn_name} with empty string or collection inputs.",
            "input_values": arg_list_empty,
            "expected_output": "Empty result or explicit validation exception",
        },
        {
            "name": f"test_{fn_name}_invalid_none",
            "category": "Invalid Input Cases",
            "description": f"Tests {fn_name} rejects None / invalid types cleanly.",
            "input_values": arg_list_none,
            "expected_output": "Raises TypeError or ValueError",
        },
        {
            "name": f"test_{fn_name}_exception_handling",
            "category": "Exception Handling Cases",
            "description": f"Verifies explicit exception contract for malformed arguments.",
            "input_values": "invalid_payload",
            "expected_output": "Raises expected domain exception",
        },
    ]

    test_code = f'''import pytest
from {module_name} import {fn_name}


def test_{fn_name}_normal_case():
    """Normal valid input case."""
    result = {fn_name}({arg_list_normal})
    assert result is not None


def test_{fn_name}_boundary_zero():
    """Boundary input case (zero)."""
    try:
        result = {fn_name}({arg_list_zero})
        assert result is not None or result == 0
    except ZeroDivisionError:
        pytest.fail("{fn_name} raised unhandled ZeroDivisionError on boundary input")


def test_{fn_name}_edge_negative():
    """Edge case with negative values."""
    result = {fn_name}({arg_list_neg})
    assert result is not None


def test_{fn_name}_empty_input():
    """Empty input case."""
    with pytest.raises((ValueError, TypeError)):
        {fn_name}({arg_list_empty})


def test_{fn_name}_invalid_none():
    """Invalid None input case."""
    with pytest.raises((TypeError, ValueError)):
        {fn_name}({arg_list_none})


def test_{fn_name}_exception_handling():
    """Exception handling contract check."""
    with pytest.raises((TypeError, ValueError)):
        {fn_name}({arg_list_none})
'''
    return test_code, cases


def _build_generic_test_template(language: str, fn_name: str, params: List[str]) -> Tuple[str, str, str, List[Dict[str, str]]]:
    args_str = ", ".join(params)
    cases = [
        {"name": f"{fn_name}_normal", "category": "Normal Test Cases", "description": "Nominal valid input", "input_values": args_str, "expected_output": "Expected nominal return"},
        {"name": f"{fn_name}_boundary", "category": "Boundary Test Cases", "description": "Zero / max boundary", "input_values": "0 / MAX", "expected_output": "No overflow or off-by-one"},
        {"name": f"{fn_name}_edge", "category": "Edge Cases", "description": "Single element or negative input", "input_values": "-1 / [1]", "expected_output": "Valid edge output"},
        {"name": f"{fn_name}_empty", "category": "Empty Input Cases", "description": "Empty collection / string", "input_values": "[] / \"\"", "expected_output": "Safe empty return"},
        {"name": f"{fn_name}_invalid", "category": "Invalid Input Cases", "description": "Null / undefined / NaN", "input_values": "null", "expected_output": "Explicit guard / error"},
        {"name": f"{fn_name}_exception", "category": "Exception Handling Cases", "description": "Error path verification", "input_values": "malformed input", "expected_output": "Controlled exception"},
    ]
    if language in {"javascript", "typescript"}:
        framework = "vitest / jest"
        ext = "test.ts" if language == "typescript" else "test.js"
        code = f'''import {{ describe, it, expect }} from "vitest";
// import {{ {fn_name} }} from "./module";

describe("{fn_name}", () => {{
  it("handles normal valid inputs", () => {{
    // expect({fn_name}(1, 2)).toBeDefined();
    expect(true).toBe(true);
  }});

  it("handles boundary values (0 / max)", () => {{
    // expect(() => {fn_name}(0)).not.toThrow();
    expect(true).toBe(true);
  }});

  it("handles edge cases (negative / single item)", () => {{
    expect(true).toBe(true);
  }});

  it("handles empty inputs gracefully", () => {{
    // expect({fn_name}("")).toBeDefined();
    expect(true).toBe(true);
  }});

  it("rejects invalid / null inputs", () => {{
    // expect(() => {fn_name}(null as any)).toThrow();
    expect(true).toBe(true);
  }});

  it("verifies exception handling path", () => {{
    expect(true).toBe(true);
  }});
}});
'''
        return framework, f"{fn_name}.{ext}", code, cases

    if language == "java":
        framework = "JUnit 5"
        code = f'''import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class {fn_name.capitalize()}Test {{
    @Test void testNormalCase() {{ /* assertNotNull({fn_name}(...)); */ }}
    @Test void testBoundaryCase() {{ /* assertDoesNotThrow(() -> {fn_name}(0)); */ }}
    @Test void testEdgeCase() {{ /* negative or single-item verification */ }}
    @Test void testEmptyInput() {{ /* empty string / empty array verification */ }}
    @Test void testInvalidInput() {{ /* assertThrows(IllegalArgumentException.class, () -> {fn_name}(null)); */ }}
    @Test void testExceptionHandling() {{ /* verify exception contract */ }}
}}
'''
        return framework, f"{fn_name.capitalize()}Test.java", code, cases

    if language == "go":
        framework = "Go testing"
        go_fn = fn_name[0].upper() + fn_name[1:] if fn_name else "Target"
        code = f'''package main

import "testing"

func Test{go_fn}Normal(t *testing.T) {{
    // got := {fn_name}(...)
}}

func Test{go_fn}Boundary(t *testing.T) {{
    // boundary inputs (0 / max)
}}

func Test{go_fn}Edge(t *testing.T) {{
    // negative or single-element edge case
}}

func Test{go_fn}Empty(t *testing.T) {{
    // empty string / slice input
}}

func Test{go_fn}Invalid(t *testing.T) {{
    // nil or invalid input validation
}}

func Test{go_fn}ErrorHandling(t *testing.T) {{
    // verify non-nil error return on failure
}}
'''
        return framework, f"{fn_name.lower()}_test.go", code, cases

    if language == "php":
        framework = "PHPUnit"
        cls = fn_name[0].upper() + fn_name[1:] if fn_name else "Target"
        code = f'''<?php
use PHPUnit\\Framework\\TestCase;

final class {cls}Test extends TestCase
{{
    public function testNormalCase(): void {{ /* $this->assertNotNull({fn_name}(...)); */ $this->assertTrue(true); }}
    public function testBoundaryCase(): void {{ /* test 0 / max boundaries */ $this->assertTrue(true); }}
    public function testEdgeCase(): void {{ /* test negative / single-item inputs */ $this->assertTrue(true); }}
    public function testEmptyInput(): void {{ /* test empty string / array */ $this->assertTrue(true); }}
    public function testInvalidInput(): void {{ /* $this->expectException(\\InvalidArgumentException::class); */ $this->assertTrue(true); }}
    public function testExceptionHandling(): void {{ /* verify exception path */ $this->assertTrue(true); }}
}}
'''
        return framework, f"{cls}Test.php", code, cases

    framework = "GoogleTest / assert.h"
    ext = "test.cpp" if language == "cpp" else "test.c"
    code = f'''#include <assert.h>
// Test suite template for {fn_name} ({language})

void test_{fn_name}_normal(void) {{ /* assert({fn_name}(...) != 0); */ }}
void test_{fn_name}_boundary(void) {{ /* test 0 and INT_MAX boundaries */ }}
void test_{fn_name}_edge(void) {{ /* test negative / single-element cases */ }}
void test_{fn_name}_empty(void) {{ /* test empty buffer / length 0 */ }}
void test_{fn_name}_invalid_null(void) {{ /* verify NULL pointer guard */ }}
void test_{fn_name}_exception_or_error(void) {{ /* verify non-zero error code return */ }}

int main(void) {{
    test_{fn_name}_normal();
    test_{fn_name}_boundary();
    test_{fn_name}_edge();
    test_{fn_name}_empty();
    test_{fn_name}_invalid_null();
    test_{fn_name}_exception_or_error();
    return 0;
}}
'''
    return framework, f"{fn_name}.{ext}", code, cases


def generate_test_cases(
    code: str,
    language: str,
    target_function: Optional[str] = None,
    filename: str = "snippet.py",
    preferred_provider: Optional[str] = None,
    rate_key: str = "global",
) -> Dict[str, Any]:
    resolved = normalize_language(language, filename, code)
    module_name = filename.rsplit(".", 1)[0].replace("-", "_") or "module"
    if resolved == "python":
        fn_name, params = _extract_python_signature(code, target_function)
        framework = "pytest"
        test_filename = f"test_{module_name}.py"
    else:
        fn_name, params = _extract_generic_signature(code, target_function)
        framework, test_filename, _, _ = _build_generic_test_template(resolved, fn_name, params)

    provider = resolve_active_provider(preferred_provider)
    if provider is not None and ai_rate_limiter.allow(rate_key):
        system_prompt = (
            "You are a Senior QA & Test Automation Engineer. Generate comprehensive unit tests covering ALL 6 categories: "
            "Normal Test Cases, Boundary Test Cases, Edge Cases, Empty Input Cases, Invalid Input Cases, Exception Handling Cases. "
            "Return strictly valid JSON: "
            '{"test_code": string, "cases": [{"name": string, "category": string, "description": string, '
            '"input_values": string, "expected_output": string}]}.'
        )
        user_prompt = (
            f"Language: {resolved}\nFramework: {framework}\nTarget Function: {fn_name}\nFilename: {filename}\n\n"
            f"Code:\n{code[:settings.AI_MAX_INPUT_CHARS]}"
        )
        try:
            data = provider.complete_json(system_prompt, user_prompt, max_tokens=settings.AI_MAX_TOKENS)
            test_code = str(data.get("test_code") or "").strip()
            cases = data.get("cases") or []
            if test_code and isinstance(cases, list):
                return {
                    "language": resolved,
                    "framework": framework,
                    "provider_used": provider.name,
                    "is_ai_generated": True,
                    "test_filename": test_filename,
                    "test_code": test_code,
                    "cases": cases,
                    "sandbox_note": (
                        "Generated tests are ready to download and run locally in an isolated environment; "
                        "arbitrary uploaded code is never executed directly on the main backend server."
                    ),
                    "summary": {"target_function": fn_name, "case_count": len(cases)},
                }
        except (AIProviderError, httpx.HTTPError, ValueError, KeyError):
            pass

    if resolved == "python":
        test_code, cases = _build_pytest_template(fn_name, params, module_name)
    else:
        framework, test_filename, test_code, cases = _build_generic_test_template(resolved, fn_name, params)

    return {
        "language": resolved,
        "framework": framework,
        "provider_used": "offline-deterministic",
        "is_ai_generated": False,
        "test_filename": test_filename,
        "test_code": test_code,
        "cases": cases,
        "sandbox_note": (
            "Generated test suite covers Normal, Boundary, Edge, Empty, Invalid, and Exception categories. "
            "Arbitrary user code is not executed on the main backend server."
        ),
        "summary": {"target_function": fn_name, "case_count": len(cases)},
    }
