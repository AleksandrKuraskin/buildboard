import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { CalculatorProposal } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-calculator',
  standalone: true,
  imports: [FormsModule, DatePipe, BadgeComponent, SkeletonComponent, AlertComponent],
  template: `
    <div class="mb-6">
      <h1 class="text-2xl font-bold text-gray-900">AI PC Build Calculator</h1>
      <p class="text-sm text-gray-600">
        Enter your budget in PLN and target workload. The BuildBoard Calculator Agent will propose an
        optimal build from current market data and benchmarks.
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
                {{ calculating() ? 'Optimizing Build...' : 'Propose Optimal Build' }}
              </button>
            </form>
          </div>
        </div>

        @if (auth.isAuthenticated() && history().length > 0) {
          <div class="bs-card mt-6">
            <div class="bs-card-header text-sm">Your Recent Calculations</div>
            <div class="divide-y divide-gray-100">
              @for (item of history(); track item.id) {
                <button
                  type="button"
                  class="w-full text-left px-4 py-3 hover:bg-gray-50 cursor-pointer transition-colors"
                  (click)="proposal.set(item)"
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
          <bb-skeleton variant="detail" />
        } @else if (proposal()) {
          <div class="space-y-4 bb-animate-fade-up">
            <div class="bs-card bs-card-body">
              <div class="flex flex-wrap items-center justify-between gap-4 mb-4">
                <div>
                  <bb-badge variant="success" [pill]="true">Recommended Build</bb-badge>
                  <h2 class="text-xl font-bold text-gray-900 mt-1 capitalize">
                    {{ proposal()!.use_case }} Build Proposal
                  </h2>
                </div>
                <div class="text-right">
                  <div class="text-xs text-gray-500 uppercase font-semibold">Estimated Total</div>
                  <div class="text-2xl font-extrabold text-blue-600">{{ proposal()!.total_price_pln }} PLN</div>
                  <div class="text-xs text-gray-600">
                    Benchmark Score: <strong>{{ proposal()!.estimated_benchmark_score }}</strong>
                  </div>
                </div>
              </div>

              @if (proposal()!.rationale) {
                <bb-alert variant="info" title="AI Rationale">
                  {{ proposal()!.rationale }}
                </bb-alert>
              }
            </div>

            <div class="bs-card">
              <div class="bs-card-header">Proposed Components</div>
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
                            <div class="font-semibold text-gray-900">{{ p.name || 'Recommended Component' }}</div>
                            @if (p.reason) {
                              <div class="text-xs text-gray-500">{{ p.reason }}</div>
                            }
                          </td>
                          <td class="font-semibold text-blue-600">
                            {{ p.price_pln ? p.price_pln + ' PLN' : '—' }}
                          </td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              }
            </div>
          </div>
        } @else {
          <div class="bs-card bs-card-body py-16 text-center text-gray-500">
            <div class="text-lg font-semibold text-gray-800 mb-1">Ready to optimize your rig</div>
            <p class="text-sm max-w-md mx-auto">
              Choose your budget and workload on the left, then click <strong>Propose Optimal Build</strong>
              to run the Django Calculator Agent.
            </p>
          </div>
        }
      </div>
    </div>
  `,
})
export class CalculatorComponent implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  budgetPln = 5000;
  useCase = 'gaming';
  priorityNote = '';

  readonly calculating = signal(false);
  readonly proposal = signal<CalculatorProposal | null>(null);
  readonly history = signal<CalculatorProposal[]>([]);
  readonly error = signal<string | null>(null);

  ngOnInit(): void {
    if (this.auth.isAuthenticated()) {
      this.api.getCalculatorHistory().subscribe({
        next: (res) => this.history.set(res.results.slice(0, 6)),
      });
    }
  }

  calculate(): void {
    this.error.set(null);
    this.calculating.set(true);
    this.api
      .proposeBuild({
        budget_pln: Number(this.budgetPln),
        use_case: this.useCase,
        priority_preferences: this.priorityNote.trim() ? { notes: this.priorityNote.trim() } : {},
      })
      .subscribe({
        next: (res) => {
          this.proposal.set(res);
          this.history.update((list) => [res, ...list.slice(0, 5)]);
          this.calculating.set(false);
          this.toast.success('Build proposal generated!');
        },
        error: (err) => {
          this.calculating.set(false);
          this.error.set(err?.error?.detail || 'Calculator request failed. Please try again.');
        },
      });
  }
}
