import { HttpClient, HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject, Injectable, signal } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, firstValueFrom, throwError } from 'rxjs';

export interface Session {
    en_ligne: boolean;
    connecte: boolean;
}

/** En ligne, DataHub demande un mot de passe. Sur un ordinateur personnel, la session est toujours ouverte. */
@Injectable({ providedIn: 'root' })
export class SessionService {
    private http = inject(HttpClient);
    private options = { headers: { 'X-DataHub': '1' } };

    readonly session = signal<Session | null>(null);

    async load(): Promise<Session | null> {
        try {
            this.session.set(await firstValueFrom(this.http.get<Session>('/api/session')));
        } catch {
            // Serveur injoignable : chaque page l'explique elle-même.
            this.session.set(null);
        }
        return this.session();
    }

    async login(mot_de_passe: string) {
        this.session.set(await firstValueFrom(this.http.post<Session>('/api/session', { mot_de_passe }, this.options)));
    }

    async logout() {
        this.session.set(await firstValueFrom(this.http.delete<Session>('/api/session', this.options)));
    }
}

export const requireSession: CanActivateFn = async (_, state) => {
    const service = inject(SessionService);
    const router = inject(Router);
    const session = service.session() ?? (await service.load());
    return !session || session.connecte || router.createUrlTree(['/connexion'], { queryParams: { retour: state.url } });
};

/** Session expirée pendant l'utilisation : retour à la page de connexion. */
export const sessionInterceptor: HttpInterceptorFn = (request, next) => {
    const router = inject(Router);
    const service = inject(SessionService);
    return next(request).pipe(
        catchError((error: unknown) => {
            if (error instanceof HttpErrorResponse && error.status === 401 && request.url !== '/api/session') {
                service.session.set({ en_ligne: true, connecte: false });
                if (!router.url.startsWith('/connexion')) router.navigate(['/connexion'], { queryParams: { retour: router.url } });
            }
            return throwError(() => error);
        })
    );
};
