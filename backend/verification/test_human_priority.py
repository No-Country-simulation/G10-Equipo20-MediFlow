from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.auth import require_staff
from app.main import app
from app.models.document import Document
from app.models.destination import Destination
from app.models.notification import SlackNotification
from app.schemas.processing import (ContentPage, ContentResult, Evidence, ClassificationResult,
    ExtractionResult, ExtractedField, ProcessingResult)
from app.services.triage import detect_priority


def ambiguous_document(session, missing_test=False):
    text = ('ORDEN DE LABORATORIO\nPaciente: Persona de Prueba\nCC 1099900301\n'
            'Prioridad: Pendiente de confirmación\nPrueba: Hemograma completo')
    content = ContentResult(pages=[ContentPage(text=text, method='submitted_text')])
    fields = [('patient_name', 'Persona de Prueba'), ('patient_identity', '1099900301')]
    if not missing_test:
        fields.append(('ordered_test', 'Hemograma completo'))
    result = ProcessingResult(document_id=uuid4(), status='EN_REVISION_HUMANA', processed_at=datetime.now(UTC),
        model='test', content=content, priority=detect_priority(content),
        classification=ClassificationResult(document_type='LABORATORY_ORDER', specialty='LABORATORY',
            evidence=Evidence(quote='ORDEN DE LABORATORIO'), reason='Literal'),
        extraction=ExtractionResult(fields=[ExtractedField(name=name, value=value, unit=None,
            evidence=Evidence(quote=value)) for name, value in fields]))
    document = Document(document_id=result.document_id, original_filename='ambiguo.json', format='text',
        size_bytes=100, country='CO', status='EN_REVISION_HUMANA', received_at=datetime.now(UTC),
        processing_result=result.model_dump(mode='json'), storage_backend='local', processing_attempts=1)
    session.add(document); session.flush()
    return document, result


def payload(level=None, action='APPROVE'):
    data = {'action': action, 'notes': 'Prioridad aclarada y confirmada por el responsable.',
            'confirmed_source_review': True, 'reviewer': 'forged-reviewer'}
    if level:
        data['priority_resolution'] = {'level': level, 'justification': data['notes']}
    return data


def test_ambiguity_is_not_presented_filtered_or_counted_as_routine(client, session):
    document, _ = ambiguous_document(session)
    assert client.get(f'/documents/{document.document_id}').json()['priority'] == 'AMBIGUOUS'
    assert client.get('/documents', params={'priority': 'ROUTINE'}).json()['total'] == 0
    assert client.get('/documents', params={'priority': 'AMBIGUOUS'}).json()['total'] == 1
    assert client.get('/documents/summary', params={'country': 'CO'}).json()['by_priority'] == {'AMBIGUOUS': 1}


@pytest.mark.parametrize('action', ['APPROVE', 'CORRECT'])
def test_ambiguity_requires_explicit_confirmation(client, session, action):
    document, result = ambiguous_document(session)
    body = payload(action=action)
    if action == 'CORRECT':
        body['extraction'] = result.extraction.model_dump(mode='json')
    response = client.post(f'/documents/{document.document_id}/review', json=body)
    assert response.status_code == 422
    assert response.json()['detail'] == 'REVIEW_PRIORITY_CONFIRMATION_REQUIRED'
    assert document.status == 'EN_REVISION_HUMANA'


@pytest.mark.parametrize('level,destination', [('ROUTINE', 'LABORATORIO'),
    ('URGENT', 'COLA_URGENCIAS_MEDICAS'), ('CRITICAL', 'COLA_URGENCIAS_MEDICAS')])
@pytest.mark.parametrize('action', ['APPROVE', 'CORRECT'])
def test_confirm_priority_preserves_original_audits_routes_and_notifies(client, session, level, destination, action):
    document, original = ambiguous_document(session)
    from datetime import timedelta
    from app.core.config import get_settings
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"slack_delivery_since": datetime.now(UTC) - timedelta(days=1)})
    session.get(Destination, destination).slack_webhook_url = 'https://hooks.slack.com/services/TEST/CHANNEL/FAKE'
    session.flush()
    app.dependency_overrides[require_staff] = lambda: {'id': 'real-reviewer', 'role': 'EMPLOYEE',
        'permissions': ['DOCUMENTS_READ', 'DOCUMENTS_REVIEW']}
    response = client.post(f'/documents/{document.document_id}/review', json=payload(level, action))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'ENTREGADO' and result['routing']['destination'] == destination
    assert result['priority']['source'] == 'HUMAN_REVIEW'
    assert result['priority']['level'] == level and not result['priority']['ambiguous']
    assert result['priority']['human_decision']['actor_id'] == 'real-reviewer'
    assert result['priority']['human_decision']['justification']
    assert result['priority']['evidence'] is None
    assert result['content'] == original.content.model_dump(mode='json')
    assert 'PRIORITY_AMBIGUOUS' not in result['validation']['issues']
    audit = client.get(f'/documents/{document.document_id}/reviews').json()[0]
    assert audit['priority_resolution']['level'] == level
    assert audit['priority_resolution']['actor_id'] == 'real-reviewer'
    assert audit['previous_result']['priority']['ambiguous'] is True
    notices = session.scalars(select(SlackNotification).where(SlackNotification.document_id == document.document_id)).all()
    assert any(notice.destination_code == destination for notice in notices)
    if level != 'ROUTINE':
        assert any(notice.level == level and 'revisión humana' in notice.payload['text'] for notice in notices)


