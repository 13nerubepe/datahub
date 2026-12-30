import { Component, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SessionService } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { AppLogo } from '@/app/layout/component/app.logo';

@Component({
    imports: [FormsModule, RouterLink, AppLogo, ButtonModule, InputTextModule, MessageModule],
    template: `
        <main class="entry">
            <form class="card w-full max-w-sm p-8!" (ngSubmit)="save()">
                <div class="flex items-center gap-3 mb-6"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                @if (invalid()) {
                    <p-message severity="error" styleClass="mb-6">{{ invalid() }}</p-message>
                    <a routerLink="/connexion" class="text-primary hover:underline">Aller à la connexion</a>
                } @else if (person(); as p) {
                    <h1 class="text-2xl font-semibold mb-1">Nouveau mot de passe</h1>
                    <p class="text-muted-color mb-6">Pour {{ p.nom }}, {{ p.email }}</p>
                    <input type="text" name="username" autocomplete="username" class="hidden" [value]="p.email" />
                    <div class="field">
                        <label for="password">Choisissez un mot de passe</label>
                        <input pInputText id="password" name="password" type="password" maxlength="200" autocomplete="new-password" [(ngModel)]="password" />
                        <span class="text-sm text-muted-color">10 caractères au moins.</span>
                    </div>
                    @if (error()) {
                        <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                    }
                    <p-button type="submit" label="Enregistrer et me connecter" styleClass="w-full mt-6" [loading]="busy()" [disabled]="!password" />
                }
            </form>
        </main>
    `
})
export class NewPassword implements OnInit {
    private service = inject(SessionService);

    secret = input.required<string>();
    person = signal<{ nom: string; email: string } | null>(null);
    invalid = signal('');
    error = signal('');
    busy = signal(false);
    password = '';

    async ngOnInit() {
        try {
            this.person.set(await this.service.readLink(this.secret()));
        } catch (e) {
            this.invalid.set(apiError(e));
        }
    }

    async save() {
        this.error.set('');
        this.busy.set(true);
        try {
            await this.service.applyLink(this.secret(), this.password);
            this.service.open('/');
        } catch (e) {
            this.error.set(apiError(e));
            this.busy.set(false);
        }
    }
}
