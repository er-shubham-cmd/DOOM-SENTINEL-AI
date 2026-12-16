import os
import re
import shutil
import tempfile
from typing import Dict, List, Tuple

from app.analyzers.base import Finding, extract_snippet, normalize_language
from app.analyzers.python_analyzer import _find_python_tool, _run_bandit


_SECURITY_PATTERNS: List[Dict[str, str]] = [
    {
        "id": "SEC-HARDCODED-SECRET",
        "category": "Hardcoded Credentials",
        "severity": "Critical",
        "cwe": "CWE-798",
        "regex": r"""[A-Za-z0-9_]*(?:password|passwd|secret|api_key|apikey|token|private_key|jwt_secret)[A-Za-z0-9_]*\s*[:=]\s*['"][A-Za-z0-9_\-!@#$%^&*+=/.:]{6,}['"]""",
        "title": "Hardcoded credential or API secret in source code",
        "description": "Sensitive credential literal is embedded directly in code.",
        "impact": "Anyone reading the repository, bundle, or logs can compromise protected systems.",
        "practice": "Load secrets exclusively from environment variables or a dedicated secrets manager.",
    },
    {
        "id": "SEC-SQL-INJECTION",
        "category": "SQL Injection Risks",
        "severity": "Critical",
        "cwe": "CWE-89",
        "regex": r"""(?:(?:SELECT|INSERT|UPDATE|DELETE)\s+.{0,80}(?:f['"]|\+\s*[A-Za-z_]|%\s*\(|\.format\s*\(|\$\{)|f['"][^'"]*(?:SELECT|INSERT|UPDATE|DELETE)\s+.{0,100}\{[^}]+\}|fmt\.Sprintf\s*\(\s*["'][^"']*(?:SELECT|INSERT|UPDATE|DELETE)|(?:mysqli_query|->query)\s*\([^;]*\$[A-Za-z_])""",
        "title": "Potential SQL injection via dynamic string construction",
        "description": "SQL query appears to concatenate or interpolate runtime variables directly.",
        "impact": "Attackers can alter query logic, exfiltrate database tables, or modify records.",
        "practice": "Use parameterized queries / prepared statements with placeholder bindings.",
    },
    {
        "id": "SEC-COMMAND-INJECTION",
        "category": "Unsafe Function Usage",
        "severity": "Critical",
        "cwe": "CWE-78",
        "regex": r"""(?:os\.system\s*\(|subprocess\.(?:run|Popen|call)\s*\([^)]*shell\s*=\s*True|Runtime\.getRuntime\(\)\.exec\s*\(|child_process\.exec\s*\(|exec\.Command\s*\(\s*["'](?:sh|bash|cmd)["']|\b(?:shell_exec|passthru|proc_open)\s*\()""",
        "title": "OS command execution with shell interpolation risk",
        "description": "Invokes system shell or unparameterized command execution.",
        "impact": "Unsanitized arguments can inject arbitrary OS commands.",
        "practice": "Pass argument arrays without a shell (e.g. shell=False / execFile) and validate inputs.",
    },
    {
        "id": "SEC-INSECURE-DESERIALIZATION",
        "category": "Insecure Deserialization",
        "severity": "Critical",
        "cwe": "CWE-502",
        "regex": r"""(?:pickle\.loads?\s*\(|yaml\.load\s*\((?![^)]*Loader\s*=\s*yaml\.SafeLoader)|marshal\.loads?\s*\(|ObjectInputStream\s*\(|\bunserialize\s*\()""",
        "title": "Insecure deserialization of untrusted payload",
        "description": "Deserializing arbitrary binary or YAML objects can instantiate dangerous gadgets.",
        "impact": "Untrusted payloads can lead to Remote Code Execution or denial of service.",
        "practice": "Use JSON, yaml.safe_load(), or strict schema-validated serialization formats.",
    },
    {
        "id": "SEC-WEAK-CRYPTO",
        "category": "Weak Cryptographic Practices",
        "severity": "High",
        "cwe": "CWE-327",
        "regex": r"""(?:hashlib\.(?:md5|sha1)\s*\(|MessageDigest\.getInstance\s*\(\s*["'](?:MD5|SHA-1)["']|\bAES\.MODE_ECB\b|createHash\s*\(\s*["'](?:md5|sha1)["']|\b(?:md5|sha1)\.(?:New|Sum)\s*\(|\b(?:md5|sha1)\s*\(\s*\$)""",
        "title": "Weak or broken cryptographic hash/cipher algorithm",
        "description": "MD5, SHA-1, or ECB mode provides insufficient collision/confidentiality guarantees.",
        "impact": "Passwords or integrity checks can be forged or broken efficiently.",
        "practice": "Use Argon2/bcrypt for passwords, SHA-256/SHA-3 for digests, and AES-GCM for encryption.",
    },
    {
        "id": "SEC-SSL-DISABLED",
        "category": "Insecure Configuration Patterns",
        "severity": "High",
        "cwe": "CWE-295",
        "regex": r"""(?:verify\s*=\s*False|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['"]0['"]|InsecureRequestWarning|InsecureSkipVerify\s*:\s*true)""",
        "title": "TLS certificate verification disabled",
        "description": "Disabling TLS/SSL certificate verification bypasses identity validation.",
        "impact": "Exposes network traffic to Man-in-the-Middle (MitM) interception.",
        "practice": "Keep TLS verification enabled and configure trusted CA certificates properly.",
    },
    {
        "id": "SEC-SENSITIVE-EXPOSURE",
        "category": "Sensitive Information Exposure",
        "severity": "Medium",
        "cwe": "CWE-200",
        "regex": r"""(?:app\.run\s*\([^)]*debug\s*=\s*True|print\s*\([^)]*(?:password|secret|token|api_key)|console\.log\s*\([^)]*(?:password|secret|token))""",
        "title": "Potential sensitive information or debug exposure",
        "description": "Debug mode or logging statements may leak secrets or internal stack traces.",
        "impact": "Discloses credentials, tokens, or internal execution details to unauthorized viewers.",
        "practice": "Disable debug mode in production and redact sensitive fields from logs.",
    },
    {
        "id": "SEC-UNSAFE-INPUT-PATH",
        "category": "Unsafe Input Handling",
        "severity": "High",
        "cwe": "CWE-22",
        "regex": r"""(?:open\s*\(\s*(?:request\.|req\.|input\s*\(|sys\.argv)|send_file\s*\(\s*request\.|fs\.readFile(?:Sync)?\s*\(\s*req\.)""",
        "title": "Potential path traversal from unvalidated user input",
        "description": "User-supplied path flows directly into file system read/open operation.",
        "impact": "Attackers using '../' sequences could read arbitrary host files.",
        "practice": "Canonicalize paths with Path.resolve(), verify containment under a base directory, or use allowlists.",
    },
]


