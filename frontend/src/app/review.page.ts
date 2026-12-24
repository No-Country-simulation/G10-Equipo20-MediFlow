import { Icon } from "./icon";
import { Pager } from "./pager";
import { FormsModule } from "@angular/forms";
import { Component, effect, inject, signal, untracked } from "@angular/core";
import { RouterLink } from "@angular/router";
import { DatePipe } from "@angular/common";
import { Api } from "./api";
import { DocumentRecord, Result, label } from "./models";

@Component({
  selector: "app-review-queue", imports: [Icon, Pager, RouterLink, DatePipe, FormsModule],
  template: `
    <div class="page-heading"><div><h1>Revisión documental</h1>
      </div><button class="secondary" (click)="load()" [disabled]="loading()">Actualizar</button></div>
    @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    <section class="panel"><div class="panel-heading"><h2>Pendientes</h2></div>
      <form class="filters triage-filters" (ngSubmit)="filter()">
        <label>Buscar caso<input name="q" [(ngModel)]="search" placeholder="Archivo, paciente o identificación" /></label>
        <label>Prioridad<select name="priority" [(ngModel)]="priority">
          <option value="">Todas</option>
          @for (level of priorities; track level) { <option [value]="level">{{ label(level) }}</option> }
        </select></label>
        <button type="submit" class="secondary" [disabled]="loading()">Aplicar filtros</button>
      </form>
      @if (loading()) { <div class="empty" role="status">Cargando casos…</div> }
      @else if (!items().length) { <div class="empty"><h3>No hay casos pendientes</h3><p>No hay casos que coincidan con la búsqueda y la prioridad seleccionadas</p></div> }
      @else { <div class="table-scroll"><table><thead><tr><th>Documento</th><th>Prioridad</th><th>Motivos de revisión</th><th>Asignación</th><th>Recibido</th><th></th></tr></thead><tbody>
        @for (doc of items(); track doc.document_id) {
          <tr><td><a [routerLink]="['/review', doc.document_id]" [queryParams]="{offset: offset(), q: appliedSearch, priority: appliedPriority}"><strong>{{ doc.original_filename }}</strong></a>
            <small class="catalog-code">{{ label(results()[doc.document_id]?.classification?.document_type || 'UNKNOWN') }}</small></td>
            <td><span class="badge" [attr.data-priority]="doc.priority">{{ label(doc.priority || 'UNASSESSED') }}</span></td>
            <td><ul class="review-reasons">@for (issue of reasons(doc.document_id); track $index) { <li>{{ label(issue, results()[doc.document_id]?.extraction?.fields) }}</li> }</ul></td>
            <td>{{ doc.review_assignee === accountId() ? "Tu revisión" : doc.review_assignee ? "Asignado" : "Disponible" }}</td>
            <td>{{ doc.received_at | date:'dd/MM/yyyy, HH:mm':'-0500' }}</td>
            <td><a class="secondary" [routerLink]="['/review', doc.document_id]" [queryParams]="{offset: offset(), q: appliedSearch, priority: appliedPriority}" title="Revisar" aria-label="Revisar"><app-icon name="clipboard-check" /></a></td></tr>
        }
      </tbody></table></div> }
      <app-pager [total]="total()" [offset]="offset()" [busy]="loading()" (move)="page($event)" />
    </section>
  `,
})
export class ReviewPage {
  api = inject(Api); items = signal<DocumentRecord[]>([]); results = signal<Record<string, Result | null>>({});
  total = signal(0); offset = signal(0); loading = signal(false); error = signal(""); label = label;
  search = "";
  priority = "";
  appliedSearch = "";
  appliedPriority = "";
  priorities = ["CRITICAL", "URGENT", "AMBIGUOUS", "ROUTINE", "UNASSESSED"];
  private sequence = 0;
  constructor() { effect(() => { this.api.country(); untracked(() => { this.offset.set(0); void this.load(); }); }); }
  accountId() { return String(this.api.account()?.id); }
  reasons(id: string) { const r = this.results()[id]; return r?.validation?.issues.length ? r.validation.issues : [r?.error_code || "Revisar el original y la extracción"]; }
  async load() {
    const seq = ++this.sequence; this.loading.set(true); this.error.set("");
    try {
      const data = await this.api.list("EN_REVISION_HUMANA", this.appliedSearch, this.offset(), "", this.appliedPriority);
      const results = await Promise.all(data.items.map(async doc => [doc.document_id, await this.api.result(doc.document_id).catch(() => null)] as const));
      if (seq === this.sequence) { this.items.set(data.items); this.total.set(data.total); this.results.set(Object.fromEntries(results)); }
    } catch (e) { if (seq === this.sequence) { this.items.set([]); this.error.set((e as Error).message); } }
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
