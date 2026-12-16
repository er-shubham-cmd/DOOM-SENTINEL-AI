import ast
import re
from typing import Any, Dict, List, Optional, Tuple

from app.analyzers.base import extract_snippet, normalize_language


def _python_ast_performance(code: str) -> Tuple[int, int, List[Dict[str, Any]]]:
    findings: List[Dict[str, Any]] = []
    max_loop_depth = 0
    cyclomatic = 1

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return 0, 1, findings

    def walk_depth(node: ast.AST, loop_depth: int) -> None:
        nonlocal max_loop_depth, cyclomatic
        is_loop = isinstance(node, (ast.For, ast.AsyncFor, ast.While))
        new_depth = loop_depth + 1 if is_loop else loop_depth
        if new_depth > max_loop_depth:
            max_loop_depth = new_depth

        if isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.With)):
            cyclomatic += 1
        elif isinstance(node, ast.BoolOp):
            cyclomatic += max(0, len(node.values) - 1)

        if is_loop:
            # Check string += concatenation inside loop
            for child in ast.walk(node):
                if isinstance(child, ast.AugAssign) and isinstance(child.op, ast.Add):
                    if isinstance(child.target, ast.Name) and isinstance(child.value, (ast.Constant, ast.JoinedStr, ast.Name)):
                        if isinstance(child.value, (ast.Constant, ast.JoinedStr)) and (
                            not isinstance(child.value, ast.Constant) or isinstance(child.value.value, str)
                        ):
                            snippet, line = extract_snippet(code, child.lineno)
                            findings.append(
                                {
                                    "title": "String concatenation inside loop using '+='",
                                    "severity": "Medium",
                                    "line_number": line,
                                    "description": "Repeated string '+=' inside a loop allocates intermediate strings on each iteration.",
                                    "estimated_time_complexity": "O(n^2) worst-case string copies",
                                    "estimated_space_complexity": "O(n) temporary buffers",
                                    "suggested_optimization": "Collect fragments in a list and join once with ''.join(parts).",
                                    "trade_offs": "Slightly higher peak list pointer memory for substantially faster assembly.",
                                    "detection_source": "static_analyzer",
                                    "code_snippet": snippet,
                                }
                            )
                            break

            # Check repeated len()/sorted()/range(len(...)) or membership in list
            if new_depth == 2:
                snippet, line = extract_snippet(code, getattr(node, "lineno", 1))
                findings.append(
                    {
                        "title": "Quadratic nested loop pattern detected",
                        "severity": "Medium",
                        "line_number": line,
                        "description": "Nested iteration causes quadratic O(n*m) growth as collection sizes scale.",
                        "estimated_time_complexity": "O(n^2)",
                        "estimated_space_complexity": "O(1) auxiliary",
                        "suggested_optimization": "Index inner collection into a dict/set for O(1) average lookup.",
                        "trade_offs": "Uses O(n) extra memory for hash table in exchange for O(n) time.",
                        "detection_source": "static_analyzer",
                        "code_snippet": snippet,
                    }
                )
            elif new_depth >= 3:
                snippet, line = extract_snippet(code, getattr(node, "lineno", 1))
                findings.append(
                    {
                        "title": f"High-order nested loop (depth {new_depth})",
                        "severity": "High",
                        "line_number": line,
                        "description": f"Loop nesting depth of {new_depth} leads to polynomial O(n^{new_depth}) runtime.",
                        "estimated_time_complexity": f"O(n^{new_depth})",
                        "estimated_space_complexity": "O(1) auxiliary",
                        "suggested_optimization": "Pre-aggregate, sort+two-pointer, or hash inner dimensions.",
                        "trade_offs": "Increases auxiliary memory or preprocessing cost.",
                        "detection_source": "static_analyzer",
                        "code_snippet": snippet,
                    }
                )

        # Repeated expensive call inside loop body
        if is_loop:
            for stmt in getattr(node, "body", []):
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id in {"sorted", "sum", "min", "max"}:
                        snippet, line = extract_snippet(code, sub.lineno)
                        findings.append(
                            {
                                "title": f"Repeated '{sub.func.id}()' evaluation inside loop",
                                "severity": "Medium",
                                "line_number": line,
                                "description": f"Calling {sub.func.id}() inside a loop repeats O(n) or O(n log n) work on every iteration.",
                                "estimated_time_complexity": "O(n^2) or O(n^2 log n)",
                                "estimated_space_complexity": "O(n)",
                                "suggested_optimization": f"Hoist invariant '{sub.func.id}()' computation outside the loop.",
                                "trade_offs": "None if input collection is invariant inside the loop.",
                                "detection_source": "static_analyzer",
                                "code_snippet": snippet,
                            }
                        )
                        break

        for child in ast.iter_child_nodes(node):
            walk_depth(child, new_depth)

    walk_depth(tree, 0)
    return max_loop_depth, cyclomatic, findings


