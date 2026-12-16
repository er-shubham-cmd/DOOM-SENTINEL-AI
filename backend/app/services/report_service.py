from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.analysis import Analysis
from app.models.report import Report


SECURITY_CATEGORIES = {
    "Security Vulnerability",
    "Hardcoded Credentials",
    "SQL Injection Risks",
    "Unsafe Input Handling",
    "Insecure Deserialization",
    "Sensitive Information Exposure",
    "Unsafe Function Usage",
    "Weak Cryptographic Practices",
    "Insecure Configuration Patterns",
}

PERFORMANCE_CATEGORIES = {"Performance Bottleneck"}


def build_report_payload(analysis: Analysis) -> Dict[str, Any]:
    summary_data: Dict[str, Any] = {}
    if analysis.summary_json:
        try:
            summary_data = json.loads(analysis.summary_json)
        except json.JSONDecodeError:
            summary_data = {}

    bug_findings: List[Dict[str, Any]] = []
    security_findings: List[Dict[str, Any]] = []
    performance_findings: List[Dict[str, Any]] = []

    for issue in analysis.issues:
        item = {
            "id": issue.id,
            "file_path": issue.file_path,
            "category": issue.category,
            "severity": issue.severity,
            "title": issue.title,
            "description": issue.description,
            "why_it_matters": issue.why_it_matters,
            "line_number": issue.line_number,
            "confidence": issue.confidence,
            "detection_source": issue.detection_source,
            "suggested_fix": issue.suggested_fix,
            "is_resolved": issue.is_resolved,
        }
        if issue.category in SECURITY_CATEGORIES:
            security_findings.append(item)
        elif issue.category in PERFORMANCE_CATEGORIES:
            performance_findings.append(item)
        else:
            bug_findings.append(item)

    suggested_corrections = [
        {
            "file_path": cv.file_path,
            "original_code_reference": cv.original_code_reference,
            "has_suggested_code": bool(cv.suggested_code),
            "validation_status": cv.validation_status or "not_validated",
            "validation_summary": cv.validation_summary or "",
        }
        for cv in analysis.code_versions
    ]

    ai_explanations = summary_data.get("ai_notes") or []
    if summary_data.get("ml_signals"):
        ai_explanations = list(ai_explanations) + [
            f"ML Risk Classifier ({analysis.ml_risk_score or 0}%): " + "; ".join(summary_data["ml_signals"])
        ]

    validation_summary = (
        f"Analyzed {analysis.files_count} file(s) totaling {analysis.lines_analyzed} lines in {analysis.language}. "
        f"Tools: {', '.join(summary_data.get('tools_used', ['static_analyzer']))}. "
        f"Syntax valid: {summary_data.get('syntax_valid', True)}."
    )

    return {
        "analysis_id": analysis.id,
        "project_name": analysis.project_name,
        "filename": analysis.filename,
        "language": analysis.language,
        "generated_at": datetime.now(timezone.utc),
        "files_analyzed": analysis.files_count,
        "total_lines_analyzed": analysis.lines_analyzed,
        "total_detected_issues": analysis.total_issues,
        "quality_score": analysis.quality_score,
        "ml_risk_score": analysis.ml_risk_score,
        "severity_distribution": {
            "Critical": analysis.critical_count,
            "High": analysis.high_count,
            "Medium": analysis.medium_count,
            "Low": analysis.low_count,
            "Informational": analysis.info_count,
        },
        "bug_findings": bug_findings,
        "security_findings": security_findings,
        "performance_findings": performance_findings,
        "suggested_corrections": suggested_corrections,
        "ai_explanations": ai_explanations,
        "validation_summary": validation_summary,
    }


def _safe_para(text: str, style: ParagraphStyle) -> Paragraph:
    escaped = (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return Paragraph(escaped, style)


def generate_report_file(db: Session, analysis: Analysis, fmt: str = "pdf") -> Path:
    storage_dir = Path(settings.REPORT_STORAGE_DIR)
    storage_dir.mkdir(parents=True, exist_ok=True)
    payload = build_report_payload(analysis)

    if fmt == "json":
        out_path = storage_dir / f"analysis_{analysis.id}_report.json"
        serializable = dict(payload)
        serializable["generated_at"] = payload["generated_at"].isoformat()
        out_path.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    else:
        out_path = storage_dir / f"analysis_{analysis.id}_report.pdf"
        styles = getSampleStyleSheet()
        title_style = styles["Title"]
        h2_style = styles["Heading2"]
        body_style = styles["BodyText"]
        small_style = ParagraphStyle("SmallCell", parent=body_style, fontSize=8, leading=10)

        doc = SimpleDocTemplate(str(out_path), pagesize=letter, title=f"DOOM SENTINEL AI Report #{analysis.id}")
        elements = [
            _safe_para(f"DOOM SENTINEL AI — Analysis Report #{analysis.id}", title_style),
            Spacer(1, 8),
            _safe_para(f"Project: {payload['project_name']} | File: {payload['filename']}", body_style),
            _safe_para(
                f"Language: {payload['language'].upper()} | Lines: {payload['total_lines_analyzed']} | "
                f"Quality Score: {payload['quality_score']}/100 | ML Risk: {payload['ml_risk_score'] or 0}%",
                body_style,
            ),
            _safe_para(f"Generated: {payload['generated_at'].strftime('%Y-%m-%d %H:%M UTC')}", body_style),
            Spacer(1, 12),
            _safe_para("Severity Distribution", h2_style),
        ]

        sev_rows = [["Severity", "Count"]] + [
            [k, str(v)] for k, v in payload["severity_distribution"].items()
        ]
        sev_table = Table(sev_rows, colWidths=[200, 100])
        sev_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94a3b8")),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                ]
            )
        )
        elements.extend([sev_table, Spacer(1, 14), _safe_para("Validation Summary", h2_style)])
        elements.append(_safe_para(payload["validation_summary"], body_style))
        elements.append(Spacer(1, 12))

        all_findings = payload["bug_findings"] + payload["security_findings"] + payload["performance_findings"]
        elements.append(_safe_para(f"Detected Findings ({len(all_findings)})", h2_style))

        if all_findings:
            rows = [["Line", "Severity", "Source", "Title & Fix"]]
            for item in all_findings[:50]:
                rows.append(
                    [
                        str(item["line_number"]),
                        item["severity"],
                        item["detection_source"],
                        _safe_para(
                            f"<b>{item['title']}</b><br/>{item['description']}<br/>"
                            f"<i>Fix:</i> {item.get('suggested_fix') or 'Review manually'}",
                            small_style,
                        ),
                    ]
                )
            table = Table(rows, colWidths=[38, 64, 98, 300], repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            elements.append(table)
        else:
            elements.append(_safe_para("No issues detected during analysis.", body_style))

        doc.build(elements)

    existing = (
        db.query(Report)
        .filter(Report.analysis_id == analysis.id, Report.format == fmt)
        .first()
    )
    if existing:
        existing.report_path = str(out_path)
    else:
        db.add(Report(analysis_id=analysis.id, format=fmt, report_path=str(out_path)))
    db.commit()
    return out_path
