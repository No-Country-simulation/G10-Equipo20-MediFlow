import { Component, input, output, HostListener, inject, OnInit, signal } from "@angular/core";
import { NavigationEnd, Router, RouterLink, RouterOutlet } from "@angular/router";
import { toSignal } from "@angular/core/rxjs-interop";
import { filter, map } from "rxjs";
import { Api } from "./api";
import { Icon } from "./icon";

@Component({
  selector: "app-admin-shell",
  imports: [RouterLink, RouterOutlet, Icon],
  template: `
    <div class="shell" [class.menu-open]="menuOpen()" [class.sidebar-collapsed]="collapsed()">
      <a href="#workspace-content" class="skip-link" [attr.tabindex]="menuOpen() ? -1 : null">Saltar al contenido</a>
      @if (menuOpen()) {
        <button class="menu-overlay" tabindex="-1" aria-label="Cerrar menú" (click)="closeMenu(mobileToggle)"></button>
      }
      <aside class="sidebar" id="workspace-navigation">
        <div class="sidebar-header">
          <a [routerLink]="guest() ? '/invitado' : '/home'" class="brand" (click)="navigateFromMenu()">MediFlow</a>
          <button type="button" class="sidebar-close" aria-label="Cerrar menú" (click)="closeMenu(mobileToggle)">
            <app-icon name="close" />
          </button>
        </div>
        <nav aria-label="Navegación principal">
          @for (group of groups; track group.label) {
            <div class="nav-group">
              @for (entry of group.entries; track entry.path) {
                @if (guest() ? allowed.includes(entry.path) : entry.permission === 'SUPERADMIN' ? api.account()?.role === 'SUPERADMIN' : api.can(entry.permission)) {
                  <a [routerLink]="guest() ? '/invitado' : entry.path" [queryParams]="guest() ? {vista:entry.path} : null" [class.active]="isActive(entry.path)" [attr.aria-current]="isActive(entry.path) ? 'page' : null"
                    class="nav-item" [attr.aria-label]="entry.label" [attr.title]="collapsed() ? entry.label : null"
                    (click)="navigateFromMenu()">
                    <app-icon [name]="entry.icon" /><span>{{ entry.label }}</span>
                  </a>
                }
              }
            </div>
          }
        </nav>
        <div class="account">
          <div>{{ guest() ? 'Invitado' : api.account()?.name || 'Mi cuenta' }}<small>{{ guest() ? 'Solo lectura' : api.account()?.role === 'SUPERADMIN' ? 'Superadministración' : 'Equipo operativo' }}</small></div>
        </div>
        <button class="signout" type="button" aria-label="Cerrar sesión" title="Cerrar sesión" (click)="logout()">
          <app-icon name="logout" /><span>Cerrar sesión</span>
        </button>
      </aside>
      <div class="workspace" [inert]="menuOpen()">
        <header class="topbar">
          <div class="workspace-toolbar">
            <button #mobileToggle class="menu-toggle secondary" title="Abrir navegación" type="button" aria-label="Abrir menú"
              aria-controls="workspace-navigation" [attr.aria-expanded]="menuOpen()" (click)="openMenu()"><app-icon name="bars" /></button>
            <button class="sidebar-toggle secondary" [title]="collapsed() ? 'Expandir navegación' : 'Contraer navegación'" type="button" [attr.aria-label]="collapsed() ? 'Expandir navegación' : 'Contraer navegación'"
              aria-controls="workspace-navigation" [attr.aria-expanded]="!collapsed()" (click)="collapsed.update(toggle)"><app-icon name="bars" /></button>
            <span class="workspace-name">Gestión documental</span>
          </div>
          @if (guest()) { <strong class="visit-time" role="timer">Visita {{ clock() }}</strong> } @else { <label class="locale">País
            <select aria-label="País de trabajo" [value]="api.country()" (change)="changeCountry($event)">
              @for (country of api.countries(); track country.code) {
                <option [value]="country.code" [selected]="country.code === api.country()">{{ country.name }}</option>
              }
            </select>
          </label> }
        </header>
        <main id="workspace-content" tabindex="-1">@if (guest()) { <ng-content /> } @else { <router-outlet /> }</main>
      </div>
    </div>
  `,
})
export class App implements OnInit {
  guest = input(false);
  clock = input("");
  section = input("");
  leave = output<void>();
  allowed = ["/home", "/documents", "/inboxes"];
  api = inject(Api);
  router = inject(Router);
  routePath = toSignal(this.router.events.pipe(
    filter(event => event instanceof NavigationEnd),
    map(event => event.urlAfterRedirects.split(/[?#]/)[0]),
  ), { initialValue: this.router.url.split(/[?#]/)[0] });
  menuOpen = signal(false);
  collapsed = signal(false);
  toggle = (value: boolean) => !value;
  groups = [
    { label: "Operación", entries: [
      { path: "/home", label: "Inicio", icon: "home", permission: "DOCUMENTS_READ" },
      { path: "/documents", label: "Documentos", icon: "file-lines", permission: "DOCUMENTS_READ" },
      { path: "/review", label: "Revisión humana", icon: "clipboard-check", permission: "DOCUMENTS_READ" },
      { path: "/inboxes", label: "Bandejas", icon: "inbox", permission: "DOCUMENTS_READ" },
      { path: "/patients", label: "Pacientes", icon: "users", permission: "PATIENTS_READ" },
    ]},
    { label: "Administración", entries: [
      { path: "/destinations", label: "Destinos y reglas", icon: "grid", permission: "DESTINATIONS_MANAGE" },
      { path: "/configuration", label: "Variables de configuración", icon: "cog", permission: "SUPERADMIN" },
      { path: "/document-policies", label: "Reglas documentales", icon: "folder-open", permission: "SUPERADMIN" },
      { path: "/roles-permissions", label: "Roles y permisos", icon: "shield-check", permission: "SUPERADMIN" },
      { path: "/employees", label: "Empleados", icon: "users", permission: "SUPERADMIN" },
    ]},
  ];

  isActive(path: string) {
    if (this.guest()) return path === this.section();
    const current = this.routePath();
    if (/^\/destinations\/[^/]+\/documents$/.test(current)) return path === "/inboxes";
    return current === path || current.startsWith(path + "/");
  }

  ngOnInit() { if (!this.guest()) void this.api.configure().catch(() => {}); }
  changeCountry(event: Event) { this.api.selectCountry((event.target as HTMLSelectElement).value); }
  openMenu() {
    this.menuOpen.set(true);
    requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(".sidebar-close")?.focus());
  }
  closeMenu(trigger?: HTMLButtonElement) {
    this.menuOpen.set(false);
    requestAnimationFrame(() => (trigger ?? document.querySelector<HTMLButtonElement>(".menu-toggle"))?.focus());
  }
  navigateFromMenu() {
    if (!this.menuOpen()) return;
    this.menuOpen.set(false);
    requestAnimationFrame(() => document.getElementById("workspace-content")?.focus());
  }
  @HostListener("window:resize")
  onResize() {
    if (this.menuOpen() && window.matchMedia("(min-width: 851px)").matches) this.menuOpen.set(false);
  }
  @HostListener("document:keydown.escape")
  onEscape() { if (this.menuOpen()) this.closeMenu(); }
  async logout() {
    if (this.guest()) return this.leave.emit();
    await this.api.logout();
    this.menuOpen.set(false);
    this.api.account.set(null);
    await this.router.navigateByUrl("/administradores");
  }
}
