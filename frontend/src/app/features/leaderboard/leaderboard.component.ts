import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { UserPublic } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { PaginationComponent } from '../../shared/components/pagination/pagination.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

@Component({
  selector: 'bb-leaderboard',
  standalone: true,
  imports: [RouterLink, BadgeComponent, SkeletonComponent, PaginationComponent, EmptyStateComponent],
  template: `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">Community Leaderboards</h1>
        <p class="text-sm text-gray-600">Top PC builders ranked by XP earned and published builds.</p>
      </div>
      <div class="inline-flex rounded-md border border-gray-300 bg-white overflow-hidden">
        <button
          type="button"
          class="px-4 py-2 text-sm font-semibold cursor-pointer transition-colors"
          [class.bg-blue-600]="sortBy() === 'xp'"
          [class.text-white]="sortBy() === 'xp'"
          (click)="switchSort('xp')"
        >
          Top XP
        </button>
        <button
          type="button"
          class="px-4 py-2 text-sm font-semibold cursor-pointer transition-colors"
          [class.bg-blue-600]="sortBy() === 'builds'"
          [class.text-white]="sortBy() === 'builds'"
          (click)="switchSort('builds')"
        >
          Most Builds
        </button>
      </div>
    </div>

    @if (loading()) {
      <bb-skeleton class="flex-1 flex flex-col" variant="table" [count]="8" />
    } @else if (users().length === 0) {
      <bb-empty-state
        class="flex-1 flex flex-col"
        icon="leaderboard"
        title="No leaderboard entries yet"
        description="Register, share builds, and join forum discussions to climb the rankings."
        [actionLabel]="auth.isAuthenticated() ? 'Start a Discussion' : 'Sign in to Join'"
        [secondaryActionLabel]="auth.isAuthenticated() ? undefined : 'Create an Account'"
        (action)="promptJoin()"
        (secondaryAction)="goToRegister()"
      />
    } @else {
      <div class="bs-card bs-table-responsive flex-1">
        <table class="bs-table">
          <thead>
            <tr>
              <th class="w-16">Rank</th>
              <th>Builder</th>
              <th>Flair</th>
              <th>Level</th>
              <th>XP</th>
              <th>Published Builds</th>
            </tr>
          </thead>
          <tbody>
            @for (user of users(); track user.id; let idx = $index) {
              <tr>
                <td class="font-bold text-gray-700">
                  #{{ (page() - 1) * 20 + idx + 1 }}
                </td>
                <td>
                  <a
                    [routerLink]="['/users', user.username]"
                    class="font-semibold text-blue-600 hover:underline"
                  >
                    {{ user.username }}
                  </a>
                </td>
                <td>
                  @if (user.active_flair) {
                    <bb-badge [pill]="true" [customColor]="user.active_flair.badge_color">
                      {{ user.active_flair.name }}
                    </bb-badge>
                  } @else {
                    <span class="text-xs text-gray-400">—</span>
                  }
                </td>
                <td><bb-badge variant="primary" [pill]="true">Lvl {{ user.level }}</bb-badge></td>
                <td class="font-bold text-gray-900">{{ user.xp }} XP</td>
                <td class="font-semibold text-gray-700">{{ user.builds_count }}</td>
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
export class LeaderboardComponent implements OnInit {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly router = inject(Router);

  readonly loading = signal(true);
  readonly sortBy = signal<'xp' | 'builds'>('xp');
  readonly users = signal<UserPublic[]>([]);
  readonly totalCount = signal(0);
  readonly page = signal(1);

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading.set(true);
    this.api.getLeaderboard(this.sortBy(), this.page()).subscribe({
      next: (res) => {
        this.users.set(res.results);
        this.totalCount.set(res.count);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  switchSort(by: 'xp' | 'builds'): void {
    this.sortBy.set(by);
    this.page.set(1);
    this.load();
  }

  onPageChange(nextPage: number): void {
    this.page.set(nextPage);
    this.load();
  }

  promptJoin(): void {
    if (this.auth.isAuthenticated()) {
      this.router.navigate(['/forum'], { queryParams: { new: 1 } });
    } else {
      this.router.navigate(['/login'], { queryParams: { next: '/leaderboard' } });
    }
  }

  goToRegister(): void {
    this.router.navigate(['/register'], { queryParams: { next: '/leaderboard' } });
  }
}
