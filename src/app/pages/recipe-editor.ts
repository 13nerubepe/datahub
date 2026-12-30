import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { InputNumberModule } from 'primeng/inputnumber';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { addColumn, cleanOrigin, emptyValue, removeColumn, targetType, toIdentifier } from '@/app/core/recipe';
import { SyncService } from '@/app/core/sync.service';
import { apiError, Origin, Preview, Recipe, RecipeColumn, Source, SourceColumn, Value, WarehouseApi } from '@/app/core/warehouse.api';
import { LevelMark } from '@/app/layout/component/level-mark';

const FIXED = '=texte';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, CheckboxModule, InputNumberModule, InputTextModule, LevelMark, MessageModule, SelectModule, TableModule],
    template: `
        <a routerLink="/traitement" class="back-link"><i class="pi pi-angle-left"></i>Toutes les tables</a>
        <div class="page-head">
            <h1 class="text-2xl font-semibold flex flex-wrap items-center gap-x-4">
                {{ nom() ?? 'Nouvelle table' }} <span class="inline-flex items-center gap-2 text-base text-muted-color font-normal"><app-level-mark [level]="gold() ? 'gold' : 'silver'" />{{ gold() ? 'Gold' : 'Silver' }}</span>
            </h1>
            @if (recipe()) {
                <p-button label="Enregistrer et construire" icon="pi pi-check" [loading]="saving() || sync.running()" (onClick)="save()" />
            }
        </div>

        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        } @else if (!recipe()) {
            <p class="text-muted-color">Chargement…</p>
        }

        @if (recipe(); as r) {
            @if (!nom()) {
                <div class="card">
                    <label for="table-name" class="block mb-2">Nom de la table</label>
                    <input pInputText id="table-name" class="w-full md:w-80" placeholder="ventes, clients, stocks…" [(ngModel)]="r.nom" (blur)="r.nom = identifier(r.nom)" />
                </div>
            }

            <div class="card">
                <h2 class="text-xl font-semibold mb-1">1. Données de départ</h2>
                <p class="text-muted-color mb-6">Reliez des tables pour compléter chaque ligne. Ajoutez une autre origine pour réunir les lignes de plusieurs sources.</p>
                @for (o of r.origines; track o; let i = $index) {
                    <section class="border border-surface rounded-border p-4 mb-4">
                        <div class="flex flex-wrap items-center gap-3">
                            <span class="font-medium">Partir de</span>
                            <p-select [options]="tables()" optionLabel="label" optionValue="value" [ngModel]="o.table" (ngModelChange)="setTable(o, $event)" [filter]="tables().length > 10" ariaLabel="Table de départ" />
                            @if (r.origines.length > 1) {
                                <p-button label="Retirer" severity="danger" [text]="true" size="small" (onClick)="r.origines.splice(i, 1)" />
                            }
                        </div>
                        @for (j of o.jointures; track j; let k = $index) {
                            <div class="flex flex-wrap items-center gap-2 mt-3">
                                <span>Relier</span>
                                <p-select [options]="joinable(o, j.table)" optionLabel="label" optionValue="value" [ngModel]="j.table" (ngModelChange)="j.table = $event; j.droite = ''; clean(o)" placeholder="Table" ariaLabel="Table à relier" />
                                <span>quand</span>
                                <p-select [options]="refs(o, k)" optionLabel="label" optionValue="value" [(ngModel)]="j.gauche" placeholder="Colonne" ariaLabel="Colonne déjà présente" />
                                <span>=</span>
                                <p-select [options]="columnNames(j.table)" [(ngModel)]="j.droite" placeholder="Colonne" emptyMessage="Choisissez la table" ariaLabel="Colonne de la table reliée" />
                                <p-button icon="pi pi-times" severity="secondary" [text]="true" ariaLabel="Retirer cette liaison" (onClick)="o.jointures.splice(k, 1); clean(o)" />
                            </div>
                        }
                        @for (f of o.filtres; track f; let k = $index) {
                            <div class="flex flex-wrap items-center gap-2 mt-3">
                                <span>Garder si</span>
                                <p-select [options]="refs(o)" optionLabel="label" optionValue="value" [(ngModel)]="f.colonne" placeholder="Colonne" ariaLabel="Colonne à filtrer" />
                                <p-select [options]="operators" optionLabel="label" optionValue="value" [(ngModel)]="f.operateur" ariaLabel="Condition" />
                                @if (f.operateur !== 'vide' && f.operateur !== 'rempli') {
                                    <input pInputText class="w-40" [(ngModel)]="f.valeur" aria-label="Valeur du filtre" />
                                }
                                <p-button icon="pi pi-times" severity="secondary" [text]="true" ariaLabel="Retirer ce filtre" (onClick)="o.filtres.splice(k, 1)" />
                            </div>
                        }
                        <div class="flex flex-wrap gap-2 mt-4">
                            <p-button label="Relier une table" icon="pi pi-link" severity="secondary" [text]="true" size="small" [disabled]="!joinable(o, '').length" (onClick)="o.jointures.push({ table: '', gauche: '', droite: '' })" />
                            <p-button label="Filtrer les lignes" icon="pi pi-filter" severity="secondary" [text]="true" size="small" (onClick)="o.filtres.push({ colonne: '', operateur: 'egal', valeur: '' })" />
                        </div>
                    </section>
                }
                <p-button label="Ajouter une origine" icon="pi pi-plus" severity="secondary" [outlined]="true" (onClick)="addOrigin(r)" />
            </div>

            <div class="card">
                <h2 class="text-xl font-semibold mb-1">2. Colonnes à garder</h2>
                <p class="text-muted-color mb-6">
                    {{
                        gold()
                            ? 'Choisissez les colonnes qui regroupent les lignes, comme le mois ou le produit, puis celles à calculer, comme la somme des montants.'
                            : 'Cochez « Sans doublon » pour n’avoir qu’une ligne par valeur, par exemple un client présent dans deux sources.'
                    }}
                </p>
                @for (c of r.colonnes; track c; let i = $index) {
                    <section class="border-b border-surface pb-4 mb-4">
                        <div class="flex flex-wrap items-center gap-3 mb-3">
                            <input pInputText class="w-52 font-medium" placeholder="Nom de la colonne" [attr.aria-label]="'Nom de la colonne ' + (i + 1)" [ngModel]="c.nom" (change)="rename(r, i, $event)" />
                            @if (gold()) {
                                <p-select [options]="aggregates" optionLabel="label" optionValue="value" [ngModel]="c.agregat" (ngModelChange)="setAggregate(r, i, $event)" [ariaLabel]="'Rôle de ' + c.nom" />
                            }
                            <p-select [options]="types" [disabled]="counts(c)" optionLabel="label" optionValue="value" [(ngModel)]="c.type" (ngModelChange)="resetOptions(r, i)" [ariaLabel]="'Type de ' + c.nom" styleClass="w-32" />
                            @if (gold() && c.type === 'date' && !c.agregat) {
                                <p-select [options]="periods" optionLabel="label" optionValue="value" [(ngModel)]="c.periode" [ariaLabel]="'Période de ' + c.nom" />
                            }
                            @if (gold()) {
                                <span class="grow"></span>
                            } @else {
                                <span class="flex items-center gap-2 grow">
                                    <p-checkbox [binary]="true" [inputId]="'key' + i" [ngModel]="r.cle.includes(c.nom)" (ngModelChange)="toggleKey(r, c.nom, $event)" [disabled]="!c.nom" />
                                    <label [for]="'key' + i">Sans doublon</label>
                                </span>
                            }
                            <p-button icon="pi pi-trash" severity="secondary" [text]="true" [ariaLabel]="'Retirer ' + c.nom" (onClick)="remove(r, i)" />
                        </div>
                        @for (o of r.origines; track o) {
                            @let v = o.valeurs[i];
                            <div class="flex flex-wrap items-center gap-2 mt-2">
                                @if (r.origines.length > 1) {
                                    <span class="w-52 text-sm text-muted-color break-all">{{ tableLabel(o.table) }}</span>
                                }
                                <p-select
                                    [options]="valueOptions(o)"
                                    optionLabel="label"
                                    optionValue="value"
                                    [ngModel]="v.constante !== null ? fixed : v.colonne"
                                    (ngModelChange)="setValue(v, $event)"
                                    [filter]="true"
                                    ariaLabel="Contenu"
                                    styleClass="w-72 max-w-full"
                                />
                                @if (v.constante !== null) {
                                    <input pInputText class="w-48" [(ngModel)]="v.constante" aria-label="Texte fixe" placeholder="Texte" />
                                } @else if (counts(c)) {
                                    <span class="text-sm text-muted-color">{{ v.colonne ? 'valeurs remplies' : 'toutes les lignes' }}</span>
                                } @else if (v.colonne && c.type === 'texte') {
                                    <p-select [options]="cleanings" optionLabel="label" optionValue="value" [(ngModel)]="v.traitement" ariaLabel="Nettoyage" />
                                } @else if (v.colonne && c.type === 'nombre') {
                                    <p-select [options]="operations" optionLabel="label" optionValue="value" [(ngModel)]="v.calcul" ariaLabel="Calcul" />
                                    @if (v.calcul) {
                                        <p-select [options]="operands(o)" optionLabel="label" optionValue="value" [(ngModel)]="v.par" ariaLabel="Par" />
                                        @if (v.par === null) {
                                            <p-inputnumber [(ngModel)]="v.par_nombre" locale="fr-FR" [maxFractionDigits]="6" inputStyleClass="w-28" ariaLabel="Nombre" />
                                        }
                                    }
                                }
                            </div>
                        }
                    </section>
                }
                <div class="flex flex-wrap gap-2">
                    <p-button label="Ajouter une colonne" icon="pi pi-plus" severity="secondary" [outlined]="true" (onClick)="add(r)" />
                    <p-button label="Prendre toutes les colonnes de départ" severity="secondary" [text]="true" (onClick)="addAll(r)" />
                </div>
            </div>

            <div class="card">
                <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                    <h2 class="text-xl font-semibold m-0">3. Aperçu</h2>
                    <p-button label="Voir l'aperçu" icon="pi pi-eye" severity="secondary" [outlined]="true" [loading]="previewing()" (onClick)="showPreview()" />
                </div>
                @if (previewError()) {
                    <p-message severity="error">{{ previewError() }}</p-message>
                } @else if (preview(); as p) {
                    @for (warning of p.avertissements; track warning) {
                        <p-message severity="warn" styleClass="mb-2">{{ warning }}</p-message>
                    }
                    <p-table [value]="p.lignes" [scrollable]="true">
                        <ng-template #header>
                            <tr>
                                @for (name of previewColumns(); track name) {
                                    <th class="whitespace-nowrap">{{ name }}</th>
                                }
                            </tr>
                        </ng-template>
                        <ng-template #body let-row>
                            <tr>
                                @for (name of previewColumns(); track name) {
                                    <td class="whitespace-nowrap max-w-60 truncate">{{ row[name] ?? '–' }}</td>
                                }
                            </tr>
                        </ng-template>
                        <ng-template #emptymessage>
                            <tr>
                                <td [attr.colspan]="previewColumns().length" class="text-muted-color">Aucune ligne ne correspond parmi les 500 premières.</td>
                            </tr>
                        </ng-template>
                    </p-table>
                    <p class="text-sm text-muted-color mt-3 mb-0">{{ gold() ? 'Calculé sur les 20 000 premières lignes au plus.' : 'Quelques lignes de chaque origine, avant suppression des doublons.' }}</p>
                } @else {
                    <p class="text-muted-color m-0">Vérifiez le résultat sur quelques lignes avant de construire la table.</p>
                }
            </div>
        }
    `
})
export class RecipeEditor implements OnInit {
    private api = inject(WarehouseApi);
    private router = inject(Router);
    private messages = inject(MessageService);
    sync = inject(SyncService);

