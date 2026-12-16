from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CodeVersion(Base):
    __tablename__ = "code_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(255), default="snippet.py", nullable=False)
    original_code_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    original_code_stored: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    suggested_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    validation_status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    validation_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    analysis: Mapped["Analysis"] = relationship("Analysis", back_populates="code_versions")
