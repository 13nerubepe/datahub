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

/** Bleu, puis les trois métaux des niveaux de données. */
const SERIES = ['#24508f', '#c89a3a', '#7f9fc9', '#a4683c', '#a3aebb', '#4d7a74'];
const SERIES_SOMBRES = ['#6a96d6', '#d9ab4a', '#a9c2e6', '#bd7a49', '#7d8a9b', '#74aaa2'];

export function chartColors(dark: boolean) {
    return dark ? { series: SERIES_SOMBRES, text: ARDOISE[400], grid: ARDOISE[700] } : { series: SERIES, text: ARDOISE[500], grid: ARDOISE[200] };
}
