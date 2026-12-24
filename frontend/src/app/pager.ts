import { Component, computed, input, output, signal } from "@angular/core";
import { Icon } from "./icon";

@Component({
  selector: "app-pager",
  imports: [Icon],
  template: `
    @if (pages() > 1) {
      <nav class="page-controls" aria-label="Paginación">
        <button type="button" aria-label="Página anterior" title="Anterior" [disabled]="busy() || !current()" (click)="select(current()-1)"><app-icon name="angle-left" /></button>
        @for (n of visible(); track n) {
          <button type="button" [attr.aria-label]="'Página ' + (n+1)" [attr.aria-current]="n === current() ? 'page' : null"
            [disabled]="busy()" (click)="select(n)">{{ n+1 }}</button>
        }
        <button type="button" aria-label="Página siguiente" title="Siguiente" [disabled]="busy() || current()+1 >= pages()" (click)="select(current()+1)"><app-icon name="angle-right" /></button>
      </nav>
    }
  `
})
export class Pager {
  total = input.required<number>();
  offset = input<number>();
  busy = input(false);
  move = output<number>();
  private local = signal(0);
  size = computed(() => this.offset() === undefined ? 10 : 20);
  pages = computed(() => Math.ceil(this.total()/this.size()));
  current = computed(() => Math.max(0, Math.min(this.pages()-1, Math.floor((this.offset() ?? this.local()) / this.size()))));
  visible = computed(() => {
    const start = Math.max(0, Math.min(this.current()-2, this.pages()-5));
    return Array.from({length: Math.min(5,this.pages())}, (_,i) => start+i);
  });
  select(n: number) {
    if (n === this.current()) return;
    if (this.offset() === undefined) this.local.set(n*this.size());
    else this.move.emit(n-this.current());
  }
  reset() { this.local.set(0); }
  slice<T>(rows: T[]) {
    // The table renders before Angular binds total on the following pager.
    const last = Math.max(0, Math.ceil(rows.length / this.size()) - 1);
    const start = Math.min(this.local(), last * this.size());
    return rows.slice(start,start+this.size());
  }
}
