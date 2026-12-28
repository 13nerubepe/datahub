import { Routes } from '@angular/router';
import { AppLayout } from './app/layout/component/app.layout';

export const appRoutes: Routes = [
    {
        path: '',
        component: AppLayout,
        children: [
            { path: '', pathMatch: 'full', title: 'Tableau de bord', loadComponent: () => import('./app/pages/dashboard').then((m) => m.Dashboard) },
            { path: 'jeux', title: 'Jeux de données', loadComponent: () => import('./app/pages/dataset-list').then((m) => m.DatasetList) },
            { path: 'jeux/:id', title: 'Jeu de données', loadComponent: () => import('./app/pages/dataset-detail').then((m) => m.DatasetDetail) },
            { path: 'importer', title: 'Importer', loadComponent: () => import('./app/pages/dataset-import').then((m) => m.DatasetImport) },
            { path: 'entrepot', title: 'Data warehouse', loadComponent: () => import('./app/pages/warehouse').then((m) => m.Warehouse) },
            { path: 'sources', title: 'Sources', loadComponent: () => import('./app/pages/sources').then((m) => m.Sources) },
            { path: '**', title: 'Page introuvable', loadComponent: () => import('./app/pages/notfound').then((m) => m.NotFound) }
        ]
    }
];
