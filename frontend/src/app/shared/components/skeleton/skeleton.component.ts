import { Component, Input } from '@angular/core';

export type SkeletonVariant = 'card' | 'table' | 'list' | 'detail' | 'profile' | 'stat' | 'text';

@Component({
  selector: 'bb-skeleton',
  standalone: true,
  template: `
    @switch (variant) {
      @case ('card') {
        <div class="flex-1 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4 content-start">
          @for (item of items; track $index) {
            <div class="bs-card">
              <div class="bb-skeleton h-40 w-full rounded-none"></div>
              <div class="bs-card-body space-y-3">
                <div class="flex items-center justify-between gap-2">
                  <div class="bb-skeleton h-5 w-2/3"></div>
                  <div class="bb-skeleton bb-skeleton-pill h-5 w-16"></div>
                </div>
                <div class="bb-skeleton h-3.5 w-full"></div>
                <div class="bb-skeleton h-3.5 w-4/5"></div>
                <div class="pt-2 flex items-center justify-between border-t border-gray-100">
                  <div class="bb-skeleton h-4 w-24"></div>
                  <div class="bb-skeleton h-4 w-20"></div>
                </div>
              </div>
            </div>
          }
        </div>
      }
      @case ('table') {
        <div class="bs-card flex-1 h-full flex flex-col">
          <div class="p-4 flex-1 flex flex-col justify-between gap-3">
            <div class="bb-skeleton h-8 w-full"></div>
            @for (item of items; track $index) {
              <div class="grid grid-cols-12 gap-3 items-center py-2 border-b border-gray-100 last:border-0">
                <div class="col-span-4 bb-skeleton h-4"></div>
                <div class="col-span-2 bb-skeleton h-4"></div>
                <div class="col-span-2 bb-skeleton h-4"></div>
                <div class="col-span-2 bb-skeleton h-4"></div>
                <div class="col-span-2 bb-skeleton h-7"></div>
              </div>
            }
          </div>
        </div>
      }
      @case ('list') {
        <div class="bs-card divide-y divide-gray-200 flex-1 h-full flex flex-col">
          @for (item of items; track $index) {
            <div class="px-5 py-4 flex-1 flex items-center justify-between gap-4">
              <div class="flex-1 space-y-2">
                <div class="flex items-center gap-2">
                  <div class="bb-skeleton bb-skeleton-pill h-4 w-20"></div>
                  <div class="bb-skeleton h-4 w-1/2"></div>
                </div>
                <div class="bb-skeleton h-3 w-1/3"></div>
              </div>
              <div class="bb-skeleton h-6 w-16 shrink-0"></div>
            </div>
          }
        </div>
      }
      @case ('stat') {
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
          @for (item of items; track $index) {
            <div class="bs-card bs-card-body space-y-2">
              <div class="bb-skeleton h-3.5 w-24"></div>
              <div class="bb-skeleton h-8 w-20"></div>
              <div class="bb-skeleton h-3 w-32"></div>
            </div>
          }
        </div>
      }
      @case ('profile') {
        <div class="bs-card">
          <div class="bb-skeleton h-32 w-full rounded-none"></div>
          <div class="bs-card-body flex flex-col sm:flex-row items-start sm:items-center gap-4">
            <div class="bb-skeleton bb-skeleton-circle h-20 w-20 shrink-0 -mt-12 border-4 border-white"></div>
            <div class="flex-1 space-y-2 w-full">
              <div class="bb-skeleton h-6 w-48"></div>
              <div class="bb-skeleton h-4 w-72"></div>
              <div class="bb-skeleton h-3 w-full max-w-md"></div>
            </div>
          </div>
        </div>
      }
      @case ('detail') {
        <div class="space-y-4">
          <div class="bs-card bs-card-body space-y-4">
            <div class="bb-skeleton h-8 w-2/3"></div>
            <div class="flex gap-2">
              <div class="bb-skeleton bb-skeleton-pill h-6 w-20"></div>
              <div class="bb-skeleton bb-skeleton-pill h-6 w-24"></div>
              <div class="bb-skeleton bb-skeleton-pill h-6 w-28"></div>
            </div>
            <div class="bb-skeleton h-4 w-full"></div>
            <div class="bb-skeleton h-4 w-11/12"></div>
            <div class="bb-skeleton h-4 w-3/4"></div>
          </div>
          <div class="bs-card bs-card-body space-y-3">
            <div class="bb-skeleton h-6 w-44"></div>
            <div class="bb-skeleton h-10 w-full"></div>
            <div class="bb-skeleton h-10 w-full"></div>
            <div class="bb-skeleton h-10 w-full"></div>
          </div>
        </div>
      }
      @default {
        <div class="space-y-2">
          @for (item of items; track $index) {
            <div class="bb-skeleton h-4 w-full"></div>
          }
        </div>
      }
    }
  `,
})
export class SkeletonComponent {
  @Input() variant: SkeletonVariant = 'card';
  @Input() count = 3;

  get items(): number[] {
    return Array.from({ length: Math.max(1, this.count) }, (_, i) => i);
  }
}
