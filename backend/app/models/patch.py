from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Patch(Base):
    """An AI-generated patch linked to an analysis/code version, with original vs suggested code."""

    __tablename__ = "patches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("code_versions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_path: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    original_code: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_code: Mapped[str] = mapped_column(Text, nullable=False)
    diff_patch: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    changed_lines: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array of line numbers
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expected_improvement: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    provider_used: Mapped[str] = mapped_column(String(32), default="offline", nullable=False)
    is_ai_generated: Mapped[bool] = mapped_column(default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    # pending | approved | rejected | applied | rolled_back
    is_approved: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_applied: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    analysis: Mapped["Analysis"] = relationship("Analysis", back_populates="patches")
    code_version: Mapped[Optional["CodeVersion"]] = relationship("CodeVersion")
    verifications: Mapped[List["PatchVerification"]] = relationship(
        "PatchVerification", back_populates="patch", cascade="all, delete-orphan"
    )


class PatchVerification(Base):
    """Explicit verification result for a patch: VERIFIED / FAILED / PARTIALLY VERIFIED / NOT VERIFIED."""

    __tablename__ = "patch_verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patch_id: Mapped[int] = mapped_column(
        ForeignKey("patches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default="NOT VERIFIED", nullable=False, index=True
    )
    # VERIFIED | FAILED | PARTIALLY VERIFIED | NOT VERIFIED
    previous_issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_issue_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    resolved_issues: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    remaining_issues: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    syntax_valid: Mapped[bool] = mapped_column(default=False, nullable=False)
    checks_run: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    regression_detected: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    patch: Mapped["Patch"] = relationship("Patch", back_populates="verifications")


class AgentExecution(Base):
    """Autonomous agent workflow execution record with progress state."""

    __tablename__ = "agent_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analysis_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    project_name: Mapped[str] = mapped_column(String(200), default="Agent Run", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    # queued | running | completed | failed | cancelled
    current_step: Mapped[str] = mapped_column(String(64), default="Repository Understanding", nullable=False)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    step_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array of steps
    total_issues_detected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    patches_generated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    patches_verified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship("User")
    analysis: Mapped[Optional["Analysis"]] = relationship("Analysis")


class PatchSet(Base):
    """Coordinated multi-file patch set linked to an analysis."""

    __tablename__ = "patch_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patch_set_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    related_issue_ids: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    affected_files_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON array
    combined_diff: Mapped[str] = mapped_column(Text, default="", nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), default="NOT VERIFIED", nullable=False, index=True
    )
    verification_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    regression_detected: Mapped[bool] = mapped_column(default=False, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    is_approved: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_applied: Mapped[bool] = mapped_column(default=False, nullable=False)
    provider_used: Mapped[str] = mapped_column(String(32), default="offline", nullable=False)
    is_ai_generated: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship("User")
    analysis: Mapped["Analysis"] = relationship("Analysis")
    files: Mapped[List["PatchSetFile"]] = relationship(
        "PatchSetFile", back_populates="patch_set", cascade="all, delete-orphan"
    )


class PatchSetFile(Base):
    """Individual file modification inside a coordinated PatchSet."""

    __tablename__ = "patch_set_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    patch_set_id: Mapped[int] = mapped_column(
        ForeignKey("patch_sets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(255), nullable=False)
    original_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    original_code: Mapped[str] = mapped_column(Text, nullable=False)
    proposed_code: Mapped[str] = mapped_column(Text, nullable=False)
    file_diff: Mapped[str] = mapped_column(Text, default="", nullable=False)
    change_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    changed_lines_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    patch_set: Mapped["PatchSet"] = relationship("PatchSet", back_populates="files")


class GitIngestion(Base):
    """Audit record for ingested public Git repositories pinned to a commit SHA."""

    __tablename__ = "git_ingestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    analysis_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True, index=True
    )
    repo_url: Mapped[str] = mapped_column(String(500), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), default="github", nullable=False)
    owner: Mapped[str] = mapped_column(String(120), nullable=False)
    repo_name: Mapped[str] = mapped_column(String(120), nullable=False)
    branch: Mapped[str] = mapped_column(String(120), default="main", nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    files_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False, index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    user: Mapped["User"] = relationship("User")
    analysis: Mapped[Optional["Analysis"]] = relationship("Analysis")
