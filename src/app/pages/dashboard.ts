import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { DatasetStore } from '@/app/core/dataset.store';
import { FileSizePipe } from '@/app/core/file-size.pipe';

@Component({
    imports: [RouterLink, ButtonModule, MessageModule, DatePipe, DecimalPipe, FileSizePipe],
    template: `
        <div class="flex flex-wrap items-center justify-between gap-4 mb-6">
            <h1 class="text-2xl font-semibold m-0">Tableau de bord</h1>
            <a pButton routerLink="/importer"><i class="pi pi-upload"></i> Importer un CSV</a>
        </div>

        @if (store.error()) {
            <p-message severity="error" styleClass="mb-6">{{ store.error() }}</p-message>
        }

        <div class="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
            @for (stat of stats(); track stat.label) {
                <div class="card mb-0!">
                    <div class="text-muted-color mb-2">{{ stat.label }}</div>
                    <div class="text-2xl font-semibold tabular-nums">{{ stat.value }}</div>
                </div>
            }
        </div>

        <div class="card">
            <h2 class="text-xl font-semibold mb-4">Derniers imports</h2>
            @if (!store.loaded()) {
                <p class="text-muted-color">Chargement…</p>
            } @else {
                @for (d of recent(); track d.id) {
                    <a [routerLink]="['/jeux', d.id]" class="flex items-center justify-between gap-4 py-3 border-b border-surface last:border-0 hover:text-primary">
                        <span class="min-w-0">
                            <span class="block font-medium truncate">{{ d.name }}</span>
                            <span class="block text-sm text-muted-color">{{ d.category }} · {{ d.rowCount | number }} lignes · {{ d.fileSize | fileSize }}</span>
                        </span>
                        <span class="text-sm text-muted-color whitespace-nowrap">{{ d.createdAt | date: 'd MMM y' }}</span>
                    </a>
                } @empty {
                    <p class="text-muted-color m-0">Aucun jeu de données pour le moment. Importez un premier fichier CSV pour le retrouver ici.</p>
                }
            }
        </div>
    `
})
export class Dashboard {
    store = inject(DatasetStore);

    recent = computed(() => this.store.datasets().slice(0, 5));

    stats = computed(() => {
        const list = this.store.datasets();
        const sum = (pick: (d: (typeof list)[number]) => number) => list.reduce((total, d) => total + pick(d), 0);
        const cells = sum((d) => d.rowCount * d.columns.length);
        const missing = sum((d) => d.columns.reduce((t, c) => t + c.missing, 0));
        return [
            { label: 'Jeux de données', value: list.length.toLocaleString('fr') },
            { label: 'Lignes au total', value: sum((d) => d.rowCount).toLocaleString('fr') },
            { label: 'Catégories', value: this.store.categories().length.toLocaleString('fr') },
            { label: 'Cellules remplies', value: cells ? (1 - missing / cells).toLocaleString('fr', { style: 'percent', maximumFractionDigits: 1 }) : '–' }
        ];
    });
}
