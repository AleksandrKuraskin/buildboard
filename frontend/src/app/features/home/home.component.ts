import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { BuildListItem, ThreadListItem } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

@Component({
  selector: 'bb-home',
  standalone: true,
  imports: [RouterLink, DatePipe, BadgeComponent, SkeletonComponent, StarRatingComponent, EmptyStateComponent],
  template: `
    <section class="bs-jumbotron p-8 sm:p-12 mb-8">
      <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6">
        <div class="max-w-2xl">
          <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/15 text-xs font-semibold tracking-wide uppercase mb-4">
            PC Building Community &amp; Price Tracker
          </div>
          <h1 class="text-3xl sm:text-4xl font-bold tracking-tight mb-3">
            Build, Compare &amp; Share Your Dream PC
          </h1>
          <p class="text-blue-100 text-base sm:text-lg mb-6">
            Explore community builds, compare real-time prices across Polish retailers, get AI-powered
            budget recommendations, and earn XP as you help fellow builders.
          </p>
          <div class="flex flex-wrap gap-3">
            <a routerLink="/builds" class="bs-btn bs-btn-light bs-btn-lg">Browse Builds</a>
            <a routerLink="/calculator" class="bs-btn bs-btn-outline-light bs-btn-lg">
              Try AI Calculator
            </a>
            <a routerLink="/parts" class="bs-btn bs-btn-outline-light bs-btn-lg">Parts Database</a>
          </div>
        </div>

        <div class="grid grid-cols-2 gap-3 sm:min-w-[260px]">
          <div class="rounded-lg bg-white/10 p-4 border border-white/15">
            <div class="text-2xl font-bold">{{ buildsCount() }}</div>
            <div class="text-xs text-blue-100">Published Builds</div>
          </div>
          <div class="rounded-lg bg-white/10 p-4 border border-white/15">
            <div class="text-2xl font-bold">{{ threadsCount() }}</div>
            <div class="text-xs text-blue-100">Forum Threads</div>
          </div>
          <div class="rounded-lg bg-white/10 p-4 border border-white/15">
            <div class="text-2xl font-bold">{{ partsCount() }}</div>
            <div class="text-xs text-blue-100">Tracked Parts</div>
          </div>
          <div class="rounded-lg bg-white/10 p-4 border border-white/15">
            <div class="text-2xl font-bold">5+</div>
            <div class="text-xs text-blue-100">Polish Retailers</div>
          </div>
        </div>
      </div>
    </section>

    <!-- Featured Builds -->
    <section class="mb-10">
      <div class="flex items-center justify-between mb-4">
        <div>
          <h2 class="text-xl font-bold text-gray-900">Latest Community Builds</h2>
          <p class="text-sm text-gray-600">Recent custom rigs shared by BuildBoard members.</p>
        </div>
        <a routerLink="/builds" class="bs-btn bs-btn-outline-primary bs-btn-sm">View all builds &rarr;</a>
      </div>

      @if (loadingBuilds()) {
        <bb-skeleton variant="card" [count]="3" />
      } @else if (builds().length === 0) {
        <bb-empty-state
          icon="builds"
          title="No builds published yet"
          description="Be the first to share your PC build with specs, pricing, and photos."
          actionLabel="Create a Build"
          (action)="goToCreateBuild()"
        />
      } @else {
        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          @for (build of builds(); track build.id; let i = $index) {
            <a
              [routerLink]="['/builds', build.slug]"
              class="bs-card bs-card-hover block"
            >
              <div class="h-40 bg-gradient-to-br from-slate-100 to-slate-200 flex items-center justify-center overflow-hidden">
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
                  <h3 class="font-semibold text-gray-900 line-clamp-1">{{ build.title }}</h3>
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
      }
    </section>

    <!-- Latest Forum Threads -->
    <section>
      <div class="flex items-center justify-between mb-4">
        <div>
          <h2 class="text-xl font-bold text-gray-900">Recent Forum Discussions</h2>
          <p class="text-sm text-gray-600">Ask hardware questions, troubleshoot, and give advice.</p>
        </div>
        <a routerLink="/forum" class="bs-btn bs-btn-outline-primary bs-btn-sm">View all threads &rarr;</a>
      </div>

      @if (loadingThreads()) {
        <bb-skeleton variant="list" [count]="4" />
      } @else if (threads().length === 0) {
        <bb-empty-state
          icon="forum"
          title="No discussions yet"
          description="Head to the forum to start the first thread."
          actionLabel="Visit Forum"
          (action)="goToForum()"
        />
      } @else {
        <div class="bs-card divide-y divide-gray-200">
          @for (thread of threads(); track thread.id) {
            <a
              [routerLink]="['/forum', thread.slug]"
              class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-5 py-3.5 hover:bg-gray-50 transition-colors"
            >
              <div>
                <div class="flex items-center gap-2 flex-wrap">
                  @if (thread.is_pinned) {
                    <bb-badge variant="warning">Pinned</bb-badge>
                  }
                  <bb-badge variant="secondary">{{ thread.category_name }}</bb-badge>
                  <span class="font-semibold text-gray-900">{{ thread.title }}</span>
                </div>
                <p class="text-xs text-gray-500 mt-1">
                  Started by {{ thread.author_username }} &middot; {{ thread.created_at | date: 'mediumDate' }}
                </p>
              </div>
              <div class="text-xs text-gray-500 shrink-0">
                {{ thread.posts_count }} replies &middot; {{ thread.views_count }} views
              </div>
            </a>
          }
        </div>
      }
    </section>
  `,
})
export class HomeComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  readonly loadingBuilds = signal(true);
  readonly loadingThreads = signal(true);
  readonly builds = signal<BuildListItem[]>([]);
  readonly threads = signal<ThreadListItem[]>([]);
  readonly buildsCount = signal(0);
  readonly threadsCount = signal(0);
  readonly partsCount = signal(0);

  ngOnInit(): void {
    this.api.getBuilds({ page: 1 }).subscribe({
      next: (res) => {
        this.builds.set(res.results.slice(0, 6));
        this.buildsCount.set(res.count);
        this.loadingBuilds.set(false);
      },
      error: () => this.loadingBuilds.set(false),
    });

    this.api.getThreads({ page: 1 }).subscribe({
      next: (res) => {
        this.threads.set(res.results.slice(0, 5));
        this.threadsCount.set(res.count);
        this.loadingThreads.set(false);
      },
      error: () => this.loadingThreads.set(false),
    });

    this.api.getParts({ page: 1 }).subscribe({
      next: (res) => this.partsCount.set(res.count),
      error: () => this.partsCount.set(0),
    });
  }

  goToCreateBuild(): void {
    this.router.navigate(['/builds/new']);
  }

  goToForum(): void {
    this.router.navigate(['/forum']);
  }
}
