import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import {
  BuildListItem,
  CommissionRecord,
  Flair,
  ThreadListItem,
  UserProfile,
  UserPublic,
  XPTransaction,
} from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';

type EditingField = 'bio' | 'avatar' | 'flair' | null;

@Component({
  selector: 'bb-profile',
  standalone: true,
  imports: [FormsModule, RouterLink, DatePipe, BadgeComponent, SkeletonComponent, AlertComponent],
  template: `
    @if (loading()) {
      <bb-skeleton variant="profile" />
    } @else if (!displayUser()) {
      <bb-alert variant="danger" title="User not found">
        Could not load this profile.
      </bb-alert>
    } @else {
      <div class="space-y-6">
        <!-- Unified Profile Banner Card -->
        <div class="bs-card">
          <div
            class="h-32 bg-gradient-to-r from-blue-600 via-blue-700 to-gray-900"
            [style.backgroundImage]="displayUser()!.banner_url ? 'url(' + displayUser()!.banner_url + ')' : null"
            style="background-size: cover; background-position: center;"
          ></div>
          <div class="bs-card-body">
            <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-4 -mt-12 mb-4">
              <div class="flex items-end gap-4">
                <div class="relative shrink-0">
                  <div
                    class="h-20 w-20 rounded-full border-4 border-white bg-gray-900 text-white flex items-center justify-center text-2xl font-bold shadow-sm overflow-hidden"
                  >
                    @if (displayUser()!.avatar_url) {
                      <img [src]="displayUser()!.avatar_url" [alt]="displayUser()!.username" class="w-full h-full object-cover" />
                    } @else {
                      {{ displayUser()!.username.slice(0, 2).toUpperCase() }}
                    }
                  </div>
                  @if (isOwnProfile()) {
                    <button
                      type="button"
                      title="Edit avatar"
                      class="absolute -bottom-1 -right-1 h-7 w-7 rounded-full bg-white border border-gray-300 text-gray-700 hover:text-blue-600 hover:border-blue-600 shadow-xs flex items-center justify-center cursor-pointer transition-colors"
                      (click)="startEdit('avatar')"
                    >
                      <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                      </svg>
                    </button>
                  }
                </div>

                <div class="pb-1">
                  <div class="flex items-center gap-2 flex-wrap">
                    <h1 class="text-2xl font-bold text-gray-900">{{ displayUser()!.username }}</h1>
                    <bb-badge variant="primary" [pill]="true">Level {{ displayUser()!.level }}</bb-badge>
                    @if (activeFlair()) {
                      <bb-badge [pill]="true" [customColor]="activeFlair()!.badge_color">
                        {{ activeFlair()!.name }}
                      </bb-badge>
                    }
                    @if (isOwnProfile()) {
                      <button
                        type="button"
                        title="Change flair"
                        class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs text-gray-500 hover:text-blue-600 hover:bg-blue-50 border border-transparent hover:border-blue-200 cursor-pointer transition-colors"
                        (click)="startEdit('flair')"
                      >
                        <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                          <path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                        </svg>
                        <span>Flair</span>
                      </button>
                    }
                  </div>
                  <p class="text-xs text-gray-500">
                    Joined {{ displayUser()!.date_joined | date: 'mediumDate' }} &middot;
                    {{ displayUser()!.builds_count }} published builds
                  </p>
                </div>
              </div>

              <div class="flex items-center gap-4 text-sm">
                <div class="text-center px-3 py-1.5 bg-gray-50 rounded border border-gray-200">
                  <div class="font-bold text-gray-900">{{ displayUser()!.xp }}</div>
                  <div class="text-xs text-gray-500">Total XP</div>
                </div>
                @if (isOwnProfile() && ownProfile()) {
                  <div class="text-center px-3 py-1.5 bg-gray-50 rounded border border-gray-200">
                    <div class="font-bold text-emerald-600">{{ ownProfile()!.tokens_balance }}</div>
                    <div class="text-xs text-gray-500">Tokens</div>
                  </div>
                }
              </div>
            </div>

            <!-- Inline Avatar Editor -->
            @if (isOwnProfile() && editingField() === 'avatar') {
              <form (ngSubmit)="saveField('avatar')" class="mb-4 p-3 rounded-md bg-gray-50 border border-gray-200 flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                <input
                  type="url"
                  name="avatarUrl"
                  class="bs-form-control flex-1"
                  [(ngModel)]="editAvatarUrl"
                  placeholder="Enter avatar image URL..."
                />
                <div class="flex items-center gap-2 shrink-0">
                  <button type="submit" class="bs-btn bs-btn-primary bs-btn-sm" [disabled]="saving()">
                    {{ saving() ? 'Saving...' : 'Save' }}
                  </button>
                  <button type="button" class="bs-btn bs-btn-outline-secondary bs-btn-sm" (click)="cancelEdit()">
                    Cancel
                  </button>
                </div>
              </form>
            }

            <!-- Inline Flair Editor -->
            @if (isOwnProfile() && editingField() === 'flair' && ownProfile()) {
              <form (ngSubmit)="saveField('flair')" class="mb-4 p-3 rounded-md bg-gray-50 border border-gray-200 flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                <select name="flair" class="bs-form-select flex-1" [(ngModel)]="editFlairId">
                  <option [ngValue]="null">No Flair</option>
                  @for (flair of flairs(); track flair.id) {
                    <option
                      [ngValue]="flair.id"
                      [disabled]="flair.min_level > ownProfile()!.level"
                    >
                      {{ flair.name }} (Lvl {{ flair.min_level }}+)
                    </option>
                  }
                </select>
                <div class="flex items-center gap-2 shrink-0">
                  <button type="submit" class="bs-btn bs-btn-primary bs-btn-sm" [disabled]="saving()">
                    {{ saving() ? 'Saving...' : 'Save' }}
                  </button>
                  <button type="button" class="bs-btn bs-btn-outline-secondary bs-btn-sm" (click)="cancelEdit()">
                    Cancel
                  </button>
                </div>
              </form>
            }

            <!-- Bio with Inline Pencil Edit -->
            <div class="mb-4">
              @if (isOwnProfile() && editingField() === 'bio') {
                <form (ngSubmit)="saveField('bio')" class="p-3 rounded-md bg-gray-50 border border-gray-200 space-y-2">
                  <textarea
                    name="bio"
                    rows="3"
                    class="bs-form-control"
                    [(ngModel)]="editBio"
                    placeholder="Tell other builders about your rig and interests..."
                  ></textarea>
                  <div class="flex items-center gap-2">
                    <button type="submit" class="bs-btn bs-btn-primary bs-btn-sm" [disabled]="saving()">
                      {{ saving() ? 'Saving...' : 'Save Bio' }}
                    </button>
                    <button type="button" class="bs-btn bs-btn-outline-secondary bs-btn-sm" (click)="cancelEdit()">
                      Cancel
                    </button>
                  </div>
                </form>
              } @else {
                <div class="flex items-start justify-between gap-3">
                  @if (displayUser()!.bio) {
                    <p class="text-sm text-gray-700">{{ displayUser()!.bio }}</p>
                  } @else if (isOwnProfile()) {
                    <p class="text-sm text-gray-400 italic">No bio yet. Click the pencil to add one.</p>
                  }
                  @if (isOwnProfile()) {
                    <button
                      type="button"
                      title="Edit bio"
                      class="inline-flex items-center gap-1 px-2 py-1 rounded text-xs text-gray-500 hover:text-blue-600 hover:bg-blue-50 shrink-0 cursor-pointer transition-colors"
                      (click)="startEdit('bio')"
                    >
                      <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                      </svg>
                      <span>Edit bio</span>
                    </button>
                  }
                </div>
              }
            </div>

            @if (isOwnProfile() && ownProfile()) {
              <div class="mt-2">
                <div class="flex justify-between text-xs text-gray-600 mb-1">
                  <span>Level {{ ownProfile()!.level }} Progress</span>
                  <span>{{ ownProfile()!.xp }} / {{ ownProfile()!.next_level_xp }} XP</span>
                </div>
                <div class="w-full h-2.5 bg-gray-200 rounded-full overflow-hidden">
                  <div
                    class="h-full bg-blue-600 transition-all duration-500"
                    [style.width.%]="xpProgressPercent()"
                  ></div>
                </div>
              </div>
            }
          </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <!-- Left Column: Published Builds & Forum Threads -->
          <div class="lg:col-span-7 space-y-6">
            <div class="bs-card">
              <div class="bs-card-header flex items-center justify-between gap-2">
                <span>Published Builds ({{ userBuilds().length }})</span>
                @if (isOwnProfile()) {
                  <a routerLink="/builds/new" class="bs-btn bs-btn-primary bs-btn-sm">
                    + Create Build
                  </a>
                }
              </div>
              <div class="divide-y divide-gray-200">
                @for (b of userBuilds(); track b.id) {
                  <a
                    [routerLink]="['/builds', b.slug]"
                    class="flex items-center justify-between px-5 py-3 hover:bg-gray-50 transition-colors"
                  >
                    <div>
                      <div class="font-semibold text-gray-900">{{ b.title }}</div>
                      <div class="text-xs text-gray-500">
                        {{ b.use_case }} &middot; {{ b.created_at | date: 'mediumDate' }}
                      </div>
                    </div>
                    <span class="font-bold text-sm text-blue-600">{{ b.total_price_pln }} PLN</span>
                  </a>
                } @empty {
                  <div class="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm text-gray-500">
                    <span>No builds published yet.</span>
                    @if (isOwnProfile()) {
                      <a routerLink="/builds/new" class="bs-btn bs-btn-outline-primary bs-btn-sm shrink-0">
                        Publish Your First Build
                      </a>
                    }
                  </div>
                }
              </div>
            </div>

            <div class="bs-card">
              <div class="bs-card-header flex items-center justify-between gap-2">
                <span>Forum Posts &amp; Threads ({{ userThreads().length }})</span>
                @if (isOwnProfile()) {
                  <a routerLink="/forum" [queryParams]="{ new: '1' }" class="bs-btn bs-btn-primary bs-btn-sm">
                    + New Post
                  </a>
                }
              </div>
              <div class="divide-y divide-gray-200">
                @for (t of userThreads(); track t.id) {
                  <a
                    [routerLink]="['/forum', t.slug]"
                    class="flex items-center justify-between gap-3 px-5 py-3 hover:bg-gray-50 transition-colors"
                  >
                    <div>
                      <div class="flex items-center gap-2 mb-0.5">
                        <bb-badge variant="secondary">{{ t.category_name }}</bb-badge>
                        <span class="font-semibold text-gray-900">{{ t.title }}</span>
                      </div>
                      <div class="text-xs text-gray-500">{{ t.created_at | date: 'mediumDate' }}</div>
                    </div>
                    <span class="text-xs text-gray-500 shrink-0">{{ t.posts_count }} replies</span>
                  </a>
                } @empty {
                  <div class="p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-sm text-gray-500">
                    <span>No forum threads created yet.</span>
                    @if (isOwnProfile()) {
                      <a
                        routerLink="/forum"
                        [queryParams]="{ new: '1' }"
                        class="bs-btn bs-btn-outline-primary bs-btn-sm shrink-0"
                      >
                        Start a Discussion
                      </a>
                    }
                  </div>
                }
              </div>
            </div>
          </div>

          <!-- Right Column: XP History & Commissions -->
          <div class="lg:col-span-5 space-y-6">
            <div class="bs-card">
              <div class="bs-card-header">Recent XP Activity</div>
              <div class="divide-y divide-gray-100 max-h-80 overflow-y-auto">
                @for (tx of xpHistory(); track tx.id) {
                  <div class="px-4 py-2.5 flex items-center justify-between gap-2 text-sm">
                    <div>
                      <div class="text-gray-800">{{ tx.reason }}</div>
                      <div class="text-xs text-gray-400">{{ tx.created_at | date: 'short' }}</div>
                    </div>
                    <bb-badge variant="success" [pill]="true">+{{ tx.amount }} XP</bb-badge>
                  </div>
                } @empty {
                  <div class="p-4 text-sm text-gray-500">No XP activity yet.</div>
                }
              </div>
            </div>

            @if (isOwnProfile()) {
              <div class="bs-card">
                <div class="bs-card-header">Affiliate Commissions ({{ commissions().length }})</div>
                <div class="divide-y divide-gray-100">
                  @for (c of commissions(); track c.id) {
                    <div class="px-4 py-2.5 flex items-center justify-between text-sm">
                      <div>
                        <div class="font-semibold text-gray-900">{{ c.amount_pln }} PLN</div>
                        <div class="text-xs text-gray-500">{{ c.created_at | date: 'mediumDate' }}</div>
                      </div>
                      <bb-badge variant="info" [pill]="true">{{ c.status }}</bb-badge>
                    </div>
                  } @empty {
                    <div class="p-4 text-sm text-gray-500">
                      Earn commissions when users buy parts via referral links on your builds.
                    </div>
                  }
                </div>
              </div>
            }
          </div>
        </div>
      </div>
    }
  `,
})
export class ProfileComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly isOwnProfile = signal(false);
  readonly ownProfile = signal<UserProfile | null>(null);
  readonly publicProfile = signal<UserPublic | null>(null);
  readonly userBuilds = signal<BuildListItem[]>([]);
  readonly userThreads = signal<ThreadListItem[]>([]);
  readonly xpHistory = signal<XPTransaction[]>([]);
  readonly commissions = signal<CommissionRecord[]>([]);
  readonly flairs = signal<Flair[]>([]);
  readonly saving = signal(false);
  readonly editingField = signal<EditingField>(null);

  editBio = '';
  editAvatarUrl = '';
  editFlairId: number | null = null;

  displayUser() {
    return this.isOwnProfile() ? this.ownProfile() : this.publicProfile();
  }

  activeFlair(): Flair | null {
    if (this.isOwnProfile()) {
      return this.ownProfile()?.active_flair_detail ?? null;
    }
    return this.publicProfile()?.active_flair ?? null;
  }

  xpProgressPercent(): number {
    const me = this.ownProfile();
    if (!me || !me.next_level_xp) return 0;
    return Math.min(100, Math.round((me.xp / me.next_level_xp) * 100));
  }

  ngOnInit(): void {
    const usernameParam = this.route.snapshot.paramMap.get('username');
    const loggedInUsername = this.auth.user()?.username;
    const viewingOwn = !usernameParam || (!!loggedInUsername && usernameParam === loggedInUsername);

    if (viewingOwn) {
      this.isOwnProfile.set(true);
      this.auth.refreshMe().subscribe({
        next: (me) => {
          this.ownProfile.set(me);
          this.loading.set(false);
          if (me) {
            this.syncEditFields(me);
            this.loadExtras(me.username, true);
          }
        },
        error: () => this.loading.set(false),
      });
    } else {
      this.isOwnProfile.set(false);
      this.api.getPublicUser(usernameParam!).subscribe({
        next: (u) => {
          this.publicProfile.set(u);
          this.loading.set(false);
          this.loadExtras(u.username, false);
        },
        error: () => this.loading.set(false),
      });
    }
  }

  private syncEditFields(me: UserProfile): void {
    this.editBio = me.bio || '';
    this.editAvatarUrl = me.avatar_url || '';
    this.editFlairId = me.active_flair;
  }

  private loadExtras(username: string, own: boolean): void {
    this.api.getBuilds({ author: username }).subscribe({
      next: (res) => this.userBuilds.set(res.results),
    });
    this.api.getThreads({ author: username }).subscribe({
      next: (res) => this.userThreads.set(res.results),
    });
    this.api.getUserXpHistory(username).subscribe({
      next: (txs) => this.xpHistory.set(txs),
    });
    if (own) {
      this.api.getFlairs().subscribe({ next: (res) => this.flairs.set(res.results) });
      this.api.getMyCommissions().subscribe({ next: (list) => this.commissions.set(list) });
    }
  }

  startEdit(field: EditingField): void {
    const me = this.ownProfile();
    if (me) {
      this.syncEditFields(me);
    }
    this.editingField.set(this.editingField() === field ? null : field);
  }

  cancelEdit(): void {
    this.editingField.set(null);
  }

  saveField(field: Exclude<EditingField, null>): void {
    this.saving.set(true);
    const payload: Partial<{ bio: string; avatar_url: string; active_flair: number | null }> = {};
    if (field === 'bio') payload.bio = this.editBio;
    if (field === 'avatar') payload.avatar_url = this.editAvatarUrl;
    if (field === 'flair') payload.active_flair = this.editFlairId;

    this.auth.updateProfile(payload).subscribe({
      next: (updated) => {
        this.ownProfile.set(updated);
        this.syncEditFields(updated);
        this.saving.set(false);
        this.editingField.set(null);
        this.toast.success('Profile updated!');
      },
      error: () => {
        this.saving.set(false);
        this.toast.error('Could not update profile.');
      },
    });
  }
}
