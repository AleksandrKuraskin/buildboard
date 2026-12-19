export interface FormattedEntry {
  key: string;
  label: string;
  kind: 'text' | 'link' | 'list' | 'object';
  text?: string;
  href?: string;
  items?: string[];
  nested?: FormattedEntry[];
}

const IMAGE_KEY_PATTERN =
  /(^|_|-)(image|images|img|imgs|photo|photos|gallery|thumb|thumbnail|thumbnails|pic|pics|picture|pictures|media|cover|banner|zdjec|obraz)/i;

const IMAGE_EXT_PATTERN = /\.(?:jpe?g|png|webp|gif|avif|svg|bmp)(?:[?#].*)?$/i;

const KNOWN_IMAGE_HOST_OR_PATH_PATTERN =
  /(?:cdn\.x-kom\.pl|images\.morele\.net|mediaexpert\.pl\/media|static\.komputronik\.pl|image\.ceneostatic\.pl|m\.media-amazon\.com|i\.imgur\.com|googleusercontent\.com|\/images\/|\/img\/|\/media\/|\/photos\/)/i;

export function normalizeUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (trimmed.startsWith('//')) {
    return `https:${trimmed}`;
  }
  if (/^https?:\/\/\S+$/i.test(trimmed)) {
    return trimmed;
  }
  if (trimmed.startsWith('/media/') || trimmed.startsWith('/static/')) {
    return trimmed;
  }
  return null;
}

export function isLikelyImageUrl(raw: string, keyHint = ''): boolean {
  const normalized = normalizeUrl(raw);
  if (!normalized) return false;
  if (IMAGE_EXT_PATTERN.test(normalized)) return true;
  if (KNOWN_IMAGE_HOST_OR_PATH_PATTERN.test(normalized)) return true;
  if (keyHint && IMAGE_KEY_PATTERN.test(keyHint)) return true;
  return false;
}

export function isHttpUrl(raw: string): boolean {
  const trimmed = raw.trim();
  return /^https?:\/\/\S+$/i.test(trimmed) || trimmed.startsWith('//');
}

function splitPossibleUrlList(raw: string): string[] {
  // Handle comma-, semicolon-, or newline-separated URL strings
  const parts = raw
    .split(/[\n;]+|,(?=\s*(?:https?:)?\/\/)/)
    .map((s) => s.trim())
    .filter(Boolean);
  return parts;
}

/**
 * Extracts image URLs from an arbitrary value (string, list of strings/objects, or nested object).
 * Returns the list of normalized image URLs and whether the entire value consists solely of image URLs.
 */
export function extractImagesFromValue(
  value: unknown,
  keyHint = ''
): { urls: string[]; consumedEntirely: boolean } {
  const urls: string[] = [];

  if (value === null || value === undefined) {
    return { urls, consumedEntirely: false };
  }

  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) return { urls, consumedEntirely: false };

    // Handle JSON-encoded array stored as a string
    if (trimmed.startsWith('[') && trimmed.endsWith(']')) {
      try {
        const parsed = JSON.parse(trimmed);
        if (Array.isArray(parsed)) {
          return extractImagesFromValue(parsed, keyHint);
        }
      } catch {
        // Fall through to normal string parsing
      }
    }

    const candidates = splitPossibleUrlList(trimmed);
    const matched = candidates
      .filter((c) => isLikelyImageUrl(c, keyHint))
      .map((c) => normalizeUrl(c)!)
      .filter(Boolean);

    if (matched.length > 0 && matched.length === candidates.length) {
      return { urls: matched, consumedEntirely: true };
    }
    return { urls: matched, consumedEntirely: false };
  }

  if (Array.isArray(value)) {
    if (value.length === 0) {
      return { urls: [], consumedEntirely: IMAGE_KEY_PATTERN.test(keyHint) };
    }
    let allMatched = true;
    for (const item of value) {
      if (typeof item === 'string') {
        const res = extractImagesFromValue(item, keyHint);
        if (res.urls.length > 0) {
          urls.push(...res.urls);
        } else {
          allMatched = false;
        }
      } else if (item && typeof item === 'object') {
        const record = item as Record<string, unknown>;
        const candidate =
          record['image_url'] ??
          record['url'] ??
          record['src'] ??
          record['original'] ??
          record['large'] ??
          record['href'];
        if (typeof candidate === 'string' && isLikelyImageUrl(candidate, keyHint || 'image_url')) {
          const norm = normalizeUrl(candidate);
          if (norm) urls.push(norm);
        } else {
          allMatched = false;
        }
      } else {
        allMatched = false;
      }
    }
    return {
      urls,
      consumedEntirely: allMatched && (urls.length > 0 || IMAGE_KEY_PATTERN.test(keyHint)),
    };
  }

  if (typeof value === 'object') {
    const record = value as Record<string, unknown>;
    const entries = Object.entries(record);
    if (entries.length === 0) return { urls: [], consumedEntirely: false };

    let allMatched = true;
    for (const [k, v] of entries) {
      const res = extractImagesFromValue(v, k || keyHint);
      if (res.urls.length > 0) {
        urls.push(...res.urls);
        if (!res.consumedEntirely) allMatched = false;
      } else {
        allMatched = false;
      }
    }
    return {
      urls,
      consumedEntirely: allMatched && urls.length > 0,
    };
  }

  return { urls, consumedEntirely: false };
}

