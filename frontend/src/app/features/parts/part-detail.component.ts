import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { DatePipe, KeyValuePipe } from '@angular/common';
import { ApiService } from '../../core/services/api.service';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { PartDetail } from '../../core/models/api.models';
import { BadgeComponent } from '../../shared/components/badge/badge.component';
import { SkeletonComponent } from '../../shared/components/skeleton/skeleton.component';
import { StarRatingComponent } from '../../shared/components/star-rating/star-rating.component';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-part-detail',
  standalone: true,
  imports: [
    FormsModule,
    RouterLink,
    DatePipe,
    KeyValuePipe,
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
        <div class="bs-card bs-card-body">
          <div class="flex flex-col md:flex-row justify-between gap-6">
            <div>
              <div class="flex items-center gap-2 mb-2">
                <bb-badge variant="primary">{{ part()!.category.toUpperCase() }}</bb-badge>
                <bb-badge variant="secondary">{{ part()!.manufacturer }}</bb-badge>
                @if (part()!.release_year) {
                  <bb-badge variant="light">{{ part()!.release_year }}</bb-badge>
                }
              </div>
              <h1 class="text-2xl sm:text-3xl font-bold text-gray-900 mb-1">{{ part()!.name }}</h1>
              @if (part()!.model_number) {
                <p class="text-sm text-gray-500 mb-3">Model: {{ part()!.model_number }}</p>
              }
              <div class="flex items-center gap-4 text-sm text-gray-700">
                <bb-star-rating [value]="part()!.avg_rating ?? 0" />
                <span>{{ part()!.reviews_count }} reviews</span>
                @if (part()!.benchmark_score) {
                  <span>&middot; Benchmark: <strong>{{ part()!.benchmark_score }}</strong></span>
                }
                @if (part()!.tdp_watts) {
                  <span>&middot; TDP: <strong>{{ part()!.tdp_watts }}W</strong></span>
                }
              </div>
            </div>

            <div class="text-left md:text-right">
              <div class="text-xs uppercase font-semibold text-gray-500">Lowest In-Stock Price</div>
              <div class="text-2xl font-extrabold text-blue-600">
                {{ part()!.lowest_price_pln ? part()!.lowest_price_pln + ' PLN' : 'N/A' }}
              </div>
            </div>
          </div>

          @if (part()!.ai_summary) {
            <div class="mt-5">
              <bb-alert variant="info" title="AI Hardware Analysis">
                {{ part()!.ai_summary }}
              </bb-alert>
            </div>
          }
        </div>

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
                    <th>Updated</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  @for (offer of part()!.offers; track offer.id) {
                    <tr>
                      <td class="font-semibold">{{ offer.retailer.name }}</td>
                      <td class="font-bold text-blue-600">{{ offer.price_pln }} {{ offer.currency }}</td>
                      <td>
                        <bb-badge [variant]="offer.in_stock ? 'success' : 'danger'" [pill]="true">
                          {{ offer.in_stock ? 'In Stock' : 'Out of Stock' }}
                        </bb-badge>
                      </td>
                      <td class="text-xs text-gray-500">{{ offer.last_fetched_at | date: 'short' }}</td>
                      <td class="text-right">
                        @if (offer.reflink?.is_valid) {
                          <button
                            type="button"
                            class="bs-btn bs-btn-success bs-btn-sm"
                            (click)="openReflink(offer.reflink!.id)"
                          >
                            Go to Shop
                          </button>
                        } @else {
                          <a
                            [href]="offer.product_url"
                            target="_blank"
                            rel="noopener noreferrer"
                            class="bs-btn bs-btn-outline-primary bs-btn-sm"
                          >
                            View Offer
                          </a>
                        }
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          }
        </div>

        <!-- Specifications -->
        @if (part()!.specs && (part()!.specs | keyvalue).length > 0) {
          <div class="bs-card">
            <div class="bs-card-header">Technical Specifications</div>
            <div class="bs-table-responsive">
              <table class="bs-table">
                <tbody>
                  @for (entry of part()!.specs | keyvalue; track entry.key) {
                    <tr>
                      <td class="font-semibold text-gray-700 w-1/3 capitalize">{{ entry.key }}</td>
                      <td class="text-gray-900">{{ entry.value }}</td>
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
                <a routerLink="/login" class="font-semibold underline">Sign in</a> to review this component.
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
    }
  `,
})
export class PartDetailComponent implements OnInit {
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  private readonly toast = inject(ToastService);

  readonly loading = signal(true);
  readonly part = signal<PartDetail | null>(null);
  readonly submittingReview = signal(false);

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
    this.api.getPart(slug).subscribe({
      next: (data) => {
        this.part.set(data);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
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
