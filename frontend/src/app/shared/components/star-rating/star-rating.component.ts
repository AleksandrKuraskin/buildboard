import { Component, EventEmitter, Input, Output } from '@angular/core';

@Component({
  selector: 'bb-star-rating',
  standalone: true,
  template: `
    <div class="inline-flex items-center gap-0.5" [attr.aria-label]="'Rating ' + value + ' out of 5'">
      @for (star of stars; track star) {
        <button
          type="button"
          class="leading-none transition-transform"
          [class.text-lg]="size === 'md'"
          [class.text-sm]="size === 'sm'"
          [class.text-2xl]="size === 'lg'"
          [class.cursor-pointer]="interactive"
          [class.hover:scale-110]="interactive"
          [class.cursor-default]="!interactive"
          [class.text-amber-400]="star <= (hovered || Math.round(value))"
          [class.text-gray-300]="star > (hovered || Math.round(value))"
          [disabled]="!interactive"
          (mouseenter)="interactive && (hovered = star)"
          (mouseleave)="interactive && (hovered = 0)"
          (click)="interactive && rated.emit(star)"
        >
          &#9733;
        </button>
      }
      @if (showValue) {
        <span class="ml-1 text-xs font-medium text-gray-600">
          {{ value > 0 ? value.toFixed(1) : '—' }}
        </span>
      }
    </div>
  `,
})
export class StarRatingComponent {
  protected readonly Math = Math;
  @Input() value = 0;
  @Input() interactive = false;
  @Input() showValue = true;
  @Input() size: 'sm' | 'md' | 'lg' = 'md';
  @Output() rated = new EventEmitter<number>();

  stars = [1, 2, 3, 4, 5];
  hovered = 0;
}
