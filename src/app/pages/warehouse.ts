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
import { SessionService } from '@/app/core/session.service';
import { apiError, BuiltTable, ChartData, WarehouseApi } from '@/app/core/warehouse.api';
import { chartColors } from '@/app/layout/theme';
import { LayoutService } from '@/app/layout/service/layout.service';
import { ChartView } from './chart-view';
import { ProjectExport } from './project-export';
import { LevelMark } from '@/app/layout/component/level-mark';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, ChartModule, ChartView, LevelMark, ProjectExport, MessageModule, SelectModule, TableModule, DecimalPipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Data warehouse</h1>
            @if (current(); as t) {
                <div class="flex flex-wrap items-center gap-3">
                    <app-level-mark [level]="t.niveau" />
                    <p-select [options]="choices()" optionLabel="label" optionValue="value" [ngModel]="t.nom" (ngModelChange)="open($event)" ariaLabel="Table" styleClass="w-72 max-w-full" />
                    @if (session.canEdit()) {
                        <a pButton severity="secondary" [outlined]="true" [routerLink]="['/traitement', t.nom]">Modifier</a>
                    }
                    <app-project-export />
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
                @if (session.canEdit()) {
                    <a pButton routerLink="/traitement">Commencer</a>
                }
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
                @if (cloud(); as c) {
                    <p class="text-muted-color mb-4">Un point par ligne : {{ measure() }} selon {{ axis() }}. {{ c.points.length < c.lignes ? 'Seules 2 000 lignes sont montrées.' : '' }}</p>
                    <p-chart type="scatter" [data]="cloudData()" [options]="cloudOptions()" height="22rem" ariaLabel="Nuage de points" />
                } @else if (chart(); as c) {
                    <app-chart-view [data]="c" [measure]="measure()" height="22rem" [saved]="axis() === start().axis && measure() === start().measure && !split() ? t.forme : null" (changed)="saveShape(t, $event)">
                        <div class="text-muted-color">{{ measure() && !c.ordonne ? 'Total de ' + measure() : 'Nombre de lignes' }}</div>
                        @if (c.additif) {
                            <div class="text-2xl font-semibold tabular-nums">{{ c.total | number: '1.0-2' }}</div>
                        }
                    </app-chart-view>
                    <p class="text-sm text-muted-color mt-3 mb-0">
                        {{ c.ordonne ? 'Nombre de lignes par tranche de valeurs.' : c.par_mois ? 'Dates regroupées par mois, 36 derniers mois au plus.' : c.complet ? '' : 'Les 12 plus grandes valeurs.' }}
                    </p>
                }
            </div>

            <div class="card">
                <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                    <h2 class="text-xl font-semibold">Lignes</h2>
                    <div class="flex flex-wrap gap-2">
                        <a pButton severity="secondary" [outlined]="true" size="small" download [href]="'/api/entrepot/' + t.nom + '/export?format=xlsx'"><i class="pi pi-file-excel"></i> Excel</a>
                        <a pButton severity="secondary" [outlined]="true" size="small" download [href]="'/api/entrepot/' + t.nom + '/export?format=csv'"><i class="pi pi-download"></i> CSV</a>
                    </div>
                </div>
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
    session = inject(SessionService);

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
    cloud = signal<{ points: [number, number][]; lignes: number } | null>(null);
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

    /** Axe et mesure en nombres : un nuage de points montre s'ils évoluent ensemble. */
    cloudData = computed(() => ({ datasets: [{ data: this.cloud()!.points.map(([x, y]) => ({ x, y })), backgroundColor: `${chartColors(this.layout.isDarkTheme()).series[0]}99`, pointRadius: 3 }] }));
    cloudOptions = computed(() => {
        const { text, grid } = chartColors(this.layout.isDarkTheme());
        const scale = (title: string) => ({ title: { display: true, text: title, color: text }, ticks: { color: text, maxTicksLimit: 7 }, grid: { color: grid } });
        return { maintainAspectRatio: false, animation: false, locale: 'fr', plugins: { legend: { display: false } }, scales: { x: scale(this.axis()), y: scale(this.measure() ?? '') } };
    });

    /** Réglages de départ d'une table : ceux de la page de la structure, pour partager la même forme. */
    start = computed(() => {
        const t = this.current();
        if (!t) return { axis: '', measure: null as string | null };
        const report = t.nom.startsWith('rapport_');
        const numbers = t.colonnes.filter((c) => c.type === 'nombre');
        return {
            axis: (t.colonnes.find((c) => c.type === 'date') ?? t.colonnes.find((c) => c.type === 'texte') ?? t.colonnes[0]).nom,
            measure: (report ? numbers[0] : numbers.at(-1))?.nom ?? null
        };
    });

    saveShape(t: BuiltTable, shape: string | null) {
        const { axis, measure } = this.start();
        if (!this.session.canEdit() || this.axis() !== axis || this.measure() !== measure || this.split()) return;
        t.forme = shape;
        this.api.saveShape(t.nom, shape).subscribe({ error: (e) => this.error.set(apiError(e)) });
    }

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
                this.cloud.set(null);
                this.axis.set(this.start().axis);
                this.measure.set(this.start().measure);
                this.split.set(null);
            });
        });

        effect((onCleanup) => {
            const t = this.current();
            const axis = this.axis();
            const measure = this.measure();
            const split = this.split();
            if (!t || !t.colonnes.some((c) => c.nom === axis)) return;
            const fail = (e: unknown) => this.error.set(apiError(e));
            const numeric = t.colonnes.find((c) => c.nom === axis)!.type === 'nombre' && (!split || split === axis);
            if (numeric && measure && measure !== axis) {
                const request = this.api.scatter(t.nom, axis, measure).subscribe({ next: (c) => this.cloud.set(c), error: fail });
                return onCleanup(() => request.unsubscribe());
            }
            const request = (numeric ? this.api.histogram(t.nom, axis) : this.api.chart(t.nom, axis, measure, split === axis ? null : split)).subscribe({
                next: (c) => {
                    this.cloud.set(null);
                    this.chart.set(c);
                },
                error: fail
            });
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
