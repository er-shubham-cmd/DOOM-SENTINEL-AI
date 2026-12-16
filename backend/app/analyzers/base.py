from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple


SUPPORTED_EXTENSIONS: Dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".go": "go",
    ".php": "php",
}

LANGUAGE_ALIASES: Dict[str, str] = {
    "py": "python",
    "python": "python",
    "js": "javascript",
    "jsx": "javascript",
    "javascript": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "typescript": "typescript",
    "java": "java",
    "c": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
    "go": "go",
    "golang": "go",
    "php": "php",
}

SEVERITY_ORDER: Dict[str, int] = {
    "Critical": 5,
    "High": 4,
    "Medium": 3,
    "Low": 2,
    "Informational": 1,
}

SEVERITY_PENALTY: Dict[str, float] = {
    "Critical": 18.0,
    "High": 11.0,
    "Medium": 5.5,
    "Low": 2.0,
    "Informational": 0.5,
}


@dataclass
class Finding:
    file_path: str
    category: str
    severity: str
    title: str
    description: str
    why_it_matters: str
    line_number: int
    code_snippet: str
    confidence: float
    detection_source: str  # static_analyzer | compiler_diagnostic | pattern_detector | ml_classifier | ai_suspicion | unverified_recommendation
    rule_id: Optional[str] = None
    suggested_fix: Optional[str] = None
    end_line_number: Optional[int] = None
    extra: Dict[str, str] = field(default_factory=dict)


def normalize_language(language: Optional[str], filename: Optional[str] = None, code: str = "") -> str:
    if language and language.lower() != "auto":
        mapped = LANGUAGE_ALIASES.get(language.strip().lower())
        if mapped:
            return mapped
    if filename:
        ext = Path(filename).suffix.lower()
        if ext in SUPPORTED_EXTENSIONS:
            return SUPPORTED_EXTENSIONS[ext]
    return infer_language_from_content(code)


def infer_language_from_content(code: str) -> str:
    sample = code[:4000]
    if re.search(r"<\?(?:php|=)|\$_(?:GET|POST|REQUEST|SERVER)\b", sample, re.IGNORECASE):
        return "php"
    if re.search(r"^\s*package\s+[A-Za-z_]\w*|\bfunc\s+[A-Za-z_]\w*\s*\(|:=\s*", sample, re.MULTILINE):
        return "go"
    if re.search(r"^\s*(import\s+java\.|public\s+class\s+\w+|System\.out\.print)", sample, re.MULTILINE):
        return "java"
    if re.search(r"^\s*#include\s*<(iostream|vector|string|memory|algorithm)>|\bstd::", sample, re.MULTILINE):
        return "cpp"
    if re.search(r"^\s*#include\s*<(stdio\.h|stdlib\.h|string\.h)>|\bprintf\s*\(|\bmalloc\s*\(", sample, re.MULTILINE):
        return "c"
    if re.search(r":\s*(string|number|boolean|Record<|Array<)|\binterface\s+\w+|\btype\s+\w+\s*=", sample):
        return "typescript"
    if re.search(r"\b(const|let|var)\s+\w+\s*=|\bfunction\s+\w+\s*\(|=>\s*\{|console\.log\(", sample):
        return "javascript"
    if re.search(r"^\s*(def\s+\w+|class\s+\w+|from\s+\w+\s+import|import\s+\w+)", sample, re.MULTILINE):
        return "python"
    return "python"


