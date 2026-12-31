import { inject, Injectable } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { apiError, WarehouseApi } from './warehouse.api';

/** Supprime une source ou un fichier envoyé, après avoir dit ce qui disparaîtra avec. */
@Injectable({ providedIn: 'root' })
export class SourceRemoval {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);

    async remove(source: string, label: string, done: () => unknown, file?: string) {
        let tables;
        try {
            tables = await firstValueFrom(this.api.dependents(source, file));
        } catch (e) {
            return this.failed(e);
        }
        const names = tables.map((t) => t.nom);
        const list = names.length > 6 ? `${names.slice(0, 6).join(', ')} et ${names.length - 6} autres` : names.join(', ');
        const cost =
            names.length === 1
                ? ` Cette table en dépend et sera supprimée aussi : ${list}, avec ses graphiques. Pour la garder, changez d'abord ses données dans Traitement.`
                : names.length
                  ? ` Ces ${names.length} tables en dépendent et seront supprimées aussi : ${list}, avec leurs graphiques. Pour en garder une, changez d'abord ses données dans Traitement.`
                  : '';
        this.confirm.confirm({
            header: file ? 'Supprimer ce fichier ?' : 'Supprimer cette source ?',
            message: `« ${label} » et ses copies seront effacés de DataHub. ${file ? "Le fichier d'origine sur votre ordinateur" : "La source d'origine"} ne change pas.${cost}`,
            acceptLabel: names.length ? 'Tout supprimer' : 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: async () => {
                try {
                    await firstValueFrom(file ? this.api.deleteFile(file) : this.api.deleteSource(source));
                    this.messages.add({ severity: 'success', summary: `« ${label} » supprimé de DataHub` });
                    await done();
                } catch (e) {
                    this.failed(e);
                }
            }
        });
    }

    private failed(e: unknown) {
        this.messages.add({ severity: 'error', summary: 'Rien n’a été supprimé', detail: apiError(e), life: 9000 });
    }
}
