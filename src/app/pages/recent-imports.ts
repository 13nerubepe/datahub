import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { DatasetStore } from '@/app/core/dataset.store';
import { FileSizePipe } from '@/app/core/file-size.pipe';

/** Fichiers CSV analysés dans ce navigateur : chiffres clés et derniers imports. */
@Component({
    selector: 'app-recent-imports',
    imports: [RouterLink, ButtonModule, MessageModule, DatePipe, DecimalPipe, FileSizePipe],
    template: `
        <div class="flex flex-wrap items-center justify-between gap-3 mt-10 mb-4">
            <div>
                <h2 class="text-xl font-semibold">Analyse rapide de fichiers CSV</h2>
                <p class="text-muted-color">Gardés dans ce navigateur, sans être envoyés au serveur.</p>
            </div>
            <a pButton severity="secondary" [outlined]="true" routerLink="/importer"><i class="pi pi-upload"></i> Importer un CSV</a>
        </div>
        @if (store.error()) {
            <p-message severity="error" styleClass="mb-6">{{ store.error() }}</p-message>
        }
        @if (store.loaded() && recent().length) {
            <div class="figures">
                @for (stat of store.stats(); track stat.label) {
                    <div>
                        <div class="text-muted-color mb-1">{{ stat.label }}</div>
                        <div class="text-2xl font-semibold tabular-nums">{{ stat.value }}</div>
                    </div>
                }
            </div>
            <div class="card">
                <h3 class="font-semibold mb-2">Derniers imports</h3>
                @if (!store.loaded()) {
                    <p class="text-muted-color">Chargement…</p>
                } @else {
                    @for (d of recent(); track d.id) {
                        <a [routerLink]="['/jeux', d.id]" class="flex items-center justify-between gap-4 py-3 border-b border-surface last:border-0 hover:text-primary">
                            <span class="min-w-0">
                                <span class="block font-medium truncate">{{ d.name }}</span>
                                <span class="flex flex-wrap gap-x-5 text-sm text-muted-color"
                                    ><span>{{ d.category }}</span
                                    ><span>{{ d.rowCount | number }} lignes</span><span>{{ d.fileSize | fileSize }}</span></span
                                >
                            </span>
                            <span class="text-sm text-muted-color whitespace-nowrap">{{ d.createdAt | date: 'd MMM y' }}</span>
                        </a>
                    } @empty {
                        <p class="text-muted-color">Aucun jeu de données pour le moment. Importez un premier fichier CSV pour le retrouver ici.</p>
                    }
                }
            </div>
        }
    `
})
export class RecentImports {
    store = inject(DatasetStore);
    recent = computed(() => this.store.datasets().slice(0, 5));
}
