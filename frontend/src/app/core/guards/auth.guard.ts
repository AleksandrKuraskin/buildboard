import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from '../services/auth.service';
import { map } from 'rxjs';

export const authGuard: CanActivateFn = (_route, state) => {
  const auth = inject(AuthService);
  const router = inject(Router);

  if (auth.isAuthenticated()) {
    return true;
  }

  if (auth.isLoading()) {
    return auth.init().pipe(
      map((user) =>
        user ? true : router.createUrlTree(['/login'], { queryParams: { next: state.url } })
      )
    );
  }

  return router.createUrlTree(['/login'], { queryParams: { next: state.url } });
};
