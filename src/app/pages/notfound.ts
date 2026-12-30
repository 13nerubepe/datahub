import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';

@Component({
    imports: [RouterLink, ButtonModule],
    template: `
        <div class="card mt-6">
            <h1 class="text-2xl font-semibold mb-2">Page introuvable</h1>
            <p class="text-muted-color mb-6">Cette adresse ne correspond à aucune page de DataHub.</p>
            <a pButton routerLink="/">Revenir au tableau de bord</a>
        </div>
    `
})
export class NotFound {}
