import os
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional, Tuple

from app.analyzers.base import Finding, extract_snippet
from app.analyzers.js_ts_analyzer import _check_balanced_delimiters
from app.core.config import settings


def _find_c_cpp_compiler(language: str) -> Optional[str]:
    candidates = ("g++", "clang++", "clang") if language == "cpp" else ("gcc", "clang")
    for binary in candidates:
        found = shutil.which(binary)
        if found:
            return found
    return None


def available_c_cpp_tools(language: str = "cpp") -> List[str]:
    tools = ["c_cpp_structural_analyzer"]
    for binary in ("gcc", "g++", "clang", "clang-tidy"):
        if shutil.which(binary):
            tools.append(binary)
    return tools


def _run_compiler_syntax_only(code: str, file_path: str, language: str) -> Tuple[List[Finding], Optional[str]]:
    compiler = _find_c_cpp_compiler(language)
    if not compiler:
        return [], None
    suffix = ".cpp" if language == "cpp" else ".c"
    fd, temp_path = tempfile.mkstemp(suffix=suffix, prefix="acg_c_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(code)
        proc = subprocess.run(
            [compiler, "-fsyntax-only", "-Wall", "-Wextra", temp_path],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        findings: List[Finding] = []
        pattern = re.compile(r":(\d+):\d+:\s+(error|fatal error|warning):\s+(.+)$")
        for line in (proc.stderr + "\n" + proc.stdout).splitlines():
            m = pattern.search(line)
            if not m:
                continue
            line_num = int(m.group(1))
            kind = m.group(2)
            msg = m.group(3).strip()
            sev = "Critical" if "error" in kind else "Medium"
            cat = "Syntax Errors" if "error" in kind else "Memory Management Risks"
            if "unused" in msg.lower():
                cat = "Unused Variables"
                sev = "Low"
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category=cat,
                    severity=sev,
                    title=f"{os.path.basename(compiler)} {kind}: {msg[:85]}",
                    description=msg,
                    why_it_matters="Reported directly by the C/C++ compiler diagnostics (-fsyntax-only -Wall -Wextra).",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.98,
                    detection_source="compiler_diagnostic",
                    rule_id="CC-DIAG",
                    suggested_fix="Address the compiler warning or error on the flagged line.",
                )
            )
        return findings[:25], os.path.basename(compiler)
    except (subprocess.SubprocessError, OSError):
        return [], None
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


