import { signal } from '@angular/core';
import { definePreset } from '@primeuix/themes';
import Aura from '@primeuix/themes/aura';

/** Couleurs de DataHub : bleu encre pour les actions, gris froid pour les surfaces. */
export const ENCRE = {
    50: '#eef3fa',
    100: '#d9e4f3',
    200: '#b5cae7',
    300: '#93b3dd',
    400: '#7fa6dd',
    500: '#24508f',
    600: '#1d4278',
    700: '#183661',
    800: '#142b4d',
    900: '#10233e',
    950: '#0a1728'
};

export const ARDOISE = {
    0: '#ffffff',
    50: '#f7f8fa',
    100: '#eff2f5',
    200: '#dfe4ea',
    300: '#c6ced8',
    400: '#939fae',
    500: '#5a6878',
    600: '#495667',
    700: '#364252',
    800: '#223042',
    900: '#16222f',
    950: '#0e1721'
};

export const DataHubPreset = definePreset(Aura, {
    semantic: { primary: ENCRE, colorScheme: { light: { surface: ARDOISE }, dark: { surface: ARDOISE } } },
    components: {
        button: {
            colorScheme: {
                light: { outlined: { secondary: { borderColor: '{surface.300}', color: '{surface.700}', hoverBackground: '{surface.50}', activeBackground: '{surface.100}' } }, text: { secondary: { color: '{surface.600}' } } },
                dark: { outlined: { secondary: { borderColor: '{surface.600}', color: '{surface.200}' } }, text: { secondary: { color: '{surface.300}' } } }
            }
        },
        datatable: {
            colorScheme: {
                light: { headerCell: { background: '{surface.50}', color: '{surface.600}' } },
                dark: { headerCell: { background: '{surface.800}', color: '{surface.300}' } }
            }
        }
    }
});

/** Ambiances au choix. Une ambiance règle ensemble la couleur principale, le fond, le menu et les graphiques. */
export interface Ambiance {
    id: string;
    label: string;
    primary: Record<number, string>;
    surface: Record<number, string>;
    /** Fond du menu, repris dans les présentations exportées. */
    nav: string;
    series: string[];
    seriesDark: string[];
    /** Une couleur par sujet du tableau de bord : ventes, dépenses, stock… Assez foncées pour du texte blanc. */
    topics: string[];
    topicsDark: string[];
}

const BRUME_MAUVE = { 0: '#ffffff', 50: '#f9f7f8', 100: '#f1edf0', 200: '#e3dce1', 300: '#cdc3cb', 400: '#a1949e', 500: '#6e616b', 600: '#584d56', 700: '#443a42', 800: '#30282e', 900: '#221c21', 950: '#171216' };
const IVOIRE = { 0: '#ffffff', 50: '#fafaf5', 100: '#f3f4ea', 200: '#e3e6d6', 300: '#cbd0bb', 400: '#9da28d', 500: '#656a56', 600: '#505445', 700: '#3d4135', 800: '#2b2e25', 900: '#1e201a', 950: '#141611' };

