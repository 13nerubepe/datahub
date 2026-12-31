import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { TextareaModule } from 'primeng/textarea';
import { describeOrigin, describeValue } from '@/app/core/recipe';
import { SyncService } from '@/app/core/sync.service';
import { apiError, AssistantSettings, Proposal, WarehouseApi } from '@/app/core/warehouse.api';
import { AssistantChat } from './assistant-chat';
import { LevelMark } from '@/app/layout/component/level-mark';

const LOCAL = 'http://localhost:11434/v1';

@Component({
    imports: [AssistantChat, FormsModule, RouterLink, ButtonModule, CheckboxModule, DialogModule, InputTextModule, LevelMark, MessageModule, TableModule, TagModule, TextareaModule],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Assistant IA</h1>
            <div class="flex flex-wrap items-center gap-2">
                @if (settings(); as s) {
                    <p-button [label]="s.modele" icon="pi pi-cog" severity="secondary" [text]="true" ariaLabel="Changer d'IA" (onClick)="editing.set(true)" />
                }
                <div class="tabs" role="group" aria-label="Que faire">
                    <button type="button" [attr.aria-pressed]="tab() === 'questions'" (click)="tab.set('questions')">Poser une question</button>
                    <button type="button" [attr.aria-pressed]="tab() === 'tables'" (click)="tab.set('tables')">Créer des tables</button>
                </div>
            </div>
        </div>

        @if (loadError()) {
            <p-message severity="error">{{ loadError() }}</p-message>
        }

        <p-dialog [visible]="editing()" (visibleChange)="editing.set($event)" [modal]="true" [draggable]="false" header="Choisir l'IA" appendTo="body" [style]="{ width: '44rem', maxWidth: '94vw' }">
            <form (ngSubmit)="saveSettings()">
                <p class="text-muted-color mb-6">
                    Avec <a href="https://ollama.com/download" target="_blank" rel="noopener" class="text-primary hover:underline">Ollama</a>, l'IA tourne gratuitement sur cet ordinateur et rien n'en sort. Un service en ligne est souvent plus précis,
                    mais il est payant et reçoit les noms de vos tables.
                </p>
                <div class="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5">
                    <div class="flex flex-col gap-2">
                        <label for="address">Adresse de l'API</label>
                        <input pInputText id="address" name="address" autocomplete="off" [(ngModel)]="address" />
                        <span class="text-sm text-muted-color">Ollama : {{ local }}. En ligne : l'adresse compatible OpenAI donnée par le service.</span>
                    </div>
                    <div class="flex flex-col gap-2">
                        <label for="model">Modèle</label>
                        <input pInputText id="model" name="model" autocomplete="off" [(ngModel)]="model" />
                        <span class="text-sm text-muted-color">Le nom exact du modèle, tel qu'affiché par Ollama ou par le service.</span>
                    </div>
                    <div class="flex flex-col gap-2">
                        <label for="key">Clé d'API (inutile avec Ollama)</label>
                        <input pInputText type="password" id="key" name="key" autocomplete="new-password" [placeholder]="settings()?.cle_enregistree ? 'Enregistrée, laissez vide pour la garder' : ''" [(ngModel)]="key" />
                    </div>
                </div>
                @if (settingsError()) {
                    <p-message severity="error" styleClass="mt-6">{{ settingsError() }}</p-message>
                }
                <div class="flex gap-2 mt-6">
                    <p-button type="submit" label="Enregistrer" icon="pi pi-check" [disabled]="!address.trim() || !model.trim()" />
                    <p-button type="button" label="Annuler" severity="secondary" [text]="true" (onClick)="editing.set(false)" />
                </div>
            </form>
        </p-dialog>

        @if (tab() === 'questions') {
            @if (loaded()) {
                <app-assistant-chat [settings]="settings()" (connect)="editing.set(true)" />
            }
        } @else if (settings()) {
            <form class="card" (ngSubmit)="ask()">
                <label for="goal" class="block font-medium mb-2">Que voulez-vous savoir ?</label>
                <textarea
                    pTextarea
                    id="goal"
                    name="goal"
                    rows="4"
                    class="w-full"
                    maxlength="4000"
                    placeholder="Par exemple : le chiffre d'affaires par mois et par produit, boutique et magasins réunis, sans les commandes annulées"
                    [(ngModel)]="goal"
                ></textarea>
                <div class="flex items-start gap-3 mt-4">
                    <p-checkbox [binary]="true" inputId="samples" name="samples" [(ngModel)]="samples" />
                    <label for="samples"
                        >Montrer quelques valeurs à l'IA<span class="block text-sm text-muted-color"
                            >Elle comprend mieux les données. Sinon, elle ne voit que les noms des tables et des colonnes. Les colonnes pseudonymisées ne sont jamais montrées.</span
                        ></label
                    >
                </div>
                <div class="flex flex-wrap items-center gap-3 mt-6">
                    <p-button type="submit" label="Proposer un traitement" icon="pi pi-sparkles" [loading]="asking()" [disabled]="goal.trim().length < 5 || sync.running()" />
                </div>
                @if (asking()) {
                    <p class="text-muted-color mt-4 mb-0">L'IA prépare une proposition, puis DataHub la vérifie sur vos données. Cela peut prendre plusieurs minutes sur un ordinateur sans carte graphique.</p>
                }
                @if (error()) {
                    <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                }
            </form>
        } @else if (loaded()) {
            <div class="card">
                <p class="mb-5">Décrivez un résultat, et l'IA prépare les tables pour l'obtenir. Vous les vérifiez avant de les construire.</p>
                <p-button label="Relier une IA" icon="pi pi-link" (onClick)="editing.set(true)" />
            </div>
        }

        @if (tab() === 'tables' && proposal(); as p) {
            <div class="card">
                <h2 class="text-xl font-semibold mb-2">Proposition à valider</h2>
                <p class="mb-2">{{ p.resume }}</p>
                <p class="text-muted-color mb-0">Rien n'est encore construit. Vérifiez les règles et l'aperçu : une IA peut se tromper sur le sens de vos données.</p>
            </div>
            @for (t of p.tables; track t.recette.nom; let i = $index) {
                <div class="card">
                    <div class="flex flex-wrap items-center gap-3 mb-3">
                        <p-checkbox [binary]="true" [inputId]="'keep' + i" [(ngModel)]="keep[i]" />
                        <label [for]="'keep' + i" class="text-lg font-semibold cursor-pointer">{{ t.recette.nom }}</label>
                        <span class="inline-flex items-center gap-2 text-muted-color"><app-level-mark [level]="t.recette.niveau" />{{ t.recette.niveau === 'gold' ? 'Gold' : 'Silver' }}</span>
                        @if (existing().includes(t.recette.nom)) {
                            <p-tag severity="danger" value="Remplace la table existante" />
                        }
                    </div>
                    <p class="mb-4">{{ t.explication }}</p>
                    @for (warning of t.avertissements; track warning) {
                        <p-message severity="warn" styleClass="mb-3">{{ warning }}</p-message>
                    }
                    @for (o of t.recette.origines; track $index) {
                        <ul class="m-0 mb-3 pl-5 list-disc">
                            @for (step of steps(o); track step) {
                                <li>{{ step }}</li>
                            }
                        </ul>
                        <dl class="grid grid-cols-1 md:grid-cols-[12rem_1fr] gap-x-6 gap-y-1 mb-5">
                            @for (c of t.recette.colonnes; track c.nom; let k = $index) {
                                <dt class="font-medium break-all">{{ c.nom }}</dt>
                                <dd class="m-0 text-muted-color break-words">{{ rule(c, o.valeurs[k]) }}</dd>
                            }
                        </dl>
                    }
                    @if (t.recette.cle.length) {
                        <p class="mb-5">Une seule ligne par {{ t.recette.cle.join(', ') }}.</p>
                    }
                    <p-table [value]="t.lignes" [scrollable]="true" size="small">
                        <ng-template #header>
                            <tr>
                                @for (c of t.recette.colonnes; track c.nom) {
                                    <th class="whitespace-nowrap">{{ c.nom }}</th>
                                }
                            </tr>
                        </ng-template>
                        <ng-template #body let-row>
                            <tr>
                                @for (c of t.recette.colonnes; track c.nom) {
                                    <td class="whitespace-nowrap max-w-60 truncate">{{ row[c.nom] ?? '–' }}</td>
                                }
                            </tr>
                        </ng-template>
                        <ng-template #emptymessage>
                            <tr>
                                <td [attr.colspan]="t.recette.colonnes.length" class="text-muted-color">Aucune ligne trouvée avec ces règles.</td>
                            </tr>
                        </ng-template>
                    </p-table>
                    <p class="text-sm text-muted-color mt-3 mb-0">Aperçu calculé sur les 20 000 premières lignes au plus.</p>
                </div>
            }
            @if (saveError()) {
                <p-message severity="error" styleClass="mb-4">{{ saveError() }}</p-message>
            }
            <div class="flex flex-wrap gap-2 mb-6">
                <p-button label="Valider et construire" icon="pi pi-check" [loading]="saving() || sync.running()" [disabled]="!keep.includes(true)" (onClick)="accept()" />
                <p-button label="Refuser" severity="secondary" [text]="true" (onClick)="proposal.set(null)" />
                <a pButton severity="secondary" [text]="true" routerLink="/traitement">Faire le traitement moi-même</a>
            </div>
        }
    `
})
export class Assistant {
    private api = inject(WarehouseApi);
    private router = inject(Router);
    sync = inject(SyncService);

    local = LOCAL;
    settings = signal<AssistantSettings | null>(null);
    editing = signal(false);
    loaded = signal(false);
    tab = signal<'questions' | 'tables'>('questions');
    address = LOCAL;
    model = '';
    key = '';
    goal = '';
    samples = false;
    /** Tables cochées par l'utilisateur, dans l'ordre de la proposition. */
    keep: boolean[] = [];
    proposal = signal<Proposal | null>(null);
    existing = signal<string[]>([]);
    asking = signal(false);
    saving = signal(false);
    loadError = signal('');
    settingsError = signal('');
    error = signal('');
    saveError = signal('');

    steps = describeOrigin;
    rule = describeValue;

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const settings = await firstValueFrom(this.api.assistant());
            this.settings.set(settings);
            this.editing.set(false);
            this.loaded.set(true);
            if (settings) {
                this.address = settings.adresse;
                this.model = settings.modele;
            }
        } catch (e) {
            this.loadError.set(apiError(e));
        }
    }

    async saveSettings() {
        this.settingsError.set('');
        try {
            await firstValueFrom(this.api.saveAssistant({ adresse: this.address, modele: this.model, cle: this.key || null }));
            this.key = '';
            await this.load();
        } catch (e) {
            this.settingsError.set(apiError(e));
        }
    }

    async ask() {
        this.error.set('');
        this.saveError.set('');
        this.proposal.set(null);
        this.asking.set(true);
        try {
            const proposal = await firstValueFrom(this.api.propose(this.goal.trim(), this.samples));
            this.existing.set((await firstValueFrom(this.api.recipes())).map((r) => r.nom));
            this.keep = proposal.tables.map(() => true);
            this.proposal.set(proposal);
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.asking.set(false);
        }
    }

    async accept() {
        const recipes = this.proposal()!
            .tables.filter((_, i) => this.keep[i])
            .map((t) => t.recette);
        this.saveError.set('');
        this.saving.set(true);
        try {
            await firstValueFrom(this.api.saveRecipes(recipes));
        } catch (e) {
            this.saveError.set(apiError(e));
            return;
        } finally {
            this.saving.set(false);
        }
        const result = await this.sync.run('construction');
        if (result?.statut === 'reussie') {
            const shown = recipes.find((r) => r.niveau === 'gold') ?? recipes[0];
            await this.router.navigate(['/entrepot'], { queryParams: { table: shown.nom } });
        }
    }
}
