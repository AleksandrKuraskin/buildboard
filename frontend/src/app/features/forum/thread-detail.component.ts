import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { ThreadDetail } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-thread-detail',
  standalone: true,
  imports: [FormsModule, RouterLink, DatePipe, BadgeComponent, SkeletonComponent, AlertComponent],
  template: `
    <div class="mb-4 text-sm">
      <a routerLink="/forum" class="text-blue-600 hover:underline">&larr; Back to Forum</a>
    </div>

    @if (loading()) {
      <bb-skeleton variant="detail" />
    } @else if (!thread()) {
      <bb-alert variant="danger" title="Thread not found">
        This discussion could not be found.
      </bb-alert>
    } @else {
      <div class="space-y-6">
        <div class="bs-card bs-card-body">
          <div class="flex items-center gap-2 flex-wrap mb-2">
            @if (thread()!.is_pinned) {
              <bb-badge variant="warning">Pinned</bb-badge>
            }
            @if (thread()!.is_locked) {
              <bb-badge variant="dark">Locked</bb-badge>
            }
            <bb-badge variant="secondary">{{ thread()!.category_name }}</bb-badge>
          </div>
          <h1 class="text-2xl font-bold text-gray-900 mb-2">{{ thread()!.title }}</h1>
          <p class="text-xs text-gray-500 mb-4">
            Posted by
            <a [routerLink]="['/users', thread()!.author_username]" class="font-semibold text-blue-600 hover:underline">
              {{ thread()!.author_username }}
            </a>
            &middot; {{ thread()!.created_at | date: 'medium' }} &middot; {{ thread()!.views_count }} views
          </p>
          <div class="pt-4 border-t border-gray-200 text-gray-800 whitespace-pre-line">
            {{ thread()!.content }}
          </div>
        </div>

        <div class="bs-card">
          <div class="bs-card-header">Replies ({{ thread()!.posts.length }})</div>
          <div class="divide-y divide-gray-200">
            @for (post of thread()!.posts; track post.id) {
              <div class="p-5">
                <div class="flex items-center justify-between text-xs text-gray-500 mb-2">
                  <a
                    [routerLink]="['/users', post.author_username]"
                    class="font-semibold text-gray-900 hover:text-blue-600"
                  >
                    {{ post.author_username }}
                  </a>
                  <span>{{ post.created_at | date: 'medium' }}</span>
                </div>
                <p class="text-sm text-gray-800 whitespace-pre-line">{{ post.content }}</p>
              </div>
            } @empty {
              <div class="p-5 text-sm text-gray-500">No replies yet. Be the first to respond!</div>
            }
          </div>
        </div>

        @if (thread()!.is_locked) {
          <bb-alert variant="warning">This thread is locked and cannot receive new replies.</bb-alert>
        } @else if (auth.isAuthenticated()) {
          <div class="bs-card bs-card-body">
            <h2 class="font-semibold text-gray-900 mb-3">Add a Reply</h2>
            <form (ngSubmit)="submitReply()" class="space-y-3">
              <textarea
                name="reply"
                rows="4"
                class="bs-form-control"
                required
                [(ngModel)]="replyText"
                placeholder="Write a helpful reply..."
              ></textarea>
              <button
                type="submit"
                class="bs-btn bs-btn-primary"
                [disabled]="submitting() || !replyText.trim()"
              >
                {{ submitting() ? 'Posting...' : 'Post Reply' }}
              </button>
            </form>
          </div>
        } @else {
          <bb-alert variant="info">
            <a
              routerLink="/login"
              [queryParams]="{ next: router.url }"
              class="font-semibold underline"
            >
              Sign in
            </a>
            or
            <a
              routerLink="/register"
              [queryParams]="{ next: router.url }"
              class="font-semibold underline"
            >
              create an account
            </a>
            to reply to this thread.
          </bb-alert>
        }
      </div>
    }
  `,
})
export class ThreadDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  protected readonly router = inject(Router);
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly thread = signal<ThreadDetail | null>(null);
  readonly submitting = signal(false);

  replyText = '';

  ngOnInit(): void {
    const slug = this.route.snapshot.paramMap.get('slug') || '';
    this.api.getThread(slug).subscribe({
      next: (data) => {
        this.thread.set(data);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  submitReply(): void {
    const current = this.thread();
    if (!current || !this.replyText.trim()) return;
    this.submitting.set(true);
    this.api.replyToThread(current.slug, this.replyText.trim()).subscribe({
      next: (post) => {
        this.thread.update((t) => (t ? { ...t, posts: [...t.posts, post] } : t));
        this.replyText = '';
        this.submitting.set(false);
        this.toast.success('Reply posted! (+10 XP)');
      },
      error: () => {
        this.submitting.set(false);
        this.toast.error('Failed to post reply.');
      },
    });
  }
}
