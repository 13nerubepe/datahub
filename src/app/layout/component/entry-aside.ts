import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';

/** Côté illustré des pages de connexion et d'inscription : les trois lingots s'empilent à l'ouverture. */
@Component({
    selector: 'app-entry-aside',
    imports: [RouterLink],
    template: `
        <a routerLink="/accueil" class="brand">DataHub</a>
        <svg viewBox="0 0 28 20" aria-hidden="true">
            <path d="M3 11h8l2.5 8H.5z" fill="#bd7a49" />
            <path d="M17 11h8l2.5 8h-13z" fill="#b4bfcc" />
            <path d="M10 1h8l2.5 8h-13z" fill="#d9ab4a" />
        </svg>
        <p>Copier, nettoyer, décider.</p>
    `,
    host: { class: 'entry-aside' }
})
export class EntryAside {}