    /** Nom lu dans l'adresse, absent pour une nouvelle table. */
    nom = input<string>();

    /** Niveau d'une nouvelle table, lu dans l'adresse (?niveau=gold). */
    niveau = input<string>();
    gold = computed(() => (this.recipe()?.niveau ?? this.niveau()) === 'gold');

    fixed = FIXED;
    aggregates = [
        { label: 'Regrouper par', value: null },
        { label: 'Somme', value: 'somme' },
        { label: 'Moyenne', value: 'moyenne' },
        { label: 'Nombre', value: 'nombre' },
        { label: 'Nombre de valeurs différentes', value: 'distinct' },
        { label: 'Minimum', value: 'minimum' },
        { label: 'Maximum', value: 'maximum' }
    ];
    periods = [
        { label: 'chaque jour', value: null },
        { label: 'par mois', value: 'mois' },
        { label: 'par trimestre', value: 'trimestre' },
        { label: 'par année', value: 'annee' }
    ];
    types = [
        { label: 'Texte', value: 'texte' },
        { label: 'Nombre', value: 'nombre' },
        { label: 'Date', value: 'date' }
    ];
    cleanings = [
        { label: 'Tel quel', value: 'aucun' },
        { label: 'EN MAJUSCULES', value: 'majuscules' },
        { label: 'en minuscules', value: 'minuscules' },
        { label: 'Code : liv-001 → LIV001', value: 'code' }
    ];
    operations = [
        { label: 'Sans calcul', value: null },
        { label: '× multiplié par', value: '*' },
        { label: '÷ divisé par', value: '/' },
        { label: '+ plus', value: '+' },
        { label: '− moins', value: '-' }
    ];
    operators = [
        { label: 'est égal à', value: 'egal' },
        { label: 'est différent de', value: 'different' },
        { label: 'contient', value: 'contient' },
        { label: 'est supérieur à', value: 'superieur' },
        { label: 'est inférieur à', value: 'inferieur' },
        { label: 'est rempli', value: 'rempli' },
        { label: 'est vide', value: 'vide' }
    ];

