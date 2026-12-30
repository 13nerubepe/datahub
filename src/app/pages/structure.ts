import { DatePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { Members, Role, ROLES, SessionService, StructureInfo } from '@/app/core/session.service';
import { apiError } from '@/app/core/warehouse.api';
import { StructureBadge } from '@/app/layout/component/structure-badge';
import { StructureForm } from './structure-form';

@Component({
    imports: [FormsModule, ButtonModule, InputTextModule, MessageModule, SelectModule, StructureBadge, StructureForm, DatePipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">{{ service.isManager() ? 'Ma structure' : 'Mon compte' }}</h1>
        </div>
        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        }

        @if (service.isManager()) {
            @if (structure(); as s) {
                <form class="card" (ngSubmit)="save(s)">
                    <h2 class="text-xl font-semibold mb-5">Renseignements</h2>
                    <div class="flex flex-wrap items-center gap-4 mb-6">
                        <app-structure-badge [size]="64" />
                        <div>
                            <div class="flex flex-wrap gap-2">
                                <p-button type="button" label="Choisir un logo" severity="secondary" [outlined]="true" size="small" (onClick)="logo.click()" />
                                @if (s.logo) {
                                    <p-button type="button" label="Retirer le logo" severity="secondary" [text]="true" size="small" (onClick)="s.logo = null; save(s)" />
                                }
                            </div>
                            <input #logo type="file" accept="image/png,image/jpeg,image/webp" class="hidden" aria-label="Logo" (change)="setLogo(s, logo)" />
                            <p class="text-sm text-muted-color mt-2">PNG, JPEG ou WebP.</p>
                        </div>
                    </div>
                    <app-structure-form [value]="s" />
                    <p class="text-sm text-muted-color mt-4">Changer de domaine d'activité change les rapports proposés. Ceux que vous avez déjà créés sont gardés.</p>
                    <p-button type="submit" label="Enregistrer" icon="pi pi-check" styleClass="mt-5" [loading]="busy()" />
                </form>
            }

            <div class="card">
                <h2 class="text-xl font-semibold mb-1">Membres</h2>
                <p class="text-muted-color mb-4">Ils voient uniquement les données de cette structure.</p>
                @for (m of members()?.membres; track m.id) {
                    <div class="flex flex-wrap items-center gap-3 py-3 border-b border-surface">
                        <span class="grow min-w-48">
                            <span class="block font-medium">{{ m.nom }}{{ m.id === service.user()?.id ? ' (vous)' : '' }}</span>
                            <span class="block text-sm text-muted-color break-all">{{ m.email }}</span>
                        </span>
                        <p-select [options]="roles" optionLabel="label" optionValue="value" [ngModel]="m.role" (ngModelChange)="run(service.setRole(m.id, $event))" size="small" styleClass="w-40" [ariaLabel]="'Rôle de ' + m.nom" />
                        <p-button icon="pi pi-trash" severity="danger" [text]="true" [ariaLabel]="'Retirer ' + m.nom" [disabled]="m.id === service.user()?.id" (onClick)="remove(m)" />
                    </div>
                }
                @for (i of members()?.invitations; track i.id) {
                    <div class="flex flex-wrap items-center gap-3 py-3 border-b border-surface">
                        <span class="grow min-w-48">
                            <span class="block font-medium">{{ i.pour }}</span>
                            <span class="block text-sm text-muted-color">Invitation en attente, valable jusqu'au {{ i.expire_le | date: 'd MMMM' }}</span>
                        </span>
                        <span class="text-muted-color">{{ label(i.role) }}</span>
                        <p-button label="Annuler" severity="secondary" [text]="true" size="small" (onClick)="run(service.cancelInvitation(i.id))" />
                    </div>
                }

                <h3 class="font-semibold mt-6 mb-3">Inviter une personne</h3>
                <form class="flex flex-wrap items-end gap-3" (ngSubmit)="invite()">
                    <div class="field grow min-w-48">
                        <label for="who">Son nom ou son email</label>
                        <input pInputText id="who" name="who" maxlength="200" [(ngModel)]="who" />
                    </div>
                    <div class="field">
                        <label for="role">Rôle</label>
                        <p-select inputId="role" name="role" [options]="roles" optionLabel="label" optionValue="value" [(ngModel)]="role" styleClass="w-44" />
                    </div>
                    <p-button type="submit" label="Créer le lien" [disabled]="!who.trim()" />
                </form>
                <p class="text-sm text-muted-color mt-2">{{ help(role) }}.</p>
                @if (link()) {
                    <p-message severity="success" styleClass="mt-4">Envoyez ce lien à la personne, par exemple par WhatsApp. Il sert une seule fois, pendant 7 jours.</p-message>
                    <div class="flex flex-wrap gap-2 mt-3">
                        <input pInputText readonly class="grow min-w-48" aria-label="Lien d'invitation" [value]="link()" #field (focus)="field.select()" />
                        <p-button [label]="copied() ? 'Copié' : 'Copier'" [icon]="copied() ? 'pi pi-check' : 'pi pi-copy'" severity="secondary" [outlined]="true" (onClick)="copy(field)" />
                    </div>
                }
            </div>
        }

        <form class="card" (ngSubmit)="changePassword()">
            <h2 class="text-xl font-semibold mb-1">Mon mot de passe</h2>
            <p class="text-muted-color mb-4">{{ service.user()?.nom }}, {{ service.user()?.email }}</p>
            <input type="text" name="username" autocomplete="username" class="hidden" [value]="service.user()?.email ?? ''" />
            <div class="flex flex-wrap items-end gap-3">
                <div class="field">
                    <label for="old">Mot de passe actuel</label>
                    <input pInputText id="old" name="old" type="password" autocomplete="current-password" [(ngModel)]="old" />
                </div>
                <div class="field">
                    <label for="new">Nouveau mot de passe</label>
                    <input pInputText id="new" name="new" type="password" autocomplete="new-password" [(ngModel)]="fresh" />
                </div>
                <p-button type="submit" label="Changer" severity="secondary" [outlined]="true" [disabled]="!old || !fresh" />
            </div>
        </form>

        @if (service.isManager()) {
            <form class="card" (ngSubmit)="destroy()">
                <h2 class="text-xl font-semibold mb-1">Supprimer la structure</h2>
                <p class="text-muted-color mb-4">Ses données, ses rapports et les comptes de tous ses membres seront effacés de DataHub. C'est définitif. Vos bases et vos fichiers d'origine ne sont pas touchés.</p>
                <div class="flex flex-wrap items-end gap-3">
                    <div class="field">
                        <label for="confirm">Votre mot de passe, pour confirmer</label>
                        <input pInputText id="confirm" name="confirm" type="password" autocomplete="current-password" [(ngModel)]="confirmation" />
                    </div>
                    <p-button type="submit" label="Supprimer définitivement" severity="danger" [outlined]="true" [disabled]="!confirmation" />
                </div>
            </form>
        }
    `
})
export class StructurePage {
    service = inject(SessionService);
    private messages = inject(MessageService);
    private confirm = inject(ConfirmationService);

    roles = ROLES;
    structure = signal<StructureInfo | null>(null);
    members = signal<Members | null>(null);
    error = signal('');
    busy = signal(false);
    link = signal('');
    copied = signal(false);
    who = '';
    role: Role = 'lecteur';
    old = '';
    fresh = '';
    confirmation = '';

    label = (r: Role) => ROLES.find((x) => x.value === r)!.label;
    help = (r: Role) => ROLES.find((x) => x.value === r)!.help;

    constructor() {
        this.load();
    }

    private async load() {
        if (!this.service.isManager()) return;
        try {
            const [structure, members] = await Promise.all([this.service.readStructure(), this.service.members()]);
            this.structure.set(structure);
            this.members.set(members);
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    private fail(e: unknown) {
        this.messages.add({ severity: 'error', summary: 'Non enregistré', detail: apiError(e), life: 8000 });
    }

    async save(s: StructureInfo) {
        this.busy.set(true);
        try {
            await this.service.saveStructure(s);
            this.messages.add({ severity: 'success', summary: 'Structure enregistrée' });
        } catch (e) {
            this.fail(e);
        } finally {
            this.busy.set(false);
        }
    }

    /** L'image est réduite dans le navigateur : inutile d'envoyer une photo de plusieurs mégaoctets. */
    async setLogo(s: StructureInfo, field: HTMLInputElement) {
        const file = field.files?.[0];
        field.value = '';
        if (!file) return;
        try {
            const image = await createImageBitmap(file);
            const ratio = Math.min(1, 192 / Math.max(image.width, image.height));
            const canvas = document.createElement('canvas');
            canvas.width = Math.max(1, Math.round(image.width * ratio));
            canvas.height = Math.max(1, Math.round(image.height * ratio));
            canvas.getContext('2d')!.drawImage(image, 0, 0, canvas.width, canvas.height);
            s.logo = canvas.toDataURL('image/png');
        } catch {
            this.messages.add({ severity: 'error', summary: 'Image illisible', detail: 'Choisissez une image PNG, JPEG ou WebP.' });
            return;
        }
        await this.save(s);
    }

    async run(action: Promise<unknown>) {
        try {
            await action;
        } catch (e) {
            this.fail(e);
        }
        this.members.set(await this.service.members().catch(() => this.members()));
    }

    remove(m: Members['membres'][number]) {
        this.confirm.confirm({
            header: 'Retirer ce membre ?',
            message: `${m.nom} ne pourra plus ouvrir cet espace.`,
            acceptLabel: 'Retirer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: () => this.run(this.service.removeMember(m.id))
        });
    }

    async invite() {
        this.link.set('');
        this.copied.set(false);
        await this.run(
            this.service.invite(this.who, this.role).then(({ secret }) => {
                this.link.set(`${window.location.origin}/invitation/${secret}`);
                this.who = '';
            })
        );
    }

    async copy(field: HTMLInputElement) {
        field.select();
        try {
            await navigator.clipboard.writeText(field.value);
            this.copied.set(true);
        } catch {
            this.messages.add({ severity: 'info', summary: 'Lien sélectionné', detail: 'Copiez-le avec Ctrl + C.' });
        }
    }

    async changePassword() {
        try {
            await this.service.changePassword(this.old, this.fresh);
            this.old = this.fresh = '';
            this.messages.add({ severity: 'success', summary: 'Mot de passe changé' });
        } catch (e) {
            this.fail(e);
        }
    }

    async destroy() {
        try {
            await this.service.deleteStructure(this.confirmation);
            this.service.open('/connexion');
        } catch (e) {
            this.fail(e);
        }
    }
}
