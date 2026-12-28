import { addColumn, cleanOrigin, emptyValue, removeColumn, toIdentifier } from './recipe';
import { Recipe } from './warehouse.api';

const recipe = (): Recipe => ({
    nom: 'ventes',
    colonnes: [],
    cle: [],
    origines: [
        {
            table: 'a/lignes',
            jointures: [
                { table: 'a/commandes', gauche: 'a/lignes/cmd', droite: 'id' },
                { table: 'a/clients', gauche: 'a/commandes/client', droite: 'id' }
            ],
            filtres: [{ colonne: 'a/clients/ville', operateur: 'rempli', valeur: '' }],
            valeurs: []
        },
        { table: 'b/tickets', jointures: [], filtres: [], valeurs: [] }
    ]
});

describe('recipe', () => {
    it('fabrique des noms valides', () => {
        expect(toIdentifier('Prix total (€)')).toBe('prix_total');
        expect(toIdentifier('Été 2025')).toBe('ete_2025');
        expect(toIdentifier('2025')).toBe('c_2025');
    });

    it('garde une valeur par colonne dans chaque origine', () => {
        const r = recipe();
        addColumn(r, 'ville', 'texte', [emptyValue('a/clients/ville')]);
        addColumn(r, 'total', 'nombre', []);
        r.cle = ['ville'];
        expect(r.origines.map((o) => o.valeurs.length)).toEqual([2, 2]);
        removeColumn(r, 0);
        expect(r.origines.map((o) => o.valeurs.length)).toEqual([1, 1]);
        expect(r.cle).toEqual([]);
    });

    it('retire en cascade ce qui dépend d’une table supprimée', () => {
        const r = recipe();
        addColumn(r, 'ville', 'texte', [emptyValue('a/clients/ville')]);
        r.origines[0].jointures.splice(0, 1);
        cleanOrigin(r.origines[0]);
        expect(r.origines[0].jointures).toEqual([]);
        expect(r.origines[0].filtres).toEqual([]);
        expect(r.origines[0].valeurs[0].colonne).toBeNull();
    });
});
