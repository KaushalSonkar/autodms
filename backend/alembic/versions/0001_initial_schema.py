"""Initial schema for ReplyFlow Instagram Comment-to-DM SaaS.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=128), nullable=False),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_sessions_expires_at"), "user_sessions", ["expires_at"], unique=False)
    op.create_index(op.f("ix_user_sessions_token_hash"), "user_sessions", ["token_hash"], unique=True)
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_password_reset_tokens_token_hash"), "password_reset_tokens", ["token_hash"], unique=True)
    op.create_index(op.f("ix_password_reset_tokens_user_id"), "password_reset_tokens", ["user_id"], unique=False)

    op.create_table(
        "oauth_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("state_hash", sa.String(length=64), nullable=False),
        sa.Column("redirect_after", sa.String(length=256), nullable=False, server_default="/dashboard/accounts"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_oauth_states_state_hash"), "oauth_states", ["state_hash"], unique=True)
    op.create_index(op.f("ix_oauth_states_user_id"), "oauth_states", ["user_id"], unique=False)

    op.create_table(
        "instagram_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("instagram_user_id", sa.String(length=64), nullable=False),
        sa.Column("app_scoped_id", sa.String(length=64), nullable=True),
        sa.Column("username", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=True),
        sa.Column("account_type", sa.String(length=64), nullable=True),
        sa.Column("profile_picture_url", sa.Text(), nullable=True),
        sa.Column("encrypted_access_token", sa.Text(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("token_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_scopes", sa.Text(), nullable=True),
        sa.Column("webhook_subscribed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("webhook_subscribed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("webhook_last_error", sa.Text(), nullable=True),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("instagram_user_id", name="uq_instagram_accounts_ig_user_id"),
    )
    op.create_index(op.f("ix_instagram_accounts_app_scoped_id"), "instagram_accounts", ["app_scoped_id"], unique=False)
    op.create_index(op.f("ix_instagram_accounts_instagram_user_id"), "instagram_accounts", ["instagram_user_id"], unique=False)
    op.create_index(op.f("ix_instagram_accounts_user_id"), "instagram_accounts", ["user_id"], unique=False)

    op.create_table(
        "automations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("instagram_account_id", sa.String(length=36), nullable=False),
        sa.Column("reel_id", sa.String(length=128), nullable=False),
        sa.Column("reel_caption", sa.Text(), nullable=True),
        sa.Column("reel_thumbnail_url", sa.Text(), nullable=True),
        sa.Column("reel_permalink", sa.Text(), nullable=True),
        sa.Column("reel_media_type", sa.String(length=64), nullable=True),
        sa.Column("reel_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("automation_name", sa.String(length=160), nullable=False),
        sa.Column("keywords", sa.JSON(), nullable=False),
        sa.Column("match_mode", sa.String(length=24), nullable=False, server_default="contains"),
        sa.Column("case_sensitive", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dm_message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_poll_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["instagram_account_id"], ["instagram_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_automations_instagram_account_id"), "automations", ["instagram_account_id"], unique=False)
    op.create_index(op.f("ix_automations_reel_id"), "automations", ["reel_id"], unique=False)
    op.create_index("ix_automations_reel_status", "automations", ["reel_id", "status"], unique=False)
    op.create_index(op.f("ix_automations_user_id"), "automations", ["user_id"], unique=False)
    op.create_index("ix_automations_user_status", "automations", ["user_id", "status"], unique=False)

    op.create_table(
        "processed_comments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("automation_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("instagram_account_id", sa.String(length=36), nullable=False),
        sa.Column("reel_id", sa.String(length=128), nullable=False),
        sa.Column("comment_id", sa.String(length=128), nullable=False),
        sa.Column("commenter_ig_id", sa.String(length=128), nullable=True),
        sa.Column("commenter_username", sa.String(length=128), nullable=True),
        sa.Column("comment_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("comment_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("matched_keyword", sa.String(length=128), nullable=True),
        sa.Column("detection_source", sa.String(length=24), nullable=False, server_default="webhook"),
        sa.Column("reply_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("meta_message_id", sa.String(length=256), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["automation_id"], ["automations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["instagram_account_id"], ["instagram_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("automation_id", "comment_id", name="uq_processed_comments_auto_comment"),
    )
    op.create_index(op.f("ix_processed_comments_automation_id"), "processed_comments", ["automation_id"], unique=False)
    op.create_index(op.f("ix_processed_comments_comment_id"), "processed_comments", ["comment_id"], unique=False)
    op.create_index(op.f("ix_processed_comments_instagram_account_id"), "processed_comments", ["instagram_account_id"], unique=False)
    op.create_index("ix_processed_comments_processed_at", "processed_comments", ["processed_at"], unique=False)
    op.create_index(op.f("ix_processed_comments_reel_id"), "processed_comments", ["reel_id"], unique=False)
    op.create_index(op.f("ix_processed_comments_user_id"), "processed_comments", ["user_id"], unique=False)
    op.create_index("ix_processed_comments_user_status", "processed_comments", ["user_id", "reply_status"], unique=False)


def downgrade() -> None:
    op.drop_table("processed_comments")
    op.drop_table("automations")
    op.drop_table("instagram_accounts")
    op.drop_table("oauth_states")
    op.drop_table("password_reset_tokens")
    op.drop_table("user_sessions")
    op.drop_table("users")
