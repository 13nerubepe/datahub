import { Component } from '@angular/core';

/** Trois lingots empilés, bronze, argent et or : les niveaux par lesquels passent les données. */
@Component({
    selector: 'app-logo',
    template: `
        <svg viewBox="0 0 28 20" width="31" height="22" aria-hidden="true">
            <path d="M10 1h8l2.5 8h-13z" fill="var(--metal-gold)" />
            <path d="M3 11h8l2.5 8H.5z" fill="var(--metal-bronze)" />
            <path d="M17 11h8l2.5 8h-13z" fill="var(--metal-silver)" />
        </svg>
    `,
    host: { class: 'inline-flex shrink-0' }
})
export class AppLogo {}
