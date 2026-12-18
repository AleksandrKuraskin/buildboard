import { Component, OnInit, inject, signal } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { CompareService } from '../../core/services/compare.service';
import { PartDetail } from '../../core/models/api.models';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

@Component({
  selector: 'bb-parts-compare',
  standalone: true,
  imports: [RouterLink, SkeletonComponent, BadgeComponent, StarRatingComponent, EmptyStateComponent],
  template: `
    <div class="mb-4 text-sm">
      <a routerLink="/parts" class="text-blue-600 hover:underline">&larr; Back to Parts Database</a>
    </div>

    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900 mb-2">Compare PC Parts</h1>
        <p class="text-sm text-gray-600">Side-by-side specs, pricing, benchmarks, and ratings.</p>
      </div>

      @if (parts().length > 0) {
        <button type="button" class="bs-btn bs-btn-outline-secondary bs-btn-sm self-start sm:self-auto" (click)="clearAll()">
          Clear All
        </button>
      }
    </div>

    @if (loading()) {
      <bb-skeleton class="flex-1 flex flex-col" variant="table" [count]="8" />
    } @else if (parts().length === 0) {
      <bb-empty-state
        class="flex-1 flex flex-col"
        icon="compare"
        title="No parts selected for comparison"
        description="Go to the Parts Database and click Compare on 2 or more components to compare them side by side."
      />
    } @else {
      <div class="bs-card bs-table-responsive flex-1">
        <table class="bs-table">
          <thead>
            <tr>
              <th class="w-44">Attribute</th>
              @for (part of parts(); track part.id) {
                <th>
                  <div class="flex items-start justify-between gap-2">
                    <a [routerLink]="['/parts', part.slug]" class="text-blue-600 hover:underline">
                      {{ part.name }}
                    </a>
                    <button
                      type="button"
                      class="text-xs text-gray-400 hover:text-red-600 cursor-pointer leading-none px-1 py-0.5"
                      title="Remove from comparison"
                      aria-label="Remove from comparison"
                      (click)="removePart(part.slug)"
                    >
                      &times;
                    </button>
                  </div>
                </th>
              }
            </tr>
          </thead>
          <tbody>
            <tr>
              <td class="font-semibold">Category</td>
              @for (part of parts(); track part.id) {
                <td><bb-badge variant="secondary">{{ part.category.toUpperCase() }}</bb-badge></td>
              }
            </tr>
            <tr>
              <td class="font-semibold">Manufacturer</td>
              @for (part of parts(); track part.id) {
                <td>{{ part.manufacturer }}</td>
              }
            </tr>
            <tr>
              <td class="font-semibold">Lowest Price</td>
              @for (part of parts(); track part.id) {
                <td class="font-bold text-blue-600">
                  {{ part.lowest_price_pln ? part.lowest_price_pln + ' PLN' : '—' }}
                </td>
              }
            </tr>
            <tr>
              <td class="font-semibold">Benchmark Score</td>
              @for (part of parts(); track part.id) {
                <td class="font-semibold">{{ part.benchmark_score ?? '—' }}</td>
              }
            </tr>
            <tr>
              <td class="font-semibold">TDP</td>
              @for (part of parts(); track part.id) {
                <td>{{ part.tdp_watts ? part.tdp_watts + 'W' : '—' }}</td>
              }
            </tr>
            <tr>
              <td class="font-semibold">User Rating</td>
              @for (part of parts(); track part.id) {
                <td><bb-star-rating [value]="part.avg_rating ?? 0" size="sm" /></td>
              }
            </tr>
            <tr>
              <td class="font-semibold">AI Analysis</td>
              @for (part of parts(); track part.id) {
                <td class="text-xs text-gray-600">{{ part.ai_summary || '—' }}</td>
              }
            </tr>
          </tbody>
        </table>
      </div>
    }
  `,
})
export class PartsCompareComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly api = inject(ApiService);
  private readonly compare = inject(CompareService);

  readonly loading = signal(true);
  readonly parts = signal<PartDetail[]>([]);

  ngOnInit(): void {
    const slugsParam = this.route.snapshot.queryParamMap.get('slugs') || '';
    const querySlugs = slugsParam
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    if (querySlugs.length > 0) {
      this.compare.setSlugs(querySlugs);
    }

    const slugs = this.compare.slugs();
    if (slugs.length === 0) {
      this.loading.set(false);
      return;
    }

    this.api.compareParts(slugs).subscribe({
      next: (res) => {
        this.parts.set(res.parts);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  removePart(slug: string): void {
    this.compare.remove(slug);
    this.parts.update((list) => list.filter((p) => p.slug !== slug));
    this.syncQueryParams();
  }

  clearAll(): void {
    this.compare.clear();
    this.parts.set([]);
    this.syncQueryParams();
  }

  private syncQueryParams(): void {
    const slugs = this.compare.slugs();
    this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { slugs: slugs.length > 0 ? slugs.join(',') : null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
