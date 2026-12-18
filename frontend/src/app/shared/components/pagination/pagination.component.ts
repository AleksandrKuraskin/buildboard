import { Component, EventEmitter, Input, Output } from '@angular/core';

@Component({
  selector: 'bb-pagination',
  standalone: true,
  host: {
    '[class.hidden]': 'totalPages <= 1',
  },
  template: `
    @if (totalPages > 1) {
      <nav aria-label="Page navigation" class="flex items-center justify-between flex-wrap gap-3 mt-6">
        <p class="text-sm text-gray-600">
          Page <span class="font-semibold text-gray-900">{{ currentPage }}</span> of
          <span class="font-semibold text-gray-900">{{ totalPages }}</span>
          ({{ totalItems }} items)
        </p>
        <ul class="inline-flex items-center -space-x-px rounded-md shadow-xs">
          <li>
            <button
              type="button"
              class="px-3 py-1.5 text-sm font-medium border border-gray-300 rounded-l-md bg-white text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors"
              [disabled]="currentPage <= 1"
              (click)="selectPage(currentPage - 1)"
            >
              Previous
            </button>
          </li>
          @for (page of visiblePages; track page) {
            <li>
              <button
                type="button"
                class="px-3 py-1.5 text-sm font-medium border border-gray-300 cursor-pointer transition-colors"
                [class.bg-blue-600]="page === currentPage"
                [class.text-white]="page === currentPage"
                [class.border-blue-600]="page === currentPage"
                [class.bg-white]="page !== currentPage"
                [class.text-gray-700]="page !== currentPage"
                [class.hover:bg-gray-50]="page !== currentPage"
                (click)="selectPage(page)"
              >
                {{ page }}
              </button>
            </li>
          }
          <li>
            <button
              type="button"
              class="px-3 py-1.5 text-sm font-medium border border-gray-300 rounded-r-md bg-white text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors"
              [disabled]="currentPage >= totalPages"
              (click)="selectPage(currentPage + 1)"
            >
              Next
            </button>
          </li>
        </ul>
      </nav>
    }
  `,
})
export class PaginationComponent {
  @Input() currentPage = 1;
  @Input() totalItems = 0;
  @Input() pageSize = 20;
  @Output() pageChange = new EventEmitter<number>();

  get totalPages(): number {
    return Math.max(1, Math.ceil(this.totalItems / this.pageSize));
  }

  get visiblePages(): number[] {
    const start = Math.max(1, this.currentPage - 2);
    const end = Math.min(this.totalPages, start + 4);
    const pages: number[] = [];
    for (let p = start; p <= end; p++) {
      pages.push(p);
    }
    return pages;
  }

  selectPage(page: number): void {
    if (page >= 1 && page <= this.totalPages && page !== this.currentPage) {
      this.pageChange.emit(page);
    }
  }
}