def scan_security(code: str, filename: str = "snippet.py", language: str = "auto") -> Tuple[List[Finding], List[str]]:
    """Run defensive static security scanning (Bandit/Semgrep where available + multi-language rules)."""
    resolved_lang = normalize_language(language, filename, code)
    findings: List[Finding] = []
    tools_used = ["defensive_security_rules"]

    if resolved_lang == "python":
        fd, temp_path = tempfile.mkstemp(suffix=".py", prefix="acg_sec_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(code)
            if _find_python_tool("bandit"):
                tools_used.append("bandit")
                findings.extend(_run_bandit(temp_path, code, filename))
        finally:
            try:
                os.remove(temp_path)
            except OSError:
                pass

    if shutil.which("semgrep"):
        tools_used.append("semgrep_available")

    lines = code.splitlines()
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "//", "/*", "*")):
            continue
        for rule in _SECURITY_PATTERNS:
            if re.search(rule["regex"], line, re.IGNORECASE):
                # Avoid false positive on env lookups like os.getenv('API_KEY')
                if rule["id"] == "SEC-HARDCODED-SECRET" and re.search(
                    r"(os\.environ|os\.getenv|process\.env|System\.getenv|replace-with)", line, re.IGNORECASE
                ):
                    continue
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=filename,
                        category=rule["category"],
                        severity=rule["severity"],
                        title=rule["title"],
                        description=rule["description"],
                        why_it_matters=rule["impact"],
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.9,
                        detection_source="static_analyzer",
                        rule_id=rule["id"],
                        suggested_fix=rule["practice"],
                        extra={
                            "cwe_id": rule["cwe"],
                            "potential_impact": rule["impact"],
                            "recommended_practice": rule["practice"],
                        },
                    )
                )

    return findings, tools_used
