import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TextareaModule } from 'primeng/textarea';
import { apiError } from '@/app/core/warehouse.api';
import { PlatformApi, PlatformSettings } from './platform.api';

@Component({
    selector: 'app-platform-settings',
    imports: [FormsModule, ButtonModule, CheckboxModule, InputTextModule, MessageModule, SelectModule, TextareaModule],
    template: `
        <h1 class="text-2xl font-semibold mb-5">Réglages et offres</h1>
        @if (error()) {
            <p-message severity="error" styleClass="mb-5">{{ error() }}</p-message>
        }
        @if (settings(); as s) {
            <form (ngSubmit)="save(s)">
                <div class="card">
                    <h2 class="text-xl font-semibold mb-4">Inscriptions</h2>
                    <div class="flex flex-col gap-4">
                        <div class="flex items-start gap-3">
                            <p-checkbox [binary]="true" inputId="open" name="open" [(ngModel)]="s.inscriptions" />
                            <label for="open">Accepter de nouvelles structures</label>
                        </div>
                        <div class="flex items-start gap-3">
                            <p-checkbox [binary]="true" inputId="check" name="check" [(ngModel)]="s.validation" />
                            <label for="check">Valider moi-même chaque nouvelle structure<span class="block text-sm text-muted-color">Son espace reste fermé jusqu'à votre accord.</span></label>
                        </div>
                    </div>
                </div>

                <div class="card">
                    <h2 class="text-xl font-semibold mb-1">Offres</h2>
                    <p class="text-muted-color mb-5">Laissez une limite vide pour ne pas en mettre. Le paiement se fait en dehors de DataHub : notez-le dans la fiche de la structure.</p>
                    @for (o of s.offres; track $index; let i = $index) {
                        <div class="grid grid-cols-2 lg:grid-cols-[2fr_2fr_1fr_1fr_auto] gap-3 items-end mb-4">
                            <div class="field">
                                <label [for]="'o-name' + i">Nom</label>
                                <input pInputText [id]="'o-name' + i" [name]="'o-name' + i" maxlength="60" [(ngModel)]="o.nom" />
                            </div>
                            <div class="field">
                                <label [for]="'o-price' + i">Prix affiché</label>
                                <input pInputText [id]="'o-price' + i" [name]="'o-price' + i" maxlength="60" [(ngModel)]="o.prix" />
                            </div>
                            <div class="field">
                                <label [for]="'o-members' + i">Membres max.</label>
                                <input pInputText [id]="'o-members' + i" [name]="'o-members' + i" type="number" min="1" [ngModel]="o.membres" (ngModelChange)="o.membres = $event ? +$event : null" />
                            </div>
                            <div class="field">
                                <label [for]="'o-size' + i">Espace max. (Mo)</label>
                                <input pInputText [id]="'o-size' + i" [name]="'o-size' + i" type="number" min="1" [ngModel]="o.stockage" (ngModelChange)="o.stockage = $event ? +$event : null" />
                            </div>
                            <p-button type="button" icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'Retirer l’offre ' + o.nom" (onClick)="s.offres.splice(i, 1)" />
                        </div>
                    } @empty {
                        <p class="mb-4">Aucune offre : toutes les structures sont sans limite.</p>
                    }
                    <p-button type="button" label="Ajouter une offre" icon="pi pi-plus" severity="secondary" [outlined]="true" size="small" (onClick)="s.offres.push({ nom: '', prix: '', membres: null, stockage: null })" />
                    @if (s.offres.length) {
                        <div class="field max-w-sm mt-6">
                            <label for="first">Offre donnée à l'inscription</label>
                            <p-select inputId="first" name="first" [options]="names(s)" optionLabel="label" optionValue="value" [(ngModel)]="s.offre_depart" />
                        </div>
                    }
                </div>

                <div class="card">
                    <h2 class="text-xl font-semibold mb-4">Messages aux structures</h2>
                    <div class="field mb-5">
                        <label for="news">Annonce, affichée en haut de toutes les pages (vide : aucune)</label>
                        <textarea pTextarea id="news" name="news" rows="2" maxlength="500" placeholder="Par exemple : maintenance samedi de 20 h à 22 h" [(ngModel)]="s.annonce"></textarea>
                    </div>
                    <div class="field max-w-md">
                        <label for="contact">Votre contact, montré aux responsables</label>
                        <input pInputText id="contact" name="contact" maxlength="200" placeholder="Téléphone, WhatsApp ou email" [(ngModel)]="s.contact" />
                    </div>
                </div>
                <p-button type="submit" label="Enregistrer les réglages" icon="pi pi-check" [loading]="busy()" />
            </form>

            <form class="card mt-8" (ngSubmit)="password()">
                <h2 class="text-xl font-semibold mb-4">Mon mot de passe de concepteur</h2>
                <div class="flex flex-wrap items-end gap-3">
                    <div class="field">
                        <label for="old">Mot de passe actuel</label>
                        <input pInputText id="old" name="old" type="password" autocomplete="current-password" [(ngModel)]="old" />
                    </div>
                    <div class="field">
                        <label for="new">Nouveau mot de passe</label>
                        <input pInputText id="new" name="new" type="password" autocomplete="new-password" [(ngModel)]="fresh" />
                    </div>
                    <p-button type="submit" label="Changer" severity="secondary" [outlined]="true" [disabled]="!old || !fresh" />
                </div>
            </form>
        }
    `
})
export class PlatformSettingsPage {
    private api = inject(PlatformApi);
    private messages = inject(MessageService);

    settings = signal<PlatformSettings | null>(null);
    error = signal('');
    busy = signal(false);
    old = '';
    fresh = '';

    names = (s: PlatformSettings) => [{ label: 'Aucune, sans limite', value: '' }, ...s.offres.filter((o) => o.nom).map((o) => ({ label: o.nom, value: o.nom }))];

    constructor() {
        this.api
            .settings()
            .then((s) => this.settings.set(s))
            .catch((e) => this.error.set(apiError(e)));
    }

    private async act(action: () => Promise<unknown>, done: string) {
        this.busy.set(true);
        try {
            await action();
            this.messages.add({ severity: 'success', summary: done });
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Non enregistré', detail: apiError(e), life: 9000 });
        } finally {
            this.busy.set(false);
        }
    }

    save = (s: PlatformSettings) => this.act(() => this.api.saveSettings(s), 'Réglages enregistrés');
    password = () => this.act(() => this.api.changePassword(this.old, this.fresh).then(() => (this.old = this.fresh = '')), 'Mot de passe changé');
}