export function dedupeUrls(urls: string[]): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const url of urls) {
    const normalized = normalizeUrl(url);
    if (normalized && !seen.has(normalized)) {
      seen.add(normalized);
      result.push(normalized);
    }
  }
  return result;
}

const UPPERCASE_TOKENS = new Set([
  'id',
  'cpu',
  'gpu',
  'ram',
  'psu',
  'ssd',
  'hdd',
  'nvme',
  'pcie',
  'tdp',
  'pln',
  'url',
  'urls',
  'ean',
  'sku',
  'mpn',
  'ai',
  'rgb',
  'vram',
  'mhz',
  'ghz',
  'gb',
  'tb',
  'usb',
  'hdmi',
  'dp',
  'wifi',
  'lan',
  'atx',
  'matx',
  'itx',
  'ddr4',
  'ddr5',
  'rpm',
  'db',
]);

export function formatFieldLabel(key: string): string {
  const spaced = key
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .trim();
  if (!spaced) return key;

  return spaced
    .split(/\s+/)
    .map((word) => {
      const lower = word.toLowerCase();
      if (UPPERCASE_TOKENS.has(lower)) return lower.toUpperCase();
      return word.charAt(0).toUpperCase() + word.slice(1);
    })
    .join(' ');
}

function formatPrimitive(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '—';
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) return '—';
    // Format ISO timestamps nicely
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(trimmed)) {
      const parsed = new Date(trimmed);
      if (!Number.isNaN(parsed.getTime())) {
        return parsed.toLocaleString();
      }
    }
    return trimmed;
  }
  return String(value);
}

export function formatEntry(key: string, value: unknown, depth = 0): FormattedEntry {
  const label = formatFieldLabel(key);

  if (value === null || value === undefined || value === '') {
    return { key, label, kind: 'text', text: '—' };
  }

  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (isHttpUrl(trimmed)) {
      const href = normalizeUrl(trimmed) || trimmed;
      let display = href;
      try {
        const u = new URL(href);
        display = `${u.hostname}${u.pathname.length > 36 ? u.pathname.slice(0, 36) + '…' : u.pathname}`;
      } catch {
        display = href;
      }
      return { key, label, kind: 'link', href, text: display };
    }
    return { key, label, kind: 'text', text: formatPrimitive(trimmed) };
  }

  if (typeof value === 'number' || typeof value === 'boolean') {
    return { key, label, kind: 'text', text: formatPrimitive(value) };
  }

  if (Array.isArray(value)) {
    if (value.length === 0) {
      return { key, label, kind: 'text', text: '—' };
    }
    const allPrimitives = value.every(
      (item) =>
        item === null ||
        item === undefined ||
        typeof item === 'string' ||
        typeof item === 'number' ||
        typeof item === 'boolean'
    );
    if (allPrimitives) {
      return {
        key,
        label,
        kind: 'list',
        items: value.map((item) => formatPrimitive(item)).filter((s) => s !== '—'),
      };
    }
    if (depth < 2) {
      return {
        key,
        label,
        kind: 'object',
        nested: value.map((item, idx) => formatEntry(`Item ${idx + 1}`, item, depth + 1)),
      };
    }
    return { key, label, kind: 'text', text: JSON.stringify(value) };
  }

  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) {
      return { key, label, kind: 'text', text: '—' };
    }
    if (depth < 2) {
      return {
        key,
        label,
        kind: 'object',
        nested: entries.map(([k, v]) => formatEntry(k, v, depth + 1)),
      };
    }
    return { key, label, kind: 'text', text: JSON.stringify(value) };
  }

  return { key, label, kind: 'text', text: String(value) };
}

/**
 * Inspects a record (e.g. part.specs or extra top-level DB fields), extracts all image URLs into `images`,
 * and returns formatted non-image entries so image URLs are never shown as raw links.
 */
export function partitionRecordImagesAndEntries(
  record: Record<string, unknown> | null | undefined,
  excludeKeys: ReadonlySet<string> = new Set()
): { images: string[]; entries: FormattedEntry[] } {
  if (!record || typeof record !== 'object') {
    return { images: [], entries: [] };
  }

  const images: string[] = [];
  const entries: FormattedEntry[] = [];

  for (const [key, value] of Object.entries(record)) {
    if (excludeKeys.has(key)) continue;

    const extracted = extractImagesFromValue(value, key);
    if (extracted.urls.length > 0) {
      images.push(...extracted.urls);
    }
    if (extracted.consumedEntirely) {
      continue;
    }

    entries.push(formatEntry(key, value));
  }

  return {
    images: dedupeUrls(images),
    entries,
  };
}
