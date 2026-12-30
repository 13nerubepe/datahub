import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { MessageModule } from 'primeng/message';
import { FileSizePipe } from '@/app/core/file-size.pipe';
import { SyncService } from '@/app/core/sync.service';
import { apiError, SentFile, WarehouseApi } from '@/app/core/warehouse.api';

@Component({
    imports: [RouterLink, ButtonModule, MessageModule, FileSizePipe, DatePipe],
    template: `
        <a routerLink="/sources" class="back-link"><i class="pi pi-angle-left"></i>Toutes les sources</a>
        <div class="page-head"><h1 class="text-2xl font-semibold">Envoyer des fichiers</h1></div>
        <p class="page-intro">Vos fichiers sont rangés dans l'espace de votre structure. Pour mettre un fichier à jour, envoyez-le de nouveau sous le même nom.</p>

        <div class="card">
            <label
                class="flex flex-col items-center gap-2 p-8 border-2 border-dashed rounded-border cursor-pointer text-center focus-within:border-primary"
                [class.border-primary]="over()"
                (dragover)="$event.preventDefault(); over.set(true)"
                (dragleave)="over.set(false)"
                (drop)="$event.preventDefault(); over.set(false); send($event.dataTransfer?.files)"
            >
                <i class="pi text-primary" [class.pi-upload]="!busy()" [class.pi-spin]="busy()" [class.pi-spinner]="busy()" style="font-size: 1.75rem"></i>
                <span class="font-medium">{{ busy() || 'Choisissez vos fichiers, ou déposez-les ici' }}</span>
                <span class="text-sm text-muted-color">Excel (.xlsx), CSV, Parquet ou JSON. La première ligne doit contenir le nom des colonnes.</span>
                <input #field type="file" multiple accept=".xlsx,.xlsm,.csv,.tsv,.txt,.parquet,.json" class="sr-only" [disabled]="!!busy()" (change)="send(field.files); field.value = ''" />
            </label>

            @for (e of errors(); track $index) {
                <p-message severity="error" styleClass="mt-4">{{ e }}</p-message>
            }
            @if (skipped().length) {
                <p-message severity="info" styleClass="mt-4">Colonnes personnelles non copiées : {{ skipped().join(', ') }}. Vous pouvez changer ce choix dans la page Sources.</p-message>
            }
            @if (ready()) {
                <div class="flex flex-wrap gap-2 mt-6">
                    <a pButton routerLink="/rapports">Préparer mes rapports</a>
                    <a pButton severity="secondary" [outlined]="true" routerLink="/sources" fragment="fichiers">Voir les colonnes copiées</a>
                </div>
            }
        </div>

        @if (files().length) {
            <div class="card">
                <h2 class="text-xl font-semibold mb-2">Fichiers envoyés</h2>
                @for (f of files(); track f.nom) {
                    <div class="flex items-center gap-4 py-3 border-b border-surface last:border-0">
                        <span class="grow min-w-0">
                            <span class="block font-medium break-all">{{ f.nom }}</span>
                            <span class="flex flex-wrap gap-x-4 text-sm text-muted-color"
                                ><span>{{ f.taille | fileSize }}</span
                                ><span>envoyé le {{ f.ajoute_le | date: "d MMMM y 'à' HH:mm" }}</span></span
                            >
                        </span>
                        <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'Retirer ' + f.nom" (onClick)="remove(f)" />
                    </div>
                }
            </div>
        }
    `
})
export class Files {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);
    private sync = inject(SyncService);

    files = signal<SentFile[]>([]);
    over = signal(false);
    busy = signal('');
    errors = signal<string[]>([]);
    skipped = signal<string[]>([]);
    ready = signal(false);

    constructor() {
        this.load();
    }

    private async load() {
        try {
            this.files.set(await firstValueFrom(this.api.files()));
        } catch (e) {
            this.errors.set([apiError(e)]);
        }
    }

    async send(list?: FileList | null) {
        const chosen = [...(list ?? [])];
        if (!chosen.length || this.busy()) return;
        this.errors.set([]);
        this.skipped.set([]);
        this.ready.set(false);
        let sent = 0;
        for (const file of chosen) {
            this.busy.set(`Envoi de ${file.name}…`);
            try {
                const { ecartees } = await firstValueFrom(this.api.sendFile(file));
                this.skipped.update((s) => [...new Set([...s, ...ecartees])]);
                sent++;
            } catch (e) {
                this.errors.update((all) => [...all, `${file.name} : ${apiError(e)}`]);
            }
        }
        await this.load();
        if (sent) {
            this.busy.set('Copie dans votre espace…');
            this.ready.set((await this.sync.run('nouveautes'))?.statut === 'reussie');
        }
        this.busy.set('');
    }

    remove(file: SentFile) {
        this.confirm.confirm({
            header: 'Retirer ce fichier ?',
            message: `« ${file.nom} » et sa copie seront effacés de votre espace. Le fichier sur votre ordinateur n'est pas touché.`,
            acceptLabel: 'Retirer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(this.api.deleteFile(file.nom));
                    await this.load();
                } catch (e) {
                    this.messages.add({ severity: 'error', summary: 'Fichier encore utilisé', detail: apiError(e), life: 9000 });
                }
            }
        });
    }
}
