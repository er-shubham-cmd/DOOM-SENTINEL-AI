"""Add patch_sets, patch_set_files, and git_ingestions tables

Revision ID: 0003_patch_sets_and_git_repos
Revises: 0002_patches_verifications_agents
Create Date: 2026-12-18 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_patch_sets_and_git_repos"
down_revision: Union[str, None] = "0002_patches_verifications_agents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "patch_sets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patch_set_uid", sa.String(length=64), nullable=False),
        sa.Column("analysis_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("related_issue_ids", sa.Text(), nullable=True),
        sa.Column("affected_files_json", sa.Text(), nullable=True),
        sa.Column("combined_diff", sa.Text(), nullable=False, server_default=""),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="NOT VERIFIED"),
        sa.Column("verification_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("regression_detected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("approval_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_applied", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("provider_used", sa.String(length=32), nullable=False, server_default="offline"),
        sa.Column("is_ai_generated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rolled_back_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("patch_set_uid"),
    )
    op.create_index("ix_patch_sets_id", "patch_sets", ["id"])
    op.create_index("ix_patch_sets_patch_set_uid", "patch_sets", ["patch_set_uid"])
    op.create_index("ix_patch_sets_analysis_id", "patch_sets", ["analysis_id"])
    op.create_index("ix_patch_sets_user_id", "patch_sets", ["user_id"])
    op.create_index("ix_patch_sets_verification_status", "patch_sets", ["verification_status"])
    op.create_index("ix_patch_sets_status", "patch_sets", ["status"])

    op.create_table(
        "patch_set_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patch_set_id", sa.Integer(), nullable=False),
        sa.Column("file_path", sa.String(length=255), nullable=False),
        sa.Column("original_hash", sa.String(length=80), nullable=False),
        sa.Column("original_code", sa.Text(), nullable=False),
        sa.Column("proposed_code", sa.Text(), nullable=False),
        sa.Column("file_diff", sa.Text(), nullable=False, server_default=""),
        sa.Column("change_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("changed_lines_json", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["patch_set_id"], ["patch_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_patch_set_files_id", "patch_set_files", ["id"])
    op.create_index("ix_patch_set_files_patch_set_id", "patch_set_files", ["patch_set_id"])

    op.create_table(
        "git_ingestions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("analysis_id", sa.Integer(), nullable=True),
        sa.Column("repo_url", sa.String(length=500), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False, server_default="github"),
        sa.Column("owner", sa.String(length=120), nullable=False),
        sa.Column("repo_name", sa.String(length=120), nullable=False),
        sa.Column("branch", sa.String(length=120), nullable=False, server_default="main"),
        sa.Column("commit_sha", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("files_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_git_ingestions_id", "git_ingestions", ["id"])
    op.create_index("ix_git_ingestions_user_id", "git_ingestions", ["user_id"])
    op.create_index("ix_git_ingestions_analysis_id", "git_ingestions", ["analysis_id"])
    op.create_index("ix_git_ingestions_status", "git_ingestions", ["status"])


def downgrade() -> None:
    op.drop_table("git_ingestions")
    op.drop_table("patch_set_files")
    op.drop_table("patch_sets")
