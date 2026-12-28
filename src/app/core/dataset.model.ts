export type ColumnType = 'nombre' | 'date' | 'booléen' | 'texte' | 'vide';

export interface ColumnProfile {
    name: string;
    type: ColumnType;
    missing: number;
    unique: number;
    min?: number;
    max?: number;
    mean?: number;
}

export interface Dataset {
    id: string;
    name: string;
    description: string;
    category: string;
    fileName: string;
    fileSize: number;
    rowCount: number;
    columns: ColumnProfile[];
    createdAt: string;
}

export interface ParsedCsv {
    delimiter: string;
    headers: string[];
    rows: string[][];
}
