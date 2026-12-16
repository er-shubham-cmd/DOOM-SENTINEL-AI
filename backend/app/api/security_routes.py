from fastapi import APIRouter, Depends

from app.analyzers.base import deduplicate_findings, normalize_language
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.ai import SecurityFindingResponse, SecurityScanRequest, SecurityScanResponse
from app.security.scanner import scan_security

router = APIRouter(prefix="/security", tags=["Security Scanner"])


@router.post("/scan", response_model=SecurityScanResponse)
def security_scan(
    payload: SecurityScanRequest,
    current_user: User = Depends(get_current_user),
) -> SecurityScanResponse:
    _ = current_user
    lang = normalize_language(payload.language, payload.filename, payload.code)
    raw_findings, tools_used = scan_security(payload.code, filename=payload.filename, language=lang)
    findings = deduplicate_findings(raw_findings, total_lines=max(1, len(payload.code.splitlines())))

    severities = {f.severity for f in findings}
    if "Critical" in severities:
        risk_level = "Critical"
    elif "High" in severities:
        risk_level = "High"
    elif "Medium" in severities:
        risk_level = "Medium"
    elif findings:
        risk_level = "Low"
    else:
        risk_level = "None Detected"

    return SecurityScanResponse(
        language=lang,
        filename=payload.filename,
        tools_used=tools_used,
        total_findings=len(findings),
        risk_level=risk_level,
        findings=[
            SecurityFindingResponse(
                category=f.category,
                severity=f.severity,
                line_number=f.line_number,
                title=f.title,
                description=f.description,
                potential_impact=f.extra.get("potential_impact") or f.why_it_matters,
                recommended_practice=f.extra.get("recommended_practice") or f.suggested_fix or "",
                detection_source=f.detection_source,
                confidence=f.confidence,
                code_snippet=f.code_snippet,
                cwe_id=f.extra.get("cwe_id") or None,
            )
            for f in findings
        ],
    )
