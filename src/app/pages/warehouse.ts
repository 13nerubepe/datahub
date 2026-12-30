import { DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ButtonModule } from 'primeng/button';
import { ChartModule } from 'primeng/chart';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { apiError, BuiltTable, ChartData, WarehouseApi } from '@/app/core/warehouse.api';
import { chartColors } from '@/app/layout/theme';
import { LayoutService } from '@/app/layout/service/layout.service';
import { LevelMark } from '@/app/layout/component/level-mark';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, ChartModule, LevelMark, MessageModule, SelectModule, TableModule, DecimalPipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Data warehouse</h1>
            @if (current(); as t) {
                <div class="flex flex-wrap items-center gap-3">
                    <app-level-mark [level]="t.niveau" />
                    <p-select [options]="choices()" optionLabel="label" optionValue="value" [ngModel]="t.nom" (ngModelChange)="open($event)" ariaLabel="Table" styleClass="w-72 max-w-full" />
                    <a pButton severity="secondary" [outlined]="true" [routerLink]="['/traitement', t.nom]">Modifier</a>
                </div>
            }
        </div>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Chargement…</p>
        } @else if (!tables().length) {
            <div class="card">
                <p class="mb-6">Aucune table n'est construite. Choisissez vos données, puis décrivez les tables que vous voulez obtenir.</p>
                <a pButton routerLink="/traitement">Commencer</a>
            </div>
        }

        @if (current(); as t) {
            <div class="card">
                <div class="flex flex-wrap items-center gap-3 mb-6">
                    <span>Afficher</span>
                    <p-select [options]="measures()" optionLabel="label" optionValue="value" [ngModel]="measure()" (ngModelChange)="measure.set($event)" ariaLabel="Mesure" />
                    <span>par</span>
                    <p-select [options]="columns()" [ngModel]="axis()" (ngModelChange)="axis.set($event)" ariaLabel="Axe" />
                    <span>réparti par</span>
                    <p-select [options]="splits()" optionLabel="label" optionValue="value" [ngModel]="split()" (ngModelChange)="split.set($event)" ariaLabel="Répartition" />
                </div>
                @if (chart(); as c) {
                    <div class="text-muted-color">{{ measure() ? 'Total de ' + measure() : 'Nombre de lignes' }}</div>
                    <div class="text-2xl font-semibold tabular-nums mb-4">{{ c.total | number: '1.0-2' }}</div>
                    <p-chart type="bar" [data]="chartData()" [options]="chartOptions()" height="22rem" />
                    <p class="text-sm text-muted-color mt-3 mb-0">{{ c.par_mois ? 'Dates regroupées par mois, 36 derniers mois au plus.' : 'Les 12 plus grandes valeurs au plus.' }}</p>
                }
            </div>

            <div class="card">
                <h2 class="text-xl font-semibold mb-4">Lignes</h2>
                <p-table [value]="rows()" [lazy]="true" [paginator]="t.lignes > 10" [rows]="10" [first]="first()" [totalRecords]="t.lignes" (onPage)="first.set($event.first)" [scrollable]="true">
                    <ng-template #header>
                        <tr>
                            @for (c of t.colonnes; track c.nom) {
                                <th class="whitespace-nowrap" [class.text-right!]="c.type === 'nombre'">{{ c.nom }}</th>
                            }
                        </tr>
                    </ng-template>
                    <ng-template #body let-row>
                        <tr>
                            @for (c of t.colonnes; track c.nom) {
                                <td class="whitespace-nowrap max-w-60 truncate" [class.text-right!]="c.type === 'nombre'">{{ row[c.nom] === null ? '–' : c.type === 'nombre' ? (row[c.nom] | number: '1.0-2') : row[c.nom] }}</td>
                            }
                        </tr>
                    </ng-template>
                    <ng-template #emptymessage>
                        <tr>
                            <td [attr.colspan]="t.colonnes.length" class="text-muted-color">Cette table est vide.</td>
                        </tr>
                    </ng-template>
                </p-table>
            </div>
        }
    `
})
export class Warehouse {
    private api = inject(WarehouseApi);
    private router = inject(Router);
    private layout = inject(LayoutService);

    /** Table lue dans l'adresse (?table=ventes). */
    table = input<string>();

    tables = signal<BuiltTable[]>([]);
    loaded = signal(false);
    error = signal('');
    axis = signal('');
    measure = signal<string | null>(null);
    split = signal<string | null>(null);
    first = signal(0);
    chart = signal<ChartData | null>(null);
    rows = signal<Record<string, string | number | null>[]>([]);

    current = computed(() => this.tables().find((t) => t.nom === this.table()) ?? this.tables().find((t) => t.colonnes.some((c) => c.type === 'nombre')) ?? this.tables()[0]);
    choices = computed(() => this.tables().map((t) => ({ value: t.nom, label: `${t.niveau === 'gold' ? 'Gold' : 'Silver'} › ${t.nom}` })));
    columns = computed(() => this.current()?.colonnes.map((c) => c.nom) ?? []);
    measures = computed(() => [{ label: 'le nombre de lignes', value: null as string | null }, ...(this.current()?.colonnes ?? []).filter((c) => c.type === 'nombre').map((c) => ({ label: `la somme de ${c.nom}`, value: c.nom }))]);
    splits = computed(() => [
        { label: '(rien)', value: null as string | null },
        ...this.columns()
            .filter((c) => c !== this.axis())
            .map((c) => ({ label: c, value: c }))
    ]);

    chartData = computed(() => {
        const c = this.chart();
        if (!c) return undefined;
        const { series } = chartColors(this.layout.isDarkTheme());
        const month = new Intl.DateTimeFormat('fr', { month: 'short', year: '2-digit' });
        return {
            labels: c.libelles.map((l) => (c.par_mois ? month.format(new Date(`${l}-01T00:00`)) : l.length > 24 ? `${l.slice(0, 23)}…` : l)),
            datasets: c.series.map((s, i) => ({ label: s.nom ?? this.measure() ?? 'Lignes', data: s.valeurs, backgroundColor: series[i], maxBarThickness: 48 }))
        };
    });

    chartOptions = computed(() => {
        const dark = this.layout.isDarkTheme();
        const { text, grid } = chartColors(dark);
        return {
            maintainAspectRatio: false,
            animation: false,
            locale: 'fr',
            interaction: { mode: 'index', intersect: false },
            plugins: { legend: { display: (this.chart()?.series.length ?? 0) > 1, position: 'bottom', labels: { color: text } } },
            scales: {
                x: { stacked: true, ticks: { color: text }, grid: { display: false } },
                y: { stacked: true, beginAtZero: true, ticks: { color: text }, grid: { color: grid } }
            }
        };
    });

    constructor() {
        firstValueFrom(this.api.tables())
            .then((tables) => {
                this.tables.set(tables);
                this.loaded.set(true);
            })
            .catch((e) => this.error.set(apiError(e)));

        // Réglages de départ : montants par mois quand la table le permet.
        effect(() => {
            const t = this.current();
            if (!t) return;
            untracked(() => {
                this.chart.set(null);
                this.first.set(0);
                this.axis.set((t.colonnes.find((c) => c.type === 'date') ?? t.colonnes.find((c) => c.type === 'texte') ?? t.colonnes[0]).nom);
                this.measure.set(t.colonnes.filter((c) => c.type === 'nombre').at(-1)?.nom ?? null);
                this.split.set(null);
            });
        });

        effect((onCleanup) => {
            const t = this.current();
            const axis = this.axis();
            const measure = this.measure();
            const split = this.split();
            if (!t || !t.colonnes.some((c) => c.nom === axis)) return;
            const request = this.api.chart(t.nom, axis, measure, split === axis ? null : split).subscribe({ next: (c) => this.chart.set(c), error: (e) => this.error.set(apiError(e)) });
            onCleanup(() => request.unsubscribe());
        });

        effect((onCleanup) => {
            const t = this.current();
            const first = this.first();
            if (!t) return;
            const request = this.api.rows(t.nom, first, 10).subscribe({ next: (rows) => this.rows.set(rows), error: (e) => this.error.set(apiError(e)) });
            onCleanup(() => request.unsubscribe());
        });
    }

    open(table: string) {
        this.router.navigate(['/entrepot'], { queryParams: { table } });
    }
}
