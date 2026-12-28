import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, DestroyRef, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { apiError, Source, Sync, WarehouseApi } from '@/app/core/warehouse.api';

const STATUS = {
    en_cours: { label: 'En cours', severity: 'info' },
    reussie: { label: 'Réussie', severity: 'success' },
    echouee: { label: 'Échouée', severity: 'danger' },
    interrompue: { label: 'Interrompue', severity: 'warn' }
} as const;

@Component({
    imports: [ButtonModule, MessageModule, TableModule, TagModule, DatePipe, DecimalPipe],
    template: `
        <div class="flex flex-wrap items-center justify-between gap-4 mb-6">
            <h1 class="text-2xl font-semibold m-0">Sources</h1>
            <div class="flex flex-wrap gap-2">
                <p-button label="Tout recopier" severity="secondary" [outlined]="true" [disabled]="running() || !!error()" (onClick)="start(true)" />
                <p-button label="Copier les nouveautés" icon="pi pi-sync" [loading]="running()" [disabled]="!!error()" (onClick)="start(false)" />
            </div>
        </div>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        }

        <div class="grid grid-cols-1 xl:grid-cols-3 gap-6 mb-6">
            @for (s of sources(); track s.nom) {
                <div class="card mb-0!">
                    <h2 class="text-xl font-semibold mb-4">{{ s.libelle }}</h2>
                    @for (t of s.tables; track t.nom) {
                        <div class="py-2 border-b border-surface last:border-0">
                            <div class="font-medium">{{ t.nom }}</div>
                            <div class="text-sm text-muted-color">{{ t.increment ? 'Nouveautés seulement' : 'Recopiée en entier' }}</div>
                            @if (t.masquees.length) {
                                <div class="text-sm text-muted-color">Pseudonymisé : {{ t.masquees.join(', ') }}</div>
                            }
                            @if (t.exclues.length) {
                                <div class="text-sm text-muted-color">Non copié : {{ t.exclues.join(', ') }}</div>
                            }
                        </div>
                    }
                </div>
            }
        </div>

        <div class="card">
            <h2 class="text-xl font-semibold mb-1">Historique</h2>
            <p class="text-muted-color mb-4">Si une synchronisation échoue, l'entrepôt garde ses données précédentes. « Tout recopier » prend aussi en compte les lignes supprimées dans les sources.</p>
            <p-table [value]="syncs()" [tableStyle]="{ 'min-width': '42rem' }">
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
                            @if (s.message) {
                                <div class="text-sm mt-2">{{ s.message }}</div>
                            }
                        </td>
                        <td>{{ s.mode === 'complet' ? 'Copie complète' : 'Nouveautés' }}</td>
                        <td class="tabular-nums whitespace-nowrap">{{ duration(s) }}</td>
                        <td class="tabular-nums">{{ s.statut === 'reussie' ? (lines(s) | number) : '–' }}</td>
                    </tr>
                </ng-template>
                <ng-template #emptymessage>
                    <tr>
                        <td colspan="5" class="text-muted-color">Aucune synchronisation pour le moment.</td>
                    </tr>
                </ng-template>
            </p-table>
        </div>
    `
})
export class Sources {
    private api = inject(WarehouseApi);
    private messages = inject(MessageService);
    private timer?: ReturnType<typeof setTimeout>;
    private destroyed = false;

    sources = signal<Source[]>([]);
    syncs = signal<Sync[]>([]);
    error = signal('');
    starting = signal(false);
    running = computed(() => this.starting() || this.syncs()[0]?.statut === 'en_cours');

    constructor() {
        inject(DestroyRef).onDestroy(() => {
            this.destroyed = true;
            clearTimeout(this.timer);
        });
        this.api.sources().subscribe({ next: (list) => this.sources.set(list), error: (e) => this.error.set(apiError(e)) });
        this.refresh();
    }

    async start(complet: boolean) {
        const previous = this.syncs()[0]?.id ?? 0;
        this.starting.set(true);
        try {
            await firstValueFrom(this.api.start(complet));
            this.refresh(previous);
        } catch (e) {
            this.starting.set(false);
            this.messages.add({ severity: 'error', summary: 'Synchronisation non lancée', detail: apiError(e) });
        }
    }

    /** Recharge l'historique, puis recommence chaque seconde tant qu'une synchronisation est en cours. */
    private async refresh(previous?: number) {
        try {
            const syncs = await firstValueFrom(this.api.syncs());
            if (this.destroyed) return;
            const waiting = previous !== undefined && (syncs[0]?.id ?? 0) <= previous;
            this.syncs.set(syncs);
            this.starting.set(waiting);
            if (waiting || syncs[0]?.statut === 'en_cours') this.timer = setTimeout(() => this.refresh(waiting ? previous : undefined), 1000);
        } catch (e) {
            this.starting.set(false);
            this.error.set(apiError(e));
        }
    }

    status = (s: Sync) => STATUS[s.statut];

    lines = (s: Sync) => Object.values(s.detail).reduce((total, tables) => total + Object.values(tables).reduce((a, b) => a + b, 0), 0);

    duration(s: Sync): string {
        if (!s.fin) return '–';
        const seconds = (Date.parse(s.fin) - Date.parse(s.debut)) / 1000;
        return seconds < 60 ? `${seconds.toLocaleString('fr', { maximumFractionDigits: 1 })} s` : `${Math.round(seconds / 60)} min`;
    }
}
