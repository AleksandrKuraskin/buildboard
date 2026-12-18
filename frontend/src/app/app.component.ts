import { Component, ElementRef, OnInit, inject, viewChild } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AuthService } from './core/services/auth.service';
import { NavbarComponent } from './shared/components/navbar/navbar.component';
import { FooterComponent } from './shared/components/footer/footer.component';
import { ToastContainerComponent } from './shared/components/toast-container/toast-container.component';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, NavbarComponent, FooterComponent, ToastContainerComponent],
  template: `
    <div class="min-h-screen flex flex-col">
      <bb-navbar />
      <main
        #mainContent
        class="min-h-[calc(100dvh-4rem)] flex flex-col max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8"
      >
        <router-outlet (activate)="onRouteActivate()" />
      </main>
      <bb-footer />
      <bb-toast-container />
    </div>
  `,
})
export class AppComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly mainContent = viewChild<ElementRef<HTMLElement>>('mainContent');
  private hasActivatedOnce = false;

  ngOnInit(): void {
    this.auth.init().subscribe();
  }

  onRouteActivate(): void {
    if (!this.hasActivatedOnce) {
      this.hasActivatedOnce = true;
      return;
    }
    const el = this.mainContent()?.nativeElement;
    if (!el) return;
    el.classList.remove('bb-route-enter');
    void el.offsetWidth;
    el.classList.add('bb-route-enter');
  }
}
