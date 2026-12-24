"""Isolated, read-only access to explicitly published synthetic documents."""
from datetime import UTC, datetime, timedelta
import base64
import hashlib
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import documents as staff, execution
from app.services.pdf_preview import render
from app.core.auth import same_origin, token_hash
from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.services.errors import DocumentError
from app.services.storage import get_storage

router = APIRouter(prefix="/guest", dependencies=[Depends(same_origin)])
Db = Annotated[Session, Depends(get_session)]
VISITOR = "mf_visitor"
SESSION = "mf_visit"
DURATION = timedelta(minutes=15)
COOLDOWN = timedelta(hours=48)


def current_visit(request: Request, session: Db, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    row = session.execute(text("""
        SELECT expires_at FROM guest_visits
        WHERE session_hash=:key AND visitor_hash=:visitor AND closed_at IS NULL AND expires_at > now()
    """), {"key": token_hash(request.cookies.get(SESSION, "")),
           "visitor": token_hash(request.cookies.get(VISITOR, ""))}).first()
    if not row:
        raise HTTPException(401, "GUEST_EXPIRED")
    return row.expires_at


def local_reentry(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> bool:
    return settings.local_guest_reentry and request.url.hostname in {"localhost", "127.0.0.1", "::1"}


@router.get("/policy")
def policy(response: Response, local: Annotated[bool, Depends(local_reentry)]):
    response.headers["Cache-Control"] = "no-store"
    return {"immediate_reentry": local}


@router.post("/start")
def start(request: Request, response: Response, session: Db, local: Annotated[bool, Depends(local_reentry)]):
    visitor = request.cookies.get(VISITOR) or secrets.token_urlsafe(32)
    identity = token_hash(visitor)
    session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": int(identity[:15], 16)})
    previous = session.execute(text("""
        SELECT * FROM guest_visits WHERE visitor_hash=:visitor ORDER BY started_at DESC LIMIT 1
    """), {"visitor": identity}).first()
    now = datetime.now(UTC)
    response.headers["Cache-Control"] = "no-store"
    if previous:
        if (not previous.closed_at and previous.expires_at > now
                and previous.session_hash == token_hash(request.cookies.get(SESSION, ""))):
            return {"expires_at": previous.expires_at}
        retry = previous.expires_at + COOLDOWN
        if retry > now and not local:
            raise HTTPException(429, {"retry_at": retry.isoformat()})
    if not session.scalar(text("SELECT EXISTS (SELECT 1 FROM guest_samples)")):
        raise HTTPException(503, "GUEST_UNAVAILABLE")
    key = secrets.token_urlsafe(32)
    session.execute(text("""
        INSERT INTO guest_visits (session_hash, visitor_hash, started_at, expires_at)
        VALUES (:key, :visitor, :start, :end)
    """), {"key": token_hash(key), "visitor": identity, "start": now, "end": now + DURATION})
    session.commit()
    for name, value, seconds in [(VISITOR, visitor, 2592000), (SESSION, key, 900)]:
        response.set_cookie(name, value, httponly=True, secure=request.url.scheme == "https",
                            samesite="strict", max_age=seconds)
    return {"expires_at": now + DURATION}


@router.post("/logout")
def logout(request: Request, response: Response, session: Db):
    session.execute(text("""
        UPDATE guest_visits SET closed_at=now() WHERE session_hash=:key AND closed_at IS NULL
    """), {"key": token_hash(request.cookies.get(SESSION, ""))})
    session.commit()
    response.delete_cookie(SESSION)
    return {"closed": True}


@router.get("/documents")
def documents(session: Db, expires: datetime = Depends(current_visit)):
    rows = session.execute(text("""
        SELECT d.document_id, d.original_filename, d.received_at, d.status, d.country, d.format, g.description
        FROM guest_samples g JOIN documents d USING (document_id)
        WHERE d.sha256=g.digest AND d.format IN ('pdf','png','jpeg') ORDER BY d.original_filename
    """)).mappings().all()
    return {"seconds": max(0, int((expires - datetime.now(UTC)).total_seconds())), "items": rows}


@router.get("/summary")
def summary(session: Db, settings: Annotated[Settings, Depends(get_settings)],
            expires: datetime = Depends(current_visit)):
    rows = session.execute(text("""
        SELECT d.document_id, d.country FROM documents d JOIN guest_samples g USING (document_id)
        WHERE d.sha256=g.digest AND d.format IN ('pdf','png','jpeg')
    """)).all()
    country = min((row.country for row in rows), default=settings.default_country)
    return staff.build_summary(session, settings, country, allowed_ids=[row.document_id for row in rows])


def published(document_id: UUID, session: Db, expires: datetime = Depends(current_visit)):
    row = session.execute(text("""
        SELECT d.storage_key, d.storage_backend, d.storage_bucket, g.digest
        FROM guest_samples g JOIN documents d USING (document_id)
        WHERE d.document_id=:id AND d.sha256=g.digest AND d.format IN ('pdf','png','jpeg')
    """), {"id": document_id}).first()
    if not row:
        raise HTTPException(404, "DOCUMENT_NOT_FOUND")
    return row, expires


def public_result(value):
    """Hide internal account and patient links, including previous review snapshots."""
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    if isinstance(value, list):
        return [public_result(item) for item in value]
    if isinstance(value, dict):
        return {key: public_result(item) for key, item in value.items()
                if key not in {"actor_id", "patient_id", "review_assignee"}}
    return value


@router.get("/documents/{document_id}/detail")
def detail(document_id: UUID, session: Db, access=Depends(published)):
    document = staff.get_document(document_id, session)
    document.review_assignee = None
    document.patient_id = None
    try:
        result = staff.get_processing_result(document_id, session)
    except HTTPException as error:
        if error.detail != "DOCUMENT_NOT_PROCESSED":
            raise
        result = None
    history = staff.get_document_history(document_id, session)
    for event in history:
        event.actor_id = None
    reviews = [{**entry, "actor_id": None, "reviewer": "Equipo de revisión"}
               for entry in staff.get_reviews(document_id, session)]
    try:
        job = execution.JobResponse.model_validate(execution.latest_job(document_id, session))
    except HTTPException as error:
        if error.status_code != 404:
            raise
        job = None
    return {"document": document, "result": public_result(result), "history": history, "reviews": public_result(reviews),
            "job": job, "backups": execution.backups(document_id, session)}


@router.get("/documents/{document_id}")
def original(settings: Annotated[Settings, Depends(get_settings)], access=Depends(published),
             page: Annotated[int, Query(ge=1)] = 1):
    row, expires = access
    try:
        storage = get_storage(settings, row.storage_backend, row.storage_bucket)
        with storage.materialize(row.storage_key, settings.max_upload_bytes) as path:
            if hashlib.sha256(path.read_bytes()).hexdigest() != row.digest:
                raise HTTPException(409, "GUEST_FILE_CHANGED")
            preview = render(path, page)
    except (OSError, DocumentError, ValueError):
        raise HTTPException(503, "GUEST_UNAVAILABLE") from None
    if expires <= datetime.now(UTC):
        raise HTTPException(401, "GUEST_EXPIRED")
    if preview.get("error"):
        raise HTTPException(404, preview["error"])
    return Response(base64.b64decode(preview["image"]), media_type="image/png",
                    headers={"Cache-Control": "private, no-store", "X-Page-Count": str(preview["pages"])})
