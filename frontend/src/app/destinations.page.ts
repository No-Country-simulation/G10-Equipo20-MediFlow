import { Pager } from "./pager";
import { Icon } from "./icon";
import { confirmAction } from "./confirm";
import { Component, inject, OnInit, signal } from "@angular/core";
import { FormsModule } from "@angular/forms";
import { RouterLink } from "@angular/router";
import { Api } from "./api";
import { Destination, DestinationInput, RoutingRule, RoutingRuleInput, label } from "./models";

@Component({
  selector: "app-destinations",
  imports: [Pager, FormsModule, RouterLink, Icon],
  template: `
    <div class="page-heading"><div><h1>Destinos de triaje</h1>

    </div></div>
    @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    @if (message()) { <p class="notice" role="status">{{ message() }}</p> }
    <section class="panel catalog-panel">
      <div class="panel-heading"><div><h2>Destinos</h2><p class="muted">El código es estable; los destinos con reglas o historial se desactivan después de reasignar sus reglas</p></div></div>
      <form class="catalog-form" (ngSubmit)="createDestination()">
        <input name="code" [(ngModel)]="draft.code" placeholder="CÓDIGO_NUEVO" required pattern="[A-Z][A-Z0-9_]{2,59}" aria-label="Código del destino" />
        <input name="name" [(ngModel)]="draft.name" placeholder="Nombre del destino" required aria-label="Nombre del destino" />
        <select name="kind" [(ngModel)]="draft.kind" aria-label="Tipo de destino">
          <option value="DEPARTMENT">Departamento</option><option value="QUEUE">Cola</option><option value="SYSTEM">Sistema</option>
        </select>
        <button class="primary" [disabled]="busy()">Crear destino</button>
      </form>
      <div class="table-scroll"><table><thead><tr><th>Destino</th><th>Tipo</th><th>Estado</th><th>Acciones</th></tr></thead><tbody>
        @for (item of pgdestinations.slice(destinations()); track item.code) {
          <tr><td>
            <strong>{{ item.name }}</strong>
            <small class="catalog-code">{{ item.code }}</small></td>
            <td>{{ kindLabel(item.kind) }}</td><td>{{ item.active ? "Activo" : "Inactivo" }}</td>
            <td><div class="catalog-actions">
                <a class="secondary" [routerLink]="['/destinations', item.code, 'documents']" title="Abrir bandeja" aria-label="Abrir bandeja"><app-icon name="inbox" /></a>
                <a class="secondary" [routerLink]="['/destinations', item.code, 'edit']" title="Editar" aria-label="Editar"><app-icon name="pen" /></a>
                <button class="secondary" [disabled]="busy() || item.code === 'COLA_URGENCIAS_MEDICAS'" (click)="toggle(item)" [title]="item.active ? 'Desactivar' : 'Activar'" [attr.aria-label]="item.active ? 'Desactivar' : 'Activar'"><app-icon [name]="item.active ? 'ban' : 'check'" /></button>
                <button class="danger" aria-label="Eliminar" title="Eliminar" [disabled]="busy() || item.code === 'COLA_URGENCIAS_MEDICAS'" (click)="deleteDestination(item)"><app-icon name="trash-bin" /></button></div>
              </td></tr>
        }
      </tbody></table></div><app-pager #pgdestinations [total]="destinations().length" />
    </section>
    <section class="panel catalog-panel">
      <div class="panel-heading"><div><h2>Reglas de asignación</h2>
        <p class="muted">Una coincidencia de especialidad prevalece sobre «Cualquiera». La prioridad urgente explícita siempre va a Urgencias Médicas</p></div></div>
      <form class="catalog-form" (ngSubmit)="createRule()">
        <select name="document_type" [(ngModel)]="ruleDraft.document_type" aria-label="Tipo documental">
          @for (type of types; track type) { <option [value]="type">{{ label(type) }}</option> }
        </select>
        <select name="specialty" [(ngModel)]="ruleDraft.specialty" aria-label="Especialidad">
          <option value="ANY">Cualquiera</option>
          @for (specialty of specialties; track specialty) { <option [value]="specialty">{{ label(specialty) }}</option> }
        </select>
        <select name="destination_code" [(ngModel)]="ruleDraft.destination_code" aria-label="Destino" required>
          <option value="">Selecciona un destino</option>
          @for (item of destinations(); track item.code) { @if (item.active) { <option [value]="item.code">{{ item.name }}</option> } }
        </select>
        <button class="primary" [disabled]="busy()">Crear regla</button>
      </form>
      <div class="table-scroll"><table><thead><tr><th>Documento</th><th>Especialidad</th><th>Destino</th><th>Acciones</th></tr></thead><tbody>
        @for (rule of pgrules.slice(rules()); track rule.id) {
          <tr><td>{{ label(rule.document_type) }}</td><td>{{ rule.specialty === 'ANY' ? 'Cualquiera' : label(rule.specialty) }}</td>
            <td><select [ngModel]="rule.destination_code" [name]="'rule-' + rule.id" [attr.aria-label]="'Destino para ' + label(rule.document_type)" [disabled]="busy()" (ngModelChange)="changeRule(rule, $event)">
              @for (item of destinations(); track item.code) { @if (item.active || item.code === rule.destination_code) { <option [value]="item.code">{{ item.name }}</option> } }
            </select></td>
            <td><div class="catalog-actions"><button class="secondary" [disabled]="busy()" (click)="toggleRule(rule)" [title]="rule.active ? 'Desactivar' : 'Activar'" [attr.aria-label]="rule.active ? 'Desactivar' : 'Activar'"><app-icon [name]="rule.active ? 'ban' : 'check'" /></button>
              <button class="danger" aria-label="Eliminar" title="Eliminar" [disabled]="busy()" (click)="deleteRule(rule)"><app-icon name="trash-bin" /></button></div></td></tr>
        }
      </tbody></table></div><app-pager #pgrules [total]="rules().length" />
    </section>
  `,
})
export class DestinationsPage implements OnInit {
  api = inject(Api);
  destinations = signal<Destination[]>([]);
  rules = signal<RoutingRule[]>([]);
  busy = signal(false);
  error = signal("");
  message = signal("");
  get types() { return this.api.catalog().types.map(item => item.code).filter(code => !["OTHER", "UNKNOWN"].includes(code)); }
  get specialties() { return this.api.catalog().specialties.map(item => item.code).filter(code => !["OTHER", "UNKNOWN"].includes(code)); }
  label = label;
  draft: DestinationInput = { code: "", name: "", kind: "DEPARTMENT" };
  ruleDraft: RoutingRuleInput = { document_type: "ECHOCARDIOGRAM_REPORT", specialty: "ANY", destination_code: "", active: true };
  ngOnInit() { void this.load(); }
  async load() {
    try {
      const [destinations, rules] = await Promise.all([this.api.destinations(), this.api.rules()]);
      this.destinations.set(destinations); this.rules.set(rules);
    } catch (error) { this.error.set((error as Error).message); }
  }
  kindLabel(kind: string) { return { DEPARTMENT: "Departamento", QUEUE: "Cola", SYSTEM: "Sistema" }[kind] || kind; }
  async run(action: () => Promise<unknown>) {
    this.busy.set(true); this.error.set(""); this.message.set("");
    try { await action(); await this.load(); this.message.set("Cambios guardados"); }
    catch (error) { this.error.set((error as Error).message); }
    finally { this.busy.set(false); }
  }
  createDestination() {
    const payload = { ...this.draft, code: this.draft.code.trim().toUpperCase(), name: this.draft.name.trim() };
    void this.run(async () => { await this.api.createDestination(payload); this.draft = { code: "", name: "", kind: "DEPARTMENT" }; });
  }
  toggle(item: Destination) { void this.run(() => this.api.updateDestination(item.code, { active: !item.active })); }
  async deleteDestination(item: Destination) {
    if (await confirmAction("Eliminar destino", `Se retirará «${item.name}» del catálogo`, "Eliminar destino", true)) void this.run(() => this.api.deleteDestination(item.code));
  }
  createRule() { void this.run(() => this.api.createRule({ ...this.ruleDraft })); }
  changeRule(rule: RoutingRule, destination_code: string) {
    void this.run(() => this.api.updateRule(rule.id, { destination_code }));
  }
  toggleRule(rule: RoutingRule) { void this.run(() => this.api.updateRule(rule.id, { active: !rule.active })); }
  async deleteRule(rule: RoutingRule) {
    if (await confirmAction("Eliminar regla", `Se retirará la regla de enrutamiento para ${this.label(rule.document_type)}`, "Eliminar regla", true)) void this.run(() => this.api.deleteRule(rule.id));
  }
}
