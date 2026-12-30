import { Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SessionService } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { EntryAside } from '@/app/layout/component/entry-aside';

@Component({
    imports: [FormsModule, RouterLink, EntryAside, ButtonModule, InputTextModule, MessageModule],
    template: `
        <main class="entry split">
            <app-entry-aside />
            <form class="w-full max-w-sm" (ngSubmit)="login()">
                <h1 class="text-3xl font-semibold mb-8">Connexion</h1>
                <div class="field mb-5">
                    <label for="email">Adresse email</label>
                    <input pInputText id="email" name="email" type="email" autocomplete="username" [(ngModel)]="email" />
                </div>
                <div class="field">
                    <label for="password">Mot de passe</label>
                    <input pInputText id="password" name="password" type="password" autocomplete="current-password" [(ngModel)]="password" />
                </div>
                @if (error()) {
                    <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                }
                <p-button type="submit" label="Se connecter" styleClass="w-full mt-6" [loading]="busy()" [disabled]="!email || !password" />
                <p class="mt-4 text-sm text-muted-color">Mot de passe oublié ? Demandez un lien au responsable de votre structure.</p>
                @if (service.session()?.inscriptions !== false) {
                    <p class="mt-6 pt-6 border-t border-surface text-center">Nouveau ici ? <a routerLink="/inscription" class="text-primary font-medium hover:underline">Créer l'espace de ma structure</a></p>
                }
            </form>
        </main>
    `
})
export class Login {
    service = inject(SessionService);

    /** Page demandée avant la connexion. */
    retour = input<string>();
    email = '';
    password = '';
    busy = signal(false);
    error = signal('');

    async login() {
        this.error.set('');
        this.busy.set(true);
        try {
            await this.service.login(this.email, this.password);
            const target = this.retour();
            // Uniquement une page de DataHub, jamais un autre site.
            this.service.open(target && /^\/(?![/\\])/.test(target) && !target.startsWith('/connexion') ? target : '/');
        } catch (e) {
            this.error.set(apiError(e));
            this.busy.set(false);
        }
    }
}
