import { DecimalPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { TextareaModule } from 'primeng/textarea';
import { decodeCsv, parseCsv, profileColumns } from '@/app/core/csv';
import { ColumnProfile, ParsedCsv } from '@/app/core/dataset.model';
import { DatasetStore } from '@/app/core/dataset.store';

const MAX_SIZE = 20 * 1024 * 1024;

@Component({
    imports: [FormsModule, ButtonModule, InputTextModule, MessageModule, TableModule, TagModule, TextareaModule, DecimalPipe],
    template: `
        <div class="page-head"><h1 class="text-2xl font-semibold">Importer un jeu de données</h1></div>
        <div class="card">
            <label
                class="flex flex-col items-center gap-2 p-8 border-2 border-dashed rounded-border cursor-pointer text-center focus-within:border-primary"
                [class.border-primary]="dragging()"
                [class.border-surface]="!dragging()"
                (dragover)="$event.preventDefault(); dragging.set(true)"
                (dragleave)="dragging.set(false)"
                (drop)="drop($event)"
            >
                <i class="pi pi-file-import text-primary" style="font-size: 2rem"></i>
                <span class="font-medium">{{ file()?.name ?? 'Déposez un fichier CSV ici ou cliquez pour le choisir' }}</span>
                <span class="text-sm text-muted-color">20 Mo maximum, avec les noms de colonnes sur la première ligne</span>
                <input type="file" accept=".csv,.tsv,.txt,text/csv" class="sr-only" (change)="pick($event)" />
            </label>

            @if (error()) {
                <p-message severity="error" styleClass="mt-4">{{ error() }}</p-message>
            }

            @if (parsed(); as csv) {
                <form class="grid grid-cols-1 md:grid-cols-2 gap-4 mt-6" (ngSubmit)="save()">
                    <div class="flex flex-col gap-2">
                        <label for="name">Nom</label>
                        <input pInputText id="name" name="name" required maxlength="120" [(ngModel)]="name" />
                    </div>
                    <div class="flex flex-col gap-2">
                        <label for="category">Catégorie</label>
                        <input pInputText id="category" name="category" maxlength="60" list="categories" placeholder="Non classé" [(ngModel)]="category" />
                        <datalist id="categories">
                            @for (c of store.categories(); track c) {
                                <option [value]="c"></option>
                            }
                        </datalist>
                    </div>
                    <div class="flex flex-col gap-2 md:col-span-2">
                        <label for="description">Description (facultatif)</label>
                        <textarea pTextarea id="description" name="description" rows="2" maxlength="500" [(ngModel)]="description"></textarea>
                    </div>
                    <div class="md:col-span-2">
                        <p-button type="submit" label="Enregistrer" icon="pi pi-check" [loading]="saving()" [disabled]="!name().trim()" />
                    </div>
                </form>

                <h2 class="text-xl font-semibold mt-8 mb-1">Aperçu</h2>
                <p class="text-muted-color mb-4">{{ csv.rows.length | number }} lignes, {{ csv.headers.length }} colonnes. Les 5 premières lignes sont affichées.</p>
                <p-table [value]="csv.rows.slice(0, 5)" [scrollable]="true">
                    <ng-template #header>
                        <tr>
                            @for (column of columns(); track $index) {
                                <th class="whitespace-nowrap">{{ column.name }} <p-tag severity="secondary" [value]="column.type" styleClass="ml-1" /></th>
                            }
                        </tr>
                    </ng-template>
                    <ng-template #body let-row>
                        <tr>
                            @for (cell of row; track $index) {
                                <td class="whitespace-nowrap max-w-80 truncate">{{ cell }}</td>
                            }
                        </tr>
                    </ng-template>
                </p-table>
            }
        </div>
    `
})
export class DatasetImport {
    store = inject(DatasetStore);
    private router = inject(Router);
    private messages = inject(MessageService);

    file = signal<File | null>(null);
    parsed = signal<ParsedCsv | null>(null);
    columns = signal<ColumnProfile[]>([]);
    error = signal('');
    dragging = signal(false);
    saving = signal(false);
    name = signal('');
    category = signal('');
    description = signal('');

    pick(event: Event) {
        const input = event.target as HTMLInputElement;
        const file = input.files?.[0];
        input.value = '';
        if (file) this.read(file);
    }

    drop(event: DragEvent) {
        event.preventDefault();
        this.dragging.set(false);
        const file = event.dataTransfer?.files[0];
        if (file) this.read(file);
    }

    private async read(file: File) {
        this.error.set('');
        this.parsed.set(null);
        this.file.set(null);
        if (!/\.(csv|tsv|txt)$/i.test(file.name)) {
            this.error.set("Ce fichier n'est pas un CSV. Depuis Excel, utilisez « Enregistrer sous », puis le format CSV.");
            return;
        }
        if (file.size > MAX_SIZE) {
            this.error.set('Ce fichier dépasse 20 Mo. Découpez-le en plusieurs parties.');
            return;
        }
        try {
            const csv = parseCsv(decodeCsv(await file.arrayBuffer()));
            this.columns.set(profileColumns(csv.headers, csv.rows));
            this.parsed.set(csv);
            this.file.set(file);
            this.name.set(file.name.replace(/\.[^.]+$/, ''));
        } catch (e) {
            this.error.set(e instanceof Error ? e.message : 'Lecture du fichier impossible.');
        }
    }

    async save() {
        const csv = this.parsed();
        const file = this.file();
        if (!csv || !file || !this.name().trim() || this.saving()) return;
        this.saving.set(true);
        try {
            const dataset = await this.store.add(
                {
                    name: this.name().trim(),
                    category: this.category().trim() || 'Non classé',
                    description: this.description().trim(),
                    fileName: file.name,
                    fileSize: file.size,
                    rowCount: csv.rows.length,
                    columns: this.columns()
                },
                csv.rows
            );
            this.messages.add({ severity: 'success', summary: 'Jeu de données importé', detail: dataset.name });
            await this.router.navigate(['/jeux', dataset.id]);
        } catch {
            this.error.set("L'enregistrement a échoué. L'espace de stockage du navigateur est peut-être plein.");
        } finally {
            this.saving.set(false);
        }
    }
}
