import { Component, DestroyRef, inject, input } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { SessionService } from '@/app/core/session.service';
import { AppLogo } from '@/app/layout/component/app.logo';

/** Remplace toute l'application tant que le serveur est arrêté ou n'est pas à la même version qu'elle. */
@Component({
    imports: [ButtonModule, AppLogo],
    template: `
        <main class="entry">
            <div class="card w-full max-w-xl p-8!" role="alert">
                <div class="flex items-center gap-3 mb-8"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                @if (!local) {
                    <h1 class="text-2xl font-semibold mb-3">DataHub est indisponible pour le moment</h1>
                    <p>Vos données ne sont pas touchées. La page s'ouvrira toute seule dès que le service répondra.</p>
                } @else {
                    @if (service.problem() === 'ancien') {
                        <h1 class="text-2xl font-semibold mb-3">Redémarrez DataHub pour finir la mise à jour</h1>
                        <p>Cette page est à jour, mais l'ancien serveur tourne encore dans une autre fenêtre.</p>
                    } @else {
                        <h1 class="text-2xl font-semibold mb-3">Le serveur de DataHub est arrêté</h1>
                        <p>L'interface est ouverte, mais la partie qui lit vos données ne répond pas.</p>
                    }
                    <ol class="list-decimal pl-5 my-5 flex flex-col gap-2">
                        <li>Fermez les fenêtres «&nbsp;DataHub - serveur&nbsp;» et «&nbsp;DataHub - interface&nbsp;».</li>
                        <li>Dans le dossier du projet, lancez <strong class="font-semibold">demarrer.cmd</strong>.</li>
                    </ol>
                    <p class="text-muted-color">Vos données ne sont pas touchées. Cette page s'ouvrira toute seule dès que le serveur sera prêt.</p>
                }
                <p-button label="Réessayer" icon="pi pi-refresh" styleClass="mt-6" (onClick)="retry()" />
            </div>
        </main>
    `
})
export class ServerProblem {
    service = inject(SessionService);
    retour = input('/');
    local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);

    constructor() {
        const timer = setInterval(() => this.retry(), 4000);
        inject(DestroyRef).onDestroy(() => clearInterval(timer));
    }

    async retry() {
        // Une adresse interne seulement : « //autre-site » mènerait ailleurs.
        if (await this.service.load()) this.service.open(/^\/(?!\/)/.test(this.retour()) ? this.retour() : '/');
    }
}
