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
    type: string;
    modifiable: boolean;
    remarques: string[];
    tables: SourceTable[];
    selection: TableChoice[];
    erreur: string | null;
}

export type FieldValue = string | number | boolean | null;

export interface ConnectorField {
    nom: string;
    libelle: string;
    type: 'texte' | 'multiligne' | 'nombre' | 'secret' | 'booleen' | 'choix';
    obligatoire: boolean;
    defaut: FieldValue;
    aide: string | null;
    options: { valeur: string; libelle: string }[] | null;
    si: string[] | null;
}

export interface Connector {
    type: string;
    libelle: string;
    aide: string;
    champs: ConnectorField[];
}

export interface ConnectionInput {
    libelle: string;
    connecteur: string;
    champs: Record<string, FieldValue>;
}

export interface Connection extends ConnectionInput {
    nom: string;
    secrets_enregistres: string[];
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

export type Level = 'silver' | 'gold';

export interface RecipeColumn {
    nom: string;
    type: TargetType;
    /** Gold : calcul fait sur chaque groupe. Sans calcul, la colonne sert à regrouper. */
    agregat: string | null;
    periode: string | null;
}

export interface Recipe {
    nom: string;
    niveau: Level;
    colonnes: RecipeColumn[];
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
    detail: { lignes: Record<string, Record<string, number>>; tables: Record<string, { niveau?: Level; lignes: number; avertissements: string[] }> };
}

export interface BuiltTable {
    nom: string;
    niveau: Level;
    colonnes: { nom: string; type: TargetType }[];
    lignes: number;
    forme: string | null;
}

export interface AssistantSettings {
    adresse: string;
    modele: string;
    cle_enregistree: boolean;
}

export interface Proposal {
    resume: string;
    essais: number;
    tables: { recette: Recipe; explication: string; lignes: Record<string, string | number | null>[]; avertissements: string[] }[];
}

/** Calcul que DataHub fait lui-même pour répondre à une question. */
export interface Calculation {
    table: string;
    calcul: string;
    mesure: string | null;
    par: string | null;
}

/** Question à laquelle DataHub répond sans IA. Sans calcul : les points à traiter. */
export interface ReadyQuestion {
    question: string;
    calcul: Calculation | null;
}

export interface Answer {
    texte: string;
    calcul: Calculation | null;
    table: string | null;
    mesure: string | null;
    /** Comment le chiffre a été obtenu, en français. */
    detail: string[];
    graphique: ChartData | null;
    points?: Point[];
}

export interface ChartData {
    total: number;
    par_mois: boolean;
    /** Faux pour des moyennes ou des nombres de personnes distinctes : leur somme n'a pas de sens. */
    additif: boolean;
    /** Faux si seules les plus grandes catégories sont renvoyées. */
    complet: boolean;
    /** Vrai pour des tranches de valeurs, à garder dans l'ordre. */
    ordonne?: boolean;
    libelles: string[];
    series: { nom: string | null; valeurs: number[] }[];
}

/** Rapport du métier, prêt à afficher. */
export interface Report {
    nom: string;
    titre: string;
    fiche: string;
    axe: string;
    serie: string | null;
    mesure: string;
    total: boolean;
    forme: string | null;
}

/** Période et valeurs choisies, appliquées à tout le tableau de bord. */
export interface BoardFilters {
    du: string;
    au: string;
    valeurs: Record<string, string[]>;
}

export interface Board {
    filtres: { champ: string; libelle: string; valeurs: string[] }[];
    dates: { min: string; max: string } | null;
    cartes: { cle: string; sujet: number; fiche: string; libelle: string; valeur: number | null; variation: number | null; points: { mois: string; valeur: number }[]; sans_effet: string[] }[];
    /** champ : colonne filtrable montrée par le graphique. sans_effet : filtres que ce sujet ne connaît pas. */
    rapports: { nom: string; titre: string; fiche: string; sujet: number; champ: string | null; mesure: string; forme: string | null; total: boolean; par_jour: boolean; sans_effet: string[]; graphique: ChartData }[];
    detail: {
        fiche: string;
        par: string;
        sujet: number;
        titre: string;
        choix: { fiche: string; par: string; libelle: string }[];
        colonnes: string[];
        lignes: { nom: string; valeurs: (number | null)[] }[];
        groupes: number;
        sans_effet: string[];
    } | null;
}

export interface ModelOrigin {
    table: string;
    champs: Record<string, { colonne: string | null; constante: string | null }>;
}

/** Sujet suivi par la structure, par exemple ses ventes ou ses crédits. */
export interface Model {
    id: string;
    titre: string;
    aide: string;
    champs: { nom: string; libelle: string; type: TargetType; obligatoire: boolean }[];
    rapports: string[];
    origines: ModelOrigin[] | null;
}

export interface Models {
    secteur: string;
    tables: { table: string; libelle: string; colonnes: string[] }[];
    fiches: Model[];
}

export interface Schedule {
    frequence: 'jamais' | 'heures' | 'jour' | 'semaine';
    heures: number;
    heure: string;
    jour: number;
    complet: boolean;
    fuseau: string;
    prochaine: string | null;
}

/** Chiffre suivi chaque mois, comparé au mois terminé d'avant. */
export interface Indicator {
    cle: string;
    fiche: string;
    libelle: string;
    sens: 'haut' | 'bas' | 'neutre';
    mois: string;
    mois_precedent: string;
    valeur: number | null;
    precedente: number | null;
    variation: number | null;
    historique: { mois: string; valeur: number | null }[];
    en_cours: { mois: string; jusqu_au: string; valeur: number | null; rythme: number | null } | null;
    objectif: number | null;
}

export interface Point {
    cle: string;
    gravite: 'urgent' | 'attention' | 'info';
    titre: string;
    detail: string;
    valeur: number | null;
    rapport: string | null;
}

export interface DecisionInput {
    sujet: string;
    texte: string;
    responsable: string;
    echeance: string;
    statut: 'a_faire' | 'faite' | 'abandonnee';
    point: string;
}

export interface Decision extends DecisionInput {
    id: string;
    auteur: string;
    creee_le: string;
    /** Valeur du point le jour de la décision, puis aujourd'hui. */
    depart: number | null;
    actuelle: number | null;
    /** Le problème n'apparaît plus dans les points à traiter. */
    disparu: boolean;
}

export interface Steering {
    indicateurs: Indicator[];
    points: Point[];
    decisions: Decision[];
}

/** Lien de lecture donné à un autre logiciel, comme Power BI. */
export interface ExternalLink {
    id: string;
    nom: string;
    detail: boolean;
    cree_le: string;
    dernier_usage: string | null;
}

export interface SentFile {
    nom: string;
    taille: number;
    ajoute_le: string;
}

@Injectable({ providedIn: 'root' })
export class WarehouseApi {
    private http = inject(HttpClient);
    private options = { headers: { 'X-DataHub': '1' } };

