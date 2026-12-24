import { Component, input, output, effect, inject, signal, untracked } from "@angular/core";
import { RouterLink } from "@angular/router";
import { Icon } from "./icon";
import { Api } from "./api";
import { DocumentSummary, STATUSES, label } from "./models";

@Component({
  selector: "app-home", imports: [RouterLink, Icon],
  template: `
    <div class="page-heading"><div>
      <h1>Panel operativo</h1></div>
      @if (guest()) { <button class="secondary" (click)="guide.emit()">Guía de visita</button> }
      @else if (api.can('DOCUMENTS_UPLOAD')) { <a class="primary heading-action" routerLink="/documents" [queryParams]="{cargar: 1}"><app-icon name="upload" /> Cargar documento</a> }</div>
    @if (!api.config().slack_enabled) {
      <aside class="announcement" aria-label="Aviso de MediFlow">
        <app-icon name="badge-info" /><span>Proyecto personal - No comercial</span>
      </aside>
    }
    @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    @if (loading()) { <p class="muted" role="status">Actualizando indicadores…</p> }
    @if (summary(); as s) {
      <div class="metric-grid">
        <a class="metric-card" [routerLink]="guest() ? '/invitado' : '/documents'" [queryParams]="guest() ? {vista:'/documents'} : null"><span>Documentos recibidos</span><strong>{{ s.total }}</strong><small>En {{ countryName() }}</small></a>
        <a class="metric-card metric-review" [routerLink]="guest() ? '/invitado' : '/review'" [queryParams]="guest() ? {vista:'/documents',estado:'EN_REVISION_HUMANA'} : null"><span>Revisión humana</span><strong>{{ s.pending_review }}</strong><small>Casos pendientes de resolver</small></a>
        <a class="metric-card" [routerLink]="guest() ? '/invitado' : '/inboxes'" [queryParams]="guest() ? {vista:'/inboxes'} : null"><span>Entregados localmente</span><strong>{{ s.delivered_local }}</strong><small>Disponibles en sus bandejas</small></a>
        <div class="metric-card"><span>Prioridad alta confirmada</span><strong>{{ (s.by_priority['URGENT'] || 0) + (s.by_priority['CRITICAL'] || 0) }}</strong><small>Declarada o confirmada en revisión</small></div>
      </div>
      <div class="overview-grid">
        <section class="panel">
          <div class="panel-heading"><h2>Documentos por estado</h2></div>
          @if (s.by_status['VALIDADO']) {
            <a class="ready-link" [routerLink]="guest() ? '/invitado' : '/documents'"
              [queryParams]="guest() ? {vista:'/documents',estado:'VALIDADO'} : {estado:'VALIDADO'}">
              <span>Ver documentos validados</span><app-icon name="folder-open" />
            </a>
          }
          <div class="status-distribution">
            @for (state of statuses; track state) {
              @if (s.by_status[state]) {
                <div class="distribution-row"><span>{{ label(state) }}</span>
                  <div aria-hidden="true" class="distribution-track"><div [style.width.%]="s.by_status[state] / s.total * 100"></div></div>
                  <strong>{{ s.by_status[state] }}</strong>
                </div>
              }
            }
            @if (!s.total) { <span>Sin documentos en este país</span> }
          </div>
        </section>
        <section class="panel">
          <div class="panel-heading"><h2>Prioridad documental</h2></div>
          <div class="status-distribution priority-chart">
            @for (level of priorities; track level) {
              <div class="distribution-row"><span>{{ label(level) }}</span>
                <div aria-hidden="true" class="distribution-track"><div [style.width.%]="s.total ? (s.by_priority[level] || 0) / s.total * 100 : 0"></div></div>
                <strong>{{ s.by_priority[level] || 0 }}</strong>
              </div>
            }
          </div>
        </section>
      </div>
      <div class="overview-grid secondary-overview">
        <section class="panel operations">
          <div class="panel-heading"><h2>Actividad y pendientes</h2></div>
          <dl>
            <div><dt>Recibidos hoy</dt><dd>{{ s.received_today }}</dd></div>
            <div><dt>Análisis en cola o en curso</dt><dd>{{ s.active_jobs }}</dd></div>
            <div><dt>Espera más larga en revisión</dt><dd>{{ age(s.oldest_review_minutes) }}</dd></div>
            <div><dt>Documentos con fallo técnico</dt><dd>{{ s.by_status['FALLO_TECNICO'] || 0 }}</dd></div>
          </dl>
          <a class="workflow-link" [routerLink]="guest() ? '/invitado' : '/review'" [queryParams]="guest() ? {vista:'/documents',estado:'EN_REVISION_HUMANA'} : null">Ver documentos en revisión</a>
        </section>
        <section class="panel">
          <div class="panel-heading"><h2>Formatos recibidos</h2></div>
          <div class="status-distribution format-chart">
            @for (kind of formats; track kind) {
              @if (s.by_format?.[kind]; as count) {
                <div class="distribution-row"><span>{{ formatLabel(kind) }}</span>
                  <div aria-hidden="true" class="distribution-track"><div [style.width.%]="count / s.total * 100"></div></div>
                  <strong>{{ count }}</strong>
                </div>
              }
            }
            @if (!s.total) { <span>Sin archivos recibidos</span> }
          </div>
        </section>
      </div>
      @if (!guest() && !s.total) { <section class="empty"><h2>Empieza con tu primer documento</h2><p>No hay documentos en {{ countryName() }}. Carga un PDF o imagen para iniciar el flujo</p></section> }
    }
  `,
})
export class HomePage {
  guest = input(false);
  guide = output<void>();
  formats = ["pdf", "png", "jpeg", "text", "unknown"];
  formatLabel(key: string) { return key === "text" ? "Texto" : key === "unknown" ? "Otro" : key.toUpperCase(); }
  api = inject(Api);
  summary = signal<DocumentSummary | null>(null);
  loading = signal(false); error = signal("");
  statuses = STATUSES; priorities = ["ROUTINE", "URGENT", "CRITICAL", "AMBIGUOUS", "UNASSESSED"]; label = label;
  private sequence = 0;
  constructor() { effect(() => { this.api.country(); untracked(() => void this.load()); }); }
  age(minutes: number | null) {
    if (minutes === null) return "Sin pendientes";
    if (minutes < 60) return minutes + " min";
    return Math.floor(minutes / 60) + " h " + minutes % 60 + " min";
  }
  countryName() { if (this.guest()) return this.summary()?.country === "CO" ? "Colombia" : this.summary()?.country; return this.api.countries().find(item => item.code === this.api.country())?.name || this.api.country(); }
  async load() {
    const seq = ++this.sequence; this.loading.set(true); this.error.set(""); this.summary.set(null);
    try { const data = await (this.guest() ? this.api.request<DocumentSummary>("/guest/summary") : this.api.summary()); if (seq === this.sequence) this.summary.set(data); }
    catch (e) { if (seq === this.sequence) this.error.set((e as Error).message); }
    finally { if (seq === this.sequence) this.loading.set(false); }
  }
}
