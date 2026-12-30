import { DecimalPipe } from '@angular/common';
import { Component, inject, input, OnInit, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MessageService } from 'primeng/api';
import { SessionService } from '@/app/core/session.service';
import { apiError, ChartData, Report, WarehouseApi } from '@/app/core/warehouse.api';
import { ChartView } from './chart-view';

@Component({
    selector: 'app-report-card',
    imports: [ChartView, DecimalPipe, RouterLink],
    template: `
        @if (chart(); as c) {
            <app-chart-view [data]="c" [measure]="report().mesure" [label]="report().titre" [saved]="report().forme" (changed)="save($event)" (displayed)="displayed.emit($event)">
                <h2 class="text-xl font-semibold">
                    <a routerLink="/entrepot" [queryParams]="{ table: report().nom }" class="hover:text-primary">{{ report().titre }}</a>
                </h2>
                <p class="text-muted-color tabular-nums">
                    @if (report().total) {
                        Total {{ c.total | number: '1.0-0' }}
                    } @else {
                        {{ report().fiche }}
                    }
                </p>
            </app-chart-view>
        } @else {
            <h2 class="text-xl font-semibold">{{ report().titre }}</h2>
            <p class="text-muted-color">{{ error() || 'Chargement…' }}</p>
        }
    `,
    host: { class: 'card mb-0! block min-w-0' }
})
export class ReportCard implements OnInit {
    private api = inject(WarehouseApi);
    private session = inject(SessionService);
    private messages = inject(MessageService);

    report = input.required<Report>();
    displayed = output<string>();
    chart = signal<ChartData | null>(null);
    error = signal('');

    ngOnInit() {
        const r = this.report();
        this.api.chart(r.nom, r.axe, r.mesure, r.serie).subscribe({ next: (c) => this.chart.set(c), error: (e) => this.error.set(apiError(e)) });
    }

    /** Un lecteur change la forme pour lui, le temps de la visite. Les autres la changent pour toute la structure. */
    save(shape: string | null) {
        if (!this.session.canEdit()) return;
        this.api.saveShape(this.report().nom, shape).subscribe({ error: (e) => this.messages.add({ severity: 'error', summary: 'Forme non enregistrée', detail: apiError(e) }) });
    }
}
