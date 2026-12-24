import base64
import json
import subprocess
import sys
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Query, Response
from sqlalchemy import select, func, or_, cast, String, Float, case
from datetime import datetime
from app.models.patient import Patient
from app.models.execution import ProcessingJob, ResultBackup
from app.models.document import Document
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.repositories.documents import DocumentRepository
from app.schemas.document import DocumentResponse, DocumentList
from app.services.documents import DocumentService
from app.services.errors import DocumentError, DuplicateDocument
from app.services.storage import get_storage
from app.providers.base import DocumentProvider, ProviderError
from app.providers.gemini import GeminiProvider
from app.schemas.processing import ProcessingResult
from app.services.processing import process_document
from app.services.processing import locked_document
from app.core.auth import require_staff, require_permission, same_origin
from app.core.countries import COUNTRY_CODES
from app.schemas.lifecycle import DocumentStatus, StateEvent
from app.schemas.processing import ReviewRequest, ReviewAudit
from app.services.review import review_document
from pydantic import BaseModel

router = APIRouter(prefix="/documents", tags=["documents"],
                   dependencies=[Depends(require_staff), Depends(same_origin)])


def selected_country(country: str | None, settings: Settings) -> str:
    code = country or settings.default_country
    if code not in COUNTRY_CODES:
        raise HTTPException(422, "UNSUPPORTED_COUNTRY")
    return code


@router.post("/{document_id}/review", response_model=ProcessingResult)
def submit_review(document_id: UUID, request: ReviewRequest,
                  session: Annotated[Session, Depends(get_session)],
                  settings: Annotated[Settings, Depends(get_settings)],
                  staff: Annotated[dict, Depends(require_permission("DOCUMENTS_REVIEW"))]):
    try:
        return review_document(document_id, request, session, settings, actor_id=staff["id"])
    except DocumentError as exc:
        if exc.validation is not None:
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail,
                'message': 'Todavía hay datos que corregir. Revisa las incidencias indicadas.', 'validation': exc.validation})
        raise HTTPException(exc.status_code, exc.detail) from None
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(503, "REVIEW_STORAGE_UNAVAILABLE") from None


@router.put("/{document_id}/review-assignment", response_model=DocumentResponse)
def review_assignment(document_id: UUID, action: Literal["CLAIM", "RELEASE"],
                      session: Annotated[Session, Depends(get_session)],
                      staff: Annotated[dict, Depends(require_permission("DOCUMENTS_REVIEW"))]):
    from app.services.review import change_assignment
    try:
        return change_assignment(document_id, action, session, staff["id"])
    except DocumentError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(503, "REVIEW_STORAGE_UNAVAILABLE") from None


@router.get("/{document_id}/reviews", response_model=list[ReviewAudit], dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def get_reviews(document_id: UUID, session: Annotated[Session, Depends(get_session)]):
    try:
        document = DocumentRepository(session).get(document_id)
    except SQLAlchemyError:
        raise HTTPException(503, "REVIEW_STORAGE_UNAVAILABLE") from None
    if document is None:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    return document.review_history


def get_document_provider(settings: Annotated[Settings, Depends(get_settings)],
                          session: Annotated[Session, Depends(get_session)]) -> DocumentProvider:
    from app.services.runtime_configuration import provider_settings
    from app.providers.openai import OpenAIProvider
    configured, use_gemini = provider_settings(session, settings)
    return GeminiProvider(configured) if use_gemini else OpenAIProvider(configured)


@router.post("", response_model=DocumentResponse, status_code=201, dependencies=[Depends(require_permission("DOCUMENTS_UPLOAD"))])
def upload_document(
    file: Annotated[UploadFile, File(description="Documento PDF, JPG o PNG")],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    country: Annotated[str | None, Form()] = None,
    allow_duplicate: Annotated[bool, Form()] = True,
) -> DocumentResponse:
    try:
        service = DocumentService(DocumentRepository(session), get_storage(settings),
                                  settings.max_upload_bytes, selected_country(country, settings))
        return service.ingest(file.filename, file.file, allow_duplicate=allow_duplicate)
    except DuplicateDocument:
        raise HTTPException(409, "DOCUMENT_EXACT_DUPLICATE") from None
    except DocumentError as exc:
        detail = {"message": exc.detail, "status": DocumentStatus.RECHAZADO,
                  "document_id": str(exc.document_id)} if exc.document_id else exc.detail
        raise HTTPException(exc.status_code, detail) from None
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "No fue posible guardar el documento. Intenta nuevamente.") from exc


