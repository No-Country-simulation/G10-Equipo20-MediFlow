import { DetailPage } from "./detail.page";
import { HomePage } from "./home.page";
import { label, STATUSES } from "./models";
import { Icon } from "./icon";
import { Component, inject, signal, OnDestroy, OnInit } from "@angular/core";
import { Pager } from "./pager";
import { App } from "./app";
import { FormsModule } from "@angular/forms";
import { toSignal } from "@angular/core/rxjs-interop";
import { ActivatedRoute, Router, RouterLink } from "@angular/router";
import { DatePipe } from "@angular/common";
import { Api, ApiError } from "./api";


interface Sample {
  document_id: string;
  original_filename: string;
  description: string;
  status: string;
  received_at: string;
}

@Component({
  selector: "app-guest",
  imports: [HomePage, DetailPage, Icon, RouterLink, DatePipe, App, FormsModule, Pager],
  template: `
    @if (!active()) {
      <div class="auth-layout"><main class="auth-main">
        <section class="auth-card">
          <div class="login-brand">MediFlow</div>
          <h1>Acceso de invitado</h1>
          <p>Explora el panel, los documentos de ejemplo y sus resultados durante 15 minutos</p>
          <p>La visita es de solo lectura. No permite subir archivos, editar datos ni acceder a expedientes reales</p>
          <p>Guardamos un identificador anónimo en este navegador y las horas de acceso y salida. {{ local() ? 'En local puedes volver a entrar sin esperar' : 'Podrás volver 48 horas después del periodo de visita' }}</p>
          @if (message()) { <p role="status">{{ message() }}</p> }
          <button class="auth-submit" [disabled]="busy()" (click)="start()">Entrar como invitado</button>
          <nav class="login-links"><a routerLink="/login">Volver al acceso</a></nav>
        </section>
      </main></div>
    } @else {
      <app-admin-shell [guest]="true" [clock]="clock()" [section]="section()" (leave)="exit()">
        @if (original(); as item) {
          <app-detail [guestId]="item.document_id" />
        } @else if (section() === '/home') {
          <app-home [guest]="true" (guide)="guide()" />
        } @else {
          <header class="page-heading">
            <h1>{{ section() === '/documents' ? 'Documentos' : 'Bandejas' }}</h1>
            <button class="secondary" (click)="guide()">Guía de visita</button>
          </header>
          <section class="panel">
            @if (section() === '/inboxes') {
              <nav class="area-links" aria-label="Áreas de ejemplo">
                <a class="secondary" routerLink="/invitado" [attr.aria-current]="!area() ? 'page' : null" [queryParams]="{vista:'/inboxes'}">Todas</a>
                @for (name of areas(); track name) {
                  <a class="secondary" routerLink="/invitado" [attr.aria-current]="area() === name ? 'page' : null" [queryParams]="{vista:'/inboxes',area:name}">{{ name }}</a>
                }
              </nav>
            } @else if (section() === '/documents') {
              <div class="guest-filters">
                <label>Buscar documento<input type="search" [(ngModel)]="search" (ngModelChange)="visitPages.reset()" /></label>
                <label>Área<select [ngModel]="area() || ''" (ngModelChange)="filterBy('area',$event); visitPages.reset()">
                  <option value="">Todas las áreas</option>
                  @for (name of areas(); track name) { <option [value]="name">{{ name }}</option> }
                </select></label>
                <label>Estado<select [ngModel]="status() || ''" (ngModelChange)="filterBy('estado',$event); visitPages.reset()">
                  <option value="">Todos los estados</option>
                  @for (state of states; track state) { <option [value]="state">{{ label(state) }}</option> }
                </select></label>
              </div>
            }
            <div class="table-scroll"><table><thead><tr><th>Documento</th><th>Área</th><th>Estado</th><th>Recepción</th><th>Acciones</th></tr></thead>
              <tbody>@for (item of visitPages.slice(filtered()); track item.document_id) {
                <tr><td>{{ item.original_filename }}</td><td>{{ department(item) }}</td><td><span class="badge" [attr.data-state]="item.status">{{ label(item.status) }}</span></td><td>{{ item.received_at | date:'dd/MM/yyyy, HH:mm':'-0500' }}</td>
                <td><a class="text-link" routerLink="/invitado" [queryParams]="{vista:section(),area:area(),estado:status(),id:item.document_id}" title="Abrir" aria-label="Abrir"><app-icon name="eye" /></a></td></tr>
              } @empty { <tr><td colspan="5">Sin documentos para esta búsqueda</td></tr> }</tbody>
            </table></div>
            <app-pager #visitPages [total]="filtered().length" />
          </section>
        }
      </app-admin-shell>
    }
  `,
})
export class GuestPage implements OnInit, OnDestroy {
  router = inject(Router);
  params = toSignal(inject(ActivatedRoute).queryParamMap);
  search = "";
  section() {
    const view = this.params()?.get("vista");
    return view === "/documents" || view === "/inboxes" ? view : "/home";
  }
  label = label;
  states = STATUSES;
  filterBy(key: 'area' | 'estado', value: string) {
    void this.router.navigate([], {queryParamsHandling: "merge", queryParams: {[key]: value || null}, replaceUrl: true});
  }
  areas() { return [...new Set(this.items().map(i => this.department(i)))]; }
  area() { return this.params()?.get("area"); }
  department(item: Sample) { return item.description.split(" / ")[0]; }
  original() { return this.items().find(i => i.document_id === this.params()?.get("id")); }
  status() { return this.params()?.get("estado"); }
  filtered() {
    return this.items().filter(i => this.section() === "/documents"
      ? (!this.area() || this.area() === this.department(i)) && (!this.status() || i.status === this.status()) && (i.original_filename + " " + i.description + " " + label(i.status)).toLowerCase().includes(this.search.trim().toLowerCase())
      : this.section() !== "/inboxes" || !this.area() || this.area() === this.department(i));
  }
  async inform(titleText: string, text: string) {
    const { default: Swal } = await import("sweetalert2");
    await Swal.fire({titleText, text, confirmButtonText:"Entendido", buttonsStyling:false, customClass:{confirmButton:"primary"}});
  }
  guide() {
    return this.inform("Guía de visita", "Tienes 15 minutos de solo lectura. En Documentos busca un ejemplo y pulsa el icono del ojo para ver el original, el análisis y su historial. En Bandejas selecciona un área. Solo verás datos ficticios. " + (this.local() ? "En local puedes volver a entrar sin esperar" : "Podrás volver 48 horas después del periodo de visita"));
  }
  api = inject(Api);
  busy = signal(true);
  local = signal(false);
  active = signal(false);
  items = signal<Sample[]>([]);