    sources = (actualiser = false) => this.http.get<Source[]>('/api/sources', { params: { actualiser } });

    connectors = () => this.http.get<Connector[]>('/api/connecteurs');
    connection = (nom: string) => this.http.get<Connection>(`/api/connexions/${nom}`);
    testConnection = (input: ConnectionInput, nom?: string) => this.http.post<{ tables: string[]; remarques: string[] }>('/api/connexions/essai', input, { ...this.options, params: nom ? { nom } : {} });
    saveConnection = (input: ConnectionInput, nom?: string) => (nom ? this.http.put<{ nom: string }>(`/api/connexions/${nom}`, input, this.options) : this.http.post<{ nom: string }>('/api/connexions', input, this.options));
    dependents = (source: string, fichier?: string) => this.http.get<{ nom: string; niveau: 'silver' | 'gold' }[]>(`/api/sources/${source}/dependances`, { params: fichier ? { fichier } : {} });
    deleteSource = (nom: string) => this.http.delete(`/api/sources/${nom}`, { ...this.options, params: { avec_tables: true } });
    hiddenSources = () => this.http.get<string[]>('/api/sources-retirees');
    restoreSources = () => this.http.delete('/api/sources-retirees', this.options);

    saveSelection = (source: string, tables: TableChoice[]) => this.http.put(`/api/sources/${source}/selection`, tables, this.options);

    files = () => this.http.get<SentFile[]>('/api/fichiers');
    sendFile = (file: File) => this.http.put<{ nom: string; tables: string[]; ecartees: string[] }>('/api/fichiers', file, { ...this.options, params: { nom: file.name } });
    deleteFile = (nom: string) => this.http.delete('/api/fichiers', { ...this.options, params: { nom, avec_tables: true } });

    reports = () => this.http.get<Report[]>('/api/rapports');
    saveShape = (nom: string, forme: string | null) => this.http.put(`/api/rapports/${nom}/forme`, { forme }, this.options);
    scatter = (nom: string, x: string, y: string) => this.http.get<{ points: [number, number][]; lignes: number }>(`/api/entrepot/${nom}/nuage`, { params: { x, y } });
    histogram = (nom: string, colonne: string) => this.http.get<ChartData>(`/api/entrepot/${nom}/repartition`, { params: { colonne } });
    models = () => this.http.get<Models>('/api/modeles');
    recognise = (model: string, table: string) => this.http.post<Record<string, string>>(`/api/modeles/${model}/reconnaissance`, { table }, this.options);
    previewModel = (model: string, origines: ModelOrigin[]) => this.http.post<Preview>(`/api/modeles/${model}/apercu`, { origines }, this.options);
    saveModel = (model: string, origines: ModelOrigin[]) => this.http.put<{ rapports: number }>(`/api/modeles/${model}`, { origines }, this.options);
    deleteModel = (model: string) => this.http.delete(`/api/modeles/${model}`, this.options);

