import { Component, signal } from '@angular/core';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';

/** Tout le data warehouse en un fichier .sql, pour la base d'une autre application. */
@Component({
    selector: 'app-project-export',
    imports: [ButtonModule, DialogModule],
    template: `
        <p-button label="Utiliser dans un projet" icon="pi pi-code" severity="secondary" [outlined]="true" (onClick)="open.set(true)" />
        <p-dialog [visible]="open()" (visibleChange)="open.set($event)" [modal]="true" [draggable]="false" [dismissableMask]="true" header="Utiliser dans un projet" appendTo="body" [style]="{ width: '38rem', maxWidth: '94vw' }">
            <div class="share-dialog">
                <fieldset>
                    <legend>Quelle base utilise votre projet ?</legend>
                    <div class="tiles two">
                        @for (b of bases; track b.value) {
                            <label class="tile" [class.on]="base() === b.value">
                                <input type="radio" name="base" [checked]="base() === b.value" (change)="base.set(b.value)" />
                                <i class="pi pi-database" aria-hidden="true"></i>
                                <span>{{ b.label }}</span>
                            </label>
                        }
                    </div>
                </fieldset>
                <fieldset>
                    <legend>Que voulez-vous y mettre ?</legend>
                    <div class="tiles two">
                        <label class="tile" [class.on]="!detail()">
                            <input type="radio" name="content" [checked]="!detail()" (change)="detail.set(false)" />
                            <i class="pi pi-chart-bar" aria-hidden="true"></i>
                            <span>Les rapports<small>Tables Gold, prêtes à afficher</small></span>
                        </label>
                        <label class="tile" [class.on]="detail()">
                            <input type="radio" name="content" [checked]="detail()" (change)="detail.set(true)" />
                            <i class="pi pi-list" aria-hidden="true"></i>
                            <span>Les rapports et chaque ligne<small>Tables Gold et Silver</small></span>
                        </label>
                    </div>
                </fieldset>
                <a pButton download [href]="'/api/entrepot/script?base=' + base() + '&detail=' + detail()"><i class="pi pi-download"></i> Télécharger le fichier .sql</a>
            </div>
        </p-dialog>
    `
})
export class ProjectExport {
    open = signal(false);
    base = signal('postgresql');
    detail = signal(false);
    bases = [
        { value: 'postgresql', label: 'PostgreSQL' },
        { value: 'mysql', label: 'MySQL ou MariaDB' }
    ];
}
