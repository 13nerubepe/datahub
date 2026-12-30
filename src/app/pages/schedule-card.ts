import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { SessionService } from '@/app/core/session.service';
import { apiError, Schedule, WarehouseApi } from '@/app/core/warehouse.api';

/** Heure à laquelle DataHub recopie seul les données et met les rapports à jour. */
@Component({
    selector: 'app-schedule-card',
    imports: [FormsModule, ButtonModule, CheckboxModule, InputTextModule, MessageModule, SelectModule, DatePipe],
    template: `
        <h2 class="text-xl font-semibold mb-1">Mise à jour automatique</h2>
        <p class="text-muted-color mb-5">DataHub relit vos sources et refait les rapports sans vous. Un fichier envoyé, lui, ne change que si vous l'envoyez de nouveau.</p>
        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        }
        @if (plan(); as p) {
            <form (ngSubmit)="save(p)">
                <div class="flex flex-wrap items-end gap-3">
                    <div class="field">
                        <label for="often">Fréquence</label>
                        <p-select inputId="often" name="often" [options]="often" optionLabel="label" optionValue="value" [(ngModel)]="p.frequence" styleClass="w-56" />
                    </div>
                    @if (p.frequence === 'heures') {
                        <div class="field">
                            <label for="hours">Toutes les</label>
                            <p-select inputId="hours" name="hours" [options]="hours" optionLabel="label" optionValue="value" [(ngModel)]="p.heures" styleClass="w-40" />
                        </div>
                    }
                    @if (p.frequence === 'semaine') {
                        <div class="field">
                            <label for="day">Jour</label>
                            <p-select inputId="day" name="day" [options]="days" optionLabel="label" optionValue="value" [(ngModel)]="p.jour" styleClass="w-40" />
                        </div>
                    }
                    @if (p.frequence === 'jour' || p.frequence === 'semaine') {
                        <div class="field">
                            <label for="time">Heure</label>
                            <input pInputText id="time" name="time" type="time" required [(ngModel)]="p.heure" />
                        </div>
                    }
                    <p-button type="submit" label="Enregistrer" severity="secondary" [outlined]="true" [loading]="busy()" [disabled]="!p.heure" />
                </div>
                @if (p.frequence !== 'jamais') {
                    <div class="flex items-start gap-3 mt-5">
                        <p-checkbox [binary]="true" inputId="full" name="full" [(ngModel)]="p.complet" />
                        <label for="full">Relire toutes les lignes<span class="block text-sm text-muted-color">Plus long, mais tient compte des lignes supprimées dans vos sources.</span></label>
                    </div>
                }
            </form>
            @if (next(); as date) {
                <p class="mt-5"><i class="pi pi-clock text-primary mr-2"></i>Prochaine mise à jour : {{ date | date: "EEEE d MMMM 'à' HH:mm" }}</p>
                <p class="text-sm text-muted-color">
                    {{ session.session()?.en_ligne ? 'En cas d’échec, DataHub réessaie deux fois, à 30 minutes d’intervalle.' : 'DataHub doit être ouvert sur cet ordinateur. S’il est éteint à cette heure, la copie se fait au prochain démarrage.' }}
                </p>
            }
        }
    `,
    host: { class: 'card block', id: 'automatique' }
})
export class ScheduleCard {
    private api = inject(WarehouseApi);
    private messages = inject(MessageService);
    session = inject(SessionService);

    often = [
        { label: 'Seulement à la main', value: 'jamais' },
        { label: 'Plusieurs fois par jour', value: 'heures' },
        { label: 'Chaque jour', value: 'jour' },
        { label: 'Chaque semaine', value: 'semaine' }
    ];
    hours = [1, 3, 6, 12].map((value) => ({ value, label: value === 1 ? '1 heure' : `${value} heures` }));
    days = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'].map((label, value) => ({ label, value }));

    plan = signal<Schedule | null>(null);
    next = signal<string | null>(null);
    error = signal('');
    busy = signal(false);

    constructor() {
        this.api.schedule().subscribe({ next: (p) => this.show(p), error: (e) => this.error.set(apiError(e)) });
    }

    private show(p: Schedule) {
        this.plan.set(p);
        this.next.set(p.prochaine);
    }

    async save(p: Schedule) {
        this.busy.set(true);
        try {
            // L'heure saisie est celle de la personne, où que soit le serveur.
            this.show(await firstValueFrom(this.api.saveSchedule({ ...p, fuseau: Intl.DateTimeFormat().resolvedOptions().timeZone || p.fuseau })));
            this.messages.add({ severity: 'success', summary: p.frequence === 'jamais' ? 'Mise à jour automatique arrêtée' : 'Mise à jour automatique réglée' });
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Non enregistré', detail: apiError(e), life: 8000 });
        } finally {
            this.busy.set(false);
        }
    }
}