@pytest.mark.parametrize('decision', [
    {'level': 'OTHER', 'justification': 'Motivo de prueba suficiente'},
    {'level': 'ROUTINE', 'justification': '          '},
    {'level': 'URGENT', 'justification': 'corto'},
    {'level': 'URGENT', 'justification': 'Motivo suficiente', 'actor_id': 'forged'},
])
def test_invalid_or_forged_priority_decision_rejected(client, session, decision):
    document, _ = ambiguous_document(session)
    body = payload(); body['priority_resolution'] = decision
    assert client.post(f'/documents/{document.document_id}/review', json=body).status_code == 422


def test_priority_confirmation_does_not_bypass_other_missing_fields(client, session):
    document, _ = ambiguous_document(session, missing_test=True)
    response = client.post(f'/documents/{document.document_id}/review', json=payload('URGENT'))
    assert response.status_code == 422
    assert 'MISSING_REQUIRED_FIELD:ordered_test' in response.json()['detail']
    assert document.status == 'EN_REVISION_HUMANA'


def test_read_permission_cannot_confirm_priority(client, session):
    document, _ = ambiguous_document(session)
    app.dependency_overrides[require_staff] = lambda: {'id': 'reader', 'role': 'EMPLOYEE', 'permissions': ['DOCUMENTS_READ']}
    assert client.post(f'/documents/{document.document_id}/review', json=payload('URGENT')).status_code == 403


def test_ambiguous_document_can_be_rejected_without_inventing_priority(client, session):
    document, _ = ambiguous_document(session)
    response = client.post(f'/documents/{document.document_id}/review', json=payload(action='REJECT'))
    assert response.status_code == 200 and response.json()['status'] == 'RECHAZADO'
    assert response.json()['priority']['ambiguous'] is True


def test_review_assignment_blocks_other_operators_until_expired(client, session):
    from datetime import timedelta

    doc, _ = ambiguous_document(session)
    root = f"/documents/{doc.document_id}"
    def authenticate(actor_id, permission="DOCUMENTS_REVIEW"):
        app.dependency_overrides[require_staff] = lambda: {
            "id": actor_id, "role": "EMPLOYEE", "permissions": [permission, "DOCUMENTS_READ"],
        }

    authenticate("reader", "DOCUMENTS_READ")
    assert client.put(f"{root}/review-assignment?action=CLAIM").status_code == 403
    authenticate("reviewer-one")
    first = client.put(f"{root}/review-assignment?action=CLAIM")
    assert first.status_code == 200, first.text
    assert first.json()["review_assignee"] == "reviewer-one"
    authenticate("reviewer-two")
    assert client.put(f"{root}/review-assignment?action=CLAIM").status_code == 409
    assert client.put(f"{root}/review-assignment?action=RELEASE").status_code == 409
    assert client.post(f"{root}/review", json=payload(action="REJECT")).json()["detail"] == "REVIEW_ASSIGNED_TO_OTHER"

    doc.review_owner_until = datetime.now(UTC) - timedelta(seconds=1)
    session.flush()
    assert client.put(f"{root}/review-assignment?action=CLAIM").json()["review_assignee"] == "reviewer-two"
    assert client.put(f"{root}/review-assignment?action=RELEASE").json()["review_assignee"] is None
    history = client.get(f"{root}/history").json()
    assert [(entry["reason"], entry["actor_id"]) for entry in history] == [
        ("REVIEW_ASSIGNED", "reviewer-one"), ("REVIEW_ASSIGNED", "reviewer-two"), ("REVIEW_RELEASED", "reviewer-two"),
    ]
    assert client.post(f"{root}/review", json=payload(action="REJECT")).status_code == 200
