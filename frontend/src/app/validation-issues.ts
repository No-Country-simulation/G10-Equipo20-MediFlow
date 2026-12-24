import {Component, Input, Output, EventEmitter} from '@angular/core';
import {ValidationIssue, label} from './models';

@Component({
  selector: 'app-validation-issues',
  template: `
    <div class="validation-issues">
      @for (issue of issues; track $index) {
        <article class="validation-issue" [attr.data-category]="issue.category">
          <div class="issue-heading"><strong>{{ text(issue.title || label(issue.code, undefined, 'Revisa este dato')) }}</strong><span>{{ issue.category === 'WARNING' ? 'Revisar también' : 'Requiere corrección' }}</span></div>
          @if (issue.field) { <p class="issue-location">{{ issue.index != null ? 'Dato #' + (issue.index! + 1) + ', ' : '' }}{{ label(issue.field) }} @if (issue.entity_label) {, <strong>{{ issue.entity_label }}</strong> } @if (issue.evidence) {, {{ issue.evidence.page == null ? 'Texto recibido' : 'Página ' + issue.evidence.page }} }</p> }
          @if (issue.message) { <p>{{ text(issue.message) }}</p> }
          @if (issue.value != null) { <div class="issue-comparison"><div><span>Valor extraído</span><p>{{ issue.value }}</p></div><div><span>Cita del original</span><blockquote>{{ issue.evidence?.quote || 'No disponible' }}</blockquote></div></div> }
          @if (issue.suggestion) { <p class="issue-suggestion"><strong>Cómo resolverlo:</strong> {{ text(issue.suggestion) }}</p> }
          @if (editable && issue.index != null) { <button class="secondary" type="button" (click)="edit.emit(issue.index!)">Corregir dato #{{ issue.index! + 1 }}</button> }
        </article>
      }
    </div>
  `,
})
export class ValidationIssues {
  @Input() issues: ValidationIssue[] = [];
  @Input() editable = false;
  @Output() edit = new EventEmitter<number>();
  label = label;
  text(value: string) { return value.trimEnd().replace(/\.$/, ""); }
}
