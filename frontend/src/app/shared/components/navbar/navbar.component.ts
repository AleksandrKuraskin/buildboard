import { Component, OnInit, inject, signal } from '@angular/core';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';
import { AuthService } from '../../../core/services/auth.service';
import { ApiService } from '../../../core/services/api.service';
import { ToastService } from '../../../core/services/toast.service';

@Component({
  selector: 'bb-navbar',
  standalone: true,
  imports: [RouterLink, RouterLinkActive],
  template: `
    <header class="sticky top-0 z-40 bg-gray-900 text-white shadow-sm border-b border-white/10">
      <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div class="flex h-16 items-center justify-between gap-4">
          <div class="flex items-center gap-6">
            <a routerLink="/" class="flex items-center gap-2.5 font-bold text-lg tracking-tight text-white">
              <span
                class="inline-flex h-8 w-8 items-center justify-center rounded-md bg-blue-600 text-white text-sm font-extrabold shadow-xs"
              >
                BB
              </span>
              <span>BuildBoard</span>
            </a>

            <nav class="hidden md:flex items-center gap-1 text-sm font-medium">
              <a
                routerLink="/builds"
                routerLinkActive="bg-white/15 text-white"
                class="px-3 py-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
              >
                Builds
              </a>
              <a
                routerLink="/parts"
                routerLinkActive="bg-white/15 text-white"
                class="px-3 py-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
              >
                Parts DB
              </a>
              <a
                routerLink="/calculator"
                routerLinkActive="bg-white/15 text-white"
                class="px-3 py-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
              >
                Calculator
              </a>
              <a
                routerLink="/forum"
                routerLinkActive="bg-white/15 text-white"
                class="px-3 py-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
              >
                Forum
              </a>
              <a
                routerLink="/leaderboard"
                routerLinkActive="bg-white/15 text-white"
                class="px-3 py-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
              >
                Leaderboard
              </a>
            </nav>
          </div>

          <div class="hidden md:flex items-center gap-3">
            @if (auth.isAuthenticated()) {
              <a
                routerLink="/notifications"
                routerLinkActive="bg-white/15 text-white"
                class="relative px-3 py-1.5 rounded-md text-sm text-gray-300 hover:text-white hover:bg-white/10 transition-colors"
                title="Notifications"
              >
                Alerts
                @if (unreadCount() > 0) {
                  <span
                    class="ml-1 inline-flex items-center justify-center px-1.5 py-0.5 text-xs font-bold rounded-full bg-red-600 text-white"
                  >
                    {{ unreadCount() }}
                  </span>
                }
              </a>
              <a
                routerLink="/profile"
                routerLinkActive="bg-white/15 text-white"
                class="flex items-center gap-2 px-3 py-1.5 rounded-md text-sm text-gray-200 hover:text-white hover:bg-white/10 transition-colors"
              >
                <span class="font-semibold">{{ auth.user()?.username }}</span>
                <span class="bs-badge bs-badge-primary bs-badge-pill">Lvl {{ auth.user()?.level }}</span>
              </a>
              <button type="button" class="bs-btn bs-btn-outline-light bs-btn-sm" (click)="logout()">
                Sign out
              </button>
            } @else {
              <a routerLink="/login" class="bs-btn bs-btn-outline-light bs-btn-sm">Sign in</a>
              <a routerLink="/register" class="bs-btn bs-btn-primary bs-btn-sm">Register</a>
            }
          </div>

          <button
            type="button"
            class="md:hidden inline-flex items-center justify-center p-2 rounded-md text-gray-300 hover:text-white hover:bg-white/10 cursor-pointer"
            aria-label="Toggle navigation menu"
            (click)="mobileOpen.set(!mobileOpen())"
          >
            @if (mobileOpen()) {
              <span class="text-xl leading-none">&times;</span>
            } @else {
              <span class="text-lg leading-none">&#9776;</span>
            }
          </button>
        </div>
      </div>

      @if (mobileOpen()) {
        <div class="md:hidden border-t border-white/10 bg-gray-800 px-4 py-3 space-y-1 bb-animate-fade-in">
          <a routerLink="/builds" (click)="mobileOpen.set(false)" class="block px-3 py-2 rounded-md text-gray-200 hover:bg-white/10">Builds</a>
          <a routerLink="/parts" (click)="mobileOpen.set(false)" class="block px-3 py-2 rounded-md text-gray-200 hover:bg-white/10">Parts DB</a>
          <a routerLink="/calculator" (click)="mobileOpen.set(false)" class="block px-3 py-2 rounded-md text-gray-200 hover:bg-white/10">Calculator</a>
          <a routerLink="/forum" (click)="mobileOpen.set(false)" class="block px-3 py-2 rounded-md text-gray-200 hover:bg-white/10">Forum</a>
          <a routerLink="/leaderboard" (click)="mobileOpen.set(false)" class="block px-3 py-2 rounded-md text-gray-200 hover:bg-white/10">Leaderboard</a>
          <div class="pt-2 mt-2 border-t border-white/10 flex flex-wrap gap-2">
            @if (auth.isAuthenticated()) {
              <a routerLink="/profile" (click)="mobileOpen.set(false)" class="bs-btn bs-btn-primary bs-btn-sm">
                {{ auth.user()?.username }} (Lvl {{ auth.user()?.level }})
              </a>
              <a routerLink="/notifications" (click)="mobileOpen.set(false)" class="bs-btn bs-btn-secondary bs-btn-sm">
                Alerts ({{ unreadCount() }})
              </a>
              <button type="button" class="bs-btn bs-btn-outline-light bs-btn-sm" (click)="logout()">
                Sign out
              </button>
            } @else {
              <a routerLink="/login" (click)="mobileOpen.set(false)" class="bs-btn bs-btn-outline-light bs-btn-sm">Sign in</a>
              <a routerLink="/register" (click)="mobileOpen.set(false)" class="bs-btn bs-btn-primary bs-btn-sm">Register</a>
            }
          </div>
        </div>
      }
    </header>
  `,
})
export class NavbarComponent implements OnInit {
  protected readonly auth = inject(AuthService);
  private readonly api = inject(ApiService);
  private readonly toast = inject(ToastService);
  private readonly router = inject(Router);

  readonly mobileOpen = signal(false);
  readonly unreadCount = signal(0);

  ngOnInit(): void {
    if (this.auth.isAuthenticated()) {
      this.loadUnread();
    }
  }

  private loadUnread(): void {
    this.api.getNotifications(true).subscribe({
      next: (res) => this.unreadCount.set(res.count),
      error: () => this.unreadCount.set(0),
    });
  }

  logout(): void {
    this.auth.logout().subscribe({
      next: () => {
        this.mobileOpen.set(false);
        this.unreadCount.set(0);
        this.toast.info('You have been signed out.');
        this.router.navigateByUrl('/');
      },
      error: () => this.toast.error('Could not sign out.'),
    });
  }
}
