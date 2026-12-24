from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from app.schemas.lifecycle import DocumentStatus


class DocumentMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    original_filename: str
    format: Literal["pdf", "jpeg", "png", "text"] | None
    size_bytes: int | None = Field(ge=0)
    received_at: datetime
    country: str = "EC"
    sha256: str | None = None
    origin_channel: str | None = None


class DocumentResponse(DocumentMetadata):
    status: DocumentStatus
    priority: Literal["ROUTINE", "URGENT", "CRITICAL", "UNASSESSED", "AMBIGUOUS"] = "UNASSESSED"
    processing_attempts: int = 0
    rejection_reason: str | None = None
    patient_id: int | None = None
    patient_match_status: str = "NOT_EVALUATED"
    patient_match_reason: str | None = None
    review_assignee: str | None = None


class DocumentList(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int
