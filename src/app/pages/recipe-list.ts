import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { TagModule } from 'primeng/tag';
import { SyncService } from '@/app/core/sync.service';
import { apiError, Recipe, WarehouseApi } from '@/app/core/warehouse.api';

@Component({
    imports: [RouterLink, ButtonModule, MessageModule, TagModule],
    template: `
        <div class="flex flex-wrap items-center justify-between gap-4 mb-2">
            <h1 class="text-2xl font-semibold m-0">Traitement</h1>
            @if (copied()) {
                <a pButton routerLink="/traitement/nouvelle-table"><i class="pi pi-plus"></i> Nouvelle table</a>
            }
        </div>
        <p class="text-muted-color mb-6">Créez les tables de votre data warehouse à partir des données copiées.</p>

        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Chargement…</p>
        } @else {
            @for (r of recipes(); track r.nom) {
                <div class="card flex flex-wrap items-start justify-between gap-4">
                    <div class="min-w-0">
                        <a [routerLink]="['/traitement', r.nom]" class="text-xl font-semibold text-primary hover:underline">{{ r.nom }}</a>
                        <p class="text-muted-color mt-1 mb-3">Depuis {{ origins(r) }}</p>
                        <div class="flex flex-wrap gap-2">
                            @for (c of r.colonnes; track c.nom) {
                                <p-tag severity="secondary" [value]="c.nom" />
                            }
                        </div>
                    </div>
                    <div class="flex gap-2">
                        <a pButton severity="secondary" [outlined]="true" [routerLink]="['/traitement', r.nom]">Modifier</a>
                        <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'Supprimer ' + r.nom" (onClick)="remove(r)" />
                    </div>
                </div>
            } @empty {
                <div class="card">
                    @if (copied()) {
                        <p class="m-0">Vos données sont copiées. Créez une première table pour les nettoyer et les réunir.</p>
                    } @else {
                        <p class="mb-6">Commencez par choisir les tables à copier. Vous pouvez aussi charger un exemple complet de ventes, puis le modifier.</p>
                        <div class="flex flex-wrap gap-2">
                            <a pButton routerLink="/sources">Choisir les tables</a>
                            <p-button label="Charger l'exemple" severity="secondary" [outlined]="true" [loading]="sync.running()" (onClick)="example()" />
                        </div>
                    }
                </div>
            }
        }
    `
})
export class RecipeList {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);
    sync = inject(SyncService);

    recipes = signal<Recipe[]>([]);
    copied = signal(false);
    loaded = signal(false);
    error = signal('');

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const [recipes, sources] = await Promise.all([firstValueFrom(this.api.recipes()), firstValueFrom(this.api.sources())]);
            this.recipes.set(recipes);
            this.copied.set(sources.some((s) => s.selection.length));
            this.loaded.set(true);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    origins = (r: Recipe) => [...new Set(r.origines.flatMap((o) => [o.table, ...o.jointures.map((j) => j.table)]))].map((t) => t.replace('/', ' › ')).join(', ');

    async example() {
        try {
            await firstValueFrom(this.api.loadExample());
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Exemple non chargé', detail: apiError(e), life: 8000 });
            return;
        }
        await this.sync.run('nouveautes');
        await this.load();
    }

    remove(recipe: Recipe) {
        this.confirm.confirm({
            header: 'Supprimer cette table ?',
            message: `« ${recipe.nom} » et ses réglages seront supprimés du data warehouse. Les sources et les copies ne changent pas.`,
            acceptLabel: 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(this.api.deleteRecipe(recipe.nom));
                    await this.load();
                } catch (e) {
                    this.messages.add({ severity: 'error', summary: 'Suppression impossible', detail: apiError(e) });
                }
            }
        });
    }
}
