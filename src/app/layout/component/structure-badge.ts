import { Component, computed, inject, input } from '@angular/core';
import { SessionService } from '@/app/core/session.service';

/** Logo de la structure, ou ses initiales. */
@Component({
    selector: 'app-structure-badge',
    template: `
        @if (service.structure()?.logo; as logo) {
            <img [src]="logo" alt="" class="object-contain bg-white" [style.width.px]="size()" [style.height.px]="size()" />
        } @else {
            <span class="flex items-center justify-center font-semibold" style="background: var(--p-primary-500); color: #fff" [style.width.px]="size()" [style.height.px]="size()" [style.font-size.px]="size() * 0.4">{{ initials() }}</span>
        }
    `,
    host: { class: 'inline-flex shrink-0 overflow-hidden rounded-border', 'aria-hidden': 'true' }
})
export class StructureBadge {
    service = inject(SessionService);
    size = input(40);
    initials = computed(() =>
        (this.service.structure()?.nom ?? '')
            .split(/\s+/)
            .slice(0, 2)
            .map((w) => w[0]?.toUpperCase() ?? '')
            .join('')
    );
}
