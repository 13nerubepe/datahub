import { computed, inject, Injectable, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { MessageService } from 'primeng/api';
import { apiError, Sync, SyncMode, WarehouseApi } from './warehouse.api';

/** Lance les synchronisations et suit leur avancement, même quand on change de page. */
@Injectable({ providedIn: 'root' })
export class SyncService {
    private api = inject(WarehouseApi);
    private messages = inject(MessageService);

    readonly history = signal<Sync[]>([]);
    private busy = signal(false);
    readonly running = computed(() => this.busy() || this.history()[0]?.statut === 'en_cours');

    async refresh() {
        this.history.set(await firstValueFrom(this.api.syncs()));
    }

    /** Renvoie la synchronisation terminée, ou null si elle n'a pas pu être lancée ou suivie. */
    async run(mode: SyncMode): Promise<Sync | null> {
        if (this.running()) return null;
        this.busy.set(true);
        try {
            await this.refresh();
            const previous = this.history()[0]?.id ?? 0;
            await firstValueFrom(this.api.start(mode));
            for (;;) {
                await new Promise((resolve) => setTimeout(resolve, 500));
                await this.refresh();
                const last = this.history()[0];
                if (last && last.id > previous && last.statut !== 'en_cours') {
                    this.notify(last);
                    return last;
                }
            }
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Opération interrompue', detail: apiError(e), life: 8000 });
            return null;
        } finally {
            this.busy.set(false);
        }
    }

    private notify(sync: Sync) {
        const warnings = Object.entries(sync.detail.tables).flatMap(([name, t]) => t.avertissements.map((w) => `${name}, ${w}`));
        if (sync.statut !== 'reussie') this.messages.add({ severity: 'error', summary: 'Échec, rien n’a été modifié', detail: sync.message ?? '', life: 10000 });
        else if (warnings.length) this.messages.add({ severity: 'warn', summary: 'Terminé avec des points à vérifier', detail: warnings.join('\n'), life: 10000 });
        else this.messages.add({ severity: 'success', summary: sync.mode === 'construction' ? 'Tables construites' : 'Copie terminée' });
    }
}
