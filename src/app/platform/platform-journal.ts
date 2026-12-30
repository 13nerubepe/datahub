import { Component, inject, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { Activity } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { ActivityList } from '@/app/pages/activity-list';
import { PlatformApi } from './platform.api';

@Component({
    selector: 'app-platform-journal',
    imports: [ActivityList, ButtonModule, MessageModule],
    template: `
        <h1 class="text-2xl font-semibold">Journal</h1>
        <p class="page-intro">Ce qui a été fait depuis cette administration, sur un an. Chaque structure a son propre journal, visible d'elle seule.</p>
        @if (error()) {
            <p-message severity="error" styleClass="mb-5">{{ error() }}</p-message>
        }
        <div class="card">
            <app-activity-list [items]="items()" />
            @if (more()) {
                <p-button label="Voir plus ancien" severity="secondary" [text]="true" styleClass="mt-3" (onClick)="load()" />
            }
        </div>
    `
})
export class PlatformJournal {
    private api = inject(PlatformApi);
    items = signal<Activity[]>([]);
    more = signal(false);
    error = signal('');

    constructor() {
        this.load();
    }

    async load() {
        try {
            const page = await this.api.activity(this.items().at(-1)?.id);
            this.items.update((all) => [...all, ...page]);
            this.more.set(page.length === 50);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }
}
