import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Set, Tuple

from app.analyzers.base import Finding, extract_snippet
from app.core.config import settings


def _find_python_tool(name: str) -> Optional[str]:
    scripts_dir = Path(sys.executable).parent
    candidate = scripts_dir / f"{name}.exe"
    if candidate.exists():
        return str(candidate)
    candidate_posix = scripts_dir / name
    if candidate_posix.exists():
        return str(candidate_posix)
    return shutil.which(name)


def available_python_tools() -> List[str]:
    tools = ["python_ast"]
    for tool in ("ruff", "pylint", "bandit"):
        if _find_python_tool(tool):
            tools.append(tool)
    return tools


class _PythonASTVisitor(ast.NodeVisitor):
    def __init__(self, code: str, file_path: str) -> None:
        self.code = code
        self.file_path = file_path
        self.findings: List[Finding] = []
        self._loop_depth = 0
        self._function_hashes: Dict[str, Tuple[str, int]] = {}

    def _add(
        self,
        category: str,
        severity: str,
        title: str,
        description: str,
        why_it_matters: str,
        line: int,
        confidence: float = 0.94,
        rule_id: str = "AST",
        suggested_fix: Optional[str] = None,
    ) -> None:
        snippet, clamped = extract_snippet(self.code, line)
        self.findings.append(
            Finding(
                file_path=self.file_path,
                category=category,
                severity=severity,
                title=title,
                description=description,
                why_it_matters=why_it_matters,
                line_number=clamped,
                code_snippet=snippet,
                confidence=confidence,
                detection_source="static_analyzer",
                rule_id=rule_id,
                suggested_fix=suggested_fix,
            )
        )

    def _check_unreachable_in_block(self, stmts: List[ast.stmt]) -> None:
        terminated = False
        for stmt in stmts:
            if terminated:
                self._add(
                    category="Incorrect Conditions",
                    severity="Medium",
                    title="Unreachable code detected",
                    description="Statement appears after an unconditional return, raise, break, or continue.",
                    why_it_matters="Dead code confuses maintainers and often signals a control-flow bug.",
                    line=getattr(stmt, "lineno", 1),
                    rule_id="AST-UNREACHABLE",
                    suggested_fix="Remove the unreachable statement or adjust the preceding control flow.",
                )
                break
            if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                terminated = True

    def visit_Module(self, node: ast.Module) -> None:
        self._check_unreachable_in_block(node.body)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Mutable defaults check
        for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self._add(
                    category="Runtime Error Risks",
                    severity="High",
                    title=f"Mutable default argument in '{node.name}'",
                    description="A list, dict, or set literal is used as a default parameter value.",
                    why_it_matters="Default mutable objects are shared across all calls, causing subtle state corruption.",
                    line=default.lineno,
                    rule_id="AST-MUTABLE-DEFAULT",
                    suggested_fix="Use `None` as the default value and initialize the container inside the function body.",
                )

        # Duplicate function body detection
        if len(node.body) >= 3:
            body_sig = "|".join(ast.dump(s, annotate_fields=False) for s in node.body)
            if body_sig in self._function_hashes:
                orig_name, orig_line = self._function_hashes[body_sig]
                self._add(
                    category="Code Duplication",
                    severity="Low",
                    title=f"Duplicate logic in function '{node.name}'",
                    description=f"Function body duplicates '{orig_name}' defined at line {orig_line}.",
                    why_it_matters="Duplicated logic increases maintenance effort and causes fixes to diverge.",
                    line=node.lineno,
                    rule_id="AST-DUPLICATE-FUNC",
                    suggested_fix=f"Extract shared behavior into a reusable helper called by '{orig_name}' and '{node.name}'.",
                )
            else:
                self._function_hashes[body_sig] = (node.name, node.lineno)

        self._check_unreachable_in_block(node.body)
        self._check_unused_locals(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._check_unreachable_in_block(node.body)
        self.generic_visit(node)

    def _check_unused_locals(self, fn: ast.FunctionDef) -> None:
        assigned: Dict[str, int] = {}
        loaded: Set[str] = set()
        for child in ast.walk(fn):
            if isinstance(child, ast.Name):
                if isinstance(child.ctx, ast.Store) and not child.id.startswith("_"):
                    assigned.setdefault(child.id, child.lineno)
                elif isinstance(child.ctx, (ast.Load, ast.Del)):
                    loaded.add(child.id)
        for name, line in assigned.items():
            if name not in loaded:
                self._add(
                    category="Unused Variables",
                    severity="Low",
                    title=f"Unused local variable '{name}'",
                    description=f"Variable '{name}' is assigned in '{fn.name}' but never read.",
                    why_it_matters="Unused assignments clutter logic and often indicate a forgotten calculation or typo.",
                    line=line,
                    rule_id="AST-UNUSED-VAR",
                    suggested_fix=f"Use '{name}', remove the assignment, or prefix it with '_' if intentionally ignored.",
                )

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:
            self._add(
                category="Potential Exception Handling Problems",
                severity="High",
                title="Bare 'except:' clause catches system-exiting exceptions",
                description="Using bare 'except:' catches KeyboardInterrupt, SystemExit, and masks unexpected errors.",
                why_it_matters="Swallowing all exceptions makes debugging hard and can prevent clean shutdown.",
                line=node.lineno,
                rule_id="AST-BARE-EXCEPT",
                suggested_fix="Catch a specific exception class such as `except ValueError as exc:` and log or handle it.",
            )
        if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            self._add(
                category="Potential Exception Handling Problems",
                severity="Medium",
                title="Silent exception suppression ('except ...: pass')",
                description="Caught exception is silently ignored with 'pass'.",
                why_it_matters="Silent failure hides runtime faults and complicates root-cause diagnosis.",
                line=node.lineno,
                rule_id="AST-SILENT-EXCEPT",
                suggested_fix="Log the exception context or re-raise after cleanup.",
            )
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        if isinstance(node.test, ast.Constant) and isinstance(node.test.value, bool):
            self._add(
                category="Incorrect Conditions",
                severity="Medium",
                title=f"Constant boolean condition ('if {node.test.value}:')",
                description="Condition always evaluates to the same boolean constant.",
                why_it_matters="One branch is effectively dead code and may indicate a logic mistake.",
                line=node.lineno,
                rule_id="AST-CONST-IF",
                suggested_fix="Replace the constant with the intended runtime predicate or remove the dead branch.",
            )
        self._check_unreachable_in_block(node.body)
        self._check_unreachable_in_block(node.orelse)
        self.generic_visit(node)

    def visit_While(self, node: ast.While) -> None:
        self._loop_depth += 1
        if isinstance(node.test, ast.Constant) and node.test.value is True:
            has_exit = any(isinstance(n, (ast.Break, ast.Return, ast.Raise)) for n in ast.walk(node))
            if not has_exit:
                self._add(
                    category="Infinite Loop Risks",
                    severity="Critical",
                    title="Potential infinite loop ('while True' without exit)",
                    description="A 'while True' loop contains no break, return, or raise statement.",
                    why_it_matters="Without a reachable termination condition, execution can hang indefinitely.",
                    line=node.lineno,
                    rule_id="AST-INFINITE-LOOP",
                    suggested_fix="Add an explicit termination condition or break/return path inside the loop.",
                )
        self._check_unreachable_in_block(node.body)
        self.generic_visit(node)
        self._loop_depth -= 1

    def visit_For(self, node: ast.For) -> None:
        self._loop_depth += 1
        if self._loop_depth >= 3:
            self._add(
                category="Performance Bottleneck",
                severity="Medium",
                title=f"Deeply nested loop (depth {self._loop_depth})",
                description="Triple-or-deeper nested loop can degrade rapidly into O(n^3) or worse complexity.",
                why_it_matters="Scalability degrades sharply as input collections grow.",
                line=node.lineno,
                rule_id="AST-DEEP-LOOP",
                suggested_fix="Consider hash-map/set lookups, indexing, or breaking out inner transformations.",
            )
        self._check_unreachable_in_block(node.body)
        self.generic_visit(node)
        self._loop_depth -= 1

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            if isinstance(node.right, ast.Constant) and node.right.value == 0:
                self._add(
                    category="Runtime Error Risks",
                    severity="Critical",
                    title="Division or modulo by literal zero",
                    description="Operation divides by constant 0, which always raises ZeroDivisionError.",
                    why_it_matters="This immediately crashes at runtime when the branch executes.",
                    line=node.lineno,
                    rule_id="AST-ZERO-DIV",
                    suggested_fix="Ensure the divisor is non-zero and validate denominator inputs beforehand.",
                )
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        for op, comp in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
                self._add(
                    category="Incorrect Function Usage",
                    severity="Low",
                    title="Comparison to None using '==' or '!='",
                    description="Comparing against None should use identity operators ('is None' / 'is not None').",
                    why_it_matters="Custom __eq__ implementations can behave unexpectedly with None.",
                    line=node.lineno,
                    rule_id="AST-NONE-CMP",
                    suggested_fix="Use `is None` or `is not None`.",
                )
            elif isinstance(op, (ast.Is, ast.IsNot)) and isinstance(comp, ast.Constant) and isinstance(comp.value, (int, str, float)):
                self._add(
                    category="Incorrect Conditions",
                    severity="Medium",
                    title="Identity comparison ('is') with literal value",
                    description="Using 'is' on strings or integers checks object identity, not value equality.",
                    why_it_matters="Python only interns small integers/short strings; 'is' can silently fail at runtime.",
                    line=node.lineno,
                    rule_id="AST-IS-LITERAL",
                    suggested_fix="Replace `is` / `is not` with `==` / `!=` for value comparison.",
                )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Unmanaged open() without 'with' is caught at stmt level; catch risky calls here
        if isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec"}:
                self._add(
                    category="Security Vulnerability",
                    severity="Critical",
                    title=f"Use of dangerous dynamic code execution '{node.func.id}()'",
                    description=f"Calling {node.func.id}() executes arbitrary strings as Python code.",
                    why_it_matters="If any input reaches this call, attackers can achieve Remote Code Execution (RCE).",
                    line=node.lineno,
                    rule_id="AST-DANGEROUS-EVAL",
                    suggested_fix="Use ast.literal_eval() for safe data parsing or replace dynamic dispatch with a function map.",
                )
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if (
            isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "open"
        ):
            self._add(
                category="Runtime Error Risks",
                severity="Medium",
                title="File opened without context manager ('with open(...)')",
                description="Calling open() via plain assignment may leak file descriptors if an exception occurs.",
                why_it_matters="Unclosed file handles cause resource exhaustion and locked files on Windows.",
                line=node.lineno,
                rule_id="AST-UNMANAGED-OPEN",
                suggested_fix="Use `with open(...) as handle:` so the file is closed automatically.",
            )
        self.generic_visit(node)


def _map_ruff_category(code: str, msg: str) -> Tuple[str, str]:
    lower = msg.lower()
    if code.startswith("E9") or "syntax" in lower:
        return "Syntax Errors", "Critical"
    if code in {"F821", "F823"} or "undefined" in lower:
        return "Undefined Variables", "High"
    if code in {"F841", "F401"} or "unused" in lower:
        return "Unused Variables", "Low"
    if code.startswith("S"):
        return "Security Vulnerability", "High"
    if code == "E722" or "bare `except`" in lower:
        return "Potential Exception Handling Problems", "High"
    if code.startswith("B"):
        return "Runtime Error Risks", "Medium"
    if code.startswith("E") or code.startswith("W"):
        return "Incorrect Function Usage", "Low"
    return "Logical Errors", "Medium"


def _run_ruff(temp_file: str, code: str, file_path: str) -> List[Finding]:
    ruff_bin = _find_python_tool("ruff")
    if not ruff_bin:
        return []
    try:
        proc = subprocess.run(
            [ruff_bin, "check", "--select", "E,F,W,B,S", "--output-format", "json", temp_file],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        raw = proc.stdout.strip()
        if not raw:
            return []
        items = json.loads(raw)
        findings: List[Finding] = []
        for item in items:
            rule_code = str(item.get("code") or "RUFF")
            message = str(item.get("message") or "Ruff diagnostic")
            line = int((item.get("location") or {}).get("row") or 1)
            category, severity = _map_ruff_category(rule_code, message)
            snippet, clamped = extract_snippet(code, line)
            fix_info = item.get("fix") or {}
            fix_msg = fix_info.get("message") if isinstance(fix_info, dict) else None
            findings.append(
                Finding(
                    file_path=file_path,
                    category=category,
                    severity=severity,
                    title=f"Ruff {rule_code}: {message}",
                    description=message,
                    why_it_matters="Flagged by Ruff static linter for correctness, style, or safety.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.95,
                    detection_source="static_analyzer",
                    rule_id=f"RUFF-{rule_code}",
                    suggested_fix=fix_msg or "Review the flagged line and address the Ruff diagnostic.",
                )
            )
        return findings
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return []


def _run_pylint(temp_file: str, code: str, file_path: str) -> List[Finding]:
    pylint_bin = _find_python_tool("pylint")
    if not pylint_bin:
        return []
    try:
        proc = subprocess.run(
            [
                pylint_bin,
                "--output-format=json",
                "--disable=C0114,C0115,C0116,C0103,R0903",
                temp_file,
            ],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        raw = proc.stdout.strip()
        if not raw or not raw.startswith("["):
            return []
        items = json.loads(raw)
        findings: List[Finding] = []
        severity_map = {"fatal": "Critical", "error": "High", "warning": "Medium", "refactor": "Low", "convention": "Informational"}
        for item in items[:25]:
            msg_type = str(item.get("type", "warning")).lower()
            symbol = str(item.get("symbol", "pylint"))
            message = str(item.get("message", "Pylint issue"))
            line = int(item.get("line") or 1)
            sev = severity_map.get(msg_type, "Low")
            cat = "Undefined Variables" if "undefined" in symbol else (
                "Unused Variables" if "unused" in symbol else (
                    "Runtime Error Risks" if msg_type in {"error", "fatal"} else "Logical Errors"
                )
            )
            snippet, clamped = extract_snippet(code, line)
            findings.append(
                Finding(
                    file_path=file_path,
                    category=cat,
                    severity=sev,
                    title=f"Pylint ({symbol}): {message[:90]}",
                    description=message,
                    why_it_matters="Detected by Pylint static semantic analysis.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=0.92,
                    detection_source="static_analyzer",
                    rule_id=f"PYLINT-{item.get('message-id', symbol)}",
                    suggested_fix=f"Resolve Pylint diagnostic '{symbol}'.",
                )
            )
        return findings
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return []


def _run_bandit(temp_file: str, code: str, file_path: str) -> List[Finding]:
    bandit_bin = _find_python_tool("bandit")
    if not bandit_bin:
        return []
    try:
        proc = subprocess.run(
            [bandit_bin, "-f", "json", "-q", temp_file],
            capture_output=True,
            text=True,
            timeout=settings.ANALYSIS_TIMEOUT_SECONDS,
            check=False,
        )
        raw = proc.stdout.strip()
        if not raw:
            return []
        data = json.loads(raw)
        results = data.get("results") or []
        findings: List[Finding] = []
        sev_map = {"HIGH": "Critical", "MEDIUM": "High", "LOW": "Medium"}
        conf_map = {"HIGH": 0.96, "MEDIUM": 0.85, "LOW": 0.72}
        for item in results:
            line = int(item.get("line_number") or 1)
            test_id = str(item.get("test_id") or "B000")
            issue_text = str(item.get("issue_text") or "Security issue detected")
            sev = sev_map.get(str(item.get("issue_severity", "MEDIUM")).upper(), "Medium")
            conf = conf_map.get(str(item.get("issue_confidence", "MEDIUM")).upper(), 0.8)
            snippet, clamped = extract_snippet(code, line)
            cwe = (item.get("issue_cwe") or {}).get("id")
            findings.append(
                Finding(
                    file_path=file_path,
                    category="Security Vulnerability",
                    severity=sev,
                    title=f"Bandit {test_id}: {issue_text[:95]}",
                    description=issue_text,
                    why_it_matters="Bandit security scanner identified an unsafe Python construct or pattern.",
                    line_number=clamped,
                    code_snippet=snippet,
                    confidence=conf,
                    detection_source="static_analyzer",
                    rule_id=f"BANDIT-{test_id}",
                    suggested_fix="Replace the flagged construct with a hardened, parameterized, or standard-library safe alternative.",
                    extra={"cwe_id": f"CWE-{cwe}" if cwe else ""},
                )
            )
        return findings
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return []


def analyze_python(code: str, file_path: str = "snippet.py", run_external: bool = True) -> Tuple[List[Finding], List[str], bool]:
    """Run Python AST analysis + optional Ruff, Pylint, Bandit in a clean isolated temp file."""
    findings: List[Finding] = []
    tools_used = ["python_ast"]
    syntax_valid = True

    try:
        tree = ast.parse(code, filename=file_path)
        visitor = _PythonASTVisitor(code, file_path)
        visitor.visit(tree)
        findings.extend(visitor.findings)
    except SyntaxError as exc:
        syntax_valid = False
        line = exc.lineno or 1
        snippet, clamped = extract_snippet(code, line)
        findings.append(
            Finding(
                file_path=file_path,
                category="Syntax Errors",
                severity="Critical",
                title=f"Python SyntaxError: {exc.msg}",
                description=f"Parser failed at line {clamped}, column {exc.offset or 1}: {exc.msg}.",
                why_it_matters="Code with syntax errors cannot be parsed or executed by Python.",
                line_number=clamped,
                code_snippet=snippet,
                confidence=1.0,
                detection_source="compiler_diagnostic",
                rule_id="PY-SYNTAX",
                suggested_fix="Fix the syntax near the highlighted line (check colons, indentation, quotes, or brackets).",
            )
        )

    if run_external:
        fd, temp_path = tempfile.mkstemp(suffix=".py", prefix="acg_py_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(code)
            ruff_findings = _run_ruff(temp_path, code, file_path)
            if _find_python_tool("ruff"):
                tools_used.append("ruff")
            findings.extend(ruff_findings)

            bandit_findings = _run_bandit(temp_path, code, file_path)
            if _find_python_tool("bandit"):
                tools_used.append("bandit")
            findings.extend(bandit_findings)

            pylint_findings = _run_pylint(temp_path, code, file_path)
            if _find_python_tool("pylint"):
                tools_used.append("pylint")
            findings.extend(pylint_findings)
        finally:
            try:
                os.remove(temp_path)
            except OSError:
                pass

    return findings, tools_used, syntax_valid
