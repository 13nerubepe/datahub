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
            { path: '**', title: 'Page introuvable', loadComponent: () => import('./app/pages/notfound').then((m) => m.NotFound) }
        ]
    }
];
