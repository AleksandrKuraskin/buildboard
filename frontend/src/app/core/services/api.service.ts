import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  BuildComment,
  BuildDetail,
  BuildListItem,
  BuildRating,
  CalculatorProposal,
  CalculatorStreamEvent,
  CommissionRecord,
  Flair,
  ForumCategory,
  ForumPost,
  NotificationItem,
  NotificationPreference,
  PaginatedResponse,
  PartDetail,
  PartListItem,
  PartReview,
  Retailer,
  ThreadDetail,
  ThreadListItem,
  UserPublic,
  XPTransaction,
} from '../models/api.models';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  health(): Observable<{ status: string; service: string }> {
    return this.http.get<{ status: string; service: string }>('/api/health/');
  }

  // --- Builds ---
  getBuilds(filters?: {
    use_case?: string;
    author?: string;
    search?: string;
    page?: number;
  }): Observable<PaginatedResponse<BuildListItem>> {
    let params = new HttpParams();
    if (filters?.use_case) params = params.set('use_case', filters.use_case);
    if (filters?.author) params = params.set('author', filters.author);
    if (filters?.search) params = params.set('search', filters.search);
    if (filters?.page) params = params.set('page', String(filters.page));
    return this.http.get<PaginatedResponse<BuildListItem>>('/api/builds/', { params });
  }

  getBuild(slug: string): Observable<BuildDetail> {
    return this.http.get<BuildDetail>(`/api/builds/${slug}/`);
  }

  createBuild(payload: {
    title: string;
    slug?: string;
    description: string;
    use_case: string;
    is_published: boolean;
    build_parts?: Array<{
      category: string;
      part?: number | null;
      custom_part_name?: string;
      quantity: number;
      custom_price_pln?: string | null;
    }>;
    images?: Array<{ image_url: string; caption: string; order: number }>;
  }): Observable<BuildDetail> {
    return this.http.post<BuildDetail>('/api/builds/', payload);
  }

  uploadBuildImages(slug: string, files: File[]): Observable<Array<{ id: number; image_url: string; order: number }>> {
    const formData = new FormData();
    files.forEach((file) => formData.append('images', file, file.name));
    formData.append('replace', 'true');
    return this.http.post<Array<{ id: number; image_url: string; order: number }>>(
      `/api/builds/${slug}/upload_images/`,
      formData
    );
  }

  rateBuild(slug: string, score: number): Observable<BuildRating> {
    return this.http.post<BuildRating>(`/api/builds/${slug}/rate/`, { score });
  }

  getBuildComments(slug: string): Observable<BuildComment[]> {
    return this.http.get<BuildComment[]>(`/api/builds/${slug}/comments/`);
  }

  addBuildComment(slug: string, content: string): Observable<BuildComment> {
    return this.http.post<BuildComment>(`/api/builds/${slug}/comments/`, { content });
  }

  // --- Parts ---
  getParts(filters?: {
    category?: string;
    manufacturer?: string;
    search?: string;
    page?: number;
  }): Observable<PaginatedResponse<PartListItem>> {
    let params = new HttpParams();
    if (filters?.category) params = params.set('category', filters.category);
    if (filters?.manufacturer) params = params.set('manufacturer', filters.manufacturer);
    if (filters?.search) params = params.set('search', filters.search);
    if (filters?.page) params = params.set('page', String(filters.page));
    return this.http.get<PaginatedResponse<PartListItem>>('/api/parts/', { params });
  }

  getPart(slug: string): Observable<PartDetail> {
    return this.http.get<PartDetail>(`/api/parts/${slug}/`);
  }

  compareParts(slugs: string[]): Observable<{ count: number; parts: PartDetail[] }> {
    const params = new HttpParams().set('slugs', slugs.join(','));
    return this.http.get<{ count: number; parts: PartDetail[] }>('/api/parts/compare/', { params });
  }

  addPartReview(
    slug: string,
    payload: { rating: number; pros: string; cons: string; comment: string }
  ): Observable<PartReview> {
    return this.http.post<PartReview>(`/api/parts/${slug}/reviews/`, payload);
  }

  reportMissingPart(payload: {
    part_name: string;
    category: string;
    notes?: string;
  }): Observable<{ id: number; part_name: string; category: string; status: string }> {
    return this.http.post<{ id: number; part_name: string; category: string; status: string }>(
      '/api/parts/missing-requests/',
      payload
    );
  }

  getRetailers(): Observable<PaginatedResponse<Retailer>> {
    return this.http.get<PaginatedResponse<Retailer>>('/api/parts/retailers/');
  }

  trackReflinkClick(
    reflinkId: number,
    buildSlug?: string
  ): Observable<{ referral_url: string; tracking_token: string; click_count: number }> {
    return this.http.post<{ referral_url: string; tracking_token: string; click_count: number }>(
      `/api/parts/reflinks/${reflinkId}/click/`,
      buildSlug ? { build_slug: buildSlug } : {}
    );
  }

  // --- Forum ---
  getForumCategories(): Observable<PaginatedResponse<ForumCategory>> {
    return this.http.get<PaginatedResponse<ForumCategory>>('/api/forum/categories/');
  }

  createForumCategory(payload: {
    name: string;
    description?: string;
  }): Observable<ForumCategory> {
    return this.http.post<ForumCategory>('/api/forum/categories/', payload);
  }

  getThreads(filters?: {
    category?: string;
    author?: string;
    search?: string;
    page?: number;
  }): Observable<PaginatedResponse<ThreadListItem>> {
    let params = new HttpParams();
    if (filters?.category) params = params.set('category', filters.category);
    if (filters?.author) params = params.set('author', filters.author);
    if (filters?.search) params = params.set('search', filters.search);
    if (filters?.page) params = params.set('page', String(filters.page));
    return this.http.get<PaginatedResponse<ThreadListItem>>('/api/forum/threads/', { params });
  }

  getThread(slug: string): Observable<ThreadDetail> {
    return this.http.get<ThreadDetail>(`/api/forum/threads/${slug}/`);
  }

  createThread(payload: {
    category: number;
    title: string;
    slug?: string;
    content: string;
  }): Observable<ThreadDetail> {
    return this.http.post<ThreadDetail>('/api/forum/threads/', payload);
  }

  replyToThread(slug: string, content: string, parent?: number | null): Observable<ForumPost> {
    return this.http.post<ForumPost>(`/api/forum/threads/${slug}/posts/`, {
      content,
      ...(parent ? { parent } : {}),
    });
  }

  // --- Calculator ---
  proposeBuild(payload: {
    budget_pln: number;
    use_case: string;
    priority_preferences?: Record<string, unknown>;
  }): Observable<CalculatorProposal> {
    return this.http.post<CalculatorProposal>('/api/calculator/propose/', payload);
  }

  proposeBuildStream(payload: {
    budget_pln: number;
    use_case: string;
    priority_preferences?: Record<string, unknown>;
  }): Observable<CalculatorStreamEvent> {
    return new Observable<CalculatorStreamEvent>((subscriber) => {
      const controller = new AbortController();

      const getCookie = (name: string): string | null => {
        if (typeof document === 'undefined') return null;
        const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
        return match ? decodeURIComponent(match[1]) : null;
      };

      const isProposalLike = (obj: unknown): obj is CalculatorProposal => {
        if (!obj || typeof obj !== 'object') return false;
        const rec = obj as Record<string, unknown>;
        return (
          Array.isArray(rec['proposed_parts']) ||
          (typeof rec['total_price_pln'] !== 'undefined' && typeof rec['rationale'] === 'string')
        );
      };

      const handleEventData = (rawData: string, eventName = ''): void => {
        const trimmed = rawData.trim();
        if (!trimmed) return;
        if (trimmed === '[DONE]') {
          subscriber.next({ kind: 'done' });
          return;
        }

        const evt = eventName.toLowerCase().trim();
        let parsed: Record<string, unknown> | null = null;
        try {
          const json = JSON.parse(trimmed);
          if (json && typeof json === 'object' && !Array.isArray(json)) {
            parsed = json as Record<string, unknown>;
          }
        } catch {
          parsed = null;
        }

        if (!parsed) {
          if (evt === 'error') {
            subscriber.error({ error: { detail: trimmed } });
          } else if (evt === 'thought_delta') {
            subscriber.next({ kind: 'thought_delta', step: 1, delta: rawData });
          } else if (evt === 'thought') {
            subscriber.next({ kind: 'thought', step: 1, content: trimmed });
          }
          return;
        }

        const effectiveEvent =
          evt ||
          (typeof parsed['type'] === 'string' ? parsed['type'].toLowerCase().trim() : '') ||
          (typeof parsed['event'] === 'string' ? parsed['event'].toLowerCase().trim() : '');

        const stepNum = typeof parsed['step'] === 'number' ? parsed['step'] : 1;

        if (effectiveEvent === 'error') {
          const detail =
            (typeof parsed['detail'] === 'string' && parsed['detail']) ||
            (typeof parsed['error'] === 'string' && parsed['error']) ||
            (typeof parsed['message'] === 'string' && parsed['message']) ||
            'Build calculation failed.';
          subscriber.error({ error: { detail } });
          return;
        }

        if (effectiveEvent === 'thought_delta') {
          const delta =
            (typeof parsed['delta'] === 'string' && parsed['delta']) ||
            (typeof parsed['text'] === 'string' && parsed['text']) ||
            '';
          if (delta) {
            subscriber.next({ kind: 'thought_delta', step: stepNum, delta });
          }
          return;
        }

        if (effectiveEvent === 'thought') {
          const content =
            (typeof parsed['content'] === 'string' && parsed['content']) ||
            (typeof parsed['text'] === 'string' && parsed['text']) ||
            '';
          if (content) {
            subscriber.next({ kind: 'thought', step: stepNum, content });
          }
          return;
        }

        if (effectiveEvent === 'tool_call') {
          const tool = typeof parsed['tool'] === 'string' ? parsed['tool'] : 'catalog';
          const args =
            parsed['args'] && typeof parsed['args'] === 'object'
              ? (parsed['args'] as Record<string, unknown>)
              : undefined;
          subscriber.next({ kind: 'tool_call', step: stepNum, tool, args });
          return;
        }

        if (effectiveEvent === 'tool_result') {
          const tool = typeof parsed['tool'] === 'string' ? parsed['tool'] : 'catalog';
          const resultCount =
            typeof parsed['result_count'] === 'number' ? parsed['result_count'] : undefined;
          subscriber.next({ kind: 'tool_result', step: stepNum, tool, resultCount });
          return;
        }

        if (effectiveEvent === 'proposal' || isProposalLike(parsed)) {
          const candidate = isProposalLike(parsed) ? parsed : parsed['proposal'];
          if (isProposalLike(candidate)) {
            subscriber.next({ kind: 'proposal', proposal: candidate });
          }
          return;
        }
      };

      const run = async (): Promise<void> => {
        try {
          let csrfToken = getCookie('csrftoken');
          if (!csrfToken) {
            await fetch('/api/accounts/csrf/', {
              credentials: 'include',
              signal: controller.signal,
            }).catch(() => undefined);
            csrfToken = getCookie('csrftoken');
          }

          const headers: Record<string, string> = {
            'Content-Type': 'application/json',
            Accept: 'text/event-stream, application/json',
            'Cache-Control': 'no-cache',
          };
          if (csrfToken) {
            headers['X-CSRFToken'] = csrfToken;
          }

          const response = await fetch('/api/calculator/propose/stream/', {
            method: 'POST',
            credentials: 'include',
            headers,
            body: JSON.stringify(payload),
            signal: controller.signal,
          });

          if (!response.ok) {
            let detail = `Calculator request failed (${response.status}).`;
            try {
              const errBody = await response.json();
              detail = errBody?.detail || errBody?.error || detail;
            } catch {
              const errText = await response.text().catch(() => '');
              if (errText) detail = errText;
            }
            subscriber.error({ error: { detail } });
            return;
          }

          const contentType = (response.headers.get('content-type') || '').toLowerCase();

          // Standard JSON fallback
          if (contentType.includes('application/json')) {
            const data = await response.json();
            if (isProposalLike(data)) {
              if (typeof data.thinking_process === 'string' && data.thinking_process) {
                subscriber.next({ kind: 'thought', step: 1, content: data.thinking_process });
              }
              subscriber.next({ kind: 'proposal', proposal: data });
            }
            subscriber.next({ kind: 'done' });
            subscriber.complete();
            return;
          }

          if (!response.body) {
            const text = await response.text();
            handleEventData(text, 'proposal');
            subscriber.next({ kind: 'done' });
            subscriber.complete();
            return;
          }

          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = '';
          let currentEvent = '';
          let currentDataLines: string[] = [];

          const flushSseFrame = (): void => {
            if (currentDataLines.length === 0) {
              currentEvent = '';
              return;
            }
            const joined = currentDataLines.join('\n');
            const evt = currentEvent;
            currentEvent = '';
            currentDataLines = [];
            handleEventData(joined, evt);
          };

          const processLine = (rawLine: string): void => {
            const line = rawLine.replace(/\r$/, '');

            if (line === '') {
              flushSseFrame();
              return;
            }
            if (line.startsWith(':')) {
              return;
            }
            if (line.startsWith('event:')) {
              currentEvent = line.slice(6).trim();
              return;
            }
            if (line.startsWith('data:')) {
              const payloadPart = line.slice(5);
              currentDataLines.push(payloadPart.startsWith(' ') ? payloadPart.slice(1) : payloadPart);
              return;
            }
            // Fallback for non-SSE JSON line
            handleEventData(line, currentEvent);
          };

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });

            let newlineIdx = buffer.indexOf('\n');
            while (newlineIdx !== -1) {
              const line = buffer.slice(0, newlineIdx);
              buffer = buffer.slice(newlineIdx + 1);
              processLine(line);
              newlineIdx = buffer.indexOf('\n');
            }
          }

          buffer += decoder.decode();
          if (buffer.trim()) {
            processLine(buffer);
          }
          flushSseFrame();

          subscriber.next({ kind: 'done' });
          subscriber.complete();
        } catch (err) {
          if (controller.signal.aborted) {
            subscriber.complete();
            return;
          }
          subscriber.error(err);
        }
      };

      void run();

      return () => {
        controller.abort();
      };
    });
  }

  getCalculatorHistory(): Observable<PaginatedResponse<CalculatorProposal>> {
    return this.http.get<PaginatedResponse<CalculatorProposal>>('/api/calculator/history/');
  }

  // --- Accounts & Leaderboard ---
  getLeaderboard(by: 'xp' | 'builds' = 'xp', page = 1): Observable<PaginatedResponse<UserPublic>> {
    const params = new HttpParams().set('by', by).set('page', String(page));
    return this.http.get<PaginatedResponse<UserPublic>>('/api/accounts/leaderboard/', { params });
  }

  getPublicUser(username: string): Observable<UserPublic> {
    return this.http.get<UserPublic>(`/api/accounts/users/${username}/`);
  }

  getUserXpHistory(username: string): Observable<XPTransaction[]> {
    return this.http.get<XPTransaction[]>(`/api/accounts/users/${username}/xp_history/`);
  }

  getMyCommissions(): Observable<CommissionRecord[]> {
    return this.http.get<CommissionRecord[]>('/api/accounts/users/my_commissions/');
  }

  getFlairs(): Observable<PaginatedResponse<Flair>> {
    return this.http.get<PaginatedResponse<Flair>>('/api/accounts/flairs/');
  }

  // --- Notifications ---
  getNotifications(unreadOnly = false): Observable<PaginatedResponse<NotificationItem>> {
    let params = new HttpParams();
    if (unreadOnly) params = params.set('unread', 'true');
    return this.http.get<PaginatedResponse<NotificationItem>>('/api/notifications/', { params });
  }

  markNotificationRead(id: number): Observable<NotificationItem> {
    return this.http.post<NotificationItem>(`/api/notifications/${id}/mark_read/`, {});
  }

  markAllNotificationsRead(): Observable<{ marked_read: number }> {
    return this.http.post<{ marked_read: number }>('/api/notifications/mark_all_read/', {});
  }

  getNotificationPreferences(): Observable<NotificationPreference> {
    return this.http.get<NotificationPreference>('/api/notifications/preferences/');
  }

  updateNotificationPreferences(
    payload: Partial<NotificationPreference>
  ): Observable<NotificationPreference> {
    return this.http.patch<NotificationPreference>('/api/notifications/preferences/', payload);
  }
}
