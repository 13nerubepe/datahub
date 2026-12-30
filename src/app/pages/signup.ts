import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { emptyStructure, SessionService } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { AppLogo } from '@/app/layout/component/app.logo';
import { StructureForm } from './structure-form';

@Component({
    imports: [FormsModule, RouterLink, AppLogo, ButtonModule, InputTextModule, MessageModule, StructureForm],
    template: `
        <main class="entry">
            <form class="card w-full max-w-3xl p-6! md:p-8!" (ngSubmit)="save()">
                <div class="flex items-center gap-3 mb-6"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                <h1 class="text-2xl font-semibold mb-1">Créez l'espace de votre structure</h1>
                <p class="text-muted-color mb-8">Il lui sera réservé : aucune autre structure ne verra vos données. Vos rapports dépendront de votre domaine d'activité.</p>

                <h2 class="text-xl font-semibold mb-4">Votre structure</h2>
                <app-structure-form [value]="structure" />

                <h2 class="text-xl font-semibold mt-8 mb-4">Votre compte de responsable</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5">
                    <div class="field">
                        <label for="name">Votre nom</label>
                        <input pInputText id="name" name="name" maxlength="100" autocomplete="name" [(ngModel)]="person.nom" />
                    </div>
                    <div class="field">
                        <label for="email">Votre adresse email</label>
                        <input pInputText id="email" name="email" type="email" maxlength="200" autocomplete="username" [(ngModel)]="person.email" />
                    </div>
                    <div class="field">
                        <label for="password">Mot de passe</label>
                        <input pInputText id="password" name="password" type="password" maxlength="200" autocomplete="new-password" aria-describedby="password-help" [(ngModel)]="person.mot_de_passe" />
                        <span id="password-help" class="text-sm text-muted-color">10 caractères au moins. Notez-le : il n'est jamais envoyé par email.</span>
                    </div>
                    <div class="field">
                        <label for="again">Mot de passe, une deuxième fois</label>
                        <input pInputText id="again" name="again" type="password" maxlength="200" autocomplete="new-password" [(ngModel)]="again" />
                    </div>
                </div>

                @if (error()) {
                    <p-message severity="error" styleClass="mt-6">{{ error() }}</p-message>
                }
                <div class="flex flex-wrap items-center gap-4 mt-8">
                    <p-button type="submit" label="Créer mon espace" [loading]="busy()" />
                    <a routerLink="/connexion" class="text-primary hover:underline">J'ai déjà un compte</a>
                </div>
            </form>
        </main>
    `
})
export class SignUp {
    private service = inject(SessionService);

    structure = emptyStructure();
    person = { nom: '', email: '', mot_de_passe: '' };
    again = '';
    busy = signal(false);
    error = signal('');

    private problem(): string {
        if (!this.structure.nom.trim()) return 'Indiquez le nom de la structure.';
        if (!this.structure.secteur) return "Choisissez votre domaine d'activité dans la liste.";
        if (this.person.nom.trim().length < 2) return 'Indiquez votre nom.';
        if (this.person.mot_de_passe !== this.again) return 'Les deux mots de passe sont différents.';
        return '';
    }

    async save() {
        this.error.set(this.problem());
        if (this.error()) return;
        this.busy.set(true);
        try {
            await this.service.signUp(this.person, this.structure);
            this.service.open('/');
        } catch (e) {
            this.error.set(apiError(e));
            this.busy.set(false);
        }
    }
}