    recipes = () => this.http.get<Recipe[]>('/api/recettes');
    preview = (recipe: Recipe) => this.http.post<Preview>('/api/recettes/apercu', recipe, this.options);
    saveRecipe = (recipe: Recipe, creation: boolean) => this.http.put(`/api/recettes/${encodeURIComponent(recipe.nom)}`, recipe, { ...this.options, params: { creation } });
    saveRecipes = (recipes: Recipe[]) => this.http.put('/api/recettes', recipes, this.options);
    deleteRecipe = (nom: string) => this.http.delete(`/api/recettes/${nom}`, this.options);
    loadExample = () => this.http.post('/api/exemple', null, this.options);

    assistant = () => this.http.get<AssistantSettings | null>('/api/assistant');
    saveAssistant = (settings: { adresse: string; modele: string; cle: string | null }) => this.http.put('/api/assistant', settings, this.options);
    readyQuestions = () => this.http.get<ReadyQuestion[]>('/api/assistant/questions');
    calculate = (calcul: Calculation | null) => this.http.post<Answer>('/api/assistant/calcul', { calcul }, this.options);
    question = (question: string, avant: { question: string; calcul: Calculation | null }[], exemples: boolean) => this.http.post<Answer>('/api/assistant/question', { question, avant, exemples }, this.options);
    propose = (objectif: string, exemples: boolean) => this.http.post<Proposal>('/api/assistant/propositions', { objectif, exemples }, this.options);

    syncs = () => this.http.get<Sync[]>('/api/syncs');
    start = (mode: SyncMode) => this.http.post('/api/syncs', null, { ...this.options, params: { mode } });

    steering = () => this.http.get<Steering>('/api/decisions');
    setGoal = (cle: string, valeur: number | null) => this.http.put(`/api/decisions/objectifs/${cle}`, { valeur }, this.options);
    saveDecision = (d: DecisionInput, id?: string) => (id ? this.http.put(`/api/decisions/${id}`, d, this.options) : this.http.post('/api/decisions', d, this.options));
    deleteDecision = (id: string) => this.http.delete(`/api/decisions/${id}`, this.options);

    board = (f: BoardFilters, detail?: { fiche: string; par: string }) =>
        this.http.get<Board>('/api/rapports/tableau', { params: { ...(f.du ? { du: f.du } : {}), ...(f.au ? { au: f.au } : {}), filtres: JSON.stringify(f.valeurs), ...(detail ?? {}) } });

    exportReports = (format: 'pptx' | 'xlsx', formes: string, couleurs: string) => this.http.get('/api/rapports/export', { params: { format, formes, couleurs }, responseType: 'blob' });
    externalLinks = () => this.http.get<ExternalLink[]>('/api/administration/liens');
    addExternalLink = (nom: string, detail: boolean) => this.http.post<{ secret: string }>('/api/administration/liens', { nom, detail }, this.options);
    deleteExternalLink = (id: string) => this.http.delete(`/api/administration/liens/${id}`, this.options);

    schedule = () => this.http.get<Schedule>('/api/planification');
    saveSchedule = (plan: Schedule) => this.http.put<Schedule>('/api/planification', plan, this.options);

    tables = () => this.http.get<BuiltTable[]>('/api/entrepot');
    rows = (nom: string, debut: number, nombre: number) => this.http.get<Record<string, string | number | null>[]>(`/api/entrepot/${nom}/lignes`, { params: { debut, nombre } });
    chart = (nom: string, axe: string, mesure: string | null, serie: string | null) => this.http.get<ChartData>(`/api/entrepot/${nom}/graphique`, { params: { axe, ...(mesure ? { mesure } : {}), ...(serie ? { serie } : {}) } });
}

/** Enregistre un fichier reçu du serveur dans les téléchargements. */
export function saveBlob(blob: Blob, name: string) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

/** Même chose que apiError quand la réponse attendue était un fichier. */
export async function blobError(error: unknown): Promise<string> {
    if (error instanceof HttpErrorResponse && error.error instanceof Blob) {
        try {
            return JSON.parse(await error.error.text()).detail;
        } catch {
            // Réponse illisible : message général.
        }
    }
    return apiError(error);
}

export function apiError(error: unknown): string {
    const detail = error instanceof HttpErrorResponse ? error.error?.detail : null;
    // Réponse du serveur à une adresse qu'il ne connaît pas : il est plus ancien que l'interface.
    if (detail === 'Not Found' || detail === 'Method Not Allowed') return "Le serveur DataHub n'est pas à jour. Fermez toutes ses fenêtres, puis relancez demarrer.cmd.";
    return typeof detail === 'string' ? detail : 'Le serveur DataHub ne répond pas. Fermez ses fenêtres, puis relancez demarrer.cmd.';
}
