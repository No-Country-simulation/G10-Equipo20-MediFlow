"""Add expiring ownership for cases in the human review queue."""
from alembic import op
import sqlalchemy as sa

revision = "0018_review_assignment"
down_revision = "0017_document_duplicates"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("documents", sa.Column("review_owner_id", sa.String(100)))
    op.add_column("documents", sa.Column("review_owner_until", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("documents", "review_owner_until")
    op.drop_column("documents", "review_owner_id")
