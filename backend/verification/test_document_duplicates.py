from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select

from app.core.config import get_settings
from app.main import app
from app.models.document import Document
from app.models.patient import Patient


def test_exact_upload_warns_before_second_storage_and_allows_explicit_copy(client, session, tmp_path):
    settings = get_settings().model_copy(update={"storage_backend": "local", "documents_dir": tmp_path})
    app.dependency_overrides[get_settings] = lambda: settings
    payload = {"text": "Texto sintético para comprobar copias.", "country": "CO", "allow_duplicate": False}
    first = client.post("/documents/text", json=payload)
    assert first.status_code == 201, first.text
    repeated = client.post("/documents/text", json=payload)
    assert repeated.status_code == 409 and repeated.json()["detail"] == "DOCUMENT_EXACT_DUPLICATE"
    assert session.scalar(select(func.count()).select_from(Document)) == 1
    assert len(list(tmp_path.iterdir())) == 1
    independent = client.post("/documents/text", json={**payload, "country": "EC"})
    assert independent.status_code == 201, independent.text
    forced = client.post("/documents/text", json={**payload, "allow_duplicate": True})
    assert forced.status_code == 201, forced.text
    candidates = client.get(f'/documents/{forced.json()["document_id"]}/duplicates')
    assert [row["kind"] for row in candidates.json()] == ["EXACT"]
    assert candidates.json()[0]["document_id"] == first.json()["document_id"]


def test_similar_matches_require_patient_type_date_and_license(client, session):
    now = datetime.now(UTC)
    patient = Patient(country="CO", identity_type="ID", identity_number="DUP_TEST",
                      name="Paciente ficticio", created_at=now, updated_at=now)
    session.add(patient)
    session.flush()

    def add(filename, issued, license, country="CO", kind="PRESCRIPTION"):
        document = Document(document_id=uuid4(), original_filename=filename, received_at=now,
                            status="ENTREGADO", country=country, format="pdf", storage_key=filename,
                            patient_id=patient.id, processing_result={
                                "classification": {"document_type": kind},
                                "extraction": {"fields": [{"name": "document_date", "value": issued},
                                                          {"name": "professional_license", "value": license}]},
                            })
        session.add(document)
        return document

    source = add("source.pdf", "2026-04-02", "SYN-22")
    possible = add("possible.pdf", "2026-04-02", "syn-22")
    add("other_date.pdf", "2026-04-03", "SYN-22")
    add("other_license.pdf", "2026-04-02", "SYN-99")
    add("other_country.pdf", "2026-04-02", "SYN-22", country="EC")
    add("other_type.pdf", "2026-04-02", "SYN-22", kind="LAB_RESULT")
    session.flush()

    assert client.get(f"/documents/{source.document_id}/duplicates").json() == [{
        "document_id": str(possible.document_id), "original_filename": "possible.pdf", "kind": "POSSIBLE",
    }]
    assert source.status == "ENTREGADO"


def test_pdf_duplicate_matches_identical_bytes_under_different_names(client, session, tmp_path):
    from pathlib import Path

    settings = get_settings().model_copy(update={"storage_backend": "local", "documents_dir": tmp_path})
    app.dependency_overrides[get_settings] = lambda: settings
    pdf = (Path(__file__).parent / "fixtures" / "01_imagenes_escaneado.pdf").read_bytes()
    form = {"country": "CO", "allow_duplicate": "false"}
    first = client.post("/documents", data=form, files={"file": ("original.pdf", pdf, "application/pdf")})
    second = client.post("/documents", data=form, files={"file": ("renamed.pdf", pdf, "application/pdf")})
    assert first.status_code == 201, first.text
    assert second.status_code == 409 and second.json()["detail"] == "DOCUMENT_EXACT_DUPLICATE"
    assert session.scalar(select(func.count()).select_from(Document)) == 1
    assert len(list(tmp_path.iterdir())) == 1
