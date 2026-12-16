from collections import defaultdict
from typing import Dict, List

from sqlalchemy.orm import Session

from app.models.analysis import Analysis
from app.schemas.dashboard import (
    DashboardStatsResponse,
    LanguageDistributionItem,
    QualityTrendPoint,
    RecentActivityItem,
    SeverityDistributionItem,
)


def get_dashboard_stats(db: Session, user_id: int) -> DashboardStatsResponse:
    analyses: List[Analysis] = (
        db.query(Analysis)
        .filter(Analysis.user_id == user_id)
        .order_by(Analysis.created_at.desc())
        .all()
    )

    total_analyses = len(analyses)
    total_detected = sum(a.total_issues for a in analyses)
    critical_issues = sum(a.critical_count for a in analyses)
    resolved_issues = sum(a.resolved_count for a in analyses)
    avg_quality = round(
        sum(a.quality_score for a in analyses) / total_analyses, 1
    ) if total_analyses else 100.0

    sev_totals = {
        "Critical": sum(a.critical_count for a in analyses),
        "High": sum(a.high_count for a in analyses),
        "Medium": sum(a.medium_count for a in analyses),
        "Low": sum(a.low_count for a in analyses),
        "Informational": sum(a.info_count for a in analyses),
    }
    severity_distribution = [
        SeverityDistributionItem(severity=sev, count=cnt)
        for sev, cnt in sev_totals.items()
    ]

    lang_groups: Dict[str, List[float]] = defaultdict(list)
    for a in analyses:
        lang_groups[a.language].append(a.quality_score)

    language_distribution = [
        LanguageDistributionItem(
            language=lang,
            count=len(scores),
            avg_quality_score=round(sum(scores) / len(scores), 1),
        )
        for lang, scores in sorted(lang_groups.items(), key=lambda x: -len(x[1]))
    ]

    day_buckets: Dict[str, List[Analysis]] = defaultdict(list)
    for a in reversed(analyses[-30:]):
        day_str = a.created_at.strftime("%Y-%m-%d")
        day_buckets[day_str].append(a)

    quality_trend = [
        QualityTrendPoint(
            date=day,
            avg_quality_score=round(sum(x.quality_score for x in items) / len(items), 1),
            analyses_count=len(items),
            issues_count=sum(x.total_issues for x in items),
        )
        for day, items in sorted(day_buckets.items())
    ]

    recent_analyses = [
        RecentActivityItem(
            analysis_id=a.id,
            filename=a.filename,
            project_name=a.project_name,
            language=a.language,
            total_issues=a.total_issues,
            critical_count=a.critical_count,
            quality_score=a.quality_score,
            status=a.status,
            created_at=a.created_at,
        )
        for a in analyses[:8]
    ]

    return DashboardStatsResponse(
        total_analyses=total_analyses,
        total_detected_issues=total_detected,
        critical_issues=critical_issues,
        resolved_issues=resolved_issues,
        average_quality_score=avg_quality,
        severity_distribution=severity_distribution,
        language_distribution=language_distribution,
        quality_trend=quality_trend,
        recent_analyses=recent_analyses,
    )
