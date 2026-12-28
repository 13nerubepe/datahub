import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { CheckboxModule } from 'primeng/checkbox';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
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
    imports: [FormsModule, RouterLink, ButtonModule, CheckboxModule, MessageModule, SelectModule, TableModule, TagModule, DatePipe, DecimalPipe],
    template: `
        <div class="flex flex-wrap items-center justify-between gap-4 mb-2">
            <h1 class="text-2xl font-semibold m-0">Sources</h1>
            <p-button label="Enregistrer et copier" icon="pi pi-sync" [loading]="saving() || sync.running()" [disabled]="!drafts().length" (onClick)="save()" />
        </div>
        <p class="text-muted-color mb-6">Cochez les tables à copier, puis choisissez leurs colonnes. Les sources sont seulement lues, jamais modifiées.</p>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Lecture des sources…</p>
        }

        @for (d of drafts(); track d.source.nom) {
            <div class="card">
                <h2 class="text-xl font-semibold mb-4">{{ d.source.libelle }}</h2>
                @if (d.source.erreur) {
                    <p-message severity="error">{{ d.source.erreur }}</p-message>
                }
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
        }

        @if (loaded()) {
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
    sync = inject(SyncService);

    protections = [
        { label: 'Copier', value: 'copier' },
        { label: 'Pseudonymiser', value: 'masquer' },
        { label: 'Ne pas copier', value: 'ignorer' }
    ];

    drafts = signal<SourceDraft[]>([]);
    loaded = signal(false);
    saving = signal(false);
    error = signal('');

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const sources = await firstValueFrom(this.api.sources());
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
            await this.sync.refresh();
            this.loaded.set(true);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    private draft(table: SourceTable, choice?: TableChoice): TableDraft {
        const modes = Object.fromEntries(table.colonnes.map((c) => [c.nom, !choice ? c.conseil : choice.masquer.includes(c.nom) ? 'masquer' : choice.colonnes.includes(c.nom) ? 'copier' : 'ignorer'])) as Record<string, Protection>;
        return { table, chosen: !!choice, open: false, modes, cursor: choice?.curseur ?? null };
    }

    summary(t: TableDraft): string {
        const kept = Object.values(t.modes).filter((m) => m !== 'ignorer').length;
        return t.chosen ? `${kept} sur ${t.table.colonnes.length} colonnes` : `${t.table.colonnes.length} colonnes`;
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
