import { Pager } from "./pager";
import { FormsModule } from "@angular/forms";
import { Component, effect, inject, signal, untracked } from "@angular/core";
import { ActivatedRoute, RouterLink } from "@angular/router";
import { DatePipe } from "@angular/common";
import { Api } from "./api";
import { Destination, DocumentRecord, label } from "./models";

@Component({
  selector: "app-inboxes",
  imports: [Pager, RouterLink, DatePipe, FormsModule],
  template: `
    <div class="page-heading"><div><h1>Bandejas de triaje</h1>

    </div></div>
    @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    <div class="triage-workspace">
    <section class="panel triage-queues" aria-label="Colas de triaje">
      <div class="panel-heading"><h2>Colas y destinos</h2></div>
      <div class="inbox-links">
        @for (item of destinations(); track item.code) {
          <a [routerLink]="['/destinations', item.code, 'documents']" [class.active]="item.code === code()" [attr.aria-current]="item.code === code() ? 'page' : null">
            {{ item.name }}
          </a>
        }
      </div>
    </section>
    @if (code()) {
      <section class="panel catalog-panel">
        <div class="panel-heading"><div><h2>{{ destinationName() }}</h2>
          <p class="muted">{{ code() === "REVISION_HUMANA" ? "Documentos pendientes de validación humana, sin asignación clínica definitiva" : "Documentos entregados a esta bandeja local" }}</p></div>
          @if (api.config().slack_enabled) { <p class="muted">{{ slackConfigured() ? "Slack configurado" : "Slack sin configurar" }}</p> }
          @if (api.can('DESTINATIONS_MANAGE')) { <a class="secondary" [routerLink]="['/destinations', code(), 'edit']">Configurar destino</a> }
        </div>
        <form class="filters triage-filters" (ngSubmit)="filter()">
          <label>Buscar documento<input name="q" [(ngModel)]="search" placeholder="Archivo, paciente o identificación" /></label>
          <label>Prioridad<select name="priority" [(ngModel)]="priority">
            <option value="">Todas</option>
            @for (level of priorities; track level) { <option [value]="level">{{ label(level) }}</option> }
          </select></label>
          <button type="submit" class="secondary" [disabled]="loading()">Aplicar filtros</button>
        </form>
        @if (loading()) { <p class="muted" role="status">Cargando documentos…</p> }
        @else if (!documents().length) { <p class="muted">No hay documentos para este destino y país</p> }
        @else { <div class="table-scroll"><table><thead><tr><th>Documento</th><th>Estado</th><th>Prioridad</th><th>Recibido</th></tr></thead><tbody>
          @for (doc of documents(); track doc.document_id) {
            <tr><td><a [routerLink]="['/documents', doc.document_id]">{{ doc.original_filename }}</a></td>
              <td>{{ label(doc.status) }}</td><td><span class="badge" [attr.data-priority]="doc.priority">{{ label(doc.priority || "UNASSESSED") }}</span></td><td>{{ doc.received_at | date:'dd/MM/yyyy, HH:mm' }}</td></tr>
          }
        </tbody></table></div> }
        <app-pager [total]="total()" [offset]="offset()" [busy]="loading()" (move)="page($event)" />
      </section>
    } @else {
      <section class="panel empty"><h2>Selecciona una cola</h2><p>Consulta los documentos de una bandeja para ver su prioridad y estado</p></section>
    }
    </div>
  `,
})
export class InboxesPage {
  api = inject(Api);
  route = inject(ActivatedRoute);
  destinations = signal<Destination[]>([]);
  documents = signal<DocumentRecord[]>([]);
  code = signal("");
  total = signal(0);
  offset = signal(0);
  loading = signal(false);
  error = signal("");
  label = label;
  search = "";
  priority = "";
  appliedSearch = "";
  appliedPriority = "";
  priorities = ["CRITICAL", "URGENT", "AMBIGUOUS", "ROUTINE", "UNASSESSED"];
  private sequence = 0;
  constructor() {
    this.route.paramMap.subscribe(params => { this.code.set(params.get("code") || ""); this.offset.set(0); this.search = this.appliedSearch = ""; this.priority = this.appliedPriority = ""; });
    effect(() => { this.api.country(); this.code(); untracked(() => void this.load()); });
    void this.api.destinations().then(items => this.destinations.set(items)).catch(e => this.error.set(e.message));
  }
  slackConfigured() { return !!this.destinations().find(item => item.code === this.code())?.slack_configured; }
  destinationName() { return this.destinations().find(item => item.code === this.code())?.name || this.code(); }
  async load() {
    const seq = ++this.sequence;
    if (!this.code()) { this.documents.set([]); this.loading.set(false); return; }
    this.loading.set(true); this.error.set("");
    try {
      const result = await this.api.list("", this.appliedSearch, this.offset(), this.code(), this.appliedPriority);
      if (seq === this.sequence) { this.documents.set(result.items); this.total.set(result.total); }
    } catch (e) { if (seq === this.sequence) this.error.set((e as Error).message); }
    finally { if (seq === this.sequence) this.loading.set(false); }
  }
  filter() {
    this.appliedSearch = this.search;
    this.appliedPriority = this.priority;
    this.offset.set(0);
    void this.load();
  }
  page(direction: number) { this.offset.update(n => Math.max(0, n + direction * 20)); void this.load(); }
}
