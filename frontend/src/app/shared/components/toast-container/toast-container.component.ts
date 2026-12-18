import { Component, inject } from '@angular/core';
import { ToastService } from '../../../core/services/toast.service';

@Component({
  selector: 'bb-toast-container',
  standalone: true,
  template: `
    <div
      class="fixed bottom-4 right-4 z-50 flex flex-col gap-2 w-full max-w-sm pointer-events-none px-4 sm:px-0"
      aria-live="polite"
    >
      @for (toast of toastService.toasts(); track toast.id) {
        <div
          class="pointer-events-auto bs-alert shadow-lg bb-animate-toast"
          [class]="'pointer-events-auto bs-alert bs-alert-' + toast.variant + ' shadow-lg bb-animate-toast'"
        >
          <div class="flex-1 text-sm">
            @if (toast.title) {
              <div class="font-semibold">{{ toast.title }}</div>
            }
            <div>{{ toast.message }}</div>
          </div>
          <button
            type="button"
            class="opacity-70 hover:opacity-100 text-lg leading-none cursor-pointer"
            aria-label="Close notification"
            (click)="toastService.dismiss(toast.id)"
          >
            &times;
          </button>
        </div>
      }
    </div>
  `,
})
export class ToastContainerComponent {
  protected readonly toastService = inject(ToastService);
}
