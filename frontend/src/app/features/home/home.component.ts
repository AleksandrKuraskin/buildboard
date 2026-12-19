import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import {
  BuildListItem,
  ForumCategory,
  PartListItem,
  ThreadListItem,
  UserPublic,
} from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';
import { PaginationComponent } from '../../shared/components/pagination/pagination.component';

@Component({
  selector: 'bb-home',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    DatePipe,
    BadgeComponent,
    SkeletonComponent,
    StarRatingComponent,
    EmptyStateComponent,
    PaginationComponent,
  ],
  template: `
    <!-- Compact Community Header Strip (Reddit / HLTV style) -->
    <section class="bs-jumbotron px-4 sm:px-6 py-3 mb-5">
      <div class="flex flex-col md:flex-row md:items-center md:justify-between gap-2.5">
        <div class="min-w-0 flex items-center gap-2.5 flex-wrap">
          <h1 class="text-lg sm:text-xl font-bold tracking-tight leading-snug">
            BuildBoard Community
          </h1>
          <span class="hidden sm:inline text-blue-200/70">|</span>
          <p class="text-xs sm:text-sm text-blue-100 truncate">
            PC hardware forum, Polish retail price tracker &amp; custom rigs.
          </p>
        </div>

        <div class="flex items-center flex-wrap gap-x-4 gap-y-2 shrink-0">
          <div class="hidden sm:flex items-center gap-3 text-xs text-blue-100">
            <span><strong class="text-white font-semibold">{{ threadsCount() }}</strong> threads</span>
            <span class="text-blue-200/50">&middot;</span>
            <span><strong class="text-white font-semibold">{{ buildsCount() }}</strong> builds</span>
            <span class="text-blue-200/50">&middot;</span>
            <span><strong class="text-white font-semibold">{{ partsCount() }}</strong> parts</span>
          </div>
          <div class="flex items-center gap-2">
            @if (auth.isAuthenticated()) {
              <button
                type="button"
                class="bs-btn bs-btn-light bs-btn-sm font-semibold"
                (click)="startNewThread()"
              >
                + New Thread
              </button>
            }
            <a routerLink="/calculator" class="bs-btn bs-btn-outline-light bs-btn-sm">
              AI Calculator
            </a>
          </div>
        </div>
      </div>
    </section>

    <!-- Category Pills for Mobile / Medium screens (shown when left rail is hidden) -->
    <div class="xl:hidden flex items-center gap-1.5 overflow-x-auto pb-2 mb-4">
      <button
        type="button"
        class="px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border cursor-pointer transition-colors"
        [class.bg-blue-600]="selectedCategory() === ''"
        [class.text-white]="selectedCategory() === ''"
        [class.border-blue-600]="selectedCategory() === ''"
        [class.bg-white]="selectedCategory() !== ''"
        [class.text-gray-700]="selectedCategory() !== ''"
        [class.border-gray-200]="selectedCategory() !== ''"
        (click)="selectCategory('')"
      >
        All Topics
      </button>
      @for (cat of categories(); track cat.id) {
        <button
          type="button"
          class="px-3 py-1.5 rounded-full text-xs font-semibold whitespace-nowrap border cursor-pointer transition-colors"
          [class.bg-blue-600]="selectedCategory() === cat.slug"
          [class.text-white]="selectedCategory() === cat.slug"
          [class.border-blue-600]="selectedCategory() === cat.slug"
          [class.bg-white]="selectedCategory() !== cat.slug"
          [class.text-gray-700]="selectedCategory() !== cat.slug"
          [class.border-gray-200]="selectedCategory() !== cat.slug"
          (click)="selectCategory(cat.slug)"
        >
          {{ cat.name }}
          <span class="opacity-75 ml-1">({{ cat.threads_count }})</span>
        </button>
      }
    </div>

    <!-- 3-Column Community Portal Grid (HLTV / Reddit layout) -->
    <div class="flex-1 grid grid-cols-1 lg:grid-cols-12 xl:grid-cols-[215px_minmax(0,1fr)_310px] gap-5">
      <!-- Left Rail (xl+): Forum Topics & Tools -->
      <aside class="hidden xl:flex xl:flex-col gap-4">
        <div class="bs-card">
          <div class="bs-card-header text-xs uppercase tracking-wider text-gray-600 flex items-center justify-between">
            <span>Forum Topics</span>
            <a routerLink="/forum" class="text-blue-600 hover:underline normal-case font-semibold">
              All
            </a>
          </div>
          <div class="divide-y divide-gray-100">
            <button
              type="button"
              class="w-full text-left px-3.5 py-2 text-sm flex items-center justify-between hover:bg-gray-50 cursor-pointer transition-colors"
              [class.font-semibold]="selectedCategory() === ''"
              [class.text-blue-600]="selectedCategory() === ''"
              [class.bg-blue-50]="selectedCategory() === ''"
              (click)="selectCategory('')"
            >
              <span>All Topics</span>
              <span class="text-xs text-gray-400">{{ threadsCount() }}</span>
            </button>
            @for (cat of categories(); track cat.id) {
              <button
                type="button"
                class="w-full text-left px-3.5 py-2 text-sm flex items-center justify-between gap-2 hover:bg-gray-50 cursor-pointer transition-colors"
                [class.font-semibold]="selectedCategory() === cat.slug"
                [class.text-blue-600]="selectedCategory() === cat.slug"
                [class.bg-blue-50]="selectedCategory() === cat.slug"
                (click)="selectCategory(cat.slug)"
              >
                <span class="truncate">{{ cat.name }}</span>
                <bb-badge variant="light" [pill]="true">{{ cat.threads_count }}</bb-badge>
              </button>
            } @empty {
              <div class="px-3.5 py-3 text-xs text-gray-500 space-y-1.5">
                <p>No forum topics yet.</p>
                <button
                  type="button"
                  class="font-semibold text-blue-600 hover:underline cursor-pointer"
                  (click)="startNewThread()"
                >
                  {{ auth.isAuthenticated() ? '+ Create first topic' : 'Sign in to create a topic' }}
                </button>
              </div>
            }
          </div>
        </div>

        <div class="bs-card">
          <div class="bs-card-header text-xs uppercase tracking-wider text-gray-600">
            Tools &amp; Resources
          </div>
          <div class="divide-y divide-gray-100 text-sm">
            <a
              routerLink="/parts"
              class="flex items-center justify-between gap-2 px-3.5 py-2.5 text-gray-700 hover:bg-gray-50 hover:text-blue-600 transition-colors"
            >
              <div>
                <div class="font-medium">Parts Database</div>
                <div class="text-xs text-gray-500">Live Polish retail prices</div>
              </div>
              @if (partsCount() > 0) {
                <bb-badge variant="light" [pill]="true">{{ partsCount() }}</bb-badge>
              }
            </a>
            <a
              routerLink="/parts/compare"
              class="block px-3.5 py-2.5 text-gray-700 hover:bg-gray-50 hover:text-blue-600 transition-colors"
            >
              <div class="font-medium">Compare Parts</div>
              <div class="text-xs text-gray-500">Specs &amp; benchmarks</div>
            </a>
            <a
              routerLink="/calculator"
              class="block px-3.5 py-2.5 text-gray-700 hover:bg-gray-50 hover:text-blue-600 transition-colors"
            >
              <div class="font-medium">AI Build Calculator</div>
              <div class="text-xs text-gray-500">Optimize your PLN budget</div>
            </a>
            <a
              routerLink="/leaderboard"
              class="block px-3.5 py-2.5 text-gray-700 hover:bg-gray-50 hover:text-blue-600 transition-colors"
            >
              <div class="font-medium">Leaderboard</div>
              <div class="text-xs text-gray-500">Top community builders</div>
            </a>
          </div>
        </div>
      </aside>

      <!-- Center Main Column: Forum Discussions (Primary Feature) -->
      <section class="lg:col-span-8 xl:col-span-1 min-w-0 flex flex-col gap-3">
        <!-- Quick Create Post Bar (Reddit-style when signed in) -->
        @if (auth.isAuthenticated()) {
          <div class="bs-card px-4 py-2.5 flex items-center justify-between gap-3">
            <button
              type="button"
              class="flex-1 text-left px-3.5 py-2 rounded-md bg-gray-50 hover:bg-gray-100 border border-gray-200 text-sm text-gray-500 cursor-pointer transition-colors"
              (click)="startNewThread()"
            >
              Start a discussion, ask for PC build advice, or share a hardware tip...
            </button>
            <button
              type="button"
              class="bs-btn bs-btn-primary bs-btn-sm shrink-0"
              (click)="startNewThread()"
            >
              + New Thread
            </button>
          </div>
        }

        <!-- Forum Feed Header & Search -->
        <div class="bs-card px-4 py-3">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div class="flex items-center gap-2 min-w-0">
              <h2 class="text-base font-bold text-gray-900 truncate">
                {{ activeCategoryName() }}
              </h2>
              <span class="text-xs text-gray-500 shrink-0">({{ totalThreads() }})</span>
            </div>

            <div class="flex items-center gap-2 w-full sm:w-auto">
              <input
                type="search"
                class="bs-form-control !py-1.5 !text-sm sm:w-56"
                placeholder="Search discussions..."
                [(ngModel)]="search"
                (keyup.enter)="applySearch()"
              />
              <button
                type="button"
                class="bs-btn bs-btn-primary bs-btn-sm shrink-0"
                (click)="applySearch()"
              >
                Search
              </button>
              <a
                routerLink="/forum"
                class="hidden sm:inline-flex bs-btn bs-btn-outline-secondary bs-btn-sm shrink-0"
              >
                Full Forum
              </a>
            </div>
          </div>
        </div>

        <!-- Forum Thread Feed -->
        @if (loadingThreads()) {
          <bb-skeleton class="flex-1 flex flex-col" variant="list" [count]="6" />
        } @else if (threads().length === 0) {
          @if (hasActiveFilters()) {
            <bb-empty-state
              class="flex-1 flex flex-col"
              icon="forum"
              title="No matching threads found"
              description="Try clearing your search or topic filter, or start a new discussion."
              actionLabel="Clear Filters"
              [secondaryActionLabel]="
                auth.isAuthenticated() ? '+ Create New Thread' : 'Sign in to Create a Post'
              "
              (action)="resetFilters()"
              (secondaryAction)="startNewThread()"
            />
          } @else {
            <bb-empty-state
              class="flex-1 flex flex-col"
              icon="forum"
              title="No threads yet"
              [description]="
                auth.isAuthenticated()
                  ? 'Be the first to start a hardware discussion, ask for build feedback, or troubleshoot a rig.'
                  : 'Sign in to create the first thread, ask for build advice, and start the community discussion.'
              "
              [actionLabel]="
                auth.isAuthenticated() ? '+ Create New Thread' : 'Sign in to Create a Post'
              "
              [secondaryActionLabel]="auth.isAuthenticated() ? undefined : 'Create an Account'"
              (action)="startNewThread()"
              (secondaryAction)="goToRegister('/forum?new=1')"
            />
          }
        } @else {
          <div class="bs-card divide-y divide-gray-200 flex-1">
            @for (thread of threads(); track thread.id) {
              <a
                [routerLink]="['/forum', thread.slug]"
                class="group flex items-start sm:items-center gap-3.5 px-4 py-3 hover:bg-gray-50 transition-colors"
              >
                <div
                  class="w-12 shrink-0 flex flex-col items-center justify-center rounded-md bg-gray-50 border border-gray-200 py-1.5 text-center group-hover:border-blue-200 group-hover:bg-blue-50 transition-colors"
                >
                  <span class="text-sm font-bold text-gray-800 group-hover:text-blue-700 leading-tight">
                    {{ thread.posts_count }}
                  </span>
                  <span class="text-[10px] uppercase tracking-wide text-gray-500 leading-tight">
                    {{ thread.posts_count === 1 ? 'reply' : 'replies' }}
                  </span>
                </div>

                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-1.5 flex-wrap">
                    @if (thread.is_pinned) {
                      <bb-badge variant="warning">Pinned</bb-badge>
                    }
                    @if (thread.is_locked) {
                      <bb-badge variant="dark">Locked</bb-badge>
                    }
                    <bb-badge variant="secondary">{{ thread.category_name }}</bb-badge>
                    <span
                      class="font-semibold text-gray-900 group-hover:text-blue-600 transition-colors leading-snug break-words"
                    >
                      {{ thread.title }}
                    </span>
                  </div>
                  <div class="text-xs text-gray-500 mt-1 flex items-center flex-wrap gap-x-2 gap-y-0.5">
                    <span>
                      by <strong class="font-medium text-gray-700">{{ thread.author_username }}</strong>
                    </span>
                    <span>&middot;</span>
                    <span>{{ thread.created_at | date: 'mediumDate' }}</span>
                    <span>&middot;</span>
                    <span>{{ thread.views_count }} views</span>
                  </div>
                </div>
              </a>
            }
          </div>

          <bb-pagination
            [currentPage]="page()"
            [totalItems]="totalThreads()"
            (pageChange)="onPageChange($event)"
          />
        }

        <!-- Tracked Hardware & Live Prices Strip -->
        @if (parts().length > 0) {
          <div class="bs-card mt-1">
            <div class="bs-card-header flex items-center justify-between gap-2 text-sm">
              <span class="font-bold text-gray-900">Tracked Hardware &amp; Live Prices</span>
              <a routerLink="/parts" class="text-xs font-semibold text-blue-600 hover:underline">
                Browse all {{ partsCount() }} parts &rarr;
              </a>
            </div>
            <div class="divide-y divide-gray-100">
              @for (part of parts(); track part.id) {
                <a
                  [routerLink]="['/parts', part.slug]"
                  class="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-gray-50 transition-colors text-sm"
                >
                  <div class="flex items-center gap-2.5 min-w-0">
                    <bb-badge variant="secondary">{{ part.category.toUpperCase() }}</bb-badge>
                    <span class="font-medium text-gray-900 truncate">{{ part.name }}</span>
                    <span class="hidden sm:inline text-xs text-gray-400 shrink-0">{{ part.manufacturer }}</span>
                  </div>
                  <div class="flex items-center gap-3 shrink-0">
                    @if (part.benchmark_score) {
                      <span class="hidden md:inline text-xs text-gray-500">
                        Score: <strong class="text-gray-700">{{ part.benchmark_score }}</strong>
                      </span>
                    }
                    <span class="font-bold text-blue-600 text-xs sm:text-sm">
                      {{ part.lowest_price_pln ? part.lowest_price_pln + ' PLN' : 'Check offers' }}
                    </span>
                  </div>
                </a>
              }
            </div>
          </div>
        }
      </section>

      <!-- Right Sidebar: Community Builds (Put Aside) & Community Rail -->
      <aside class="lg:col-span-4 xl:col-span-1 flex flex-col gap-4">
        <!-- Community Builds Sidebar Widget -->
        <div class="bs-card">
          <div class="bs-card-header flex items-center justify-between gap-2 text-sm">
            <span class="font-bold text-gray-900">Community Builds</span>
            <a routerLink="/builds" class="text-xs font-semibold text-blue-600 hover:underline">
              View all &rarr;
            </a>
          </div>

          @if (loadingBuilds()) {
            <div class="p-3.5 space-y-3">
              @for (item of [1, 2, 3, 4]; track item) {
                <div class="flex items-center gap-3">
                  <div class="bb-skeleton h-12 w-16 rounded shrink-0"></div>
                  <div class="flex-1 space-y-1.5">
                    <div class="bb-skeleton h-3.5 w-4/5"></div>
                    <div class="bb-skeleton h-3 w-3/5"></div>
                  </div>
                </div>
              }
            </div>
          } @else if (builds().length === 0) {
            <div class="p-5 text-center space-y-2.5">
              <p class="text-sm text-gray-600">No builds published yet.</p>
              <button
                type="button"
                class="bs-btn bs-btn-outline-primary bs-btn-sm"
                (click)="goToCreateBuild()"
              >
                {{ auth.isAuthenticated() ? '+ Share First Build' : 'Sign in to Share a Build' }}
              </button>
            </div>
          } @else {
            <div class="divide-y divide-gray-100">
              @for (build of builds(); track build.id) {
                <a
                  [routerLink]="['/builds', build.slug]"
                  class="group flex items-start gap-3 px-3.5 py-3 hover:bg-gray-50 transition-colors"
                >
                  <div
                    class="w-16 h-12 rounded-md bg-gradient-to-br from-slate-100 to-slate-200 border border-gray-200 flex items-center justify-center overflow-hidden shrink-0"
                  >
                    @if (build.cover_image) {
                      <img
                        [src]="build.cover_image"
                        [alt]="build.title"
                        class="w-full h-full object-cover"
                      />
                    } @else {
                      <span class="text-[10px] font-bold uppercase tracking-wider text-slate-400 px-1 text-center leading-tight">
                        {{ build.use_case }}
                      </span>
                    }
                  </div>

                  <div class="min-w-0 flex-1">
                    <div class="flex items-start justify-between gap-2">
                      <h3
                        class="text-sm font-semibold text-gray-900 group-hover:text-blue-600 transition-colors line-clamp-1"
                      >
                        {{ build.title }}
                      </h3>
                      <span class="text-xs font-bold text-blue-600 shrink-0">
                        {{ build.total_price_pln }} PLN
                      </span>
                    </div>

                    <div class="flex items-center justify-between gap-2 text-xs text-gray-500 mt-0.5">
                      <span class="truncate">by {{ build.author_username }}</span>
                      <bb-badge variant="light" [pill]="true">{{ build.use_case }}</bb-badge>
                    </div>

                    <div class="flex items-center justify-between gap-2 mt-1 text-[11px] text-gray-400">
                      <bb-star-rating [value]="build.avg_rating ?? 0" size="sm" />
                      <span>{{ build.comments_count }} comments</span>
                    </div>
                  </div>
                </a>
              }
            </div>
          }

          <div class="bs-card-footer">
            <button
              type="button"
              class="bs-btn bs-btn-sm w-full"
              [class.bs-btn-primary]="auth.isAuthenticated()"
              [class.bs-btn-outline-primary]="!auth.isAuthenticated()"
              (click)="goToCreateBuild()"
            >
              {{ auth.isAuthenticated() ? '+ Share Your Build' : 'Sign in to Share a Build' }}
            </button>
          </div>
        </div>

        <!-- Top Contributors Mini-Leaderboard (HLTV style) -->
        @if (topUsers().length > 0) {
          <div class="bs-card">
            <div class="bs-card-header flex items-center justify-between gap-2 text-sm">
              <span class="font-bold text-gray-900">Top Contributors</span>
              <a routerLink="/leaderboard" class="text-xs font-semibold text-blue-600 hover:underline">
                Rankings &rarr;
              </a>
            </div>
            <div class="divide-y divide-gray-100">
              @for (user of topUsers(); track user.id; let idx = $index) {
                <a
                  [routerLink]="['/users', user.username]"
                  class="flex items-center justify-between gap-2 px-3.5 py-2.5 text-sm hover:bg-gray-50 transition-colors"
                >
                  <div class="flex items-center gap-2.5 min-w-0">
                    <span class="text-xs font-bold text-gray-400 w-5 shrink-0">#{{ idx + 1 }}</span>
                    <span class="font-medium text-gray-900 truncate">{{ user.username }}</span>
                  </div>
                  <div class="flex items-center gap-2 shrink-0">
                    <bb-badge variant="primary" [pill]="true">Lvl {{ user.level }}</bb-badge>
                    <span class="text-xs font-semibold text-gray-600">{{ user.xp }} XP</span>
                  </div>
                </a>
              }
            </div>
          </div>
        }

        <!-- Community About / Join Card (Reddit-style right rail) -->
        @if (!auth.isAuthenticated()) {
          <div class="bs-card">
            <div class="bs-card-header text-sm font-bold text-gray-900">
              About BuildBoard
            </div>
            <div class="bs-card-body space-y-3">
              <p class="text-xs text-gray-600 leading-relaxed">
                Ask hardware questions, get PC build critiques, share your rig, and earn XP on the
                community leaderboard.
              </p>
              <div class="grid grid-cols-2 gap-2">
                <a
                  routerLink="/login"
                  [queryParams]="{ next: '/' }"
                  class="bs-btn bs-btn-primary bs-btn-sm w-full"
                >
                  Sign in
                </a>
                <a
                  routerLink="/register"
                  [queryParams]="{ next: '/' }"
                  class="bs-btn bs-btn-outline-primary bs-btn-sm w-full"
                >
                  Register
                </a>
              </div>
            </div>
          </div>
        }
      </aside>
    </div>
  `,
})
export class HomeComponent implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly loadingBuilds = signal(true);
  readonly loadingThreads = signal(true);
  readonly categories = signal<ForumCategory[]>([]);
  readonly builds = signal<BuildListItem[]>([]);
  readonly threads = signal<ThreadListItem[]>([]);
  readonly parts = signal<PartListItem[]>([]);
  readonly topUsers = signal<UserPublic[]>([]);

  readonly buildsCount = signal(0);
  readonly threadsCount = signal(0);
  readonly totalThreads = signal(0);
  readonly partsCount = signal(0);

  readonly selectedCategory = signal('');
  readonly page = signal(1);
  search = '';

  ngOnInit(): void {
    this.api.getForumCategories().subscribe({
      next: (res) => this.categories.set(res.results),
      error: () => this.categories.set([]),
    });

    this.loadThreads(true);

    this.api.getBuilds({ page: 1 }).subscribe({
      next: (res) => {
        this.builds.set(res.results.slice(0, 5));
        this.buildsCount.set(res.count);
        this.loadingBuilds.set(false);
      },
      error: () => this.loadingBuilds.set(false),
    });

    this.api.getParts({ page: 1 }).subscribe({
      next: (res) => {
        this.parts.set(res.results.slice(0, 5));
        this.partsCount.set(res.count);
      },
      error: () => {
        this.parts.set([]);
        this.partsCount.set(0);
      },
    });

    this.api.getLeaderboard('xp', 1).subscribe({
      next: (res) => this.topUsers.set(res.results.slice(0, 5)),
      error: () => this.topUsers.set([]),
    });
  }

  activeCategoryName(): string {
    const slug = this.selectedCategory();
    if (!slug) return 'Community Discussions';
    const match = this.categories().find((cat) => cat.slug === slug);
    return match ? match.name : 'Community Discussions';
  }

  hasActiveFilters(): boolean {
    return Boolean(this.selectedCategory() || this.search.trim());
  }

  loadThreads(updateGlobalCount = false): void {
    this.loadingThreads.set(true);
    this.api
      .getThreads({
        category: this.selectedCategory() || undefined,
        search: this.search.trim() || undefined,
        page: this.page(),
      })
      .subscribe({
        next: (res) => {
          this.threads.set(res.results);
          this.totalThreads.set(res.count);
          if (updateGlobalCount) {
            this.threadsCount.set(res.count);
          }
          this.loadingThreads.set(false);
        },
        error: () => this.loadingThreads.set(false),
      });
  }

  selectCategory(slug: string): void {
    this.selectedCategory.set(slug);
    this.page.set(1);
    this.loadThreads();
  }

  applySearch(): void {
    this.page.set(1);
    this.loadThreads();
  }

  resetFilters(): void {
    this.selectedCategory.set('');
    this.search = '';
    this.page.set(1);
    this.loadThreads();
  }

  onPageChange(nextPage: number): void {
    this.page.set(nextPage);
    this.loadThreads();
  }

  startNewThread(): void {
    if (this.auth.isAuthenticated()) {
      this.router.navigate(['/forum'], { queryParams: { new: 1 } });
    } else {
      this.router.navigate(['/login'], { queryParams: { next: '/forum?new=1' } });
    }
  }

  goToCreateBuild(): void {
    if (this.auth.isAuthenticated()) {
      this.router.navigate(['/builds/new']);
    } else {
      this.router.navigate(['/login'], { queryParams: { next: '/builds/new' } });
    }
  }

  goToRegister(next: string): void {
    this.router.navigate(['/register'], { queryParams: { next } });
  }
}
