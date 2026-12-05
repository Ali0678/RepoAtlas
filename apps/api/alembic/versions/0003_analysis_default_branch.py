"""Store the default branch used to resolve an analysis snapshot."""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("default_branch", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("analyses", "default_branch")
