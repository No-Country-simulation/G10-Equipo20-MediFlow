from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.document import Document
from app.schemas.processing import (ContentPage, ContentResult, Evidence, ExtractedField, ExtractionResult,
    ClassificationResult, ProcessingResult, ValidationResult)
from app.services.processing_validation import validate_processing, describe_validation
from app.services.validation_guidance import quantity_as_duration

QUOTE = 'Inhalar 2 puff vía inhalatoria cada 6 horas solo en caso de disnea (rescate), máximo 8 puff al día.'


def source():
    text = ('FÓRMULA MÉDICA\nPaciente: Persona Prueba\n'
            'Medicamento Prueba — 100 mcg/dosis\n' + QUOTE + '\nCantidad total: 1 (uno) inhalador')
    content = ContentResult(pages=[ContentPage(page=1, text=text, method='embedded_text', engine='pymupdf')])
    values = [('patient_name', 'Persona Prueba', 'Paciente: Persona Prueba'),
              ('medication_name', 'Medicamento Prueba', 'Medicamento Prueba — 100 mcg/dosis'),
              ('medication_dose', '100 mcg/dosis', 'Medicamento Prueba — 100 mcg/dosis'),
              ('medication_frequency', 'Inhalar 2 puff cada 6 horas', QUOTE),
              ('medication_duration', '1 (uno) inhalador', 'Cantidad total: 1 (uno) inhalador')]
    extraction = ExtractionResult(fields=[ExtractedField(name=n, value=v, unit=None,
        entity_id='medication-1' if n.startswith('medication_') else None,
        evidence=Evidence(page=1, quote=q)) for n,v,q in values])
    classification = ClassificationResult(document_type='PRESCRIPTION', specialty='GENERAL_MEDICINE',
        evidence=Evidence(page=1, quote='FÓRMULA MÉDICA'), reason='Literal')
    return content, extraction, classification


def test_shortened_instruction_stays_blocked_and_guidance_preserves_all_conditions():
    content, extraction, classification = source()
    validation = validate_processing(content, classification, extraction)
    assert 'FIELD_3_VALUE_NOT_SUPPORTED' in validation.issues
    assert 'FIELD_4_QUANTITY_AS_DURATION' in validation.issues
    issue = next(i for i in validation.details if i.index == 3)
    assert issue.entity_label == 'Medicamento Prueba'
    assert issue.value == 'Inhalar 2 puff cada 6 horas'
    assert issue.can_use_quote and issue.suggested_value == QUOTE
    assert 'solo en caso de disnea' in issue.suggested_value and 'máximo 8 puff al día' in issue.suggested_value
    assert extraction.fields[3].value != QUOTE, 'Guidance must not silently modify the extraction'
    quantity = next(i for i in validation.details if i.index == 4)
    assert quantity.suggested_field == 'medication_quantity' and not quantity.can_use_quote


def test_old_results_receive_guidance_without_rewriting_saved_validation():
    content, extraction, _ = source()
    validation = ValidationResult(valid=False, requires_human_review=True, issues=['FIELD_3_VALUE_NOT_SUPPORTED'])
    describe_validation(validation, extraction, content)
    assert validation.issues == ['FIELD_3_VALUE_NOT_SUPPORTED']
    assert any(i.category == 'WARNING' and i.suggested_field == 'medication_quantity' for i in validation.details)


@pytest.mark.parametrize('name', ['medication_dose', 'patient_identity', 'medication_name'])
def test_quote_replacement_is_not_offered_for_numeric_identity_or_name_fields(name):
    content, extraction, classification = source()
    extraction.fields[3].name = name
    issue = next(i for i in validate_processing(content, classification, extraction).details if i.index == 3)
    assert not issue.can_use_quote and issue.suggested_value is None


def test_unverified_quote_is_not_offered_as_a_correction():
    content, extraction, classification = source()
    extraction.fields[3].evidence.quote = 'Texto que no está escrito en el documento'
    issue = next(i for i in validate_processing(content, classification, extraction).details if i.index == 3)
    assert issue.code == 'FIELD_3_EVIDENCE_NOT_FOUND' and not issue.can_use_quote


@pytest.mark.parametrize('value,quote,expected', [
    ('1 inhalador', 'Cantidad total: 1 inhalador', True),
    ('30 tabletas', 'Quantidade total: 30 tabletas', True),
    ('2 bottles', 'Quantity: 2 bottles', True),
    ('30 días', 'Cantidad total: 30 tabletas para 30 días', False),
    ('12 semanas', 'Duración: 12 semanas', False),
    ('indefinida', 'Duración: indefinida', False),
])
def test_quantity_and_duration_are_not_confused(value, quote, expected):
    field = ExtractedField(name='medication_duration', value=value, unit=None, evidence=Evidence(page=1, quote=quote))
    assert quantity_as_duration(field) == expected


def test_review_returns_precise_remaining_errors_and_accepts_explicit_corrections(client, session):
    content, extraction, classification = source()
    document_id = uuid4()
    original = ProcessingResult(document_id=document_id, status='EN_REVISION_HUMANA', processed_at=datetime.now(UTC),
        model='test', content=content, extraction=extraction, classification=classification,
        validation=validate_processing(content, classification, extraction))
    document = Document(document_id=document_id, original_filename='test.pdf', format='pdf', size_bytes=100,
        received_at=datetime.now(UTC), country='CO', status='EN_REVISION_HUMANA', storage_backend='local',
        processing_attempts=1, processing_result=original.model_dump(mode='json'))
    session.add(document); session.flush()
    request = {'action': 'CORRECT', 'notes': 'Original verificado: instrucción literal y cantidad corregidas.',
               'confirmed_source_review': True, 'extraction': extraction.model_dump(mode='json')}
    response = client.post(f'/documents/{document_id}/review', json=request)
    assert response.status_code == 422
    assert response.json()['validation']['details'][0]['index'] in (3,4)
    assert any(i['can_use_quote'] for i in response.json()['validation']['details'])
    assert document.status == 'EN_REVISION_HUMANA'
    extraction.fields[3].value = QUOTE
    extraction.fields[4].name = 'medication_quantity'
    request['extraction'] = extraction.model_dump(mode='json')
    response = client.post(f'/documents/{document_id}/review', json=request)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'ENTREGADO' and result['routing']['destination'] == 'FARMACIA_HOSPITALARIA'
    assert result['content'] == content.model_dump(mode='json')
    assert result['clinical_data']['medications'][0]['quantity']['value'] == '1 (uno) inhalador'
    assert result['clinical_data']['medications'][0]['duration'] is None
    assert all(check['status'] == 'SUPPORTED' for check in result['validation']['field_checks'])
    audit = client.get(f'/documents/{document_id}/reviews').json()[0]
    assert audit['previous_result']['extraction']['fields'][3]['value'] == 'Inhalar 2 puff cada 6 horas'
