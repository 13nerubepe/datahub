import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TableModule } from 'primeng/table';
import { TagModule } from 'primeng/tag';
import { TextareaModule } from 'primeng/textarea';
import { FileSizePipe } from '@/app/core/file-size.pipe';
import { apiError } from '@/app/core/warehouse.api';
import { Customer, FollowUp, PlatformApi, Status } from './platform.api';

const STATUS: Record<Status, { label: string; severity: 'success' | 'warn' | 'danger' }> = {
    active: { label: 'Active', severity: 'success' },
    en_attente: { label: 'En attente', severity: 'warn' },
    suspendue: { label: 'Suspendue', severity: 'danger' }
};

@Component({
    selector: 'app-platform-customers',
    imports: [FormsModule, ButtonModule, DialogModule, InputTextModule, MessageModule, SelectModule, TableModule, TagModule, TextareaModule, DatePipe, FileSizePipe],
    template: `
        <h1 class="text-2xl font-semibold">Structures</h1>
        <p class="page-intro">Vous gérez leur accès et leur offre. Leurs données ne sont pas visibles d'ici.</p>
        @if (error()) {
            <p-message severity="error" styleClass="mb-5">{{ error() }}</p-message>
        }
        <div class="card">
            <div class="flex flex-wrap gap-3 mb-4">
                <input pInputText type="search" class="grow" placeholder="Rechercher un nom, une ville, un métier ou un email" aria-label="Rechercher" [ngModel]="search()" (ngModelChange)="search.set($event)" />
                <p-select [options]="filters" optionLabel="label" optionValue="value" [ngModel]="status()" (ngModelChange)="status.set($event)" ariaLabel="Statut" styleClass="w-52" />
            </div>
            <p-table [value]="shown()" [paginator]="shown().length > 15" [rows]="15" [tableStyle]="{ 'min-width': '56rem' }">
                <ng-template #header>
                    <tr>
                        <th pSortableColumn="nom">Structure <p-sortIcon field="nom" /></th>
                        <th>Statut</th>
                        <th pSortableColumn="suivi.offre">Offre <p-sortIcon field="suivi.offre" /></th>
                        <th pSortableColumn="membres" class="text-right!">Membres <p-sortIcon field="membres" /></th>
                        <th pSortableColumn="octets" class="text-right!">Espace <p-sortIcon field="octets" /></th>
                        <th pSortableColumn="derniere_activite">Dernière activité <p-sortIcon field="derniere_activite" /></th>
                        <th></th>
                    </tr>
                </ng-template>
                <ng-template #body let-c>
                    <tr>
                        <td>
                            <span class="block font-medium">{{ c.nom }}</span>
                            <span class="block text-sm text-muted-color">{{ c.secteur }}{{ c.ville ? ', ' + c.ville : '' }}</span>
                        </td>
                        <td><p-tag [severity]="info(c).severity" [value]="info(c).label" /></td>
                        <td>
                            <span class="block">{{ c.suivi.offre || '–' }}</span>
                            @if (c.suivi.echeance) {
                                <span class="block text-sm" [class.text-red-500]="late(c)" [class.text-muted-color]="!late(c)">{{ late(c) ? 'Échue le' : "Jusqu'au" }} {{ c.suivi.echeance | date: 'd MMM y' }}</span>
                            }
                        </td>
                        <td class="text-right! tabular-nums">{{ c.membres }}</td>
                        <td class="text-right! whitespace-nowrap">{{ c.octets | fileSize }}</td>
                        <td class="whitespace-nowrap">{{ c.derniere_activite ? (c.derniere_activite | date: 'd MMM y') : '–' }}</td>
                        <td class="text-right! whitespace-nowrap">
                            @if (c.suivi.statut === 'en_attente') {
                                <p-button label="Accepter" size="small" (onClick)="accept(c)" />
                            }
                            <p-button label="Gérer" size="small" severity="secondary" [outlined]="true" styleClass="ml-2" (onClick)="manage(c)" />
                        </td>
                    </tr>
                </ng-template>
                <ng-template #emptymessage>
                    <tr>
                        <td colspan="7" class="text-muted-color">{{ customers().length ? 'Aucune structure ne correspond.' : 'Aucune structure inscrite pour le moment.' }}</td>
                    </tr>
                </ng-template>
            </p-table>
        </div>

        <p-dialog [visible]="!!open()" (visibleChange)="open.set(null)" [modal]="true" [draggable]="false" [dismissableMask]="true" [header]="open()?.nom ?? ''" [style]="{ width: '44rem', maxWidth: '94vw' }">
            @if (open(); as c) {
                <dl class="facts">
                    @for (f of facts(c); track f.label) {
                        <div>
                            <dt>{{ f.label }}</dt>
                            <dd>{{ f.value }}</dd>
                        </div>
                    }
                    <div>
                        <dt>Inscrite le</dt>
                        <dd>{{ c.creee_le | date: 'd MMMM y' }}</dd>
                    </div>
                </dl>

                <form (ngSubmit)="save(c)" class="mt-6">
                    <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
                        <div class="field">
                            <label for="f-status">Statut</label>
                            <p-select inputId="f-status" name="f-status" [options]="statuses" optionLabel="label" optionValue="value" appendTo="body" [(ngModel)]="follow.statut" />
                        </div>
                        <div class="field">
                            <label for="f-offer">Offre</label>
                            <p-select inputId="f-offer" name="f-offer" [options]="offers()" optionLabel="label" optionValue="value" appendTo="body" [(ngModel)]="follow.offre" />
                        </div>
                        <div class="field">
                            <label for="f-date">Échéance (facultatif)</label>
                            <input pInputText id="f-date" name="f-date" type="date" [(ngModel)]="follow.echeance" />
                        </div>
                        @if (follow.statut !== 'active') {
                            <div class="field md:col-span-3">
                                <label for="f-reason">Message montré à la structure</label>
                                <input pInputText id="f-reason" name="f-reason" maxlength="500" [(ngModel)]="follow.motif" />
                            </div>
                        }
                        <div class="field md:col-span-3">
                            <label for="f-note">Notes, pour vous seul</label>
                            <textarea pTextarea id="f-note" name="f-note" rows="3" maxlength="2000" placeholder="Paiements reçus, échanges, rendez-vous" [(ngModel)]="follow.note"></textarea>
                        </div>
                    </div>
                    <p class="text-sm text-muted-color mt-3">Une échéance dépassée est signalée, mais ne ferme pas l'espace : c'est vous qui décidez.</p>
                    <p-button type="submit" label="Enregistrer" icon="pi pi-check" styleClass="mt-4" [loading]="busy()" />
                </form>

                <h3 class="font-semibold mt-8 mb-2">Mot de passe oublié</h3>
                <p class="text-sm text-muted-color mb-3">Vérifiez d'abord que vous parlez bien à cette personne, par exemple en l'appelant. La structure verra dans son journal que vous avez créé ce lien.</p>
                @for (r of c.responsables; track r.id) {
                    <div class="flex flex-wrap items-center gap-3 py-2">
                        <span class="grow">{{ r.nom }}, {{ r.email }}</span>
                        <p-button label="Créer un lien" severity="secondary" [outlined]="true" size="small" (onClick)="reset(c, r.id)" />
                    </div>
                }
                @if (link()) {
                    <input pInputText readonly class="w-full mt-2" aria-label="Lien de nouveau mot de passe" [value]="link()" #field (focus)="field.select()" />
                    <p class="text-sm text-muted-color mt-1">Il sert une seule fois, pendant 2 jours.</p>
                }

                <h3 class="font-semibold mt-8 mb-2">Supprimer la structure</h3>
                <p class="text-sm text-muted-color mb-3">Ses données, ses rapports et ses comptes seront effacés pour toujours. Pour la fermer en gardant ses données, choisissez plutôt le statut « Suspendue ».</p>
                <form class="flex flex-wrap items-end gap-3" (ngSubmit)="remove(c)">
                    <div class="field">
                        <label for="d-name">Nom exact de la structure</label>
                        <input pInputText id="d-name" name="d-name" autocomplete="off" [(ngModel)]="confirmName" />
                    </div>
                    <div class="field">
                        <label for="d-password">Votre mot de passe</label>
                        <input pInputText id="d-password" name="d-password" type="password" autocomplete="current-password" [(ngModel)]="confirmPassword" />
                    </div>
                    <p-button type="submit" label="Supprimer" severity="danger" [outlined]="true" [disabled]="confirmName !== c.nom || !confirmPassword" />
                </form>
            }
        </p-dialog>
    `
})
export class PlatformCustomers {
    private api = inject(PlatformApi);
    private messages = inject(MessageService);