    /** Brouillon modifié directement par le formulaire. */
    recipe = signal<Recipe | null>(null);
    sources = signal<Source[]>([]);
    private recipes = signal<Recipe[]>([]);
    error = signal('');
    saving = signal(false);
    previewing = signal(false);
    preview = signal<Preview | null>(null);
    previewError = signal('');
    previewColumns = signal<string[]>([]);

    /** Colonnes copiées, par table « source/table ». */
    private copied = computed(() => {
        const result = new Map<string, { label: string; columns: (SourceColumn & { masked: boolean })[] }>();
        if (this.gold()) {
            for (const r of this.recipes().filter((r) => r.niveau === 'silver')) {
                result.set(`silver/${r.nom}`, { label: r.nom, columns: r.colonnes.map((c) => ({ nom: c.nom, type: c.type, cle: false, conseil: 'copier' as const, curseur: false, masked: false })) });
            }
            return result;
        }
        for (const s of this.sources()) {
            for (const choice of s.selection) {
                const known = s.tables.find((t) => t.nom === choice.nom)?.colonnes ?? [];
                const columns = choice.colonnes.map((nom) => ({ ...(known.find((c) => c.nom === nom) ?? { nom, type: 'texte', cle: false, conseil: 'copier' as const, curseur: false }), masked: choice.masquer.includes(nom) }));
                result.set(`${s.nom}/${choice.nom}`, { label: choice.nom === s.nom ? s.libelle : `${s.libelle} › ${choice.nom}`, columns });
            }
        }
        return result;
    });

