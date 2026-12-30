import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { Dataset } from '@/app/core/dataset.model';
import { DatasetStore } from '@/app/core/dataset.store';
import { FileSizePipe } from '@/app/core/file-size.pipe';

@Component({
    imports: [FormsModule, RouterLink, ButtonModule, InputTextModule, MessageModule, SelectModule, TableModule, TagModule, DatePipe, DecimalPipe, FileSizePipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Jeux de données</h1>
            <a pButton routerLink="/importer"><i class="pi pi-upload"></i> Importer un CSV</a>
        </div>
        @if (store.datasets().length) {
            <div class="figures">
                @for (stat of stats(); track stat.label) {
                    <div>
                        <div class="text-muted-color mb-1">{{ stat.label }}</div>
                        <div class="text-2xl font-semibold tabular-nums">{{ stat.value }}</div>
                    </div>
                }
            </div>
        }
        <div class="card">
            @if (store.error()) {
                <p-message severity="error" styleClass="mb-4">{{ store.error() }}</p-message>
            }

            <div class="flex flex-wrap gap-3 mb-4">
                <input pInputText type="search" class="grow" placeholder="Rechercher un nom ou une colonne" aria-label="Rechercher" [ngModel]="search()" (ngModelChange)="search.set($event)" />
                <p-select [options]="store.categories()" [ngModel]="category()" (ngModelChange)="category.set($event)" [showClear]="true" placeholder="Toutes les catégories" ariaLabel="Catégorie" emptyMessage="Aucune catégorie" styleClass="w-60" />
            </div>

            <p-table [value]="filtered()" [paginator]="filtered().length > 10" [rows]="10" sortField="createdAt" [sortOrder]="-1" [tableStyle]="{ 'min-width': '46rem' }">
                <ng-template #header>
                    <tr>
                        <th pSortableColumn="name">Nom <p-sortIcon field="name" /></th>
                        <th pSortableColumn="category">Catégorie <p-sortIcon field="category" /></th>
                        <th pSortableColumn="rowCount">Lignes <p-sortIcon field="rowCount" /></th>
                        <th>Colonnes</th>
                        <th pSortableColumn="fileSize">Taille <p-sortIcon field="fileSize" /></th>
                        <th pSortableColumn="createdAt">Importé le <p-sortIcon field="createdAt" /></th>
                        <th></th>
                    </tr>
                </ng-template>
                <ng-template #body let-d>
                    <tr>
                        <td>
                            <a [routerLink]="['/jeux', d.id]" class="font-medium text-primary hover:underline">{{ d.name }}</a>
                        </td>
                        <td><p-tag severity="secondary" [value]="d.category" /></td>
                        <td class="tabular-nums">{{ d.rowCount | number }}</td>
                        <td class="tabular-nums">{{ d.columns.length }}</td>
                        <td class="whitespace-nowrap">{{ d.fileSize | fileSize }}</td>
                        <td class="whitespace-nowrap">{{ d.createdAt | date: 'd MMM y' }}</td>
                        <td><p-button icon="pi pi-trash" severity="danger" [text]="true" [rounded]="true" [ariaLabel]="'Supprimer ' + d.name" (onClick)="remove(d)" /></td>
                    </tr>
                </ng-template>
                <ng-template #emptymessage>
                    <tr>
                        <td colspan="7" class="text-muted-color">
                            {{ !store.loaded() ? 'Chargement…' : store.datasets().length ? 'Aucun jeu de données ne correspond à cette recherche.' : 'Aucun jeu de données pour le moment. Importez un fichier CSV pour commencer.' }}
                        </td>
                    </tr>
                </ng-template>
            </p-table>
        </div>
    `
})
export class DatasetList {
    store = inject(DatasetStore);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);

    search = signal('');
    category = signal<string | null>(null);

    filtered = computed(() => {
        const term = this.search().trim().toLowerCase();
        const category = this.category();
        return this.store.datasets().filter((d) => (!category || d.category === category) && (!term || [d.name, d.description, ...d.columns.map((c) => c.name)].some((text) => text.toLowerCase().includes(term))));
    });

    stats = computed(() => {
        const list = this.store.datasets();
        const sum = (pick: (d: Dataset) => number) => list.reduce((total, d) => total + pick(d), 0);
        const cells = sum((d) => d.rowCount * d.columns.length);
        const missing = sum((d) => d.columns.reduce((t, c) => t + c.missing, 0));
        return [
            { label: 'Jeux de données', value: list.length.toLocaleString('fr') },
            { label: 'Lignes au total', value: sum((d) => d.rowCount).toLocaleString('fr') },
            { label: 'Catégories', value: this.store.categories().length.toLocaleString('fr') },
            { label: 'Cellules remplies', value: cells ? (1 - missing / cells).toLocaleString('fr', { style: 'percent', maximumFractionDigits: 1 }) : '–' }
        ];
    });

    remove(dataset: Dataset) {
        this.confirm.confirm({
            header: 'Supprimer ce jeu de données ?',
            message: `« ${dataset.name} » sera définitivement supprimé de DataHub. Votre fichier d'origine n'est pas touché.`,
            acceptLabel: 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await this.store.remove(dataset.id);
                    this.messages.add({ severity: 'success', summary: 'Jeu de données supprimé', detail: dataset.name });
                } catch {
                    this.messages.add({ severity: 'error', summary: 'Suppression impossible', detail: 'Rechargez la page, puis réessayez.' });
                }
            }
        });
    }
}
