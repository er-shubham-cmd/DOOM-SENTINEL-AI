import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional, Tuple

from app.analyzers.base import Finding, extract_snippet
from app.analyzers.js_ts_analyzer import _check_balanced_delimiters
from app.core.config import settings


def _find_javac() -> Optional[str]:
    return shutil.which("javac")


def available_java_tools() -> List[str]:
    tools = ["java_structural_analyzer"]
    if _find_javac():
        tools.append("javac")
    return tools


def _run_javac_check(code: str, file_path: str) -> List[Finding]:
    javac_bin = _find_javac()
    if not javac_bin:
        return []
    class_match = re.search(r"public\s+class\s+([A-Za-z_][A-Za-z0-9_]*)", code)
    class_name = class_match.group(1) if class_match else "Main"
    temp_dir = tempfile.mkdtemp(prefix="acg_java_")
    java_path = Path(temp_dir) / f"{class_name}.java"
    try:
        java_path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [javac_bin, "-Xlint:all", "-d", temp_dir, str(java_path)],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        findings: List[Finding] = []
        pattern = re.compile(r"\.java:(\d+):\s+(error|warning):\s+(.+)$")
        for line in (proc.stderr + "\n" + proc.stdout).splitlines():
            m = pattern.search(line)
            if not m:
                continue
            line_num = int(m.group(1))
            kind = m.group(2)
            msg = m.group(3).strip()
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Syntax Errors" if kind == "error" else "Incorrect Function Usage",
                    severity="Critical" if kind == "error" else "Medium",
                    title=f"javac {kind}: {msg[:85]}",
                    description=msg,
                    why_it_matters="Reported directly by the Java compiler (`javac -Xlint:all`).",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.98,
                    detection_source="compiler_diagnostic",
                    rule_id="JAVA-JAVAC",
                    suggested_fix="Resolve the compiler diagnostic at the highlighted line.",
                )
            )
        return findings[:25]
    except (subprocess.SubprocessError, OSError):
        return []
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def analyze_java(code: str, file_path: str = "Main.java", run_external: bool = True) -> Tuple[List[Finding], List[str], bool]:
    findings: List[Finding] = []
    tools_used = ["java_structural_analyzer"]
    syntax_valid = True

    delim_err = _check_balanced_delimiters(code, file_path)
    if delim_err:
        delim_err.rule_id = "JAVA-SYNTAX-DELIM"
        findings.append(delim_err)
        syntax_valid = False

    if run_external:
        javac_findings = _run_javac_check(code, file_path)
        if _find_javac():
            tools_used.append("javac")
        if any(f.severity == "Critical" for f in javac_findings):
            syntax_valid = False
        findings.extend(javac_findings)

    lines = code.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # String comparison with ==
        if re.search(r'"[^"]*"\s*==|\b[a-z][A-Za-z0-9_]*\s*==\s*"[^"]*"', stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Incorrect Conditions",
                    severity="High",
                    title="Java String compared with '==' instead of '.equals()'",
                    description="Comparing String references with '==' tests object identity rather than string content.",
                    why_it_matters="Two equal strings from different sources fail '==' comparison at runtime.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="JAVA-STR-EQ",
                    suggested_fix='Use `"literal".equals(variable)` or `Objects.equals(a, b)` to avoid NullPointerException.',
                )
            )

        # SQL injection via Statement concatenation
        if re.search(r"execute(?:Query|Update)\s*\([^)]*\+", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity="Critical",
                    title="SQL Injection risk in JDBC Statement concatenation",
                    description="Dynamic string concatenation inside Statement.executeQuery/executeUpdate.",
                    why_it_matters="Attackers can manipulate SQL syntax and access or modify unauthorized database rows.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="JAVA-SQLI",
                    suggested_fix="Use `Connection.prepareStatement(...)` with `?` parameter bindings.",
                )
            )

        # Empty catch block
        if re.search(r"catch\s*\([^)]+\)\s*\{\s*\}", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Potential Exception Handling Problems",
                    severity="Medium",
                    title="Empty catch block ignores exception",
                    description="Exception is caught and discarded without logging or rethrowing.",
                    why_it_matters="Swallowed exceptions conceal bugs and corrupted state.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="pattern_detector",
                    rule_id="JAVA-EMPTY-CATCH",
                    suggested_fix="Log the exception or wrap and rethrow it.",
                )
            )

        # Unclosed resource heuristic
        if re.search(r"new\s+(?:Scanner|BufferedReader|FileInputStream|FileOutputStream)\s*\(", stripped):
            if "try (" not in stripped and "try(" not in stripped:
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=file_path,
                        category="Runtime Error Risks",
                        severity="Medium",
                        title="I/O resource instantiated without try-with-resources",
                        description="Stream or Scanner may remain unclosed if an exception occurs before close().",
                        why_it_matters="Unclosed streams leak OS file descriptors.",
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.83,
                        detection_source="pattern_detector",
                        rule_id="JAVA-TRY-RESOURCES",
                        suggested_fix="Wrap resource initialization inside `try (var res = new ...) { ... }`.",
                    )
                )

    return findings, tools_used, syntax_valid
