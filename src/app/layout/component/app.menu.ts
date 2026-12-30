import { Component, computed, inject } from '@angular/core';
import { MenuItem } from 'primeng/api';
import { SessionService } from '@/app/core/session.service';
import { AppMenuitem } from './app.menuitem';

/** L'entrée reste marquée dans les pages de détail, comme « Ajouter une source ». */
const WITHIN = { paths: 'subset', queryParams: 'ignored', matrixParams: 'ignored', fragment: 'ignored' };

@Component({
    selector: 'app-menu',
    imports: [AppMenuitem],
    template: `<ul class="layout-menu">
        @for (item of model(); track item.label) {
            <li app-menuitem [item]="item" [root]="true"></li>
        }
    </ul>`
})
export class AppMenu {
    private session = inject(SessionService);

    /** Le menu ne montre que ce que le rôle permet. */
    model = computed<MenuItem[]>(() => {
        const edit = this.session.canEdit();
        return [
            {
                label: 'Ma structure',
                items: [
                    { label: 'Tableau de bord', icon: 'pi pi-fw pi-home', routerLink: ['/'] },
                    { label: 'Tableau de décision', icon: 'pi pi-fw pi-compass', routerLink: ['/decisions'] },
                    { label: 'Mes rapports', icon: 'pi pi-fw pi-check-square', routerLink: ['/rapports'], visible: edit },
                    { label: this.session.isManager() ? 'Structure et membres' : 'Mon compte', icon: 'pi pi-fw pi-building', routerLink: ['/structure'] }
                ]
            },
            {
                label: 'Entrepôt',
                items: [
                    { label: 'Sources', icon: 'pi pi-fw pi-sync', routerLink: ['/sources'], routerLinkActiveOptions: WITHIN, visible: edit },
                    { label: 'Traitement', icon: 'pi pi-fw pi-sliders-h', routerLink: ['/traitement'], routerLinkActiveOptions: WITHIN, visible: edit },
                    { label: 'Assistant IA', icon: 'pi pi-fw pi-sparkles', routerLink: ['/assistant'], visible: edit },
                    { label: 'Data warehouse', icon: 'pi pi-fw pi-chart-bar', routerLink: ['/entrepot'] },
                    { label: 'Power BI et autres', icon: 'pi pi-fw pi-link', routerLink: ['/connexions-externes'], visible: this.session.isManager() }
                ]
            },
            {
                label: 'Analyse rapide',
                items: [
                    { label: 'Jeux de données', icon: 'pi pi-fw pi-database', routerLink: ['/jeux'], routerLinkActiveOptions: WITHIN },
                    { label: 'Importer un CSV', icon: 'pi pi-fw pi-upload', routerLink: ['/importer'] }
                ]
            }
        ];
    });
}