    statuses = (Object.keys(STATUS) as Status[]).map((value) => ({ value, label: STATUS[value].label }));
    filters = [{ value: '', label: 'Tous les statuts' }, ...this.statuses, { value: 'echue', label: 'Offre échue' }];

    customers = signal<Customer[]>([]);
    offers = signal<{ label: string; value: string }[]>([]);
    search = signal('');
    status = signal('');
    open = signal<Customer | null>(null);
    link = signal('');
    error = signal('');
    busy = signal(false);
    follow!: FollowUp;
    confirmName = '';
    confirmPassword = '';

    info = (c: Customer) => STATUS[c.suivi.statut];
    late = (c: Customer) => !!c.suivi.echeance && c.suivi.echeance < new Date().toLocaleDateString('sv');
    shown = computed(() => {
        const term = this.search().trim().toLowerCase();
        const status = this.status();
        return this.customers().filter(
            (c) =>
                (!status || (status === 'echue' ? this.late(c) : c.suivi.statut === status)) &&
                (!term || [c.nom, c.ville, c.secteur, c.precision, c.email, ...c.responsables.flatMap((r) => [r.nom, r.email])].some((t) => t?.toLowerCase().includes(term)))
        );
    });

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const [customers, settings] = await Promise.all([this.api.customers(), this.api.settings()]);
            this.customers.set(customers);
            this.offers.set([{ label: 'Aucune, sans limite', value: '' }, ...settings.offres.map((o) => ({ label: o.prix ? `${o.nom}, ${o.prix}` : o.nom, value: o.nom }))]);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    facts(c: Customer) {
        return [
            { label: 'Activité', value: c.precision || c.secteur },
            { label: 'Forme juridique', value: c.forme },
            { label: 'Ville', value: [c.ville, c.pays].filter(Boolean).join(', ') },
            { label: 'Téléphone', value: c.telephone },
            { label: 'Email', value: c.email },
            { label: 'Effectif', value: c.effectif },
            { label: 'Agences ou sites', value: c.sites?.toString() ?? '' }
        ].filter((f) => f.value);
    }

