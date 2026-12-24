import { Icon } from "./icon";
import { Pager } from "./pager";
import { Component, input, inject, signal, OnInit, OnDestroy, ViewChild } from "@angular/core";
import { ActivatedRoute, Router, RouterLink } from "@angular/router";
import { DatePipe, JsonPipe } from "@angular/common";
import { confirmAction } from "./confirm";
import { Api, ApiError } from "./api";
import { DocumentRecord, Result, StateEvent, ReviewAudit, ProcessingJob, Backup, DuplicateCandidate, SlackNotification, SlackStatus, Patient, label } from "./models";
import { ReviewForm } from "./review.form";
import { ValidationIssues } from './validation-issues';
import { Subscription } from "rxjs";
@Component({
  selector: "app-detail",
  imports: [Icon, Pager, RouterLink, DatePipe, JsonPipe, ReviewForm, ValidationIssues],
  templateUrl: "./detail.page.html",
})
export class DetailPage implements OnInit, OnDestroy {
  @ViewChild(ReviewForm) reviewForm?: ReviewForm;
  validationIssues() { return this.result()?.validation?.details?.filter(issue => issue.category !== 'WARNING' || issue.suggested_field) || []; }
  issuesForField(index: number) { return this.validationIssues().filter(issue => issue.index === index); }
  editField(index: number) { this.mobilePanel.set('result'); this.reviewForm?.editField(index); }
  api = inject(Api);
  route = inject(ActivatedRoute);
  router = inject(Router);
  guestId = input("");
  can(code: string) { return !this.guestId() && this.api.can(code); }
  id = this.route.snapshot.paramMap.get("id")!;
  reviewMode = this.route.snapshot.routeConfig?.path === 'review/:id';
  reviewOffset = Math.max(0, Number(this.route.snapshot.queryParamMap.get('offset')) || 0);
  reviewSearch = this.route.snapshot.queryParamMap.get("q") || "";
  reviewPriority = this.route.snapshot.queryParamMap.get("priority") || "";
  previousCase = signal<string | null>(null);
  nextCase = signal<string | null>(null);
  mobilePanel = signal('result');
  private routeSubscription?: Subscription;
  private sequence = 0;
  doc = signal<DocumentRecord | null>(null);
  result = signal<Result | null>(null);
  history = signal<StateEvent[]>([]);
  reviews = signal<ReviewAudit[]>([]);
  job = signal<ProcessingJob | null>(null);
  backups = signal<Backup[]>([]);
  duplicates = signal<DuplicateCandidate[]>([]);
  notifications = signal<SlackNotification[]>([]);
  slackStatus = signal<SlackStatus | null>(null);
  patientRecord = signal<Patient | null>(null);
  patientName() {
    return this.patientRecord()?.name?.trim()
      || this.result()?.extraction?.fields.find(field => field.name === 'patient_name')?.value.trim()
      || 'Ver paciente';
  }
  slackMessage() {
    const notices = this.notifications();
    if (notices.length && notices.every(notice => notice.status === 'SENT')) return 'Slack: aviso enviado';
    return this.slackStatus() ? label(this.slackStatus()!.reason) : 'Slack: no se pudo consultar el estado del envío';
  }
  async retryNotification(notification: SlackNotification) {
    if (notification.status === 'UNKNOWN' && !confirm('Slack podría haber recibido el aviso. Reenviarlo podría duplicarlo. ¿Reenviar?')) return;
    try { await this.api.retryNotification(this.id, notification.id); await this.load(); }
    catch(e) { this.error.set((e as Error).message); }
  }
  textOriginal = signal("");
  private pollTimer?: ReturnType<typeof setTimeout>;
  nodeLabels: Record<string,string> = {ingest: "Original disponible", read_content: "Lectura / OCR", classify: "Clasificación", extract: "Extracción", validate: "Validación", assess_priority: "Prioridad", score_quality: "Calidad", assess_patient: "Identificación", route: "Enrutamiento"};
  activeJob() { return !!this.job() && ["QUEUED", "RUNNING"].includes(this.job()!.status); }
  async retryBackup() { await this.api.retryBackups(this.id); await this.load(); }
  busy = signal(false);
  loading = signal(true);
  error = signal("");
  fileError = signal("");
  original = signal<string | null>(null);
  label = label;
  issueAnchor(code: string) {
    const match = /^FIELD_(\d+)_/.exec(code);
    return match ? 'dato-' + (Number(match[1]) + 1) : null;
  }
  scrollToField(anchor: string) {
    this.mobilePanel.set('result');
    requestAnimationFrame(() => document.getElementById(anchor)?.scrollIntoView({block:'center'}));
  }
  patientId() { return this.doc()?.patient_id ?? this.result()?.patient?.patient_id; }
  patientMessage() {
    const patient = this.result()?.patient;
    const status = patient?.status || this.doc()?.patient_match_status;
    if (status === 'VALID_CANDIDATE') return 'Paciente identificado; asociación pendiente';
    const reason = patient?.reason || this.doc()?.patient_match_reason;
    if (reason) return label(reason);
    return status === 'NOT_EVALUATED' || !status ? 'Identificación pendiente de análisis' : 'Paciente no identificado';
  }
  previewImage = signal<string | null>(null);
  pageNumber = signal(1);
  pageCount = signal(1);
  previewBusy = signal(false);
  previewError = signal("");
  private destroyed = false;
  async ngOnInit() {
    if (this.guestId()) {
      this.id = this.guestId();
      this.mobilePanel.set('original');
      return this.openCase();
    }
    this.routeSubscription = this.route.paramMap.subscribe(params => {
      this.id = params.get('id')!;
      this.sequence++;
      clearTimeout(this.pollTimer); this.job.set(null); this.duplicates.set([]); this.textOriginal.set(""); this.notifications.set([]); this.slackStatus.set(null);
      this.doc.set(null); this.result.set(null); this.patientRecord.set(null); this.history.set([]); this.reviews.set([]); this.error.set('');
      this.fileError.set(''); this.previewError.set(''); this.pageNumber.set(1); this.pageCount.set(1);
      if (this.original()) URL.revokeObjectURL(this.original()!);
      if (this.previewImage()) URL.revokeObjectURL(this.previewImage()!);
      this.original.set(null); this.previewImage.set(null); this.previewBusy.set(false);
      void this.openCase();
    });
    if (this.reviewMode) {
      try {
        const data = await this.api.list('EN_REVISION_HUMANA', this.reviewSearch, this.reviewOffset, '', this.reviewPriority);
        this.caseIds = data.items.map(doc => doc.document_id);
        this.updateNeighbors();
      } catch (e) { this.error.set((e as Error).message); }
    }
  }
  private caseIds: string[] = [];
  private updateNeighbors() {
    const index = this.caseIds.indexOf(this.id);
    this.previousCase.set(index > 0 ? this.caseIds[index - 1] : null);
    this.nextCase.set(index >= 0 ? this.caseIds[index + 1] || null : null);
  }
  private async openCase() {
    const seq = this.sequence;
    this.updateNeighbors(); await this.load();
    const anchor = this.route.snapshot.fragment;
    if (seq === this.sequence && anchor && /^dato-\d+$/.test(anchor)) setTimeout(() => this.scrollToField(anchor));
    if (seq === this.sequence && this.doc() && (this.doc()!.status !== 'RECHAZADO' || !!this.result())) await this.loadOriginal();
  }
  async load() {
    const seq = this.sequence, id = this.id;
    this.loading.set(true);
    try {
      if (this.guestId()) {
        const data = await this.api.request<{
          document: DocumentRecord; history: StateEvent[]; result: Result | null;
          reviews: ReviewAudit[]; job: ProcessingJob | null; backups: Backup[];
        }>(`/guest/documents/${id}/detail`);
        if (this.destroyed || seq !== this.sequence) return;
        this.doc.set(data.document);
        this.history.set(data.history);
        this.result.set(data.result);
        this.reviews.set(data.reviews);
        this.job.set(data.job);
        this.backups.set(data.backups);
        clearTimeout(this.pollTimer);
        if (this.activeJob()) this.pollTimer = setTimeout(() => void this.load(), 3000);
        return;
      }
      const doc = await this.api.get(id);
      const [result, history, reviews] = await Promise.all([
        this.api.result(id).catch((e) => {
          if (e instanceof ApiError && e.status === 409) return null;
          throw e;
        }),
        this.api.history(id),
        this.api.reviews(id),
      ]);
      if (seq !== this.sequence || this.destroyed) return;
      this.doc.set(doc); this.result.set(result);
      this.history.set(history);
      this.reviews.set(reviews);
      const patientId = this.patientId();
      const [job, backups, notifications, slackStatus, patient, duplicates] = await Promise.all([this.api.latestJob(id).catch(() => null), this.api.backups(id).catch(() => []), this.api.notifications(id).catch(() => []), this.api.notificationStatus(id).catch(() => null), patientId && this.api.can('PATIENTS_READ') ? this.api.patient(patientId).catch(() => null) : Promise.resolve(null), this.api.duplicates(id).catch(() => [])]);
      if (seq !== this.sequence || this.destroyed) return;
      this.job.set(job?.id ? job : null); this.backups.set(Array.isArray(backups) ? backups : []);
      this.notifications.set(Array.isArray(notifications) ? notifications : []);
      this.slackStatus.set(slackStatus?.reason ? slackStatus : null);
      this.patientRecord.set(patient);
      this.duplicates.set(duplicates);
      clearTimeout(this.pollTimer);
      if (this.activeJob() || this.backups().some(b => b.status === 'PENDING') || this.notifications().some(n => n.will_retry)) this.pollTimer = setTimeout(() => void this.load(), 2000);
    } catch (e) {
      if (seq === this.sequence) this.error.set((e as Error).message);
    } finally {
      if (seq === this.sequence) this.loading.set(false);
    }
  }
  async loadOriginal() {
    const seq = this.sequence;
    this.fileError.set("");
    try {
      if (this.guestId()) return await this.showPage(1);
      const blob = await this.api.original(this.id);
      if (this.destroyed || seq !== this.sequence) return;
      if (this.original()) URL.revokeObjectURL(this.original()!);
      if (this.doc()?.format === "text") {
        const payload = JSON.parse(await blob.text());
        if (seq === this.sequence) this.textOriginal.set(payload.text || "");
      }
      const url = URL.createObjectURL(blob);
      this.original.set(url);
      if (this.doc()?.format === "pdf") await this.showPage(1);
    } catch (e) {
      if (seq === this.sequence) this.fileError.set((e as Error).message);
    }
  }
  async showPage(page: number) {
    const seq = this.sequence;
    if (this.previewBusy()) return;
    this.previewBusy.set(true);
    this.previewError.set("");
    try {
      const result = await this.api.preview(this.id, page, !!this.guestId());
      if (this.destroyed || seq !== this.sequence) return;
      if (this.previewImage()) URL.revokeObjectURL(this.previewImage()!);
      this.previewImage.set(URL.createObjectURL(result.blob));
      this.pageCount.set(result.pages);
      this.pageNumber.set(page);
    } catch (e) {
      if (seq === this.sequence) this.previewError.set((e as Error).message);
    } finally {
      if (seq === this.sequence) this.previewBusy.set(false);
    }
  }
  canProcess() {
    return !this.guestId() && !this.activeJob() && this.api.can("DOCUMENTS_PROCESS") && this.doc() && ["VALIDADO", "FALLO_TECNICO", "EVALUADO"].includes(this.doc()!.status);
  }
  async process() {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set("");
    try {
      const job = await this.api.enqueue(this.id); this.job.set(job);
    } catch (e) {
      this.error.set((e as Error).message);
    } finally {
      await this.load();
      this.busy.set(false);
    }
  }
  reviewIsMine() {
    return this.doc()?.review_assignee === String(this.api.account()?.id);
  }
  async assignReview(action: "CLAIM" | "RELEASE") {
    if (this.busy()) return;
    const id = this.id;
    this.busy.set(true);
    this.error.set("");
    try {
      const document = await this.api.assignReview(id, action);
      if (id === this.id) {
        this.doc.set(document);
        await this.load();
      }
    } catch (error) {
      if (id === this.id) {
        await this.load();
        this.error.set((error as Error).message);
      }
    } finally { this.busy.set(false); }
  }
  async reviewed() {
    this.error.set("");
    await this.load();
  }
  async deleteDocument() {
    const doc = this.doc();
    if (!doc || this.busy()) return;
    if (!await confirmAction("Eliminar documento", `Se eliminarán definitivamente «${doc.original_filename}» y sus datos asociados`, "Eliminar documento", true)) return;
    if (this.doc()?.document_id !== doc.document_id || this.busy()) return;
    this.busy.set(true);
    this.error.set("");
    try {
      await this.api.deleteDocument(doc.document_id);
      await this.router.navigate(["/documents"]);
    } catch (e) {
      this.error.set((e as Error).message);
    } finally {
      this.busy.set(false);
    }
  }
  ngOnDestroy() {
    this.destroyed = true;
    clearTimeout(this.pollTimer);
    this.routeSubscription?.unsubscribe();
    if (this.previewImage()) URL.revokeObjectURL(this.previewImage()!);
    if (this.original()) URL.revokeObjectURL(this.original()!);
  }
}
