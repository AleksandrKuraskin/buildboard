import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { AuthService } from '../../core/services/auth.service';
import { ToastService } from '../../core/services/toast.service';
import { AlertComponent } from '../../shared/components/alert/alert.component';

@Component({
  selector: 'bb-register',
  standalone: true,
  imports: [FormsModule, RouterLink, AlertComponent],
  template: `
    <div class="w-full max-w-md mx-auto py-8">
      <div class="bs-card">
        <div class="bs-card-header text-lg">Create a BuildBoard Account</div>
        <div class="bs-card-body">
          @if (error()) {
            <div class="mb-4">
              <bb-alert variant="danger" [dismissible]="true" (closed)="error.set(null)">
                {{ error() }}
              </bb-alert>
            </div>
          }

          <form (ngSubmit)="submit()" class="space-y-4">
            <div>
              <label class="bs-form-label" for="reg-username">Username</label>
              <input
                id="reg-username"
                name="username"
                type="text"
                class="bs-form-control"
                required
                [(ngModel)]="username"
                placeholder="Choose a username"
              />
            </div>

            <div>
              <label class="bs-form-label" for="reg-email">Email</label>
              <input
                id="reg-email"
                name="email"
                type="email"
                class="bs-form-control"
                required
                [(ngModel)]="email"
                placeholder="you@example.com"
              />
            </div>

            <div>
              <label class="bs-form-label" for="reg-password">Password (min 8 chars)</label>
              <input
                id="reg-password"
                name="password"
                type="password"
                class="bs-form-control"
                required
                minlength="8"
                [(ngModel)]="password"
                placeholder="Create a strong password"
              />
            </div>

            <button
              type="submit"
              class="bs-btn bs-btn-primary w-full"
              [disabled]="submitting()"
            >
              @if (submitting()) {
                Creating account...
              } @else {
                Register
              }
            </button>
          </form>
        </div>
        <div class="bs-card-footer text-sm text-center text-gray-600">
          Already have an account?
          <a
            routerLink="/login"
            [queryParams]="nextUrl() ? { next: nextUrl() } : null"
            class="text-blue-600 font-medium hover:underline"
          >
            Sign in
          </a>
        </div>
      </div>
    </div>
  `,
})
export class RegisterComponent {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastService);

  username = '';
  email = '';
  password = '';
  readonly submitting = signal(false);
  readonly error = signal<string | null>(null);
  readonly nextUrl = signal<string | null>(this.route.snapshot.queryParamMap.get('next'));

  submit(): void {
    this.error.set(null);
    this.submitting.set(true);
    this.auth
      .register({
        username: this.username.trim(),
        email: this.email.trim(),
        password: this.password,
      })
      .subscribe({
        next: (user) => {
          this.submitting.set(false);
          this.toast.success(`Account created! Welcome, ${user.username}.`);
          this.router.navigateByUrl(this.nextUrl() || '/profile');
        },
        error: (err) => {
          this.submitting.set(false);
          const payload = err?.error;
          if (payload && typeof payload === 'object') {
            const firstKey = Object.keys(payload)[0];
            const firstVal = payload[firstKey];
            this.error.set(Array.isArray(firstVal) ? `${firstKey}: ${firstVal[0]}` : String(firstVal));
          } else {
            this.error.set('Could not register account. Please check your details.');
          }
        },
      });
  }
}
