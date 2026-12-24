export interface DocumentRecord {
  document_id: string;
  original_filename: string;
  format: string | null;
  size_bytes: number | null;
  received_at: string;
  country: string;
  status: string;
  priority?: string;
  processing_attempts: number;
  rejection_reason: string | null;
  patient_id: number | null;
  patient_match_status: string;
  patient_match_reason: string | null;
  review_assignee?: string | null;
}
export interface Patient {
  id: number;
  country: string;
  identity_type: string;
  identity_number: string;
  name: string;
  age: number | null;
  document_count: number;
  created_at: string;
  updated_at: string;
}
export interface DestinationInput {
  code: string;
  name: string;
  kind: "DEPARTMENT" | "QUEUE" | "SYSTEM";
}
export interface Destination extends DestinationInput {
  active: boolean;
  slack_configured: boolean;
}
export interface DestinationDetail extends Destination {
  slack_webhook_url: string;
  emails: string[];
}
export interface DestinationUpdate {
  name?: string;
  kind?: DestinationInput["kind"];
  active?: boolean;
  slack_webhook_url?: string;
  emails?: string[];
}
export interface RoutingRuleInput {
  document_type: string;
  specialty: string;
  destination_code: string;
  active: boolean;
}
export interface RoutingRule extends RoutingRuleInput {
  id: number;
}
export interface Page {
  page: number | null;
  text: string;
  method: "embedded_text" | "gemini_ocr" | "openai_ocr" | "human_corrected" | "submitted_text";
  engine: "pymupdf" | "gemini" | "openai" | null;
  uncertain: boolean;
}
export interface Evidence {
  page: number | null;
  quote: string;
  start?: number | null;
  end?: number | null;
  original_quote?: string | null;
  match_strategy?: 'SOURCE_REANCHORED' | null;
}
export interface Classification {
  document_type: string;
  specialty: string;
  evidence: Evidence | null;
  reason: string;
}
export interface ExtractedField {
  name: string;
  value: string;
  unit: string | null;
  evidence: Evidence;
  entity_id?: string | null;
  original_value?: string | null;
  value_adjustment?: 'TERMINAL_PUNCTUATION' | null;
}
export interface ValidationIssue {
  code: string; category: 'MISSING' | 'INCONSISTENCY' | 'WARNING'; field: string | null;
  evidence: Evidence | null; index?: number | null; entity_id?: string | null; entity_label?: string | null;
  title?: string | null; message?: string | null; suggestion?: string | null; value?: string | null;
  suggested_value?: string | null; suggested_field?: string | null; can_use_quote?: boolean;
}
export interface DocumentCatalog {
  types: { code: string; name: string; fields: string[]; required_groups: string[][] }[];
  specialties: { code: string; name: string }[];
  rule_version: string;
}
export interface DocumentSummary {
  country: string;
  total: number;
  by_format?: Record<string, number>;
  by_status: Record<string, number>;
  by_priority: Record<string, number>;
  pending_review: number;
  delivered_local: number;
  oldest_review_minutes: number | null;
  received_today: number;
  active_jobs: number;
}
const catalogLabels: Record<string, string> = {};
export function registerCatalog(catalog: DocumentCatalog) {
  for (const item of [...catalog.types, ...catalog.specialties]) catalogLabels[item.code] = item.name;
}
export interface Result {
  document_id: string;
  status: string;
  content: { pages: Page[] } | null;
  classification: Classification | null;
  extraction: { fields: ExtractedField[] } | null;
  validation: {
    valid: boolean;
    requires_human_review: boolean;
    issues: string[];
    details?: ValidationIssue[];
    field_checks?: {index: number | null; name: string; status: string; issues: string[]}[];
  } | null;
  priority?: {
    level: "ROUTINE" | "URGENT" | "CRITICAL";
    source: "DEFAULT" | "EXPLICIT" | "HUMAN_REVIEW";
    evidence: Evidence | null;
    ambiguous: boolean;
    human_decision?: {level: string; justification: string; actor_id: string; reviewed_at: string} | null;
  } | null;
  quality?: {
    score: number;
    threshold: number;
    components: {
      readability: number;
      completeness: number;
      evidence: number;
      consistency: number;
    };
    rule_version: string;
    policy?: DocumentaryPolicy | null;
  } | null;
  local_alert?: {
    level: "URGENT" | "CRITICAL";
    message: string;
    evidence: Evidence;
    status: "REGISTERED_LOCAL";
  } | null;
  clinical_data?: {medications: ClinicalEntity[]; tests: ClinicalEntity[]; procedures: ClinicalEntity[]} | null;
  routing: { destination: string; delivery_status: string; external_delivery_status?: string; reason?: string; matched_rule_id?: number | null } | null;
  patient?: { status: string; identity_type: string | null; identity_number: string | null;
              patient_id: number | null; reason: string | null } | null;
  error_code: string | null;
  processed_at: string;
  model: string;
}
export interface StateEvent {
  status: string;
  occurred_at: string;
  reason: string;
  attempt: number;
  actor_id?: string | null;
}
export interface ReviewAudit {
  action: string;
  reviewer: string;
  actor_id?: string | null;
  notes: string;
  reviewed_at: string;
  previous_result: Result;
  priority_resolution?: {level: string; justification: string; actor_id: string; reviewed_at: string} | null;
}
export const STATUSES = [
  "RECIBIDO",
  "VALIDADO",
  "CLASIFICADO",
  "EXTRAIDO",
  "EVALUADO",
  "EN_REVISION_HUMANA",
  "RESUELTO",
  "ENRUTADO",
  "ENTREGADO",
  "RECHAZADO",
  "FALLO_TECNICO",
];
export function label(value: string, fields?: ExtractedField[], fallback?: string): string {
  const fieldIssue = /^FIELD_(\d+)_(VALUE_NOT_SUPPORTED|EVIDENCE_NOT_FOUND|UNIT_NOT_SUPPORTED|QUANTITY_AS_DURATION)$/.exec(value);
  if (fieldIssue) {
    const index = Number(fieldIssue[1]), field = fields?.[index];
    const location = field?.evidence.page == null ? 'texto' : `pág. ${field.evidence.page}`;
    const title = field ? `${label(field.name)} (dato #${index + 1}, ${location})` : `Dato #${index + 1}`;
    return title + ': ' + ({VALUE_NOT_SUPPORTED:'el valor no aparece literalmente en la cita', EVIDENCE_NOT_FOUND:'la cita no se encontró en el texto de la página', UNIT_NOT_SUPPORTED:'la unidad no aparece en la cita', QUANTITY_AS_DURATION:'una cantidad a entregar se guardó como duración'} as Record<string,string>)[fieldIssue[2]];
  }
  if (catalogLabels[value]) return catalogLabels[value];
  if (value.startsWith("MISSING_REQUIRED_FIELD:"))
    return "Falta campo obligatorio: " + label(value.split(":")[1]);
  return (
    (
      {
        INVALID_CREDENTIALS: "Los datos de acceso son incorrectos",
        INVALID_FILTER_RANGE: "La fecha inicial debe ser anterior a la fecha final",
        INVALID_TEXT_INPUT: "Escribe un texto válido para continuar",
        DOCUMENT_NOT_FOUND: "No se encontró el documento",
        DOCUMENT_FILE_NOT_FOUND: "El archivo original no está disponible",
        DOCUMENT_NOT_PROCESSED: "El documento aún no se ha analizado",
        DOCUMENT_LIST_UNAVAILABLE: "No se pudieron consultar los documentos",
        DOCUMENT_SUMMARY_UNAVAILABLE: "No se pudieron actualizar los indicadores",
        UPLOAD_STORAGE_UNAVAILABLE: "No se pudo guardar el archivo, inténtalo de nuevo",
        PASSWORD_REQUIRED: "Escribe una contraseña",
        PATIENT_IDENTITY_EXISTS: "Ya existe un paciente con esta identificación",
        PATIENT_NAME_REQUIRED: "Escribe el nombre del paciente",
        DESTINATION_EXISTS: "Ya existe un destino con este código",
        DESTINATION_NOT_ACTIVE: "El destino está desactivado",
        DESTINATION_NOT_FOUND: "No se encontró el destino",
        ROUTING_RULE_EXISTS: "Ya existe una regla para esta selección",
        DESTINATION_HAS_RULES: "Retira las reglas asociadas antes de eliminar el destino",
        DESTINATION_HAS_HISTORY: "El destino tiene historial y no se puede eliminar",
        UNSUPPORTED_COUNTRY: "Selecciona un país disponible",
        RESERVED_VARIABLE: "Esta variable está reservada",
        BUILTIN_PERMISSION: "Este permiso del sistema no se puede eliminar",
        UNKNOWN_REQUIRED_FIELD: "Revisa los campos obligatorios del tipo documental",
        AUTH_REQUIRED: "Inicia sesión para continuar",
        FORBIDDEN: "Tu cuenta no tiene permiso para realizar esta acción",
        UNASSESSED: "Sin evaluar",
        AMBIGUOUS: "Pendiente de confirmar",
        REVIEW_PRIORITY_CONFIRMATION_REQUIRED: "Selecciona y justifica la prioridad antes de resolver el documento",
        LOGIN_RATE_LIMITED: "Demasiados intentos fallidos. Espera unos minutos antes de volver a iniciar sesión",
        GENERAL_MEDICINE: "Medicina general",
        RADIOLOGY: "Radiología",
        PRESCRIPTION: "Receta médica",
        PROCEDURE_ORDER: "Orden de procedimiento",
        MEDICAL_CERTIFICATE: "Certificado médico",
        IMAGING_REPORT: "Informe de imágenes",
        test_name: "Prueba de laboratorio",
        test_result: "Resultado de laboratorio",
        reference_range: "Rango de referencia",
        medication_name: "Medicamento",
        medication_dose: "Dosis",
        medication_frequency: "Frecuencia",
        medication_route: "Vía de administración",
        medication_duration: "Duración",
        medication_quantity: "Cantidad a entregar",
        medication_concentration: "Concentración",
        requested_procedure: "Procedimiento solicitado",
        procedure_indication: "Indicación del procedimiento",
        certificate_purpose: "Finalidad del certificado",
        certificate_period: "Período del certificado",
        study_name: "Estudio",
        findings: "Hallazgos",
        conclusion: "Conclusión",
        ejection_fraction: "Fracción de eyección",
        fev1: "FEV1",
        rhythm: "Ritmo",
        REPEATED_ENTITIES_NOT_GROUPED: "Falta agrupar los medicamentos o pruebas repetidos",
        DISCHARGE_SUMMARY: "Epicrisis / informe de alta",
        LABORATORY_RESULT: "Resultados de laboratorio",
        LABORATORY_ORDER: "Orden de laboratorio",
        LABORATORY: "Laboratorio",
        LABORATORIO: "Laboratorio",
        HISTORIA_CLINICA: "Historia clínica",
        COLA_URGENCIAS_MEDICAS: "Cola de Urgencias Médicas",
        ROUTINE: "Rutina administrativa",
        URGENT: "Urgente declarado",
        CRITICAL: "Crítico declarado",
        PRIORITY_AMBIGUOUS: "Prioridad contradictoria o no reconocida: requiere revisión",
        LOW_DOCUMENT_QUALITY: "Calidad documental inferior al umbral configurado",
        HUMAN_REVIEW_REJECT: "Rechazado por revisión humana",
        patient_name: "Nombre del paciente",
        patient_age: "Edad del paciente",
        patient_identity: "Identificación del paciente",
        ordered_test: "Examen solicitado",
        ACCOUNT_ALREADY_EXISTS: "Ya existe una cuenta con ese correo o identificación",
        ACCOUNT_DISABLED: "Esta cuenta está desactivada",
        DUPLICATE_OR_REFERENCED_RECORD: "El registro ya existe o está siendo utilizado",
        ROLE_IN_USE: "El rol está asignado a empleados. Reasígnalos antes de eliminarlo",
        ROLE_ALREADY_EXISTS: "Ya existe un rol con ese nombre",
        UNKNOWN_PERMISSION: "Selecciona permisos existentes",
        UPPERCASE_NAME_REQUIRED: "La clave debe estar en mayúsculas, con letras, números o guiones bajos",
        OPENAI_NOT_CONFIGURED: "Configura APIKEY_OPENAI en Variables de Configuración",
        GEMINI_NOT_CONFIGURED: "Configura APIKEY_GEMINI en Variables de Configuración",
        OPENAI_ACCESS_DENIED: "OpenAI rechazó la clave o su acceso al modelo",
        OPENAI_QUOTA_EXCEEDED: "Se alcanzó la cuota de OpenAI",
        OPENAI_TIMEOUT: "OpenAI superó el tiempo de espera. Puedes reintentar",
        OPENAI_REQUEST_FAILED: "OpenAI rechazó la solicitud. Comprueba el modelo y su configuración",
        OPENAI_INVALID_RESPONSE: "OpenAI devolvió un resultado inválido. Puedes reintentar",
        OPENAI_UNAVAILABLE: "OpenAI no está disponible. Puedes reintentar",
        OPENAI_INCOMPLETE_RESPONSE: "OpenAI devolvió una respuesta incompleta. Puedes reintentar",
        OPENAI_REFUSED: "OpenAI no pudo analizar este contenido",
        PATIENT_IDENTITY_NOT_FOUND: "No se encontró identificación del paciente",
        PATIENT_IDENTITY_INVALID_FORMAT: "La identificación no cumple el formato del país",
        PATIENT_IDENTITY_AMBIGUOUS: "Identificación o nombre ambiguo: requiere revisión",
        PATIENT_IDENTITY_CONFLICT: "La identificación coincide con otro nombre: requiere revisión",
        PATIENT_NAME_MISSING: "Se detectó una identificación, pero falta el nombre del paciente",
        PATIENT_EVIDENCE_UNVERIFIED: "La identidad o los datos del paciente necesitan comprobarse con el original",
        TERMINAL_PUNCTUATION_ADJUSTED: "Punto final ajustado al fragmento literal del original",
        LOCAL_INBOX_DELIVERED: "Disponible en la bandeja local del destino",
        professional_name: "Profesional firmante",
        professional_license: "Matrícula profesional",
        SUPPORTED: "Respaldado por evidencia",
        UNVERIFIABLE: "No comprobable",
        MISSING: "Ausente",
        CONFLICT: "Contradictorio",
        PROFESSIONAL_LICENSE_NOT_PRESENT: "No consta matrícula profesional; dato opcional",
        TEXT_VALIDATED: "Texto validado y guardado",
        DOCUMENT_ALREADY_PROCESSING: "El documento ya tiene un análisis en curso o en cola",
        POLICY_VERSION_CONFLICT: "La configuración cambió. Recarga antes de guardar",
        REVIEW_ASSIGNED: "Caso tomado para revisión",
        REVIEW_RELEASED: "Caso liberado",
        REVIEW_ASSIGNED_TO_OTHER: "Otro operador tiene este caso en revisión",
        DOCUMENT_EXACT_DUPLICATE: "Ya existe un original con el mismo contenido en este país",
        SLACK_DISABLED: "Las notificaciones de Slack están desactivadas",
        SLACK_NOT_CONFIGURED: "Webhook de Slack no configurado",
        SLACK_PRIORITY_NOT_ASSESSED: "Aún no se ha evaluado la prioridad para Slack",
        SLACK_ROUTINE_NOT_NOTIFIED: "Sin alerta de urgencia: el documento tiene prioridad de rutina",
        SLACK_DELIVERY_SENT: "Slack: aviso enviado",
        SLACK_DELIVERY_PENDING: "Slack: envío pendiente",
        SLACK_DELIVERY_PARTIAL: "Slack: aviso enviado; hay otros envíos sin completar",
        SLACK_DELIVERY_UNKNOWN: "Slack: recepción sin confirmar",
        SLACK_DELIVERY_FAILED: "Slack: no se pudo enviar el aviso",
        SLACK_DELIVERY_NOT_SCHEDULED: "Slack: aún no hay un envío registrado",
        SLACK_PRIORITY_NOT_CONFIRMED: "Sin aviso a Slack: la prioridad no tiene evidencia comprobable",
        SLACK_PRIORITY_CONFIRMED: "El documento cumple los criterios para un aviso a Slack. El estado de envío se muestra abajo",
        SLACK_INVALID_WEBHOOK: "Comprueba la dirección del webhook de Slack",
        SLACK_CONNECTION_FAILED: "No se pudo conectar con Slack",
        SLACK_DELIVERY_UNCERTAIN: "No se pudo confirmar si Slack recibió el mensaje",
        SLACK_RATE_LIMITED: "Slack limitó temporalmente los envíos",
        SLACK_UNAVAILABLE: "Slack no está disponible",
        SLACK_REQUEST_REJECTED: "Slack rechazó el envío; comprueba el webhook",
        EVIDENCE_REANCHORED: "Cita reajustada a un fragmento literal único del texto original",
        document_date: "Fecha del documento",
        discharge_diagnosis: "Diagnóstico de egreso",
        discharge_treatment: "Tratamiento al alta",
        follow_up: "Control programado",
        OCR_UNCERTAIN: "Lectura incierta: contrasta el texto con el original",
        EMPTY_OR_UNREADABLE_PAGE: "Página vacía o ilegible",
        CLASSIFICATION_UNCERTAIN: "No se pudo determinar el tipo",
        OUTSIDE_INITIAL_SCOPE: "Documento fuera del alcance inicial",
        NO_EXTRACTED_FIELDS: "No hay campos extraídos",
        CLASSIFICATION_EVIDENCE_NOT_FOUND: "La evidencia del tipo no aparece en el texto",
        CLASSIFICATION_SPECIALTY_CONFLICT: "El tipo y la especialidad no coinciden",
        GEMINI_UNAVAILABLE: "El servicio de análisis no está disponible. Puedes reintentar",
        GEMINI_QUOTA_EXCEEDED: "Se alcanzó la cuota del servicio de análisis",
        GEMINI_TIMEOUT: "El análisis superó el tiempo de espera",
        DOCUMENT_STORAGE_UNAVAILABLE: "No se pudo acceder al original. Intenta nuevamente",
        RETRIES_EXHAUSTED: "Se agotaron los intentos de procesamiento",
        UPLOAD_RECEIVED: "Archivo recibido",
        FILE_VALIDATED: "Formato y contenido del archivo verificados",
        CLASSIFICATION_COMPLETED: "Clasificación finalizada",
        EXTRACTION_COMPLETED: "Extracción finalizada",
        VALIDATION_COMPLETED: "Evaluación documental finalizada",
        ROUTING_COMPLETED: "Destino local registrado",
        DOCUMENTARY_VALIDATION_ISSUES: "La evaluación requiere revisión",
        LOCAL_DESTINATION_REGISTERED: "Destino local registrado",
        RETRY_REQUESTED: "Reintento solicitado",
        HUMAN_REVIEW_APPROVE: "Lectura y datos aprobados",
        HUMAN_REVIEW_CORRECT: "Datos corregidos y verificados",
        MIGRATED_FROM_V1: "Estado conservado de la versión anterior",
        FILE_REJECTED: "Archivo rechazado durante la ingesta",
        RECIBIDO: "Recibido",
        VALIDADO: "Validado",
        CLASIFICADO: "Clasificado",
        EXTRAIDO: "Extraído",
        EVALUADO: "Evaluado",
        EN_REVISION_HUMANA: "Revisión humana",
        RESUELTO: "Resuelto",
        ENRUTADO: "Enrutado",
        ENTREGADO: "Entregado",
        RECHAZADO: "Rechazado",
        FALLO_TECNICO: "Fallo técnico",
        ECHOCARDIOGRAM_REPORT: "Ecocardiograma",
        SPIROMETRY_REPORT: "Espirometría",
        CHEST_IMAGING_REPORT: "Informe de tórax",
        ECG_REPORT: "Informe de ECG",
        OTHER: "Otro",
        UNKNOWN: "Sin determinar",
        CARDIOLOGY: "Cardiología",
        PULMONOLOGY: "Neumología",
        CARDIOPULMONARY: "Cardiopulmonar",
        CARDIOLOGIA: "Cardiología",
        NEUMOLOGIA: "Neumología",
        CARDIOPULMONAR: "Cardiopulmonar",
      } as Record<string, string>
    )[value] ?? fallback ?? value.replaceAll("_", " ")
  );
}

