import { Component, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { Role, ROLES, SessionService } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { AppLogo } from '@/app/layout/component/app.logo';

@Component({
    imports: [FormsModule, RouterLink, AppLogo, ButtonModule, InputTextModule, MessageModule],
    template: `
        <main class="entry">
            <form class="card w-full max-w-md p-8!" (ngSubmit)="accept()">
                <div class="flex items-center gap-3 mb-6"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                @if (invalid()) {
                    <p-message severity="error" styleClass="mb-6">{{ invalid() }}</p-message>
                    <a routerLink="/connexion" class="text-primary hover:underline">Aller à la connexion</a>
                } @else if (invitation(); as i) {
                    <h1 class="text-2xl font-semibold mb-1">Rejoindre {{ i.structure }}</h1>
                    <p class="text-muted-color mb-6">Votre rôle : {{ role(i.role).label.toLowerCase() }}. {{ role(i.role).help }}.</p>
                    <div class="flex flex-col gap-5">
                        <div class="field">
                            <label for="name">Votre nom</label>
                            <input pInputText id="name" name="name" maxlength="100" autocomplete="name" [(ngModel)]="person.nom" />
                        </div>
                        <div class="field">
                            <label for="email">Votre adresse email</label>
                            <input pInputText id="email" name="email" type="email" maxlength="200" autocomplete="username" [(ngModel)]="person.email" />
                        </div>
                        <div class="field">
                            <label for="password">Choisissez un mot de passe</label>
                            <input pInputText id="password" name="password" type="password" maxlength="200" autocomplete="new-password" [(ngModel)]="person.mot_de_passe" />
                            <span class="text-sm text-muted-color">10 caractères au moins.</span>
                        </div>
                    </div>
                    @if (error()) {
                        <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                    }
                    <p-button type="submit" label="Créer mon compte" styleClass="w-full mt-6" [loading]="busy()" [disabled]="!person.nom || !person.email || !person.mot_de_passe" />
                }
            </form>
        </main>
    `
})
export class Invitation implements OnInit {
    private service = inject(SessionService);

    secret = input.required<string>();
    invitation = signal<{ structure: string; role: Role } | null>(null);
    invalid = signal('');
    error = signal('');
    busy = signal(false);
    person = { nom: '', email: '', mot_de_passe: '' };

    role = (r: Role) => ROLES.find((x) => x.value === r)!;

    async ngOnInit() {
        try {
            this.invitation.set(await this.service.invitation(this.secret()));
        } catch (e) {
            this.invalid.set(apiError(e));
        }
    }

    async accept() {
        this.error.set('');
        this.busy.set(true);
        try {
            await this.service.acceptInvitation(this.secret(), this.person);
            this.service.open('/');
        } catch (e) {
            this.error.set(apiError(e));
            this.busy.set(false);
        }
    }
}
