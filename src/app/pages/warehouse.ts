import { CurrencyPipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { ChartModule } from 'primeng/chart';
import { MessageModule } from 'primeng/message';
import { TableModule } from 'primeng/table';
import { apiError, WarehouseApi, WarehouseSummary } from '@/app/core/warehouse.api';
import { LayoutService } from '@/app/layout/service/layout.service';

@Component({
    imports: [RouterLink, ButtonModule, ChartModule, MessageModule, TableModule, CurrencyPipe, DecimalPipe],
    template: `
        <h1 class="text-2xl font-semibold mb-6">Data warehouse</h1>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Chargement…</p>
        } @else if (data(); as d) {
            <div class="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
                <div class="card mb-0!">
                    <div class="text-muted-color mb-2">Chiffre d'affaires</div>
                    <div class="text-2xl font-semibold tabular-nums">{{ d.chiffre_affaires | currency: 'EUR' : 'symbol' : '1.0-0' }}</div>
                </div>
                <div class="card mb-0!">
                    <div class="text-muted-color mb-2">Lignes de vente</div>
                    <div class="text-2xl font-semibold tabular-nums">{{ d.ventes | number }}</div>
                </div>
                <div class="card mb-0!">
                    <div class="text-muted-color mb-2">Clients distincts</div>
                    <div class="text-2xl font-semibold tabular-nums">{{ d.clients | number }}</div>
                </div>
                <div class="card mb-0!">
                    <div class="text-muted-color mb-2">Présents dans les deux sources</div>
                    <div class="text-2xl font-semibold tabular-nums">{{ d.clients_communs | number }}</div>
                </div>
            </div>

            <div class="card">
                <h2 class="text-xl font-semibold mb-4">Ventes par mois et objectif</h2>
                <p-chart type="bar" [data]="chart()" [options]="chartOptions()" height="22rem" />
            </div>

            <div class="card">
                <h2 class="text-xl font-semibold mb-4">Meilleurs produits par chiffre d’affaires</h2>
                <p-table [value]="d.produits" [tableStyle]="{ 'min-width': '32rem' }">
                    <ng-template #header>
                        <tr>
                            <th>Produit</th>
                            <th>Catégorie</th>
                            <th>Quantité</th>
                            <th>Montant</th>
                        </tr>
                    </ng-template>
                    <ng-template #body let-p>
                        <tr>
                            <td class="font-medium">{{ p.nom }}</td>
                            <td>{{ p.categorie ?? '–' }}</td>
                            <td class="tabular-nums">{{ p.quantite | number }}</td>
                            <td class="tabular-nums whitespace-nowrap">{{ p.montant | currency: 'EUR' }}</td>
                        </tr>
                    </ng-template>
                </p-table>
            </div>
        } @else {
            <div class="card">
                <p class="mb-6">L'entrepôt est vide. Lancez une première synchronisation pour y copier vos sources.</p>
                <a pButton routerLink="/sources">Aller aux sources</a>
            </div>
        }
    `
})
export class Warehouse {
    private api = inject(WarehouseApi);
    private layout = inject(LayoutService);

    data = signal<WarehouseSummary | null>(null);
    loaded = signal(false);
    error = signal('');

    chart = computed(() => {
        const months = this.data()?.mois ?? [];
        const text = this.layout.isDarkTheme() ? '#f4f4f5' : '#334155';
        const label = new Intl.DateTimeFormat('fr', { month: 'short', year: '2-digit' });
        return {
            labels: months.map((m) => label.format(new Date(`${m.mois}-01T00:00`))),
            datasets: [
                { type: 'line', label: 'Objectif', data: months.map((m) => m.objectif), borderColor: text, borderWidth: 2, borderDash: [5, 4], pointRadius: 0, stack: 'objectif' },
                { label: 'Boutique en ligne', data: months.map((m) => m.boutique), backgroundColor: '#0d9488', stack: 'ventes' },
                { label: 'Magasins', data: months.map((m) => m.magasin), backgroundColor: '#f59e0b', stack: 'ventes' }
            ]
        };
    });

    chartOptions = computed(() => {
        const dark = this.layout.isDarkTheme();
        const text = dark ? '#a1a1aa' : '#64748b';
        const euros = new Intl.NumberFormat('fr', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 });
        return {
            maintainAspectRatio: false,
            animation: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'bottom', labels: { color: text } },
                tooltip: { callbacks: { label: (item: { dataset: { label: string }; parsed: { y: number } }) => `${item.dataset.label} : ${euros.format(item.parsed.y)}` } }
            },
            scales: {
                x: { stacked: true, ticks: { color: text }, grid: { display: false } },
                y: { stacked: true, beginAtZero: true, ticks: { color: text, callback: (value: number) => euros.format(value) }, grid: { color: dark ? '#3f3f46' : '#e2e8f0' } }
            }
        };
    });

    constructor() {
        this.api.summary().subscribe({
            next: (summary) => {
                this.data.set(summary);
                this.loaded.set(true);
            },
            error: (e) => this.error.set(apiError(e))
        });
    }
}
