import { definePreset } from '@primeuix/themes';
import Aura from '@primeuix/themes/aura';

/** Couleurs de DataHub : bleu pétrole pour les actions, gris très clair pour le fond, corail dans les graphiques. */
export const PETROLE = {
    50: '#f1f6f7',
    100: '#dde9eb',
    200: '#b7d0d5',
    300: '#87b2b8',
    400: '#57929c',
    500: '#0f6472',
    600: '#0c525d',
    700: '#0a424b',
    800: '#08343b',
    900: '#062a30',
    950: '#041a1e'
};

export const BRUME = {
    0: '#ffffff',
    50: '#f8fafa',
    100: '#f2f6f6',
    200: '#dbe6e7',
    300: '#becbcd',
    400: '#899a9e',
    500: '#4f646a',
    600: '#3f565d',
    700: '#2c444b',
    800: '#18323a',
    900: '#112329',
    950: '#0b161a'
};

export const DataHubPreset = definePreset(Aura, {
    semantic: { primary: PETROLE, colorScheme: { light: { surface: BRUME }, dark: { surface: BRUME } } }
});

export const CHART_COLORS = ['#0f6472', '#e8785a', '#6fb3b8', '#e5b453', '#8a9ba0'];

export function chartColors(dark: boolean) {
    return dark ? { text: BRUME[400], grid: BRUME[700] } : { text: BRUME[500], grid: BRUME[200] };
}
