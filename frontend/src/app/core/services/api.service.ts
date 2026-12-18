import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  BuildComment,
  BuildDetail,
  BuildListItem,
  BuildRating,
  CalculatorProposal,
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
