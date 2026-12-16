import os
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional, Tuple

from app.analyzers.base import Finding, extract_snippet
from app.analyzers.js_ts_analyzer import _check_balanced_delimiters
from app.core.config import settings


def _find_php_binary() -> Optional[str]:
    return shutil.which("php")


def available_php_tools() -> List[str]:
    tools = ["php_structural_analyzer"]
    if _find_php_binary():
        tools.append("php")
    return tools


def _run_php_lint(code: str, file_path: str) -> List[Finding]:
    php_bin = _find_php_binary()
    if not php_bin:
        return []
    fd, temp_path = tempfile.mkstemp(suffix=".php", prefix="acg_php_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(code)
        proc = subprocess.run(
            [php_bin, "-l", temp_path],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        findings: List[Finding] = []
        pattern = re.compile(r"(?:Parse|Fatal)\s+error:\s+(.+?)\s+in\s+.+?\s+on\s+line\s+(\d+)", re.IGNORECASE)
        for line in (proc.stdout + "\n" + proc.stderr).splitlines():
            m = pattern.search(line)
            if not m:
                continue
            msg = m.group(1).strip()
            line_num = int(m.group(2))
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Syntax Errors",
                    severity="Critical",
                    title=f"PHP syntax error: {msg[:90]}",
                    description=msg,
                    why_it_matters="Reported directly by `php -l` syntax linter.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.99,
                    detection_source="compiler_diagnostic",
                    rule_id="PHP-LINT",
                    suggested_fix="Fix the PHP syntax error near the highlighted line.",
                )
            )
        return findings[:20]
    except (subprocess.SubprocessError, OSError):
        return []
    finally:
        try:
            os.remove(temp_path)
        except OSError:
            pass


