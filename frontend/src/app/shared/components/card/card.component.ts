import { Component, Input } from '@angular/core';

@Component({
  selector: 'bb-card',
  standalone: true,
  template: `
    <div class="bs-card" [class.bs-card-hover]="hoverable">
      @if (header) {
        <div class="bs-card-header flex items-center justify-between gap-2">
          <span>{{ header }}</span>
          <ng-content select="[card-header-actions]" />
        </div>
      }
      <div [class]="noPadding ? '' : 'bs-card-body'">
        <ng-content />
      </div>
      @if (hasFooter) {
        <div class="bs-card-footer">
          <ng-content select="[card-footer]" />
        </div>
      }
    </div>
  `,
})
export class CardComponent {
  @Input() header?: string;
  @Input() hoverable = false;
  @Input() noPadding = false;
  @Input() hasFooter = false;
}
