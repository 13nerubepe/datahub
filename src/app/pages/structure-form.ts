import { Component, computed, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { InputTextModule } from 'primeng/inputtext';
import { SelectModule } from 'primeng/select';
import { Sector, SessionService, StructureInfo } from '@/app/core/session.service';

const LEGAL_FORMS = ['Établissement (entreprise individuelle)', 'SARL', 'SARL unipersonnelle', 'SA', 'SAS', 'GIE', 'Coopérative', 'Association', 'ONG', 'Établissement public', 'Administration publique', 'Projet en création', 'Autre'];
const SIZES = ['1 personne', '2 à 9', '10 à 49', '50 à 249', '250 et plus'];

/** Renseignements sur la structure, demandés à l'inscription puis modifiables. */
@Component({
    selector: 'app-structure-form',
    imports: [FormsModule, InputTextModule, SelectModule],
    template: `
        <div class="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5">
            <div class="field">
                <label for="s-name">Nom de la structure</label>
                <input pInputText id="s-name" name="s-name" maxlength="100" autocomplete="organization" [(ngModel)]="value().nom" />
            </div>
            <div class="field">
                <label for="s-sector">Domaine d'activité</label>
                <p-select
                    inputId="s-sector"
                    name="s-sector"
                    [options]="groups()"
                    [group]="true"
                    optionGroupLabel="libelle"
                    [filter]="true"
                    filterBy="libelle,groupe"
                    filterPlaceholder="Rechercher un métier"
                    emptyFilterMessage="Aucun métier trouvé. Choisissez « Autre activité »."
                    emptyMessage="Chargement…"
                    optionLabel="libelle"
                    optionValue="id"
                    placeholder="Choisissez dans la liste"
                    scrollHeight="20rem"
                    appendTo="body"
                    [ngModel]="value().secteur"
                    (ngModelChange)="choose($event)"
                />
            </div>
            @if (sector(); as s) {
                <p class="md:col-span-2 text-sm text-muted-color">Rapports prévus pour ce métier : {{ s.fiches.join(', ') }}.</p>
            }
            <div class="field">
                <label for="s-detail">{{ value().secteur === 'autre' ? 'Précisez votre activité' : 'Activité exacte (facultatif)' }}</label>
                <input pInputText id="s-detail" name="s-detail" maxlength="100" placeholder="Par exemple vente de pièces auto" [(ngModel)]="value().precision" />
            </div>
            <div class="field">
                <label for="s-form">Forme juridique (facultatif)</label>
                <p-select inputId="s-form" name="s-form" [options]="forms" [showClear]="true" placeholder="Non précisée" appendTo="body" [ngModel]="value().forme || null" (ngModelChange)="value().forme = $event ?? ''" />
            </div>
            <div class="field">
                <label for="s-country">Pays</label>
                <input pInputText id="s-country" name="s-country" maxlength="60" autocomplete="country-name" [(ngModel)]="value().pays" />
            </div>
            <div class="field">
                <label for="s-city">Ville</label>
                <input pInputText id="s-city" name="s-city" maxlength="60" autocomplete="address-level2" [(ngModel)]="value().ville" />
            </div>
            <div class="field">
                <label for="s-phone">Téléphone (facultatif)</label>
                <input pInputText id="s-phone" name="s-phone" type="tel" maxlength="30" autocomplete="tel" [(ngModel)]="value().telephone" />
            </div>
            <div class="field">
                <label for="s-email">Email de la structure (facultatif)</label>
                <input pInputText id="s-email" name="s-email" type="email" maxlength="200" [(ngModel)]="value().email" />
            </div>
            <div class="field">
                <label for="s-size">Effectif (facultatif)</label>
                <p-select inputId="s-size" name="s-size" [options]="sizes" [showClear]="true" placeholder="Non précisé" appendTo="body" [ngModel]="value().effectif || null" (ngModelChange)="value().effectif = $event ?? ''" />
            </div>
            <div class="field">
                <label for="s-sites">Nombre d'agences ou de sites (facultatif)</label>
                <input pInputText id="s-sites" name="s-sites" type="number" min="1" [ngModel]="value().sites" (ngModelChange)="value().sites = $event ? +$event : null" />
            </div>
        </div>
    `
})
export class StructureForm {
    /** Objet modifié directement par le formulaire. */
    value = input.required<StructureInfo>();

    forms = LEGAL_FORMS;
    sizes = SIZES;
    private sectors = signal<Sector[]>([]);
    private chosen = signal<string | null>(null);

    groups = computed(() => {
        const names = [...new Set(this.sectors().map((s) => s.groupe))];
        return names.map((name) => ({ libelle: name, items: this.sectors().filter((s) => s.groupe === name) }));
    });
    sector = computed(() => this.sectors().find((s) => s.id === (this.chosen() ?? this.value().secteur)));

    constructor() {
        inject(SessionService)
            .sectors()
            .subscribe({ next: (list) => this.sectors.set(list), error: () => this.sectors.set([]) });
    }

    choose(id: string) {
        this.value().secteur = id;
        this.chosen.set(id);
    }
}
