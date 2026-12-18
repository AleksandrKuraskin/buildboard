import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { ToastService } from '../../core/services/toast.service';
import { NotificationItem, NotificationPreference } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { EmptyStateComponent } from '../../shared/components/empty-state/empty-state.component';

@Component({
  selector: 'bb-notifications',
  standalone: true,
  imports: [FormsModule, RouterLink, DatePipe, BadgeComponent, SkeletonComponent, EmptyStateComponent],
  template: `
    <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
      <div>
        <h1 class="text-2xl font-bold text-gray-900">Notifications</h1>
        <p class="text-sm text-gray-600">Stay updated on ratings, comments, replies, and level-ups.</p>
      </div>
      <div class="flex items-center gap-2">
        <button
          type="button"
          class="bs-btn bs-btn-sm"
          [class.bs-btn-primary]="unreadOnly()"
          [class.bs-btn-outline-secondary]="!unreadOnly()"
          (click)="toggleUnread()"
        >
          {{ unreadOnly() ? 'Showing Unread' : 'Unread Only' }}
        </button>
        <button type="button" class="bs-btn bs-btn-outline-primary bs-btn-sm" (click)="markAllRead()">
          Mark all read
        </button>
      </div>
    </div>

    <div class="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-6">
      <div class="lg:col-span-8 flex flex-col">
        @if (loading()) {
          <bb-skeleton class="flex-1 flex flex-col" variant="list" [count]="6" />
        } @else if (notifications().length === 0) {
          <bb-empty-state
            class="flex-1 flex flex-col"
            icon="notifications"
            title="All caught up"
            description="You have no notifications matching this filter."
          />
        } @else {
          <div class="bs-card divide-y divide-gray-200 flex-1">
            @for (n of notifications(); track n.id) {
              <div
                class="p-4 flex items-start justify-between gap-4 transition-colors"
                [class.bg-blue-50/40]="!n.is_read"
              >
                <div>
                  <div class="flex items-center gap-2 mb-1">
                    @if (!n.is_read) {
                      <bb-badge variant="primary" [pill]="true">New</bb-badge>
                    }
                    <span class="font-semibold text-gray-900">{{ n.title }}</span>
                  </div>
                  <p class="text-sm text-gray-700">{{ n.message }}</p>
                  <div class="mt-1.5 flex items-center gap-3 text-xs text-gray-500">
                    <span>{{ n.created_at | date: 'medium' }}</span>
                    @if (n.link) {
                      <a [routerLink]="n.link" class="text-blue-600 font-medium hover:underline">
                        Open &rarr;
                      </a>
                    }
                  </div>
                </div>
                @if (!n.is_read) {
                  <button
                    type="button"
                    class="bs-btn bs-btn-outline-secondary bs-btn-sm shrink-0"
                    (click)="markRead(n)"
                  >
                    Mark read
                  </button>
                }
              </div>
            }
          </div>
        }
      </div>

      <!-- Preferences -->
      <div class="lg:col-span-4">
        <div class="bs-card">
          <div class="bs-card-header">Notification Preferences</div>
          <div class="bs-card-body space-y-3 text-sm">
            @if (prefs()) {
              <label class="flex items-center justify-between gap-2 cursor-pointer">
                <span>New forum posts</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.on_new_post" />
              </label>
              <label class="flex items-center justify-between gap-2 cursor-pointer">
                <span>New comments &amp; replies</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.on_new_comment" />
              </label>
              <label class="flex items-center justify-between gap-2 cursor-pointer">
                <span>New build ratings</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.on_new_rating" />
              </label>
              <label class="flex items-center justify-between gap-2 cursor-pointer">
                <span>Level-up milestones</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.on_level_up" />
              </label>
              <label class="flex items-center justify-between gap-2 cursor-pointer">
                <span>Moderation alerts</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.on_moderation_action" />
              </label>
              <label class="flex items-center justify-between gap-2 cursor-pointer pt-2 border-t border-gray-200">
                <span class="font-medium">Email notifications</span>
                <input type="checkbox" class="accent-blue-600" [(ngModel)]="prefs()!.email_enabled" />
              </label>
              <button
                type="button"
                class="bs-btn bs-btn-primary bs-btn-sm w-full mt-2"
                (click)="savePrefs()"
              >
                Save Preferences
              </button>
            } @else {
              <bb-skeleton variant="text" [count]="4" />
            }
          </div>
        </div>
      </div>
    </div>
  `,
})
export class NotificationsComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly unreadOnly = signal(false);
  readonly notifications = signal<NotificationItem[]>([]);
  readonly prefs = signal<NotificationPreference | null>(null);

  ngOnInit(): void {
    this.loadNotifications();
    this.api.getNotificationPreferences().subscribe({
      next: (p) => this.prefs.set(p),
    });
  }

  loadNotifications(): void {
    this.loading.set(true);
    this.api.getNotifications(this.unreadOnly()).subscribe({
      next: (res) => {
        this.notifications.set(res.results);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  toggleUnread(): void {
    this.unreadOnly.set(!this.unreadOnly());
    this.loadNotifications();
  }

  markRead(item: NotificationItem): void {
    this.api.markNotificationRead(item.id).subscribe({
      next: (updated) => {
        this.notifications.update((list) =>
          list.map((n) => (n.id === updated.id ? updated : n))
        );
      },
    });
  }

  markAllRead(): void {
    this.api.markAllNotificationsRead().subscribe({
      next: () => {
        this.notifications.update((list) => list.map((n) => ({ ...n, is_read: true })));
        this.toast.success('All notifications marked as read.');
      },
    });
  }

  savePrefs(): void {
    const current = this.prefs();
    if (!current) return;
    this.api.updateNotificationPreferences(current).subscribe({
      next: (updated) => {
        this.prefs.set(updated);
        this.toast.success('Preferences saved.');
      },
      error: () => this.toast.error('Could not save preferences.'),
    });
  }
}