@router.post("/triage", response_model=ProcessingResult, status_code=201, dependencies=[Depends(require_permission("DOCUMENTS_PROCESS")), Depends(require_permission("DOCUMENTS_UPLOAD"))])
def upload_and_triage(
    file: Annotated[UploadFile, File(description="Documento PDF, JPG o PNG")],
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[DocumentProvider, Depends(get_document_provider)],
    country: Annotated[str | None, Form()] = None,
) -> ProcessingResult:
    try:
        document = DocumentService(DocumentRepository(session), get_storage(settings),
                                   settings.max_upload_bytes, selected_country(country, settings)).ingest(file.filename, file.file)
    except DocumentError as exc:
        raise HTTPException(exc.status_code, {"message": exc.detail, "document_id": str(exc.document_id)}) from None
    except (SQLAlchemyError, OSError):
        session.rollback()
        raise HTTPException(503, "UPLOAD_STORAGE_UNAVAILABLE") from None
    response.headers["Location"] = f"/documents/{document.document_id}"
    try:
        return process_document(document.document_id, session, settings, provider)
    except (ProviderError, DocumentError) as exc:
        code = exc.code if isinstance(exc, ProviderError) else exc.detail
        raise HTTPException(exc.http_status if isinstance(exc, ProviderError) else exc.status_code,
                            {"document_id": str(document.document_id), "code": code,
                             "message": "El original se guardó. Puedes consultar el documento y reintentar el análisis."},
                            headers={"Location": f"/documents/{document.document_id}"}) from None
    except (SQLAlchemyError, OSError):
        session.rollback()
        raise HTTPException(503, {"document_id": str(document.document_id),
                                  "code": "PROCESSING_STORAGE_UNAVAILABLE",
                                  "message": "El original se guardó. Consulta el documento antes de reintentar."},
                            headers={"Location": f"/documents/{document.document_id}"}) from None


