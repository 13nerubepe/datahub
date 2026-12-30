import { Component, input } from '@angular/core';

/** Petit lingot à la couleur du niveau de données. Le nom du niveau est toujours écrit à côté. */
@Component({
    selector: 'app-level-mark',
    template: `<svg viewBox="0 0 20 12" width="20" height="12" aria-hidden="true"><path d="M4.500 1h11L19 11H1z" [attr.fill]="'var(--metal-' + level() + ')'" /></svg>`,
    host: { class: 'inline-flex shrink-0 items-center' }
})
export class LevelMark {
    level = input.required<'bronze' | 'silver' | 'gold'>();
}
