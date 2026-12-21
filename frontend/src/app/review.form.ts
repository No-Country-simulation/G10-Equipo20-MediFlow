import { Component, EventEmitter, Input, Output, OnInit, inject, signal } from "@angular/core";
import { FormsModule } from "@angular/forms";
import { Api, ApiError } from "./api";
import { Classification, ExtractedField, Page, Result, label } from "./models";
import { ValidationIssues } from './validation-issues';
@Component({
  selector: "app-review-form",
  imports: [FormsModule, ValidationIssues],
  templateUrl: "./review.form.html",
})
export class ReviewForm implements OnInit {
  @Input({ required: true }) documentId!: string;
  @Input({ required: true }) result!: Result;
  @Output() completed = new EventEmitter<void>();
  api = inject(Api);
  busy = signal(false);
  error = signal("");
  checkedValidation = signal<Result['validation'] | null>(null);
  reviewIssues() { return (this.checkedValidation() || this.result.validation)?.details?.filter(issue => issue.category !== 'WARNING' || issue.suggested_field) || []; }
  fieldIssue(index: number) { return this.reviewIssues().find(issue => issue.index === index); }
  fieldEntity(index: number) { const field = this.fields[index]; return this.fields.find(item => field.entity_id && item.entity_id === field.entity_id && ['medication_name', 'test_name'].includes(item.name))?.value; }
  fieldOptions(current: string) { return [...new Set([current, ...this.suggestedFields])]; }
  editField(index: number) {
    this.action = 'CORRECT';
    setTimeout(() => { const element = document.getElementById('editar-dato-' + (index + 1)); element?.scrollIntoView({behavior: 'smooth', block: 'center'}); element?.querySelector<HTMLInputElement>('input[name="value' + index + '"]')?.focus({preventScroll: true}); });
  }
  useVerifiedQuote(index: number) {
    const issue = this.fieldIssue(index);
    if (!issue?.can_use_quote || !issue.suggested_value || !issue.evidence) return;
    this.fields[index].value = issue.suggested_value;
    this.fields[index].evidence = structuredClone(issue.evidence);
  }
  reclassifyQuantity(index: number) { if (this.fieldIssue(index)?.suggested_field === 'medication_quantity') this.fields[index].name = 'medication_quantity'; }
  action = "APPROVE";
  notes = "";
  priorityLevel = '';
  get requiresPriority() {
    return !!this.result.priority?.ambiguous || !!this.result.validation?.issues.includes('PRIORITY_AMBIGUOUS');
  }
  get canSubmit() {
    return !this.busy() && this.confirmed && !!this.notes.trim()
      && (this.action !== 'CORRECT' || !!this.priorityLevel || this.hasCorrections)
      && (this.action === 'REJECT' || ((!this.requiresPriority || !!this.priorityLevel)
        && (!this.priorityLevel || this.notes.trim().length >= 10)));
  }
  get hasCorrections() {
    return JSON.stringify(this.fields) !== JSON.stringify(this.result.extraction?.fields ?? [])
      || JSON.stringify(this.pages) !== JSON.stringify(this.result.content?.pages ?? [])
      || JSON.stringify(this.classification) !== JSON.stringify(this.result.classification);
  }
  confirmed = false;
  pages: Page[] = [];
  fields: ExtractedField[] = [];
  classification!: Classification;
  policyGroups = signal<Record<string, string[][]>>({});
  get types() { return this.api.catalog().types.map(item => item.code); }
  get specialties() { return this.api.catalog().specialties.map(item => item.code); }
  get requiredGroups() {
    const kind = this.classification?.document_type;
    const applied = this.result.quality?.policy;
    if (applied?.document_type === kind) return applied.required_groups;
    return this.policyGroups()[kind] ?? this.api.catalog().types.find(item => item.code === kind)?.required_groups ?? [];
  }
  async loadPolicy() {
    const kind = this.classification?.document_type;
    if (!kind || this.result.quality?.policy?.document_type === kind) return;
    try {
      const policy = await this.api.request<{required_groups: string[][]}>(`/document-policies/${kind}`);
      if (Array.isArray(policy.required_groups)) this.policyGroups.update(groups => ({...groups, [kind]: policy.required_groups}));
    } catch { /* Older results and unknown types use the catalog fallback. */ }
  }
  get suggestedFields() { return this.api.catalog().types.find(item => item.code === this.classification?.document_type)?.fields || []; }
  label = label;
  ngOnInit() {
    if (this.result.validation?.issues.some(issue => /^FIELD_\d+_|MISSING_REQUIRED_FIELD:|INCOMPLETE_ENTITY:/.test(issue))) this.action = 'CORRECT';
    this.pages = structuredClone(
      this.result.content?.pages ?? [
        {
          page: 1,
          text: "",
          method: "human_corrected",
          engine: null,
          uncertain: false,
        },
      ],
    );
    this.fields = structuredClone(this.result.extraction?.fields ?? []);
    this.classification = structuredClone(
      this.result.classification ?? {
        document_type: "UNKNOWN",
        specialty: "UNKNOWN",
        reason: "",
        evidence: { page: this.pages[0]?.page ?? null, quote: "" },
      },
    );
    if (!this.classification.evidence) this.classification.evidence = { page: this.pages[0]?.page ?? null, quote: "" };
    void this.loadPolicy();
  }
  addField() {
    this.fields.push({
      name: "",
      value: "",
      unit: null,
      evidence: { page: this.pages[0]?.page ?? null, quote: "" },
    });
  }
  async submit() {
    if (!this.canSubmit) return;
    this.busy.set(true);
    this.error.set("");
    try {
      const body: Record<string, unknown> = {
        action: this.action,
        notes: this.notes.trim(),
        confirmed_source_review: true,
      };
      if (this.action !== 'REJECT' && this.priorityLevel) {
        body['priority_resolution'] = {level: this.priorityLevel, justification: this.notes.trim()};
      }
      if (this.action === "CORRECT") {
        if (JSON.stringify(this.pages) !== JSON.stringify(this.result.content?.pages ?? [])) body["content"] = { pages: this.pages };
        if (JSON.stringify(this.classification) !== JSON.stringify(this.result.classification)) body["classification"] = this.classification;
        if (JSON.stringify(this.fields) !== JSON.stringify(this.result.extraction?.fields ?? [])) body["extraction"] = {
          fields: this.fields.map((f) => ({
            ...f,
            unit: f.unit?.trim() || null,
            entity_id: f.entity_id?.trim() || null,
          })),
        };
      }
      await this.api.review(this.documentId, body);
      this.completed.emit();
    } catch (e) {
      this.error.set((e as Error).message);
      if (e instanceof ApiError && e.validation) this.checkedValidation.set(e.validation);
    } finally {
      this.busy.set(false);
    }
  }
}
