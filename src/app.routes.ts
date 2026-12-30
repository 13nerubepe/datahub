import { Routes } from '@angular/router';
import { requireSession } from './app/core/session.service';
import { AppLayout } from './app/layout/component/app.layout';

export const appRoutes: Routes = [
    { path: 'connexion', title: 'Connexion', loadComponent: () => import('./app/pages/login').then((m) => m.Login) },
    {
        path: '',
        component: AppLayout,
        canActivate: [requireSession],
        children: [
            { path: '', pathMatch: 'full', title: 'Tableau de bord', loadComponent: () => import('./app/pages/dashboard').then((m) => m.Dashboard) },
            { path: 'jeux', title: 'Jeux de données', loadComponent: () => import('./app/pages/dataset-list').then((m) => m.DatasetList) },
            { path: 'jeux/:id', title: 'Jeu de données', loadComponent: () => import('./app/pages/dataset-detail').then((m) => m.DatasetDetail) },
            { path: 'importer', title: 'Importer', loadComponent: () => import('./app/pages/dataset-import').then((m) => m.DatasetImport) },
            { path: 'entrepot', title: 'Data warehouse', loadComponent: () => import('./app/pages/warehouse').then((m) => m.Warehouse) },
            { path: 'sources', title: 'Sources', loadComponent: () => import('./app/pages/sources').then((m) => m.Sources) },
            { path: 'sources/ajouter', title: 'Ajouter une source', loadComponent: () => import('./app/pages/connection-editor').then((m) => m.ConnectionEditor) },
            { path: 'sources/modifier/:nom', title: 'Modifier la source', loadComponent: () => import('./app/pages/connection-editor').then((m) => m.ConnectionEditor) },
            { path: 'assistant', title: 'Assistant IA', loadComponent: () => import('./app/pages/assistant').then((m) => m.Assistant) },
            { path: 'traitement', title: 'Traitement', loadComponent: () => import('./app/pages/recipe-list').then((m) => m.RecipeList) },
            { path: 'traitement/nouvelle-table', title: 'Nouvelle table', loadComponent: () => import('./app/pages/recipe-editor').then((m) => m.RecipeEditor) },
            { path: 'traitement/:nom', title: 'Traitement', loadComponent: () => import('./app/pages/recipe-editor').then((m) => m.RecipeEditor) },
            { path: '**', title: 'Page introuvable', loadComponent: () => import('./app/pages/notfound').then((m) => m.NotFound) }
        ]
    }
];
