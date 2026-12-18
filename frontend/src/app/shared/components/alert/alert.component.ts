import { Component, EventEmitter, Input, Output } from '@angular/core';

export type AlertVariant = 'primary' | 'secondary' | 'success' | 'danger' | 'warning' | 'info';

@Component({
  selector: 'bb-alert',
  standalone: true,
  template: `
    @if (!dismissed) {
      <div
        role="alert"
        class="bs-alert bb-animate-fade-in"
        [class]="'bs-alert bs-alert-' + variant + ' bb-animate-fade-in'"
      >
        <div class="flex-1">
          @if (title) {
            <div class="font-semibold mb-0.5">{{ title }}</div>
          }
          <ng-content />
        </div>
        @if (dismissible) {
          <button
            type="button"
            class="opacity-70 hover:opacity-100 text-lg leading-none px-1 cursor-pointer transition-opacity"
            aria-label="Dismiss alert"
            (click)="close()"
          >
            &times;
          </button>
        }
      </div>
    }
  `,
})
export class AlertComponent {
  @Input() variant: AlertVariant = 'info';
  @Input() title?: string;
  @Input() dismissible = false;
  @Output() closed = new EventEmitter<void>();

  dismissed = false;

  close(): void {
    this.dismissed = true;
    this.closed.emit();
  }
}
