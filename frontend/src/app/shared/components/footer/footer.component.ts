import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

@Component({
  selector: 'bb-footer',
  standalone: true,
  imports: [RouterLink],
  template: `
    <footer class="bg-white border-t border-gray-200 text-sm text-gray-600">
      <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
        <div class="grid grid-cols-1 md:grid-cols-4 gap-8">
          <div class="md:col-span-2">
            <a
              routerLink="/"
              class="inline-flex items-center gap-2 font-bold text-gray-900 hover:text-blue-600 text-base mb-2 transition-colors"
            >
              <span class="inline-flex h-6 w-6 items-center justify-center rounded bg-blue-600 text-white text-xs">
                BB
              </span>
              BuildBoard
            </a>
            <p class="text-gray-600 max-w-md">
              Community platform for sharing custom PC builds, comparing hardware prices across Polish
              retailers, optimizing budgets with the AI Calculator, and discussing hardware.
            </p>
          </div>
          <div>
            <h4 class="font-semibold text-gray-900 mb-2">Explore</h4>
            <ul class="space-y-1.5">
              <li><a routerLink="/builds" class="hover:text-blue-600">PC Builds</a></li>
              <li><a routerLink="/parts" class="hover:text-blue-600">Parts Database</a></li>
              <li><a routerLink="/calculator" class="hover:text-blue-600">Build Calculator</a></li>
              <li><a routerLink="/forum" class="hover:text-blue-600">Community Forum</a></li>
            </ul>
          </div>
          <div>
            <h4 class="font-semibold text-gray-900 mb-2">Community</h4>
            <ul class="space-y-1.5">
              <li><a routerLink="/leaderboard" class="hover:text-blue-600">Leaderboards</a></li>
              <li><a routerLink="/profile" class="hover:text-blue-600">My Profile</a></li>
              <li><a routerLink="/notifications" class="hover:text-blue-600">Notifications</a></li>
            </ul>
          </div>
        </div>
        <div class="mt-8 pt-6 border-t border-gray-200 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-gray-500">
          <span>&copy; 2026 BuildBoard. Powered by Django REST Framework &amp; Angular + Vite.</span>
          <span>Built with Tailwind CSS &amp; Sass</span>
        </div>
      </div>
    </footer>
  `,
})
export class FooterComponent {}
