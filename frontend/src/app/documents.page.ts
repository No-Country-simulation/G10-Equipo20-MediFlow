import { Pager } from "./pager";
import { Component, inject, signal, effect, untracked } from "@angular/core";
import { ActivatedRoute, Router, RouterLink } from "@angular/router";
import { FormsModule } from "@angular/forms";
import { DatePipe } from "@angular/common";
import { Icon } from "./icon";
import { confirmAction } from "./confirm";
import { Api, ApiError } from "./api";
import { DocumentRecord, STATUSES, label } from "./models";
@Component({
  selector: "app-documents",
  imports: [Pager, RouterLink, FormsModule, DatePipe, Icon],
  templateUrl: "./documents.page.html",
})
export class DocumentsPage {
  api = inject(Api);
  router = inject(Router);
  uploadOpen = signal(inject(ActivatedRoute).snapshot.queryParamMap.get("cargar") === "1");
  items = signal<DocumentRecord[]>([]);
  total = signal(0);
  loading = signal(false);
  uploading = signal(false);
  error = signal("");
  uploadError = signal("");
  file = signal<File | null>(null);
  offset = signal(0);
  inputMode = "file";
  clinicalText = "";

  documentType = "";
  specialty = "";
  dateFrom = "";
  dateTo = "";
  maxQuality = "";
  status = inject(ActivatedRoute).snapshot.queryParamMap.get("estado") || "";
  area = "";
  areas = signal<{code: string; name: string}[]>([]);
  priority = "";
  search = "";
  statuses = STATUSES;
  label = label;
  private sequence = 0;
  advanced = signal(false);
  clearFilters() {
    this.area = this.search = this.status = this.priority = this.documentType = "";
    this.specialty = this.dateFrom = this.dateTo = this.maxQuality = "";
    void this.load(true);
  }
  hasFilters() {
    return Boolean(this.area || this.search || this.status || this.priority || this.documentType ||
      this.specialty || this.dateFrom || this.dateTo || this.maxQuality);
  }
  constructor() {
    void this.api.request<{code: string; name: string}[]>("/documents/areas").then(rows => this.areas.set(rows)).catch(() => {});
    effect(() => {
      this.api.country();
      untracked(() => void this.load(true));
    });
  }
  async load(reset = false) {
    if (reset) this.offset.set(0);
    const seq = ++this.sequence;
    this.loading.set(true);
    this.error.set("");
    try {
      const data = await this.api.list(this.status, this.search, this.offset(), this.area, this.priority, {
        document_type: this.documentType, specialty: this.specialty,
        date_from: this.dateFrom ? this.dateFrom + "T00:00:00-05:00" : "",
        date_to: this.dateTo ? this.dateTo + "T23:59:59.999999-05:00" : "",
        max_quality: this.maxQuality,
      });
      if (seq === this.sequence) {
        this.items.set(data.items);
        this.total.set(data.total);
      }
    } catch (e) {
      if (seq === this.sequence) this.error.set((e as Error).message);
    } finally {
      if (seq === this.sequence) this.loading.set(false);
    }
  }
  choose(event: Event) {
    this.selectFile((event.target as HTMLInputElement).files?.[0] ?? null);
  }
  drop(event: DragEvent) {
    event.preventDefault();
    if (!this.uploading()) this.selectFile(event.dataTransfer?.files[0] ?? null);
  }
  selectFile(file: File | null) {
    this.uploadError.set("");
    this.file.set(null);
    if (!file) return;
    if (!/\.(pdf|jpe?g|png)$/i.test(file.name)) {
      this.uploadError.set("Selecciona un PDF, JPG o PNG");
      return;
    }
    if (!file.size || file.size > this.api.config().max_upload_bytes) {
      this.uploadError.set("El archivo debe tener contenido y no superar el límite de tamaño");
      return;
    }
    this.file.set(file);
  }
  async upload(analyze = false) {
    const file = this.file();
    if (this.uploading() || (this.inputMode === "file" ? !file : !this.clinicalText.trim())) return;
    this.uploading.set(true);
    this.uploadError.set("");
    try {
      const country = this.api.country();
      const text = this.clinicalText;
      const send = this.inputMode === "text"
        ? (allow: boolean) => this.api.uploadText(text, "MANUAL", country, allow)
        : (allow: boolean) => this.api.upload(file!, country, allow);
      const doc = await send(false).catch(async error => {
        if (!(error instanceof ApiError) || error.detail !== "DOCUMENT_EXACT_DUPLICATE") throw error;
        const confirmed = await confirmAction(
          "Ya existe un original idéntico",
          "Si corresponde a un nuevo expediente, puedes guardar otra copia",
          "Guardar otra copia",
        );
        return confirmed ? send(true) : null;
      });
      if (!doc) return;
      if (analyze) {
        try { await this.api.enqueue(doc.document_id); }
        catch { await this.router.navigate(["/documents", doc.document_id]); return; }
      }
      await this.router.navigate(["/documents", doc.document_id]);
    } catch (e) {
      const saved =
        e instanceof ApiError && typeof e.detail === "object" && e.detail !== null
          ? (e.detail as { document_id?: string }).document_id
          : null;
      if (saved) {
        await this.router.navigate(["/documents", saved]);
        return;
      }
      this.uploadError.set((e as Error).message);
      await this.load();
    } finally {
      this.uploading.set(false);
    }
  }
  page(direction: number) {
    this.offset.update((n) => Math.max(0, n + direction * 20));
    void this.load();
  }
  size(bytes: number | null) {
    return bytes == null
      ? "—"
      : bytes < 1024
        ? bytes + " B"
        : bytes < 1048576
          ? (bytes / 1024).toFixed(0) + " KB"
          : (bytes / 1048576).toFixed(1) + " MB";
  }
}
