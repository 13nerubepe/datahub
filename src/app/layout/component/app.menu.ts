import { Component } from '@angular/core';
import { MenuItem } from 'primeng/api';
import { AppMenuitem } from './app.menuitem';

/** L'entrée reste marquée dans les pages de détail, comme « Ajouter une source ». */
const WITHIN = { paths: 'subset', queryParams: 'ignored', matrixParams: 'ignored', fragment: 'ignored' };

@Component({
    selector: 'app-menu',
    imports: [AppMenuitem],
    template: `<ul class="layout-menu">
        @for (item of model; track item.label) {
            <li app-menuitem [item]="item" [root]="true"></li>
        }
    </ul>`
})
export class AppMenu {
    model: MenuItem[] = [
        {
            label: 'Accueil',
            items: [{ label: 'Tableau de bord', icon: 'pi pi-fw pi-home', routerLink: ['/'] }]
        },
        {
            label: 'Entrepôt',
            items: [
                { label: 'Sources', icon: 'pi pi-fw pi-sync', routerLink: ['/sources'], routerLinkActiveOptions: WITHIN },
                { label: 'Traitement', icon: 'pi pi-fw pi-sliders-h', routerLink: ['/traitement'], routerLinkActiveOptions: WITHIN },
                { label: 'Assistant IA', icon: 'pi pi-fw pi-sparkles', routerLink: ['/assistant'] },
                { label: 'Data warehouse', icon: 'pi pi-fw pi-chart-bar', routerLink: ['/entrepot'] }
            ]
        },
        {
            label: 'Fichiers',
            items: [
                { label: 'Jeux de données', icon: 'pi pi-fw pi-database', routerLink: ['/jeux'], routerLinkActiveOptions: WITHIN },
                { label: 'Importer', icon: 'pi pi-fw pi-upload', routerLink: ['/importer'] }
            ]
        }
    ];
}
