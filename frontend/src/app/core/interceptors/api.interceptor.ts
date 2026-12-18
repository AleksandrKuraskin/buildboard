import { HttpInterceptorFn } from '@angular/common/http';
import { delay } from 'rxjs';

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') {
    return null;
  }
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

function getDevApiDelayMs(): number {
  if (!import.meta.env.DEV) {
    return 0;
  }
  if (typeof localStorage !== 'undefined') {
    const stored = Number(localStorage.getItem('bb_api_delay_ms'));
    if (Number.isFinite(stored) && stored > 0) {
      return stored;
    }
  }
  const envDelay = Number(import.meta.env['VITE_API_DELAY_MS']);
  return Number.isFinite(envDelay) && envDelay > 0 ? envDelay : 0;
}

const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

export const apiInterceptor: HttpInterceptorFn = (req, next) => {
  const isApiRequest = req.url.startsWith('/api') || req.url.includes('/api/');
  if (!isApiRequest) {
    return next(req);
  }

  let headers = req.headers;
  if (MUTATING_METHODS.has(req.method.toUpperCase())) {
    const csrfToken = getCookie('csrftoken');
    if (csrfToken && !headers.has('X-CSRFToken')) {
      headers = headers.set('X-CSRFToken', csrfToken);
    }
  }

  const response$ = next(
    req.clone({
      withCredentials: true,
      headers,
    })
  );

  const delayMs = getDevApiDelayMs();
  return delayMs > 0 ? response$.pipe(delay(delayMs)) : response$;
};