def analyze_php(
    code: str, file_path: str = "index.php", run_external: bool = True
) -> Tuple[List[Finding], List[str], bool]:
    findings: List[Finding] = []
    tools_used = ["php_structural_analyzer"]
    syntax_valid = True

    delim_err = _check_balanced_delimiters(code, file_path)
    if delim_err:
        delim_err.rule_id = "PHP-SYNTAX-DELIM"
        findings.append(delim_err)
        syntax_valid = False

    if not re.search(r"<\?(?:php|=)", code, re.IGNORECASE):
        snippet, clamped = extract_snippet(code, 1)
        findings.append(
            Finding(
                file_path=file_path,
                category="Syntax Errors",
                severity="High",
                title="Missing '<?php' opening tag",
                description="File does not contain a standard '<?php' opening tag.",
                why_it_matters="Without '<?php', PHP code is emitted as plain text instead of being parsed.",
                line_number=clamped,
                code_snippet=snippet,
                confidence=0.92,
                detection_source="static_analyzer",
                rule_id="PHP-NO-TAG",
                suggested_fix="Add `<?php` at the beginning of the file.",
            )
        )

    if run_external:
        lint_findings = _run_php_lint(code, file_path)
        if _find_php_binary():
            tools_used.append("php")
        if lint_findings:
            syntax_valid = False
        findings.extend(lint_findings)

    lines = code.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "#", "/*", "*")):
            continue

        # SQL injection via interpolated $var in mysqli_query / PDO::query
        if re.search(r"(?:mysqli_query|mysql_query|->query)\s*\([^;]*\$[A-Za-z_][A-Za-z0-9_]*", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="SQL Injection Risks",
                    severity="Critical",
                    title="PHP SQL Injection via variable interpolation in query()",
                    description="SQL query directly interpolates a PHP variable instead of using prepared statements.",
                    why_it_matters="Attackers can manipulate SQL queries to read or alter database records.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="PHP-SQLI",
                    suggested_fix="Use `$stmt = $pdo->prepare('SELECT ... WHERE id = ?'); $stmt->execute([$id]);`.",
                )
            )

        # Dangerous code/command execution
        if re.search(r"\b(eval|exec|shell_exec|system|passthru|proc_open)\s*\(", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity="Critical",
                    title="Dangerous PHP command or code execution sink",
                    description="Uses eval() or OS shell execution function (exec/shell_exec/system/passthru).",
                    why_it_matters="Unsanitized input reaching these sinks causes Remote Code Execution (RCE).",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.96,
                    detection_source="pattern_detector",
                    rule_id="PHP-RCE-SINK",
                    suggested_fix="Avoid eval/shell calls; use safe native PHP APIs or strictly allowlisted escapeshellarg() parameters.",
                )
            )

        # Insecure deserialization
        if re.search(r"\bunserialize\s*\(", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Insecure Deserialization",
                    severity="Critical",
                    title="Insecure PHP unserialize() call",
                    description="Deserializing untrusted input with unserialize() enables PHP Object Injection.",
                    why_it_matters="Attackers can trigger magic methods (__wakeup, __destruct) for RCE or file deletion.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.94,
                    detection_source="pattern_detector",
                    rule_id="PHP-UNSERIALIZE",
                    suggested_fix="Use `json_decode($data, true, 512, JSON_THROW_ON_ERROR)` instead of `unserialize()`.",
                )
            )

        # Reflected XSS: echoing superglobals directly
        if re.search(r"\b(?:echo|print)\b[^;]*\$_(?:GET|POST|REQUEST|COOKIE)", stripped):
            if "htmlspecialchars" not in stripped and "htmlentities" not in stripped:
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=file_path,
                        category="Security Vulnerability",
                        severity="High",
                        title="Potential Reflected XSS from unescaped superglobal output",
                        description="Outputs $_GET/$_POST/$_REQUEST/$_COOKIE directly without HTML encoding.",
                        why_it_matters="Allows attackers to inject executable JavaScript into rendered HTML pages.",
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.93,
                        detection_source="pattern_detector",
                        rule_id="PHP-XSS",
                        suggested_fix="Escape output with `htmlspecialchars($val, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8')`.",
                    )
                )

        # File inclusion with superglobal
        if re.search(r"\b(?:include|include_once|require|require_once)\b[^;]*\$_(?:GET|POST|REQUEST)", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Unsafe Input Handling",
                    severity="Critical",
                    title="Local/Remote File Inclusion via user-controlled superglobal",
                    description="Dynamic include/require consumes request input directly.",
                    why_it_matters="Allows arbitrary file read or code inclusion (LFI/RFI).",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.97,
                    detection_source="pattern_detector",
                    rule_id="PHP-LFI",
                    suggested_fix="Map request keys through a strict static allowlist before including files.",
                )
            )

        # Loose comparison (type juggling)
        if re.search(r"[^=!<>]==[^=]|!=[^=]", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Incorrect Conditions",
                    severity="Medium",
                    title="Loose PHP comparison ('==' / '!=') type-juggling risk",
                    description="PHP loose equality coerces strings and numbers (e.g. '0e123' == '0').",
                    why_it_matters="Type juggling frequently causes authentication and hash comparison bypasses.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.87,
                    detection_source="pattern_detector",
                    rule_id="PHP-STRICT-EQ",
                    suggested_fix="Use strict comparison `===` / `!==` or `hash_equals()` for digests.",
                )
            )

        # Weak hashing
        if re.search(r"\b(?:md5|sha1)\s*\(", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Weak Cryptographic Practices",
                    severity="High",
                    title="Weak PHP cryptographic hash function (md5/sha1)",
                    description="MD5 and SHA-1 are vulnerable to collision and fast brute-force attacks.",
                    why_it_matters="Unsuitable for passwords, signatures, or security tokens.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="pattern_detector",
                    rule_id="PHP-WEAK-HASH",
                    suggested_fix="Use `password_hash($pw, PASSWORD_ARGON2ID)` for passwords or `hash('sha256', ...)` for digests.",
                )
            )

        # Empty catch block
        if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Potential Exception Handling Problems",
                    severity="Medium",
                    title="Empty catch block silently ignores PHP exception",
                    description="Caught Throwable/Exception is discarded with no logging or fallback.",
                    why_it_matters="Masks database, network, and validation faults in production.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="pattern_detector",
                    rule_id="PHP-EMPTY-CATCH",
                    suggested_fix="Log the exception with `error_log($e->getMessage())` or rethrow.",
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
                    description="Division by 0 raises DivisionByZeroError in PHP 8+.",
                    why_it_matters="Uncaught DivisionByZeroError aborts request execution.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="pattern_detector",
                    rule_id="PHP-ZERO-DIV",
                    suggested_fix="Guard against zero denominator before performing division.",
                )
            )

    return findings, tools_used, syntax_valid
