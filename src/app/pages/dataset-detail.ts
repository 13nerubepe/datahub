import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { ChartModule } from 'primeng/chart';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { distribution, toCsv } from '@/app/core/csv';
import { DatasetStore } from '@/app/core/dataset.store';
import { FileSizePipe } from '@/app/core/file-size.pipe';
import { chartColors } from '@/app/layout/theme';
import { LayoutService } from '@/app/layout/service/layout.service';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, ChartModule, InputTextModule, MessageModule, SelectModule, TableModule, TagModule, DatePipe, DecimalPipe, FileSizePipe],
    template: `
        @if (dataset(); as d) {
            <div class="pt-5 pb-5">
                <div class="flex flex-wrap items-end justify-between gap-4">
                    <div class="min-w-0">
                        <a routerLink="/jeux" class="back-link mt-0! mb-0!"><i class="pi pi-angle-left"></i>Tous les jeux de données</a>
                        <h1 class="text-2xl font-semibold mt-2 mb-1 break-words">{{ d.name }}</h1>
                        <p class="flex flex-wrap gap-x-5 text-muted-color">
                            <span>{{ d.category }}</span>
                            <span>{{ d.rowCount | number }} lignes</span>
                            <span>{{ d.columns.length }} colonnes</span>
                            <span>{{ d.fileSize | fileSize }}</span>
                            <span>Importé le {{ d.createdAt | date: 'd MMMM y' }}</span>
                        </p>
                        @if (d.description) {
                            <p class="mt-3 mb-0">{{ d.description }}</p>
                        }
                    </div>
                    <p-button label="Exporter en CSV" icon="pi pi-download" severity="secondary" [outlined]="true" [disabled]="!ready()" (onClick)="download()" />
                </div>
                @if (error()) {
                    <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
                }
            </div>

            <div class="grid grid-cols-1 xl:grid-cols-5 gap-5 mb-5">
                <div class="card mb-0! min-w-0 xl:col-span-3">
                    <h2 class="text-xl font-semibold mb-4">Colonnes</h2>
                    <p-table size="small" [value]="d.columns" [scrollable]="true" scrollHeight="22rem">
                        <ng-template #header>
                            <tr>
                                <th>Nom</th>
                                <th>Type</th>
                                <th>Manquants</th>
                                <th>Uniques</th>
                                <th>Min</th>
                                <th>Moyenne</th>
                                <th>Max</th>
                            </tr>
                        </ng-template>
                        <ng-template #body let-c>
                            <tr>
                                <td class="font-medium">{{ c.name }}</td>
                                <td><p-tag severity="secondary" [value]="c.type" /></td>
                                <td class="tabular-nums">{{ c.missing | number }}</td>
                                <td class="tabular-nums">{{ c.unique | number }}</td>
                                <td class="tabular-nums whitespace-nowrap">{{ c.min === undefined ? '–' : (c.min | number: '1.0-2') }}</td>
                                <td class="tabular-nums whitespace-nowrap">{{ c.mean === undefined ? '–' : (c.mean | number: '1.0-2') }}</td>
                                <td class="tabular-nums whitespace-nowrap">{{ c.max === undefined ? '–' : (c.max | number: '1.0-2') }}</td>
                            </tr>
                        </ng-template>
                    </p-table>
                </div>

                <div class="card mb-0! min-w-0 xl:col-span-2">
                    <div class="flex flex-wrap items-center justify-between gap-3 mb-1">
                        <h2 class="text-xl font-semibold m-0">Répartition</h2>
                        <p-select [options]="columnOptions()" optionLabel="label" optionValue="value" [ngModel]="columnIndex()" (ngModelChange)="columnIndex.set($event)" ariaLabel="Colonne à représenter" styleClass="w-52" />
                    </div>
                    <p class="text-sm text-muted-color mb-4">{{ chartNote() }}</p>
                    @if (chart(); as data) {
                        <p-chart type="bar" [data]="data" [options]="chartOptions()" height="20rem" />
                    }
                </div>
            </div>

            <div class="card">
                <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                    <h2 class="text-xl font-semibold m-0">Données</h2>
                    <input pInputText type="search" placeholder="Rechercher dans les lignes" aria-label="Rechercher dans les lignes" [ngModel]="search()" (ngModelChange)="search.set($event)" />
                </div>
                <p-table [value]="filteredRows()" [paginator]="filteredRows().length > 10" [rows]="10" [rowsPerPageOptions]="[10, 25, 50]" [scrollable]="true">
                    <ng-template #header>
                        <tr>
                            @for (c of d.columns; track c.name) {
                                <th class="whitespace-nowrap">{{ c.name }}</th>
                            }
                        </tr>
                    </ng-template>
                    <ng-template #body let-row>
                        <tr>
                            @for (cell of row; track $index) {
                                <td class="whitespace-nowrap max-w-80 truncate" [title]="cell">{{ cell }}</td>
                            }
                        </tr>
                    </ng-template>
                    <ng-template #emptymessage>
                        <tr>
                            <td [attr.colspan]="d.columns.length" class="text-muted-color">{{ ready() ? 'Aucune ligne ne correspond à cette recherche.' : 'Chargement…' }}</td>
                        </tr>
                    </ng-template>
                </p-table>
            </div>
        } @else {
            <div class="card mt-6">
                @if (store.loaded()) {
                    <h1 class="text-2xl font-semibold mb-2">Jeu de données introuvable</h1>
                    <p class="text-muted-color mb-6">{{ store.error() || 'Il a été supprimé, ou il a été importé depuis un autre navigateur.' }}</p>
                    <a pButton routerLink="/jeux">Voir tous les jeux de données</a>
                } @else {
                    <p class="text-muted-color m-0">Chargement…</p>
                }
            </div>
        }
    `
})
export class DatasetDetail {
    store = inject(DatasetStore);
    private layout = inject(LayoutService);

