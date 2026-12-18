import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'bb-not-found',
  standalone: true,
  imports: [RouterLink],
  template: `
    <div class="max-w-lg mx-auto py-16 text-center">
      <div class="text-6xl font-extrabold text-blue-600 mb-2">404</div>
      <h1 class="text-2xl font-bold text-gray-900 mb-2">Page not found</h1>
      <p class="text-gray-600 mb-6">
        The page you requested does not exist or may have been moved.
      </p>
      <a routerLink="/" class="bs-btn bs-btn-primary">Back to Home</a>
    </div>
  `,
})
export class NotFoundComponent {}
