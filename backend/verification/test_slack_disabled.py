from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.models.destination import Destination
from app.models.document import Document
from app.models.notification import SlackNotification
from app.schemas.processing import PriorityResult, RoutingResult
from app.services.notifications import SlackNotifier, process_notification, schedule_notification


def test_disabled_skips_transport_outbox_and_retry_but_keeps_other_channels(client, session):
    webhook = "https://hooks.slack.com/services/SYNTHETIC/TEST/ONLY"
    settings = get_settings().model_copy(update={
        "slack_delivery_since": None,
        "slack_webhook_url": SecretStr(webhook),
        "slack_webhook_url_urgente": SecretStr(webhook),
    })
    destination = session.get(Destination, "COLA_URGENCIAS_MEDICAS")
    destination.slack_webhook_url = webhook
    now = datetime.now(UTC)
    document = Document(document_id=uuid4(), original_filename="ficticio.pdf", received_at=now,
                        status="ENTREGADO", country="CO", format="pdf")
    session.add(document)
    session.flush()
    previous = SlackNotification(document_id=document.document_id, destination_code=destination.code,
                                 level="DELIVERED", status="FAILED", payload={"text": "Test"}, attempts=1,
                                 retryable=True, created_at=now - timedelta(days=1), retry_at=now)
    session.add(previous)
    session.flush()
    result = SimpleNamespace(priority=PriorityResult(level="URGENT", source="HUMAN_REVIEW",
        human_decision={"level": "URGENT", "justification": "Resultado ficticio de prueba",
                        "actor_id": "operator-test", "reviewed_at": now}),
        routing=RoutingResult(destination=destination.code, routed_at=now, delivery_status="DELIVERED_LOCAL"))

    with patch("app.services.notifications.httpx.Client") as http, patch(
        "app.services.email_notifications.schedule_email_notification"
    ) as email:
        schedule_notification(session, document, result, settings)
        email.assert_called_once_with(session, document, destination, "DELIVERED", settings)
        assert not process_notification(session, settings)
        SlackNotifier(settings).send("URGENT", {}, webhook=webhook)
        http.assert_not_called()
    assert session.scalars(select(SlackNotification)).all() == [previous]
    assert previous.attempts == 1

    key = f"/documents/{document.document_id}/notifications"
    assert client.get(f"{key}/status").json()["delivery_status"] == "DISABLED"
    assert client.get(key).json()[0]["will_retry"] is False
    assert client.post(f"{key}/{previous.id}/retry").json()["detail"] == "SLACK_DISABLED"

    # New activations cannot deliver a row that predates the cutoff.
    settings.slack_delivery_since = now
    with patch("app.services.notifications.httpx.Client") as http:
        assert not process_notification(session, settings)
        http.assert_not_called()
    assert previous.attempts == 1


def test_worker_job_delivers_clinical_result_locally_with_slack_off(session, tmp_path):
    from unittest.mock import Mock
    from app.core.config import Settings
    from app.models.execution import ProcessingJob
    from app.repositories.documents import DocumentRepository
    from app.services.documents import DocumentService
    from app.services.jobs import claim, enqueue
    from app.services.processing import process_document
    from app.services.storage import LocalDocumentStorage
    from test_observation_regressions import review_source

    settings = Settings(postgres_password="test", storage_backend="local", documents_dir=tmp_path,
                        slack_webhook_url_urgente=SecretStr("https://hooks.slack.com/services/SYNTHETIC/TEST/ONLY"))
    source = review_source(uuid4())
    document = DocumentService(DocumentRepository(session), LocalDocumentStorage(tmp_path),
                               settings.max_upload_bytes, "CO").ingest_text(
                                   source.content.pages[0].text + "\nPrioridad: urgente", "MANUAL")
    provider = Mock(name="provider")
    provider.name, provider.model = "local_test", "local_test"
    provider.classify.return_value = source.classification
    provider.extract.return_value = source.extraction
    enqueue(session, document.document_id)
    job = claim(session)

    with patch("app.services.notifications.httpx.Client") as http:
        result = process_document(document.document_id, session, settings, provider, job_id=job.id, token=job.token)
        assert not process_notification(session, settings)
        http.assert_not_called()

    assert result.status == "ENTREGADO"
    assert result.priority.level == "URGENT"
    assert result.routing.delivery_status == "DELIVERED_LOCAL"
    assert session.get(ProcessingJob, job.id).status == "SUCCEEDED"
    assert not session.scalars(select(SlackNotification)).all()
