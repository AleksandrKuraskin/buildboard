import { Injectable, computed, signal } from '@angular/core';

const STORAGE_KEY = 'buildboard.compare.slugs';
const MAX_COMPARE_ITEMS = 4;

@Injectable({ providedIn: 'root' })
export class CompareService {
  readonly maxItems = MAX_COMPARE_ITEMS;

  private readonly _slugs = signal<string[]>(this.loadFromStorage());
  readonly slugs = this._slugs.asReadonly();
  readonly count = computed(() => this._slugs().length);

  has(slug: string): boolean {
    return this._slugs().includes(slug);
  }

  toggle(slug: string): 'added' | 'removed' | 'limit' {
    if (this.has(slug)) {
      this.remove(slug);
      return 'removed';
    }
    return this.add(slug) ? 'added' : 'limit';
  }

  add(slug: string): boolean {
    const normalized = slug.trim();
    if (!normalized) return false;
    const current = this._slugs();
    if (current.includes(normalized)) return true;
    if (current.length >= MAX_COMPARE_ITEMS) return false;
    this.update([...current, normalized]);
    return true;
  }

  remove(slug: string): void {
    this.update(this._slugs().filter((s) => s !== slug));
  }

  clear(): void {
    this.update([]);
  }

  setSlugs(slugs: string[]): void {
    const unique = Array.from(new Set(slugs.map((s) => s.trim()).filter(Boolean))).slice(
      0,
      MAX_COMPARE_ITEMS
    );
    this.update(unique);
  }

  private update(next: string[]): void {
    this._slugs.set(next);
    this.saveToStorage(next);
  }

  private loadFromStorage(): string[] {
    try {
      if (typeof localStorage === 'undefined') return [];
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed: unknown = JSON.parse(raw);
      if (!Array.isArray(parsed)) return [];
      return Array.from(
        new Set(
          parsed
            .filter((item): item is string => typeof item === 'string')
            .map((s) => s.trim())
            .filter(Boolean)
        )
      ).slice(0, MAX_COMPARE_ITEMS);
    } catch {
      return [];
    }
  }

  private saveToStorage(slugs: string[]): void {
    try {
      if (typeof localStorage === 'undefined') return;
      if (slugs.length === 0) {
        localStorage.removeItem(STORAGE_KEY);
      } else {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(slugs));
      }
    } catch {
      // Ignore storage quota / privacy mode errors
    }
  }
}
