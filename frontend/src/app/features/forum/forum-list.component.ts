import { Component, OnInit, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { ForumCategory, ThreadListItem } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { PaginationComponent } from '../../shared/components/pagination/pagination.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';
import { ModalComponent } from '../../shared/components/modal/modal.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-forum-list',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    DatePipe,
    BadgeComponent,
    SkeletonComponent,
    PaginationComponent,
    EmptyStateComponent,
    ModalComponent,
    AlertComponent,
  ],
  template: `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">Community Forum</h1>
        <p class="text-sm text-gray-600">Ask for build advice, compare parts, and share hardware tips.</p>
      </div>
      @if (auth.isAuthenticated()) {
        <button type="button" class="bs-btn bs-btn-primary bs-btn-sm" (click)="newThreadOpen.set(true)">
          + New Thread
        </button>
      }
    </div>

    <div class="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-6">
      <!-- Categories Sidebar -->
      <aside class="lg:col-span-3 flex flex-col">
        <div class="bs-card flex-1">
          <div class="bs-card-header text-sm flex items-center justify-between gap-2">
            <span>Categories</span>
            @if (auth.isAuthenticated()) {
              <button
                type="button"
                class="text-xs font-semibold text-blue-600 hover:underline cursor-pointer"
                (click)="openNewCategoryModal()"
              >
                + New
              </button>
            } @else {
              <a
                routerLink="/login"
                [queryParams]="{ next: '/forum' }"
                class="text-xs font-semibold text-blue-600 hover:underline"
              >
                Sign in
              </a>
            }
          </div>
          <div class="divide-y divide-gray-100">
            <button
              type="button"
              class="w-full text-left px-4 py-2.5 text-sm flex items-center justify-between hover:bg-gray-50 cursor-pointer transition-colors"
              [class.font-semibold]="selectedCategory === ''"
              [class.text-blue-600]="selectedCategory === ''"
              (click)="selectCategory('')"
            >
              <span>All Topics</span>
            </button>
            @for (cat of categories(); track cat.id) {
              <button
                type="button"
                class="w-full text-left px-4 py-2.5 text-sm flex items-center justify-between hover:bg-gray-50 cursor-pointer transition-colors"
                [class.font-semibold]="selectedCategory === cat.slug"
                [class.text-blue-600]="selectedCategory === cat.slug"
                (click)="selectCategory(cat.slug)"
              >
                <span>{{ cat.name }}</span>
                <bb-badge variant="light" [pill]="true">{{ cat.threads_count }}</bb-badge>
              </button>
            }
          </div>
        </div>
      </aside>

      <!-- Threads Main -->
      <div class="lg:col-span-9 flex flex-col gap-4">
        <div class="bs-card bs-card-body">
          <div class="flex gap-2">
            <input
              type="search"
              class="bs-form-control"
              placeholder="Search threads..."
              [(ngModel)]="search"
              (keyup.enter)="applyFilters()"
            />
            <button type="button" class="bs-btn bs-btn-primary shrink-0" (click)="applyFilters()">
              Search
            </button>
          </div>
        </div>

        @if (loading()) {
          <bb-skeleton class="flex-1 flex flex-col" variant="list" [count]="6" />
        } @else if (threads().length === 0) {
          @if (hasActiveFilters()) {
            <bb-empty-state
              class="flex-1 flex flex-col"
              icon="forum"
              title="No matching threads found"
              description="Try clearing your search or category filter, or start a new discussion."
              actionLabel="Clear Filters"
              [secondaryActionLabel]="
                auth.isAuthenticated() ? '+ Create New Thread' : 'Sign in to Create a Post'
              "
              (action)="resetFilters()"
              (secondaryAction)="promptCreateThread()"
            />
          } @else {
            <bb-empty-state
              class="flex-1 flex flex-col"
              icon="forum"
              title="No threads yet"
              [description]="
                auth.isAuthenticated()
                  ? 'Start the first discussion to ask for build advice, compare parts, or share hardware tips.'
                  : 'Sign in to create the first thread and kick off the community discussion.'
              "
              [actionLabel]="
                auth.isAuthenticated() ? '+ Create New Thread' : 'Sign in to Create a Post'
              "
              [secondaryActionLabel]="auth.isAuthenticated() ? undefined : 'Create an Account'"
              (action)="promptCreateThread()"
              (secondaryAction)="goToRegister()"
            />
          }
        } @else {
          <div class="bs-card divide-y divide-gray-200 flex-1">
            @for (thread of threads(); track thread.id) {
              <a
                [routerLink]="['/forum', thread.slug]"
                class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-5 py-4 hover:bg-gray-50 transition-colors"
              >
                <div>
                  <div class="flex items-center gap-2 flex-wrap mb-1">
                    @if (thread.is_pinned) {
                      <bb-badge variant="warning">Pinned</bb-badge>
                    }
                    @if (thread.is_locked) {
                      <bb-badge variant="dark">Locked</bb-badge>
                    }
                    <bb-badge variant="secondary">{{ thread.category_name }}</bb-badge>
                    <span class="font-semibold text-gray-900">{{ thread.title }}</span>
                  </div>
                  <div class="text-xs text-gray-500">
                    by {{ thread.author_username }} &middot; {{ thread.created_at | date: 'medium' }}
                  </div>
                </div>
                <div class="text-xs text-gray-500 shrink-0">
                  {{ thread.posts_count }} replies &middot; {{ thread.views_count }} views
                </div>
              </a>
            }
          </div>
        }

        <bb-pagination
          [currentPage]="page()"
          [totalItems]="totalCount()"
          (pageChange)="onPageChange($event)"
        />
      </div>
    </div>

    <!-- New Thread Modal -->
    <bb-modal [open]="newThreadOpen()" title="Start a New Thread" (closed)="newThreadOpen.set(false)">
      <form (ngSubmit)="createThread()" class="space-y-4">
        <div>
          <div class="flex items-center justify-between mb-1">
            <label class="bs-form-label !mb-0" for="thread-cat">Category</label>
            <button
              type="button"
              class="text-xs font-semibold text-blue-600 hover:underline cursor-pointer"
              (click)="toggleInlineCategoryCreator()"
            >
              {{ inlineCategoryOpen() ? 'Cancel new category' : '+ Create new category' }}
            </button>
          </div>
          <select id="thread-cat" name="category" class="bs-form-select" required [(ngModel)]="newCategoryId">
            <option [ngValue]="null" disabled>
              {{ categories().length === 0 ? 'No categories yet — create one below' : 'Select a category...' }}
            </option>
            @for (cat of categories(); track cat.id) {
              <option [ngValue]="cat.id">{{ cat.name }}</option>
            }
          </select>

          @if (inlineCategoryOpen()) {
            <div class="mt-3 p-3 rounded-md bg-gray-50 border border-gray-200 space-y-2.5">
              <div class="text-xs font-semibold text-gray-800">Propose a New Category</div>
              @if (categoryError()) {
                <bb-alert variant="warning" [dismissible]="true" (closed)="clearCategoryError()">
                  <div class="space-y-2">
                    <p>{{ categoryError() }}</p>
                    @if (similarCategory()) {
                      <button
                        type="button"
                        class="bs-btn bs-btn-primary bs-btn-sm"
                        (click)="chooseSimilarCategory(similarCategory()!, true)"
                      >
                        Select {{ similarCategory()!.name }}
                      </button>
                    }
                  </div>
                </bb-alert>
              }
              <input
                type="text"
                name="inlineCatName"
                class="bs-form-control"
                [(ngModel)]="newCategoryName"
                placeholder="Category name (e.g., Build Advice, Cooling & Airflow)"
              />
              <input
                type="text"
                name="inlineCatDesc"
                class="bs-form-control"
                [(ngModel)]="newCategoryDescription"
                placeholder="Short description (optional)"
              />
              <button
                type="button"
                class="bs-btn bs-btn-secondary bs-btn-sm"
                [disabled]="creatingCategory() || !newCategoryName.trim()"
                (click)="submitNewCategory(true)"
              >
                {{ creatingCategory() ? 'Checking & creating...' : 'Create Category' }}
              </button>
            </div>
          }
        </div>
        <div>
          <label class="bs-form-label" for="thread-title">Title</label>
          <input
            id="thread-title"
            name="title"
            type="text"
            class="bs-form-control"
            required
            [(ngModel)]="newTitle"
            placeholder="Summarize your question or topic"
          />
        </div>
        <div>
          <label class="bs-form-label" for="thread-content">Content</label>
          <textarea
            id="thread-content"
            name="content"
            rows="5"
            class="bs-form-control"
            required
            [(ngModel)]="newContent"
            placeholder="Provide full details (budget, current specs, goals)..."
          ></textarea>
        </div>
        <div class="flex justify-end gap-2">
          <button type="button" class="bs-btn bs-btn-outline-secondary" (click)="newThreadOpen.set(false)">
            Cancel
          </button>
          <button type="submit" class="bs-btn bs-btn-primary" [disabled]="creating()">
            {{ creating() ? 'Creating...' : 'Create Thread' }}
          </button>
        </div>
      </form>
    </bb-modal>

    <!-- New Category Modal (from sidebar) -->
    <bb-modal [open]="newCategoryModalOpen()" title="Create Forum Category" (closed)="newCategoryModalOpen.set(false)">
      <form (ngSubmit)="submitNewCategory(false)" class="space-y-4">
        <p class="text-sm text-gray-600">
          Categories are automatically checked for clarity, relevance to PC building, and duplicates.
        </p>
        @if (categoryError()) {
          <bb-alert variant="warning" [dismissible]="true" (closed)="clearCategoryError()">
            <div class="space-y-2">
              <p>{{ categoryError() }}</p>
              @if (similarCategory()) {
                <button
                  type="button"
                  class="bs-btn bs-btn-primary bs-btn-sm"
                  (click)="chooseSimilarCategory(similarCategory()!, false)"
                >
                  Select {{ similarCategory()!.name }}
                </button>
              }
            </div>
          </bb-alert>
        }
        <div>
          <label class="bs-form-label" for="cat-name">Category Name</label>
          <input
            id="cat-name"
            name="catName"
            type="text"
            class="bs-form-control"
            required
            [(ngModel)]="newCategoryName"
            placeholder="e.g., GPU Discussions, Troubleshooting, Build Advice"
          />
        </div>
        <div>
          <label class="bs-form-label" for="cat-desc">Description (optional)</label>
          <textarea
            id="cat-desc"
            name="catDesc"
            rows="3"
            class="bs-form-control"
            [(ngModel)]="newCategoryDescription"
            placeholder="What kinds of discussions belong in this category?"
          ></textarea>
        </div>
        <div class="flex justify-end gap-2">
          <button type="button" class="bs-btn bs-btn-outline-secondary" (click)="newCategoryModalOpen.set(false)">
            Cancel
          </button>
          <button
            type="submit"
            class="bs-btn bs-btn-primary"
            [disabled]="creatingCategory() || !newCategoryName.trim()"
          >
            {{ creatingCategory() ? 'Checking & creating...' : 'Create Category' }}
          </button>
        </div>
      </form>
    </bb-modal>
  `,
})
export class ForumListComponent implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly loading = signal(true);
  readonly categories = signal<ForumCategory[]>([]);
  readonly threads = signal<ThreadListItem[]>([]);
  readonly totalCount = signal(0);
  readonly page = signal(1);
  readonly newThreadOpen = signal(false);
  readonly creating = signal(false);
  readonly newCategoryModalOpen = signal(false);
  readonly inlineCategoryOpen = signal(false);
  readonly creatingCategory = signal(false);
  readonly categoryError = signal<string | null>(null);
  readonly similarCategory = signal<ForumCategory | null>(null);

  selectedCategory = '';
  search = '';
  newCategoryId: number | null = null;
  newTitle = '';
  newContent = '';
  newCategoryName = '';
  newCategoryDescription = '';
  private handledNewQueryParam = false;

  constructor() {
    effect(() => {
      if (this.handledNewQueryParam || this.auth.isLoading()) return;
      if (this.route.snapshot.queryParamMap.get('new') !== '1') return;

      this.handledNewQueryParam = true;
      if (this.auth.isAuthenticated()) {
        this.newThreadOpen.set(true);
      } else {
        this.router.navigate(['/login'], { queryParams: { next: '/forum?new=1' } });
      }
    });
  }

  ngOnInit(): void {
    this.api.getForumCategories().subscribe({
      next: (res) => {
        this.categories.set(res.results);
        if (res.results.length > 0) {
          this.newCategoryId = res.results[0].id;
        } else {
          this.inlineCategoryOpen.set(true);
        }
      },
    });
    this.loadThreads();
  }

  hasActiveFilters(): boolean {
    return Boolean(this.selectedCategory || this.search.trim());
  }

  resetFilters(): void {
    this.selectedCategory = '';
    this.search = '';
    this.page.set(1);
    this.loadThreads();
  }

  promptCreateThread(): void {
    if (this.auth.isAuthenticated()) {
      this.newThreadOpen.set(true);
    } else {
      this.router.navigate(['/login'], { queryParams: { next: '/forum?new=1' } });
    }
  }

  goToRegister(): void {
    this.router.navigate(['/register'], { queryParams: { next: '/forum?new=1' } });
  }

  openNewCategoryModal(): void {
    this.clearCategoryError();
    this.newCategoryName = '';
    this.newCategoryDescription = '';
    this.newCategoryModalOpen.set(true);
  }

  toggleInlineCategoryCreator(): void {
    this.clearCategoryError();
    this.inlineCategoryOpen.update((v) => !v);
  }

  clearCategoryError(): void {
    this.categoryError.set(null);
    this.similarCategory.set(null);
  }

  chooseSimilarCategory(cat: ForumCategory, fromThreadModal: boolean): void {
    this.clearCategoryError();
    if (fromThreadModal) {
      this.newCategoryId = cat.id;
      this.inlineCategoryOpen.set(false);
    } else {
      this.newCategoryModalOpen.set(false);
      this.selectCategory(cat.slug);
    }
    this.toast.info(`Selected category "${cat.name}".`);
  }

  submitNewCategory(fromThreadModal: boolean): void {
    const name = this.newCategoryName.trim();
    if (!name) return;
    this.clearCategoryError();
    this.creatingCategory.set(true);

    this.api
      .createForumCategory({
        name,
        description: this.newCategoryDescription.trim(),
      })
      .subscribe({
        next: (created) => {
          this.creatingCategory.set(false);
          this.categories.update((list) => [...list, created]);
          this.newCategoryName = '';
          this.newCategoryDescription = '';
          this.toast.success(`Category "${created.name}" created!`);
          if (fromThreadModal) {
            this.newCategoryId = created.id;
            this.inlineCategoryOpen.set(false);
          } else {
            this.newCategoryModalOpen.set(false);
            this.selectCategory(created.slug);
          }
        },
        error: (err) => {
          this.creatingCategory.set(false);
          const similar = err?.error?.similar_category as ForumCategory | undefined;
          if (similar) {
            this.similarCategory.set(similar);
          }
          this.categoryError.set(
            err?.error?.detail || 'Could not create category. Please try a different name.'
          );
        },
      });
  }

  loadThreads(): void {
    this.loading.set(true);
    this.api
      .getThreads({
        category: this.selectedCategory || undefined,
        search: this.search.trim() || undefined,
        page: this.page(),
      })
      .subscribe({
        next: (res) => {
          this.threads.set(res.results);
          this.totalCount.set(res.count);
          this.loading.set(false);
        },
        error: () => this.loading.set(false),
      });
  }

  selectCategory(slug: string): void {
    this.selectedCategory = slug;
    this.page.set(1);
    this.loadThreads();
  }

  applyFilters(): void {
    this.page.set(1);
    this.loadThreads();
  }

  onPageChange(nextPage: number): void {
    this.page.set(nextPage);
    this.loadThreads();
  }

  createThread(): void {
    if (!this.newCategoryId || !this.newTitle.trim() || !this.newContent.trim()) return;
    this.creating.set(true);
    const slug =
      this.newTitle
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/(^-|-$)/g, '') +
      '-' +
      Date.now().toString(36).slice(-4);

    this.api
      .createThread({
        category: this.newCategoryId,
        title: this.newTitle.trim(),
        slug,
        content: this.newContent.trim(),
      })
      .subscribe({
        next: (created) => {
          this.creating.set(false);
          this.newThreadOpen.set(false);
          this.newTitle = '';
          this.newContent = '';
          this.toast.success('Thread created! (+20 XP)');
          this.router.navigate(['/forum', created.slug]);
        },
        error: () => {
          this.creating.set(false);
          this.toast.error('Could not create thread.');
        },
      });
  }
}
