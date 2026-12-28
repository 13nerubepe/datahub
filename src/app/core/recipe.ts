import { Origin, Recipe, RecipeColumn, SourceColumn, TargetType, Value } from './warehouse.api';

/** Transforme un nom libre en nom de colonne ou de table : « Prix total (€) » devient « prix_total ». */
export function toIdentifier(text: string): string {
    const clean = text
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, '_')
        .replace(/^_+|_+$/g, '');
    return (/^\d/.test(clean) ? `c_${clean}` : clean).slice(0, 50);
}

export const emptyValue = (colonne: string | null = null): Value => ({ colonne, constante: null, traitement: 'aucun', calcul: null, par: null, par_nombre: null });

export const targetType = (column: SourceColumn, masked: boolean): TargetType => (masked ? 'texte' : column.type === 'nombre' || column.type === 'date' ? column.type : 'texte');

export function addColumn(recipe: Recipe, nom: string, type: TargetType, values: Value[]) {
    recipe.colonnes.push({ nom, type, agregat: null, periode: null });
    recipe.origines.forEach((o, i) => o.valeurs.push(values[i] ?? emptyValue()));
}

export function removeColumn(recipe: Recipe, index: number) {
    const [removed] = recipe.colonnes.splice(index, 1);
    recipe.origines.forEach((o) => o.valeurs.splice(index, 1));
    recipe.cle = recipe.cle.filter((c) => c !== removed.nom);
}

/** Retire tout ce qui dépend de tables qui ne sont plus reliées. */
export function cleanOrigin(origin: Origin) {
    const tables = new Set([origin.table]);
    const known = (ref: string | null) => !ref || tables.has(ref.split('/', 2).join('/'));
    origin.jointures = origin.jointures.filter((j) => {
        if (!known(j.gauche)) return false;
        tables.add(j.table);
        return true;
    });
    origin.filtres = origin.filtres.filter((f) => known(f.colonne));
    for (const v of origin.valeurs) {
        if (!known(v.colonne)) v.colonne = null;
        if (!known(v.par)) v.par = null;
    }
}

const short = (ref: string) => ref.split('/').slice(1).join('.');
const SIGNS: Record<string, string> = { '*': '×', '/': '÷', '+': '+', '-': '−' };
const CLEANINGS: Record<string, string> = { majuscules: 'en majuscules', minuscules: 'en minuscules', code: 'code uniformisé' };
const AGGREGATES: Record<string, string> = { somme: 'somme de', moyenne: 'moyenne de', nombre: 'nombre de', distinct: 'nombre de valeurs différentes de', minimum: 'minimum de', maximum: 'maximum de' };
const PERIODS: Record<string, string> = { mois: 'par mois', trimestre: 'par trimestre', annee: 'par année' };
const OPERATORS: Record<string, string> = { egal: '=', different: '≠', contient: 'contient', superieur: '>', inferieur: '<', rempli: 'est rempli', vide: 'est vide' };

/** Règle d'une colonne en clair, pour qu'une personne puisse la contrôler. */
export function describeValue(column: RecipeColumn, value: Value): string {
    let text = value.constante !== null ? `« ${value.constante} »` : value.colonne ? short(value.colonne) : column.agregat === 'nombre' ? 'lignes' : 'vide';
    if (value.calcul) text += ` ${SIGNS[value.calcul]} ${value.par ? short(value.par) : (value.par_nombre ?? 0).toLocaleString('fr')}`;
    if (CLEANINGS[value.traitement]) text += `, ${CLEANINGS[value.traitement]}`;
    if (column.agregat) return `${AGGREGATES[column.agregat]} ${text}`;
    return column.periode ? `${text}, ${PERIODS[column.periode]}` : text;
}

export function describeOrigin(origin: Origin): string[] {
    return [
        `Part de ${short(origin.table)}`,
        ...origin.jointures.map((j) => `Relie ${short(j.table)} quand ${short(j.gauche)} = ${short(j.table)}.${j.droite}`),
        ...origin.filtres.map((f) => `Garde si ${short(f.colonne)} ${OPERATORS[f.operateur]}${['vide', 'rempli'].includes(f.operateur) ? '' : ` « ${f.valeur} »`}`)
    ];
}
