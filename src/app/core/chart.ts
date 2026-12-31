import { ChartData } from './warehouse.api';
import { ambiance, chartColors, topicColors } from '@/app/layout/theme';

export type Shape = 'barres' | 'barres_horizontales' | 'courbe' | 'aires' | 'secteurs' | 'barres_empilees' | 'barres_groupees' | 'radar' | 'chiffre' | 'tableau';

export const SHAPES: { id: Shape; label: string; icon: string }[] = [
    { id: 'barres', label: 'Barres', icon: 'pi-chart-bar' },
    { id: 'barres_horizontales', label: 'Barres horizontales', icon: 'pi-align-left' },
    { id: 'barres_empilees', label: 'Barres empilées', icon: 'pi-server' },
    { id: 'barres_groupees', label: 'Barres côte à côte', icon: 'pi-objects-column' },
    { id: 'courbe', label: 'Courbe', icon: 'pi-chart-line' },
    { id: 'aires', label: 'Aires', icon: 'pi-wave-pulse' },
    { id: 'secteurs', label: 'Anneau', icon: 'pi-chart-pie' },
    { id: 'radar', label: 'Radar', icon: 'pi-star' },
    { id: 'chiffre', label: 'Grand chiffre', icon: 'pi-hashtag' },
    { id: 'tableau', label: 'Tableau', icon: 'pi-table' }
];

export interface ShapeChoice {
    id: Shape;
    label: string;
    icon: string;
    /** Pourquoi cette forme ne convient pas à ces données. Vide si elle convient. */
    refusal: string;
    disabled: boolean;
    advised: boolean;
}

const MAX_SLICES = 6;

/**
 * Regarde les données et dit quelles formes conviennent, laquelle est conseillée, et pourquoi les autres sont écartées.
 * Une forme est écartée quand elle ferait lire quelque chose de faux, pas pour une question de goût.
 */
export function shapesFor(c: ChartData): ShapeChoice[] {
    const count = c.libelles.length;
    const several = c.series.length > 1;
    const values = c.series.flatMap((s) => s.valeurs);
    const negative = values.some((v) => v < 0);
    /** Mois ou tranches de valeurs : l'ordre a un sens, on ne doit pas le changer. */
    const ordered = c.par_mois || !!c.ordonne;

    const refusals: Record<Shape, string> = {
        barres: '',
        barres_horizontales: ordered ? 'Un ordre comme les mois se lit de gauche à droite' : '',
        courbe: !c.par_mois ? 'Une courbe montre une évolution dans le temps' : count < 3 ? 'Il faut au moins 3 mois' : '',
        aires: !c.par_mois ? 'Les aires montrent une évolution dans le temps' : count < 3 ? 'Il faut au moins 3 mois' : negative ? 'Impossible avec des valeurs négatives' : several && !c.additif ? "Ces valeurs ne s'additionnent pas" : '',
        secteurs: several
            ? 'Un anneau ne montre qu’une seule répartition'
            : ordered
              ? 'Un anneau ne montre pas un ordre'
              : !c.additif
                ? "Ces valeurs ne s'additionnent pas, comme des moyennes"
                : negative
                  ? 'Impossible avec des valeurs négatives'
                  : count < 2
                    ? 'Il faut au moins 2 parts'
                    : count > MAX_SLICES || !c.complet
                      ? `Illisible au-delà de ${MAX_SLICES} parts`
                      : '',
        barres_empilees: !several ? 'Choisissez d’abord « réparti par »' : !c.additif ? "Ces valeurs ne s'additionnent pas" : negative ? 'Impossible avec des valeurs négatives' : '',
        barres_groupees: !several ? 'Choisissez d’abord « réparti par »' : count > 12 ? 'Illisible au-delà de 12 groupes' : '',
        radar: ordered ? 'Un radar ne montre pas un ordre' : count < 3 || count > 8 ? 'Il faut de 3 à 8 catégories' : c.series.length > 3 ? 'Illisible au-delà de 3 répartitions' : negative ? 'Impossible avec des valeurs négatives' : '',
        chiffre: !c.additif && count > 1 ? "Ces valeurs ne s'additionnent pas" : '',
        tableau: ''
    };
    // « Barres » et ses variantes diraient la même chose : avec une répartition, on garde les noms précis.
    if (several) refusals.barres = 'Choisissez « empilées » ou « côte à côte »';
    if (several && !refusals.barres_horizontales) refusals.barres_horizontales = 'Choisissez « empilées » ou « côte à côte »';

    const advised = advise(c, refusals, count, several);
    return SHAPES.map((s) => ({ ...s, refusal: refusals[s.id], disabled: !!refusals[s.id], advised: s.id === advised }));
}

