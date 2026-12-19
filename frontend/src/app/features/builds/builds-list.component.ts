import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { BuildListItem } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { PaginationComponent } from '../../shared/components/pagination/pagination.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

@Component({
  selector: 'bb-builds-list',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    DatePipe,
    BadgeComponent,
    SkeletonComponent,
    StarRatingComponent,
    PaginationComponent,
    EmptyStateComponent,
  ],
  template: `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">Community PC Builds</h1>
        <p class="text-sm text-gray-600">Browse, filter, and rate custom builds submitted by users.</p>
      </div>
      <div class="flex items-center gap-2">
        <div class="inline-flex rounded-md border border-gray-300 bg-white overflow-hidden">
          <button
            type="button"
            class="px-3 py-1.5 text-xs font-semibold cursor-pointer transition-colors"
            [class.bg-blue-600]="viewMode() === 'grid'"
            [class.text-white]="viewMode() === 'grid'"
            (click)="viewMode.set('grid')"
          >
            Grid
          </button>
          <button
            type="button"
            class="px-3 py-1.5 text-xs font-semibold cursor-pointer transition-colors"
            [class.bg-blue-600]="viewMode() === 'table'"
            [class.text-white]="viewMode() === 'table'"
            (click)="viewMode.set('table')"
          >
            Table
          </button>
        </div>
        @if (auth.isAuthenticated()) {
          <a routerLink="/builds/new" class="bs-btn bs-btn-primary bs-btn-sm">+ New Build</a>
        } @else {
          <a
            routerLink="/login"
            [queryParams]="{ next: '/builds/new' }"
            class="bs-btn bs-btn-primary bs-btn-sm"
          >
            Sign in to Share Build
          </a>
        }
      </div>
    </div>

    <!-- Filter Bar -->
    <div class="bs-card bs-card-body mb-6">
      <div class="grid grid-cols-1 md:grid-cols-12 gap-3">
        <div class="md:col-span-6">
          <input
            type="search"
            class="bs-form-control"
            placeholder="Search builds by title or description..."
            [(ngModel)]="search"
            (keyup.enter)="applyFilters()"
          />
        </div>
        <div class="md:col-span-4">
          <select class="bs-form-select" [(ngModel)]="useCase" (change)="applyFilters()">
            <option value="">All Use Cases</option>
            <option value="gaming">Gaming</option>
            <option value="workstation">Workstation</option>
            <option value="office">Office</option>
            <option value="streaming">Streaming</option>
            <option value="budget">Budget</option>
            <option value="custom">Custom</option>
          </select>
        </div>
        <div class="md:col-span-2 flex gap-2">
          <button type="button" class="bs-btn bs-btn-primary w-full" (click)="applyFilters()">
            Filter
          </button>
        </div>
      </div>
    </div>

    @if (loading()) {
      <bb-skeleton
        class="flex-1 flex flex-col"
        [variant]="viewMode() === 'grid' ? 'card' : 'table'"
        [count]="viewMode() === 'grid' ? 6 : 8"
      />
    } @else if (builds().length === 0) {
      @if (hasActiveFilters()) {
        <bb-empty-state
          class="flex-1 flex flex-col"
          icon="builds"
          title="No matching builds found"
          description="Try clearing your search filters or publish the first build in this category."
          actionLabel="Reset Filters"
          [secondaryActionLabel]="
            auth.isAuthenticated() ? '+ Create New Build' : 'Sign in to Share a Build'
          "
          (action)="resetFilters()"
          (secondaryAction)="promptCreateBuild()"
        />
      } @else {
        <bb-empty-state
          class="flex-1 flex flex-col"
          icon="builds"
          title="No builds published yet"
          [description]="
            auth.isAuthenticated()
              ? 'Be the first to share your PC build with specs, pricing, and photos.'
              : 'Sign in to publish the first PC build with specs, pricing, and photos.'
          "
          [actionLabel]="
            auth.isAuthenticated() ? '+ Create New Build' : 'Sign in to Share a Build'
          "
          [secondaryActionLabel]="auth.isAuthenticated() ? undefined : 'Create an Account'"
          (action)="promptCreateBuild()"
          (secondaryAction)="goToRegister()"
        />
      }
    } @else if (viewMode() === 'grid') {
      <div class="flex-1 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 content-start">
        @for (build of builds(); track build.id; let i = $index) {
          <a
            [routerLink]="['/builds', build.slug]"
            class="bs-card bs-card-hover block"
          >
            <div class="h-44 bg-gradient-to-br from-slate-100 to-slate-200 flex items-center justify-center overflow-hidden">
              @if (build.cover_image) {
                <img [src]="build.cover_image" [alt]="build.title" class="w-full h-full object-cover" />
              } @else {
                <span class="text-slate-400 font-semibold text-sm uppercase tracking-wider">
                  {{ build.use_case }} Build
                </span>
              }
            </div>
            <div class="bs-card-body">
              <div class="flex items-start justify-between gap-2 mb-2">
                <h2 class="font-semibold text-gray-900 line-clamp-1">{{ build.title }}</h2>
                <bb-badge variant="primary" [pill]="true">{{ build.use_case }}</bb-badge>
              </div>
              <div class="flex items-center justify-between text-sm text-gray-600 mb-3">
                <span>by <strong class="text-gray-800">{{ build.author_username }}</strong></span>
                <span class="font-bold text-blue-600">{{ build.total_price_pln }} PLN</span>
              </div>
              <div class="pt-2 border-t border-gray-100 flex items-center justify-between text-xs text-gray-500">
                <bb-star-rating [value]="build.avg_rating ?? 0" size="sm" />
                <span>{{ build.comments_count }} comments &middot; {{ build.views_count }} views</span>
              </div>
            </div>
          </a>
        }
      </div>
    } @else {
      <div class="bs-card bs-table-responsive flex-1">
        <table class="bs-table">
          <thead>
            <tr>
              <th>Build</th>
              <th>Use Case</th>
              <th>Author</th>
              <th>Price</th>
              <th>Rating</th>
              <th>Created</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            @for (build of builds(); track build.id) {
              <tr>
                <td class="font-semibold text-gray-900">{{ build.title }}</td>
                <td><bb-badge variant="secondary" [pill]="true">{{ build.use_case }}</bb-badge></td>
                <td>
                  <a [routerLink]="['/users', build.author_username]" class="text-blue-600 hover:underline">
                    {{ build.author_username }}
                  </a>
                </td>
                <td class="font-semibold">{{ build.total_price_pln }} PLN</td>
                <td><bb-star-rating [value]="build.avg_rating ?? 0" size="sm" /></td>
                <td class="text-gray-500 text-xs">{{ build.created_at | date: 'mediumDate' }}</td>
                <td class="text-right">
                  <a [routerLink]="['/builds', build.slug]" class="bs-btn bs-btn-outline-primary bs-btn-sm">
                    View
                  </a>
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
export class BuildsListComponent implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly loading = signal(true);
  readonly builds = signal<BuildListItem[]>([]);
  readonly totalCount = signal(0);
  readonly page = signal(1);
  readonly viewMode = signal<'grid' | 'table'>('grid');

  search = '';
  useCase = '';

  ngOnInit(): void {
    this.loadBuilds();
  }

  loadBuilds(): void {
    this.loading.set(true);
    this.api
      .getBuilds({
        search: this.search.trim() || undefined,
        use_case: this.useCase || undefined,
        page: this.page(),
      })
      .subscribe({
        next: (res) => {
          this.builds.set(res.results);
          this.totalCount.set(res.count);
          this.loading.set(false);
        },
        error: () => this.loading.set(false),
      });
  }

  applyFilters(): void {
    this.page.set(1);
    this.loadBuilds();
  }

  hasActiveFilters(): boolean {
    return Boolean(this.search.trim() || this.useCase);
  }

  resetFilters(): void {
    this.search = '';
    this.useCase = '';
    this.page.set(1);
    this.loadBuilds();
  }

  promptCreateBuild(): void {
    if (this.auth.isAuthenticated()) {
      this.router.navigate(['/builds/new']);
    } else {
      this.router.navigate(['/login'], { queryParams: { next: '/builds/new' } });
    }
  }

  goToRegister(): void {
    this.router.navigate(['/register'], { queryParams: { next: '/builds/new' } });
  }

  onPageChange(nextPage: number): void {
    this.page.set(nextPage);
    this.loadBuilds();
  }
}