export const AMBIANCES: Ambiance[] = [
    {
        id: 'encre',
        label: 'Bleu encre',
        primary: ENCRE,
        surface: ARDOISE,
        nav: '#14243a',
        series: ['#24508f', '#c89a3a', '#7f9fc9', '#a4683c', '#a3aebb', '#4d7a74'],
        seriesDark: ['#6a96d6', '#d9ab4a', '#a9c2e6', '#bd7a49', '#7d8a9b', '#74aaa2'],
        topics: ['#534ab7', '#c24e26', '#185fa5', '#007a55'],
        topicsDark: ['#8f87ea', '#e0744a', '#4a92d8', '#2f9f7c']
    },
    {
        id: 'prune',
        label: 'Prune et corail',
        primary: { 50: '#f7f1f5', 100: '#ecdfe8', 200: '#d9c1d1', 300: '#cda9c1', 400: '#c698b7', 500: '#70455f', 600: '#5d384f', 700: '#4c2d40', 800: '#3b2332', 900: '#2b1925', 950: '#1c1018' },
        surface: BRUME_MAUVE,
        nav: '#38293a',
        series: ['#70455f', '#d0623f', '#b39a45', '#a98fa3', '#8aa08c', '#d9a08c'],
        seriesDark: ['#c698b7', '#e8805c', '#cdb55f', '#8f7489', '#9db89f', '#eab8a5'],
        topics: ['#70455f', '#b5482c', '#7d6620', '#4a6b56'],
        topicsDark: ['#c698b7', '#e8805c', '#cdb55f', '#9db89f']
    },
    {
        id: 'corail',
        label: 'Corail et mauve',
        primary: { 50: '#fdf3ef', 100: '#fae2da', 200: '#f3c3b4', 300: '#efa994', 400: '#ec9176', 500: '#b5482c', 600: '#983b23', 700: '#7b301d', 800: '#5f2517', 900: '#451b11', 950: '#2c110a' },
        surface: BRUME_MAUVE,
        nav: '#4a3f48',
        series: ['#c25233', '#7d6577', '#b39a45', '#e0a48f', '#8aa08c', '#4f4149'],
        seriesDark: ['#ec9176', '#b79bb0', '#cdb55f', '#a8674f', '#9db89f', '#d6c6d0'],
        topics: ['#b5482c', '#6b5567', '#7d6620', '#4a6b56'],
        topicsDark: ['#ec9176', '#b79bb0', '#cdb55f', '#9db89f']
    },
    {
        id: 'sauge',
        label: 'Sauge et ivoire',
        primary: { 50: '#f3f6ee', 100: '#e3ead8', 200: '#c8d4b5', 300: '#b3c39b', 400: '#a5b88a', 500: '#54673f', 600: '#455534', 700: '#374429', 800: '#2a341f', 900: '#1e2617', 950: '#13180e' },
        surface: IVOIRE,
        nav: '#2f3a2a',
        series: ['#54673f', '#d0623f', '#b39a45', '#9fb08c', '#7d6577', '#dcb9a4'],
        seriesDark: ['#a5b88a', '#e8805c', '#cdb55f', '#6f8259', '#b79bb0', '#e6c9b8'],
        topics: ['#54673f', '#b5482c', '#7d6620', '#6b5567'],
        topicsDark: ['#a5b88a', '#e8805c', '#cdb55f', '#b79bb0']
    }
];

const MEMOIRE = 'datahub-ambiance';

function remembered(): Ambiance {
    let id: string | null = null;
    try {
        id = localStorage.getItem(MEMOIRE);
    } catch {
        // Stockage du navigateur refusé : on garde l'ambiance de départ.
    }
    return AMBIANCES.find((a) => a.id === id) ?? AMBIANCES[0];
}

export const ambiance = signal(remembered());
document.documentElement.dataset['ambiance'] = ambiance().id;

export function chooseAmbiance(a: Ambiance) {
    ambiance.set(a);
    document.documentElement.dataset['ambiance'] = a.id;
    try {
        localStorage.setItem(MEMOIRE, a.id);
    } catch {
        // Le choix vaut alors jusqu'à la fermeture de la page.
    }
}

/** Thème de départ, déjà aux couleurs choisies, pour ne pas les voir changer à l'ouverture. */
export const startPreset = () => definePreset(DataHubPreset, { semantic: { primary: ambiance().primary, colorScheme: { light: { surface: ambiance().surface }, dark: { surface: ambiance().surface } } } });

export function chartColors(dark: boolean) {
    const { series, seriesDark, surface } = ambiance();
    return dark ? { series: seriesDark, text: surface[400], grid: surface[700] } : { series, text: surface[500], grid: surface[200] };
}

export const topicColors = (dark: boolean) => (dark ? ambiance().topicsDark : ambiance().topics);

/** Couleur d'un sujet du tableau de bord. Au-delà de quatre sujets, les titres des graphiques font la différence. */
export function topicColor(topic: number, dark: boolean): string {
    const colors = topicColors(dark);
    return colors[topic % colors.length];
}