    tables = computed(() => [...this.copied()].map(([value, t]) => ({ value, label: t.label })));

    async ngOnInit() {
        try {
            const [sources, recipes] = await Promise.all([firstValueFrom(this.api.sources()), firstValueFrom(this.api.recipes())]);
            this.sources.set(sources);
            this.recipes.set(recipes);
            const name = this.nom();
            if (name) {
                const found = recipes.find((r) => r.nom === name);
                if (found) this.recipe.set(found);
                else this.error.set("Cette table n'existe pas ou a été supprimée.");
            } else if (this.tables().length) {
                this.recipe.set({ nom: '', niveau: this.gold() ? 'gold' : 'silver', colonnes: [], cle: [], origines: [{ table: this.tables()[0].value, jointures: [], filtres: [], valeurs: [] }] });
            } else {
                this.error.set(this.gold() ? "Créez d'abord une table Silver : une table Gold la résume." : "Aucune donnée n'est copiée. Choisissez d'abord des tables dans la page Sources.");
            }
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    identifier = toIdentifier;
    clean = cleanOrigin;
    remove = removeColumn;
    tableLabel = (table: string) => this.copied().get(table)?.label ?? table;
    columnNames = (table: string) => (this.copied().get(table)?.columns ?? []).map((c) => c.nom);

    joinable(origin: Origin, current: string) {
        const used = new Set([origin.table, ...origin.jointures.map((j) => j.table)]);
        return this.tables().filter((t) => t.value === current || !used.has(t.value));
    }

    /** Colonnes disponibles dans une origine, avant la liaison numéro `until`. */
    refs(origin: Origin, until = origin.jointures.length) {
        const tables = [origin.table, ...origin.jointures.slice(0, until).map((j) => j.table)].filter(Boolean);
        return tables.flatMap((t) => this.columnNames(t).map((c) => ({ value: `${t}/${c}` as string | null, label: `${t.split('/')[1]}.${c}` })));
    }

    valueOptions = (o: Origin) => [{ value: null as string | null, label: '(aucune colonne)' }, { value: FIXED, label: 'Texte fixe' }, ...this.refs(o)];
    operands = (o: Origin) => [{ value: null as string | null, label: 'un nombre' }, ...this.refs(o)];

    setValue(v: Value, choice: string | null) {
        Object.assign(v, emptyValue(choice === FIXED ? null : choice), choice === FIXED ? { constante: '' } : {});
    }

    setTable(origin: Origin, table: string) {
        origin.table = table;
        cleanOrigin(origin);
    }

    addOrigin(r: Recipe) {
        const used = new Set(r.origines.map((o) => o.table));
        const table = (this.tables().find((t) => !used.has(t.value)) ?? this.tables()[0]).value;
        r.origines.push({ table, jointures: [], filtres: [], valeurs: r.colonnes.map(() => emptyValue()) });
    }

    add = (r: Recipe) => addColumn(r, '', 'texte', []);

    addAll(r: Recipe) {
        const origin = r.origines[0];
        for (const c of this.copied().get(origin.table)?.columns ?? []) {
            const ref = `${origin.table}/${c.nom}`;
            if (origin.valeurs.some((v) => v.colonne === ref)) continue;
            addColumn(r, this.freeName(r, toIdentifier(c.nom) || 'colonne'), targetType(c, c.masked), [emptyValue(ref)]);
        }
    }

    private freeName(r: Recipe, name: string): string {
        let candidate = name;
        for (let n = 2; r.colonnes.some((c) => c.nom === candidate); n++) candidate = `${name}_${n}`;
        return candidate;
    }

    rename(r: Recipe, index: number, event: Event) {
        const field = event.target as HTMLInputElement;
        const old = r.colonnes[index].nom;
        const name = toIdentifier(field.value);
        r.colonnes[index].nom = name;
        field.value = name;
        r.cle = r.cle.map((c) => (c === old ? name : c));
    }

    toggleKey(r: Recipe, name: string, on: boolean) {
        r.cle = on ? [...r.cle, name] : r.cle.filter((c) => c !== name);
    }

    counts = (c: RecipeColumn) => c.agregat === 'nombre' || c.agregat === 'distinct';

    setAggregate(r: Recipe, index: number, aggregate: string | null) {
        const column = r.colonnes[index];
        column.agregat = aggregate;
        column.periode = null;
        if (aggregate && aggregate !== 'minimum' && aggregate !== 'maximum') column.type = 'nombre';
        this.resetOptions(r, index);
    }

    resetOptions(r: Recipe, index: number) {
        if (r.colonnes[index].type !== 'date') r.colonnes[index].periode = null;
        for (const o of r.origines) Object.assign(o.valeurs[index], { traitement: 'aucun', calcul: null, par: null, par_nombre: null });
    }

    private problem(r: Recipe): string {
        if (!r.nom) return 'Donnez un nom à la table.';
        if (!r.colonnes.length) return 'Ajoutez au moins une colonne.';
        if (r.colonnes.some((c, i) => c.agregat && c.agregat !== 'nombre' && r.origines.every((o) => !o.valeurs[i].colonne))) return 'Choisissez la colonne à calculer.';
        if (r.colonnes.some((c) => !c.nom)) return 'Donnez un nom à chaque colonne.';
        if (r.origines.some((o) => o.jointures.some((j) => !j.table || !j.gauche || !j.droite))) return 'Complétez ou retirez les tables reliées.';
        if (r.origines.some((o) => o.filtres.some((f) => !f.colonne))) return 'Choisissez la colonne de chaque filtre.';
        return '';
    }

    async showPreview() {
        const r = this.recipe()!;
        this.preview.set(null);
        const problem = this.problem({ ...r, nom: r.nom || 'apercu' });
        this.previewError.set(problem);
        if (problem) return;
        this.previewing.set(true);
        try {
            this.previewColumns.set(r.colonnes.map((c) => c.nom));
            this.preview.set(await firstValueFrom(this.api.preview({ ...r, nom: r.nom || 'apercu' })));
        } catch (e) {
            this.previewError.set(apiError(e));
        } finally {
            this.previewing.set(false);
        }
    }

    async save() {
        const r = this.recipe()!;
        const problem = this.problem(r);
        if (problem) {
            this.messages.add({ severity: 'warn', summary: 'Table incomplète', detail: problem });
            return;
        }
        this.saving.set(true);
        try {
            await firstValueFrom(this.api.saveRecipe(r, !this.nom()));
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Table non enregistrée', detail: apiError(e), life: 10000 });
            return;
        } finally {
            this.saving.set(false);
        }
        const result = await this.sync.run('construction');
        if (result?.statut === 'reussie') await this.router.navigate(['/entrepot'], { queryParams: { table: r.nom } });
        else if (!this.nom()) await this.router.navigate(['/traitement', r.nom], { replaceUrl: true });
    }
}
