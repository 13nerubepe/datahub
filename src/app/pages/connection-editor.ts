import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { apiError, ConnectionInput, Connector, FieldValue, WarehouseApi } from '@/app/core/warehouse.api';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, CheckboxModule, InputTextModule, MessageModule],
    template: `
        <a routerLink="/sources" class="text-sm text-primary hover:underline">Toutes les sources</a>
        <h1 class="text-2xl font-semibold mt-2 mb-2">{{ nom() ? 'Modifier la source' : 'Ajouter une source' }}</h1>
        <p class="text-muted-color mb-6">Indiquez où se trouvent vos données, sur cet ordinateur ou dans le cloud. DataHub les lit sans les modifier.</p>

        @if (loadError()) {
            <p-message severity="error">{{ loadError() }}</p-message>
        }

        @if (!nom() && connectors().length) {
            <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 mb-6" role="group" aria-label="Type de source">
                @for (c of connectors(); track c.type) {
                    <button
                        type="button"
                        class="card mb-0! text-left cursor-pointer border-2"
                        [class.border-primary]="connector()?.type === c.type"
                        [class.border-transparent]="connector()?.type !== c.type"
                        [attr.aria-pressed]="connector()?.type === c.type"
                        (click)="choose(c)"
                    >
                        <span class="block font-semibold">{{ c.libelle }}</span>
                        <span class="block text-sm text-muted-color mt-1">{{ c.aide }}</span>
                    </button>
                }
            </div>
        }

        @if (connector(); as c) {
            <form class="card" autocomplete="off" (ngSubmit)="save()">
                <h2 class="text-xl font-semibold mb-6">{{ c.libelle }}</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5">
                    <div class="flex flex-col gap-2">
                        <label for="label">Nom affiché</label>
                        <input pInputText id="label" name="label" maxlength="60" placeholder="Par exemple Base des ventes" [(ngModel)]="label" (ngModelChange)="changed()" />
                    </div>
                    @for (f of c.champs; track f.nom) {
                        @if (f.type === 'booleen') {
                            <div class="flex items-start gap-3 md:col-span-2">
                                <p-checkbox [binary]="true" [inputId]="f.nom" [name]="f.nom" [(ngModel)]="values[f.nom]" (ngModelChange)="changed()" />
                                <label [for]="f.nom"
                                    >{{ f.libelle }}<span class="block text-sm text-muted-color">{{ f.aide }}</span></label
                                >
                            </div>
                        } @else {
                            <div class="flex flex-col gap-2">
                                <label [for]="f.nom">{{ f.libelle }}{{ f.obligatoire ? '' : ' (facultatif)' }}</label>
                                <input
                                    pInputText
                                    [id]="f.nom"
                                    [name]="f.nom"
                                    [type]="f.type === 'secret' ? 'password' : 'text'"
                                    [attr.inputmode]="f.type === 'nombre' ? 'numeric' : null"
                                    [attr.autocomplete]="f.type === 'secret' ? 'new-password' : 'off'"
                                    [placeholder]="saved().includes(f.nom) ? 'Enregistré, laissez vide pour le garder' : ''"
                                    [(ngModel)]="values[f.nom]"
                                    (ngModelChange)="changed()"
                                />
                                @if (f.aide) {
                                    <span class="text-sm text-muted-color">{{ f.aide }}</span>
                                }
                            </div>
                        }
                    }
                </div>

                @if (error()) {
                    <p-message severity="error" styleClass="mt-6">{{ error() }}</p-message>
                } @else if (found(); as tables) {
                    <p-message severity="success" styleClass="mt-6"
                        >Connexion réussie. {{ tables.length }} {{ tables.length > 1 ? 'tables trouvées' : 'table trouvée' }} : {{ tables.slice(0, 8).join(', ') }}{{ tables.length > 8 ? '…' : '' }}</p-message
                    >
                }

                <div class="flex flex-wrap gap-2 mt-6">
                    <p-button type="submit" label="Enregistrer la source" icon="pi pi-check" [loading]="saving()" [disabled]="testing()" />
                    <p-button type="button" label="Tester la connexion" severity="secondary" [outlined]="true" [loading]="testing()" [disabled]="saving()" (onClick)="test()" />
                    @if (nom()) {
                        <p-button type="button" label="Retirer la source" severity="danger" [text]="true" (onClick)="remove()" />
                    }
                </div>
                @if (hasSecret()) {
                    <p class="text-sm text-muted-color mt-4 mb-0">Le mot de passe est chiffré sur cet ordinateur et n'est jamais réaffiché.</p>
                }
            </form>
        }
    `
})
export class ConnectionEditor implements OnInit {
    private api = inject(WarehouseApi);
    private router = inject(Router);
    private messages = inject(MessageService);
    private confirm = inject(ConfirmationService);

    /** Nom interne lu dans l'adresse, absent pour une nouvelle source. */
    nom = input<string>();

    connectors = signal<Connector[]>([]);
    connector = signal<Connector | null>(null);
    label = '';
    values: Record<string, FieldValue> = {};
    /** Champs secrets déjà enregistrés sur le serveur. */
    saved = signal<string[]>([]);
    loadError = signal('');
    error = signal('');
    found = signal<string[] | null>(null);
    testing = signal(false);
    saving = signal(false);
    hasSecret = computed(() => this.connector()?.champs.some((f) => f.type === 'secret') ?? false);

    async ngOnInit() {
        try {
            this.connectors.set(await firstValueFrom(this.api.connectors()));
            const name = this.nom();
            if (!name) return;
            const connection = await firstValueFrom(this.api.connection(name));
            this.label = connection.libelle;
            this.values = { ...connection.champs };
            this.saved.set(connection.secrets_enregistres);
            this.connector.set(this.connectors().find((c) => c.type === connection.connecteur) ?? null);
        } catch (e) {
            this.loadError.set(apiError(e));
        }
    }

    choose(connector: Connector) {
        this.values = Object.fromEntries(connector.champs.map((f) => [f.nom, f.defaut ?? (f.type === 'booleen' ? false : '')]));
        this.connector.set(connector);
        this.changed();
    }

    /** Un résultat d'essai ne vaut plus rien dès qu'une coordonnée change. */
    changed() {
        this.error.set('');
        this.found.set(null);
    }

    private input(): ConnectionInput {
        return { libelle: this.label.trim() || this.connector()!.libelle, connecteur: this.connector()!.type, champs: this.values };
    }

    async test() {
        this.changed();
        this.testing.set(true);
        try {
            this.found.set((await firstValueFrom(this.api.testConnection(this.input(), this.nom()))).tables);
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.testing.set(false);
        }
    }

    async save() {
        this.changed();
        this.saving.set(true);
        try {
            const { nom } = await firstValueFrom(this.api.saveConnection(this.input(), this.nom()));
            this.messages.add({ severity: 'success', summary: 'Source enregistrée', detail: 'Choisissez maintenant les tables à copier.' });
            await this.router.navigate(['/sources'], { fragment: nom });
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.saving.set(false);
        }
    }

    remove() {
        this.confirm.confirm({
            header: 'Retirer cette source ?',
            message: `Les coordonnées de « ${this.label} » et les copies de ses tables seront effacées de DataHub. La source elle-même n'est pas touchée.`,
            acceptLabel: 'Retirer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(this.api.deleteConnection(this.nom()!));
                    await this.router.navigate(['/sources']);
                } catch (e) {
                    this.error.set(apiError(e));
                }
            }
        });
    }
}
