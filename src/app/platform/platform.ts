import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { apiError } from '@/app/core/warehouse.api';
import { AppLogo } from '@/app/layout/component/app.logo';
import { PlatformApi, PlatformSession } from './platform.api';
import { PlatformCustomers } from './platform-customers';
import { PlatformJournal } from './platform-journal';
import { PlatformOverview } from './platform-overview';
import { PlatformSettingsPage } from './platform-settings';

type Tab = 'apercu' | 'structures' | 'reglages' | 'journal';

/** Espace du concepteur : il gère les structures inscrites, sans accès à leurs données. */
@Component({
    imports: [FormsModule, AppLogo, ButtonModule, InputTextModule, MessageModule, PlatformCustomers, PlatformJournal, PlatformOverview, PlatformSettingsPage],
    template: `
        @if (session()?.connecte) {
            <header class="platform-bar">
                <div class="platform-inner">
                    <span class="flex items-center gap-3 font-semibold text-xl mr-4"><app-logo />Administration</span>
                    <nav class="flex flex-wrap grow gap-1" aria-label="Administration">
                        @for (t of tabs; track t.id) {
                            <button type="button" [class.active]="tab() === t.id" [attr.aria-current]="tab() === t.id ? 'page' : null" (click)="tab.set(t.id)">{{ t.label }}</button>
                        }
                    </nav>
                    <button type="button" (click)="logout()"><i class="pi pi-sign-out mr-2"></i>Quitter</button>
                </div>
            </header>
            <main class="platform-inner platform-main">
                @switch (tab()) {
                    @case ('apercu') {
                        <app-platform-overview (open)="tab.set('structures')" />
                    }
                    @case ('structures') {
                        <app-platform-customers />
                    }
                    @case ('reglages') {
                        <app-platform-settings />
                    }
                    @case ('journal') {
                        <app-platform-journal />
                    }
                }
            </main>
        } @else if (session(); as s) {
            <main class="entry">
                <form class="card w-full max-w-md p-8!" (ngSubmit)="enter(s)">
                    <div class="flex items-center gap-3 mb-6"><app-logo /><span class="text-xl font-semibold">DataHub</span></div>
                    <h1 class="text-2xl font-semibold mb-1">Administration de la plateforme</h1>
                    <p class="text-muted-color mb-6">
                        {{ s.installee ? 'Réservée au concepteur de DataHub. Les structures se connectent sur la page d’accueil.' : 'Créez votre compte de concepteur. Il n’y en a qu’un : faites-le avant de partager l’adresse du site.' }}
                    </p>
                    <div class="flex flex-col gap-5">
                        @if (!s.installee) {
                            <div class="field">
                                <label for="p-name">Votre nom</label>
                                <input pInputText id="p-name" name="p-name" maxlength="100" autocomplete="name" [(ngModel)]="person.nom" />
                            </div>
                        }
                        <div class="field">
                            <label for="p-email">Adresse email</label>
                            <input pInputText id="p-email" name="p-email" type="email" maxlength="200" autocomplete="username" [(ngModel)]="person.email" />
                        </div>
                        <div class="field">
                            <label for="p-password">Mot de passe</label>
                            <input pInputText id="p-password" name="p-password" type="password" maxlength="200" [attr.autocomplete]="s.installee ? 'current-password' : 'new-password'" [(ngModel)]="person.mot_de_passe" />
                            @if (!s.installee) {
                                <span class="text-sm text-muted-color">10 caractères au moins.</span>
                            }
                        </div>
                        @if (!s.installee && s.en_ligne) {
                            <div class="field">
                                <label for="p-code">Code d'installation</label>
                                <input pInputText id="p-code" name="p-code" type="password" autocomplete="off" [(ngModel)]="code" />
                                <span class="text-sm text-muted-color">Chez votre hébergeur, dans la variable CODE_CONCEPTEUR.</span>
                            </div>
                        }
                    </div>
                    @if (error()) {
                        <p-message severity="error" styleClass="mt-5">{{ error() }}</p-message>
                    }
                    <p-button type="submit" [label]="s.installee ? 'Se connecter' : 'Créer mon compte'" styleClass="w-full mt-6" [loading]="busy()" [disabled]="!person.email || !person.mot_de_passe" />
                </form>
            </main>
        } @else {
            <main class="entry">
                <p style="color: #fff">{{ error() || 'Chargement…' }}</p>
            </main>
        }
    `
})
export class Platform {
    private api = inject(PlatformApi);

    tabs: { id: Tab; label: string }[] = [
        { id: 'apercu', label: "Vue d'ensemble" },
        { id: 'structures', label: 'Structures' },
        { id: 'reglages', label: 'Réglages et offres' },
        { id: 'journal', label: 'Journal' }
    ];
    tab = signal<Tab>('apercu');
    session = signal<PlatformSession | null>(null);
    error = signal('');
    busy = signal(false);
    person = { nom: '', email: '', mot_de_passe: '' };
    code = '';

    constructor() {
        this.api
            .session()
            .then((s) => this.session.set(s))
            .catch((e) => this.error.set(apiError(e)));
    }

    async enter(s: PlatformSession) {
        this.error.set('');
        this.busy.set(true);
        try {
            this.session.set(await (s.installee ? this.api.login(this.person.email, this.person.mot_de_passe) : this.api.install(this.person, this.code)));
            this.person = { nom: '', email: '', mot_de_passe: '' };
            this.code = '';
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.busy.set(false);
        }
    }

    async logout() {
        await this.api.logout();
        window.location.assign('/plateforme');
    }
}
