import { Component } from '@angular/core';
import { RouterModule } from '@angular/router';
import { ConfirmDialogModule } from 'primeng/confirmdialog';
import { ToastModule } from 'primeng/toast';

@Component({
    selector: 'app-root',
    imports: [RouterModule, ToastModule, ConfirmDialogModule],
    template: `
        <p-toast />
        <p-confirmdialog [style]="{ width: '28rem', maxWidth: '92vw' }" />
        <router-outlet />
    `
})
export class AppComponent {}
