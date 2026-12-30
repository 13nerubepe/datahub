import { ChartData } from './warehouse.api';
import { chartColors } from '@/app/layout/theme';

/** Traduit les données de l'entrepôt pour Chart.js, aux couleurs de l'application. */
export function toChart(c: ChartData, measure: string | null, dark: boolean) {
    const { series } = chartColors(dark);
    const month = new Intl.DateTimeFormat('fr', { month: 'short', year: '2-digit' });
    return {
        labels: c.libelles.map((l) => (c.par_mois && /^\d{4}-\d{2}$/.test(l) ? month.format(new Date(`${l}-01T00:00`)) : l.length > 24 ? `${l.slice(0, 23)}…` : l)),
        datasets: c.series.map((s, i) => ({ label: s.nom ?? measure ?? 'Lignes', data: s.valeurs, backgroundColor: series[i], maxBarThickness: 48 }))
    };
}

export function chartOptions(c: ChartData | null, dark: boolean, horizontal = false) {
    const { text, grid } = chartColors(dark);
    const labels = { stacked: true, ticks: { color: text, autoSkip: !horizontal }, grid: { display: false } };
    const values = { stacked: true, beginAtZero: true, ticks: { color: text, maxTicksLimit: 6 }, grid: { color: grid } };
    return {
        indexAxis: horizontal ? 'y' : 'x',
        maintainAspectRatio: false,
        animation: false,
        locale: 'fr',
        interaction: { mode: 'index', axis: horizontal ? 'y' : 'x', intersect: false },
        plugins: { legend: { display: (c?.series.length ?? 0) > 1, position: 'bottom', labels: { color: text } } },
        scales: horizontal ? { x: values, y: labels } : { x: labels, y: values }
    };
}