    /** Identifiant lu dans l'adresse (/jeux/:id). */
    id = input.required<string>();

    dataset = computed(() => this.store.datasets().find((d) => d.id === this.id()));
    rows = signal<string[][]>([]);
    ready = signal(false);
    error = signal('');
    search = signal('');
    columnIndex = signal(0);

    columnOptions = computed(() => (this.dataset()?.columns ?? []).map((c, value) => ({ label: c.name, value })));

    filteredRows = computed(() => {
        const term = this.search().trim().toLowerCase();
        return term ? this.rows().filter((row) => row.some((cell) => cell.toLowerCase().includes(term))) : this.rows();
    });

    chart = computed(() => {
        const column = this.dataset()?.columns[this.columnIndex()];
        if (!column || !this.ready() || column.type === 'vide') return null;
        this.layout.layoutConfig();
        const { labels, counts } = distribution(column, this.columnIndex(), this.rows());
        return { labels, datasets: [{ label: 'Lignes', data: counts, backgroundColor: this.cssVar('--p-primary-color'), borderRadius: 4, maxBarThickness: 28 }] };
    });

    chartNote = computed(() => {
        const column = this.dataset()?.columns[this.columnIndex()];
        if (!column) return '';
        if (column.type === 'vide') return 'Cette colonne ne contient aucune valeur.';
        if (column.type === 'nombre' && column.unique > 10) return 'Nombre de lignes par tranche de valeurs';
        return column.unique > 10 ? `Les 10 valeurs les plus fréquentes sur ${column.unique.toLocaleString('fr')}` : 'Nombre de lignes par valeur';
    });

    chartOptions = computed(() => {
        const dark = this.layout.isDarkTheme();
        const { text, grid } = chartColors(dark);
        return {
            indexAxis: 'y',
            maintainAspectRatio: false,
            locale: 'fr',
            plugins: { legend: { display: false } },
            scales: {
                x: { beginAtZero: true, ticks: { color: text, precision: 0 }, grid: { color: grid } },
                y: { ticks: { color: text, autoSkip: false }, grid: { display: false } }
            }
        };
    });

    constructor() {
        effect(() => {
            const id = this.id();
            untracked(() => this.load(id));
        });
    }

    private async load(id: string) {
        this.ready.set(false);
        this.error.set('');
        this.columnIndex.set(0);
        this.search.set('');
        try {
            const rows = await this.store.rows(id);
            if (id !== this.id()) return;
            this.rows.set(rows);
            this.ready.set(true);
        } catch {
            this.error.set('Impossible de lire les lignes de ce jeu de données.');
        }
    }

    download() {
        const d = this.dataset()!;
        const csv = toCsv(
            d.columns.map((c) => c.name),
            this.rows()
        );
        const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
        const link = document.createElement('a');
        link.href = url;
        link.download = `${d.name.replace(/[\\/:*?"<>|]/g, '_')}.csv`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url));
    }

    private cssVar(name: string): string {
        return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    }
}
