import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-login',
  standalone: true,
  imports: [FormsModule, RouterLink, AlertComponent],
  template: `
    <div class="w-full max-w-md mx-auto py-8">
      <div class="bs-card">
        <div class="bs-card-header text-lg">Sign in to BuildBoard</div>
        <div class="bs-card-body">
          @if (nextUrl() && !error()) {
            <div class="mb-4">
              <bb-alert variant="info">
                Sign in to continue to your requested action.
              </bb-alert>
            </div>
          }

          @if (error()) {
            <div class="mb-4">
              <bb-alert variant="danger" [dismissible]="true" (closed)="error.set(null)">
                {{ error() }}
              </bb-alert>
            </div>
          }

          <form (ngSubmit)="submit()" class="space-y-4">
            <div>
              <label class="bs-form-label" for="login-username">Username</label>
              <input
                id="login-username"
                name="username"
                type="text"
                class="bs-form-control"
                required
                [(ngModel)]="username"
                placeholder="Enter your username"
              />
            </div>

            <div>
              <label class="bs-form-label" for="login-password">Password</label>
              <input
                id="login-password"
                name="password"
                type="password"
                class="bs-form-control"
                required
                [(ngModel)]="password"
                placeholder="Enter your password"
              />
            </div>

            <button
              type="submit"
              class="bs-btn bs-btn-primary w-full"
              [disabled]="submitting()"
            >
              @if (submitting()) {
                Signing in...
              } @else {
                Sign in
              }
            </button>
          </form>
        </div>
        <div class="bs-card-footer text-sm text-center text-gray-600">
          Don't have an account?
          <a
            routerLink="/register"
            [queryParams]="nextUrl() ? { next: nextUrl() } : null"
            class="text-blue-600 font-medium hover:underline"
          >
            Register here
          </a>
        </div>
      </div>
    </div>
  `,
})
export class LoginComponent {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);

  username = '';
  password = '';
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly nextUrl = signal<string | null>(this.route.snapshot.queryParamMap.get('next'));

  submit(): void {
    this.error.set(null);
    this.submitting.set(true);
    this.auth.login(this.username.trim(), this.password).subscribe({
      next: (user) => {
        this.submitting.set(false);
        this.toast.success(`Welcome back, ${user.username}!`);
        const nextUrl = this.nextUrl() || '/';
        this.router.navigateByUrl(nextUrl);
      },
      error: (err) => {
        this.submitting.set(false);
        this.error.set(err?.error?.detail || 'Invalid username or password.');
      },
    });
  }
}
