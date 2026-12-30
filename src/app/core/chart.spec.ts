import { drawing, pickShape, Shape, shapesFor } from './chart';
import { ChartData } from './warehouse.api';

const months = (n: number) => Array.from({ length: n }, (_, i) => `${2024 + Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, '0')}`);
const data = (libelles: string[], valeurs: number[] | number[][], more: Partial<ChartData> = {}): ChartData => {
    const list = (Array.isArray(valeurs[0]) ? valeurs : [valeurs]) as number[][];
    return { total: 0, par_mois: false, additif: true, complet: true, libelles, series: list.map((v, i) => ({ nom: list.length > 1 ? `s${i}` : null, valeurs: v })), ...more };
};
const advised = (c: ChartData) => pickShape(shapesFor(c));
const refused = (c: ChartData, id: Shape) => shapesFor(c).find((s) => s.id === id)!.refusal;

describe('Choix de la forme du graphique', () => {
    it('conseille une forme adaptée aux données', () => {
        expect(advised(data(months(8), [1, 2, 3, 4, 5, 6, 7, 8], { par_mois: true }))).toBe('courbe');
        expect(advised(data(months(3), [1, 2, 3], { par_mois: true }))).toBe('barres');
        expect(advised(data(['F', 'M'], [40, 60]))).toBe('secteurs');
        expect(advised(data(['A', 'B', 'C'], [1000, 900, 2]))).toBe('barres');
        expect(advised(data(['A', 'B', 'C', 'D'], [27, 25, 24, 24]))).toBe('barres');
        expect(advised(data(['A', 'B', 'C'], [60, 30, 10]))).toBe('secteurs');
        expect(advised(data(['Produit au nom très long', 'B', 'C', 'D', 'E'], [5, 4, 3, 2, 1]))).toBe('barres_horizontales');
        expect(advised(data(['Douala'], [12]))).toBe('chiffre');
        expect(advised(data([], []))).toBe('tableau');
        expect(advised(data(['A', 'B'], [[1, 2], [3, 4]]))).toBe('barres_empilees'); // prettier-ignore
        expect(advised(data(['0 à 10', '10 à 20'], [5, 9], { ordonne: true }))).toBe('barres');
    });

    it('écarte les formes qui tromperaient le lecteur', () => {
        const averages = data(['Maths', 'Français', 'SVT'], [12, 11, 14], { additif: false });
        expect(refused(averages, 'secteurs')).toContain('additionnent');
        expect(refused(averages, 'chiffre')).toContain('additionnent');
        expect(advised(averages)).toBe('barres');
        expect(refused(data(['A', 'B'], [5, -2]), 'secteurs')).toContain('négatives');
        expect(refused(data(['A', 'B', 'C'], [5, 4, 3], { complet: false }), 'secteurs')).toContain('parts');
        expect(refused(data(['A', 'B', 'C'], [5, 4, 3]), 'courbe')).toContain('temps');
        expect(refused(data(['A', 'B', 'C'], [5, 4, 3]), 'barres_empilees')).toContain('réparti par');
        expect(refused(data(['A', 'B'], [[1, 2], [3, 4]], { additif: false }), 'barres_empilees')).toBeTruthy(); // prettier-ignore
    });

    it('conseille toujours une forme qui convient', () => {
        for (const n of [0, 1, 2, 5, 12, 36])
            for (const par_mois of [true, false])
                for (const additif of [true, false])
                    for (const signe of [1, -1])
                        for (const series of [1, 3]) {
                            const c = data(months(n), Array.from({ length: series }, () => months(n).map((_, i) => (i + 1) * signe)), { par_mois, additif }); // prettier-ignore
                            const choice = shapesFor(c).filter((s) => s.advised);
                            expect(choice.length).toBe(1);
                            expect(choice[0].refusal).toBe('');
                            for (const s of shapesFor(c)) if (!s.refusal && n) expect(() => drawing(c, s.id, 'montant', false)).not.toThrow();
                        }
    });

    it('revient à la forme conseillée si le choix enregistré ne convient plus', () => {
        const two = data(['F', 'M'], [40, 60]);
        expect(pickShape(shapesFor(two), 'barres')).toBe('barres');
        expect(pickShape(shapesFor(two), 'courbe')).toBe('secteurs');
    });
});
