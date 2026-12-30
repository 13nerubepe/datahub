import { Routes } from '@angular/router';
import { requireEditor, requireManager, requireServer, requireSession } from './app/core/session.service';
import { AppLayout } from './app/layout/component/app.layout';

export const appRoutes: Routes = [
    { path: 'accueil', title: 'DataHub, du désordre à la décision', loadComponent: () => import('./app/pages/welcome').then((m) => m.Welcome) },
    { path: 'serveur', title: 'DataHub ne répond pas', loadComponent: () => import('./app/pages/server-problem').then((m) => m.ServerProblem) },
    { path: 'connexion', canActivate: [requireServer], title: 'Connexion', loadComponent: () => import('./app/pages/login').then((m) => m.Login) },
    { path: 'inscription', canActivate: [requireServer], title: 'Créer un espace', loadComponent: () => import('./app/pages/signup').then((m) => m.SignUp) },
    { path: 'nouveau-mot-de-passe/:secret', canActivate: [requireServer], title: 'Nouveau mot de passe', loadComponent: () => import('./app/pages/new-password').then((m) => m.NewPassword) },
    { path: 'en-attente', canActivate: [requireServer], title: 'Espace fermé', loadComponent: () => import('./app/pages/waiting').then((m) => m.Waiting) },
    { path: 'plateforme', title: 'Administration de la plateforme', loadComponent: () => import('./app/platform/platform').then((m) => m.Platform) },
    { path: 'invitation/:secret', canActivate: [requireServer], title: 'Invitation', loadComponent: () => import('./app/pages/invitation').then((m) => m.Invitation) },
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
            { path: 'sources', canActivate: [requireEditor], title: 'Sources', loadComponent: () => import('./app/pages/sources').then((m) => m.Sources) },
            { path: 'sources/fichiers', canActivate: [requireEditor], title: 'Envoyer des fichiers', loadComponent: () => import('./app/pages/files').then((m) => m.Files) },
            { path: 'rapports', canActivate: [requireEditor], title: 'Mes rapports', loadComponent: () => import('./app/pages/reports').then((m) => m.Reports) },
            { path: 'decisions', title: 'Tableau de décision', loadComponent: () => import('./app/pages/steering').then((m) => m.SteeringPage) },
            { path: 'connexions-externes', canActivate: [requireManager], title: 'Power BI et autres logiciels', loadComponent: () => import('./app/pages/external').then((m) => m.External) },
            { path: 'structure', title: 'Ma structure', loadComponent: () => import('./app/pages/structure').then((m) => m.StructurePage) },
            { path: 'sources/ajouter', canActivate: [requireEditor], title: 'Ajouter une source', loadComponent: () => import('./app/pages/connection-editor').then((m) => m.ConnectionEditor) },
            { path: 'sources/modifier/:nom', canActivate: [requireEditor], title: 'Modifier la source', loadComponent: () => import('./app/pages/connection-editor').then((m) => m.ConnectionEditor) },
            { path: 'assistant', canActivate: [requireEditor], title: 'Assistant IA', loadComponent: () => import('./app/pages/assistant').then((m) => m.Assistant) },
            { path: 'traitement', canActivate: [requireEditor], title: 'Traitement', loadComponent: () => import('./app/pages/recipe-list').then((m) => m.RecipeList) },
            { path: 'traitement/nouvelle-table', canActivate: [requireEditor], title: 'Nouvelle table', loadComponent: () => import('./app/pages/recipe-editor').then((m) => m.RecipeEditor) },
            { path: 'traitement/:nom', canActivate: [requireEditor], title: 'Traitement', loadComponent: () => import('./app/pages/recipe-editor').then((m) => m.RecipeEditor) },
            { path: '**', title: 'Page introuvable', loadComponent: () => import('./app/pages/notfound').then((m) => m.NotFound) }
        ]
    }
];
