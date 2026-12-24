from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Uuid, text, case, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_country_sha256", "country", "sha256"),
        Index("ix_documents_patient_id", "patient_id"),
        CheckConstraint("size_bytes >= 0", name="ck_documents_size_positive"),
        CheckConstraint("format IN ('pdf', 'jpeg', 'png', 'text')", name="ck_documents_format"),
        CheckConstraint("status IN ('RECIBIDO', 'VALIDADO', 'CLASIFICADO', 'EXTRAIDO', 'EVALUADO', 'ENRUTADO', 'ENTREGADO', 'RECHAZADO', 'FALLO_TECNICO', 'EN_REVISION_HUMANA', 'RESUELTO')", name="ck_documents_status"),
    )

    document_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    format: Mapped[str | None] = mapped_column(String(4))
    size_bytes: Mapped[int | None]
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str | None] = mapped_column(String(255), unique=True)
    processing_result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    processing_attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    rejection_reason: Mapped[str | None] = mapped_column(String(255))
    state_history: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    review_history: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    storage_backend: Mapped[str] = mapped_column(String(10), default="local", server_default="local")
    storage_bucket: Mapped[str | None] = mapped_column(String(63))
    country: Mapped[str] = mapped_column(String(2), default="EC", server_default="EC")
    sha256: Mapped[str | None] = mapped_column(String(64))
    origin_channel: Mapped[str | None] = mapped_column(String(100))
    patient_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("patients.id", ondelete="SET NULL"))
    patient_match_status: Mapped[str] = mapped_column(String(24), default="NOT_EVALUATED", server_default="NOT_EVALUATED")
    patient_match_reason: Mapped[str | None] = mapped_column(String(100))

    review_owner_id: Mapped[str | None] = mapped_column(String(100))
    review_owner_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def review_assignee(self) -> str | None:
        if self.status == "EN_REVISION_HUMANA" and self.review_owner_until and self.review_owner_until > datetime.now(UTC):
            return self.review_owner_id
        return None

    @property
    def priority(self):
        priority = (self.processing_result or {}).get("priority") or {}
        return 'AMBIGUOUS' if priority.get('ambiguous') else priority.get('level', 'UNASSESSED')

    @classmethod
    def priority_expression(cls):
        return case((cls.processing_result['priority']['ambiguous'].astext == 'true', 'AMBIGUOUS'),
                    else_=func.coalesce(cls.processing_result['priority']['level'].astext, 'UNASSESSED'))
