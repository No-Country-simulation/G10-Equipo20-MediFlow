"""Index exact document matches within the selected country."""
from alembic import op

revision = "0017_document_duplicates"
down_revision = "0016_login_attempts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_documents_country_sha256", "documents", ["country", "sha256"])


def downgrade():
    op.drop_index("ix_documents_country_sha256", table_name="documents")
