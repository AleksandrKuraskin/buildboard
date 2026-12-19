import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { DatePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { PartDetail } from '../../core/models/api.models';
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

const HANDLED_PART_KEYS = new Set([
  'id',
  'name',
  'slug',
  'category',
  'manufacturer',
  'model_number',
  'tdp_watts',
  'benchmark_score',
  'image_url',
  'release_year',
  'lowest_price_pln',
  'avg_rating',
  'reviews_count',
  'specs',
  'ai_summary',
  'offers',
  'reviews',
  'created_at',
  'updated_at',
]);

@Component({
  selector: 'bb-part-detail',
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
    <div class="mb-4 text-sm">
      <a routerLink="/parts" class="text-blue-600 hover:underline">&larr; Back to Parts Database</a>
    </div>

    @if (loading()) {
      <bb-skeleton variant="detail" />
    } @else if (!part()) {
      <bb-alert variant="danger" title="Part not found">
        The requested hardware item could not be found.
      </bb-alert>
    } @else {
      <div class="space-y-6">
        <!-- Main Header + Image Gallery Card -->
        <div class="bs-card bs-card-body">
          <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            <!-- Product Image Gallery -->
            <div class="lg:col-span-4 space-y-3">
              @if (visibleImages().length > 0) {
                <button
                  type="button"
                  class="w-full h-64 sm:h-72 rounded-lg border border-gray-200 bg-white p-3 flex items-center justify-center overflow-hidden cursor-zoom-in hover:border-blue-300 transition-colors"
                  (click)="openLightbox(activeImageIndex())"
                  title="Click to enlarge image"
                >
                  <img
                    [src]="activeImageUrl()"
                    [alt]="part()!.name"
                    referrerpolicy="no-referrer"
                    class="max-h-full max-w-full object-contain"
                    (error)="markImageFailed(activeImageUrl())"
                  />
                </button>

                @if (visibleImages().length > 1) {
                  <div class="flex items-center gap-2 overflow-x-auto pb-1">
                    @for (imgUrl of visibleImages(); track imgUrl; let idx = $index) {
                      <button
                        type="button"
                        class="w-16 h-16 shrink-0 rounded-md border bg-white p-1 flex items-center justify-center overflow-hidden cursor-pointer transition-colors"
                        [class.border-blue-600]="activeImageIndex() === idx"
                        [class.ring-2]="activeImageIndex() === idx"
                        [class.ring-blue-200]="activeImageIndex() === idx"
                        [class.border-gray-200]="activeImageIndex() !== idx"
                        (click)="selectedImageIndex.set(idx)"
                      >
                        <img
                          [src]="imgUrl"
                          [alt]="part()!.name + ' image ' + (idx + 1)"
                          referrerpolicy="no-referrer"
                          loading="lazy"
                          class="max-h-full max-w-full object-contain"
                          (error)="markImageFailed(imgUrl)"
                        />
                      </button>
                    }
                  </div>
                  <div class="text-xs text-gray-500 flex items-center justify-between">
                    <span>{{ visibleImages().length }} product images</span>
                    <button
                      type="button"
                      class="text-blue-600 font-medium hover:underline cursor-pointer"
                      (click)="openLightbox(activeImageIndex())"
                    >
                      View full size
                    </button>
                  </div>
                }
              } @else {
                <div
                  class="w-full h-56 rounded-lg border border-dashed border-gray-300 bg-gray-50 flex flex-col items-center justify-center text-center p-4 text-gray-400"
                >
                  <span class="text-xs font-bold uppercase tracking-wider mb-1">
                    {{ part()!.category.toUpperCase() }}
                  </span>
                  <span class="text-xs">No product image available</span>
                </div>
              }
            </div>

            <!-- Summary Info -->
            <div class="lg:col-span-8 space-y-4">
              <div class="flex flex-col md:flex-row justify-between gap-4">
                <div>
                  <div class="flex items-center gap-2 flex-wrap mb-2">
                    <bb-badge variant="primary">{{ part()!.category.toUpperCase() }}</bb-badge>
                    @if (part()!.manufacturer) {
                      <bb-badge variant="secondary">{{ part()!.manufacturer }}</bb-badge>
                    }
                    @if (part()!.release_year) {
                      <bb-badge variant="light">{{ part()!.release_year }}</bb-badge>
                    }
                    <bb-badge variant="light">ID #{{ part()!.id }}</bb-badge>
                  </div>
                  <h1 class="text-2xl sm:text-3xl font-bold text-gray-900 mb-1">{{ part()!.name }}</h1>
                  <p class="text-xs text-gray-500 mb-3 flex items-center flex-wrap gap-x-2 gap-y-1">
                    @if (part()!.model_number) {
                      <span>Model: <strong class="text-gray-700">{{ part()!.model_number }}</strong></span>
                      <span>&middot;</span>
                    }
                    <span>Slug: <code class="text-gray-700">{{ part()!.slug }}</code></span>
                  </p>
                  <div class="flex items-center flex-wrap gap-3 text-sm text-gray-700">
                    <bb-star-rating [value]="part()!.avg_rating ?? 0" />
                    <span>{{ part()!.reviews_count }} reviews</span>
                    @if (part()!.benchmark_score !== null && part()!.benchmark_score !== undefined) {
                      <span>&middot; Benchmark: <strong>{{ part()!.benchmark_score }}</strong></span>
                    }
                    @if (part()!.tdp_watts !== null && part()!.tdp_watts !== undefined) {
                      <span>&middot; TDP: <strong>{{ part()!.tdp_watts }}W</strong></span>
                    }
                  </div>
                </div>

                <div class="text-left md:text-right shrink-0">
                  <div class="text-xs uppercase font-semibold text-gray-500">Lowest In-Stock Price</div>
                  <div class="text-2xl font-extrabold text-blue-600">
                    {{ part()!.lowest_price_pln ? part()!.lowest_price_pln + ' PLN' : 'N/A' }}
                  </div>
                  <div class="text-xs text-gray-500 mt-1">
                    {{ part()!.offers.length }} retailer {{ part()!.offers.length === 1 ? 'offer' : 'offers' }}
                  </div>
                </div>
              </div>

              <!-- Core Database Fields Summary Grid -->
              <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-gray-100 text-xs">
                <div class="rounded-md bg-gray-50 border border-gray-200 p-2.5">
                  <div class="text-gray-500 uppercase font-semibold">Manufacturer</div>
                  <div class="text-sm font-semibold text-gray-900 mt-0.5">
                    {{ part()!.manufacturer || '—' }}
                  </div>
                </div>
                <div class="rounded-md bg-gray-50 border border-gray-200 p-2.5">
                  <div class="text-gray-500 uppercase font-semibold">Model Number</div>
                  <div class="text-sm font-semibold text-gray-900 mt-0.5 break-all">
                    {{ part()!.model_number || '—' }}
                  </div>
                </div>
                <div class="rounded-md bg-gray-50 border border-gray-200 p-2.5">
                  <div class="text-gray-500 uppercase font-semibold">Release Year</div>
                  <div class="text-sm font-semibold text-gray-900 mt-0.5">
                    {{ part()!.release_year ?? '—' }}
                  </div>
                </div>
                <div class="rounded-md bg-gray-50 border border-gray-200 p-2.5">
                  <div class="text-gray-500 uppercase font-semibold">TDP / Benchmark</div>
                  <div class="text-sm font-semibold text-gray-900 mt-0.5">
                    {{ part()!.tdp_watts !== null && part()!.tdp_watts !== undefined ? part()!.tdp_watts + 'W' : '—' }}
                    /
                    {{ part()!.benchmark_score ?? '—' }}
                  </div>
                </div>
              </div>

              <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-gray-500">
                <span>Added: <strong class="text-gray-700">{{ part()!.created_at | date: 'medium' }}</strong></span>
                <span>Updated: <strong class="text-gray-700">{{ part()!.updated_at | date: 'medium' }}</strong></span>
              </div>

              @if (part()!.ai_summary) {
                <bb-alert variant="info" title="AI Hardware Analysis">
                  {{ part()!.ai_summary }}
                </bb-alert>
              }
            </div>
          </div>
        </div>

        <!-- Additional Top-Level Database Fields (dynamically rendered if present) -->
        @if (extraDbEntries().length > 0) {
          <div class="bs-card">
            <div class="bs-card-header">Additional Product Information</div>
            <div class="bs-table-responsive">
              <table class="bs-table">
                <tbody>
                  @for (entry of extraDbEntries(); track entry.key) {
                    <tr>
                      <td class="font-semibold text-gray-700 w-1/3 align-top">{{ entry.label }}</td>
                      <td class="text-gray-900">
                        @switch (entry.kind) {
                          @case ('link') {
                            <a
                              [href]="entry.href"
                              target="_blank"
                              rel="noopener noreferrer"
                              class="text-blue-600 hover:underline break-all"
                            >
                              {{ entry.text }}
                            </a>
                          }
                          @case ('list') {
                            <div class="flex flex-wrap gap-1.5">
                              @for (item of entry.items; track $index) {
                                <bb-badge variant="light">{{ item }}</bb-badge>
                              }
                            </div>
                          }
                          @case ('object') {
                            <dl class="space-y-1 text-xs">
                              @for (sub of entry.nested; track sub.key) {
                                <div class="flex flex-wrap gap-x-2">
                                  <dt class="font-semibold text-gray-600">{{ sub.label }}:</dt>
                                  <dd class="text-gray-900 break-words">
                                    @if (sub.kind === 'link') {
                                      <a
                                        [href]="sub.href"
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        class="text-blue-600 hover:underline"
                                      >
                                        {{ sub.text }}
                                      </a>
                                    } @else if (sub.kind === 'list') {
                                      {{ sub.items?.join(', ') || '—' }}
                                    } @else {
                                      {{ sub.text }}
                                    }
                                  </dd>
                                </div>
                              }
                            </dl>
                          }
                          @default {
                            <span class="whitespace-pre-line break-words">{{ entry.text }}</span>
                          }
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </div>
        }

        <!-- Retailer Offers -->
        <div class="bs-card">
          <div class="bs-card-header">Retailer Offers ({{ part()!.offers.length }})</div>
          @if (part()!.offers.length === 0) {
            <div class="bs-card-body text-sm text-gray-600">No active retailer offers available.</div>
          } @else {
            <div class="bs-table-responsive">
              <table class="bs-table">
                <thead>
                  <tr>
                    <th>Retailer</th>
                    <th>Price</th>
                    <th>Availability</th>
                    <th>Reflink Info</th>
                    <th>Updated</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  @for (offer of part()!.offers; track offer.id) {
                    <tr>
                      <td>
                        <div class="font-semibold text-gray-900">{{ offer.retailer.name }}</div>
                        @if (offer.retailer.base_url) {
                          <a
                            [href]="offer.retailer.base_url"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="text-xs text-gray-500 hover:text-blue-600 hover:underline"
                          >
                            {{ offer.retailer.slug || offer.retailer.base_url }}
                          </a>
                        }
                      </td>
                      <td class="font-bold text-blue-600 whitespace-nowrap">
                        {{ offer.price_pln }} {{ offer.currency }}
                      </td>
                      <td>
                        <bb-badge [variant]="offer.in_stock ? 'success' : 'danger'" [pill]="true">
                          {{ offer.in_stock ? 'In Stock' : 'Out of Stock' }}
                        </bb-badge>
                      </td>
                      <td class="text-xs text-gray-600">
                        @if (offer.reflink) {
                          <div class="flex items-center gap-1.5 flex-wrap">
                            <bb-badge [variant]="offer.reflink.is_valid ? 'success' : 'secondary'" [pill]="true">
                              {{ offer.reflink.provider || 'Reflink' }}
                            </bb-badge>
                            <span>{{ offer.reflink.click_count }} clicks</span>
                          </div>
                          @if (offer.reflink.last_verified_at) {
                            <div class="text-[11px] text-gray-400 mt-0.5">
                              Verified {{ offer.reflink.last_verified_at | date: 'shortDate' }}
                            </div>
                          }
                        } @else {
                          <span class="text-gray-400">Direct link</span>
                        }
                      </td>
                      <td class="text-xs text-gray-500 whitespace-nowrap">
                        {{ offer.last_fetched_at | date: 'short' }}
                      </td>
                      <td class="text-right whitespace-nowrap">
                        <div class="inline-flex items-center gap-1.5">
                          @if (offer.reflink?.is_valid) {
                            <button
                              type="button"
                              class="bs-btn bs-btn-success bs-btn-sm"
                              (click)="openReflink(offer.reflink!.id)"
                            >
                              Go to Shop
                            </button>
                          }
                          @if (offer.product_url) {
                            <a
                              [href]="offer.product_url"
                              target="_blank"
                              rel="noopener noreferrer"
                              class="bs-btn bs-btn-outline-primary bs-btn-sm"
                            >
                              Product Page
                            </a>
                          }
                        </div>
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </div>

        <!-- Technical Specifications (All non-image DB specs cleanly formatted) -->
        @if (specEntries().length > 0) {
          <div class="bs-card">
            <div class="bs-card-header flex items-center justify-between gap-2">
              <span>Technical Specifications ({{ specEntries().length }})</span>
              <span class="text-xs font-normal text-gray-500">All database attributes</span>
            </div>
            <div class="bs-table-responsive">
              <table class="bs-table">
                <tbody>
                  @for (entry of specEntries(); track entry.key) {
                    <tr>
                      <td class="font-semibold text-gray-700 w-1/3 align-top">{{ entry.label }}</td>
                      <td class="text-gray-900">
                        @switch (entry.kind) {
                          @case ('link') {
                            <a
                              [href]="entry.href"
                              target="_blank"
                              rel="noopener noreferrer"
                              class="text-blue-600 hover:underline break-all"
                            >
                              {{ entry.text }}
                            </a>
                          }
                          @case ('list') {
                            <div class="flex flex-wrap gap-1.5">
                              @for (item of entry.items; track $index) {
                                <bb-badge variant="light">{{ item }}</bb-badge>
                              }
                            </div>
                          }
                          @case ('object') {
                            <dl class="space-y-1 text-xs">
                              @for (sub of entry.nested; track sub.key) {
                                <div class="flex flex-wrap gap-x-2">
                                  <dt class="font-semibold text-gray-600">{{ sub.label }}:</dt>
                                  <dd class="text-gray-900 break-words">
                                    @if (sub.kind === 'link') {
                                      <a
                                        [href]="sub.href"
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        class="text-blue-600 hover:underline"
                                      >
                                        {{ sub.text }}
                                      </a>
                                    } @else if (sub.kind === 'list') {
                                      {{ sub.items?.join(', ') || '—' }}
                                    } @else {
                                      {{ sub.text }}
                                    }
                                  </dd>
                                </div>
                              }
                            </dl>
                          }
                          @default {
                            <span class="whitespace-pre-line break-words">{{ entry.text }}</span>
                          }
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </div>
        }

        <!-- On-Site Community Reviews Table -->
        <div class="bs-card">
          <div class="bs-card-header flex items-center justify-between gap-2">
            <span>BuildBoard Community Reviews ({{ part()!.reviews.length }})</span>
            <span class="text-xs font-normal text-gray-500">Reviews submitted by BuildBoard members</span>
          </div>
          <div class="bs-card-body space-y-5">
            @if (auth.isAuthenticated()) {
              <form (ngSubmit)="submitReview()" class="p-4 rounded-md bg-gray-50 border border-gray-200 space-y-3">
                <div class="font-semibold text-sm text-gray-900">Write or Update Your Review</div>
                <div class="flex items-center gap-3">
                  <span class="text-sm text-gray-700">Your Rating:</span>
                  <bb-star-rating [value]="reviewRating" [interactive]="true" (rated)="reviewRating = $event" />
                </div>
                <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    name="pros"
                    class="bs-form-control"
                    [(ngModel)]="reviewPros"
                    placeholder="Pros (e.g., quiet, cool, great value)"
                  />
                  <input
                    type="text"
                    name="cons"
                    class="bs-form-control"
                    [(ngModel)]="reviewCons"
                    placeholder="Cons (e.g., high power draw)"
                  />
                </div>
                <textarea
                  name="comment"
                  rows="3"
                  class="bs-form-control"
                  [(ngModel)]="reviewComment"
                  placeholder="Detailed experience with this component..."
                ></textarea>
                <button type="submit" class="bs-btn bs-btn-primary bs-btn-sm" [disabled]="submittingReview()">
                  {{ submittingReview() ? 'Saving...' : 'Submit Review' }}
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
                to review this component.
              </bb-alert>
            }

            @if (part()!.reviews.length === 0) {
              <p class="text-sm text-gray-500">No BuildBoard reviews yet. Be the first to review this part.</p>
            } @else {
              <div class="bs-table-responsive border border-gray-200 rounded-md overflow-hidden">
                <table class="bs-table">
                  <thead>
                    <tr>
                      <th>Author</th>
                      <th>Rating</th>
                      <th>Pros &amp; Cons</th>
                      <th>Review</th>
                      <th>Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (review of part()!.reviews; track review.id) {
                      <tr>
                        <td class="whitespace-nowrap">
                          <a
                            [routerLink]="['/users', review.author_username]"
                            class="font-semibold text-blue-600 hover:underline"
                          >
                            {{ review.author_username }}
                          </a>
                        </td>
                        <td class="whitespace-nowrap">
                          <bb-star-rating [value]="review.rating" size="sm" [showValue]="false" />
                        </td>
                        <td class="text-xs space-y-1 min-w-[180px]">
                          @if (review.pros) {
                            <div class="text-emerald-700"><strong>+</strong> {{ review.pros }}</div>
                          }
                          @if (review.cons) {
                            <div class="text-red-700"><strong>&minus;</strong> {{ review.cons }}</div>
                          }
                          @if (!review.pros && !review.cons) {
                            <span class="text-gray-400">—</span>
                          }
                        </td>
                        <td class="text-sm text-gray-800 max-w-md">
                          {{ review.comment || '—' }}
                        </td>
                        <td class="text-xs text-gray-500 whitespace-nowrap">
                          {{ review.created_at | date: 'mediumDate' }}
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          </div>
        </div>
      </div>

      <!-- Lightbox Modal -->
      @if (lightboxOpen() && visibleImages().length > 0) {
        <div
          class="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4"
          (click)="lightboxOpen.set(false)"
        >
          <div
            class="relative max-w-4xl w-full bg-white rounded-lg p-4 shadow-xl"
            (click)="$event.stopPropagation()"
          >
            <div class="flex items-center justify-between gap-2 pb-3 mb-3 border-b border-gray-200">
              <div class="text-sm font-semibold text-gray-900 truncate">
                {{ part()!.name }} ({{ activeImageIndex() + 1 }} / {{ visibleImages().length }})
              </div>
              <button
                type="button"
                class="bs-btn bs-btn-outline-secondary bs-btn-sm"
                (click)="lightboxOpen.set(false)"
              >
                Close &times;
              </button>
            </div>

            <div class="relative flex items-center justify-center bg-gray-50 rounded-md min-h-[320px] max-h-[70vh] p-4">
              <img
                [src]="activeImageUrl()"
                [alt]="part()!.name"
                referrerpolicy="no-referrer"
                class="max-h-[65vh] max-w-full object-contain"
              />
            </div>

            @if (visibleImages().length > 1) {
              <div class="mt-3 flex items-center justify-between">
                <button
                  type="button"
                  class="bs-btn bs-btn-outline-secondary bs-btn-sm"
                  (click)="stepLightbox(-1)"
                >
                  &larr; Previous
                </button>
                <button
                  type="button"
                  class="bs-btn bs-btn-outline-secondary bs-btn-sm"
                  (click)="stepLightbox(1)"
                >
                  Next &rarr;
                </button>
              </div>
            }
          </div>
        </div>
      }
    }
  `,
})
export class PartDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  protected readonly router = inject(Router);
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly part = signal<PartDetail | null>(null);
  readonly submittingReview = signal(false);

  readonly selectedImageIndex = signal(0);
  readonly failedImages = signal<ReadonlySet<string>>(new Set());
  readonly lightboxOpen = signal(false);

  private readonly parsedData = computed<{
    images: string[];
    specEntries: FormattedEntry[];
    extraEntries: FormattedEntry[];
  }>(() => {
    const current = this.part();
    if (!current) {
      return { images: [], specEntries: [], extraEntries: [] };
    }

    const primaryImages = extractImagesFromValue(current.image_url, 'image_url').urls;
    const topLevel = partitionRecordImagesAndEntries(
      current as Record<string, unknown>,
      HANDLED_PART_KEYS
    );
    const specs = partitionRecordImagesAndEntries(current.specs);

    return {
      images: dedupeUrls([...primaryImages, ...topLevel.images, ...specs.images]),
      specEntries: specs.entries,
      extraEntries: topLevel.entries,
    };
  });

  readonly visibleImages = computed(() => {
    const failed = this.failedImages();
    return this.parsedData().images.filter((url) => !failed.has(url));
  });

  readonly activeImageIndex = computed(() => {
    const imgs = this.visibleImages();
    if (imgs.length === 0) return 0;
    return Math.min(this.selectedImageIndex(), imgs.length - 1);
  });

  readonly activeImageUrl = computed(() => {
    const imgs = this.visibleImages();
    return imgs[this.activeImageIndex()] ?? '';
  });

  readonly specEntries = computed(() => this.parsedData().specEntries);
  readonly extraDbEntries = computed(() => this.parsedData().extraEntries);

  reviewRating = 5;
  reviewPros = '';
  reviewCons = '';
  reviewComment = '';

  ngOnInit(): void {
    const slug = this.route.snapshot.paramMap.get('slug') || '';
    this.loadPart(slug);
  }

  private loadPart(slug: string): void {
    this.loading.set(true);
    this.selectedImageIndex.set(0);
    this.failedImages.set(new Set());
    this.api.getPart(slug).subscribe({
      next: (data) => {
        this.part.set(data);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  markImageFailed(url: string): void {
    if (!url) return;
    this.failedImages.update((prev) => {
      if (prev.has(url)) return prev;
      const next = new Set(prev);
      next.add(url);
      return next;
    });
  }

  openLightbox(index: number): void {
    this.selectedImageIndex.set(index);
    this.lightboxOpen.set(true);
  }

  stepLightbox(delta: number): void {
    const count = this.visibleImages().length;
    if (count <= 1) return;
    const next = (this.activeImageIndex() + delta + count) % count;
    this.selectedImageIndex.set(next);
  }

  submitReview(): void {
    const current = this.part();
    if (!current) return;
    this.submittingReview.set(true);
    this.api
      .addPartReview(current.slug, {
        rating: this.reviewRating,
        pros: this.reviewPros.trim(),
        cons: this.reviewCons.trim(),
        comment: this.reviewComment.trim(),
      })
      .subscribe({
        next: () => {
          this.submittingReview.set(false);
          this.reviewPros = '';
          this.reviewCons = '';
          this.reviewComment = '';
          this.toast.success('Review saved! (+15 XP for new reviews)');
          this.loadPart(current.slug);
        },
        error: () => {
          this.submittingReview.set(false);
          this.toast.error('Could not save review.');
        },
      });
  }

  openReflink(reflinkId: number): void {
    this.api.trackReflinkClick(reflinkId).subscribe({
      next: (res) => window.open(res.referral_url, '_blank', 'noopener,noreferrer'),
      error: () => this.toast.error('Could not open shop link.'),
    });
  }
}
