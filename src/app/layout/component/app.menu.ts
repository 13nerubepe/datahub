import { Component } from '@angular/core';
import { MenuItem } from 'primeng/api';
import { AppMenuitem } from './app.menuitem';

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
                { label: 'Data warehouse', icon: 'pi pi-fw pi-chart-bar', routerLink: ['/entrepot'] },
                { label: 'Sources', icon: 'pi pi-fw pi-sync', routerLink: ['/sources'] }
            ]
        },
        {
            label: 'Fichiers',
            items: [
                { label: 'Jeux de données', icon: 'pi pi-fw pi-database', routerLink: ['/jeux'] },
                { label: 'Importer', icon: 'pi pi-fw pi-upload', routerLink: ['/importer'] }
            ]
        }
    ];
}
