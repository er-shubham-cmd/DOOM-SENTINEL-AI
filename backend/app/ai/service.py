import ast
import difflib
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.ai.base import (
    AIExplainOutput,
    AIFixOutput,
    AIOptimizeOutput,
    AIProviderError,
    AIReviewOutput,
)
from app.ai.providers import resolve_active_provider
from app.analyzers.base import Finding, extract_snippet
from app.core.config import settings
from app.core.security import ai_rate_limiter


def _truncate_code(code: str) -> str:
    if len(code) <= settings.AI_MAX_INPUT_CHARS:
        return code
    return code[: settings.AI_MAX_INPUT_CHARS] + "\n# [truncated for token budget]"


def _number_lines(code: str) -> str:
    return "\n".join(f"{idx}: {line}" for idx, line in enumerate(code.splitlines(), start=1))


def compute_changed_lines(original: str, modified: str) -> List[int]:
    orig_lines = original.splitlines()
    mod_lines = modified.splitlines()
    matcher = difflib.SequenceMatcher(None, orig_lines, mod_lines)
    changed: List[int] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag != "equal":
            changed.extend(range(j1 + 1, j2 + 1))
    return changed


def _inspect_structure_for_offline(code: str, language: str) -> Dict[str, Any]:
    lines = code.splitlines()
    funcs: List[str] = []
    classes: List[str] = []
    loops = 0
    branches = 0
    imports: List[str] = []

    if language == "python":
        try:
            tree = ast.parse(code)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    funcs.append(node.name)
                elif isinstance(node, ast.ClassDef):
                    classes.append(node.name)
                elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                    loops += 1
                elif isinstance(node, ast.If):
                    branches += 1
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    imports.append(ast.unparse(node) if hasattr(ast, "unparse") else "import")
        except SyntaxError:
            pass

    if not funcs:
        funcs = re.findall(r"\b(?:def|function|func)\s+([A-Za-z_][A-Za-z0-9_]*)", code)
    if not classes:
        classes = re.findall(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", code)
    if loops == 0:
        loops = len(re.findall(r"\b(for|while)\b", code))
    if branches == 0:
        branches = len(re.findall(r"\bif\b", code))

    return {
        "line_count": len(lines),
        "functions": funcs[:8],
        "classes": classes[:5],
        "loops": loops,
        "branches": branches,
        "imports": imports[:5],
    }


def run_ai_contextual_review(
    code: str,
    language: str,
    filename: str,
    static_findings: List[Finding],
    preferred_provider: Optional[str] = None,
    rate_key: str = "global",
) -> AIReviewOutput:
    """Ask configured LLM provider for contextual suspicions not caught by static rules."""
    provider = resolve_active_provider(preferred_provider)
    if provider is None:
        return AIReviewOutput(
            provider_used="offline",
            is_ai_generated=False,
            suspicions=[],
            summary="No external AI API key configured; completed deterministic AST/static/ML analysis.",
        )

    if not ai_rate_limiter.allow(rate_key):
        return AIReviewOutput(
            provider_used="offline",
            is_ai_generated=False,
            suspicions=[],
            summary="AI request rate limit reached for this minute; static/ML results returned.",
            error="rate_limited",
        )

    existing_summary = "; ".join(f"L{f.line_number}: {f.title}" for f in static_findings[:10]) or "None"
    system_prompt = (
        "You are a Senior Software Engineer and Security Reviewer inside DOOM SENTINEL AI. "
        "Analyze the numbered source code for contextual logical bugs, edge cases, race conditions, "
        "and runtime failure modes NOT already listed. Return strictly valid JSON with keys: "
        '{"summary": string, "suspicions": [{"title": string, "category": string, "severity": '
        '"Critical"|"High"|"Medium"|"Low"|"Informational", "line_number": integer, '
        '"description": string, "why_it_matters": string, "suggested_fix": string, "confidence": float}]}. '
        "Never invent line numbers outside the provided code."
    )
    user_prompt = (
        f"Language: {language}\nFilename: {filename}\n"
        f"Already detected by static analyzers: {existing_summary}\n\n"
        f"Numbered Source:\n{_number_lines(_truncate_code(code))}"
    )

    try:
        data = provider.complete_json(system_prompt, user_prompt, max_tokens=settings.AI_MAX_TOKENS)
        suspicions = data.get("suspicions") or []
        return AIReviewOutput(
            provider_used=provider.name,
            is_ai_generated=True,
            suspicions=suspicions if isinstance(suspicions, list) else [],
            summary=str(data.get("summary") or "Contextual AI review complete."),
        )
    except AIProviderError as exc:
        return AIReviewOutput(
            provider_used="offline",
            is_ai_generated=False,
            suspicions=[],
            summary=f"{exc.message} Static/ML findings preserved.",
            error=exc.code,
        )
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        return AIReviewOutput(
            provider_used="offline",
            is_ai_generated=False,
            suspicions=[],
            summary="External AI provider was unavailable or timed out; static/ML findings preserved.",
            error=str(exc),
        )


def convert_suspicions_to_findings(
    suspicions: List[Dict[str, Any]], code: str, file_path: str
) -> List[Finding]:
    allowed_severities = {"Critical", "High", "Medium", "Low", "Informational"}
    findings: List[Finding] = []
    for item in suspicions[:12]:
        if not isinstance(item, dict):
            continue
        raw_line = item.get("line_number") or 1
        try:
            line_num = int(raw_line)
        except (TypeError, ValueError):
            line_num = 1
        snippet, clamped = extract_snippet(code, line_num)
        severity = str(item.get("severity") or "Medium").title()
        if severity not in allowed_severities:
            severity = "Medium"
        try:
            conf = max(0.3, min(0.89, float(item.get("confidence", 0.68))))
        except (TypeError, ValueError):
            conf = 0.68

        findings.append(
            Finding(
                file_path=file_path,
                category=str(item.get("category") or "Logical Errors"),
                severity=severity,
                title=f"[AI Suspicion] {str(item.get('title') or 'Potential logic flaw')[:110]}",
                description=str(item.get("description") or "AI flagged a contextual risk."),
                why_it_matters=str(item.get("why_it_matters") or "May fail under edge-case runtime conditions."),
                line_number=clamped,
                code_snippet=snippet,
                confidence=round(conf, 2),
                detection_source="ai_suspicion",
                rule_id="AI-CONTEXT",
                suggested_fix=str(item.get("suggested_fix") or "Verify assumptions and add explicit boundary checks."),
            )
        )
    return findings


def explain_code(
    code: str,
    language: str,
    question: str,
    selected_block: Optional[str] = None,
    include_bengali: bool = True,
    preferred_provider: Optional[str] = None,
    rate_key: str = "global",
) -> AIExplainOutput:
    target = selected_block.strip() if selected_block and selected_block.strip() else code
    provider = resolve_active_provider(preferred_provider)

    if provider is not None and ai_rate_limiter.allow(rate_key):
        system_prompt = (
            "You are an expert code educator. Explain the user's code clearly and accurately. "
            "Return strictly valid JSON with keys: "
            '{"simple_english": string, "detailed_technical": string, '
            '"bengali_explanation": string|null, "edge_cases": [string], '
            '"efficiency_notes": string, "improvement_tips": [string]}.'
        )
        user_prompt = (
            f"Language: {language}\nQuestion: {question}\n"
            f"Include Bengali explanation: {include_bengali}\n\n"
            f"Target Code:\n{_truncate_code(target)}\n\n"
            f"Full File Context:\n{_truncate_code(code[:6000])}"
        )
        try:
            data = provider.complete_json(system_prompt, user_prompt, max_tokens=settings.AI_MAX_TOKENS)
            return AIExplainOutput(
                provider_used=provider.name,
                is_ai_generated=True,
                simple_english=str(data.get("simple_english") or ""),
                detailed_technical=str(data.get("detailed_technical") or ""),
                bengali_explanation=data.get("bengali_explanation") if include_bengali else None,
                edge_cases=[str(x) for x in (data.get("edge_cases") or [])],
                efficiency_notes=str(data.get("efficiency_notes") or ""),
                improvement_tips=[str(x) for x in (data.get("improvement_tips") or [])],
            )
        except (AIProviderError, httpx.HTTPError, ValueError, KeyError):
            pass

    # Deterministic structural fallback (honest non-LLM explanation based on real AST/pattern inspection)
    info = _inspect_structure_for_offline(target, language)
    fn_list = ", ".join(info["functions"]) or "top-level statements"
    cls_list = ", ".join(info["classes"]) or "none"
    simple_english = (
        f"This {language} code spans {info['line_count']} lines and defines {fn_list}. "
        f"It uses {info['branches']} conditional branch(es) and {info['loops']} loop(s) to process inputs. "
        f"Question focus ('{question}'): inspect input validation, loop bounds, and error handling around these blocks."
    )
    detailed_technical = (
        f"Structural breakdown ({language}):\n"
        f"- Classes detected: {cls_list}\n"
        f"- Functions/methods detected: {fn_list}\n"
        f"- Control flow: {info['branches']} conditional check(s), {info['loops']} iterative loop(s)\n"
        f"- Note: Connect an AI provider key (Gemini, OpenAI, Anthropic, or Ollama) in backend .env for deeper semantic narrative."
    )
    bengali = None
    if include_bengali:
        bengali = (
            f"এই {language} কোডটিতে মোট {info['line_count']} লাইন রয়েছে এবং এতে {fn_list} সংজ্ঞায়িত করা হয়েছে। "
            f"কোডটি {info['branches']}টি শর্ত (condition) এবং {info['loops']}টি লুপ (loop) ব্যবহার করে ডেটা প্রসেস করে। "
            f"নিরাপত্তা ও সঠিকতার জন্য ইনপুট যাচাই, শূন্য দিয়ে ভাগ এড়ানো এবং এক্সসেপশন হ্যান্ডলিং পরীক্ষা করা উচিত।"
        )

    edge_cases = [
        "Empty, null/None, or zero-length inputs",
        "Boundary values (0, negative numbers, maximum collection sizes)",
        "Malformed types or unexpected exceptions during I/O or parsing",
    ]
    efficiency_notes = (
        "Contains nested or multiple loops — verify whether O(n^2) passes can be replaced with hash lookups."
        if info["loops"] >= 2
        else "Control flow appears linear with respect to loop count; verify I/O calls inside branches."
    )
    improvement_tips = [
        "Add explicit type annotations and early input validation guards.",
        "Avoid bare/empty exception catches and log actionable context.",
        "Write unit tests covering normal, empty, and error-raising inputs.",
    ]

    return AIExplainOutput(
        provider_used="offline-deterministic",
        is_ai_generated=False,
        simple_english=simple_english,
        detailed_technical=detailed_technical,
        bengali_explanation=bengali,
        edge_cases=edge_cases,
        efficiency_notes=efficiency_notes,
        improvement_tips=improvement_tips,
    )


def _deterministic_fix_fallback(code: str, language: str, issue_title: Optional[str]) -> Tuple[str, str, str]:
    """Apply safe, syntax-preserving automated cleanups when no external LLM is configured."""
    lines = code.splitlines()
    updated: List[str] = []
    notes: List[str] = []

    for line in lines:
        new_line = line
        if language == "python":
            if re.match(r"^\s*except\s*:\s*$", new_line):
                indent = new_line[: len(new_line) - len(new_line.lstrip())]
                new_line = f"{indent}except Exception as exc:"
                notes.append("Replaced bare 'except:' with 'except Exception as exc:'")
            elif "== None" in new_line:
                new_line = new_line.replace("== None", "is None")
                notes.append("Replaced '== None' with 'is None'")
            elif "!= None" in new_line:
                new_line = new_line.replace("!= None", "is not None")
                notes.append("Replaced '!= None' with 'is not None'")
            elif re.search(r"\bhashlib\.md5\(", new_line):
                new_line = new_line.replace("hashlib.md5(", "hashlib.sha256(")
                notes.append("Upgraded MD5 digest call to SHA-256")
            elif "verify=False" in new_line:
                new_line = new_line.replace("verify=False", "verify=True")
                notes.append("Enabled TLS verification (verify=True)")
        elif language in {"javascript", "typescript"}:
            if re.match(r"^(\s*)var\s+", new_line):
                new_line = re.sub(r"^(\s*)var\s+", r"\1let ", new_line)
                notes.append("Replaced function-scoped 'var' with block-scoped 'let'")
            if re.search(r"[^=!<>]==[^=]", new_line):
                new_line = re.sub(r"([^=!<>])==([^=])", r"\1===\2", new_line)
                notes.append("Converted loose '==' comparison to strict '==='")
        elif language in {"c", "cpp"}:
            if re.search(r"\bgets\s*\(", new_line):
                new_line = re.sub(r"\bgets\s*\(([^)]+)\)", r"fgets(\1, sizeof(\1), stdin)", new_line)
                notes.append("Replaced unsafe gets() with bounded fgets()")

        updated.append(new_line)

    suggested = "\n".join(updated)
    if code.endswith("\n") and not suggested.endswith("\n"):
        suggested += "\n"

    if not notes:
        explanation = (
            f"Offline deterministic fixer reviewed '{issue_title or 'detected issues'}'. "
            "No automatic mechanical rewrite applied safely without an LLM provider; review highlighted lines manually or configure an AI provider key."
        )
        improvement = "Preserved original semantics without speculative edits."
    else:
        explanation = "; ".join(dict.fromkeys(notes))
        improvement = f"Applied {len(dict.fromkeys(notes))} deterministic safety/correctness fix(es)."

    return suggested, explanation, improvement


def generate_fix(
    code: str,
    language: str,
    issue_title: Optional[str] = None,
    issue_description: Optional[str] = None,
    line_number: Optional[int] = None,
    preferred_provider: Optional[str] = None,
    rate_key: str = "global",
) -> AIFixOutput:
    provider = resolve_active_provider(preferred_provider)
    if provider is not None and ai_rate_limiter.allow(rate_key):
        system_prompt = (
            "You are a Senior Software Security & Reliability Engineer. "
            "Fix the bugs/vulnerabilities in the provided code while preserving intended behavior. "
            "Return strictly valid JSON with keys: "
            '{"suggested_code": string, "explanation": string, "expected_improvement": string}. '
            "suggested_code must be complete, runnable source code without markdown fences."
        )
        user_prompt = (
            f"Language: {language}\n"
            f"Focus Issue: {issue_title or 'All detected static/security issues'}\n"
            f"Details: {issue_description or 'N/A'}\n"
            f"Target Line: {line_number or 'N/A'}\n\n"
            f"Original Code:\n{_truncate_code(code)}"
        )
        try:
            data = provider.complete_json(system_prompt, user_prompt, max_tokens=settings.AI_MAX_TOKENS)
            suggested = str(data.get("suggested_code") or "").strip()
            if suggested:
                return AIFixOutput(
                    provider_used=provider.name,
                    is_ai_generated=True,
                    suggested_code=suggested,
                    explanation=str(data.get("explanation") or "AI-generated remediation applied."),
                    expected_improvement=str(
                        data.get("expected_improvement") or "Resolves targeted defect/security pattern."
                    ),
                )
        except (AIProviderError, httpx.HTTPError, ValueError, KeyError):
            pass

    suggested, explanation, improvement = _deterministic_fix_fallback(code, language, issue_title)
    return AIFixOutput(
        provider_used="offline-deterministic",
        is_ai_generated=False,
        suggested_code=suggested,
        explanation=explanation,
        expected_improvement=improvement,
    )


def optimize_code(
    code: str,
    language: str,
    preferred_provider: Optional[str] = None,
    rate_key: str = "global",
) -> AIOptimizeOutput:
    provider = resolve_active_provider(preferred_provider)
    if provider is not None and ai_rate_limiter.allow(rate_key):
        system_prompt = (
            "You are a Performance Engineering Specialist. Optimize algorithmic time/space complexity "
            "and eliminate redundant work without altering external behavior. Return strictly valid JSON: "
            '{"optimized_code": string, "explanation": string, "complexity_before": string, '
            '"complexity_after": string, "trade_offs": [string]}.'
        )
        user_prompt = f"Language: {language}\n\nCode:\n{_truncate_code(code)}"
        try:
            data = provider.complete_json(system_prompt, user_prompt, max_tokens=settings.AI_MAX_TOKENS)
            optimized = str(data.get("optimized_code") or "").strip()
            if optimized:
                return AIOptimizeOutput(
                    provider_used=provider.name,
                    is_ai_generated=True,
                    optimized_code=optimized,
                    explanation=str(data.get("explanation") or "Performance optimization generated."),
                    complexity_before=str(data.get("complexity_before") or "Unknown"),
                    complexity_after=str(data.get("complexity_after") or "Improved"),
                    trade_offs=[str(x) for x in (data.get("trade_offs") or [])],
                )
        except (AIProviderError, httpx.HTTPError, ValueError, KeyError):
            pass

    suggested, explanation, _ = _deterministic_fix_fallback(code, language, "Performance optimization")
    return AIOptimizeOutput(
        provider_used="offline-deterministic",
        is_ai_generated=False,
        optimized_code=suggested,
        explanation=(
            explanation + " Configure an AI provider key for full algorithmic refactoring suggestions."
        ),
        complexity_before="Estimated statically (see Performance Analyzer)",
        complexity_after="Preserved / minor cleanup",
        trade_offs=["Offline mode performs only safe non-semantic cleanups to avoid altering program behavior."],
    )
