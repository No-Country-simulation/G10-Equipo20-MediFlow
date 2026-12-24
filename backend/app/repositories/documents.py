from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.document import Document


class DocumentRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, document_id: UUID) -> Document | None:
        return self.session.get(Document, document_id)

    def exact_duplicate(self, country: str, digest: str) -> Document | None:
        # Serialize concurrent uploads with the same digest until the original is saved.
        self.session.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                             {"key": int.from_bytes(bytes.fromhex(digest[:16]), "big", signed=True)})
        return self.session.scalar(select(Document).where(
            Document.country == country, Document.sha256 == digest,
            Document.storage_key.is_not(None), Document.status != "RECHAZADO",
        ).order_by(Document.received_at.desc(), Document.document_id).limit(1))

    def add(self, document: Document) -> None:
        self.session.add(document)
        self.session.flush()

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()
