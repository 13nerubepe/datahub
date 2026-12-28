import { decodeCsv, distribution, parseCsv, profileColumns, toCsv, toNumber } from './csv';

describe('csv', () => {
    it('détecte le point-virgule et ignore le BOM', () => {
        const csv = parseCsv('\uFEFFville;prix\r\nParis;"1 200,50"\r\nLyon;900\r\n');
        expect(csv.delimiter).toBe(';');
        expect(csv.headers).toEqual(['ville', 'prix']);
        expect(csv.rows).toEqual([
            ['Paris', '1 200,50'],
            ['Lyon', '900']
        ]);
    });

    it('gère les guillemets, séparateurs et retours à la ligne dans une cellule', () => {
        expect(parseCsv('a,b\n"x, ""y""","l1\nl2"').rows).toEqual([['x, "y"', 'l1\nl2']]);
    });

    it('complète les lignes courtes et renomme les en-têtes vides ou en double', () => {
        const csv = parseCsv('a,a,\n1\n1,2,3');
        expect(csv.headers).toEqual(['a', 'a (2)', 'Colonne 3']);
        expect(csv.rows[0]).toEqual(['1', '', '']);
    });

    it('refuse un fichier vide, sans données ou mal fermé', () => {
        expect(() => parseCsv('')).toThrowError(/vide/);
        expect(() => parseCsv('a,b')).toThrowError(/en-têtes/);
        expect(() => parseCsv('a,b\n"x,1')).toThrowError(/guillemet/);
    });

    it('lit le Windows-1252', () => {
        expect(decodeCsv(new Uint8Array([0xe9, 0x74, 0xe9]).buffer)).toBe('été');
    });

    it('reconnaît les nombres sans abîmer les codes postaux', () => {
        expect(toNumber('1 234,5')).toBe(1234.5);
        expect(toNumber('0,5')).toBe(0.5);
        expect(toNumber('01000')).toBeNull();
        expect(toNumber('12a')).toBeNull();
    });

    it('calcule le profil des colonnes', () => {
        const [n, d, b, t, v] = profileColumns(
            ['n', 'd', 'b', 't', 'v'],
            [
                ['10', '31/12/2025', 'oui', 'x', ''],
                ['20', '2026-01-01', 'non', '5', 'NA'],
                ['', '01/02/2026', 'oui', 'x', '']
            ]
        );
        expect(n).toEqual({ name: 'n', type: 'nombre', missing: 1, unique: 2, min: 10, max: 20, mean: 15 });
        expect([d.type, b.type, t.type, v.type]).toEqual(['date', 'booléen', 'texte', 'vide']);
    });

    it('répartit toutes les valeurs dans l’histogramme', () => {
        const rows = Array.from({ length: 101 }, (_, i) => [String(i)]);
        const [column] = profileColumns(['n'], rows);
        const { counts } = distribution(column, 0, rows);
        expect(counts.length).toBe(10);
        expect(counts.reduce((a, c) => a + c, 0)).toBe(101);
    });

    it('réimporte à l’identique ce qui a été exporté', () => {
        const rows = [
            ['a;b', 'dit "ok"'],
            ['ligne\n2', '']
        ];
        const csv = parseCsv(toCsv(['x', 'y'], rows));
        expect(csv.headers).toEqual(['x', 'y']);
        expect(csv.rows).toEqual(rows);
    });
});
