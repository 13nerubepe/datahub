import { ColumnProfile, ColumnType, ParsedCsv } from './dataset.model';

const DELIMITERS = [',', ';', '\t', '|'];
const MISSING = new Set(['', 'na', 'n/a', 'null', 'nan']);
const BOOLEANS = new Set(['true', 'false', 'vrai', 'faux', 'oui', 'non', 'yes', 'no']);

/** Les CSV exportés par Excel en français sont souvent en Windows-1252 et non en UTF-8. */
export function decodeCsv(buffer: ArrayBuffer): string {
    try {
        return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
    } catch {
        return new TextDecoder('windows-1252').decode(buffer);
    }
}

/** Compte les séparateurs de la première ligne, hors guillemets. */
export function detectDelimiter(text: string): string {
    const counts = new Map(DELIMITERS.map((d) => [d, 0]));
    let quoted = false;
    for (const char of text) {
        if (char === '"') quoted = !quoted;
        else if (!quoted && (char === '\n' || char === '\r')) break;
        else if (!quoted && counts.has(char)) counts.set(char, counts.get(char)! + 1);
    }
    return DELIMITERS.reduce((best, d) => (counts.get(d)! > counts.get(best)! ? d : best));
}

export function parseCsv(input: string): ParsedCsv {
    const text = input.replace(/^\uFEFF/, '').replace(/^[\r\n]+/, '');
    const delimiter = detectDelimiter(text);
    const lines: string[][] = [];
    let line: string[] = [];
    let cell = '';
    let quoted = false;

    const endLine = () => {
        line.push(cell);
        cell = '';
        if (line.length > 1 || line[0].trim() !== '') lines.push(line);
        line = [];
    };

    for (let i = 0; i < text.length; i++) {
        const char = text[i];
        if (quoted) {
            if (char !== '"') cell += char;
            else if (text[i + 1] === '"') {
                cell += '"';
                i++;
            } else quoted = false;
        } else if (char === '"' && cell === '') quoted = true;
        else if (char === delimiter) {
            line.push(cell);
            cell = '';
        } else if (char === '\n' || char === '\r') {
            if (char === '\r' && text[i + 1] === '\n') i++;
            endLine();
        } else cell += char;
    }
    if (quoted) throw new Error("Un guillemet ouvert n'est jamais refermé dans le fichier.");
    if (cell !== '' || line.length) endLine();
    if (!lines.length) throw new Error('Le fichier est vide.');
    if (lines.length === 1) throw new Error("Le fichier ne contient qu'une ligne d'en-têtes, sans données.");

    const [head, ...body] = lines;
    const width = body.reduce((max, row) => Math.max(max, row.length), head.length);
    const headers = uniqueHeaders(Array.from({ length: width }, (_, i) => head[i]?.trim() || `Colonne ${i + 1}`));
    const rows = body.map((row) => Array.from({ length: width }, (_, i) => row[i] ?? ''));
    return { delimiter, headers, rows };
}

function uniqueHeaders(names: string[]): string[] {
    const used = new Set<string>();
    return names.map((name) => {
        let candidate = name;
        for (let n = 2; used.has(candidate); n++) candidate = `${name} (${n})`;
        used.add(candidate);
        return candidate;
    });
}

export function isMissing(value: string): boolean {
    return MISSING.has(value.trim().toLowerCase());
}

/** Accepte 1234.5, 1 234,5 et 1.2e3. Un zéro initial (code postal, téléphone) reste du texte. */
export function toNumber(value: string): number | null {
    const compact = value.trim().replace(/[\s\u00A0\u202F]/g, '');
    if (/^[+-]?0\d/.test(compact)) return null;
    const normalized = compact.replace(',', '.');
    return /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(normalized) ? Number(normalized) : null;
}

function isDate(value: string): boolean {
    const text = value.trim();
    const iso = /^(\d{4})-(\d{2})-(\d{2})([T ]\d{2}:\d{2}.*)?$/.exec(text);
    const fr = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})( \d{2}:\d{2}.*)?$/.exec(text);
    if (!iso && !fr) return false;
    const [y, m, d] = iso ? [+iso[1], +iso[2], +iso[3]] : [+fr![3], +fr![2], +fr![1]];
    const date = new Date(y, m - 1, d);
    return date.getFullYear() === y && date.getMonth() === m - 1 && date.getDate() === d;
}

function detectType(values: string[]): ColumnType {
    if (!values.length) return 'vide';
    if (values.every((v) => toNumber(v) !== null)) return 'nombre';
    if (values.every(isDate)) return 'date';
    if (values.every((v) => BOOLEANS.has(v.trim().toLowerCase()))) return 'booléen';
    return 'texte';
}

export function profileColumns(headers: string[], rows: string[][]): ColumnProfile[] {
    return headers.map((name, index) => {
        const values = rows.map((row) => row[index]).filter((v) => !isMissing(v));
        const profile: ColumnProfile = {
            name,
            type: detectType(values),
            missing: rows.length - values.length,
            unique: new Set(values.map((v) => v.trim())).size
        };
        if (profile.type === 'nombre') {
            let min = Infinity;
            let max = -Infinity;
            let sum = 0;
            for (const value of values) {
                const n = toNumber(value)!;
                if (n < min) min = n;
                if (n > max) max = n;
                sum += n;
            }
            Object.assign(profile, { min, max, mean: sum / values.length });
        }
        return profile;
    });
}

export interface Distribution {
    labels: string[];
    counts: number[];
}

/** Histogramme en 10 classes au plus pour un nombre, 10 valeurs les plus fréquentes sinon. */
export function distribution(column: ColumnProfile, index: number, rows: string[][]): Distribution {
    const values = rows.map((row) => row[index]).filter((v) => !isMissing(v));
    if (column.type === 'nombre' && column.unique > 10) {
        const min = column.min!;
        const step = (column.max! - min) / 10;
        const counts = new Array<number>(10).fill(0);
        for (const value of values) counts[Math.min(9, Math.floor((toNumber(value)! - min) / step))]++;
        const format = new Intl.NumberFormat('fr', { maximumSignificantDigits: 4 });
        return { labels: counts.map((_, i) => `${format.format(min + i * step)} à ${format.format(min + (i + 1) * step)}`), counts };
    }
    const frequency = new Map<string, number>();
    for (const value of values) frequency.set(value.trim(), (frequency.get(value.trim()) ?? 0) + 1);
    const entries = [...frequency].sort((a, b) => (column.type === 'nombre' ? toNumber(a[0])! - toNumber(b[0])! : b[1] - a[1])).slice(0, 10);
    return { labels: entries.map((e) => e[0]), counts: entries.map((e) => e[1]) };
}

export function toCsv(headers: string[], rows: string[][]): string {
    const escape = (value: string) => (/[;"\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value);
    return '\uFEFF' + [headers, ...rows].map((row) => row.map(escape).join(';')).join('\r\n');
}
