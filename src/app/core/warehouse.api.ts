import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';

export interface SourceTable {
    nom: string;
    increment: boolean;
    masquees: string[];
    exclues: string[];
}

export interface Source {
    nom: string;
    libelle: string;
    type: 'base' | 'csv';
    tables: SourceTable[];
}

export interface Sync {
    id: number;
    debut: string;
    fin: string | null;
    mode: 'complet' | 'nouveautes';
    statut: 'en_cours' | 'reussie' | 'echouee' | 'interrompue';
    message: string | null;
    detail: Record<string, Record<string, number>>;
}

export interface WarehouseSummary {
    chiffre_affaires: number;
    ventes: number;
    clients: number;
    clients_communs: number;
    mois: { mois: string; boutique: number; magasin: number; objectif: number | null }[];
    produits: { nom: string; categorie: string | null; quantite: number; montant: number }[];
}

@Injectable({ providedIn: 'root' })
export class WarehouseApi {
    private http = inject(HttpClient);

    sources = () => this.http.get<Source[]>('/api/sources');
    syncs = () => this.http.get<Sync[]>('/api/syncs');
    summary = () => this.http.get<WarehouseSummary | null>('/api/entrepot');
    start = (complet: boolean) => this.http.post('/api/syncs', null, { params: { complet }, headers: { 'X-DataHub': '1' } });
}

export function apiError(error: unknown): string {
    const detail = error instanceof HttpErrorResponse ? error.error?.detail : null;
    return typeof detail === 'string' ? detail : 'Le serveur DataHub ne répond pas. Dans le dossier backend, lancez : python -m app';
}
