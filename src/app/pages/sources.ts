import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { ScheduleButton } from './schedule-button';
import { SourceRemoval } from '@/app/core/source-removal.service';
import { SyncService } from '@/app/core/sync.service';
import { apiError, Protection, Source, SourceTable, Sync, TableChoice, WarehouseApi } from '@/app/core/warehouse.api';

interface TableDraft {
    table: SourceTable;
    chosen: boolean;
    open: boolean;
    modes: Record<string, Protection>;
    cursor: string | null;
}

interface SourceDraft {
    source: Source;
    tables: TableDraft[];
}

const STATUS = {
    en_cours: { label: 'En cours', severity: 'info' },
    reussie: { label: 'Réussie', severity: 'success' },
    echouee: { label: 'Échouée', severity: 'danger' },
    interrompue: { label: 'Interrompue', severity: 'warn' }
} as const;

const MODES = { complet: 'Copie complète', nouveautes: 'Nouveautés', construction: 'Construction des tables' };

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, CheckboxModule, MessageModule, ScheduleButton, SelectModule, TableModule, TagModule, DatePipe, DecimalPipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Sources</h1>
            <div class="flex flex-wrap gap-2">
                <app-schedule-button />
                <a pButton severity="secondary" [outlined]="true" routerLink="/sources/fichiers"><i class="pi pi-upload"></i> Envoyer des fichiers</a>
                <a pButton severity="secondary" [outlined]="true" routerLink="/sources/ajouter"><i class="pi pi-plus"></i> Ajouter une source</a>
                <p-button label="Enregistrer et copier" icon="pi pi-sync" [loading]="saving() || sync.running()" [disabled]="!drafts().length" (onClick)="save()" />
            </div>
        </div>
        <p class="page-intro">Cochez les tables à copier, puis choisissez leurs colonnes. Ces copies forment le niveau Bronze. Les sources ne sont jamais modifiées.</p>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Lecture des sources…</p>
        }

        @if (loaded() && !drafts().length) {
            <div class="card"><p>Aucune source pour le moment. Envoyez un fichier Excel ou CSV, ou ajoutez la base de données de votre logiciel.</p></div>
        }

        @if (drafts().length) {
            <div class="flex justify-end gap-6 mb-3">
                <button type="button" class="text-primary hover:underline cursor-pointer" title="Pour voir une table ajoutée à l'instant dans une source" (click)="load(true)">Actualiser la liste</button>
                @if (drafts().length > 1) {
                    <button type="button" class="text-primary hover:underline cursor-pointer" (click)="toggleAll()">{{ allOpen() ? 'Tout réduire' : 'Tout ouvrir' }}</button>
                }
            </div>
        }

        @for (d of drafts(); track d.source.nom) {
            <div class="card" [id]="d.source.nom">
                <div class="flex flex-wrap items-center justify-between gap-3">
                    <h2 class="text-xl font-semibold m-0 grow min-w-0">
                        <button type="button" class="source-toggle" [attr.aria-expanded]="isOpen(d)" [attr.aria-controls]="'tables-' + d.source.nom" (click)="toggle(d)">
                            <i class="pi pi-chevron-right" aria-hidden="true"></i>
                            <span class="min-w-0 break-words">{{ d.source.libelle }}</span>
                            <span class="text-base font-normal text-muted-color">{{ overview(d) }}</span>
                        </button>
                    </h2>
                    <div class="flex flex-wrap">
                        @if (d.source.type === 'envoi') {
                            <a pButton severity="secondary" [text]="true" size="small" routerLink="/sources/fichiers">Gérer les fichiers</a>
                        } @else {
                            @if (d.source.modifiable) {
                                <a pButton severity="secondary" [text]="true" size="small" [routerLink]="['/sources/modifier', d.source.nom]">Modifier la connexion</a>
                            }
                            <p-button label="Supprimer" icon="pi pi-trash" severity="danger" [text]="true" size="small" [ariaLabel]="'Supprimer ' + d.source.libelle" [disabled]="sync.running()" (onClick)="remove(d.source)" />
                        }
                    </div>
                </div>
                @for (note of d.source.remarques; track note) {
                    <p-message severity="warn" styleClass="mb-2">{{ note }}</p-message>
                }
                @if (d.source.erreur) {
                    <p-message severity="error">{{ d.source.erreur }}</p-message>
                }
                <div [id]="'tables-' + d.source.nom" [hidden]="!isOpen(d)" class="pt-3">
                    @for (t of d.tables; track t.table.nom) {
                        <div class="border-b border-surface last:border-0 py-3">
                            <div class="flex items-center gap-3">
                                <p-checkbox [binary]="true" [inputId]="d.source.nom + t.table.nom" [(ngModel)]="t.chosen" (onChange)="t.open = t.chosen" />
                                <label [for]="d.source.nom + t.table.nom" class="font-medium grow cursor-pointer break-all">{{ t.table.nom }}</label>
                                <span class="text-sm text-muted-color whitespace-nowrap">{{ summary(t) }}</span>
                                <p-button [icon]="t.open ? 'pi pi-chevron-up' : 'pi pi-chevron-down'" severity="secondary" [text]="true" [ariaLabel]="'Colonnes de ' + t.table.nom" (onClick)="t.open = !t.open" />
                            </div>
                            @if (t.open) {
                                <div class="md:pl-9 pt-3">
                                    <div class="grid grid-cols-1 xl:grid-cols-2 gap-x-8">
                                        @for (c of t.table.colonnes; track c.nom) {
                                            <div class="flex items-center gap-3 py-1">
                                                <span class="grow min-w-0 break-all"
                                                    >{{ c.nom }} <span class="text-sm text-muted-color">{{ c.type }}{{ c.cle ? ', clé' : '' }}</span></span
                                                >
                                                <p-select [options]="protections" optionLabel="label" optionValue="value" [(ngModel)]="t.modes[c.nom]" [disabled]="!t.chosen" size="small" styleClass="w-44" [ariaLabel]="'Traitement de ' + c.nom" />
                                            </div>
                                        }
                                    </div>
                                    @if (t.chosen && cursors(t).length > 1) {
                                        <div class="flex flex-wrap items-center gap-3 mt-4">
                                            <span>Mise à jour</span>
                                            <p-select [options]="cursors(t)" optionLabel="label" optionValue="value" [(ngModel)]="t.cursor" size="small" ariaLabel="Mise à jour" />
                                        </div>
                                        @if (t.cursor) {
                                            <p class="text-sm text-muted-color mt-2 mb-0">Cette colonne doit augmenter à chaque ajout ou modification. Un simple identifiant ne repère que les ajouts.</p>
                                        }
                                    }
                                </div>
                            }
                        </div>
                    } @empty {
                        @if (!d.source.erreur) {
                            <p class="text-muted-color m-0">Cette source ne contient aucune table.</p>
                        }
                    }
                </div>
            </div>
        }

        @if (loaded()) {
            @if (hidden().length) {
                <p class="text-muted-color mb-6">Supprimées de cette liste : {{ hidden().join(', ') }}. <button type="button" class="text-primary hover:underline cursor-pointer" (click)="restore()">Les remettre</button></p>
            }
            <div class="card">
                <div class="flex flex-wrap items-center justify-between gap-3 mb-1">
                    <h2 class="text-xl font-semibold m-0">Historique</h2>
                    <p-button label="Tout recopier" severity="secondary" [outlined]="true" [disabled]="sync.running()" (onClick)="sync.run('complet')" />
                </div>
                <p class="text-muted-color mb-4">« Tout recopier » relit toutes les lignes et prend en compte celles qui ont été supprimées dans les sources.</p>
                <p-table [value]="sync.history()" [paginator]="sync.history().length > 5" [rows]="5" [tableStyle]="{ 'min-width': '42rem' }">
                    <ng-template #header>
                        <tr>
                            <th>Début</th>
                            <th>Statut</th>
                            <th>Type</th>
                            <th>Durée</th>
                            <th>Lignes lues</th>
                        </tr>
                    </ng-template>
                    <ng-template #body let-s>
                        <tr>
                            <td class="whitespace-nowrap">{{ s.debut | date: 'd MMM y, HH:mm' }}</td>
                            <td>
                                <p-tag [severity]="status(s).severity" [value]="status(s).label" />
                                @for (note of notes(s); track $index) {
                                    <div class="text-sm mt-2">{{ note }}</div>
                                }
                            </td>
                            <td>{{ mode(s) }}</td>
                            <td class="tabular-nums whitespace-nowrap">{{ duration(s) }}</td>
                            <td class="tabular-nums">{{ s.statut === 'reussie' && s.mode !== 'construction' ? (lines(s) | number) : '–' }}</td>
                        </tr>
                    </ng-template>
                    <ng-template #emptymessage>
                        <tr>
                            <td colspan="5" class="text-muted-color">Aucune copie pour le moment.</td>
                        </tr>
                    </ng-template>
                </p-table>
                @if (sync.history().length) {
                    <a pButton routerLink="/traitement" class="mt-4">Passer au traitement</a>
                }
            </div>
        }
    `
})
export class Sources {
    private api = inject(WarehouseApi);
    private messages = inject(MessageService);
    private route = inject(ActivatedRoute);
    private removal = inject(SourceRemoval);
    sync = inject(SyncService);

    protections = [
        { label: 'Copier', value: 'copier' },
        { label: 'Pseudonymiser', value: 'masquer' },
        { label: 'Ne pas copier', value: 'ignorer' }
    ];

    drafts = signal<SourceDraft[]>([]);
    loaded = signal(false);
    saving = signal(false);
    private opened = signal<Record<string, boolean>>({});
    /** Sources fournies avec DataHub que la structure a supprimées. */
    hidden = signal<string[]>([]);
    error = signal('');

    constructor() {
        this.load();
    }

    async load(refresh = false) {
        try {
            const sources = await firstValueFrom(this.api.sources(refresh));
            this.drafts.set(
                sources.map((source) => ({
                    source,
                    tables: source.tables.map((table) =>
                        this.draft(
                            table,
                            source.selection.find((s) => s.nom === table.nom)
                        )
                    )
                }))
            );
            this.hidden.set(await firstValueFrom(this.api.hiddenSources()));
            await this.sync.refresh();
            this.loaded.set(true);
            // Après l'ajout d'une source, on se place directement sur elle.
            const target = this.route.snapshot.fragment;
            if (target && !refresh && sources.some((s) => s.nom === target)) this.opened.update((o) => ({ ...o, [target]: true }));
            if (target && !refresh) setTimeout(() => document.getElementById(target)?.scrollIntoView({ block: 'center' }));
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    /** Une source seule est ouverte d'office ; à plusieurs, chacune tient sur une ligne. */
    isOpen = (d: SourceDraft) => this.opened()[d.source.nom] ?? this.drafts().length === 1;
    allOpen = () => this.drafts().every(this.isOpen);
    toggle = (d: SourceDraft) => this.opened.update((o) => ({ ...o, [d.source.nom]: !this.isOpen(d) }));

    toggleAll() {
        const open = !this.allOpen();
        this.opened.set(Object.fromEntries(this.drafts().map((d) => [d.source.nom, open])));
    }

    overview(d: SourceDraft): string {
        const total = d.tables.length;
        if (d.source.erreur || !total) return '';
        const chosen = d.tables.filter((t) => t.chosen).length;
        return chosen ? `${chosen} sur ${total} ${total > 1 ? 'tables' : 'table'} à copier` : `${total} ${total > 1 ? 'tables' : 'table'}, rien à copier`;
    }

    remove = (source: Source) => this.removal.remove(source.nom, source.libelle, () => this.load(true));

    async restore() {
        try {
            await firstValueFrom(this.api.restoreSources());
            await this.load(true);
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Sources non remises', detail: apiError(e), life: 9000 });
        }
    }

    private draft(table: SourceTable, choice?: TableChoice): TableDraft {
        const modes = Object.fromEntries(table.colonnes.map((c) => [c.nom, !choice ? c.conseil : choice.masquer.includes(c.nom) ? 'masquer' : choice.colonnes.includes(c.nom) ? 'copier' : 'ignorer'])) as Record<string, Protection>;
        return { table, chosen: !!choice, open: false, modes, cursor: choice?.curseur ?? null };
    }

    summary(t: TableDraft): string {
        const kept = Object.values(t.modes).filter((m) => m !== 'ignorer').length;
        const total = t.table.colonnes.length;
        const label = `${total} ${total > 1 ? 'colonnes' : 'colonne'}`;
        return t.chosen ? `${kept} sur ${label}` : label;
    }

    cursors(t: TableDraft) {
        const available = t.table.colonnes.some((c) => c.cle) ? t.table.colonnes.filter((c) => c.curseur) : [];
        return [{ label: 'Recopier toute la table', value: null as string | null }, ...available.map((c) => ({ label: `Nouveautés, d'après ${c.nom}`, value: c.nom }))];
    }

    async save() {
        this.saving.set(true);
        try {
            for (const d of this.drafts()) {
                if (d.source.erreur) continue;
                const tables = d.tables
                    .filter((t) => t.chosen)
                    .map((t) => ({
                        nom: t.table.nom,
                        colonnes: t.table.colonnes.map((c) => c.nom).filter((c) => t.modes[c] !== 'ignorer'),
                        masquer: t.table.colonnes.map((c) => c.nom).filter((c) => t.modes[c] === 'masquer'),
                        curseur: t.cursor
                    }));
                await firstValueFrom(this.api.saveSelection(d.source.nom, tables));
            }
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Choix non enregistré', detail: apiError(e), life: 10000 });
            return;
        } finally {
            this.saving.set(false);
        }
        await this.sync.run('nouveautes');
    }

    status = (s: Sync) => STATUS[s.statut];
    mode = (s: Sync) => MODES[s.mode];
    lines = (s: Sync) => Object.values(s.detail.lignes).reduce((total, tables) => total + Object.values(tables).reduce((a, b) => a + b, 0), 0);
    notes = (s: Sync) => [...(s.message ? [s.message] : []), ...Object.entries(s.detail.tables).flatMap(([name, t]) => t.avertissements.map((w) => `${name}, ${w}`))];

    duration(s: Sync): string {
        if (!s.fin) return '–';
        const seconds = (Date.parse(s.fin) - Date.parse(s.debut)) / 1000;
        return seconds < 60 ? `${seconds.toLocaleString('fr', { maximumFractionDigits: 1 })} s` : `${Math.round(seconds / 60)} min`;
    }
}
