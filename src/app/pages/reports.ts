import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { SyncService } from '@/app/core/sync.service';
import { apiError, Model, ModelOrigin, Models, Preview, WarehouseApi } from '@/app/core/warehouse.api';

const FIXED = '\u0000fixe';

interface Draft {
    table: string | null;
    /** Pour chaque champ : colonne choisie, texte fixe, ou rien. */
    fields: Record<string, { choice: string | null; text: string }>;
}

/** L'utilisateur indique où se trouve chaque information de son métier. DataHub construit les rapports. */
@Component({
    imports: [FormsModule, RouterLink, ButtonModule, InputTextModule, MessageModule, SelectModule],
    template: `
        <div class="page-head"><h1 class="text-2xl font-semibold">Mes rapports</h1></div>
        @if (models(); as m) {
            <p class="page-intro">Rapports préparés pour votre activité : {{ m.secteur }}. Pour chaque sujet, indiquez la table où se trouvent les informations.</p>
        }

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        }
        @if (models() && !models()!.tables.length) {
            <div class="card">
                <p class="mb-5">Aucune donnée n'est encore copiée. Commencez par envoyer un fichier ou connecter une base.</p>
                <div class="flex flex-wrap gap-2">
                    <a pButton routerLink="/sources/fichiers"><i class="pi pi-upload"></i> Envoyer un fichier</a>
                    <a pButton severity="secondary" [outlined]="true" routerLink="/sources/ajouter">Connecter une base</a>
                </div>
            </div>
        }

        @for (f of models()?.fiches; track f.id) {
            <div class="card">
                <div class="flex flex-wrap items-start justify-between gap-3">
                    <div>
                        <h2 class="text-xl font-semibold">{{ f.titre }}</h2>
                        <p class="text-muted-color">{{ f.aide }}</p>
                    </div>
                    @if (open() !== f.id && models()!.tables.length) {
                        <p-button [label]="f.origines ? 'Modifier' : 'Préparer'" [severity]="f.origines ? 'secondary' : 'primary'" [outlined]="!!f.origines" (onClick)="edit(f)" />
                    }
                </div>

                @if (open() !== f.id) {
                    <p class="mt-3 text-sm" [class.text-muted-color]="!f.origines">
                        @if (f.origines) {
                            <i class="pi pi-check-circle text-primary mr-1"></i>Rapports créés à partir de {{ sources(f) }}
                        } @else {
                            {{ f.rapports.join(', ') }}
                        }
                    </p>
                } @else {
                    @for (d of drafts(); track $index; let i = $index) {
                        <div class="border border-surface rounded-border p-4 mt-5">
                            <div class="flex flex-wrap items-end gap-3">
                                <div class="field grow min-w-60">
                                    <label [for]="'table' + i">{{ i ? 'Et aussi dans' : 'Où se trouvent ces informations ?' }}</label>
                                    <p-select
                                        [inputId]="'table' + i"
                                        [options]="models()!.tables"
                                        optionLabel="libelle"
                                        optionValue="table"
                                        [filter]="models()!.tables.length > 8"
                                        placeholder="Choisissez une table ou un fichier"
                                        appendTo="body"
                                        [ngModel]="d.table"
                                        (ngModelChange)="recognise(f, d, $event)"
                                    />
                                </div>
                                @if (drafts().length > 1) {
                                    <p-button label="Retirer" severity="danger" [text]="true" (onClick)="drop(i)" />
                                }
                            </div>
                            @if (d.table) {
                                <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-x-6 gap-y-4 mt-5">
                                    @for (c of f.champs; track c.nom) {
                                        <div class="field">
                                            <label [for]="c.nom + i">{{ c.libelle }}{{ c.obligatoire ? '' : ' (facultatif)' }}</label>
                                            <p-select
                                                [inputId]="c.nom + i"
                                                [options]="choices(d, c.type)"
                                                optionLabel="label"
                                                optionValue="value"
                                                [placeholder]="c.obligatoire ? 'À indiquer' : 'Je ne l’ai pas'"
                                                [showClear]="!c.obligatoire"
                                                appendTo="body"
                                                [(ngModel)]="d.fields[c.nom].choice"
                                                (ngModelChange)="preview.set(null)"
                                            />
                                            @if (d.fields[c.nom].choice === fixed) {
                                                <input pInputText maxlength="100" [placeholder]="'Par exemple Agence Douala'" [attr.aria-label]="c.libelle + ', texte fixe'" [(ngModel)]="d.fields[c.nom].text" (ngModelChange)="preview.set(null)" />
                                            }
                                        </div>
                                    }
                                </div>
                            }
                        </div>
                    }
                    @if (models()!.tables.length > drafts().length) {
                        <p-button label="Ajouter un autre fichier au même sujet" icon="pi pi-plus" severity="secondary" [text]="true" size="small" styleClass="mt-3" (onClick)="more(f)" />
                    }

                    @if (preview(); as p) {
                        <div class="overflow-x-auto mt-5">
                            <table class="plain">
                                <thead>
                                    <tr>
                                        @for (c of columns(f, p); track c.nom) {
                                            <th [class.text-right]="c.type === 'nombre'">{{ c.libelle }}</th>
                                        }
                                    </tr>
                                </thead>
                                <tbody>
                                    @for (row of p.lignes; track $index) {
                                        <tr>
                                            @for (c of columns(f, p); track c.nom) {
                                                <td [class.text-right]="c.type === 'nombre'">{{ row[c.nom] ?? '–' }}</td>
                                            }
                                        </tr>
                                    }
                                </tbody>
                            </table>
                        </div>
                        @for (w of p.avertissements; track w) {
                            <p-message severity="warn" styleClass="mt-3">{{ w }}</p-message>
                        }
                    }
                    @if (problem()) {
                        <p-message severity="error" styleClass="mt-5">{{ problem() }}</p-message>
                    }
                    <div class="flex flex-wrap gap-2 mt-6">
                        <p-button label="Créer les rapports" icon="pi pi-check" [loading]="busy()" [disabled]="!drafts()[0]?.table" (onClick)="save(f)" />
                        <p-button label="Vérifier quelques lignes" severity="secondary" [outlined]="true" [disabled]="!drafts()[0]?.table || busy()" (onClick)="check(f)" />
                        <p-button label="Annuler" severity="secondary" [text]="true" (onClick)="open.set(null)" />
                        @if (f.origines) {
                            <p-button label="Supprimer ces rapports" severity="danger" [text]="true" (onClick)="remove(f)" />
                        }
                    </div>
                }
            </div>
        }
        @if (models()) {
            <p class="text-muted-color">
                Il vous faut un autre rapport ? Créez-le vous-même dans <a routerLink="/traitement" class="text-primary hover:underline">Traitement</a>, ou demandez-le à
                <a routerLink="/assistant" class="text-primary hover:underline">l'assistant IA</a>.
            </p>
        }
    `
})
export class Reports {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);
    private router = inject(Router);
    private sync = inject(SyncService);

    fixed = FIXED;
    models = signal<Models | null>(null);
    open = signal<string | null>(null);
    drafts = signal<Draft[]>([]);
    preview = signal<Preview | null>(null);
    error = signal('');
    problem = signal('');
    busy = signal(false);

    constructor() {
        this.load();
    }

    private async load() {
        try {
            this.models.set(await firstValueFrom(this.api.models()));
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    private name = (table: string) => this.models()!.tables.find((t) => t.table === table)?.libelle ?? table;
    sources = (f: Model) => f.origines!.map((o) => this.name(o.table)).join(', ');
    columns = (f: Model, p: Preview) => f.champs.filter((c) => p.lignes[0] && c.nom in p.lignes[0]);

    choices(d: Draft, type: string) {
        const columns = (this.models()!.tables.find((t) => t.table === d.table)?.colonnes ?? []).map((c) => ({ label: c, value: c }));
        return type === 'texte' ? [...columns, { label: 'Écrire un texte fixe…', value: FIXED }] : columns;
    }

    private blank = (f: Model): Draft => ({ table: null, fields: Object.fromEntries(f.champs.map((c) => [c.nom, { choice: null, text: '' }])) });

    edit(f: Model) {
        this.problem.set('');
        this.preview.set(null);
        this.drafts.set(
            f.origines?.map((o) => {
                const draft = { ...this.blank(f), table: o.table };
                for (const [name, content] of Object.entries(o.champs)) if (draft.fields[name]) draft.fields[name] = { choice: content.constante ? FIXED : content.colonne, text: content.constante ?? '' };
                return draft;
            }) ?? [this.blank(f)]
        );
        this.open.set(f.id);
        // Une seule table copiée : inutile de la faire choisir.
        if (!f.origines && this.models()!.tables.length === 1) this.recognise(f, this.drafts()[0], this.models()!.tables[0].table);
    }

    more = (f: Model) => this.drafts.update((all) => [...all, this.blank(f)]);

    drop(index: number) {
        this.drafts.update((all) => all.filter((_, i) => i !== index));
        this.preview.set(null);
    }

    async recognise(f: Model, d: Draft, table: string) {
        d.table = table;
        d.fields = this.blank(f).fields;
        this.preview.set(null);
        this.problem.set('');
        try {
            const found = await firstValueFrom(this.api.recognise(f.id, table));
            for (const [name, column] of Object.entries(found)) d.fields[name].choice = column;
        } catch (e) {
            this.problem.set(apiError(e));
        }
        this.drafts.update((all) => [...all]);
    }

    private origins = (): ModelOrigin[] =>
        this.drafts()
            .filter((d) => d.table)
            .map((d) => ({
                table: d.table!,
                champs: Object.fromEntries(
                    Object.entries(d.fields)
                        .filter(([, v]) => v.choice)
                        .map(([name, v]) => [name, v.choice === FIXED ? { colonne: null, constante: v.text } : { colonne: v.choice, constante: null }])
                )
            }));

    async check(f: Model) {
        this.problem.set('');
        try {
            this.preview.set(await firstValueFrom(this.api.previewModel(f.id, this.origins())));
        } catch (e) {
            this.problem.set(apiError(e));
        }
    }

    async save(f: Model) {
        this.problem.set('');
        this.busy.set(true);
        try {
            await firstValueFrom(this.api.saveModel(f.id, this.origins()));
            const done = await this.sync.run('construction');
            if (done?.statut === 'reussie') await this.router.navigate(['/']);
            else await this.load();
        } catch (e) {
            this.problem.set(apiError(e));
        } finally {
            this.busy.set(false);
        }
    }

    remove(f: Model) {
        this.confirm.confirm({
            header: 'Supprimer ces rapports ?',
            message: `Les rapports « ${f.titre} » disparaîtront de votre page. Vos données copiées sont gardées.`,
            acceptLabel: 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(this.api.deleteModel(f.id));
                    this.open.set(null);
                    await this.load();
                } catch (e) {
                    this.messages.add({ severity: 'error', summary: 'Suppression impossible', detail: apiError(e), life: 8000 });
                }
            }
        });
    }
}
