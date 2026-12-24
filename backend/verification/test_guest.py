from sqlalchemy import text
from app.main import app
from app.core.auth import require_staff
from app.core.config import get_settings
from uuid import uuid4
from pathlib import Path


def test_guest_scope_expiry_and_cooldown(client, session, tmp_path):
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"storage_backend": "local", "documents_dir": tmp_path})
    pdf = Path(__file__).parent / "fixtures" / "01_imagenes_escaneado.pdf"
    doc = client.post("/documents", files={"file": ("sample.pdf", pdf.read_bytes())}).json()
    session.execute(text("INSERT INTO guest_samples VALUES (:id,:digest,'Example')"),
                    {"id": doc["document_id"], "digest": doc["sha256"]})
    session.commit()
    del app.dependency_overrides[require_staff]
    assert client.get("/guest/documents").status_code == 401
    assert client.get("/guest/summary").status_code == 401
    assert client.get("/guest/documents/" + doc["document_id"] + "/detail").status_code == 401
    start = client.post("/guest/start").json()
    assert client.post("/guest/start").json() == start
    assert 895 <= client.get("/guest/documents").json()["seconds"] <= 900
    assert client.get("/guest/documents/" + doc["document_id"]).headers["content-type"] == "image/png"
    assert client.get(f"/guest/documents/{uuid4()}").status_code == 404
    path = "/guest/documents/" + doc["document_id"]
    assert client.get(path + "/detail").json()["document"]["status"] == "VALIDADO"
    assert client.get(path + "?page=9999").status_code == 404
    assert client.get("/guest/summary").json()["by_format"] == {"pdf": 1}
    assert client.get(f"/guest/documents/{uuid4()}/detail").status_code == 404
    assert client.post("/documents/text", json={"text": "Test"}).status_code == 401
    assert client.get("/documents").status_code == 401
    session.execute(text("UPDATE guest_visits SET expires_at=now()-interval '1 second'"))
    assert client.get("/guest/documents").status_code == 401
    assert client.post("/guest/start").status_code == 429
    assert client.get(path + "/detail").status_code == 401
    session.execute(text("UPDATE guest_visits SET expires_at=now()-interval '49 hours'"))
    assert client.post("/guest/start").status_code == 200
    assert client.post("/guest/logout").status_code == 200
    assert client.post("/guest/start").status_code == 429
    assert session.scalar(text("SELECT count(*) FROM guest_visits")) == 2


def test_reentry_requires_local_flag_and_local_host(client, session, tmp_path):
    settings = get_settings().model_copy(update={"storage_backend": "local", "documents_dir": tmp_path})
    app.dependency_overrides[get_settings] = lambda: settings
    pdf = Path(__file__).parent / "fixtures" / "01_imagenes_escaneado.pdf"
    doc = client.post("/documents", files={"file": ("sample.pdf", pdf.read_bytes())}).json()
    session.execute(text("INSERT INTO guest_samples VALUES (:id,:digest,'Example')"),
                    {"id": doc["document_id"], "digest": doc["sha256"]})
    session.commit()
    headers = {"host": "localhost:4200"}
    assert not client.get("/guest/policy", headers=headers).json()["immediate_reentry"]
    settings.local_guest_reentry = True
    assert not client.get("/guest/policy").json()["immediate_reentry"]
    assert client.get("/guest/policy", headers=headers).json()["immediate_reentry"]
    for _ in range(2):
        assert client.post("/guest/start", headers=headers).status_code == 200
        assert client.post("/guest/logout", headers=headers).status_code == 200
    assert session.scalar(text("SELECT count(*) FROM guest_visits")) == 2