function advise(c: ChartData, refusals: Record<Shape, string>, count: number, several: boolean): Shape {
    if (count === 0) return 'tableau';
    if (count === 1 && !several) return refusals.chiffre ? 'tableau' : 'chiffre';
    // Une évolution se voit sur une courbe dès 6 mois. En dessous, des barres comparent mieux.
    if (c.par_mois && count >= 6) return 'courbe';
    if (several) return !refusals.barres_empilees ? 'barres_empilees' : !refusals.barres_groupees ? 'barres_groupees' : !refusals.courbe ? 'courbe' : 'tableau';
    if (c.par_mois || c.ordonne) return 'barres';
    // Un anneau convient à peu de parts, visibles et nettement différentes. Sinon, l'œil compare mieux des longueurs.
    const values = c.series[0].valeurs;
    const total = values.reduce((a, b) => a + b, 0);
    const distinct = count === 2 || (Math.max(...values) - Math.min(...values)) / total >= 0.15;
    if (!refusals.secteurs && count <= 4 && total > 0 && distinct && values.every((v) => v / total >= 0.05)) return 'secteurs';
    return count > 6 || c.libelles.some((l) => l.length > 12) ? 'barres_horizontales' : 'barres';
}

/** Forme à afficher : celle qui est enregistrée si elle convient encore aux données, sinon celle qui est conseillée. */
export function pickShape(choices: ShapeChoice[], wanted?: string | null): Shape {
    return (choices.find((s) => s.id === wanted && !s.refusal) ?? choices.find((s) => s.advised)!).id;
}

const day = new Intl.DateTimeFormat('fr', { day: 'numeric', month: 'short' });
const month = new Intl.DateTimeFormat('fr', { month: 'short', year: '2-digit' });

export function labelsOf(c: ChartData): string[] {
    if (c.ordonne && c.libelles.every((l) => /^\d{4}-\d{2}-\d{2}$/.test(l))) return c.libelles.map((l) => day.format(new Date(`${l}T00:00`)));
    return c.libelles.map((l) => (c.par_mois && /^\d{4}-\d{2}$/.test(l) ? month.format(new Date(`${l}-01T00:00`)) : l));
}

const short = (l: string) => (l.length > 24 ? `${l.slice(0, 23)}…` : l);

