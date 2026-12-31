import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { apiError, BuiltTable, ExternalLink, WarehouseApi } from '@/app/core/warehouse.api';

/** Liens de lecture pour Power BI, Excel ou Google Sheets : les données s'y actualisent sans nouvel export. */
@Component({
    imports: [FormsModule, ButtonModule, InputTextModule, MessageModule, SelectModule, DatePipe],
    template: `
        <div class="page-head"><h1 class="text-2xl font-semibold">Power BI et autres logiciels</h1></div>
        @if (error()) {
            <p-message severity="error" styleClass="mb-5">{{ error() }}</p-message>
        }

        <div class="share">
            <form class="card" (ngSubmit)="create()">
                <fieldset>
                    <legend>Où voulez-vous ouvrir vos rapports ?</legend>
                    <div class="tiles">
                        @for (t of tools; track t.value) {
                            <label class="tile" [class.on]="tool() === t.value">
                                <input type="radio" name="tool" [value]="t.value" [checked]="tool() === t.value" (change)="tool.set(t.value)" />
                                <i class="pi" [class]="t.icon" aria-hidden="true"></i>
                                <span>{{ t.label }}</span>
                            </label>
                        }
                    </div>
                </fieldset>

                @if (!secret()) {
                    <fieldset>
                        <legend>Que voulez-vous y voir ?</legend>
                        <div class="tiles two">
                            <label class="tile" [class.on]="!detail()">
                                <input type="radio" name="detail" [checked]="!detail()" (change)="detail.set(false)" />
                                <i class="pi pi-chart-bar" aria-hidden="true"></i>
                                <span>Les rapports<small>Les totaux, par mois ou par produit</small></span>
                            </label>
                            <label class="tile" [class.on]="detail()">
                                <input type="radio" name="detail" [checked]="detail()" (change)="detail.set(true)" />
                                <i class="pi pi-list" aria-hidden="true"></i>
                                <span>Les rapports et chaque ligne<small>Par exemple, chaque vente</small></span>
                            </label>
                        </div>
                    </fieldset>
                    <div class="flex flex-wrap items-end gap-3">
                        <div class="field grow max-w-sm">
                            <label for="name">Nom du lien (facultatif)</label>
                            <input pInputText id="name" name="name" maxlength="60" [placeholder]="label()" [(ngModel)]="name" />
                        </div>
                        <p-button type="submit" label="Créer le lien" icon="pi pi-link" [loading]="busy()" />
                    </div>
                } @else {
                    @if (available().length) {
                        <ol class="steps">
                            @for (s of steps(); track $index) {
                                <li class="pb-1">{{ s }}</li>
                            }
                        </ol>
                        <div class="copy">
                            <div class="flex flex-wrap items-center justify-between gap-3">
                                <p-select [options]="available()" optionLabel="nom" optionValue="nom" ariaLabel="Table à ouvrir" [ngModel]="table().nom" (ngModelChange)="chosen.set($event)" styleClass="w-72 max-w-full" />
                                <p-button type="button" [label]="copied() === text() ? 'Copié' : 'Copier'" [icon]="copied() === text() ? 'pi pi-check' : 'pi pi-copy'" (onClick)="copy(field)" />
                            </div>
                            <textarea readonly rows="6" aria-label="Texte à copier" [value]="text()" #field (focus)="field.select()"></textarea>
                        </div>
                        <p class="flex gap-2 text-sm text-muted-color">
                            <i class="pi pi-lock mt-1" aria-hidden="true"></i>
                            <span
                                >Copiez-le maintenant, il ne sera plus affiché. Il ouvre vos données sans mot de passe : ne l'envoyez qu'aux bonnes personnes.{{
                                    local ? ' Il marche sur cet ordinateur seulement, quand DataHub est ouvert.' : ''
                                }}</span
                            >
                        </p>
                    } @else {
                        <p>Aucune table n'est encore construite. Préparez d'abord vos rapports.</p>
                    }
                    <div><p-button type="button" label="Créer un autre lien" severity="secondary" [text]="true" (onClick)="secret.set('')" /></div>
                }
            </form>

            <section class="card" aria-labelledby="links">
                <h2 id="links" class="text-xl font-semibold mb-2">Vos liens</h2>
                @for (l of links(); track l.id) {
                    <div class="flex items-start gap-3 py-3 border-b border-surface last:border-0">
                        <span class="grow min-w-0">
                            <span class="block font-medium break-words">{{ l.nom }}</span>
                            <span class="block text-sm text-muted-color">{{ l.detail ? 'Rapports et chaque ligne' : 'Rapports' }}</span>
                            <span class="block text-sm text-muted-color">{{ l.dernier_usage ? 'Utilisé le ' + (l.dernier_usage | date: "d MMM 'à' HH:mm") : 'Créé le ' + (l.cree_le | date: 'd MMM y') + ', pas encore utilisé' }}</span>
                        </span>
                        <p-button icon="pi pi-trash" severity="danger" [text]="true" size="small" [ariaLabel]="'Supprimer ' + l.nom" (onClick)="remove(l)" />
                    </div>
                } @empty {
                    <p class="text-muted-color">Aucun lien pour le moment.</p>
                }
            </section>
        </div>
    `
})
export class External {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);

    local = ['localhost', '127.0.0.1'].includes(window.location.hostname);
    tools = [
        { value: 'powerbi', label: 'Power BI', icon: 'pi-chart-bar' },
        { value: 'excel', label: 'Excel', icon: 'pi-file-excel' },
        // Google lit les liens depuis internet : impossible avec un DataHub installé sur un PC.
        ...(this.local ? [] : [{ value: 'sheets', label: 'Google Sheets', icon: 'pi-google' }]),
        { value: 'autre', label: 'Autre logiciel', icon: 'pi-globe' }
    ];

    links = signal<ExternalLink[]>([]);
    tables = signal<BuiltTable[]>([]);
    secret = signal('');
    withDetail = signal(false);
    tool = signal('powerbi');
    chosen = signal<string | null>(null);
    copied = signal('');
    error = signal('');
    busy = signal(false);
    name = '';
    detail = signal(false);
    label = computed(() => this.tools.find((t) => t.value === this.tool())!.label);

    available = computed(() => this.tables().filter((t) => t.niveau === 'gold' || this.withDetail()));
    table = computed(() => this.available().find((t) => t.nom === this.chosen()) ?? this.available()[0]);

    steps = computed(
        () =>
            ({
                powerbi: [
                    'Dans Power BI Desktop, onglet Accueil, choisissez « Obtenir les données », puis « Requête vide ».',
                    'Ouvrez « Éditeur avancé », effacez tout, puis collez le texte ci-dessous.',
                    'Si Power BI demande un type d’accès, choisissez « Anonyme ». Cliquez ensuite sur « Fermer et appliquer ».',
                    'Plus tard, le bouton « Actualiser » relira les dernières données. Recommencez avec chaque table voulue.'
                ],
                excel: [
                    'Dans Excel, onglet Données, choisissez « Obtenir des données », « À partir d’autres sources », puis « Requête vide ».',
                    'Ouvrez « Éditeur avancé », effacez tout, puis collez le texte ci-dessous.',
                    'Si Excel demande un type d’accès, choisissez « Anonyme ». Cliquez ensuite sur « Fermer et charger ».',
                    'Plus tard, « Actualiser tout » relira les dernières données.'
                ],
                sheets: ['Ouvrez une feuille Google Sheets et cliquez sur la première case.', 'Collez la formule ci-dessous, puis validez. Google relit les données environ une fois par heure.'],
                autre: ['Dans votre logiciel, choisissez une source « Web », « URL » ou « API ».', 'Collez la première adresse pour du JSON, ou la seconde pour du CSV.']
            })[this.tool()]!
    );

    text = computed(() => {
        const t = this.table();
        if (!t) return '';
        const url = `${window.location.origin}/api/flux/${this.secret()}/${t.nom}`;
        if (this.tool() === 'sheets') return `=IMPORTDATA("${url}.csv")`;
        if (this.tool() === 'autre') return `${url}.json\n${url}.csv`;
        const quote = (s: string) => `"${s.replaceAll('"', '""')}"`;
        const types = { nombre: 'type number', date: 'type date', texte: 'type text' };
        return [
            'let',
            `    Source = Json.Document(Web.Contents(${quote(`${url}.json`)})),`,
            `    Lignes = Table.FromRecords(Source, {${t.colonnes.map((c) => quote(c.nom)).join(', ')}}),`,
            `    Types = Table.TransformColumnTypes(Lignes, {${t.colonnes.map((c) => `{${quote(c.nom)}, ${types[c.type]}}`).join(', ')}}, "en-US")`,
            'in',
            '    Types'
        ].join('\n');
    });

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const [links, tables] = await Promise.all([firstValueFrom(this.api.externalLinks()), firstValueFrom(this.api.tables())]);
            this.links.set(links);
            this.tables.set(tables);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    async create() {
        this.busy.set(true);
        this.error.set('');
        try {
            const { secret } = await firstValueFrom(this.api.addExternalLink(this.name.trim() || this.label(), this.detail()));
            this.withDetail.set(this.detail());
            this.secret.set(secret);
            this.name = '';
            await this.load();
        } catch (e) {
            this.error.set(apiError(e));
        } finally {
            this.busy.set(false);
        }
    }

    async copy(field: HTMLTextAreaElement) {
        field.select();
        try {
            await navigator.clipboard.writeText(field.value);
            this.copied.set(field.value);
        } catch {
            this.messages.add({ severity: 'info', summary: 'Texte sélectionné', detail: 'Copiez-le avec Ctrl + C.' });
        }
    }

    remove(l: ExternalLink) {
        this.confirm.confirm({
            header: 'Supprimer ce lien ?',
            message: `Les fichiers qui utilisent « ${l.nom} » garderont leurs données, mais ne pourront plus les actualiser.`,
            acceptLabel: 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(this.api.deleteExternalLink(l.id));
                    await this.load();
                } catch (e) {
                    this.error.set(apiError(e));
                }
            }
        });
    }
}
