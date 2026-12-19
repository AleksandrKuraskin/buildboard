import { Routes } from '@angular/router';
import { authGuard } from './core/guards/auth.guard';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./features/home/home.component').then((m) => m.HomeComponent),
    title: 'BuildBoard — PC Building Community & Forum',
  },
  {
    path: 'builds',
    loadComponent: () =>
      import('./features/builds/builds-list.component').then((m) => m.BuildsListComponent),
    title: 'PC Builds — BuildBoard',
  },
  {
    path: 'builds/new',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/builds/build-create.component').then((m) => m.BuildCreateComponent),
    title: 'Publish Build — BuildBoard',
  },
  {
    path: 'builds/:slug',
    loadComponent: () =>
      import('./features/builds/build-detail.component').then((m) => m.BuildDetailComponent),
    title: 'Build Details — BuildBoard',
  },
  {
    path: 'parts',
    loadComponent: () =>
      import('./features/parts/parts-list.component').then((m) => m.PartsListComponent),
    title: 'Parts Database — BuildBoard',
  },
  {
    path: 'parts/compare',
    loadComponent: () =>
      import('./features/parts/parts-compare.component').then((m) => m.PartsCompareComponent),
    title: 'Compare Parts — BuildBoard',
  },
  {
    path: 'parts/:slug',
    loadComponent: () =>
      import('./features/parts/part-detail.component').then((m) => m.PartDetailComponent),
    title: 'Part Details — BuildBoard',
  },
  {
    path: 'forum',
    loadComponent: () =>
      import('./features/forum/forum-list.component').then((m) => m.ForumListComponent),
    title: 'Forum — BuildBoard',
  },
  {
    path: 'forum/:slug',
    loadComponent: () =>
      import('./features/forum/thread-detail.component').then((m) => m.ThreadDetailComponent),
    title: 'Discussion — BuildBoard',
  },
  {
    path: 'calculator',
    loadComponent: () =>
      import('./features/calculator/calculator.component').then((m) => m.CalculatorComponent),
    title: 'AI Build Calculator — BuildBoard',
  },
  {
    path: 'leaderboard',
    loadComponent: () =>
      import('./features/leaderboard/leaderboard.component').then((m) => m.LeaderboardComponent),
    title: 'Leaderboard — BuildBoard',
  },
  {
    path: 'profile',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/profile/profile.component').then((m) => m.ProfileComponent),
    title: 'My Profile — BuildBoard',
  },
  {
    path: 'users/:username',
    loadComponent: () =>
      import('./features/profile/profile.component').then((m) => m.ProfileComponent),
    title: 'User Profile — BuildBoard',
  },
  {
    path: 'notifications',
    canActivate: [authGuard],
    loadComponent: () =>
      import('./features/notifications/notifications.component').then(
        (m) => m.NotificationsComponent
      ),
    title: 'Notifications — BuildBoard',
  },
  {
    path: 'login',
    loadComponent: () =>
      import('./features/auth/login.component').then((m) => m.LoginComponent),
    title: 'Sign in — BuildBoard',
  },
  {
    path: 'register',
    loadComponent: () =>
      import('./features/auth/register.component').then((m) => m.RegisterComponent),
    title: 'Register — BuildBoard',
  },
  {
    path: '**',
    loadComponent: () =>
      import('./features/not-found/not-found.component').then((m) => m.NotFoundComponent),
    title: 'Page Not Found — BuildBoard',
  },
];
