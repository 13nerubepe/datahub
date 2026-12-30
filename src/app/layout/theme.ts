import { definePreset } from '@primeuix/themes';
import Aura from '@primeuix/themes/aura';

/** Couleurs de DataHub : vert olive pour les actions, crème pour le fond. */
export const OLIVE = {
    50: '#f7f8ec',
    100: '#edefd3',
    200: '#dbe0ab',
    300: '#c3cb7b',
    400: '#98a548',
    500: '#6b752d',
    600: '#575f25',
    700: '#454b1f',
    800: '#383d1c',
    900: '#30341a',
    950: '#191b0b'
};

export const CREME = {
    0: '#fffdf7',
    50: '#fbf6ea',
    100: '#f5eedc',
    200: '#e9dfc8',
    300: '#d6c9ab',
    400: '#aa9c7e',
    500: '#6f634b',
    600: '#5c523d',
    700: '#4a4232',
    800: '#322d22',
    900: '#211d16',
    950: '#14110c'
};

export const DataHubPreset = definePreset(Aura, {
    semantic: { primary: OLIVE, colorScheme: { light: { surface: CREME }, dark: { surface: CREME } } }
});

export const CHART_COLORS = ['#6b752d', '#d19a45', '#8c4a2f', '#4f7d7a', '#b5a888'];

export function chartColors(dark: boolean) {
    return dark ? { text: CREME[400], grid: CREME[700] } : { text: CREME[500], grid: CREME[200] };
}
