from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.analyzers.base import (
    Finding,
    compute_quality_score,
    deduplicate_findings,
    extract_snippet,
    normalize_language,
)
from app.analyzers.c_cpp_analyzer import analyze_c_cpp, available_c_cpp_tools
from app.analyzers.go_analyzer import analyze_go, available_go_tools
from app.analyzers.java_analyzer import analyze_java, available_java_tools
from app.analyzers.js_ts_analyzer import analyze_js_ts, available_js_ts_tools
from app.analyzers.ml_risk_scorer import ml_risk_classifier
from app.analyzers.php_analyzer import analyze_php, available_php_tools
from app.analyzers.python_analyzer import analyze_python, available_python_tools
from app.security.scanner import scan_security


@dataclass
class PipelineResult:
    language: str
    findings: List[Finding]
    tools_used: List[str]
    syntax_valid: bool
    quality_score: float
    ml_risk_score: float
    ml_risk_label: str
    ml_signals: List[str]
    lines_analyzed: int
    ai_provider_used: str = "offline"
    ai_notes: List[str] = field(default_factory=list)


def analyze_single_file(
    code: str,
    filename: str = "snippet.py",
    language: str = "auto",
    analysis_type: str = "full",
    ai_findings: Optional[List[Finding]] = None,
    ai_provider_used: str = "offline",
    ai_notes: Optional[List[str]] = None,
    run_external: bool = True,
) -> PipelineResult:
    """
    4-Layer Hybrid Code Analysis Pipeline:
      Layer 1: Language-specific static/AST/compiler analyzers
      Layer 2: Defensive security & suspicious pattern detectors
      Layer 3: ML risk scoring (Scikit-learn) + optional AI contextual suspicions
      Layer 4: Line validation, deduplication, and explicit source attribution
    """
    resolved_lang = normalize_language(language, filename, code)
    lines_analyzed = max(1, len(code.splitlines()))
    findings: List[Finding] = []
    tools_used: List[str] = []
    syntax_valid = True

    # Layer 1: Static & Compiler Diagnostics
    if resolved_lang == "python":
        py_findings, py_tools, syntax_valid = analyze_python(code, filename, run_external=run_external)
        findings.extend(py_findings)
        tools_used.extend(py_tools)
    elif resolved_lang in {"javascript", "typescript"}:
        js_findings, js_tools, syntax_valid = analyze_js_ts(
            code, filename, language=resolved_lang, run_external=run_external
        )
        findings.extend(js_findings)
        tools_used.extend(js_tools)
    elif resolved_lang == "java":
        java_findings, java_tools, syntax_valid = analyze_java(code, filename, run_external=run_external)
        findings.extend(java_findings)
        tools_used.extend(java_tools)
    elif resolved_lang in {"c", "cpp"}:
        cc_findings, cc_tools, syntax_valid = analyze_c_cpp(
            code, filename, language=resolved_lang, run_external=run_external
        )
        findings.extend(cc_findings)
        tools_used.extend(cc_tools)
    elif resolved_lang == "go":
        go_findings, go_tools, syntax_valid = analyze_go(code, filename, run_external=run_external)
        findings.extend(go_findings)
        tools_used.extend(go_tools)
    elif resolved_lang == "php":
        php_findings, php_tools, syntax_valid = analyze_php(code, filename, run_external=run_external)
        findings.extend(php_findings)
        tools_used.extend(php_tools)

    # Layer 2: Defensive Security & Pattern Scan
    if analysis_type in {"full", "security", "bugs"}:
        sec_findings, sec_tools = scan_security(code, filename=filename, language=resolved_lang)
        # Keep security findings cleanly categorized for Bug Detection vs Security Scanner
        for sf in sec_findings:
            if analysis_type == "bugs":
                sf.extra.setdefault("security_category", sf.category)
        findings.extend(sec_findings)
        for t in sec_tools:
            if t not in tools_used:
                tools_used.append(t)

    # Layer 3A: Local Scikit-learn ML Risk Classifier
    ml_res = ml_risk_classifier.score_code(code)
    tools_used.append("scikit_learn_risk_classifier")

    # Layer 3B: Optional Contextual AI Suspicions (never disguised as static findings)
    if ai_findings:
        for af in ai_findings:
            snippet, clamped = extract_snippet(code, af.line_number)
            af.line_number = clamped
            if not af.code_snippet:
                af.code_snippet = snippet
            if af.detection_source not in {"ai_suspicion", "unverified_recommendation"}:
                af.detection_source = "ai_suspicion"
            findings.append(af)

    # Layer 4: Line validation & deduplication
    deduped = deduplicate_findings(findings, total_lines=lines_analyzed)
    quality = compute_quality_score(deduped, lines_analyzed)

    return PipelineResult(
        language=resolved_lang,
        findings=deduped,
        tools_used=tools_used,
        syntax_valid=syntax_valid,
        quality_score=quality,
        ml_risk_score=ml_res.risk_probability,
        ml_risk_label=ml_res.risk_label,
        ml_signals=ml_res.contributing_signals,
        lines_analyzed=lines_analyzed,
        ai_provider_used=ai_provider_used,
        ai_notes=ai_notes or [],
    )


