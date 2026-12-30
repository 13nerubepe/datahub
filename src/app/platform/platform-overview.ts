import { Component, computed, inject, output, signal } from '@angular/core';
import { MessageModule } from 'primeng/message';
import { ButtonModule } from 'primeng/button';
import { apiError } from '@/app/core/warehouse.api';
import { ChartView } from '@/app/pages/chart-view';
import { Overview, PlatformApi } from './platform.api';

@Component({
    selector: 'app-platform-overview',
    imports: [ButtonModule, ChartView, MessageModule],
    template: `
        <h1 class="text-2xl font-semibold mb-5">Vue d'ensemble</h1>
        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        }
        @if (data(); as d) {
            <div class="figures">
                @for (f of figures(); track f.label) {
                    <div>
                        <div class="text-muted-color mb-1">{{ f.label }}</div>
                        <div class="text-2xl font-semibold tabular-nums">{{ f.value }}</div>
                    </div>
                }
            </div>
            @if (d.en_attente || d.echues) {
                <div class="card flex flex-wrap items-center justify-between gap-3">
                    <p>
                        <strong class="font-semibold">À traiter :</strong>
                        {{ todo() }}
                    </p>
                    <p-button label="Voir les structures" severity="secondary" [outlined]="true" (onClick)="open.emit()" />
                </div>
            }
            @if (d.structures) {
                <div class="grid grid-cols-1 lg:grid-cols-2 gap-5">
                    <div class="card mb-0!">
                        <app-chart-view [data]="d.par_mois" measure="structures" label="Inscriptions par mois"><h2 class="text-xl font-semibold">Inscriptions par mois</h2></app-chart-view>
                    </div>
                    <div class="card mb-0!">
                        <app-chart-view [data]="d.par_secteur" measure="structures" label="Structures par métier"><h2 class="text-xl font-semibold">Structures par métier</h2></app-chart-view>
                    </div>
                </div>
            } @else {
                <div class="card"><p>Aucune structure n'est encore inscrite. Partagez l'adresse du site pour recevoir les premières.</p></div>
            }
        }
    `
})
export class PlatformOverview {
    open = output();
    data = signal<Overview | null>(null);
    error = signal('');

    figures = computed(() => {
        const d = this.data()!;
        const size = d.octets / 1024 / 1024;
        return [
            { label: 'Structures actives', value: `${d.actives} sur ${d.structures}` },
            { label: 'Membres', value: d.membres.toLocaleString('fr') },
            { label: 'Espace occupé', value: size > 1024 ? `${(size / 1024).toLocaleString('fr', { maximumFractionDigits: 1 })} Go` : `${size.toLocaleString('fr', { maximumFractionDigits: 1 })} Mo` },
            { label: 'Suspendues', value: d.suspendues.toLocaleString('fr') }
        ];
    });
    todo = computed(() => {
        const d = this.data()!;
        const plural = (n: number, one: string, many: string) => `${n} ${n > 1 ? many : one}`;
        return [d.en_attente && plural(d.en_attente, 'structure attend votre accord', 'structures attendent votre accord'), d.echues && plural(d.echues, 'offre arrivée à échéance', 'offres arrivées à échéance')].filter(Boolean).join(', ') + '.';
    });

    constructor() {
        inject(PlatformApi)
            .overview()
            .then((d) => this.data.set(d))
            .catch((e) => this.error.set(apiError(e)));
    }
}
