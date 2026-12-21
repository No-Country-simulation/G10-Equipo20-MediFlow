"""Actionable documentary guidance; never infer or change clinical instructions."""
import re
from app.schemas.processing import ValidationIssue

LABELS = {'medication_frequency': 'Frecuencia de administración', 'medication_duration': 'Duración',
    'medication_quantity': 'Cantidad a entregar', 'medication_dose': 'Dosis', 'medication_name': 'Medicamento',
    'patient_name': 'Nombre del paciente', 'patient_identity': 'Identificación del paciente'}
TEXT_FIELDS = {'medication_frequency', 'findings', 'conclusion', 'follow_up', 'discharge_treatment',
               'discharge_diagnosis', 'procedure_indication', 'certificate_purpose'}


def quantity_as_duration(field):
    if field.name != 'medication_duration':
        return False
    labelled = re.search(r'\b(?:cantidad(?:\s+total)?|quantidade(?:\s+total)?|(?:total\s+)?quantity)\s*:', field.evidence.quote, re.I)
    time = re.search(r'\b(?:d[ií]as?|horas?|semanas?|mes(?:es)?|a[nñ]os?|days?|hours?|weeks?|months?|years?|anos?|indefinid\w*|continu[oa])\b',
                     field.value + ' ' + (field.unit or ''), re.I)
    return bool(labelled and not time)


def describe_issue(code, fields, content=None, category='INCONSISTENCY'):
    from app.services.processing_validation import evidence_supported
    match = re.match(r'FIELD_(\d+)_', code)
    index = int(match[1]) if match else None
    field = fields[index] if index is not None and index < len(fields) else None
    name = field.name if field else code.split(':', 1)[1] if code.startswith(('MISSING_REQUIRED_FIELD:', 'FIELD_CONFLICT:')) else None
    entity = next((f.value for f in fields if field and field.entity_id and f.entity_id == field.entity_id
                   and f.name in ('medication_name', 'test_name')), None)
    issue = ValidationIssue(code=code, category=category, field=name, index=index, entity_id=field.entity_id if field else None,
        entity_label=entity, evidence=field.evidence if field else None, value=field.value if field else None)
    if code.endswith('_VALUE_NOT_SUPPORTED'):
        issue.title = 'El valor no coincide con la cita del original'
        issue.message = 'El valor extraído no aparece como un fragmento literal y seguido en la cita. Puede haberse abreviado o combinado.'
        issue.suggestion = 'Contrasta el valor con el original y conserva las condiciones, la vía y los límites que estén escritos.'
        if field and field.name in TEXT_FIELDS and content and evidence_supported(content, field.evidence):
            issue.can_use_quote = True
            issue.suggested_value = field.evidence.quote
    elif code.endswith('_EVIDENCE_NOT_FOUND') or code == 'CLASSIFICATION_EVIDENCE_NOT_FOUND':
        issue.title = 'La cita no se encontró en la página indicada'
        issue.message = 'El sistema no pudo comprobar este fragmento en el texto del documento.'
        issue.suggestion = 'Localiza el dato en el original, corrige la página y copia una cita literal que contenga el valor.'
    elif code.endswith('_UNIT_NOT_SUPPORTED'):
        issue.title = 'La unidad no está respaldada por la cita'
        issue.suggestion = 'Verifica la unidad y su cita. Conserva únicamente la unidad que esté escrita en el original.'
    elif code.endswith('_QUANTITY_AS_DURATION'):
        issue.title = 'Una cantidad se guardó como duración'
        issue.message = 'La cita identifica una cantidad a entregar, pero este dato está clasificado como tiempo de tratamiento.'
        issue.suggestion = 'Cambia el tipo de dato a «Cantidad a entregar». El valor y la cita pueden conservarse.'
        issue.suggested_field = 'medication_quantity'
    elif code.startswith('MISSING_REQUIRED_FIELD:'):
        issue.title = 'Falta un dato obligatorio: ' + LABELS.get(name, name.replace('_', ' '))
        issue.suggestion = 'Busca este dato en el original y añádelo con su cita. Si no está escrito, solicita aclaración o conserva el caso pendiente.'
    elif code == 'PRIORITY_AMBIGUOUS':
        issue.title = 'La prioridad necesita confirmación'
        issue.suggestion = 'Selecciona una prioridad en «Resolver prioridad pendiente» y justifica la decisión antes de entregar.'
    elif code == 'LOW_DOCUMENT_QUALITY':
        issue.title = 'La calidad documental está por debajo del umbral'
        issue.suggestion = 'Revisa primero las incidencias específicas de lectura, campos y evidencias. La calidad se recalcula al resolver.'
    elif code.startswith('INCOMPLETE_ENTITY:'):
        issue.title = 'Hay un medicamento o resultado incompleto'
        issue.suggestion = 'Comprueba que los campos del mismo medicamento o prueba compartan su grupo y estén respaldados por el original.'
    elif code.startswith('FIELD_CONFLICT:'):
        issue.title = 'Hay valores contradictorios para el mismo dato'
        issue.suggestion = 'Contrasta los valores con el original y conserva únicamente los que correspondan al paciente o entidad correcta.'
    return issue
