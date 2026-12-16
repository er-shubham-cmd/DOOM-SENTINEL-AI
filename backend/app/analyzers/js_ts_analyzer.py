import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import List, Optional, Tuple

from app.analyzers.base import Finding, extract_snippet
from app.core.config import settings


def _find_node_binary(name: str) -> Optional[str]:
    found = shutil.which(name)
    if found:
        return found
    root_dir = Path(__file__).resolve().parents[3]
    for candidate in (
        root_dir / "frontend" / "node_modules" / ".bin" / f"{name}.cmd",
        root_dir / "frontend" / "node_modules" / ".bin" / name,
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / f"{name}.cmd",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / f"{name}.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs_env" / "Scripts" / f"{name}.cmd",
    ):
        if candidate.exists():
            return str(candidate)
    return None


def _node_subprocess_env() -> dict:
    env = os.environ.copy()
    node_scripts = str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs_env" / "Scripts")
    if Path(node_scripts).exists() and node_scripts not in env.get("PATH", ""):
        env["PATH"] = f"{node_scripts}{os.pathsep}{env.get('PATH', '')}"
    return env


def available_js_ts_tools() -> List[str]:
    tools = ["js_ts_structural_analyzer"]
    if _find_node_binary("tsc"):
        tools.append("tsc")
    if _find_node_binary("eslint"):
        tools.append("eslint")
    return tools


def _check_balanced_delimiters(code: str, file_path: str) -> Optional[Finding]:
    stack: List[Tuple[str, int]] = []
    pairs = {"(": ")", "[": "]", "{": "}"}
    closing = {")": "(", "]": "[", "}": "{"}
    in_single = False
    in_double = False
    in_backtick = False
    in_line_comment = False
    in_block_comment = False
    escape = False
    line = 1

    i = 0
    n = len(code)
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if ch == "\n":
            line += 1
            in_line_comment = False
            escape = False
            i += 1
            continue
        if in_line_comment:
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if escape:
            escape = False
            i += 1
            continue
        if in_single or in_double or in_backtick:
            if ch == "\\":
                escape = True
            elif in_single and ch == "'":
                in_single = False
            elif in_double and ch == '"':
                in_double = False
            elif in_backtick and ch == "`":
                in_backtick = False
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "`":
            in_backtick = True
        elif ch in pairs:
            stack.append((ch, line))
        elif ch in closing:
            if not stack or stack[-1][0] != closing[ch]:
                snippet, clamped = extract_snippet(code, line)
                return Finding(
                    file_path=file_path,
                    category="Syntax Errors",
                    severity="Critical",
                    title=f"Unmatched closing '{ch}'",
                    description=f"Unexpected closing delimiter '{ch}' on line {clamped}.",
                    why_it_matters="Mismatched brackets or braces prevent parsing and compilation.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.96,
                    detection_source="static_analyzer",
                    rule_id="JS-SYNTAX-DELIM",
                    suggested_fix=f"Verify matching opening '{closing[ch]}' or remove extra '{ch}'.",
                )
            stack.pop()
        i += 1

    if stack:
        ch, open_line = stack[-1]
        snippet, clamped = extract_snippet(code, open_line)
        return Finding(
            file_path=file_path,
            category="Syntax Errors",
            severity="Critical",
            title=f"Unclosed '{ch}' opened on line {clamped}",
            description=f"Delimiter '{ch}' has no matching closing '{pairs[ch]}'.",
            why_it_matters="Unclosed blocks or expressions cause syntax errors.",
            line_number=clamped,
            code_snippet=snippet,
            confidence=0.95,
            detection_source="static_analyzer",
            rule_id="JS-SYNTAX-UNCLOSED",
            suggested_fix=f"Add the missing '{pairs[ch]}' delimiter.",
        )
    return None