    manage(c: Customer) {
        this.follow = { ...c.suivi };
        this.link.set('');
        this.confirmName = this.confirmPassword = '';
        this.open.set(c);
    }

    private async act(action: () => Promise<unknown>, done: string, close = true) {
        this.busy.set(true);
        try {
            await action();
            this.messages.add({ severity: 'success', summary: done });
            if (close) this.open.set(null);
            await this.load();
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Non enregistré', detail: apiError(e), life: 9000 });
        } finally {
            this.busy.set(false);
        }
    }

    accept = (c: Customer) => this.act(() => this.api.follow(c.id, { ...c.suivi, statut: 'active' }), `${c.nom} peut maintenant utiliser son espace`);
    save = (c: Customer) => this.act(() => this.api.follow(c.id, { ...this.follow, motif: this.follow.statut === 'active' ? '' : this.follow.motif, echeance: this.follow.echeance ?? '' }), 'Structure mise à jour');
    remove = (c: Customer) => this.act(() => this.api.remove(c.id, this.confirmName, this.confirmPassword), `${c.nom} a été supprimée`);

    async reset(c: Customer, member: string) {
        try {
            const { secret } = await this.api.resetLink(c.id, member);
            this.link.set(`${window.location.origin}/nouveau-mot-de-passe/${secret}`);
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Lien non créé', detail: apiError(e), life: 9000 });
        }
    }
}
