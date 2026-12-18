import { HttpClient } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, catchError, of, switchMap, tap } from 'rxjs';
import { UserProfile } from '../models/api.models';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly http = inject(HttpClient);

  readonly user = signal<UserProfile | null>(null);
  readonly isLoading = signal<boolean>(true);
  readonly isAuthenticated = computed(() => this.user() !== null);

  init(): Observable<UserProfile | null> {
    this.isLoading.set(true);
    return this.http.get<{ csrfToken: string }>('/api/accounts/csrf/').pipe(
      catchError(() => of({ csrfToken: '' })),
      switchMap(() =>
        this.http.get<UserProfile>('/api/accounts/me/').pipe(
          tap((profile) => this.user.set(profile)),
          catchError(() => {
            this.user.set(null);
            return of(null);
          })
        )
      ),
      tap(() => this.isLoading.set(false))
    );
  }

  ensureCsrf(): Observable<{ csrfToken: string }> {
    return this.http.get<{ csrfToken: string }>('/api/accounts/csrf/');
  }

  login(username: string, password: string): Observable<UserProfile> {
    return this.ensureCsrf().pipe(
      switchMap(() =>
        this.http.post<UserProfile>('/api/accounts/login/', { username, password })
      ),
      tap((profile) => this.user.set(profile))
    );
  }

  register(payload: { username: string; email: string; password: string }): Observable<UserProfile> {
    return this.ensureCsrf().pipe(
      switchMap(() => this.http.post('/api/accounts/register/', payload)),
      switchMap(() => this.login(payload.username, payload.password))
    );
  }

  logout(): Observable<{ detail: string }> {
    return this.http.post<{ detail: string }>('/api/accounts/logout/', {}).pipe(
      tap(() => this.user.set(null))
    );
  }

  refreshMe(): Observable<UserProfile | null> {
    return this.http.get<UserProfile>('/api/accounts/me/').pipe(
      tap((profile) => this.user.set(profile)),
      catchError(() => {
        this.user.set(null);
        return of(null);
      })
    );
  }

  updateProfile(payload: Partial<UserProfile>): Observable<UserProfile> {
    return this.http.patch<UserProfile>('/api/accounts/me/', payload).pipe(
      tap((profile) => this.user.set(profile))
    );
  }
}
