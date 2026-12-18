import { Component, OnDestroy, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/services/api.service';
import { ToastService } from '../../core/services/toast.service';
import { PartCategory, PartListItem } from '../../core/models/api.models';
import { AlertComponent } from '../../shared/components/alert/alert.component';
import { BadgeComponent } from '../../shared/components/badge/badge.component';

interface ComponentSlot {
  id: string;
  category: PartCategory;
  label: string;
  required: boolean;
  mode: 'db' | 'custom';
  partId: number | null;
  customName: string;
  quantity: number;
  customPrice: string;
  reporting: boolean;
  reported: boolean;
}

interface PendingImage {
  id: string;
  file: File;
  previewUrl: string;
}

const CORE_SLOTS: Array<{ category: PartCategory; label: string; required: boolean }> = [
  { category: 'cpu', label: 'CPU (Processor)', required: true },
  { category: 'motherboard', label: 'Motherboard', required: true },
  { category: 'ram', label: 'RAM (Memory)', required: true },
  { category: 'storage', label: 'Storage (SSD / HDD)', required: true },
  { category: 'psu', label: 'Power Supply (PSU)', required: true },
  { category: 'case', label: 'PC Case', required: true },
  { category: 'gpu', label: 'GPU (Graphics Card)', required: false },
  { category: 'cooling', label: 'CPU Cooling', required: false },
];

@Component({
  selector: 'bb-build-create',
  standalone: true,
  imports: [FormsModule, RouterLink, AlertComponent, BadgeComponent],
  template: `
    <div class="w-full max-w-4xl mx-auto">
      <div class="mb-4 text-sm">
        <a routerLink="/builds" class="text-blue-600 hover:underline">&larr; Back to Builds</a>
      </div>

      <div class="bs-card">
        <div class="bs-card-header text-lg">Publish a New PC Build</div>
        <div class="bs-card-body">
          @if (error()) {
            <div class="mb-4">
              <bb-alert variant="danger" [dismissible]="true" (closed)="error.set(null)">
                {{ error() }}
              </bb-alert>
            </div>
          }

          <form (ngSubmit)="submit()" class="space-y-6">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div class="sm:col-span-2">
                <label class="bs-form-label" for="build-title">Build Title</label>
                <input
                  id="build-title"
                  name="title"
                  type="text"
                  class="bs-form-control"
                  required
                  [(ngModel)]="title"
                  placeholder="e.g., 1440p Silent Ryzen Gaming Rig"
                />
              </div>
              <div>
                <label class="bs-form-label" for="build-use-case">Use Case</label>
                <select id="build-use-case" name="useCase" class="bs-form-select" [(ngModel)]="useCase">
                  <option value="gaming">Gaming</option>
                  <option value="workstation">Workstation</option>
                  <option value="office">Office</option>
                  <option value="streaming">Streaming</option>
                  <option value="budget">Budget</option>
                  <option value="custom">Custom</option>
                </select>
              </div>
            </div>

            <div>
              <label class="bs-form-label" for="build-desc">Description</label>
              <textarea
                id="build-desc"
                name="description"
                rows="4"
                class="bs-form-control"
                [(ngModel)]="description"
                placeholder="Tell the community about performance, thermals, noise levels, and why you picked these parts..."
              ></textarea>
            </div>

            <!-- Drag-and-Drop Image Uploader -->
            <div class="space-y-3">
              <div class="flex items-center justify-between">
                <label class="bs-form-label !mb-0">Build Photos</label>
                <span class="text-xs text-gray-500">
                  First image is always the thumbnail. Drag to reorder or click "Set as Thumbnail".
                </span>
              </div>

              <div
                class="rounded-lg border-2 border-dashed p-6 text-center transition-colors cursor-pointer"
                [class.border-blue-600]="isDragOver()"
                [class.bg-blue-50]="isDragOver()"
                [class.border-gray-300]="!isDragOver()"
                [class.bg-gray-50]="!isDragOver()"
                (dragover)="onDropzoneDragOver($event)"
                (dragleave)="isDragOver.set(false)"
                (drop)="onDropzoneDrop($event)"
                (click)="fileInput.click()"
              >
                <input
                  #fileInput
                  type="file"
                  class="hidden"
                  accept="image/jpeg,image/png,image/webp,image/gif"
                  multiple
                  (change)="onFileInputChange($event)"
                />
                <div class="mx-auto mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-blue-100 text-blue-600">
                  <svg class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
                  </svg>
                </div>
                <p class="text-sm font-medium text-gray-900">
                  Drag &amp; drop build photos here, or <span class="text-blue-600 underline">browse files</span>
                </p>
                <p class="text-xs text-gray-500 mt-1">JPG, PNG, WebP, or GIF up to 10 MB each</p>
              </div>

              @if (images().length > 0) {
                <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
                  @for (img of images(); track img.id; let idx = $index) {
                    <div
                      class="relative rounded-lg overflow-hidden border bg-white transition-all cursor-grab active:cursor-grabbing"
                      [class.ring-2]="idx === 0"
                      [class.ring-blue-600]="idx === 0"
                      [class.border-blue-600]="idx === 0"
                      [class.border-gray-200]="idx !== 0"
                      draggable="true"
                      (dragstart)="onImageDragStart(idx)"
                      (dragover)="onImageDragOver($event)"
                      (drop)="onImageDrop($event, idx)"
                    >
                      <img [src]="img.previewUrl" [alt]="img.file.name" class="w-full h-28 object-cover" />
                      @if (idx === 0) {
                        <span
                          class="absolute top-1.5 left-1.5 inline-flex items-center gap-1 rounded-full bg-blue-600 text-white text-[11px] font-semibold px-2 py-0.5 shadow-sm"
                        >
                          ★ Thumbnail
                        </span>
                      }
                      <div class="p-2 flex items-center justify-between gap-1 bg-white border-t border-gray-100">
                        @if (idx !== 0) {
                          <button
                            type="button"
                            class="text-xs font-semibold text-blue-600 hover:underline cursor-pointer"
                            (click)="setAsThumbnail(idx)"
                          >
                            Set Thumbnail
                          </button>
                        } @else {
                          <span class="text-xs font-medium text-gray-500">Cover photo</span>
                        }
                        <button
                          type="button"
                          class="text-xs text-red-600 hover:underline cursor-pointer"
                          (click)="removeImage(idx)"
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  }
                </div>
              }
            </div>

            <!-- Required & Optional PC Components -->
            <div class="p-4 rounded-lg bg-gray-50 border border-gray-200 space-y-4">
              <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                <div>
                  <h2 class="font-semibold text-base text-gray-900">PC Components</h2>
                  <p class="text-xs text-gray-600">
                    All essential components (CPU, Motherboard, RAM, Storage, PSU, PC Case) are required for a working build.
                  </p>
                </div>
                <bb-badge
                  [variant]="missingRequiredLabels().length === 0 ? 'success' : 'warning'"
                  [pill]="true"
                >
                  {{ missingRequiredLabels().length === 0 ? 'All required parts set' : missingRequiredLabels().length + ' required missing' }}
                </bb-badge>
              </div>

              <div class="space-y-3">
                @for (slot of slots(); track slot.id; let idx = $index) {
                  <div class="p-3.5 rounded-md bg-white border border-gray-200 space-y-2.5">
                    <div class="flex flex-wrap items-center justify-between gap-2">
                      <div class="flex items-center gap-2">
                        <span class="font-semibold text-sm text-gray-900">{{ slot.label }}</span>
                        @if (slot.required) {
                          <bb-badge
                            [variant]="isSlotFilled(slot) ? 'success' : 'danger'"
                            [pill]="true"
                          >
                            {{ isSlotFilled(slot) ? 'Ready' : 'Required' }}
                          </bb-badge>
                        } @else {
                          <bb-badge variant="light" [pill]="true">Optional</bb-badge>
                        }
                      </div>

                      <div class="flex items-center gap-2">
                        <div class="inline-flex rounded-md border border-gray-300 overflow-hidden text-xs">
                          <button
                            type="button"
                            class="px-2.5 py-1 font-medium cursor-pointer transition-colors"
                            [class.bg-blue-600]="slot.mode === 'db'"
                            [class.text-white]="slot.mode === 'db'"
                            [class.bg-white]="slot.mode !== 'db'"
                            [class.text-gray-700]="slot.mode !== 'db'"
                            (click)="setSlotMode(slot, 'db')"
                          >
                            From Database
                          </button>
                          <button
                            type="button"
                            class="px-2.5 py-1 font-medium cursor-pointer transition-colors"
                            [class.bg-blue-600]="slot.mode === 'custom'"
                            [class.text-white]="slot.mode === 'custom'"
                            [class.bg-white]="slot.mode !== 'custom'"
                            [class.text-gray-700]="slot.mode !== 'custom'"
                            (click)="setSlotMode(slot, 'custom')"
                          >
                            Custom Part
                          </button>
                        </div>

                        @if (!slot.required && idx >= coreSlotsCount) {
                          <button
                            type="button"
                            class="text-xs text-red-600 hover:underline cursor-pointer"
                            (click)="removeExtraSlot(idx)"
                          >
                            Remove
                          </button>
                        }
                      </div>
                    </div>

                    @if (slot.mode === 'db') {
                      <div class="grid grid-cols-1 sm:grid-cols-12 gap-2">
                        <div class="sm:col-span-8">
                          <select
                            class="bs-form-select"
                            [name]="'slot-part-' + slot.id"
                            [(ngModel)]="slot.partId"
                            (ngModelChange)="onDbPartSelected(slot)"
                          >
                            <option [ngValue]="null">
                              {{ partsForCategory(slot.category).length === 0 ? 'No parts in DB for this category (switch to Custom Part)' : 'Select ' + slot.label + '...' }}
                            </option>
                            @for (part of partsForCategory(slot.category); track part.id) {
                              <option [ngValue]="part.id">
                                {{ part.manufacturer }} {{ part.name }}
                                @if (part.lowest_price_pln) {
                                  — {{ part.lowest_price_pln }} PLN
                                }
                              </option>
                            }
                          </select>
                        </div>
                        <div class="sm:col-span-2">
                          <input
                            type="number"
                            min="1"
                            class="bs-form-control text-center"
                            [name]="'slot-qty-' + slot.id"
                            [(ngModel)]="slot.quantity"
                            placeholder="Qty"
                          />
                        </div>
                        <div class="sm:col-span-2">
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            class="bs-form-control"
                            [name]="'slot-price-' + slot.id"
                            [(ngModel)]="slot.customPrice"
                            placeholder="PLN"
                          />
                        </div>
                      </div>
                    } @else {
                      <div class="grid grid-cols-1 sm:grid-cols-12 gap-2">
                        <div class="sm:col-span-8">
                          <input
                            type="text"
                            class="bs-form-control"
                            [name]="'slot-custom-' + slot.id"
                            [(ngModel)]="slot.customName"
                            (ngModelChange)="slot.reported = false"
                            [placeholder]="'Enter custom ' + slot.label + ' name...'"
                          />
                        </div>
                        <div class="sm:col-span-2">
                          <input
                            type="number"
                            min="1"
                            class="bs-form-control text-center"
                            [name]="'slot-cqty-' + slot.id"
                            [(ngModel)]="slot.quantity"
                            placeholder="Qty"
                          />
                        </div>
                        <div class="sm:col-span-2">
                          <input
                            type="number"
                            min="0"
                            step="0.01"
                            class="bs-form-control"
                            [name]="'slot-cprice-' + slot.id"
                            [(ngModel)]="slot.customPrice"
                            placeholder="PLN"
                          />
                        </div>
                      </div>

                      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900">
                        <span>
                          <strong>Heads up:</strong> You will not receive affiliate commission for custom parts not in our database.
                        </span>
                        <button
                          type="button"
                          class="bs-btn bs-btn-outline-secondary bs-btn-sm shrink-0"
                          [disabled]="slot.reporting || slot.reported || !slot.customName.trim()"
                          (click)="reportMissingPart(slot)"
                        >
                          @if (slot.reported) {
                            ✓ Admins Notified
                          } @else if (slot.reporting) {
                            Notifying...
                          } @else {
                            Notify Admins (Missing Part)
                          }
                        </button>
                      </div>
                    }
                  </div>
                }
              </div>

              <div class="flex flex-wrap items-center gap-2 pt-1">
                <span class="text-xs font-medium text-gray-600">Add extra component:</span>
                <select class="bs-form-select !w-auto text-xs" name="extraCat" [(ngModel)]="extraCategory">
                  <option value="storage">Extra Storage</option>
                  <option value="ram">Extra RAM</option>
                  <option value="gpu">Extra GPU</option>
                  <option value="cooling">Extra Cooling / Fans</option>
                  <option value="other">Other Accessory</option>
                </select>
                <button type="button" class="bs-btn bs-btn-outline-primary bs-btn-sm" (click)="addExtraSlot()">
                  + Add Slot
                </button>
              </div>
            </div>

            <div class="flex items-center justify-between pt-2">
              <label class="inline-flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                <input type="checkbox" name="isPublished" [(ngModel)]="isPublished" class="rounded accent-blue-600" />
                Publish immediately to the community
              </label>

              <button type="submit" class="bs-btn bs-btn-primary" [disabled]="submitting()">
                {{ submitting() ? 'Publishing...' : 'Publish Build' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  `,
})
export class BuildCreateComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly toast = inject(ToastService);

  readonly coreSlotsCount = CORE_SLOTS.length;

  title = '';
  useCase = 'gaming';
  description = '';
  isPublished = true;
  extraCategory: PartCategory = 'storage';

  readonly availableParts = signal<PartListItem[]>([]);
  readonly slots = signal<ComponentSlot[]>(
    CORE_SLOTS.map((item, idx) => ({
      id: `core-${item.category}-${idx}`,
      category: item.category,
      label: item.label,
      required: item.required,
      mode: 'db',
      partId: null,
      customName: '',
      quantity: 1,
      customPrice: '',
      reporting: false,
      reported: false,
    }))
  );
  readonly images = signal<PendingImage[]>([]);
  readonly isDragOver = signal(false);
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);

  private draggedImageIndex: number | null = null;

  ngOnInit(): void {
    this.api.getParts({ page: 1 }).subscribe({
      next: (res) => this.availableParts.set(res.results),
    });
  }

  ngOnDestroy(): void {
    this.images().forEach((img) => URL.revokeObjectURL(img.previewUrl));
  }

  partsForCategory(category: PartCategory): PartListItem[] {
    return this.availableParts().filter((p) => p.category === category);
  }

  isSlotFilled(slot: ComponentSlot): boolean {
    if (slot.mode === 'db') {
      return slot.partId !== null;
    }
    return slot.customName.trim().length > 0;
  }

  missingRequiredLabels(): string[] {
    return this.slots()
      .filter((s) => s.required && !this.isSlotFilled(s))
      .map((s) => s.label);
  }

  setSlotMode(slot: ComponentSlot, mode: 'db' | 'custom'): void {
    slot.mode = mode;
    if (mode === 'db') {
      slot.customName = '';
      slot.reported = false;
    } else {
      slot.partId = null;
    }
  }

  onDbPartSelected(slot: ComponentSlot): void {
    const part = this.availableParts().find((p) => p.id === slot.partId);
    if (part?.lowest_price_pln && !slot.customPrice) {
      slot.customPrice = part.lowest_price_pln;
    }
  }

  addExtraSlot(): void {
    const labels: Record<PartCategory, string> = {
      cpu: 'CPU',
      gpu: 'GPU',
      motherboard: 'Motherboard',
      ram: 'RAM',
      storage: 'Storage',
      psu: 'Power Supply (PSU)',
      case: 'PC Case',
      cooling: 'Cooling / Fans',
      other: 'Other Component',
    };
    this.slots.update((list) => [
      ...list,
      {
        id: `extra-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        category: this.extraCategory,
        label: labels[this.extraCategory],
        required: false,
        mode: 'db',
        partId: null,
        customName: '',
        quantity: 1,
        customPrice: '',
        reporting: false,
        reported: false,
      },
    ]);
  }

  removeExtraSlot(index: number): void {
    this.slots.update((list) => list.filter((_, i) => i !== index));
  }

  reportMissingPart(slot: ComponentSlot): void {
    const partName = slot.customName.trim();
    if (!partName) return;
    slot.reporting = true;
    this.api
      .reportMissingPart({
        part_name: partName,
        category: slot.category,
        notes: `Reported while creating build: ${this.title || 'Untitled build'}`,
      })
      .subscribe({
        next: () => {
          slot.reporting = false;
          slot.reported = true;
          this.toast.success(`Admins notified about missing part "${partName}".`);
        },
        error: () => {
          slot.reporting = false;
          this.toast.error('Could not send missing part report.');
        },
      });
  }

  // --- Drag & Drop Image Handling ---
  onDropzoneDragOver(event: DragEvent): void {
    event.preventDefault();
    this.isDragOver.set(true);
  }

  onDropzoneDrop(event: DragEvent): void {
    event.preventDefault();
    this.isDragOver.set(false);
    const files = event.dataTransfer?.files;
    if (files && files.length > 0) {
      this.addImageFiles(Array.from(files));
    }
  }

  onFileInputChange(event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files && input.files.length > 0) {
      this.addImageFiles(Array.from(input.files));
      input.value = '';
    }
  }

  private addImageFiles(files: File[]): void {
    const valid = files.filter((f) => f.type.startsWith('image/'));
    if (valid.length < files.length) {
      this.toast.error('Some files were skipped because they are not images.');
    }
    const added: PendingImage[] = valid.map((file) => ({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      file,
      previewUrl: URL.createObjectURL(file),
    }));
    this.images.update((list) => [...list, ...added]);
  }

  setAsThumbnail(index: number): void {
    if (index <= 0) return;
    this.images.update((list) => {
      const next = [...list];
      const [chosen] = next.splice(index, 1);
      next.unshift(chosen);
      return next;
    });
  }

  removeImage(index: number): void {
    const current = this.images()[index];
    if (current) {
      URL.revokeObjectURL(current.previewUrl);
    }
    this.images.update((list) => list.filter((_, i) => i !== index));
  }

  onImageDragStart(index: number): void {
    this.draggedImageIndex = index;
  }

  onImageDragOver(event: DragEvent): void {
    event.preventDefault();
  }

  onImageDrop(event: DragEvent, targetIndex: number): void {
    event.preventDefault();
    if (this.draggedImageIndex === null || this.draggedImageIndex === targetIndex) {
      this.draggedImageIndex = null;
      return;
    }
    const fromIndex = this.draggedImageIndex;
    this.draggedImageIndex = null;
    this.images.update((list) => {
      const next = [...list];
      const [moved] = next.splice(fromIndex, 1);
      next.splice(targetIndex, 0, moved);
      return next;
    });
  }

  submit(): void {
    if (!this.title.trim()) return;
    const missing = this.missingRequiredLabels();
    if (missing.length > 0) {
      this.error.set(
        `A complete PC build requires all essential components. Missing: ${missing.join(', ')}.`
      );
      return;
    }

    this.error.set(null);
    this.submitting.set(true);

    const slug =
      this.title
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '-')
        .replace(/(^-|-$)/g, '') +
      '-' +
      Date.now().toString(36).slice(-4);

    const buildParts = this.slots()
      .filter((slot) => this.isSlotFilled(slot))
      .map((slot) => ({
        category: slot.category,
        part: slot.mode === 'db' ? slot.partId : null,
        custom_part_name: slot.mode === 'custom' ? slot.customName.trim() : '',
        quantity: Math.max(1, Number(slot.quantity) || 1),
        custom_price_pln: slot.customPrice ? String(slot.customPrice) : null,
      }));

    this.api
      .createBuild({
        title: this.title.trim(),
        slug,
        description: this.description.trim(),
        use_case: this.useCase,
        is_published: this.isPublished,
        build_parts: buildParts,
      })
      .subscribe({
        next: (created) => {
          const files = this.images().map((i) => i.file);
          if (files.length > 0) {
            this.api.uploadBuildImages(created.slug, files).subscribe({
              next: () => {
                this.submitting.set(false);
                this.toast.success('Build published with photos! (+50 XP)');
                this.router.navigate(['/builds', created.slug]);
              },
              error: (uploadErr) => {
                this.submitting.set(false);
                this.toast.error(
                  uploadErr?.error?.detail || 'Build saved, but some images failed to upload.'
                );
                this.router.navigate(['/builds', created.slug]);
              },
            });
          } else {
            this.submitting.set(false);
            this.toast.success('Build published! (+50 XP)');
            this.router.navigate(['/builds', created.slug]);
          }
        },
        error: (err) => {
          this.submitting.set(false);
          const rawDetail = err?.error?.detail;
          const detail = Array.isArray(rawDetail)
            ? rawDetail[0]
            : rawDetail ||
              (Array.isArray(err?.error?.non_field_errors) ? err.error.non_field_errors[0] : null);
          this.error.set(detail || 'Could not publish build. Check your inputs.');
        },
      });
  }
}
