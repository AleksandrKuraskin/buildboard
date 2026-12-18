import { Injectable, signal } from '@angular/core';

export type ToastVariant = 'primary' | 'success' | 'danger' | 'warning' | 'info';

export interface ToastMessage {
  id: number;
  title?: string;
  message: string;
  variant: ToastVariant;
}

@Injectable({ providedIn: 'root' })
export class ToastService {
  private nextId = 1;
  readonly toasts = signal<ToastMessage[]>([]);

  show(message: string, variant: ToastVariant = 'info', title?: string, durationMs = 4000): void {
    const id = this.nextId++;
    this.toasts.update((list) => [...list, { id, title, message, variant }]);
    if (durationMs > 0) {
      setTimeout(() => this.dismiss(id), durationMs);
    }
  }

  success(message: string, title = 'Success'): void {
    this.show(message, 'success', title);
  }

  error(message: string, title = 'Error'): void {
    this.show(message, 'danger', title, 5500);
  }

  info(message: string, title = 'Info'): void {
    this.show(message, 'info', title);
  }

  warning(message: string, title = 'Notice'): void {
    this.show(message, 'warning', title, 5000);
  }

  dismiss(id: number): void {
    this.toasts.update((list) => list.filter((item) => item.id !== id));
  }
}
