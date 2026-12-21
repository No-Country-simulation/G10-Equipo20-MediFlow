from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.lifecycle import DocumentStatus
from app.core.document_catalog import DocumentType, Specialty


class StructuredModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OCRPage(StructuredModel):
    page: int = Field(ge=1)
    text: str
    uncertain: bool


class OCRResult(StructuredModel):
    pages: list[OCRPage]


class ContentPage(StructuredModel):
    page: int | None = Field(default=None, ge=1)
    text: str
    method: Literal["embedded_text", "gemini_ocr", "openai_ocr", "human_corrected", "submitted_text"]
    engine: Literal["pymupdf", "gemini", "openai"] | None = None
    uncertain: bool = False


class ContentResult(StructuredModel):
    pages: list[ContentPage]


class Evidence(StructuredModel):
    page: int | None = Field(default=None, ge=1)
    quote: str = Field(min_length=1)
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=1)
    original_quote: str | None = None
    match_strategy: Literal['SOURCE_REANCHORED'] | None = None


class ClassificationResult(StructuredModel):
    document_type: DocumentType
    specialty: Specialty
    evidence: Evidence | None
    reason: str


class ExtractedField(StructuredModel):
    name: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1)
    unit: str | None
    evidence: Evidence
    # Optional grouping for multiple medications/tests; old results remain readable.
    entity_id: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,59}$")
    original_value: str | None = None
    value_adjustment: Literal['TERMINAL_PUNCTUATION'] | None = None


class ExtractionResult(StructuredModel):
    fields: list[ExtractedField]


class ValidationResult(StructuredModel):
    valid: bool
    requires_human_review: bool
    issues: list[str]
    rule_version: str = "documentary-v1"
    details: list["ValidationIssue"] = Field(default_factory=list)
    field_checks: list["FieldCheck"] = Field(default_factory=list)


class ValidationIssue(StructuredModel):
    code: str
    category: Literal["MISSING", "INCONSISTENCY", "WARNING"]
    field: str | None = None
    evidence: Evidence | None = None
    index: int | None = None
    entity_id: str | None = None
    entity_label: str | None = None
    title: str | None = None
    message: str | None = None
    suggestion: str | None = None
    value: str | None = None
    suggested_value: str | None = None
    suggested_field: str | None = None
    can_use_quote: bool = False


class FieldCheck(StructuredModel):
    index: int | None = None
    name: str
    status: Literal["SUPPORTED", "MISSING", "CONFLICT", "UNVERIFIABLE"]
    issues: list[str] = Field(default_factory=list)


class PriorityResolution(StructuredModel):
    level: Literal["ROUTINE", "URGENT", "CRITICAL"]
    justification: str = Field(min_length=10, max_length=2000)

    @field_validator('justification')
    @classmethod
    def meaningful_justification(cls, value):
        value = value.strip()
        if len(value) < 10:
            raise ValueError('La justificación debe tener al menos 10 caracteres.')
        return value


class HumanPriorityDecision(PriorityResolution):
    actor_id: str
    reviewed_at: datetime


class PriorityResult(StructuredModel):
    level: Literal["ROUTINE", "URGENT", "CRITICAL"]
    source: Literal["DEFAULT", "EXPLICIT", "HUMAN_REVIEW"]
    evidence: Evidence | None = None
    ambiguous: bool = False
    rule_version: str = "explicit-priority-v1"
    reason: str | None = None
    human_decision: HumanPriorityDecision | None = None


class QualityComponents(StructuredModel):
    readability: float = Field(ge=0, le=1)
    completeness: float = Field(ge=0, le=1)
    evidence: float = Field(ge=0, le=1)
    consistency: float = Field(ge=0, le=1)


class QualityResult(StructuredModel):
    score: float = Field(ge=0, le=1)
    threshold: float = Field(ge=0, le=1)
    components: QualityComponents
    rule_version: str = "document-quality-v1"
    policy: dict | None = None


