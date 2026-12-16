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


def _find_go_binary() -> Optional[str]:
    return shutil.which("go")


def available_go_tools() -> List[str]:
    tools = ["go_structural_analyzer"]
    if _find_go_binary():
        tools.append("go")
    return tools


def _run_go_vet(code: str, file_path: str) -> List[Finding]:
    go_bin = _find_go_binary()
    if not go_bin:
        return []
    temp_dir = tempfile.mkdtemp(prefix="acg_go_")
    try:
        (Path(temp_dir) / "go.mod").write_text("module acgsample\n\ngo 1.22\n", encoding="utf-8")
        main_file = Path(temp_dir) / "main.go"
        main_file.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [go_bin, "vet", "./..."],
            cwd=temp_dir,
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        findings: List[Finding] = []
        pattern = re.compile(r"\.go:(\d+):(?:\d+:)?\s+(.+)$")
        for line in (proc.stderr + "\n" + proc.stdout).splitlines():
            m = pattern.search(line)
            if not m:
                continue
            line_num = int(m.group(1))
            msg = m.group(2).strip()
            is_syntax = "expected" in msg.lower() or "syntax" in msg.lower()
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Syntax Errors" if is_syntax else "Logical Errors",
                    severity="Critical" if is_syntax else "High",
                    title=f"go vet: {msg[:90]}",
                    description=msg,
                    why_it_matters="Reported directly by `go vet` compiler/static checks.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.97,
                    detection_source="compiler_diagnostic",
                    rule_id="GO-VET",
                    suggested_fix="Resolve the Go compiler or `go vet` diagnostic.",
                )
            )
        return findings[:25]
    except (subprocess.SubprocessError, OSError):
        return []
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def analyze_go(
    code: str, file_path: str = "main.go", run_external: bool = True
) -> Tuple[List[Finding], List[str], bool]:
    findings: List[Finding] = []
    tools_used = ["go_structural_analyzer"]
    syntax_valid = True

    delim_err = _check_balanced_delimiters(code, file_path)
    if delim_err:
        delim_err.rule_id = "GO-SYNTAX-DELIM"
        findings.append(delim_err)
        syntax_valid = False

    if not re.search(r"^\s*package\s+[A-Za-z_][A-Za-z0-9_]*", code, re.MULTILINE):
        snippet, clamped = extract_snippet(code, 1)
        findings.append(
            Finding(
                file_path=file_path,
                category="Syntax Errors",
                severity="Critical",
                title="Missing Go 'package' declaration",
                description="Every Go source file must start with a 'package <name>' clause.",
                why_it_matters="Go files without a package declaration fail to compile.",
                line_number=clamped,
                code_snippet=snippet,
                confidence=0.98,
                detection_source="static_analyzer",
                rule_id="GO-NO-PACKAGE",
                suggested_fix="Add `package main` (or the appropriate package name) at the top of the file.",
            )
        )
        syntax_valid = False

    if run_external:
        vet_findings = _run_go_vet(code, file_path)
        if _find_go_binary():
            tools_used.append("go")
        if any(f.category == "Syntax Errors" for f in vet_findings):
            syntax_valid = False
        findings.extend(vet_findings)

    lines = code.splitlines()
    short_decls: dict[str, int] = {}
    in_for_depth = 0
    for_brace_targets: List[int] = []
    brace_depth = 0

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        if re.search(r"\bfor\b.*\{", stripped):
            in_for_depth += 1
            for_brace_targets.append(brace_depth)

        # Unbounded infinite loop `for {`
        if re.match(r"^for\s*\{\s*$", stripped):
            window = "\n".join(lines[idx - 1 : min(len(lines), idx + 20)])
            if "break" not in window and "return" not in window and "os.Exit" not in window:
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=file_path,
                        category="Infinite Loop Risks",
                        severity="High",
                        title="Potential infinite 'for { ... }' loop without exit",
                        description="Unconditional Go loop lacks a visible break or return path.",
                        why_it_matters="Can hang goroutines or block server shutdown indefinitely.",
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.83,
                        detection_source="pattern_detector",
                        rule_id="GO-INF-LOOP",
                        suggested_fix="Add a termination condition, `select` with `ctx.Done()`, or `break` guard.",
                    )
                )

        # defer inside loop
        if in_for_depth > 0 and re.match(r"^defer\s+", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Memory Management Risks",
                    severity="High",
                    title="'defer' called inside a loop",
                    description="Deferred calls run only when the enclosing function returns, not at loop iteration end.",
                    why_it_matters="Opening files, locks, or DB rows with defer inside a loop leaks resources until function exit.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.94,
                    detection_source="pattern_detector",
                    rule_id="GO-DEFER-LOOP",
                    suggested_fix="Close the resource explicitly at the end of the loop body or extract the body into a helper function.",
                )
            )

        # Discarded error return: `x, _ := os.Open(...)` or `_, _ = ...`
        if re.search(r",\s*_\s*:?=\s*.*\(", stripped) or re.search(r"\b_\s*=\s*(?:json\.Unmarshal|os\.Open|os\.Remove|db\.(?:Exec|Query)|io\.Copy)\s*\(", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Potential Exception Handling Problems",
                    severity="High",
                    title="Ignored Go error return value ('_')",
                    description="Error return value is explicitly discarded with blank identifier '_'.",
                    why_it_matters="Ignoring errors can cause nil pointer panics and silent data corruption.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.9,
                    detection_source="pattern_detector",
                    rule_id="GO-IGNORED-ERR",
                    suggested_fix="Capture `err` and handle it with `if err != nil { return err }`.",
                )
            )

        # unsafe.Pointer
        if "unsafe.Pointer" in stripped:
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Memory Management Risks",
                    severity="Medium",
                    title="Use of 'unsafe.Pointer' bypasses Go memory safety",
                    description="Manual pointer arithmetic via package unsafe circumvents type and bounds checks.",
                    why_it_matters="Incorrect alignment or lifetime assumptions can corrupt memory or crash the runtime.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.9,
                    detection_source="pattern_detector",
                    rule_id="GO-UNSAFE-PTR",
                    suggested_fix="Prefer typed slices, `encoding/binary`, or safe standard library APIs.",
                )
            )

        # TLS verification skipped
        if re.search(r"InsecureSkipVerify\s*:\s*true", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Insecure Configuration Patterns",
                    severity="Critical",
                    title="TLS certificate verification disabled (InsecureSkipVerify: true)",
                    description="Disabling TLS verification allows arbitrary forged certificates.",
                    why_it_matters="Exposes HTTPS/TLS connections to Man-in-the-Middle attacks.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.97,
                    detection_source="pattern_detector",
                    rule_id="GO-TLS-SKIP",
                    suggested_fix="Remove `InsecureSkipVerify: true` and supply proper CA roots via `RootCAs`.",
                )
            )

        # Division by literal zero
        if re.search(r"[/\%]\s*0(?:\s*[;,)\n]|$)", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Runtime Error Risks",
                    severity="Critical",
                    title="Division or modulo by literal zero",
                    description="Integer division by zero causes a runtime panic in Go.",
                    why_it_matters="Unhandled divide-by-zero panics crash the goroutine/process.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="GO-ZERO-DIV",
                    suggested_fix="Validate divisor is non-zero before dividing.",
                )
            )

        # Track short variable declaration for unused heuristic
        m_decl = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:=\s*", stripped)
        if m_decl and m_decl.group(1) not in {"_", "err"}:
            short_decls.setdefault(m_decl.group(1), idx)

        brace_depth += line.count("{") - line.count("}")
        while for_brace_targets and brace_depth <= for_brace_targets[-1]:
            for_brace_targets.pop()
            in_for_depth = max(0, in_for_depth - 1)

    for var_name, line_num in short_decls.items():
        if len(re.findall(rf"\b{re.escape(var_name)}\b", code)) <= 1:
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Unused Variables",
                    severity="Low",
                    title=f"Unused Go variable '{var_name}'",
                    description=f"Variable '{var_name}' is declared with ':=' but never read (Go fails to compile unused locals).",
                    why_it_matters="Unused local variables cause compilation errors in Go.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.86,
                    detection_source="pattern_detector",
                    rule_id="GO-UNUSED-VAR",
                    suggested_fix=f"Use '{var_name}' or remove the declaration.",
                )
            )

    return findings, tools_used, syntax_valid
