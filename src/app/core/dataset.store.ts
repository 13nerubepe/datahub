import { computed, inject, Injectable, signal } from '@angular/core';
import { Dataset } from './dataset.model';
import { SessionService } from './session.service';

const DB_VERSION = 1;

/**
 * Catalogue des jeux de données, enregistré dans le navigateur (IndexedDB).
 * Pour passer à un serveur, seules les méthodes de cette classe sont à remplacer par des appels HTTP.
 */
@Injectable({ providedIn: 'root' })
export class DatasetStore {
    /** Chaque structure a ses propres jeux de données, même sur un ordinateur partagé. */
    private espace = inject(SessionService).structure()?.espace ?? 'entrepot';
    private db?: Promise<IDBDatabase>;
    private items = signal<Dataset[]>([]);

    readonly datasets = this.items.asReadonly();
    readonly loaded = signal(false);
    readonly error = signal('');
    readonly categories = computed(() => [...new Set(this.items().map((d) => d.category))].sort((a, b) => a.localeCompare(b, 'fr')));

    readonly stats = computed(() => {
        const list = this.items();
        const sum = (pick: (d: Dataset) => number) => list.reduce((total, d) => total + pick(d), 0);
        const cells = sum((d) => d.rowCount * d.columns.length);
        const missing = sum((d) => d.columns.reduce((t, c) => t + c.missing, 0));
        return [
            { label: 'Jeux de données', value: list.length.toLocaleString('fr') },
            { label: 'Lignes au total', value: sum((d) => d.rowCount).toLocaleString('fr') },
            { label: 'Catégories', value: this.categories().length.toLocaleString('fr') },
            { label: 'Cellules remplies', value: cells ? (1 - missing / cells).toLocaleString('fr', { style: 'percent', maximumFractionDigits: 1 }) : '–' }
        ];
    });

    constructor() {
        this.refresh();
    }

    async refresh() {
        try {
            const db = await this.open();
            const all = await this.request<Dataset[]>(db.transaction('datasets').objectStore('datasets').getAll());
            this.items.set(all.sort((a, b) => b.createdAt.localeCompare(a.createdAt)));
            this.error.set('');
        } catch {
            this.error.set('Impossible de lire les données enregistrées dans ce navigateur. La navigation privée peut en être la cause.');
        } finally {
            this.loaded.set(true);
        }
    }

    async rows(id: string): Promise<string[][]> {
        const db = await this.open();
        return (await this.request<string[][] | undefined>(db.transaction('rows').objectStore('rows').get(id))) ?? [];
    }

    async add(data: Omit<Dataset, 'id' | 'createdAt'>, rows: string[][]): Promise<Dataset> {
        const dataset: Dataset = { ...data, id: Date.now().toString(36) + Math.random().toString(36).slice(2, 8), createdAt: new Date().toISOString() };
        await this.write((tx) => {
            tx.objectStore('datasets').add(dataset);
            tx.objectStore('rows').add(rows, dataset.id);
        });
        this.items.update((list) => [dataset, ...list]);
        return dataset;
    }

    async remove(id: string) {
        await this.write((tx) => {
            tx.objectStore('datasets').delete(id);
            tx.objectStore('rows').delete(id);
        });
        this.items.update((list) => list.filter((d) => d.id !== id));
    }

    private open(): Promise<IDBDatabase> {
        return (this.db ??= new Promise((resolve, reject) => {
            const request = indexedDB.open(this.espace === 'entrepot' ? 'datahub' : `datahub-${this.espace}`, DB_VERSION);
            request.onupgradeneeded = () => {
                request.result.createObjectStore('datasets', { keyPath: 'id' });
                request.result.createObjectStore('rows');
            };
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        }));
    }

    private request<T>(request: IDBRequest): Promise<T> {
        return new Promise((resolve, reject) => {
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        });
    }

    private async write(action: (tx: IDBTransaction) => void): Promise<void> {
        const tx = (await this.open()).transaction(['datasets', 'rows'], 'readwrite');
        return new Promise((resolve, reject) => {
            tx.oncomplete = () => resolve();
            tx.onerror = tx.onabort = () => reject(tx.error);
            action(tx);
        });
    }
}
