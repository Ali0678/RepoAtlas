"""Index the analyses counted against a user's active limit."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_analyses_created_by_status", "analyses", ["created_by", "status"])


def downgrade() -> None:
    op.drop_index("ix_analyses_created_by_status", table_name="analyses")