class LocalAlert(StructuredModel):
    level: Literal["URGENT", "CRITICAL"]
    message: str
    evidence: Evidence
    status: Literal["REGISTERED_LOCAL"] = "REGISTERED_LOCAL"


class RoutingResult(StructuredModel):
    destination: str
    routed_at: datetime
    rule_version: str = "cardiopulmonary-v1"
    delivery_status: Literal["PENDING_INTEGRATION", "DELIVERED_LOCAL"] = "PENDING_INTEGRATION"
    external_delivery_status: Literal["PENDING_INTEGRATION"] = "PENDING_INTEGRATION"
    reason: str | None = None
    matched_rule_id: int | None = None
    matched_specialty: str | None = None


class PatientMatch(StructuredModel):
    status: Literal["NOT_FOUND", "INVALID_FORMAT", "REVIEW_REQUIRED", "VALID_CANDIDATE", "CREATED", "LINKED"]
    identity_type: str | None = None
    identity_number: str | None = None
    patient_id: int | None = None
    reason: str | None = None


class ProcessingResult(StructuredModel):
    document_id: UUID
    status: DocumentStatus
    processed_at: datetime
    pipeline_version: str = "cardiopulmonary-v3"
    provider: str = "gemini"
    model: str
    content: ContentResult | None = None
    classification: ClassificationResult | None = None
    extraction: ExtractionResult | None = None
    validation: ValidationResult | None = None
    priority: PriorityResult | None = None
    quality: QualityResult | None = None
    local_alert: LocalAlert | None = None
    error_code: str | None = None
    routing: RoutingResult | None = None
    patient: PatientMatch | None = None
    clinical_data: "ClinicalData | None" = None


class ClinicalData(StructuredModel):
    patient: "PatientData" = Field(default_factory=lambda: PatientData())
    professional: "ProfessionalData" = Field(default_factory=lambda: ProfessionalData())
    medications: list["MedicationData"] = Field(default_factory=list)
    tests: list["LaboratoryData"] = Field(default_factory=list)
    procedures: list["ProcedureData"] = Field(default_factory=list)


class PatientData(StructuredModel):
    name: ExtractedField | None = None
    age: ExtractedField | None = None
    identity: ExtractedField | None = None


class ProfessionalData(StructuredModel):
    name: ExtractedField | None = None
    license: ExtractedField | None = None


class MedicationData(StructuredModel):
    entity_id: str | None = None
    name: ExtractedField | None = None
    dose: ExtractedField | None = None
    frequency: ExtractedField | None = None
    route: ExtractedField | None = None
    duration: ExtractedField | None = None
    concentration: ExtractedField | None = None
    quantity: ExtractedField | None = None


class LaboratoryData(StructuredModel):
    entity_id: str | None = None
    name: ExtractedField | None = None
    result: ExtractedField | None = None
    reference_range: ExtractedField | None = None


class ProcedureData(StructuredModel):
    entity_id: str | None = None
    name: ExtractedField | None = None
    indication: ExtractedField | None = None


class ReviewRequest(StructuredModel):
    action: Literal["APPROVE", "CORRECT", "REJECT"]
    # Accepted for older clients; authenticated actor is supplied by the API.
    reviewer: str = Field(default="authenticated-account", min_length=1, max_length=100)
    notes: str = Field(min_length=1, max_length=2000)
    confirmed_source_review: Literal[True]
    content: ContentResult | None = None
    classification: ClassificationResult | None = None
    extraction: ExtractionResult | None = None
    priority_resolution: PriorityResolution | None = None


class ReviewAudit(StructuredModel):
    action: Literal["APPROVE", "CORRECT", "REJECT"]
    reviewer: str
    actor_id: str | None = None
    notes: str
    reviewed_at: datetime
    previous_result: ProcessingResult
    priority_resolution: HumanPriorityDecision | None = None
