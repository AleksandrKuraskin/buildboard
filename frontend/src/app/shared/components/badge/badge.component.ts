import { Component, Input } from '@angular/core';

export type BadgeVariant =
  | 'primary'
  | 'secondary'
  | 'success'
  | 'danger'
  | 'warning'
  | 'info'
  | 'dark'
  | 'light';

@Component({
  selector: 'bb-badge',
  standalone: true,
  template: `
    <span
      class="bs-badge"
      [class]="'bs-badge bs-badge-' + variant + (pill ? ' bs-badge-pill' : '')"
      [style.backgroundColor]="customColor || null"
    >
      <ng-content />
    </span>
  `,
})
export class BadgeComponent {
  @Input() variant: BadgeVariant = 'primary';
  @Input() pill = false;
  @Input() customColor?: string;
}
