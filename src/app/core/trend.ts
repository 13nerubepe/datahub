import { Indicator } from './warehouse.api';

export interface Trend {
    /** Tracé SVG dans un carré de 100 sur 100. */
    line: string;
    /** Hauteur du dernier point, en pourcentage depuis le haut. */
    end: number;
    months: { mois: string; valeur: number; top: number }[];
}

/** Courbe à partir de zéro, pour ne pas exagérer les écarts. */
export function trendLine(i: Indicator): Trend | null {
    const months = i.historique.map((h) => ({ mois: h.mois, valeur: h.valeur ?? 0 }));
    // Les mois d'avant les premières données ne sont pas des zéros.
    while (months.length && !months[0].valeur) months.shift();
    if (months.length < 2) return null;
    const values = months.map((m) => m.valeur);
    const top = Math.max(...values, 0) || 1;
    const low = Math.min(...values, 0);
    const placed = months.map((m) => ({ ...m, top: Math.round(96 - ((m.valeur - low) / (top - low)) * 88) }));
    return { line: 'M' + placed.map((m, n) => `${((n * 100) / (placed.length - 1)).toFixed(1)} ${m.top}`).join('L'), end: placed.at(-1)!.top, months: placed };
}