def _run_tsc_check(code: str, file_path: str, is_ts: bool) -> List[Finding]:
    tsc_bin = _find_node_binary("tsc")
    if not tsc_bin or not is_ts:
        return []
    suffix = ".tsx" if file_path.endswith(".tsx") else ".ts"
    fd, temp_path = tempfile.mkstemp(suffix=suffix, prefix="acg_ts_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(code)
        proc = subprocess.run(
            [tsc_bin, "--noEmit", "--allowJs", "--target", "ES2022", "--moduleResolution", "bundler", temp_path],
            capture_output=True,
            text=True,
            env=_node_subprocess_env(),
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        findings: List[Finding] = []
        pattern = re.compile(r"\((\d+),(\d+)\):\s+error\s+(TS\d+):\s+(.+)$")
        for raw_line in (proc.stdout + "\n" + proc.stderr).splitlines():
            m = pattern.search(raw_line)
            if not m:
                continue
            line_num = int(m.group(1))
            ts_code = m.group(3)
            msg = m.group(4).strip()
            snippet, clamped = extract_snippet(code, line_num)
            cat = "Syntax Errors" if ts_code.startswith("TS1") else (
                "Undefined Variables" if ts_code in {"TS2304", "TS2552"} else "Incorrect Function Usage"
            )
            findings.append(
                Finding(
                    file_path=file_path,
                    category=cat,
                    severity="High" if cat != "Syntax Errors" else "Critical",
                    title=f"TypeScript {ts_code}: {msg[:90]}",
                    description=msg,
                    why_it_matters="Reported directly by the TypeScript compiler (`tsc --noEmit`).",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.98,
                    detection_source="compiler_diagnostic",
                    rule_id=ts_code,
                    suggested_fix="Fix the type mismatch or declaration reported by TypeScript.",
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


def _run_eslint_check(code: str, file_path: str, language: str) -> List[Finding]:
    eslint_bin = _find_node_binary("eslint")
    if not eslint_bin:
        return []
    suffix = Path(file_path).suffix.lower()
    if suffix not in {".js", ".jsx", ".ts", ".tsx"}:
        suffix = ".ts" if language == "typescript" else ".js"

    temp_dir = tempfile.mkdtemp(prefix="acg_eslint_")
    target_file = Path(temp_dir) / f"target{suffix}"
    config_file = Path(temp_dir) / "eslint.config.mjs"
    try:
        target_file.write_text(code, encoding="utf-8")
        config_file.write_text(
            "export default [{\n"
            "  rules: {\n"
            "    'no-unused-vars': 'warn',\n"
            "    'no-undef': 'off',\n"
            "    'eqeqeq': 'warn',\n"
            "    'no-eval': 'error',\n"
            "    'no-var': 'warn',\n"
            "    'no-empty': 'warn'\n"
            "  }\n"
            "}];\n",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [eslint_bin, "--no-config-lookup", "-c", config_file.name, "--format", "json", target_file.name],
            cwd=temp_dir,
            capture_output=True,
            text=True,
            env=_node_subprocess_env(),
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        raw = proc.stdout.strip()
        if not raw or not raw.startswith("["):
            return []
        parsed = json.loads(raw)
        messages = (parsed[0].get("messages") or []) if parsed else []
        findings: List[Finding] = []
        for msg in messages[:20]:
            line_num = int(msg.get("line") or 1)
            rule_id = str(msg.get("ruleId") or "eslint")
            text = str(msg.get("message") or "ESLint diagnostic")
            fatal = bool(msg.get("fatal"))
            sev_num = int(msg.get("severity") or 1)
            severity = "Critical" if fatal else ("High" if sev_num == 2 else "Medium")
            category = "Syntax Errors" if fatal else (
                "Unused Variables" if "unused" in rule_id else (
                    "Security Vulnerability" if "eval" in rule_id else "Incorrect Function Usage"
                )
            )
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category=category,
                    severity=severity,
                    title=f"ESLint ({rule_id}): {text[:85]}",
                    description=text,
                    why_it_matters="Reported by ESLint static analysis.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.94,
                    detection_source="static_analyzer",
                    rule_id=f"ESLINT-{rule_id}",
                    suggested_fix=f"Resolve ESLint rule '{rule_id}'.",
                )
            )
        return findings
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return []
    finally:
        for p in (target_file, config_file):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            os.rmdir(temp_dir)
        except OSError:
            pass


def analyze_js_ts(
    code: str, file_path: str = "snippet.ts", language: str = "typescript", run_external: bool = True
) -> Tuple[List[Finding], List[str], bool]:
    findings: List[Finding] = []
    tools_used = ["js_ts_structural_analyzer"]
    syntax_valid = True

    syntax_err = _check_balanced_delimiters(code, file_path)
    if syntax_err:
        findings.append(syntax_err)
        syntax_valid = False

    if run_external:
        tsc_findings = _run_tsc_check(code, file_path, is_ts=(language == "typescript"))
        if _find_node_binary("tsc") and language == "typescript":
            tools_used.append("tsc")
        if any(f.category == "Syntax Errors" for f in tsc_findings):
            syntax_valid = False
        findings.extend(tsc_findings)

        if language == "javascript":
            eslint_findings = _run_eslint_check(code, file_path, language)
            if _find_node_binary("eslint"):
                tools_used.append("eslint")
            if any(f.category == "Syntax Errors" for f in eslint_findings):
                syntax_valid = False
            findings.extend(eslint_findings)

    lines = code.splitlines()
    declared_vars: dict[str, int] = {}
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # Unused variable heuristic for simple local declarations
        decl = re.match(r"^(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=", stripped)
        if decl:
            var_name = decl.group(1)
            declared_vars.setdefault(var_name, idx)

        if re.search(r"\bvar\s+[A-Za-z_$]", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Incorrect Function Usage",
                    severity="Low",
                    title="Use of function-scoped 'var' instead of 'const'/'let'",
                    description="'var' is hoisted and lacks block scoping, causing subtle closure and shadowing bugs.",
                    why_it_matters="Block-scoped 'const' and 'let' prevent accidental variable leakage.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.9,
                    detection_source="pattern_detector",
                    rule_id="JS-NO-VAR",
                    suggested_fix="Replace `var` with `const` (or `let` if reassigned).",
                )
            )

        if re.search(r"[^=!<>]==[^=]|!=[^=]", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Incorrect Conditions",
                    severity="Medium",
                    title="Loose equality operator ('==' or '!=')",
                    description="Loose equality triggers implicit type coercion (e.g. '' == 0 is true).",
                    why_it_matters="Implicit coercion produces hard-to-trace conditional bugs.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.88,
                    detection_source="pattern_detector",
                    rule_id="JS-STRICT-EQ",
                    suggested_fix="Use strict equality `===` or `!==`.",
                )
            )

        if re.search(r"\beval\s*\(|new\s+Function\s*\(", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity="Critical",
                    title="Dynamic code execution via eval() or new Function()",
                    description="Executing strings as code creates severe XSS and injection vulnerabilities.",
                    why_it_matters="Attackers supplying controlled strings can execute arbitrary JavaScript.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.96,
                    detection_source="pattern_detector",
                    rule_id="JS-EVAL",
                    suggested_fix="Use JSON.parse() or a safe lookup map instead of dynamic evaluation.",
                )
            )

        if re.search(r"\.innerHTML\s*=|dangerouslySetInnerHTML", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity="High",
                    title="Potential DOM XSS via raw HTML injection",
                    description="Assigning unescaped strings to innerHTML / dangerouslySetInnerHTML risks script injection.",
                    why_it_matters="Untrusted input rendered as HTML can run scripts in the user's browser session.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.9,
                    detection_source="pattern_detector",
                    rule_id="JS-DOM-XSS",
                    suggested_fix="Use textContent / JSX text interpolation or sanitize with DOMPurify.",
                )
            )

        if re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", stripped):
            snippet, clamped = extract_snippet(code, idx)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Potential Exception Handling Problems",
                    severity="Medium",
                    title="Empty catch block silently swallows errors",
                    description="Errors caught here are discarded with no logging or fallback handling.",
                    why_it_matters="Silent failure hides runtime regressions and failed network/IO operations.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="pattern_detector",
                    rule_id="JS-EMPTY-CATCH",
                    suggested_fix="Log the error or handle/rethrow it meaningfully.",
                )
            )

        if re.search(r"\bwhile\s*\(\s*true\s*\)", stripped):
            # Look ahead 20 lines for break or return
            window = "\n".join(lines[idx - 1 : min(len(lines), idx + 20)])
            if "break" not in window and "return" not in window and "throw" not in window:
                snippet, clamped = extract_snippet(code, idx)
                findings.append(
                    Finding(
                        file_path=file_path,
                        category="Infinite Loop Risks",
                        severity="High",
                        title="Potential infinite 'while (true)' loop",
                        description="No break, return, or throw found near this unbounded loop.",
                        why_it_matters="Unbounded loops lock up event loops or browser tabs.",
                        line_number=clamped,
                        code_snippet=snippet,
                        confidence=0.82,
                        detection_source="pattern_detector",
                        rule_id="JS-INF-LOOP",
                        suggested_fix="Add an explicit loop termination condition or break guard.",
                    )
                )

    for var_name, line_num in declared_vars.items():
        occurrences = len(re.findall(rf"\b{re.escape(var_name)}\b", code))
        if occurrences <= 1 and not var_name.startswith("_"):
            snippet, clamped = extract_snippet(code, line_num)
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Unused Variables",
                    severity="Low",
                    title=f"Unused variable '{var_name}'",
                    description=f"Variable '{var_name}' is declared but not referenced elsewhere.",
                    why_it_matters="Unused declarations add noise and may indicate incomplete logic.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.78,
                    detection_source="pattern_detector",
                    rule_id="JS-UNUSED-VAR",
                    suggested_fix=f"Remove '{var_name}' or wire it into the intended expression.",
                )
            )

    return findings, tools_used, syntax_valid