  message = signal("");

  clock = signal("");
  private timer?: ReturnType<typeof setInterval>;
  private closed = false;
  private readonly onResume = () => {
    if (this.active() && document.visibilityState === "visible") void this.load(false);
  };

  async ngOnInit() {
    document.addEventListener("visibilitychange", this.onResume);
    const policy = await this.api.request<{immediate_reentry: boolean}>("/guest/policy").catch(() => null);
    this.local.set(!!policy?.immediate_reentry);
    await this.load(false);
  }
  async start() {
    this.busy.set(true);
    await this.load(true);
  }
  private async load(start: boolean) {
    try {
      if (start) await this.api.write("/guest/start", "POST");
      const data = await this.api.request<{seconds: number; items: Sample[]}>("/guest/documents");
      if (this.closed || (!start && !this.active() && !this.busy())) return;
      this.items.set(data.items.sort((a,b) => b.received_at.localeCompare(a.received_at)));
      this.active.set(true);
      const end = Date.now() + data.seconds * 1000;
      const tick = () => {
        const left = Math.ceil((end - Date.now()) / 1000);
        if (left <= 0) this.finish();
        else this.clock.set(Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0"));
      };
      clearInterval(this.timer);
      this.timer = setInterval(tick, 1000);
      tick();
      if (start && this.active()) void this.guide();
    } catch (error) {
      if (this.active()) {
        if (error instanceof ApiError && error.status === 401) this.finish();
        else void this.inform("Sin conexión", "No se pudo actualizar la visita. Vuelve a intentarlo");
        return;
      }
      if (error instanceof ApiError && error.status === 429) {
        const when = (error.detail as {retry_at: string}).retry_at;
        this.message.set("Próximo acceso disponible el " + new Date(when).toLocaleString("es"));
      } else if (start || !(error instanceof ApiError && error.status === 401)) {
        this.message.set("No se pudo iniciar la visita. Comprueba las cookies y vuelve a intentarlo");
      }
      if (start) void this.inform("Visita no disponible", this.message());
    } finally { this.busy.set(false); }
  }
  private finish(notify = true) {
    if (notify && !this.closed) { void this.router.navigateByUrl("/login", {replaceUrl:true}); void this.inform("Visita finalizada", this.local() ? "Puedes iniciar otra visita ahora" : "Podrás volver en 48 horas"); }
    clearInterval(this.timer);
    this.active.set(false);
    this.items.set([]);
    this.message.set("");
  }
  async exit() {
    this.finish(false);
    this.busy.set(true);
    try { await this.api.write("/guest/logout", "POST"); }
    catch { void this.inform("Cierre sin confirmar", "La sesión caducará automáticamente"); }
    finally { await this.router.navigateByUrl("/login", {replaceUrl:true}); }
  }
  ngOnDestroy() {
    document.removeEventListener("visibilitychange", this.onResume);
    this.closed = true;
    this.finish();
  }
}