def validate_text_payload(raw_bytes: bytes, filename: str, max_bytes: int) -> Tuple[str, str]:
    """Validate uploaded file size, extension, encoding, and non-binary content."""
    if len(raw_bytes) == 0:
        raise ValueError(f"File '{filename}' is empty.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"File '{filename}' exceeds the {max_bytes // 1024} KB size limit.")

    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported extension '{ext}' for '{filename}'. Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    # Reject binary data disguised with source extensions
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError(f"Binary content detected in '{filename}'. Only UTF-8 source text is accepted.")

    for encoding in ("utf-8", "utf-8-sig"):
        try:
            text = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            text = ""
    else:
        raise ValueError(f"File '{filename}' is not valid UTF-8 text.")

    # Check printable character ratio to block binary/garbage payloads
    sample = text[:2048]
    if sample:
        non_printable = sum(1 for ch in sample if ord(ch) < 32 and ch not in "\r\n\t")
        if non_printable / len(sample) > 0.05:
            raise ValueError(f"File '{filename}' contains unexpected non-printable control characters.")

    detected_lang = SUPPORTED_EXTENSIONS[ext]
    return text, detected_lang


def extract_snippet(code: str, line_number: int, context_lines: int = 1) -> Tuple[str, int]:
    lines = code.splitlines()
    if not lines:
        return "", 1
    clamped = max(1, min(line_number, len(lines)))
    start = max(0, clamped - 1 - context_lines)
    end = min(len(lines), clamped + context_lines)
    numbered = [f"{idx + 1}: {lines[idx]}" for idx in range(start, end)]
    return "\n".join(numbered), clamped


def deduplicate_findings(findings: List[Finding], total_lines: int) -> List[Finding]:
    """Merge duplicate findings on the same file & line range while preferring authoritative sources."""
    source_priority = {
        "compiler_diagnostic": 5,
        "static_analyzer": 4,
        "pattern_detector": 3,
        "ml_classifier": 2,
        "ai_suspicion": 1,
        "unverified_recommendation": 0,
    }

    best: Dict[Tuple[str, int, str], Finding] = {}
    for item in findings:
        line = max(1, min(item.line_number, max(1, total_lines)))
        item.line_number = line
        norm_title = re.sub(r"[^a-z0-9]+", " ", item.title.lower()).strip()
        # Collapse tool-specific codes (e.g. Ruff F841 vs Pylint unused-variable) on same line
        canonical_topic = _canonical_topic(norm_title, item.category)
        key = (item.file_path, line, canonical_topic)
        existing = best.get(key)
        if existing is None:
            best[key] = item
            continue
        existing_score = (
            SEVERITY_ORDER.get(existing.severity, 0),
            source_priority.get(existing.detection_source, 0),
            existing.confidence,
        )
        new_score = (
            SEVERITY_ORDER.get(item.severity, 0),
            source_priority.get(item.detection_source, 0),
            item.confidence,
        )
        if new_score > existing_score:
            if not item.suggested_fix and existing.suggested_fix:
                item.suggested_fix = existing.suggested_fix
            best[key] = item

    result = list(best.values())
    result.sort(
        key=lambda f: (
            -SEVERITY_ORDER.get(f.severity, 0),
            f.file_path,
            f.line_number,
            f.title,
        )
    )
    return result


def _canonical_topic(norm_title: str, category: str) -> str:
    topic_map = [
        ("unused variable", "unused_var"),
        ("assigned to but never used", "unused_var"),
        ("unused import", "unused_import"),
        ("imported but unused", "unused_import"),
        ("undefined", "undefined_name"),
        ("not defined", "undefined_name"),
        ("bare except", "bare_except"),
        ("broad except", "bare_except"),
        ("sql injection", "sql_injection"),
        ("hardcoded", "hardcoded_secret"),
        ("password", "hardcoded_secret"),
        ("eval", "unsafe_eval"),
        ("exec", "unsafe_exec"),
        ("syntax", "syntax_error"),
        ("unreachable", "unreachable_code"),
        ("division by zero", "zero_division"),
        ("null", "null_deref"),
        ("nullptr", "null_deref"),
        ("memory leak", "memory_leak"),
        ("buffer overflow", "buffer_overflow"),
        ("md5", "weak_hash_md5"),
        ("insecure hash", "weak_hash_md5"),
        ("weak php cryptographic", "weak_hash_md5"),
        ("unserialize", "insecure_deserialization"),
        ("insecureskipverify", "tls_disabled"),
        ("tls certificate verification", "tls_disabled"),
        ("xss", "xss"),
        ("command", "command_injection"),
    ]
    combined = f"{norm_title} {category.lower()}"
    for needle, canonical in topic_map:
        if needle in combined:
            return canonical
    return f"{category.lower()}:{norm_title[:40]}"


def compute_quality_score(findings: List[Finding], lines_analyzed: int) -> float:
    if not findings:
        return 100.0
    raw_penalty = sum(
        SEVERITY_PENALTY.get(f.severity, 2.0) * (0.6 if f.detection_source == "ai_suspicion" else 1.0)
        for f in findings
    )
    # Normalize slightly for larger codebases while keeping short buggy snippets visibly penalized
    scale = max(1.0, (lines_analyzed / 120.0) ** 0.35)
    score = max(5.0, min(100.0, 100.0 - (raw_penalty / scale)))
    return round(score, 1)