/** Type, données et options pour Chart.js, aux couleurs de l'application. */
export function drawing(c: ChartData, shape: Shape, measure: string | null, dark: boolean, lead?: string) {
    const { series, text, grid } = chartColors(dark);
    // Avec une couleur imposée, elle passe devant et la palette complète le reste.
    const colors = lead ? [...new Set([lead, ...topicColors(dark), ...series])] : series;
    const horizontal = shape === 'barres_horizontales';
    const line = shape === 'courbe' || shape === 'aires';
    const stacked = shape === 'barres_empilees' || shape === 'aires';
    const several = c.series.length > 1;
    const labels = labelsOf(c).map(short);
    const name = (s: ChartData['series'][number]) => s.nom ?? measure ?? 'Lignes';
    const font = { family: getComputedStyle(document.body).fontFamily, size: 13 };
    const legend = (display: boolean, position = 'bottom') => ({ display, position, labels: { color: text, font, usePointStyle: true, boxHeight: 7 } });
    const tooltip = { backgroundColor: ambiance().nav, titleFont: { ...font, weight: 600 }, bodyFont: font, padding: 11, cornerRadius: 6, boxPadding: 5, usePointStyle: true };
    const base = { maintainAspectRatio: false, animation: false, locale: 'fr' };

    if (shape === 'secteurs') {
        const values = c.series[0].valeurs;
        const total = values.reduce((a, b) => a + b, 0);
        const percent = (v: number) => (v / total).toLocaleString('fr', { style: 'percent', maximumFractionDigits: 1 });
        return {
            type: 'doughnut' as const,
            // La part est écrite dans la légende : on n'a pas à la deviner d'après l'angle.
            data: { labels: labels.map((l, i) => `${l} ${percent(values[i])}`), datasets: [{ data: values, backgroundColor: colors, borderWidth: 2, borderColor: dark ? '#16222f' : '#ffffff' }] },
            options: { ...base, cutout: '58%', plugins: { tooltip, legend: legend(true, 'right') } }
        };
    }
    if (shape === 'radar') {
        return {
            type: 'radar' as const,
            data: { labels, datasets: c.series.map((s, i) => ({ label: name(s), data: s.valeurs, borderColor: colors[i], backgroundColor: `${colors[i]}33`, borderWidth: 2, pointRadius: 3 })) },
            options: {
                ...base,
                plugins: { tooltip, legend: legend(several) },
                scales: { r: { beginAtZero: true, grid: { color: grid }, angleLines: { color: grid }, pointLabels: { color: text, font }, ticks: { color: text, font, backdropColor: 'transparent', maxTicksLimit: 5 } } }
            }
        };
    }
    /** Du plus grand au plus petit : le premier est mis en avant. */
    const ranked = !c.par_mois && !c.ordonne && labels.length > 2 && c.series[0].valeurs.every((v, n, all) => !n || v <= all[n - 1]);
    const labelAxis = { stacked, ticks: { color: text, font, autoSkip: !horizontal }, grid: { display: false }, border: { color: grid } };
    const valueAxis = { stacked, beginAtZero: true, ticks: { color: text, font, maxTicksLimit: 6 }, grid: { color: grid }, border: { display: false } };
    return {
        type: line ? ('line' as const) : ('bar' as const),
        data: {
            labels,
            datasets: c.series.map((s, i) =>
                line
                    ? {
                          label: name(s),
                          data: s.valeurs,
                          borderColor: colors[i],
                          backgroundColor: shape === 'aires' ? `${colors[i]}${several ? 'aa' : '33'}` : `${colors[i]}1c`,
                          // Une courbe seule porte un voile léger jusqu'à zéro ; à plusieurs, il brouillerait la lecture.
                          fill: shape === 'aires' ? (i ? '-1' : 'origin') : several ? false : 'origin',
                          borderWidth: 2.5,
                          pointBackgroundColor: colors[i],
                          pointHoverRadius: 6,
                          pointRadius: labels.length > 18 ? 0 : 3,
                          tension: 0
                      }
                    : {
                          label: name(s),
                          data: s.valeurs,
                          backgroundColor: !several && ranked ? s.valeurs.map((_, n) => (n ? `${colors[i]}80` : colors[i])) : colors[i],
                          borderRadius: stacked ? 0 : 4,
                          maxBarThickness: 44,
                          ...(c.ordonne ? { categoryPercentage: 1, barPercentage: 0.96, maxBarThickness: 200 } : {})
                      }
            )
        },
        options: {
            ...base,
            indexAxis: horizontal ? 'y' : 'x',
            interaction: { mode: 'index', axis: horizontal ? 'y' : 'x', intersect: false },
            plugins: { tooltip, legend: legend(several) },
            scales: horizontal ? { x: valueAxis, y: labelAxis } : { x: labelAxis, y: valueAxis }
        }
    };
}
