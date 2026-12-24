"""Anonymous visits and explicit allowlist of synthetic originals."""
from alembic import op
import sqlalchemy as sa

revision = "0019_guest_access"
down_revision = "0018_review_assignment"
branch_labels = depends_on = None


def upgrade():
    op.create_table("guest_visits",
        sa.Column("session_hash", sa.String(64), primary_key=True),
        sa.Column("visitor_hash", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_guest_recent", "guest_visits", ["visitor_hash", "started_at"])
    op.create_table("guest_samples",
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.document_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("description", sa.String(200), nullable=False))


def downgrade():
    op.drop_table("guest_samples")
    op.drop_table("guest_visits")
