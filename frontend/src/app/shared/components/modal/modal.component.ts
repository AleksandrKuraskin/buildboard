import { Component, EventEmitter, HostListener, Input, Output } from '@angular/core';

@Component({
  selector: 'bb-modal',
  standalone: true,
  template: `
    @if (open) {
      <div
        class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-[1px] bb-animate-fade-in"
        (click)="onBackdropClick($event)"
      >
        <div
          class="bg-white rounded-lg shadow-xl border border-gray-200 w-full bb-animate-scale-in overflow-hidden"
          [class.max-w-md]="size === 'sm'"
          [class.max-w-xl]="size === 'md'"
          [class.max-w-3xl]="size === 'lg'"
          role="dialog"
          aria-modal="true"
        >
          <div class="flex items-center justify-between px-5 py-3.5 border-b border-gray-200 bg-gray-50">
            <h3 class="text-lg font-semibold text-gray-900">{{ title }}</h3>
            <button
              type="button"
              class="text-gray-500 hover:text-gray-800 text-2xl leading-none px-1 cursor-pointer transition-colors"
              aria-label="Close modal"
              (click)="closed.emit()"
            >
              &times;
            </button>
          </div>
          <div class="p-5 max-h-[75vh] overflow-y-auto">
            <ng-content />
          </div>
        </div>
      </div>
    }
  `,
})
export class ModalComponent {
  @Input() open = false;
  @Input() title = '';
  @Input() size: 'sm' | 'md' | 'lg' = 'md';
  @Output() closed = new EventEmitter<void>();

  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.open) {
      this.closed.emit();
    }
  }

  onBackdropClick(event: MouseEvent): void {
    if (event.target === event.currentTarget) {
      this.closed.emit();
    }
  }
}
