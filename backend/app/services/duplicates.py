"""Compare persisted documents without modifying any clinical result."""
from datetime import date

from sqlalchemy import select

from app.models.document import Document


def _clinical_key(document):
    result = document.processing_result or {}
    kind = (result.get("classification") or {}).get("document_type")
    if not kind or kind == "UNKNOWN":
        return None
    fields = (result.get("extraction") or {}).get("fields") or []
    values = {name: {" ".join(str(field.get("value") or "").split()).casefold()
                     for field in fields if field.get("name") == name}
              for name in ("document_date", "professional_license")}
    if any(len(options) != 1 or "" in options for options in values.values()):
        return None
    raw_date = next(iter(values["document_date"]))
    try:
        issued = date.fromisoformat(raw_date)
    except ValueError:
        return None
    return kind, issued, next(iter(values["professional_license"]))


def duplicate_candidates(session, document):
    eligible = select(Document).where(
        Document.document_id != document.document_id, Document.country == document.country,
        Document.storage_key.is_not(None), Document.status != "RECHAZADO",
    ).order_by(Document.received_at.desc(), Document.document_id)
    matches = []
    if document.sha256:
        matches.extend((row, "EXACT") for row in session.scalars(
            eligible.where(Document.sha256 == document.sha256).limit(10)))
    if len(matches) < 10 and document.patient_id and (signature := _clinical_key(document)):
        seen = {row.document_id for row, _ in matches}
        for row in session.scalars(eligible.where(
            Document.patient_id == document.patient_id,
            Document.processing_result["classification"]["document_type"].astext == signature[0],
        ).limit(100)):
            if row.document_id not in seen and _clinical_key(row) == signature:
                matches.append((row, "POSSIBLE"))
            if len(matches) >= 10:
                break
    return [{"document_id": row.document_id, "original_filename": row.original_filename,
             "kind": kind} for row, kind in matches]
