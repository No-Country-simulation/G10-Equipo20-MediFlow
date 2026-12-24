from datetime import UTC, datetime, timedelta
from app.schemas.lifecycle import StateEvent
from app.schemas.processing import ProcessingResult, ReviewRequest, ReviewAudit, PriorityResult, HumanPriorityDecision
from app.schemas.lifecycle import DocumentStatus as S
from app.services.processing import locked_document
from app.services.processing_validation import validate_processing, describe_validation
from app.services.lifecycle import transition
from app.services.routing import route_classification
from app.services.triage import detect_priority, calculate_quality, local_alert
from app.services.errors import DocumentError
from app.services.patients import assess_patient, link_patient


def change_assignment(document_id, action, session, actor_id):
    document = locked_document(document_id, session)
    if document.status != S.EN_REVISION_HUMANA:
        raise DocumentError(409, "DOCUMENT_NOT_AWAITING_REVIEW")
    owner = document.review_assignee
    if owner and owner != actor_id:
        raise DocumentError(409, "REVIEW_ASSIGNED_TO_OTHER")
    now = datetime.now(UTC)
    if action == "CLAIM":
        document.review_owner_id = actor_id
        document.review_owner_until = now + timedelta(minutes=30)
    else:
        document.review_owner_id = document.review_owner_until = None
    if owner != document.review_assignee:
        event = StateEvent(status=S.EN_REVISION_HUMANA, actor_id=actor_id, occurred_at=now,
                           attempt=document.processing_attempts,
                           reason="REVIEW_ASSIGNED" if action == "CLAIM" else "REVIEW_RELEASED")
        document.state_history = [*document.state_history, event.model_dump(mode="json")]
    session.commit()
    return document


