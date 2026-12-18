"""Repository intelligence: structure discovery, dependency mapping, cross-file bug detection, and RCA."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
import json
from pathlib import PurePosixPath
import re
from typing import Dict, List, Optional, Set, Tuple

from app.analyzers.base import SEVERITY_ORDER, Finding


_STDLIB_HINTS = {
    "abc", "argparse", "ast", "asyncio", "collections", "contextlib", "copy", "csv",
    "dataclasses", "datetime", "decimal", "difflib", "enum", "functools", "glob",
    "hashlib", "hmac", "http", "importlib", "inspect", "io", "itertools", "json",
    "logging", "math", "os", "pathlib", "pickle", "platform", "random", "re",
    "secrets", "shutil", "signal", "socket", "sqlite3", "statistics", "string",
    "subprocess", "sys", "tempfile", "threading", "time", "traceback", "typing",
    "unittest", "urllib", "uuid", "warnings", "zipfile",
}

_PY_IMPORT_TO_PIP = {
    "PIL": "pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "yaml": "pyyaml",
    "bs4": "beautifulsoup4",
    "jose": "python-jose",
    "dotenv": "python-dotenv",
}


@dataclass
class RepoIntelligence:
    files: List[str]
    languages: Dict[str, int]
    frameworks: List[str]
    test_files: List[str]
    entry_points: List[str]
    dependency_graph: Dict[str, List[str]] = field(default_factory=dict)
    reverse_dependencies: Dict[str, List[str]] = field(default_factory=dict)
    external_imports: Dict[str, List[str]] = field(default_factory=dict)
    cross_file_findings: List[Finding] = field(default_factory=list)
    language_execution_support: Dict[str, Dict[str, object]] = field(default_factory=dict)


def _normalize_rel(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def _module_to_candidates(module_name: str, current_file: str, level: int = 0) -> List[str]:
    """Convert a Python import (including relative imports) into candidate repo file paths."""
    cur_dir = PurePosixPath(_normalize_rel(current_file)).parent
    if level > 0:
        base = cur_dir
        for _ in range(level - 1):
            base = base.parent
        parts = module_name.split(".") if module_name else []
        target = base.joinpath(*parts) if parts else base
        target_str = str(target).replace("\\", "/").lstrip("./")
        if not target_str or target_str == ".":
            return []
        return [f"{target_str}.py", f"{target_str}/__init__.py"]

    parts = module_name.split(".")
    joined = "/".join(parts)
    candidates = [f"{joined}.py", f"{joined}/__init__.py"]
    if str(cur_dir) not in {"", "."}:
        candidates.append(f"{cur_dir}/{joined}.py")
        candidates.append(f"{cur_dir}/{joined}/__init__.py")
    return candidates


def _extract_python_exports(code: str) -> Set[str]:
    """Return top-level symbols defined in a Python module."""
    exports: Set[str] = set()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return exports
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            exports.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    exports.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            exports.add(node.target.id)
    return exports


def _detect_frameworks(files_map: Dict[str, str]) -> List[str]:
    frameworks: Set[str] = set()
    joined_paths = " ".join(files_map.keys()).lower()
    if "pytest" in joined_paths or any(
        PurePosixPath(p).name.startswith("test_") or PurePosixPath(p).name.endswith("_test.py")
        for p in files_map
    ):
        frameworks.add("pytest")
    for fp, code in files_map.items():
        lower = code.lower()
        name = PurePosixPath(fp).name.lower()
        if "fastapi" in lower:
            frameworks.add("FastAPI")
        if "flask" in lower:
            frameworks.add("Flask")
        if "django" in lower:
            frameworks.add("Django")
        if "react" in lower or name.endswith(".tsx") or name.endswith(".jsx"):
            frameworks.add("React")
        if "express" in lower:
            frameworks.add("Express")
        if "sqlalchemy" in lower:
            frameworks.add("SQLAlchemy")
        if "vitest" in lower or ("describe(" in lower and "expect(" in lower and name.endswith((".ts", ".tsx"))):
            frameworks.add("Vitest")
        if "jest" in lower:
            frameworks.add("Jest")
    return sorted(frameworks)


def _find_cycles(graph: Dict[str, List[str]]) -> List[List[str]]:
    visited: Set[str] = set()
    stack: Set[str] = set()
    path: List[str] = []
    cycles: List[List[str]] = []

    def dfs(node: str) -> None:
        visited.add(node)
        stack.add(node)
        path.append(node)
        for nxt in graph.get(node, []):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in stack:
                idx = path.index(nxt)
                cycles.append(path[idx:] + [nxt])
        path.pop()
        stack.remove(node)

    for node in sorted(graph):
        if node not in visited:
            dfs(node)
    return cycles


def _parse_requirements_txt(content: str) -> Set[str]:
    pkgs: Set[str] = set()
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        name = re.split(r"[=<>!~;\[\s]", line, maxsplit=1)[0].strip().lower()
        if name:
            pkgs.add(name.replace("_", "-"))
    return pkgs


def _parse_package_json_deps(content: str) -> Set[str]:
    try:
        obj = json.loads(content)
    except json.JSONDecodeError:
        return set()
    deps: Set[str] = set()
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        sec = obj.get(key)
        if isinstance(sec, dict):
            deps.update(str(k).lower() for k in sec.keys())
    return deps


def get_language_execution_support(
    languages: Dict[str, int],
    test_files: List[str],
    files_pairs: Optional[List[Tuple[str, str]]] = None,
) -> Dict[str, Dict[str, object]]:
    """Explicitly declare static analysis vs sandbox test execution capabilities per detected language."""
    from app.services.sandbox_runner import detect_js_ts_test_environment, get_sandbox_capabilities

    caps = get_sandbox_capabilities()
    docker_active = caps["isolation_mode"] == "docker_container"
    support: Dict[str, Dict[str, object]] = {}
    if "python" in languages:
        has_py_tests = any(tf.endswith(".py") for tf in test_files)
        support["python"] = {
            "static_analysis": True,
            "sandbox_test_execution": True,
            "test_runner": "pytest" if has_py_tests else "py_compile + import probe",
            "isolation_mode": caps["isolation_mode"],
            "limitations": "Runs inside isolated temp workspace (Docker unavailable on host)."
            if not docker_active
            else "Runs inside network-disabled, read-only Docker container.",
        }
    js_env = detect_js_ts_test_environment(files_pairs or [])
    for js_lang in ("javascript", "typescript"):
        if js_lang in languages:
            support[js_lang] = {
                "static_analysis": True,
                "sandbox_test_execution": bool(docker_active and js_env.supported_for_docker_execution),
                "test_runner": js_env.framework,
                "package_manager": js_env.package_manager,
                "lockfile": js_env.lockfile,
                "config_file": js_env.config_file,
                "limitations": js_env.reason
                if not docker_active
                else "Hardened offline Docker container execution enabled.",
            }
    for other in sorted(languages):
        if other not in support and other != "unknown":
            support[other] = {
                "static_analysis": True,
                "sandbox_test_execution": False,
                "test_runner": None,
                "limitations": "Static and pattern analysis only; automated sandbox test execution not implemented for this language.",
            }
    return support


def prioritize_findings(findings: List[Finding]) -> List[Finding]:
    """Order findings deterministically by severity (Critical -> Informational) and confidence."""
    return sorted(
        findings,
        key=lambda f: (-SEVERITY_ORDER.get(f.severity, 0), -float(f.confidence), f.file_path, f.line_number),
    )


def analyze_repository_intelligence(files: List[Tuple[str, str, str]]) -> RepoIntelligence:
    """Build cross-file dependency graph and detect import/dependency/architectural bugs."""
    files_map: Dict[str, str] = {_normalize_rel(fp): code for fp, code, _ in files}
    languages: Dict[str, int] = {}
    test_files: List[str] = []
    entry_points: List[str] = []
    dependency_graph: Dict[str, List[str]] = {fp: [] for fp in files_map}
    reverse_deps: Dict[str, List[str]] = {fp: [] for fp in files_map}
    external_imports: Dict[str, List[str]] = {}
    cross_findings: List[Finding] = []

    req_pkgs: Optional[Set[str]] = None
    pkg_json_deps: Optional[Set[str]] = None
    for fp, code in files_map.items():
        fname = PurePosixPath(fp).name.lower()
        if fname == "requirements.txt":
            req_pkgs = _parse_requirements_txt(code)
        elif fname == "package.json":
            pkg_json_deps = _parse_package_json_deps(code)

    python_exports: Dict[str, Set[str]] = {}
    for fp, code, lang in files:
        norm = _normalize_rel(fp)
        resolved_lang = lang or ("python" if norm.endswith(".py") else "unknown")
        if PurePosixPath(norm).suffix.lower() in {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".c", ".h", ".cpp", ".hpp", ".go", ".php"}:
            languages[resolved_lang] = languages.get(resolved_lang, 0) + 1
        fname = PurePosixPath(norm).name.lower()
        if fname.startswith("test_") or fname.endswith("_test.py") or ".test." in fname or ".spec." in fname:
            test_files.append(norm)
        if fname in {"main.py", "app.py", "index.py", "server.py", "index.ts", "index.js", "main.ts"}:
            entry_points.append(norm)
        if norm.endswith(".py"):
            python_exports[norm] = _extract_python_exports(code)

    # Parse imports across Python and JS/TS files
    for fp, code in files_map.items():
        if fp.endswith((".js", ".jsx", ".ts", ".tsx")):
            for idx, line in enumerate(code.splitlines(), start=1):
                m = re.search(r"""(?:from\s+|require\s*\(\s*)['"]([^'"]+)['"]""", line)
                if not m:
                    continue
                target_spec = m.group(1)
                if target_spec.startswith("."):
                    cur_dir = PurePosixPath(fp).parent
                    parts = (cur_dir / target_spec).parts
                    norm_parts: List[str] = []
                    for part in parts:
                        if part in {"", "."}:
                            continue
                        if part == "..":
                            if norm_parts:
                                norm_parts.pop()
                        else:
                            norm_parts.append(part)
                    resolved = "/".join(norm_parts)
                    matched = next(
                        (
                            cand
                            for ext in ("", ".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.js")
                            for cand in [f"{resolved}{ext}"]
                            if cand in files_map
                        ),
                        None,
                    )
                    if matched:
                        if matched not in dependency_graph[fp]:
                            dependency_graph[fp].append(matched)
                            reverse_deps[matched].append(fp)
                    else:
                        cross_findings.append(
                            Finding(
                                file_path=fp,
                                category="Import / Dependency Error",
                                severity="High",
                                title=f"Unresolved JS/TS relative import '{target_spec}'",
                                description=f"'{fp}' imports '{target_spec}', which does not resolve to any file in the repository.",
                                why_it_matters="Broken relative imports cause module resolution or bundler failures.",
                                line_number=idx,
                                code_snippet=line.strip(),
                                confidence=0.92,
                                detection_source="static_analyzer",
                                rule_id="REPO-JS-BROKEN-IMPORT",
                                suggested_fix=f"Create the target module for '{target_spec}' or fix the relative path in '{fp}'.",
                            )
                        )
                else:
                    pkg_root = target_spec.split("/")[0] if not target_spec.startswith("@") else "/".join(target_spec.split("/")[:2])
                    external_imports.setdefault(fp, []).append(pkg_root)
                    if pkg_json_deps is not None and pkg_root.lower() not in pkg_json_deps and pkg_root not in {"fs", "path", "os", "http", "https", "crypto", "url", "util"}:
                        cross_findings.append(
                            Finding(
                                file_path=fp,
                                category="Dependency Issue",
                                severity="Medium",
                                title=f"Package '{pkg_root}' missing from package.json",
                                description=f"'{fp}' imports '{pkg_root}', which is not listed in package.json dependencies.",
                                why_it_matters="Missing package declarations cause runtime ModuleNotFound errors in fresh installs.",
                                line_number=idx,
                                code_snippet=line.strip(),
                                confidence=0.86,
                                detection_source="static_analyzer",
                                rule_id="REPO-JS-MISSING-DEP",
                                suggested_fix=f"Add '{pkg_root}' to dependencies or devDependencies in package.json.",
                            )
                        )
            continue

        if not fp.endswith(".py"):
            continue

        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_mod = alias.name.split(".")[0]
                    candidates = _module_to_candidates(alias.name, fp, level=0)
                    matched = next((c for c in candidates if c in files_map), None)
                    if matched:
                        if matched not in dependency_graph[fp]:
                            dependency_graph[fp].append(matched)
                            reverse_deps[matched].append(fp)
                    elif top_mod not in _STDLIB_HINTS:
                        external_imports.setdefault(fp, []).append(top_mod)
                        _check_py_manifest_dep(fp, top_mod, node.lineno, code, req_pkgs, cross_findings)
            elif isinstance(node, ast.ImportFrom):
                mod_name = node.module or ""
                candidates = _module_to_candidates(mod_name, fp, level=node.level)
                matched = next((c for c in candidates if c in files_map), None)
                if matched:
                    if matched not in dependency_graph[fp]:
                        dependency_graph[fp].append(matched)
                        reverse_deps[matched].append(fp)
                    target_exports = python_exports.get(matched, set())
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        if target_exports and alias.name not in target_exports:
                            cross_findings.append(
                                Finding(
                                    file_path=fp,
                                    category="Import / Dependency Error",
                                    severity="Critical",
                                    title=f"Broken symbol import '{alias.name}' from '{matched}'",
                                    description=(
                                        f"'{fp}' imports '{alias.name}' from '{matched}', "
                                        f"but '{alias.name}' is not defined in '{matched}'."
                                    ),
                                    why_it_matters="Importing a missing symbol causes an immediate ImportError at runtime.",
                                    line_number=node.lineno,
                                    code_snippet=code.splitlines()[node.lineno - 1]
                                    if 0 < node.lineno <= len(code.splitlines())
                                    else "",
                                    confidence=0.96,
                                    detection_source="static_analyzer",
                                    rule_id="REPO-MISSING-SYMBOL",
                                    suggested_fix=f"Define '{alias.name}' in '{matched}' or fix the import name in '{fp}'.",
                                )
                            )
                elif node.level > 0:
                    cross_findings.append(
                        Finding(
                            file_path=fp,
                            category="Import / Dependency Error",
                            severity="Critical",
                            title=f"Unresolved relative import '{'.' * node.level}{mod_name}'",
                            description=f"Relative import in '{fp}' does not resolve to any file in the uploaded repository.",
                            why_it_matters="Unresolved relative imports raise ImportError/ModuleNotFoundError when executed.",
                            line_number=node.lineno,
                            code_snippet=code.splitlines()[node.lineno - 1]
                            if 0 < node.lineno <= len(code.splitlines())
                            else "",
                            confidence=0.95,
                            detection_source="static_analyzer",
                            rule_id="REPO-BROKEN-REL-IMPORT",
                            suggested_fix=f"Ensure target module '{mod_name}' exists or correct the relative import path.",
                        )
                    )
                else:
                    top_mod = mod_name.split(".")[0] if mod_name else ""
                    if top_mod and top_mod not in _STDLIB_HINTS:
                        external_imports.setdefault(fp, []).append(top_mod)
                        _check_py_manifest_dep(fp, top_mod, node.lineno, code, req_pkgs, cross_findings)

    # Detect circular dependencies across modules
    for cycle in _find_cycles(dependency_graph)[:3]:
        origin = cycle[0]
        cross_findings.append(
            Finding(
                file_path=origin,
                category="Architecture / Dependency",
                severity="High",
                title=f"Circular import detected: {' -> '.join(cycle)}",
                description=f"Modules form a circular dependency chain: {' -> '.join(cycle)}.",
                why_it_matters="Circular imports cause partially initialized module ImportError failures at startup.",
                line_number=1,
                code_snippet="",
                confidence=0.92,
                detection_source="static_analyzer",
                rule_id="REPO-CIRCULAR-IMPORT",
                suggested_fix="Extract shared types or helpers into a separate module to break the cycle.",
            )
        )

    lang_support = get_language_execution_support(
        languages,
        test_files,
        files_pairs=[(fp, code) for fp, code in files_map.items()],
    )
    return RepoIntelligence(
        files=sorted(files_map.keys()),
        languages=languages,
        frameworks=_detect_frameworks(files_map),
        test_files=sorted(test_files),
        entry_points=sorted(entry_points),
        dependency_graph=dependency_graph,
        reverse_dependencies=reverse_deps,
        external_imports=external_imports,
        cross_file_findings=prioritize_findings(cross_findings),
        language_execution_support=lang_support,
    )


def _check_py_manifest_dep(
    fp: str,
    top_mod: str,
    lineno: int,
    code: str,
    req_pkgs: Optional[Set[str]],
    out_findings: List[Finding],
) -> None:
    if req_pkgs is None:
        return
    normalized_mod = _PY_IMPORT_TO_PIP.get(top_mod, top_mod).lower().replace("_", "-")
    if normalized_mod not in req_pkgs and top_mod.lower().replace("_", "-") not in req_pkgs:
        out_findings.append(
            Finding(
                file_path=fp,
                category="Dependency Issue",
                severity="Medium",
                title=f"Dependency '{top_mod}' missing from requirements.txt",
                description=f"'{fp}' imports external package '{top_mod}', which is not declared in requirements.txt.",
                why_it_matters="Undeclared external dependencies fail with ModuleNotFoundError in clean environments.",
                line_number=lineno,
                code_snippet=code.splitlines()[lineno - 1] if 0 < lineno <= len(code.splitlines()) else "",
                confidence=0.85,
                detection_source="static_analyzer",
                rule_id="REPO-MISSING-DEPENDENCY",
                suggested_fix=f"Add '{normalized_mod}' to requirements.txt.",
            )
        )


def build_root_cause_report(finding: Finding, repo_intel: Optional[RepoIntelligence]) -> Dict[str, object]:
    """Produce a structured, dependency-grounded root cause record distinguishing symptom vs cause."""
    fp = _normalize_rel(finding.file_path)
    imports = repo_intel.dependency_graph.get(fp, []) if repo_intel else []
    dependents = repo_intel.reverse_dependencies.get(fp, []) if repo_intel else []
    related = list(dict.fromkeys(imports + dependents))[:5]
    execution_path = dependents[:2] + [fp] + imports[:2]

    return {
        "file_path": fp,
        "line_number": finding.line_number,
        "title": finding.title,
        "category": finding.category,
        "severity": finding.severity,
        "confidence": finding.confidence,
        "symptom": f"{finding.title} observed at {fp}:L{finding.line_number}",
        "underlying_cause": finding.description,
        "impact": finding.why_it_matters,
        "execution_path": " -> ".join(execution_path),
        "imports": imports,
        "dependents": dependents,
        "related_files": related,
        "recommended_fix": finding.suggested_fix,
    }
