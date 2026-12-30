import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { TagModule } from 'primeng/tag';
import { SyncService } from '@/app/core/sync.service';
import { apiError, Level, Recipe, WarehouseApi } from '@/app/core/warehouse.api';
import { LevelMark } from '@/app/layout/component/level-mark';

@Component({
    imports: [RouterLink, ButtonModule, LevelMark, MessageModule, TagModule],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Traitement</h1>
            @if (copied()) {
                <a pButton severity="secondary" [outlined]="true" routerLink="/assistant"><i class="pi pi-sparkles"></i> Demander à l'IA</a>
            }
        </div>
        <p class="page-intro">Les copies de la page Sources forment le niveau Bronze. Nettoyez-les en Silver, puis résumez-les en Gold.</p>

        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Chargement…</p>
        } @else if (!copied()) {
            <div class="card">
                <p class="mb-6">Commencez par choisir les tables à copier. Vous pouvez aussi charger un exemple complet de ventes, puis le modifier.</p>
                <div class="flex flex-wrap gap-2">
                    <a pButton routerLink="/sources">Choisir les tables</a>
                    <p-button label="Charger l'exemple" severity="secondary" [outlined]="true" [loading]="sync.running()" (onClick)="example()" />
                </div>
            </div>
        } @else {
            @for (level of levels; track level.id) {
                <div class="card">
                    <div class="flex flex-wrap items-center justify-between gap-3">
                        <h2 class="flex items-center gap-3 text-xl font-semibold"><app-level-mark [level]="level.id" />{{ level.label }}</h2>
                        @if (level.id === 'silver' || byLevel('silver').length) {
                            <a pButton size="small" routerLink="/traitement/nouvelle-table" [queryParams]="{ niveau: level.id }"><i class="pi pi-plus"></i> Nouvelle table {{ level.label }}</a>
                        }
                    </div>
                    <p class="text-muted-color mt-1 mb-4">{{ level.help }}</p>
                    @for (r of byLevel(level.id); track r.nom) {
                        <div class="flex items-start justify-between gap-4 py-4 border-t border-surface">
                            <div class="min-w-0">
                                <a [routerLink]="['/traitement', r.nom]" class="font-semibold text-primary hover:underline">{{ r.nom }}</a>
                                <p class="text-sm text-muted-color mt-1 mb-2">Depuis {{ origins(r) }}</p>
                                <div class="flex flex-wrap gap-2">
                                    @for (c of r.colonnes; track c.nom) {
                                        <p-tag severity="secondary" [value]="c.nom" />
                                    }
                                </div>
                            </div>
                            <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'Supprimer ' + r.nom" (onClick)="remove(r)" />
                        </div>
                    } @empty {
                        <p class="text-muted-color m-0">{{ level.id === 'silver' || byLevel('silver').length ? 'Aucune table pour le moment.' : 'Créez d’abord une table Silver.' }}</p>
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

    levels: { id: Level; label: string; help: string }[] = [
        { id: 'silver', label: 'Silver', help: 'Données nettoyées, au même format et réunies entre les sources.' },
        { id: 'gold', label: 'Gold', help: 'Résumés prêts à analyser : sommes, moyennes et nombres par mois, produit, client…' }
    ];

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

    byLevel = (level: Level) => this.recipes().filter((r) => r.niveau === level);
    origins = (r: Recipe) => [...new Set(r.origines.flatMap((o) => [o.table, ...o.jointures.map((j) => j.table)]))].map((t) => t.replace('silver/', '').replace('/', ' › ')).join(', ');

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
