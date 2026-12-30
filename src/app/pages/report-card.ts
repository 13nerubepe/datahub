import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, input, OnInit, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ChartModule } from 'primeng/chart';
import { chartOptions, toChart } from '@/app/core/chart';
import { apiError, ChartData, Report, WarehouseApi } from '@/app/core/warehouse.api';
import { LayoutService } from '@/app/layout/service/layout.service';

@Component({
    selector: 'app-report-card',
    imports: [ChartModule, DecimalPipe, RouterLink],
    template: `
        <h2 class="text-xl font-semibold">
            <a routerLink="/entrepot" [queryParams]="{ table: report().nom }" class="hover:text-primary">{{ report().titre }}</a>
        </h2>
        @if (chart(); as c) {
            <p class="text-muted-color mb-4 tabular-nums">
                @if (report().total) {
                    Total {{ c.total | number: '1.0-0' }}
                } @else {
                    {{ report().fiche }}
                }
            </p>
            @if (c.libelles.length) {
                <p-chart type="bar" [data]="data()" [options]="options()" height="17rem" [ariaLabel]="report().titre" />
            } @else {
                <p class="text-muted-color">Aucune ligne ne correspond à ce rapport.</p>
            }
        } @else {
            <p class="text-muted-color">{{ error() || 'Chargement…' }}</p>
        }
    `,
    host: { class: 'card mb-0! block min-w-0' }
})
export class ReportCard implements OnInit {
    private api = inject(WarehouseApi);
    private layout = inject(LayoutService);

    report = input.required<Report>();
    chart = signal<ChartData | null>(null);
    error = signal('');

    data = computed(() => toChart(this.chart()!, this.report().mesure, this.layout.isDarkTheme()));
    /** Les noms longs se lisent mieux à l'horizontale ; les mois, de gauche à droite. */
    options = computed(() => chartOptions(this.chart(), this.layout.isDarkTheme(), !this.chart()?.par_mois));

    ngOnInit() {
        const r = this.report();
        this.api.chart(r.nom, r.axe, r.mesure, r.serie).subscribe({ next: (c) => this.chart.set(c), error: (e) => this.error.set(apiError(e)) });
    }
}
