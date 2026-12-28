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
            label: 'Données',
            items: [
                { label: 'Jeux de données', icon: 'pi pi-fw pi-database', routerLink: ['/jeux'] },
                { label: 'Importer', icon: 'pi pi-fw pi-upload', routerLink: ['/importer'] }
            ]
        }
    ];
}
