import { Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SessionService } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { AppLogo } from '@/app/layout/component/app.logo';

@Component({
    imports: [FormsModule, AppLogo, ButtonModule, InputTextModule, MessageModule],
    template: `
        <main class="min-h-screen flex flex-col items-center justify-center p-4" style="background: var(--nav-background)">
            <form class="card w-full max-w-sm p-8!" (ngSubmit)="login()">
                <div class="flex items-center gap-3 mb-8">
                    <app-logo />
                    <h1 class="text-2xl font-semibold">DataHub</h1>
                </div>
                <input type="text" name="username" value="admin" autocomplete="username" class="hidden" />
                <label for="password" class="block mb-2">Mot de passe</label>
                <input pInputText id="password" name="password" type="password" autocomplete="current-password" class="w-full" [(ngModel)]="password" />
                @if (error()) {
                    <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                }
                <p-button type="submit" label="Se connecter" styleClass="w-full mt-6" [loading]="busy()" [disabled]="!password" />
            </form>
        </main>
    `
})
export class Login {
    private service = inject(SessionService);
    private router = inject(Router);

    /** Page demandée avant la connexion. */
    retour = input<string>();
    password = '';
    busy = signal(false);
    error = signal('');

    async login() {
        this.error.set('');
        this.busy.set(true);
        try {
            await this.service.login(this.password);
            const target = this.retour();
            // Uniquement une page de DataHub, jamais un autre site.
            await this.router.navigateByUrl(target?.startsWith('/') && !target.startsWith('//') && !target.startsWith('/connexion') ? target : '/');
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.busy.set(false);
        }
    }
}
