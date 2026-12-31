import { HttpClient, HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { computed, inject, Injectable, signal } from '@angular/core';
import { CanActivateFn, RedirectCommand, Router } from '@angular/router';
import { catchError, firstValueFrom, throwError } from 'rxjs';

export type Role = 'responsable' | 'editeur' | 'lecteur';

export const ROLES: { value: Role; label: string; help: string }[] = [
    { value: 'responsable', label: 'Responsable', help: 'Tout faire, y compris gérer la structure et ses membres' },
    { value: 'editeur', label: 'Éditeur', help: 'Ajouter des données et préparer les rapports' },
    { value: 'lecteur', label: 'Lecteur', help: 'Consulter les rapports, sans rien modifier' }
];

/** À augmenter ici et dans api.py quand l'interface a besoin d'un serveur plus récent. */
const SERVER_VERSION = 3;

export interface Session {
    version?: number;
    en_ligne: boolean;
    inscriptions: boolean;
    connecte: boolean;
    statut?: 'active' | 'en_attente' | 'suspendue';
    motif?: string;
    annonce?: string;
    contact?: string;
    utilisateur?: { id: string; nom: string; email: string; role: Role };
    structure?: { nom: string; secteur: string; secteur_libelle: string; precision: string; ville: string; pays: string; logo: string | null; espace: string };
}

export interface StructureInfo {
    nom: string;
    secteur: string;
    precision: string;
    forme: string;
    pays: string;
    ville: string;
    telephone: string;
    email: string;
    effectif: string;
    sites: number | null;
    logo: string | null;
}

export interface Sector {
    id: string;
    libelle: string;
    groupe: string;
    fiches: string[];
}

export interface Person {
    nom: string;
    email: string;
    mot_de_passe: string;
}

export interface Members {
    membres: { id: string; nom: string; email: string; role: Role; bloque: boolean; derniere_connexion: string | null }[];
    invitations: { id: string; pour: string; role: Role; expire_le: string }[];
}

export interface Activity {
    id: number;
    quand: string;
    auteur: string;
    action: string;
}

export interface Offer {
    nom: string;
    prix: string;
    /** Vide : sans limite. */
    membres: number | null;
    stockage: number | null;
}

export interface Usage {
    octets: number;
    membres: number;
    echeance: string;
    contact: string;
    tables: { bronze: number; silver: number; gold: number };
    offre: Offer | null;
}

export const emptyStructure = (): StructureInfo => ({ nom: '', secteur: '', precision: '', forme: '', pays: 'Cameroun', ville: '', telephone: '', email: '', effectif: '', sites: null, logo: null });

/** Comptes : chaque personne appartient à une structure, et ne voit que les données de celle-ci. */
@Injectable({ providedIn: 'root' })
export class SessionService {
    private http = inject(HttpClient);
    private options = { headers: { 'X-DataHub': '1' } };

    readonly session = signal<Session | null>(null);
    /** Serveur arrêté, ou resté sur une ancienne version après une mise à jour. */
    readonly problem = signal<'arrete' | 'ancien' | null>(null);
    readonly user = computed(() => this.session()?.utilisateur);
    readonly structure = computed(() => this.session()?.structure);
    readonly isManager = computed(() => this.user()?.role === 'responsable');
    readonly canEdit = computed(() => this.isManager() || this.user()?.role === 'editeur');

    async load(): Promise<Session | null> {
        try {
            const session = await firstValueFrom(this.http.get<Session>('/api/session'));
            const old = (session.version ?? 0) < SERVER_VERSION;
            this.problem.set(old ? 'ancien' : null);
            this.session.set(old ? null : session);
        } catch (error) {
            this.problem.set(error instanceof HttpErrorResponse && error.status === 404 ? 'ancien' : 'arrete');
            this.session.set(null);
        }
        return this.session();
    }

    sectors = () => this.http.get<Sector[]>('/api/secteurs');

    login = (email: string, mot_de_passe: string) => firstValueFrom(this.http.post<Session>('/api/session', { email, mot_de_passe }, this.options));
    signUp = (person: Person, structure: StructureInfo) => firstValueFrom(this.http.post<Session>('/api/inscription', { ...person, structure }, this.options));
    invitation = (secret: string) => firstValueFrom(this.http.get<{ structure: string; role: Role }>(`/api/invitations/${encodeURIComponent(secret)}`));
    acceptInvitation = (secret: string, person: Person) => firstValueFrom(this.http.post<Session>(`/api/invitations/${encodeURIComponent(secret)}`, person, this.options));

    async logout() {
        await firstValueFrom(this.http.delete('/api/session', this.options));
        this.open('/connexion');
    }

    /** Recharge toute l'application : rien de la structure précédente ne reste en mémoire. */
    open(page: string) {
        window.location.assign(page);
    }

    changePassword = (ancien: string, nouveau: string) => firstValueFrom(this.http.put('/api/moi/mot-de-passe', { ancien, nouveau }, this.options));

    readStructure = () => firstValueFrom(this.http.get<StructureInfo>('/api/structure'));
    async saveStructure(structure: StructureInfo) {
        await firstValueFrom(this.http.put('/api/structure', structure, this.options));
        await this.load();
    }
    deleteStructure = (mot_de_passe: string) => firstValueFrom(this.http.post('/api/structure/suppression', { mot_de_passe }, this.options));

    members = () => firstValueFrom(this.http.get<Members>('/api/membres'));
    setRole = (id: string, role: Role) => firstValueFrom(this.http.put(`/api/membres/${id}`, { role }, this.options));
    removeMember = (id: string) => firstValueFrom(this.http.delete(`/api/membres/${id}`, this.options));
    blockMember = (id: string, bloque: boolean) => firstValueFrom(this.http.put(`/api/membres/${id}/acces`, { bloque }, this.options));
    resetLink = (id: string) => firstValueFrom(this.http.post<{ secret: string }>(`/api/membres/${id}/lien`, null, this.options));
    activity = (avant?: number) => firstValueFrom(this.http.get<Activity[]>('/api/administration/activite', { params: avant ? { avant } : {} }));
    usage = () => firstValueFrom(this.http.get<Usage>('/api/administration/utilisation'));

    readLink = (secret: string) => firstValueFrom(this.http.get<{ nom: string; email: string }>(`/api/liens/${encodeURIComponent(secret)}`));
    applyLink = (secret: string, nouveau: string) => firstValueFrom(this.http.post<Session>(`/api/liens/${encodeURIComponent(secret)}`, { nouveau }, this.options));

    invite = (pour: string, role: Role) => firstValueFrom(this.http.post<{ secret: string }>('/api/membres/invitations', { pour, role }, this.options));
    cancelInvitation = (id: string) => firstValueFrom(this.http.delete(`/api/membres/invitations/${id}`, this.options));
}

/** Sans serveur, aucune page ne peut servir : une seule explication, à la même adresse. */
const serverProblem = (router: Router, url: string) => new RedirectCommand(router.createUrlTree(['/serveur'], { queryParams: { retour: url } }), { skipLocationChange: true });

export const requireServer: CanActivateFn = async (_, state) => {
    const service = inject(SessionService);
    const router = inject(Router);
    return !!(service.session() ?? (await service.load())) || serverProblem(router, state.url);
};

export const requireSession: CanActivateFn = async (_, state) => {
    const service = inject(SessionService);
    const router = inject(Router);
    const session = service.session() ?? (await service.load());
    if (!session) return serverProblem(router, state.url);
    if (session.connecte && session.statut !== 'active') return router.createUrlTree(['/en-attente']);
    if (session.connecte) return true;
    return state.url === '/' ? router.createUrlTree(['/accueil']) : router.createUrlTree(['/connexion'], { queryParams: { retour: state.url } });
};

/** Pages réservées aux personnes qui peuvent modifier les données. Le serveur vérifie aussi ce droit. */
export const requireEditor: CanActivateFn = () => {
    const service = inject(SessionService);
    return !service.user() || service.canEdit() || inject(Router).createUrlTree(['/']);
};

export const requireManager: CanActivateFn = () => {
    const service = inject(SessionService);
    return !service.user() || service.isManager() || inject(Router).createUrlTree(['/']);
};

/** Session expirée pendant l'utilisation : retour à la page de connexion. */
export const sessionInterceptor: HttpInterceptorFn = (request, next) => {
    const router = inject(Router);
    const service = inject(SessionService);
    return next(request).pipe(
        catchError((error: unknown) => {
            if (error instanceof HttpErrorResponse && error.status === 401 && request.url !== '/api/session' && !request.url.startsWith('/api/plateforme')) {
                service.session.set({ version: SERVER_VERSION, en_ligne: true, inscriptions: true, connecte: false });
                if (!router.url.startsWith('/connexion')) router.navigate(['/connexion'], { queryParams: { retour: router.url } });
            }
            return throwError(() => error);
        })
    );
};