def review_document(document_id, request: ReviewRequest, session, settings, *, actor_id: str) -> ProcessingResult:
    document = locked_document(document_id, session)
    from app.services.jobs import active_job
    if active_job(session, document_id):
        raise DocumentError(409, 'DOCUMENT_ALREADY_PROCESSING')
    from app.services.backups import schedule_backup
    from app.services.notifications import schedule_notification
    from app.services.documentary_policy import load_policy, annotate_text_evidence, clinical_projection
    if document.status != S.EN_REVISION_HUMANA or not document.processing_result:
        raise DocumentError(409, 'DOCUMENT_NOT_AWAITING_REVIEW')
    if document.review_assignee and document.review_assignee != actor_id:
        raise DocumentError(409, "REVIEW_ASSIGNED_TO_OTHER")
    previous = ProcessingResult.model_validate(document.processing_result)
    result = previous.model_copy(deep=True)
    corrections = {key: getattr(request, key) for key in ('content', 'classification', 'extraction') if getattr(request, key) is not None}
    if (request.action == 'APPROVE' and corrections) or (request.action == 'CORRECT' and not corrections and request.priority_resolution is None):
        raise DocumentError(422, 'INVALID_REVIEW_ACTION')
    if not request.notes.strip():
        raise DocumentError(422, 'REVIEW_REASON_REQUIRED')
    if request.action == 'REJECT':
        if corrections or request.priority_resolution:
            raise DocumentError(422, 'INVALID_REVIEW_ACTION')
        document.review_owner_id = document.review_owner_until = None
        transition(document, S.RECHAZADO, 'HUMAN_REVIEW_REJECT', actor_id=actor_id)
        result.status, result.routing, result.processed_at = S.RECHAZADO, None, datetime.now(UTC)
        document.rejection_reason = request.notes.strip()[:255]
        document.processing_result = result.model_dump(mode='json')
        audit = ReviewAudit(action=request.action, reviewer=actor_id, actor_id=actor_id, notes=request.notes,
                            reviewed_at=result.processed_at, previous_result=previous)
        document.review_history = [*(document.review_history or []), audit.model_dump(mode='json')]
        schedule_backup(session, document, settings)
        session.commit()
        return result
    if previous.priority and previous.priority.ambiguous and request.priority_resolution is None:
        raise DocumentError(422, 'REVIEW_PRIORITY_CONFIRMATION_REQUIRED')
    for key, value in corrections.items():
        setattr(result, key, value.model_copy(deep=True))
    if result.content is None or result.classification is None or result.extraction is None:
        raise DocumentError(422, 'REVIEW_REQUIRES_COMPLETE_RESULT')
    from app.services.identity_detection import complete_identity
    result.extraction = complete_identity(result.content, result.extraction, document.country)
    pages = result.content.pages
    expected_pages = [None] if document.format == 'text' else list(range(1, len(pages) + 1))
    if not pages or len(pages) > settings.processing_max_pages or [p.page for p in pages] != expected_pages:
        raise DocumentError(422, 'INVALID_REVIEW_PAGES')
    if (previous.content and len(pages) != len(previous.content.pages)) or (document.format != 'pdf' and len(pages) != 1):
        raise DocumentError(422, 'INVALID_REVIEW_PAGES')
    if sum(len(p.text) for p in pages) > settings.processing_max_characters:
        raise DocumentError(422, 'PROCESSING_TEXT_LIMIT')
    for page in pages:
        page.uncertain = '[ILEGIBLE]' in page.text.upper()
        if request.content is not None:
            page.method, page.engine = 'human_corrected', None
    if document.format == 'text':
        result.classification.evidence = annotate_text_evidence(result.content, result.classification.evidence)
        for field in result.extraction.fields:
            field.evidence = annotate_text_evidence(result.content, field.evidence)
    policy = previous.quality.policy if previous.quality else None
    if policy is None or policy.get('document_type') != result.classification.document_type:
        policy = load_policy(session, result.classification.document_type, settings.min_document_quality)
    result.validation = validate_processing(result.content, result.classification, result.extraction, policy, document.country)
    result.priority = detect_priority(result.content)
    if request.priority_resolution:
        decision = HumanPriorityDecision(**request.priority_resolution.model_dump(), actor_id=actor_id,
                                         reviewed_at=datetime.now(UTC))
        result.priority = PriorityResult(level=decision.level, source='HUMAN_REVIEW', ambiguous=False,
            rule_version='human-priority-v1', reason='PRIORITY_CONFIRMED_BY_REVIEW', human_decision=decision)
    if result.priority.ambiguous:
        result.validation.issues.append('PRIORITY_AMBIGUOUS')
        result.validation.valid = False
        result.validation.requires_human_review = True
    result.quality = calculate_quality(result.content, result.classification, result.extraction,
                                       result.validation, settings.min_document_quality, policy)
    if result.quality.score < result.quality.threshold:
        result.validation.issues.append('LOW_DOCUMENT_QUALITY')
        result.validation.valid = False
        result.validation.requires_human_review = True
    result.local_alert = local_alert(result.priority)
    result.patient = assess_patient(result.extraction, document.country, result.validation, session)
    result.validation = describe_validation(result.validation, result.extraction, result.content)
    if not result.validation.valid:
        raise DocumentError(422, 'REVIEW_HAS_UNRESOLVED_ISSUES:' + ','.join(result.validation.issues),
                            validation=result.validation.model_dump(mode='json'))
    result.routing = route_classification(result.classification, result.priority, session)
    result.pipeline_version = 'documentary-v12'
    result.clinical_data = clinical_projection(result.extraction)
    document.review_owner_id = document.review_owner_until = None
    transition(document, S.RESUELTO, 'HUMAN_REVIEW_' + request.action, actor_id=actor_id)
    transition(document, S.ENRUTADO, 'LOCAL_DESTINATION_REGISTERED', actor_id=actor_id)
    result.patient = link_patient(document, result.extraction, result.patient, session)
    transition(document, S.ENTREGADO, 'LOCAL_INBOX_DELIVERED', actor_id=actor_id)
    result.routing.delivery_status = 'DELIVERED_LOCAL'
    result.status, result.error_code, result.processed_at = S.ENTREGADO, None, datetime.now(UTC)
    document.processing_result = result.model_dump(mode='json')
    audit = ReviewAudit(action=request.action, reviewer=actor_id, actor_id=actor_id, notes=request.notes,
                        reviewed_at=result.processed_at, previous_result=previous,
                        priority_resolution=result.priority.human_decision)
    document.review_history = [*(document.review_history or []), audit.model_dump(mode='json')]
    schedule_backup(session, document, settings)
    schedule_notification(session, document, result, settings)
    session.commit()
    return result
