import { Component, inject } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { SessionService } from '@/app/core/session.service';
import { AppLogo } from '@/app/layout/component/app.logo';

/** Espace pas encore ouvert, ou suspendu par l'administration de la plateforme. */
@Component({
    imports: [AppLogo, ButtonModule],
    template: `
        <main class="entry">
            <div class="card w-full max-w-md p-8!">
                <div class="flex items-center gap-3 mb-6"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                @if (service.session(); as s) {
                    <h1 class="text-2xl font-semibold mb-2">{{ s.statut === 'suspendue' ? 'Espace suspendu' : 'Espace en cours de validation' }}</h1>
                    <p class="text-muted-color">
                        {{
                            s.statut === 'suspendue'
                                ? "L'espace de " + s.structure?.nom + ' est fermé pour le moment. Vos données sont gardées.'
                                : 'Votre demande pour ' + s.structure?.nom + " a bien été reçue. L'espace s'ouvrira dès qu'elle sera acceptée."
                        }}
                    </p>
                    @if (s.motif) {
                        <p class="mt-4">Motif : {{ s.motif }}</p>
                    }
                    @if (s.contact) {
                        <p class="mt-4">Contact : {{ s.contact }}</p>
                    }
                }
                <div class="flex flex-wrap gap-2 mt-8">
                    <p-button label="Vérifier de nouveau" (onClick)="service.open('/')" />
                    <p-button label="Se déconnecter" severity="secondary" [text]="true" (onClick)="service.logout()" />
                </div>
            </div>
        </main>
    `
})
export class Waiting {
    service = inject(SessionService);

    constructor() {
        if (!this.service.session()) this.service.load().then((s) => s && !s.connecte && this.service.open('/connexion'));
    }
}
