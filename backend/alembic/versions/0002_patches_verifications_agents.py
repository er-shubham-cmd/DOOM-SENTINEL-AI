"""Add patches, patch_verifications, and agent_executions tables

Revision ID: 0002_patches_verifications_agents
Revises: 0001_initial_schema
Create Date: 2026-12-16 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_patches_verifications_agents"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "patches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("analysis_id", sa.Integer(), nullable=False),
        sa.Column("code_version_id", sa.Integer(), nullable=True),
        sa.Column("file_path", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("original_code", sa.Text(), nullable=False),
        sa.Column("suggested_code", sa.Text(), nullable=False),
        sa.Column("diff_patch", sa.Text(), nullable=True),
        sa.Column("changed_lines", sa.Text(), nullable=True),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("expected_improvement", sa.Text(), nullable=True),
        sa.Column("provider_used", sa.String(length=32), nullable=False, server_default="offline"),
        sa.Column("is_ai_generated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_applied", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_id"], ["analyses.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["code_version_id"], ["code_versions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patches_id", "patches", ["id"])
    op.create_index("ix_patches_analysis_id", "patches", ["analysis_id"])
    op.create_index("ix_patches_file_path", "patches", ["file_path"])
    op.create_index("ix_patches_status", "patches", ["status"])

    op.create_table(
        "patch_verifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patch_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="NOT VERIFIED"),
        sa.Column("previous_issue_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_issue_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("resolved_issues", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remaining_issues", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("syntax_valid", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("checks_run", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("regression_detected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["patch_id"], ["patches.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patch_verifications_id", "patch_verifications", ["id"])
    op.create_index("ix_patch_verifications_patch_id", "patch_verifications", ["patch_id"])
    op.create_index("ix_patch_verifications_status", "patch_verifications", ["status"])

    op.create_table(
        "agent_executions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("analysis_id", sa.Integer(), nullable=True),
        sa.Column("project_name", sa.String(length=200), nullable=False, server_default="Agent Run"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("current_step", sa.String(length=64), nullable=False, server_default="Repository Understanding"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("step_details", sa.Text(), nullable=True),
        sa.Column("total_issues_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("patches_generated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("patches_verified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agent_executions_id", "agent_executions", ["id"])
    op.create_index("ix_agent_executions_user_id", "agent_executions", ["user_id"])
    op.create_index("ix_agent_executions_analysis_id", "agent_executions", ["analysis_id"])
    op.create_index("ix_agent_executions_status", "agent_executions", ["status"])


def downgrade() -> None:
    op.drop_table("agent_executions")
    op.drop_table("patch_verifications")
    op.drop_table("patches")
