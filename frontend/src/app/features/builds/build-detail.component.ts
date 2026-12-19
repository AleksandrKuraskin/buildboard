import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { BuildComment, BuildDetail } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';
import {
  FormattedEntry,
  dedupeUrls,
  extractImagesFromValue,
  partitionRecordImagesAndEntries,
} from '../../shared/utils/item-data.util';

const HANDLED_BUILD_KEYS = new Set([
  'id',
  'title',
  'slug',
  'author',
  'author_username',
  'use_case',
  'total_price_pln',
  'is_published',
  'is_flagged',
  'views_count',
  'avg_rating',
  'ratings_count',
  'comments_count',
  'cover_image',
  'description',
  'build_parts',
  'images',
  'created_at',
  'updated_at',
]);

@Component({
  selector: 'bb-build-detail',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    DatePipe,
    BadgeComponent,
    SkeletonComponent,
    StarRatingComponent,
    AlertComponent,
  ],
  template: `
    <div class="mb-4 text-sm text-gray-500">
      <a routerLink="/builds" class="text-blue-600 hover:underline">&larr; Back to Builds</a>
    </div>

    @if (loading()) {
      <bb-skeleton variant="detail" />
    } @else if (!build()) {
      <bb-alert variant="danger" title="Build not found">
        We could not load this build. It may have been removed or unpublished.
      </bb-alert>
    } @else {
      <div class="space-y-6">
        <!-- Header Card -->
        <div class="bs-card bs-card-body">
          <div class="flex flex-col md:flex-row md:items-start justify-between gap-4">
            <div>
              <div class="flex items-center gap-2 flex-wrap mb-2">
                <bb-badge variant="primary" [pill]="true">{{ build()!.use_case }}</bb-badge>
                @if (!build()!.is_published) {
                  <bb-badge variant="secondary" [pill]="true">Draft</bb-badge>
                }
                @if (build()!.is_flagged) {
                  <bb-badge variant="warning">Flagged for Review</bb-badge>
                }
                <bb-badge variant="light">ID #{{ build()!.id }}</bb-badge>
              </div>
              <h1 class="text-2xl sm:text-3xl font-bold text-gray-900 mb-2">{{ build()!.title }}</h1>
              <p class="text-sm text-gray-600 flex items-center flex-wrap gap-x-2 gap-y-1">
                <span>
                  By
                  <a
                    [routerLink]="['/users', build()!.author_username]"
                    class="font-semibold text-blue-600 hover:underline"
                  >
                    {{ build()!.author_username }}
                  </a>
                </span>
                <span>&middot;</span>
                <span>Created {{ build()!.created_at | date: 'medium' }}</span>
                @if (build()!.updated_at) {
                  <span>&middot;</span>
                  <span>Updated {{ build()!.updated_at | date: 'medium' }}</span>
                }
                <span>&middot;</span>
                <span>{{ build()!.views_count }} views</span>
                <span>&middot;</span>
                <span>{{ build()!.comments_count }} comments</span>
              </p>
            </div>

            <div class="text-left md:text-right">
              <div class="text-xs uppercase text-gray-500 font-semibold">Total Estimated Price</div>
              <div class="text-2xl font-extrabold text-blue-600">{{ build()!.total_price_pln }} PLN</div>
              <div class="mt-2 flex md:justify-end items-center gap-2">
                <bb-star-rating
                  [value]="build()!.avg_rating ?? 0"
                  [interactive]="auth.isAuthenticated()"
                  (rated)="rate($event)"
                />
                <span class="text-xs text-gray-500">({{ build()!.ratings_count }})</span>
              </div>
            </div>
          </div>

          @if (build()!.description) {
            <p class="mt-4 pt-4 border-t border-gray-200 text-gray-700 whitespace-pre-line">
              {{ build()!.description }}
            </p>
          }

          @if (galleryImages().length > 0) {
            <div class="mt-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              @for (img of galleryImages(); track img.url; let idx = $index) {
                <figure class="relative rounded-md overflow-hidden border border-gray-200 bg-gray-50">
                  <img
                    [src]="img.url"
                    [alt]="img.caption || build()!.title"
                    referrerpolicy="no-referrer"
                    class="w-full h-48 object-cover"
                    (error)="markImageFailed(img.url)"
                  />
                  @if (idx === 0) {
                    <span class="absolute top-2 left-2 rounded-full bg-blue-600 text-white text-[11px] font-semibold px-2 py-0.5 shadow-sm">
                      ★ Thumbnail
                    </span>
                  }
                  @if (img.caption) {
                    <figcaption class="px-3 py-2 text-xs text-gray-600">{{ img.caption }}</figcaption>
                  }
                </figure>
              }
            </div>
          }
        </div>

        @if (extraDbEntries().length > 0) {
          <div class="bs-card">
            <div class="bs-card-header">Additional Build Information</div>
            <div class="bs-table-responsive">
              <table class="bs-table">
                <tbody>
                  @for (entry of extraDbEntries(); track entry.key) {
                    <tr>
                      <td class="font-semibold text-gray-700 w-1/3 align-top">{{ entry.label }}</td>
                      <td class="text-gray-900">
                        @if (entry.kind === 'link') {
                          <a
                            [href]="entry.href"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="text-blue-600 hover:underline break-all"
                          >
                            {{ entry.text }}
                          </a>
                        } @else if (entry.kind === 'list') {
                          <div class="flex flex-wrap gap-1.5">
                            @for (item of entry.items; track $index) {
                              <bb-badge variant="light">{{ item }}</bb-badge>
                            }
                          </div>
                        } @else {
                          <span class="whitespace-pre-line break-words">{{ entry.text }}</span>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </div>
        }

        <!-- Parts Specs Table -->
        <div class="bs-card">
          <div class="bs-card-header">Build Components &amp; Referral Links</div>
          @if (build()!.build_parts.length === 0) {
            <div class="bs-card-body text-sm text-gray-600">No individual parts listed for this build.</div>
          } @else {
            <div class="bs-table-responsive">
              <table class="bs-table">
                <thead>
                  <tr>
                    <th>Category</th>
                    <th>Part</th>
                    <th>Qty</th>
                    <th>Price</th>
                    <th>Where to Buy</th>
                  </tr>
                </thead>
                <tbody>
                  @for (item of build()!.build_parts; track item.id) {
                    <tr>
                      <td>
                        <bb-badge variant="secondary">
                          {{ (item.part_detail?.category || item.category || 'part').toUpperCase() }}
                        </bb-badge>
                      </td>
                      <td>
                        @if (item.part_detail) {
                          <div class="flex items-center gap-3">
                            @if (item.part_detail.image_url && !failedImages().has(item.part_detail.image_url)) {
                              <img
                                [src]="item.part_detail.image_url"
                                [alt]="item.part_detail.name"
                                referrerpolicy="no-referrer"
                                loading="lazy"
                                class="w-10 h-10 rounded border border-gray-200 bg-white object-contain p-0.5 shrink-0"
                                (error)="markImageFailed(item.part_detail.image_url)"
                              />
                            }
                            <div class="min-w-0">
                              <a
                                [routerLink]="['/parts', item.part_detail.slug]"
                                class="font-semibold text-blue-600 hover:underline"
                              >
                                {{ item.part_detail.name }}
                              </a>
                              <div class="text-xs text-gray-500">
                                {{ item.part_detail.manufacturer }}
                                @if (item.part_detail.model_number) {
                                  &middot; {{ item.part_detail.model_number }}
                                }
                                @if (item.part_detail.tdp_watts) {
                                  &middot; {{ item.part_detail.tdp_watts }}W
                                }
                              </div>
                            </div>
                          </div>
                        } @else {
                          <div class="flex items-center gap-2">
                            <span class="font-semibold text-gray-900">
                              {{ item.custom_part_name || ('Part #' + item.part) }}
                            </span>
                            <bb-badge variant="warning" [pill]="true">Custom</bb-badge>
                          </div>
                          <div class="text-xs text-gray-500">Not in database &middot; No commission</div>
                        }
                      </td>
                      <td>{{ item.quantity }}</td>
                      <td class="font-semibold">
                        {{ item.custom_price_pln || item.offer_detail?.price_pln || item.part_detail?.lowest_price_pln || '—' }} PLN
                      </td>
                      <td>
                        @if (item.offer_detail?.reflink?.is_valid) {
                          <button
                            type="button"
                            class="bs-btn bs-btn-success bs-btn-sm"
                            (click)="openReflink(item.offer_detail!.reflink!.id)"
                          >
                            Buy at {{ item.offer_detail!.retailer.name }}
                          </button>
                        } @else if (item.offer_detail?.product_url) {
                          <a
                            [href]="item.offer_detail!.product_url"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="bs-btn bs-btn-outline-primary bs-btn-sm"
                          >
                            {{ item.offer_detail!.retailer.name }}
                          </a>
                        } @else {
                          <span class="text-xs text-gray-400">No offer linked</span>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </div>

        <!-- Comments -->
        <div class="bs-card">
          <div class="bs-card-header">Comments ({{ comments().length }})</div>
          <div class="bs-card-body space-y-4">
            @if (auth.isAuthenticated()) {
              <form (ngSubmit)="postComment()" class="space-y-3">
                <textarea
                  name="comment"
                  rows="3"
                  class="bs-form-control"
                  required
                  [(ngModel)]="newComment"
                  placeholder="Share feedback or ask a question about this build..."
                ></textarea>
                <button
                  type="submit"
                  class="bs-btn bs-btn-primary bs-btn-sm"
                  [disabled]="postingComment() || !newComment.trim()"
                >
                  {{ postingComment() ? 'Posting...' : 'Post Comment' }}
                </button>
              </form>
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
                to rate this build or leave a comment.
              </bb-alert>
            }

            <div class="divide-y divide-gray-200 pt-2">
              @for (comment of comments(); track comment.id) {
                <div class="py-3">
                  <div class="flex items-center justify-between text-xs text-gray-500 mb-1">
                    <a
                      [routerLink]="['/users', comment.author_username]"
                      class="font-semibold text-gray-900 hover:text-blue-600"
                    >
                      {{ comment.author_username }}
                    </a>
                    <span>{{ comment.created_at | date: 'medium' }}</span>
                  </div>
                  <p class="text-sm text-gray-800 whitespace-pre-line">{{ comment.content }}</p>
                </div>
              } @empty {
                <p class="text-sm text-gray-500 py-2">No comments yet. Be the first to comment!</p>
              }
            </div>
          </div>
        </div>
      </div>
    }
  `,
})
export class BuildDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  protected readonly router = inject(Router);
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly build = signal<BuildDetail | null>(null);
  readonly comments = signal<BuildComment[]>([]);
  readonly postingComment = signal(false);
  readonly failedImages = signal<ReadonlySet<string>>(new Set());

  private readonly parsedExtras = computed<{ images: string[]; entries: FormattedEntry[] }>(() => {
    const current = this.build();
    if (!current) return { images: [], entries: [] };
    return partitionRecordImagesAndEntries(current as Record<string, unknown>, HANDLED_BUILD_KEYS);
  });

  readonly extraDbEntries = computed(() => this.parsedExtras().entries);

  readonly galleryImages = computed<Array<{ url: string; caption: string }>>(() => {
    const current = this.build();
    if (!current) return [];
    const failed = this.failedImages();
    const captionByUrl = new Map<string, string>();
    const rawUrls: string[] = [];

    for (const img of current.images || []) {
      if (img.image_url) {
        rawUrls.push(img.image_url);
        if (img.caption && !captionByUrl.has(img.image_url)) {
          captionByUrl.set(img.image_url, img.caption);
        }
      }
    }
    if (current.cover_image) {
      rawUrls.push(...extractImagesFromValue(current.cover_image, 'cover_image').urls);
    }
    rawUrls.push(...this.parsedExtras().images);

    return dedupeUrls(rawUrls)
      .filter((url) => !failed.has(url))
      .map((url) => ({ url, caption: captionByUrl.get(url) ?? '' }));
  });

  newComment = '';

  markImageFailed(url: string): void {
    if (!url) return;
    this.failedImages.update((prev) => {
      if (prev.has(url)) return prev;
      const next = new Set(prev);
      next.add(url);
      return next;
    });
  }

  ngOnInit(): void {
    const slug = this.route.snapshot.paramMap.get('slug') || '';
    this.api.getBuild(slug).subscribe({
      next: (data) => {
        this.build.set(data);
        this.loading.set(false);
        this.loadComments(slug);
      },
      error: () => this.loading.set(false),
    });
  }

  private loadComments(slug: string): void {
    this.api.getBuildComments(slug).subscribe({
      next: (list) => this.comments.set(list),
    });
  }

  rate(score: number): void {
    const current = this.build();
    if (!current) return;
    this.api.rateBuild(current.slug, score).subscribe({
      next: () => {
        this.toast.success(`Rated "${current.title}" ${score}/5 stars!`);
        this.api.getBuild(current.slug).subscribe((updated) => this.build.set(updated));
      },
      error: () => this.toast.error('Could not submit rating.'),
    });
  }

  postComment(): void {
    const current = this.build();
    if (!current || !this.newComment.trim()) return;
    this.postingComment.set(true);
    this.api.addBuildComment(current.slug, this.newComment.trim()).subscribe({
      next: (created) => {
        this.comments.update((list) => [...list, created]);
        this.newComment = '';
        this.postingComment.set(false);
        this.toast.success('Comment posted! (+10 XP)');
      },
      error: () => {
        this.postingComment.set(false);
        this.toast.error('Failed to post comment.');
      },
    });
  }

  openReflink(reflinkId: number): void {
    const slug = this.build()?.slug;
    this.api.trackReflinkClick(reflinkId, slug).subscribe({
      next: (res) => window.open(res.referral_url, '_blank', 'noopener,noreferrer'),
      error: () => this.toast.error('Could not open referral link.'),
    });
  }
}
