import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { firstValueFrom, Observable } from 'rxjs';
import { Activity, Offer, Person } from '@/app/core/session.service';
import { ChartData } from '@/app/core/warehouse.api';

export type Status = 'active' | 'en_attente' | 'suspendue';

export interface PlatformSession {
    en_ligne: boolean;
    installee: boolean;
    connecte: boolean;
    nom: string | null;
    email: string | null;
}

export interface FollowUp {
    statut: Status;
    motif: string;
    offre: string;
    echeance: string;
    note: string;
}

export interface Customer {
    id: string;
    nom: string;
    secteur: string;
    precision: string;
    forme: string;
    ville: string;
    pays: string;
    telephone: string;
    email: string;
    effectif: string;
    sites: number | null;
    creee_le: string;
    derniere_activite: string | null;
    octets: number;
    membres: number;
    responsables: { id: string; nom: string; email: string }[];
    suivi: FollowUp;
}

export interface Overview {
    structures: number;
    actives: number;
    en_attente: number;
    suspendues: number;
    echues: number;
    membres: number;
    octets: number;
    par_mois: ChartData;
    par_secteur: ChartData;
}

export interface PlatformSettings {
    inscriptions: boolean;
    validation: boolean;
    annonce: string;
    contact: string;
    offres: Offer[];
    offre_depart: string;
}

/** Administration de la plateforme. Sa session est séparée de celle des structures. */
@Injectable({ providedIn: 'root' })
export class PlatformApi {
    private http = inject(HttpClient);
    private url = '/api/plateforme';
    private options = { headers: { 'X-DataHub': '1' } };
    private wait = <T>(o: Observable<T>) => firstValueFrom(o);

    session = () => this.wait(this.http.get<PlatformSession>(`${this.url}/session`));
    login = (email: string, mot_de_passe: string) => this.wait(this.http.post<PlatformSession>(`${this.url}/session`, { email, mot_de_passe }, this.options));
    logout = () => this.wait(this.http.delete<PlatformSession>(`${this.url}/session`, this.options));
    install = (person: Person, code: string) => this.wait(this.http.post<PlatformSession>(`${this.url}/installation`, { ...person, code }, this.options));
    changePassword = (ancien: string, nouveau: string) => this.wait(this.http.put(`${this.url}/mot-de-passe`, { ancien, nouveau }, this.options));

    overview = () => this.wait(this.http.get<Overview>(`${this.url}/apercu`));
    customers = () => this.wait(this.http.get<Customer[]>(`${this.url}/structures`));
    follow = (id: string, suivi: FollowUp) => this.wait(this.http.put(`${this.url}/structures/${id}`, suivi, this.options));
    resetLink = (id: string, member: string) => this.wait(this.http.post<{ secret: string }>(`${this.url}/structures/${id}/lien/${member}`, null, this.options));
    remove = (id: string, nom: string, mot_de_passe: string) => this.wait(this.http.post(`${this.url}/structures/${id}/suppression`, { nom, mot_de_passe }, this.options));
    settings = () => this.wait(this.http.get<PlatformSettings>(`${this.url}/reglages`));
    saveSettings = (s: PlatformSettings) => this.wait(this.http.put(`${this.url}/reglages`, s, this.options));
    activity = (avant?: number) => this.wait(this.http.get<Activity[]>(`${this.url}/activite`, { params: avant ? { avant } : {} }));
}
