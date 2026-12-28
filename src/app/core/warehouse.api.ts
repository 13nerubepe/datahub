import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';

export type Protection = 'copier' | 'masquer' | 'ignorer';
export type TargetType = 'texte' | 'nombre' | 'date';
export type SyncMode = 'nouveautes' | 'complet' | 'construction';

export interface SourceColumn {
    nom: string;
    type: string;
    cle: boolean;
    conseil: Protection;
    curseur: boolean;
}

export interface SourceTable {
    nom: string;
    colonnes: SourceColumn[];
}

export interface TableChoice {
    nom: string;
    colonnes: string[];
    masquer: string[];
    curseur: string | null;
}

export interface Source {
    nom: string;
    libelle: string;
    type: 'base' | 'csv';
    tables: SourceTable[];
    selection: TableChoice[];
    erreur: string | null;
}

export interface Join {
    table: string;
    gauche: string;
    droite: string;
}

export interface Filter {
    colonne: string;
    operateur: string;
    valeur: string;
}

export interface Value {
    colonne: string | null;
    constante: string | null;
    traitement: string;
    calcul: string | null;
    par: string | null;
    par_nombre: number | null;
}

export interface Origin {
    table: string;
    jointures: Join[];
    filtres: Filter[];
    valeurs: Value[];
}

export interface Recipe {
    nom: string;
    colonnes: { nom: string; type: TargetType }[];
    cle: string[];
    origines: Origin[];
}

export interface Preview {
    lignes: Record<string, string | number | null>[];
    avertissements: string[];
}

export interface Sync {
    id: number;
    debut: string;
    fin: string | null;
    mode: SyncMode;
    statut: 'en_cours' | 'reussie' | 'echouee' | 'interrompue';
    message: string | null;
    detail: { lignes: Record<string, Record<string, number>>; tables: Record<string, { lignes: number; avertissements: string[] }> };
}

export interface BuiltTable {
    nom: string;
    colonnes: { nom: string; type: TargetType }[];
    lignes: number;
}

export interface ChartData {
    total: number;
    par_mois: boolean;
    libelles: string[];
    series: { nom: string | null; valeurs: number[] }[];
}

@Injectable({ providedIn: 'root' })
export class WarehouseApi {
    private http = inject(HttpClient);
    private options = { headers: { 'X-DataHub': '1' } };

    sources = () => this.http.get<Source[]>('/api/sources');
    saveSelection = (source: string, tables: TableChoice[]) => this.http.put(`/api/sources/${source}/selection`, tables, this.options);

    recipes = () => this.http.get<Recipe[]>('/api/recettes');
    preview = (recipe: Recipe) => this.http.post<Preview>('/api/recettes/apercu', recipe, this.options);
    saveRecipe = (recipe: Recipe, creation: boolean) => this.http.put(`/api/recettes/${encodeURIComponent(recipe.nom)}`, recipe, { ...this.options, params: { creation } });
    deleteRecipe = (nom: string) => this.http.delete(`/api/recettes/${nom}`, this.options);
    loadExample = () => this.http.post('/api/exemple', null, this.options);

    syncs = () => this.http.get<Sync[]>('/api/syncs');
    start = (mode: SyncMode) => this.http.post('/api/syncs', null, { ...this.options, params: { mode } });

    tables = () => this.http.get<BuiltTable[]>('/api/entrepot');
    rows = (nom: string, debut: number, nombre: number) => this.http.get<Record<string, string | number | null>[]>(`/api/entrepot/${nom}/lignes`, { params: { debut, nombre } });
    chart = (nom: string, axe: string, mesure: string | null, serie: string | null) => this.http.get<ChartData>(`/api/entrepot/${nom}/graphique`, { params: { axe, ...(mesure ? { mesure } : {}), ...(serie ? { serie } : {}) } });
}

export function apiError(error: unknown): string {
    const detail = error instanceof HttpErrorResponse ? error.error?.detail : null;
    return typeof detail === 'string' ? detail : 'Le serveur DataHub ne répond pas. Dans le dossier backend, lancez : python -m app';
}