def get_language_capabilities() -> List[Dict[str, Any]]:
    py_tools = available_python_tools()
    js_tools = available_js_ts_tools()
    java_tools = available_java_tools()
    c_tools = available_c_cpp_tools("c")
    cpp_tools = available_c_cpp_tools("cpp")
    go_tools = available_go_tools()
    php_tools = available_php_tools()

    return [
        {
            "language": "python",
            "extensions": [".py"],
            "static_tools": ["python_ast", "ruff", "pylint", "bandit", "scikit_learn_risk_classifier"],
            "available_tools": py_tools + ["scikit_learn_risk_classifier"],
            "compiler_available": True,
            "support_level": "Full Static + AST + Security + ML + AI",
            "notes": "AST syntax/logic analysis, Ruff, Pylint, Bandit, and Scikit-learn risk scoring.",
        },
        {
            "language": "javascript",
            "extensions": [".js", ".jsx"],
            "static_tools": ["js_ts_structural_analyzer", "eslint", "defensive_security_rules"],
            "available_tools": js_tools + ["defensive_security_rules"],
            "compiler_available": "eslint" in js_tools,
            "support_level": "Structural + Security + AI" + (" + ESLint" if "eslint" in js_tools else ""),
            "notes": "Structural delimiter/pattern/security checks" + (" with live ESLint diagnostics." if "eslint" in js_tools else " (install eslint globally for external lint diagnostics)."),
        },
        {
            "language": "typescript",
            "extensions": [".ts", ".tsx"],
            "static_tools": ["js_ts_structural_analyzer", "tsc", "eslint", "defensive_security_rules"],
            "available_tools": js_tools + ["defensive_security_rules"],
            "compiler_available": "tsc" in js_tools,
            "support_level": "Structural + Security + AI" + (" + tsc" if "tsc" in js_tools else ""),
            "notes": "Structural & security checks" + (" with live TypeScript compiler diagnostics." if "tsc" in js_tools else " (TypeScript compiler fallback active)."),
        },
        {
            "language": "java",
            "extensions": [".java"],
            "static_tools": ["java_structural_analyzer", "javac", "defensive_security_rules"],
            "available_tools": java_tools + ["defensive_security_rules"],
            "compiler_available": "javac" in java_tools,
            "support_level": "Structural + Security + AI" + (" + javac" if "javac" in java_tools else " (Compiler Fallback)"),
            "notes": "Java compiler (`javac -Xlint:all`) active." if "javac" in java_tools else "JDK (`javac`) not found on host; structural & defensive security rules active.",
        },
        {
            "language": "c",
            "extensions": [".c", ".h"],
            "static_tools": ["c_cpp_structural_analyzer", "gcc", "clang", "defensive_security_rules"],
            "available_tools": c_tools + ["defensive_security_rules"],
            "compiler_available": any(t in c_tools for t in ("gcc", "clang")),
            "support_level": "Structural + Memory/UB + AI" + (" + Compiler" if any(t in c_tools for t in ("gcc", "clang")) else " (Compiler Fallback)"),
            "notes": "Compiler syntax/warning diagnostics active." if any(t in c_tools for t in ("gcc", "clang")) else "GCC/Clang not found on host; memory-safety, UB & security pattern checks active.",
        },
        {
            "language": "cpp",
            "extensions": [".cpp", ".hpp"],
            "static_tools": ["c_cpp_structural_analyzer", "g++", "clang++", "defensive_security_rules"],
            "available_tools": cpp_tools + ["defensive_security_rules"],
            "compiler_available": any(t in cpp_tools for t in ("g++", "clang")),
            "support_level": "Structural + Memory/UB + AI" + (" + Compiler" if any(t in cpp_tools for t in ("g++", "clang")) else " (Compiler Fallback)"),
            "notes": "C++ compiler syntax/warning diagnostics active." if any(t in cpp_tools for t in ("g++", "clang")) else "G++/Clang not found on host; memory-safety & security pattern checks active.",
        },
        {
            "language": "go",
            "extensions": [".go"],
            "static_tools": ["go_structural_analyzer", "go", "defensive_security_rules"],
            "available_tools": go_tools + ["defensive_security_rules"],
            "compiler_available": "go" in go_tools,
            "support_level": "Structural + Security + AI" + (" + go vet" if "go" in go_tools else " (Compiler Fallback)"),
            "notes": "Go compiler (`go vet`) active." if "go" in go_tools else "Go toolchain (`go`) not installed on host; structural, resource-leak & security checks active.",
        },
        {
            "language": "php",
            "extensions": [".php"],
            "static_tools": ["php_structural_analyzer", "php", "defensive_security_rules"],
            "available_tools": php_tools + ["defensive_security_rules"],
            "compiler_available": "php" in php_tools,
            "support_level": "Structural + Security + AI" + (" + php -l" if "php" in php_tools else " (Compiler Fallback)"),
            "notes": "PHP syntax linter (`php -l`) active." if "php" in php_tools else "PHP CLI (`php`) not installed on host; structural, XSS/SQLi/RCE & security rules active.",
        },
    ]
