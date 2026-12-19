import {
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { CalculatorProposal, CalculatorProposedPart } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';
import { formatFieldLabel } from '../../shared/utils/item-data.util';

const SUMMARY_MAX_CHARS = 190;

@Component({
  selector: 'bb-calculator',
  standalone: true,
  imports: [FormsModule, DatePipe, RouterLink, BadgeComponent, SkeletonComponent, AlertComponent],
  template: `
    <div class="mb-6">
      <h1 class="text-2xl font-bold text-gray-900">PC Build Calculator</h1>
      <p class="text-sm text-gray-600">
        Enter your budget in PLN and target workload to calculate an optimal build from current
        market prices, compatibility, and benchmarks.
      </p>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <!-- Form -->
      <div class="lg:col-span-5">
        <div class="bs-card">
          <div class="bs-card-header">Build Requirements</div>
          <div class="bs-card-body">
            @if (error()) {
              <div class="mb-4">
                <bb-alert variant="danger" [dismissible]="true" (closed)="error.set(null)">
                  {{ error() }}
                </bb-alert>
              </div>
            }

            <form (ngSubmit)="calculate()" class="space-y-4">
              <div>
                <div class="flex items-center justify-between">
                  <label class="bs-form-label" for="calc-budget">Budget (PLN)</label>
                  <span class="text-sm font-bold text-blue-600">{{ budgetPln }} PLN</span>
                </div>
                <input
                  id="calc-budget"
                  name="budget"
                  type="number"
                  min="500"
                  max="50000"
                  step="100"
                  class="bs-form-control mb-2"
                  required
                  [(ngModel)]="budgetPln"
                />
                <input
                  type="range"
                  min="1500"
                  max="20000"
                  step="250"
                  name="budgetRange"
                  class="w-full accent-blue-600"
                  [(ngModel)]="budgetPln"
                />
              </div>

              <div>
                <label class="bs-form-label" for="calc-use-case">Primary Use Case</label>
                <select id="calc-use-case" name="useCase" class="bs-form-select" [(ngModel)]="useCase">
                  <option value="gaming">Gaming</option>
                  <option value="workstation">Workstation / Rendering</option>
                  <option value="streaming">Gaming &amp; Streaming</option>
                  <option value="office">Office &amp; Productivity</option>
                  <option value="budget">Best Value / Budget</option>
                </select>
              </div>

              <div>
                <label class="bs-form-label" for="calc-notes">Priority Preference (optional)</label>
                <input
                  id="calc-notes"
                  name="priority"
                  type="text"
                  class="bs-form-control"
                  [(ngModel)]="priorityNote"
                  placeholder="e.g., quiet cooling, 1440p high FPS, small form factor"
                />
              </div>

              <button type="submit" class="bs-btn bs-btn-primary w-full" [disabled]="calculating()">
                {{ calculating() ? 'Calculating...' : 'Calculate Optimal Build' }}
              </button>
            </form>
          </div>
        </div>

        @if (!auth.isAuthenticated()) {
          <div class="mt-4">
            <bb-alert variant="info">
              <a
                routerLink="/login"
                [queryParams]="{ next: '/calculator' }"
                class="font-semibold underline"
              >
                Sign in
              </a>
              to save your calculation history and share proposed builds on the forum.
            </bb-alert>
          </div>
        }

        @if (auth.isAuthenticated() && history().length > 0) {
          <div class="bs-card mt-6">
            <div class="bs-card-header text-sm">Your Recent Calculations</div>
            <div class="divide-y divide-gray-100">
              @for (item of history(); track item.id) {
                <button
                  type="button"
                  class="w-full text-left px-4 py-3 hover:bg-gray-50 cursor-pointer transition-colors"
                  (click)="selectHistoryItem(item)"
                >
                  <div class="flex items-center justify-between text-sm">
                    <span class="font-semibold text-gray-900">{{ item.budget_pln }} PLN</span>
                    <bb-badge variant="secondary" [pill]="true">{{ item.use_case }}</bb-badge>
                  </div>
                  <div class="text-xs text-gray-500 mt-0.5">
                    Total: {{ item.total_price_pln }} PLN &middot; {{ item.created_at | date: 'short' }}
                  </div>
                </button>
              }
            </div>
          </div>
        }
      </div>

      <!-- Result -->
      <div class="lg:col-span-7">
        @if (calculating()) {
          <div class="relative">
            <div class="opacity-45 pointer-events-none select-none" aria-hidden="true">
              <bb-skeleton variant="detail" />
            </div>

            <div class="absolute inset-0 flex items-center justify-center p-4 sm:p-6">
              <div
                class="w-full max-w-lg rounded-xl bg-white/95 backdrop-blur-xs border border-gray-200 shadow-lg p-6 flex flex-col items-center text-center"
              >
                <div
                  class="h-11 w-11 rounded-full border-4 border-blue-100 border-t-blue-600 animate-spin mb-3"
                  role="status"
                  aria-label="Calculating build"
                ></div>

                <div class="text-sm font-semibold text-gray-900">
                  Calculating optimal build...
                </div>

                @if (currentStatus()) {
                  <div class="mt-1.5 text-xs font-medium text-blue-700">
                    {{ currentStatus() }}
                  </div>
                }

                @if (calculationLog()) {
                  <div
                    #progressBox
                    class="mt-3 w-full max-h-52 overflow-y-auto rounded-md bg-gray-50 border border-gray-200 px-3.5 py-2.5 text-left text-xs text-gray-600 leading-relaxed whitespace-pre-wrap"
                  >
                    {{ calculationLog() }}
                  </div>
                } @else {
                  <p class="mt-2 text-xs text-gray-500">
                    Evaluating available parts, current market prices, and benchmark scores...
                  </p>
                }
              </div>
            </div>
          </div>
        } @else if (proposal()) {
          <div class="space-y-4 bb-animate-fade-up">
            <!-- Proposed Components FIRST -->
            <div class="bs-card">
              <div class="bs-card-header flex flex-wrap items-center justify-between gap-3">
                <div class="flex items-center gap-2 flex-wrap">
                  <h2 class="text-base font-bold text-gray-900 capitalize">
                    {{ proposal()!.use_case }} Build Components
                  </h2>
                  <bb-badge variant="success" [pill]="true">Recommended</bb-badge>
                </div>
                <div class="flex items-center gap-4 text-sm">
                  @if (proposal()!.estimated_benchmark_score) {
                    <span class="text-xs text-gray-600">
                      Score: <strong class="text-gray-900">{{ proposal()!.estimated_benchmark_score }}</strong>
                    </span>
                  }
                  <span class="text-lg font-extrabold text-blue-600">
                    {{ proposal()!.total_price_pln }} PLN
                  </span>
                </div>
              </div>

              @if (proposal()!.proposed_parts.length === 0) {
                <div class="bs-card-body text-sm text-gray-600">
                  No components were returned (add parts to the database for fuller proposals).
                </div>
              } @else {
                <div class="bs-table-responsive">
                  <table class="bs-table">
                    <thead>
                      <tr>
                        <th>Category</th>
                        <th>Component</th>
                        <th>Benchmark</th>
                        <th>Price</th>
                      </tr>
                    </thead>
                    <tbody>
                      @for (p of proposal()!.proposed_parts; track $index) {
                        <tr>
                          <td>
                            <bb-badge variant="secondary">{{ (p.category || 'part').toUpperCase() }}</bb-badge>
                          </td>
                          <td>
                            @if (getPartSlug(p); as slug) {
                              <a
                                [routerLink]="['/parts', slug]"
                                class="font-semibold text-blue-600 hover:underline"
                              >
                                {{ getPartName(p) }}
                              </a>
                            } @else {
                              <div class="font-semibold text-gray-900">
                                {{ getPartName(p) }}
                              </div>
                            }
                            <div class="text-xs text-gray-500 flex items-center flex-wrap gap-x-2">
                              @if (getPartManufacturer(p); as mfg) {
                                <span>{{ mfg }}</span>
                              }
                              @if (getPartRetailer(p); as retailer) {
                                <span>Retailer: {{ retailer }}</span>
                              }
                            </div>
                            @if (p.reason) {
                              <div class="text-xs text-gray-500 mt-0.5">{{ p.reason }}</div>
                            }
                          </td>
                          <td class="text-sm text-gray-700">
                            {{ getPartBenchmark(p) }}
                          </td>
                          <td class="font-semibold text-blue-600 whitespace-nowrap">
                            {{ getPartPrice(p) }}
                          </td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              }
            </div>

            <!-- Concise Build Summary AFTER Components -->
            @if (proposal()!.rationale) {
              <div class="bs-card bs-card-body py-3.5">
                <div class="flex items-center justify-between gap-2 mb-1">
                  <h3 class="text-xs font-bold uppercase tracking-wider text-gray-500">Summary</h3>
                  @if (summaryIsTruncated()) {
                    <button
                      type="button"
                      class="text-xs font-semibold text-blue-600 hover:underline cursor-pointer"
                      (click)="summaryExpanded.set(!summaryExpanded())"
                    >
                      {{ summaryExpanded() ? 'Show less' : 'Read more' }}
                    </button>
                  }
                </div>
                <p class="text-sm text-gray-700 leading-relaxed whitespace-pre-line">
                  {{ displayedSummary() }}
                </p>
              </div>
            }
          </div>
        } @else {
          <div class="bs-card bs-card-body py-16 text-center text-gray-500">
            <div class="text-lg font-semibold text-gray-800 mb-1">Ready to optimize your rig</div>
            <p class="text-sm max-w-md mx-auto">
              Choose your budget and workload on the left, then click <strong>Calculate Optimal Build</strong>
              to compute the best parts combination for your budget.
            </p>
          </div>
        }
      </div>
    </div>
  `,
})
export class CalculatorComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  private readonly progressBox = viewChild<ElementRef<HTMLElement>>('progressBox');
  private streamSub?: Subscription;
  private stepTexts = new Map<number, string>();

  budgetPln = 5000;
  useCase = 'gaming';
  priorityNote = '';

  readonly calculating = signal(false);
  readonly proposal = signal<CalculatorProposal | null>(null);
  readonly calculationLog = signal('');
  readonly currentStatus = signal('');
  readonly summaryExpanded = signal(false);
  readonly history = signal<CalculatorProposal[]>([]);
  readonly error = signal<string | null>(null);

  readonly shortSummary = computed(() => {
    const raw = (this.proposal()?.rationale || '').replace(/\s+/g, ' ').trim();
    if (!raw) return '';
    if (raw.length <= SUMMARY_MAX_CHARS) return raw;

    // Prefer keeping the first complete sentence if it fits cleanly
    const sentenceMatch = raw.match(/^.{40,190}?[.!?](?=\s|$)/);
    if (sentenceMatch) {
      return sentenceMatch[0].trim();
    }
    const cut = raw.slice(0, SUMMARY_MAX_CHARS);
    const lastSpace = cut.lastIndexOf(' ');
    return (lastSpace > 80 ? cut.slice(0, lastSpace) : cut).trim() + '…';
  });

  readonly summaryIsTruncated = computed(() => {
    const raw = (this.proposal()?.rationale || '').replace(/\s+/g, ' ').trim();
    return raw.length > this.shortSummary().length;
  });

  readonly displayedSummary = computed(() => {
    const raw = (this.proposal()?.rationale || '').trim();
    return this.summaryExpanded() ? raw : this.shortSummary();
  });

  ngOnInit(): void {
    if (this.auth.isAuthenticated()) {
      this.api.getCalculatorHistory().subscribe({
        next: (res) => this.history.set(res.results.slice(0, 6)),
      });
    }
  }

  ngOnDestroy(): void {
    this.streamSub?.unsubscribe();
  }

  selectHistoryItem(item: CalculatorProposal): void {
    this.streamSub?.unsubscribe();
    this.calculating.set(false);
    this.proposal.set(item);
    this.summaryExpanded.set(false);
    this.currentStatus.set('');
    this.calculationLog.set('');
  }

  getPartSlug(part: CalculatorProposedPart): string | null {
    const nested =
      part.part_detail?.slug ||
      (part.part && typeof part.part === 'object' ? part.part.slug : undefined);
    const slug = part.part_slug || part.slug || nested;
    return typeof slug === 'string' && slug.trim() ? slug.trim() : null;
  }

  getPartName(part: CalculatorProposedPart): string {
    const nested =
      part.part_detail?.name ||
      (part.part && typeof part.part === 'object' ? part.part.name : undefined);
    const direct =
      part.part_name ||
      part.name ||
      part.title ||
      part.product_name ||
      part.model ||
      nested;
    if (typeof direct === 'string' && direct.trim()) {
      return direct.trim();
    }
    const slug = this.getPartSlug(part);
    if (slug) {
      return formatFieldLabel(slug);
    }
    return 'Recommended Component';
  }

  getPartManufacturer(part: CalculatorProposedPart): string | null {
    const nested =
      part.part_detail?.manufacturer ||
      (part.part && typeof part.part === 'object' ? part.part.manufacturer : undefined);
    const mfg = part.manufacturer || nested;
    return typeof mfg === 'string' && mfg.trim() ? mfg.trim() : null;
  }

  getPartRetailer(part: CalculatorProposedPart): string | null {
    const retailer = part.retailer || part.retailer_name;
    return typeof retailer === 'string' && retailer.trim() ? retailer.trim() : null;
  }

  getPartBenchmark(part: CalculatorProposedPart): string {
    const score = part.benchmark_score;
    return typeof score === 'number' && score > 0 ? String(score) : '—';
  }

  getPartPrice(part: CalculatorProposedPart): string {
    const price = part.price_pln ?? part.price;
    return price !== undefined && price !== null && String(price).trim() !== ''
      ? `${price} PLN`
      : '—';
  }

  calculate(): void {
    this.streamSub?.unsubscribe();
    this.stepTexts = new Map<number, string>();
    this.error.set(null);
    this.calculating.set(true);
    this.proposal.set(null);
    this.summaryExpanded.set(false);
    this.calculationLog.set('');
    this.currentStatus.set('');

    this.streamSub = this.api
      .proposeBuildStream({
        budget_pln: Number(this.budgetPln),
        use_case: this.useCase,
        priority_preferences: this.priorityNote.trim() ? { notes: this.priorityNote.trim() } : {},
      })
      .subscribe({
        next: (event) => {
          switch (event.kind) {
            case 'thought_delta': {
              const prev = this.stepTexts.get(event.step) ?? '';
              this.stepTexts.set(event.step, prev + event.delta);
              this.syncCalculationLog();
              break;
            }
            case 'thought': {
              this.stepTexts.set(event.step, event.content);
              this.syncCalculationLog();
              break;
            }
            case 'tool_call': {
              this.currentStatus.set(this.formatToolCallStatus(event.tool));
              break;
            }
            case 'tool_result': {
              this.currentStatus.set(this.formatToolResultStatus(event.tool, event.resultCount));
              break;
            }
            case 'proposal': {
              this.proposal.set(event.proposal);
              if (event.proposal.id) {
                this.history.update((list) => [
                  event.proposal,
                  ...list.filter((item) => item.id !== event.proposal.id).slice(0, 5),
                ]);
              }
              break;
            }
            case 'done':
              break;
          }
        },
        error: (err) => {
          this.calculating.set(false);
          this.error.set(err?.error?.detail || 'Calculator request failed. Please try again.');
        },
        complete: () => {
          this.calculating.set(false);
          if (this.proposal()) {
            this.toast.success('Build proposal generated!');
          }
        },
      });
  }

  private formatToolCallStatus(tool: string): string {
    switch (tool) {
      case 'get_available_catalog':
        return 'Scanning available parts catalog...';
      case 'get_part_details':
        return 'Checking component specifications...';
      case 'get_part_offers':
        return 'Comparing retailer offers and stock...';
      default:
        return `${formatFieldLabel(tool)}...`;
    }
  }

  private formatToolResultStatus(tool: string, count?: number): string {
    const label = formatFieldLabel(tool).toLowerCase();
    if (typeof count === 'number') {
      return `Evaluated ${count} items (${label})`;
    }
    return `Completed ${label}`;
  }

  private syncCalculationLog(): void {
    const combined = Array.from(this.stepTexts.entries())
      .sort(([a], [b]) => a - b)
      .map(([, text]) => text.trim())
      .filter(Boolean)
      .join('\n\n');
    this.calculationLog.set(combined);
    this.scrollProgressToBottom();
  }

  private scrollProgressToBottom(): void {
    queueMicrotask(() => {
      const el = this.progressBox()?.nativeElement;
      if (el) {
        el.scrollTop = el.scrollHeight;
      }
    });
  }
}
