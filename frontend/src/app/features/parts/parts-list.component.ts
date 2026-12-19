import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { CompareService } from '../../core/services/compare.service';
import { ToastService } from '../../core/services/toast.service';
import { PartCategory, PartListItem } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { PaginationComponent } from '../../shared/components/pagination/pagination.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

const CATEGORIES: Array<{ value: '' | PartCategory; label: string }> = [
  { value: '', label: 'All' },
  { value: 'cpu', label: 'CPU' },
  { value: 'gpu', label: 'GPU' },
  { value: 'motherboard', label: 'Motherboard' },
  { value: 'ram', label: 'RAM' },
  { value: 'storage', label: 'Storage' },
  { value: 'psu', label: 'PSU' },
  { value: 'case', label: 'Case' },
  { value: 'cooling', label: 'Cooling' },
];

@Component({
  selector: 'bb-parts-list',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    BadgeComponent,
    SkeletonComponent,
    StarRatingComponent,
    PaginationComponent,
    EmptyStateComponent,
  ],
  template: `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">PC Parts Public Database</h1>
        <p class="text-sm text-gray-600">
          Live prices, benchmarks, specs, and retailer offers. Select parts to compare side-by-side.
        </p>
      </div>

      @if (compare.count() > 0) {
        <div class="flex items-center gap-2 bb-animate-scale-in">
          <button type="button" class="bs-btn bs-btn-primary bs-btn-sm" (click)="goCompare()">
            Compare ({{ compare.count() }})
          </button>
          <button type="button" class="bs-btn bs-btn-outline-secondary bs-btn-sm" (click)="compare.clear()">
            Clear
          </button>
        </div>
      }
    </div>

    <!-- Category Pills -->
    <div class="flex flex-wrap gap-2 mb-4">
      @for (cat of categories; track cat.value) {
        <button
          type="button"
          class="bs-btn bs-btn-sm"
          [class.bs-btn-primary]="selectedCategory === cat.value"
          [class.bs-btn-outline-secondary]="selectedCategory !== cat.value"
          (click)="selectCategory(cat.value)"
        >
          {{ cat.label }}
        </button>
      }
    </div>

    <!-- Search & Manufacturer Filter -->
    <div class="bs-card bs-card-body mb-6">
      <div class="grid grid-cols-1 md:grid-cols-12 gap-3">
        <div class="md:col-span-6">
          <input
            type="search"
            class="bs-form-control"
            placeholder="Search by part name, model number..."
            [(ngModel)]="search"
            (keyup.enter)="applyFilters()"
          />
        </div>
        <div class="md:col-span-4">
          <input
            type="text"
            class="bs-form-control"
            placeholder="Manufacturer (e.g. AMD, NVIDIA, Intel)"
            [(ngModel)]="manufacturer"
            (keyup.enter)="applyFilters()"
          />
        </div>
        <div class="md:col-span-2">
          <button type="button" class="bs-btn bs-btn-primary w-full" (click)="applyFilters()">
            Search
          </button>
        </div>
      </div>
    </div>

    @if (loading()) {
      <bb-skeleton class="flex-1 flex flex-col" variant="table" [count]="8" />
    } @else if (parts().length === 0) {
      <bb-empty-state
        class="flex-1 flex flex-col"
        icon="parts"
        title="No PC parts found"
        description="No hardware matched your filters, or the Parts Fetch Agent has not populated parts yet."
        actionLabel="Reset Filters"
        (action)="resetFilters()"
      />
    } @else {
      <div class="bs-card bs-table-responsive flex-1">
        <table class="bs-table">
          <thead>
            <tr>
              <th>Part</th>
              <th>Category</th>
              <th>Lowest Price</th>
              <th>Benchmark</th>
              <th>TDP</th>
              <th>Rating</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            @for (part of parts(); track part.id) {
              <tr>
                <td>
                  <div class="flex items-center gap-3">
                    @if (part.image_url && !failedImages().has(part.image_url)) {
                      <img
                        [src]="part.image_url"
                        [alt]="part.name"
                        referrerpolicy="no-referrer"
                        loading="lazy"
                        class="w-10 h-10 rounded border border-gray-200 bg-white object-contain p-0.5 shrink-0"
                        (error)="markImageFailed(part.image_url)"
                      />
                    }
                    <div class="min-w-0">
                      <a [routerLink]="['/parts', part.slug]" class="font-semibold text-gray-900 hover:text-blue-600">
                        {{ part.name }}
                      </a>
                      <div class="text-xs text-gray-500">
                        {{ part.manufacturer }}
                        @if (part.model_number) {
                          &middot; {{ part.model_number }}
                        }
                      </div>
                    </div>
                  </div>
                </td>
                <td><bb-badge variant="secondary">{{ part.category.toUpperCase() }}</bb-badge></td>
                <td class="font-bold text-blue-600">
                  {{ part.lowest_price_pln ? part.lowest_price_pln + ' PLN' : '—' }}
                </td>
                <td>{{ part.benchmark_score ?? '—' }}</td>
                <td>{{ part.tdp_watts ? part.tdp_watts + 'W' : '—' }}</td>
                <td>
                  <bb-star-rating [value]="part.avg_rating ?? 0" size="sm" />
                  <span class="text-xs text-gray-400">({{ part.reviews_count }})</span>
                </td>
                <td class="text-right whitespace-nowrap">
                  <div class="inline-flex items-center justify-end gap-2">
                    <a [routerLink]="['/parts', part.slug]" class="bs-btn bs-btn-outline-primary bs-btn-sm">
                      Details
                    </a>
                    <button
                      type="button"
                      class="bs-btn bs-btn-sm"
                      [class.bs-btn-primary]="isSelected(part.slug)"
                      [class.bs-btn-outline-secondary]="!isSelected(part.slug)"
                      [attr.aria-pressed]="isSelected(part.slug)"
                      (click)="toggleCompare(part.slug)"
                    >
                      {{ isSelected(part.slug) ? 'In Compare' : 'Compare' }}
                    </button>
                  </div>
                </td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    }

    <bb-pagination
      [currentPage]="page()"
      [totalItems]="totalCount()"
      (pageChange)="onPageChange($event)"
    />
  `,
})
export class PartsListComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);
  protected readonly compare = inject(CompareService);

  readonly categories = CATEGORIES;
  readonly loading = signal(true);
  readonly parts = signal<PartListItem[]>([]);
  readonly totalCount = signal(0);
  readonly page = signal(1);
  readonly failedImages = signal<ReadonlySet<string>>(new Set());

  selectedCategory: '' | PartCategory = '';
  search = '';
  manufacturer = '';

  ngOnInit(): void {
    this.loadParts();
  }

  loadParts(): void {
    this.loading.set(true);
    this.api
      .getParts({
        category: this.selectedCategory || undefined,
        manufacturer: this.manufacturer.trim() || undefined,
        search: this.search.trim() || undefined,
        page: this.page(),
      })
      .subscribe({
        next: (res) => {
          this.parts.set(res.results);
          this.totalCount.set(res.count);
          this.loading.set(false);
        },
        error: () => this.loading.set(false),
      });
  }

  selectCategory(cat: '' | PartCategory): void {
    this.selectedCategory = cat;
    this.page.set(1);
    this.loadParts();
  }

  applyFilters(): void {
    this.page.set(1);
    this.loadParts();
  }

  resetFilters(): void {
    this.selectedCategory = '';
    this.search = '';
    this.manufacturer = '';
    this.page.set(1);
    this.loadParts();
  }

  onPageChange(nextPage: number): void {
    this.page.set(nextPage);
    this.loadParts();
  }

  isSelected(slug: string): boolean {
    return this.compare.has(slug);
  }

  toggleCompare(slug: string): void {
    const result = this.compare.toggle(slug);
    if (result === 'limit') {
      this.toast.info(`You can compare up to ${this.compare.maxItems} parts at once.`);
    }
  }

  markImageFailed(url: string): void {
    if (!url) return;
    this.failedImages.update((prev) => {
      if (prev.has(url)) return prev;
      const next = new Set(prev);
      next.add(url);
      return next;
    });
  }

  goCompare(): void {
    this.router.navigate(['/parts/compare'], {
      queryParams: { slugs: this.compare.slugs().join(',') },
    });
  }
}
