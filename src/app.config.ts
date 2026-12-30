import { registerLocaleData } from '@angular/common';
import localeFr from '@angular/common/locales/fr';
import { provideHttpClient, withFetch, withInterceptors } from '@angular/common/http';
import { ApplicationConfig, LOCALE_ID, provideZonelessChangeDetection } from '@angular/core';
import { provideRouter, TitleStrategy, withComponentInputBinding, withInMemoryScrolling } from '@angular/router';
import { ConfirmationService, MessageService } from 'primeng/api';
import { providePrimeNG } from 'primeng/config';
import { sessionInterceptor } from './app/core/session.service';
import { AppTitleStrategy } from './app/core/title.strategy';
import { DataHubPreset } from './app/layout/theme';
import { appRoutes } from './app.routes';

registerLocaleData(localeFr);

export const appConfig: ApplicationConfig = {
    providers: [
        provideRouter(appRoutes, withComponentInputBinding(), withInMemoryScrolling({ scrollPositionRestoration: 'enabled' })),
        provideHttpClient(withFetch(), withInterceptors([sessionInterceptor])),
        provideZonelessChangeDetection(),
        providePrimeNG({ theme: { preset: DataHubPreset, options: { darkModeSelector: '.app-dark' } } }),
        { provide: LOCALE_ID, useValue: 'fr' },
        { provide: TitleStrategy, useClass: AppTitleStrategy },
        MessageService,
        ConfirmationService
    ]
};