@router.get("", response_model=DocumentList, dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def list_documents(
    session: Annotated[Session, Depends(get_session)],
    status: DocumentStatus | None = None,
    priority: Literal["ROUTINE", "URGENT", "CRITICAL", "UNASSESSED", "AMBIGUOUS"] | None = None,
    country: Annotated[str | None, Query()] = None,
    destination: Annotated[str | None, Query(max_length=60)] = None,
    q: Annotated[str, Query(max_length=255)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    document_type: Annotated[str | None, Query(max_length=50)] = None,
    specialty: Annotated[str | None, Query(max_length=50)] = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    min_quality: Annotated[float | None, Query(ge=0, le=1)] = None,
    max_quality: Annotated[float | None, Query(ge=0, le=1)] = None,
    sort: Literal["recent", "review"] = "recent",
) -> DocumentList:
    query = select(Document)
    if date_from and date_to and date_from > date_to or min_quality is not None and max_quality is not None and min_quality > max_quality:
        raise HTTPException(422, "INVALID_FILTER_RANGE")
    if document_type:
        query = query.where(Document.processing_result["classification"]["document_type"].astext == document_type)
    if specialty:
        query = query.where(Document.processing_result["classification"]["specialty"].astext == specialty)
    if date_from:
        query = query.where(Document.received_at >= date_from)
    if date_to:
        query = query.where(Document.received_at <= date_to)
    quality_value = cast(Document.processing_result["quality"]["score"].astext, Float)
    if min_quality is not None:
        query = query.where(quality_value >= min_quality)
    if max_quality is not None:
        query = query.where(quality_value <= max_quality)
    if country is not None:
        if country not in COUNTRY_CODES:
            raise HTTPException(422, "UNSUPPORTED_COUNTRY")
        query = query.where(Document.country == country)
    if status is not None:
        query = query.where(Document.status == status.value)
    if priority is not None:
        query = query.where(Document.priority_expression() == priority)
    if destination is not None:
        if destination == "REVISION_HUMANA":
            query = query.where(Document.status == DocumentStatus.EN_REVISION_HUMANA.value)
        else:
            query = query.where(Document.processing_result["routing"]["destination"].astext == destination)
    if q.strip():
        query = query.outerjoin(Patient, Document.patient_id == Patient.id).where(or_(
            Document.original_filename.icontains(q.strip(), autoescape=True),
            cast(Document.document_id, String).icontains(q.strip(), autoescape=True),
            Patient.name.icontains(q.strip(), autoescape=True), Patient.identity_number.icontains(q.strip(), autoescape=True)))
    try:
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        if sort == "review" or status == DocumentStatus.EN_REVISION_HUMANA:
            rank = case((Document.processing_result["priority"]["level"].astext == "CRITICAL", 0),
                        (Document.processing_result["priority"]["level"].astext == "URGENT", 1), else_=2)
            order = (rank, quality_value.asc().nullsfirst(), Document.received_at.asc(), Document.document_id)
        else:
            order = (Document.received_at.desc(), Document.document_id.desc())
        rows = session.scalars(query.order_by(*order).limit(limit).offset(offset))
        return DocumentList(items=[DocumentResponse.model_validate(row) for row in rows], total=total, limit=limit, offset=offset)
    except SQLAlchemyError:
        raise HTTPException(503, "DOCUMENT_LIST_UNAVAILABLE") from None


class DocumentSummary(BaseModel):
    country: str
    total: int
    by_status: dict[str, int]
    by_priority: dict[str, int]
    pending_review: int
    delivered_local: int
    oldest_review_minutes: int | None
    received_today: int
    active_jobs: int
    by_format: dict[str, int]


@router.get("/areas", dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def document_areas(session: Annotated[Session, Depends(get_session)]):
    from app.models.destination import Destination
    return [{"code": code, "name": name}
            for code, name in session.execute(select(Destination.code, Destination.name).order_by(Destination.name))]


@router.get("/summary", response_model=DocumentSummary, dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def document_summary(session: Annotated[Session, Depends(get_session)],
                     settings: Annotated[Settings, Depends(get_settings)],
                     country: str | None = None):
    return build_summary(session, settings, selected_country(country, settings))


def build_summary(session: Session, settings: Settings, code: str, *, allowed_ids=None):
    scope = Document.country == code
    if allowed_ids is not None:
        scope = scope & Document.document_id.in_(allowed_ids)
    priority = Document.priority_expression()
    try:
        rows = session.execute(select(Document.status, priority, Document.format, func.count())
                               .where(scope).group_by(Document.status, priority, Document.format)).all()
        by_status, by_priority, by_format = {}, {}, {}
        for status, level, kind, count in rows:
            kind = kind or "unknown"
            by_format[kind] = by_format.get(kind, 0) + count
            by_status[status] = by_status.get(status, 0) + count
            by_priority[level] = by_priority.get(level, 0) + count
        delivered = session.scalar(select(func.count()).select_from(Document).where(
            scope,
            Document.processing_result["routing"]["delivery_status"].astext == "DELIVERED_LOCAL"))
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo(settings.app_timezone))
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        oldest, today = session.execute(select(
            func.min(Document.received_at).filter(Document.status == "EN_REVISION_HUMANA"),
            func.count().filter(Document.received_at >= start),
        ).where(scope)).one()
        jobs = session.scalar(select(func.count()).select_from(ProcessingJob).join(
            Document, Document.document_id == ProcessingJob.document_id
        ).where(scope, ProcessingJob.status.in_(("RUNNING", "QUEUED"))))
        return DocumentSummary(country=code, by_format=by_format, received_today=today, active_jobs=jobs,
                               oldest_review_minutes=max(0, int((now - oldest).total_seconds() // 60)) if oldest else None, total=sum(by_status.values()), by_status=by_status,
                               by_priority=by_priority, pending_review=by_status.get("EN_REVISION_HUMANA", 0),
                               delivered_local=delivered or 0)
    except SQLAlchemyError:
        raise HTTPException(503, "DOCUMENT_SUMMARY_UNAVAILABLE") from None


@router.get("/{document_id}/duplicates", dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def document_duplicates(document_id: UUID, session: Annotated[Session, Depends(get_session)]):
    from app.services.duplicates import duplicate_candidates
    document = DocumentRepository(session).get(document_id)
    if document is None:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    return duplicate_candidates(session, document)


@router.get("/{document_id}/preview", dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def preview_pdf(document_id: UUID, session: Annotated[Session, Depends(get_session)],
                settings: Annotated[Settings, Depends(get_settings)],
                page: Annotated[int, Query(ge=1)] = 1) -> Response:
    try:
        document = DocumentRepository(session).get(document_id)
        if document is None or not document.storage_key:
            raise HTTPException(404, "DOCUMENT_FILE_NOT_FOUND")
        if document.format != "pdf":
            raise HTTPException(415, "PREVIEW_REQUIRES_PDF")
        with get_storage(settings, document.storage_backend, document.storage_bucket).materialize(document.storage_key, settings.max_upload_bytes) as path:
            process = subprocess.run([sys.executable, "-m", "app.services.pdf_preview", str(path), str(page)],
                                     capture_output=True, check=True, timeout=settings.pdf_timeout_seconds)
            result = json.loads(process.stdout)
        if result.get("error"):
            raise HTTPException(404 if result["error"] == "PAGE_NOT_FOUND" else 422, result["error"])
        return Response(base64.b64decode(result["image"]), media_type="image/png",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "X-Page-Count": str(result["pages"])})
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "PDF_PREVIEW_TIMEOUT") from None
    except (subprocess.CalledProcessError, ValueError):
        raise HTTPException(422, "PDF_CONTENT_UNREADABLE") from None
    except DocumentError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    except (SQLAlchemyError, OSError):
        raise HTTPException(503, "DOCUMENT_STORAGE_UNAVAILABLE") from None


@router.get("/{document_id}/file", dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def get_original(document_id: UUID, session: Annotated[Session, Depends(get_session)],
                 settings: Annotated[Settings, Depends(get_settings)]) -> Response:
    try:
        document = DocumentRepository(session).get(document_id)
        if document is None or document.storage_key is None:
            raise HTTPException(404, "DOCUMENT_FILE_NOT_FOUND")
        with get_storage(settings, document.storage_backend, document.storage_bucket).materialize(document.storage_key, settings.max_upload_bytes) as path:
            data = path.read_bytes()
        return Response(data, media_type={"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg", "text": "application/json"}[document.format],
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Content-Disposition": f'inline; filename="{document_id}.{document.format}"'})
    except DocumentError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    except (SQLAlchemyError, OSError):
        raise HTTPException(503, "DOCUMENT_STORAGE_UNAVAILABLE") from None


@router.get("/{document_id}", response_model=DocumentResponse, dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def get_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
) -> DocumentResponse:
    try:
        document = DocumentRepository(session).get(document_id)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "No fue posible consultar el documento.") from exc
    if document is None:
        raise HTTPException(404, "Documento no encontrado.")
    return DocumentResponse.model_validate(document)


@router.delete("/{document_id}", status_code=204, dependencies=[Depends(require_permission("DOCUMENTS_DELETE"))])
def delete_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    admin: Annotated[dict[str, str], Depends(require_staff)],
):
    try:
        document = locked_document(document_id, session)
        from app.services.jobs import active_job
        if active_job(session, document_id):
            raise DocumentError(409, "DOCUMENT_ALREADY_PROCESSING")
        from app.models.notification import SlackNotification, EmailNotification
        # Wait for a concurrent sender before removing its pending rows.
        session.scalars(select(SlackNotification).where(SlackNotification.document_id == document_id).with_for_update()).all()
        session.scalars(select(EmailNotification).where(EmailNotification.document_id == document_id).with_for_update()).all()
        backups = session.scalars(select(ResultBackup).where(ResultBackup.document_id == document_id).with_for_update()).all()
        storage = get_storage(settings, document.storage_backend, document.storage_bucket)
        for backup in backups:
            storage.delete(backup.storage_key)
        if document.storage_key:
            storage.delete(document.storage_key)
        session.delete(document)
        session.commit()
        return Response(status_code=204)
    except DocumentError as exc:
        session.rollback()
        raise HTTPException(exc.status_code, exc.detail) from None
    except (SQLAlchemyError, OSError):
        session.rollback()
        raise HTTPException(503, "DOCUMENT_DELETE_INCOMPLETE_RETRY") from None


@router.post("/{document_id}/process", response_model=ProcessingResult, dependencies=[Depends(require_permission("DOCUMENTS_PROCESS"))])
def process_uploaded_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[DocumentProvider, Depends(get_document_provider)],
) -> ProcessingResult:
    try:
        return process_document(document_id, session, settings, provider)
    except DocumentError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None
    except ProviderError as exc:
        raise HTTPException(exc.http_status, exc.code) from None
    except (SQLAlchemyError, OSError):
        session.rollback()
        raise HTTPException(503, "PROCESSING_STORAGE_UNAVAILABLE") from None


@router.get("/{document_id}/result", response_model=ProcessingResult, dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def get_processing_result(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
) -> ProcessingResult:
    try:
        document = DocumentRepository(session).get(document_id)
    except SQLAlchemyError:
        raise HTTPException(503, "RESULT_STORAGE_UNAVAILABLE") from None
    if document is None:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    if document.processing_result is None:
        raise HTTPException(409, "DOCUMENT_NOT_PROCESSED")
    result = ProcessingResult.model_validate(document.processing_result)
    if result.validation:
        from app.services.processing_validation import describe_validation
        result.validation = describe_validation(result.validation, result.extraction, result.content)
    return result


@router.get("/{document_id}/history", response_model=list[StateEvent], dependencies=[Depends(require_permission("DOCUMENTS_READ"))])
def get_document_history(
    document_id: UUID,
    session: Annotated[Session, Depends(get_session)],
) -> list[StateEvent]:
    try:
        document = DocumentRepository(session).get(document_id)
    except SQLAlchemyError:
        raise HTTPException(503, "HISTORY_STORAGE_UNAVAILABLE") from None
    if document is None:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    return [StateEvent.model_validate(event) for event in document.state_history]