export interface ClinicalEntity {entity_id: string | null; name?: ExtractedField | null; dose?: ExtractedField | null; frequency?: ExtractedField | null; route?: ExtractedField | null; duration?: ExtractedField | null; concentration?: ExtractedField | null; quantity?: ExtractedField | null; result?: ExtractedField | null; reference_range?: ExtractedField | null; indication?: ExtractedField | null;}
export interface ProcessingJob {id: string; document_id: string; status: string; active_node: string | null; completed_nodes: string[]; provider_calls: Record<string,number>; attempt: number; error_code: string | null; updated_at: string;}
export interface DocumentaryPolicy {document_type: string; version: number; required_groups: string[][]; weights: Record<string,number>; threshold: number;}
export interface Backup {id: number; status: string; attempts: number; error_code: string | null;}
export interface DuplicateCandidate { document_id: string; original_filename: string; kind: "EXACT" | "POSSIBLE"; }
export interface SlackNotification {can_retry: boolean;destination_code?: string | null; id: number; level: string; status: 'PENDING' | 'SENT' | 'FAILED' | 'UNKNOWN'; attempts: number; sent_at: string | null; error_code: string | null; will_retry: boolean;}
export interface SlackStatus {enabled: boolean;eligible: boolean; reason: string; priority_reason: string; delivery_status: string; sent_count: number; total_count: number; critical_configured: boolean; urgent_configured: boolean; urgent_uses_main_webhook: boolean;}