def _generic_performance(code: str) -> Tuple[int, int, List[Dict[str, Any]]]:
    findings: List[Dict[str, Any]] = []
    lines = code.splitlines()
    brace_depth = 0
    loop_depths: List[int] = []
    max_loop_depth = 0
    cyclomatic = 1

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if re.search(r"\b(if|else if|case|catch|\?\s*:)\b", stripped):
            cyclomatic += 1
        is_loop_line = bool(re.search(r"\b(?:foreach|for|while)\s*(?:\(|\{|.+\{)", stripped))
        if is_loop_line:
            cyclomatic += 1
            loop_depths.append(brace_depth)
            depth = len(loop_depths)
            max_loop_depth = max(max_loop_depth, depth)
            if depth >= 2:
                snippet, line_num = extract_snippet(code, idx)
                findings.append(
                    {
                        "title": f"Nested loop at depth {depth}",
                        "severity": "High" if depth >= 3 else "Medium",
                        "line_number": line_num,
                        "description": f"Nested loop construct suggests O(n^{depth}) scaling behavior.",
                        "estimated_time_complexity": f"O(n^{depth})",
                        "estimated_space_complexity": "O(1) auxiliary",
                        "suggested_optimization": "Pre-index lookup sets/maps or flatten nested scans.",
                        "trade_offs": "Trades O(n) hash/array space for faster runtime.",
                        "detection_source": "pattern_detector",
                        "code_snippet": snippet,
                    }
                )
        if re.search(r"\bawait\b", stripped) and loop_depths:
            snippet, line_num = extract_snippet(code, idx)
            findings.append(
                {
                    "title": "Sequential 'await' inside loop",
                    "severity": "Medium",
                    "line_number": line_num,
                    "description": "Awaiting asynchronous I/O sequentially inside a loop serializes latency.",
                    "estimated_time_complexity": "O(n * network_latency)",
                    "estimated_space_complexity": "O(n) promises if batched",
                    "suggested_optimization": "Batch independent operations with Promise.all() / bounded concurrency.",
                    "trade_offs": "Higher concurrent downstream load; use bounded batching for large arrays.",
                    "detection_source": "pattern_detector",
                    "code_snippet": snippet,
                }
            )
        if re.search(r"(?:\.=|\+=)\s*['\"`$]", stripped) and loop_depths:
            snippet, line_num = extract_snippet(code, idx)
            findings.append(
                {
                    "title": "String concatenation inside loop",
                    "severity": "Medium",
                    "line_number": line_num,
                    "description": "Repeated string concatenation inside a loop allocates repeated intermediate buffers.",
                    "estimated_time_complexity": "O(n^2) worst-case copies",
                    "estimated_space_complexity": "O(n)",
                    "suggested_optimization": "Use a builder/buffer (strings.Builder in Go, array+implode in PHP, or StringBuilder in Java).",
                    "trade_offs": "Slightly more upfront buffer management for linear O(n) assembly.",
                    "detection_source": "pattern_detector",
                    "code_snippet": snippet,
                }
            )
        brace_depth += line.count("{") - line.count("}")
        while loop_depths and brace_depth <= loop_depths[-1]:
            loop_depths.pop()

    return max_loop_depth, cyclomatic, findings


def analyze_performance(
    code: str,
    filename: str = "snippet.py",
    language: str = "auto",
    run_safe_microbenchmark: bool = False,
    optimized_code: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Theoretical algorithmic complexity & bottleneck analyzer.
    Strictly distinguishes theoretical complexity estimates from measured benchmarks.
    Never executes arbitrary uploaded user code on the main backend server.
    """
    resolved = normalize_language(language, filename, code)
    if resolved == "python":
        max_depth, cyclomatic, findings = _python_ast_performance(code)
    else:
        max_depth, cyclomatic, findings = _generic_performance(code)

    if max_depth == 0:
        est_time = "O(1) / O(n) linear operations"
    elif max_depth == 1:
        est_time = "O(n)"
    else:
        est_time = f"O(n^{max_depth})"

    est_space = "O(n) (collection allocations)" if re.search(r"(\[\]|dict\(|set\(|new\s+Array|malloc|std::vector|\bmake\s*\(\s*\[\]|array\s*\()", code) else "O(1) auxiliary"

    # Deduplicate findings by (line_number, title)
    unique: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for item in findings:
        unique.setdefault((item["line_number"], item["title"]), item)

    benchmark_note = (
        "Theoretical complexity is derived from AST/structural loop nesting and operation patterns. "
        "Arbitrary uploaded code is never executed on the main backend server for security; "
        "no synthetic runtime milliseconds are fabricated."
    )

    return {
        "language": resolved,
        "filename": filename,
        "complexity": {
            "estimated_time_complexity": est_time,
            "estimated_space_complexity": est_space,
            "max_loop_nesting": max_depth,
            "cyclomatic_complexity": cyclomatic,
            "analysis_basis": "Theoretical static AST/structural complexity model (not executed runtime).",
        },
        "findings": list(unique.values()),
        "benchmark_executed": False,
        "benchmark_note": benchmark_note,
        "benchmark_points": [],
    }
