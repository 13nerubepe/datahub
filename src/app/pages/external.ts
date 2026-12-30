import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TextareaModule } from 'primeng/textarea';
import { apiError, BuiltTable, ExternalLink, WarehouseApi } from '@/app/core/warehouse.api';

/** Liens de lecture pour Power BI, Excel ou Google Sheets : les données s'y actualisent sans nouvel export. */
@Component({
    imports: [FormsModule, ButtonModule, CheckboxModule, InputTextModule, MessageModule, SelectModule, TextareaModule, DatePipe],
    template: `
        <div class="page-head"><h1 class="text-2xl font-semibold">Power BI et autres logiciels</h1></div>
        <p class="page-intro">Créez un lien de lecture, puis collez-le dans votre logiciel. Il lira toujours les dernières données de votre espace, sans pouvoir rien modifier.</p>
        @if (error()) {
            <p-message severity="error" styleClass="mb-5">{{ error() }}</p-message>
        }

        <form class="card" (ngSubmit)="create()">
            <h2 class="text-xl font-semibold mb-4">1. Créer un lien</h2>
            <div class="flex flex-wrap items-end gap-3">
                <div class="field grow max-w-sm">
                    <label for="name">Pour quoi, ou pour qui ?</label>
                    <input pInputText id="name" name="name" maxlength="60" placeholder="Par exemple Power BI de la direction" [(ngModel)]="name" />
                </div>
                <p-button type="submit" label="Créer le lien" [loading]="busy()" [disabled]="!name.trim()" />
            </div>
            <div class="flex items-start gap-3 mt-4">
                <p-checkbox [binary]="true" inputId="detail" name="detail" [(ngModel)]="detail" />
                <label for="detail">Donner aussi les données détaillées (Silver)<span class="block text-sm text-muted-color">Sans cette case, le lien ne montre que les rapports résumés (Gold).</span></label>
            </div>
            <p class="text-sm text-muted-color mt-4">Toute personne qui a ce lien peut lire ces données. Donnez-le comme un mot de passe, et supprimez-le quand il ne sert plus.</p>
        </form>

        @if (secret()) {
            <div class="card">
                <h2 class="text-xl font-semibold mb-1">2. L'utiliser</h2>
                <p class="text-muted-color mb-5">Copiez ce qu'il vous faut maintenant : pour votre sécurité, ce lien ne sera plus affiché ensuite.</p>
                @if (available().length) {
                    <div class="flex flex-wrap gap-4 mb-6">
                        <div class="field">
                            <label for="tool">Logiciel</label>
                            <p-select inputId="tool" [options]="tools" optionLabel="label" optionValue="value" [ngModel]="tool()" (ngModelChange)="tool.set($event)" styleClass="w-64" />
                        </div>
                        <div class="field">
                            <label for="table">Table</label>
                            <p-select inputId="table" [options]="available()" optionLabel="nom" optionValue="nom" [ngModel]="table().nom" (ngModelChange)="chosen.set($event)" styleClass="w-72 max-w-full" />
                        </div>
                    </div>
                    <ol class="steps">
                        @for (s of steps(); track $index) {
                            <li class="pb-1">{{ s }}</li>
                        }
                    </ol>
                    <textarea pTextarea readonly rows="6" class="w-full mt-5 font-mono text-sm" aria-label="Texte à copier" [value]="text()" #field (focus)="field.select()"></textarea>
                    <p-button [label]="copied() === text() ? 'Copié' : 'Copier'" [icon]="copied() === text() ? 'pi pi-check' : 'pi pi-copy'" styleClass="mt-3" (onClick)="copy(field)" />
                    @if (local) {
                        <p class="text-sm text-muted-color mt-4">DataHub est installé sur cet ordinateur : le lien marche seulement ici, et quand DataHub est ouvert.</p>
                    }
                } @else {
                    <p>Aucune table n'est encore construite. Préparez d'abord vos rapports.</p>
                }
            </div>
        }

        <div class="card">
            <h2 class="text-xl font-semibold mb-2">Liens existants</h2>
            @for (l of links(); track l.id) {
                <div class="flex flex-wrap items-center gap-3 py-3 border-b border-surface last:border-0">
                    <span class="grow min-w-48">
                        <span class="block font-medium">{{ l.nom }}</span>
                        <span class="flex flex-wrap gap-x-5 text-sm text-muted-color">
                            <span>{{ l.detail ? 'Rapports et données détaillées' : 'Rapports seulement' }}</span>
                            <span>Créé le {{ l.cree_le | date: 'd MMM y' }}</span>
                            <span>{{ l.dernier_usage ? 'Utilisé le ' + (l.dernier_usage | date: "d MMM 'à' HH:mm") : 'Pas encore utilisé' }}</span>
                        </span>
                    </span>
                    <p-button label="Supprimer" severity="danger" [text]="true" size="small" (onClick)="remove(l)" />
                </div>
            } @empty {
                <p class="text-muted-color">Aucun lien pour le moment.</p>
            }
        </div>
    `
})
export class External {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);

    local = ['localhost', '127.0.0.1'].includes(window.location.hostname);
    tools = [
        { value: 'powerbi', label: 'Power BI Desktop' },
        { value: 'excel', label: 'Excel (données actualisables)' },
        // Google lit les liens depuis internet : impossible avec un DataHub installé sur un PC.
        ...(this.local ? [] : [{ value: 'sheets', label: 'Google Sheets' }]),
        { value: 'autre', label: 'Autre logiciel' }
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
    detail = false;

    available = computed(() => this.tables().filter((t) => t.niveau === 'gold' || this.withDetail()));
    table = computed(() => this.available().find((t) => t.nom === this.chosen()) ?? this.available()[0]);

    steps = computed(
        () =>
            ({
                powerbi: [
                    'Dans Power BI Desktop, onglet Accueil, choisissez « Obtenir les données », puis « Requête vide ».',
                    'Ouvrez « Éditeur avancé », effacez tout, puis collez le texte ci-dessous.',
                    'Si Power BI demande un type d’accès, choisissez « Anonyme ». Cliquez ensuite sur « Fermer et appliquer ».',
                    'Plus tard, le bouton « Actualiser » relira les dernières données. Recommencez avec chaque table voulue.'
                ],
                excel: [
                    'Dans Excel, onglet Données, choisissez « Obtenir des données », « À partir d’autres sources », puis « Requête vide ».',
                    'Ouvrez « Éditeur avancé », effacez tout, puis collez le texte ci-dessous.',
                    'Si Excel demande un type d’accès, choisissez « Anonyme ». Cliquez ensuite sur « Fermer et charger ».',
                    'Plus tard, « Actualiser tout » relira les dernières données.'
                ],
                sheets: ['Ouvrez une feuille Google Sheets et cliquez sur la première case.', 'Collez la formule ci-dessous, puis validez. Google relit les données environ une fois par heure.'],
                autre: ['Dans votre logiciel, choisissez une source « Web », « URL » ou « API ».', 'Collez la première adresse pour du JSON, ou la seconde pour du CSV.']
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
            const { secret } = await firstValueFrom(this.api.addExternalLink(this.name, this.detail));
            this.withDetail.set(this.detail);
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
            message: `Les fichiers qui utilisent « ${l.nom} » garderont leurs données, mais ne pourront plus les actualiser.`,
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