def analyze_c_cpp(
    code: str, file_path: str = "main.cpp", language: str = "cpp", run_external: bool = True
) -> Tuple[List[Finding], List[str], bool]:
    findings: List[Finding] = []
    tools_used = ["c_cpp_structural_analyzer"]
    syntax_valid = True

    delim_err = _check_balanced_delimiters(code, file_path)
    if delim_err:
        delim_err.rule_id = "CC-SYNTAX-DELIM"
        findings.append(delim_err)
        syntax_valid = False

    if run_external:
        comp_findings, comp_name = _run_compiler_syntax_only(code, file_path, language)
        if comp_name:
            tools_used.append(comp_name)
        if any(f.severity == "Critical" for f in comp_findings):
            syntax_valid = False
        findings.extend(comp_findings)

    lines = code.splitlines()
    malloc_vars: dict[str, int] = {}
    freed_vars: set[str] = set()

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # Dangerous unbounded buffer functions
        unsafe_fn = re.search(r"\b(gets|strcpy|strcat|sprintf|vsprintf)\s*\(", stripped)
        if unsafe_fn:
            fn_name = unsafe_fn.group(1)
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Memory Management Risks",
                    severity="Critical",
                    title=f"Unsafe unbounded C function '{fn_name}()'",
                    description=f"'{fn_name}()' does not perform destination buffer bounds checking.",
                    why_it_matters="Buffer overflows lead to memory corruption, crashes, and arbitrary code execution.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.97,
                    detection_source="pattern_detector",
                    rule_id=f"CC-UNSAFE-{fn_name.upper()}",
                    suggested_fix="Replace with bounded alternatives (`fgets`, `strncpy`/`snprintf`, or `std::string`).",
                )
            )

        # Format string risk: printf(var) without format literal
        fmt_risk = re.search(r"\bprintf\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)\s*;", stripped)
        if fmt_risk:
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity="High",
                    title="Potential format string vulnerability in printf()",
                    description=f"Variable '{fmt_risk.group(1)}' is passed directly as format string.",
                    why_it_matters="User-controlled format specifiers (%n, %x, %s) can leak stack memory or crash.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="pattern_detector",
                    rule_id="CC-FORMAT-STRING",
                    suggested_fix=f'Use `printf("%s", {fmt_risk.group(1)});` instead.',
                )
            )

        # Assignment inside if(...)
        if re.search(r"\bif\s*\(\s*[A-Za-z_][A-Za-z0-9_.\[\]>-]*\s*=\s*[^=]", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Incorrect Conditions",
                    severity="High",
                    title="Assignment '=' inside 'if' condition",
                    description="Single '=' assigns a value inside the condition instead of comparing with '=='.",
                    why_it_matters="Usually a typo that causes the branch to evaluate the assigned value instead of equality.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.89,
                    detection_source="pattern_detector",
                    rule_id="CC-ASSIGN-IF",
                    suggested_fix="Use `==` for equality comparison or wrap intentional assignment in extra parentheses.",
                )
            )

        # Track malloc/calloc allocations & frees
        alloc_match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:\([^)]+\)\s*)?(?:malloc|calloc)\s*\(", stripped)
        if alloc_match:
            var_name = alloc_match.group(1)
            malloc_vars[var_name] = idx
            next_block = "\n".join(lines[idx : min(len(lines), idx + 4)])
            if var_name not in next_block or ("NULL" not in next_block and "nullptr" not in next_block and f"!{var_name}" not in next_block):
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=file_path,
                        category="Null Reference Risks",
                        severity="Medium",
                        title=f"Unchecked heap allocation for '{var_name}'",
                        description="Return value of malloc/calloc is not checked for NULL before dereferencing.",
                        why_it_matters="If allocation fails, dereferencing NULL triggers immediate segmentation fault.",
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.84,
                        detection_source="pattern_detector",
                        rule_id="CC-MALLOC-NULL",
                        suggested_fix=f"Check `if ({var_name} == NULL)` immediately after allocation.",
                    )
                )

        free_match = re.search(r"\bfree\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)", stripped)
        if free_match:
            freed_vars.add(free_match.group(1))
        else:
            for fv in freed_vars:
                if re.search(rf"\b{re.escape(fv)}\s*(?:->|\[)|(?<!\w)\*{re.escape(fv)}\b", stripped):
                    snippet, clamped = extract_snippet(code, idx)
                    findings.append(
                        Finding(
                            file_path=file_path,
                            category="Memory Management Risks",
                            severity="Critical",
                            title=f"Potential Use-After-Free on '{fv}'",
                            description=f"Pointer '{fv}' appears to be dereferenced after free({fv}).",
                            why_it_matters="Use-after-free causes undefined behavior and severe security vulnerabilities.",
                            line_number=clamped,
                            code_snippet=snippet,
                            confidence=0.86,
                            detection_source="pattern_detector",
                            rule_id="CC-UAF",
                            suggested_fix=f"Set `{fv} = NULL;` immediately after `free({fv});` and avoid dereferencing it.",
                        )
                    )

        # Division by literal zero
        if re.search(r"[/\%]\s*0(?:\s*[;,\)])", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Runtime Error Risks",
                    severity="Critical",
                    title="Division or modulo by literal zero",
                    description="Expression divides by zero, invoking undefined behavior / SIGFPE crash.",
                    why_it_matters="Division by zero causes immediate runtime termination.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="CC-ZERO-DIV",
                    suggested_fix="Validate the denominator is non-zero prior to division.",
                )
            )

    for var_name, alloc_line in malloc_vars.items():
        if var_name not in freed_vars:
            snippet, clamped = extract_snippet(code, alloc_line)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Memory Management Risks",
                    severity="High",
                    title=f"Potential memory leak: '{var_name}' allocated without free()",
                    description=f"Heap memory assigned to '{var_name}' has no matching free({var_name}) call in file.",
                    why_it_matters="Unfreed allocations gradually exhaust process memory.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.82,
                    detection_source="pattern_detector",
                    rule_id="CC-MEM-LEAK",
                    suggested_fix=f"Call `free({var_name});` on all exit paths or use RAII (`std::unique_ptr` / `std::vector`) in C++.",
                )
            )

    return findings, tools_used, syntax_valid
