import { DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, linkedSignal, output } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ChartModule } from 'primeng/chart';
import { SelectModule } from 'primeng/select';
import { drawing, labelsOf, pickShape, Shape, SHAPES, shapesFor } from '@/app/core/chart';
import { ChartData } from '@/app/core/warehouse.api';
import { LayoutService } from '@/app/layout/service/layout.service';

/** Graphique dont la forme s'adapte aux données. On peut en choisir une autre parmi celles qui conviennent. */
@Component({
    selector: 'app-chart-view',
    imports: [ChartModule, DecimalPipe, FormsModule, SelectModule],
    template: `
        <div class="flex flex-wrap items-start justify-between gap-3 mb-4">
            <div class="min-w-0"><ng-content /></div>
            <p-select
                [options]="choices()"
                optionLabel="label"
                optionValue="id"
                optionDisabled="disabled"
                size="small"
                appendTo="body"
                styleClass="shape-select"
                scrollHeight="26rem"
                ariaLabel="Forme du graphique"
                [ngModel]="shape()"
                (ngModelChange)="choose($event)"
                panelStyleClass="shape-panel"
            >
                <ng-template #selectedItem let-s>
                    <span class="flex items-center gap-2" [title]="s.label"
                        ><i [class]="'pi ' + s.icon"></i><span class="shape-name">{{ s.label }}</span></span
                    >
                </ng-template>
                <ng-template #item let-s>
                    <span class="flex items-start gap-3">
                        <i [class]="'pi mt-1 ' + s.icon"></i>
                        <span>
                            <span class="block">{{ s.label }}</span>
                            @if (s.advised || s.refusal) {
                                <span class="block text-sm text-muted-color">{{ s.advised ? 'Conseillé pour ces données' : s.refusal }}</span>
                            }
                        </span>
                    </span>
                </ng-template>
            </p-select>
        </div>

        @if (outdated()) {
            <p class="text-sm text-muted-color mb-3">La forme enregistrée ne convient plus à ces données. En voici une adaptée.</p>
        }
        @if (!data().libelles.length) {
            <p class="text-muted-color">Aucune ligne à montrer.</p>
        } @else if (shape() === 'chiffre') {
            <div class="flex items-center justify-center" [style.min-height]="height()">
                <span class="text-center">
                    <span class="block font-semibold tabular-nums" style="font-size: clamp(2.2rem, 6vw, 3.6rem); line-height: 1.1">{{ data().total | number: '1.0-2' }}</span>
                    <span class="block text-muted-color mt-2">{{ labels().length === 1 ? labels()[0] : measureName() }}</span>
                </span>
            </div>
        } @else if (shape() === 'tableau') {
            <div class="overflow-auto" [style.max-height]="height()">
                <table class="plain">
                    <thead>
                        <tr>
                            <th></th>
                            @for (s of data().series; track $index) {
                                <th class="text-right">{{ s.nom ?? measureName() }}</th>
                            }
                        </tr>
                    </thead>
                    <tbody>
                        @for (l of labels(); track $index; let i = $index) {
                            <tr>
                                <td>{{ l }}</td>
                                @for (s of data().series; track $index) {
                                    <td class="text-right">{{ s.valeurs[i] | number: '1.0-2' }}</td>
                                }
                            </tr>
                        }
                    </tbody>
                </table>
            </div>
        } @else {
            <!-- Chart.js ne change pas de type : un nouveau graphique est créé à chaque forme. -->
            @for (d of [drawn()]; track shape()) {
                <p-chart [type]="d.type" [data]="d.data" [options]="$any(d.options)" [height]="height()" [ariaLabel]="label()" (onDataSelect)="picked.emit($event.element.index)" />
            }
        }
    `,
    host: { class: 'block min-w-0' }
})
export class ChartView {
    private layout = inject(LayoutService);

    data = input.required<ChartData>();
    measure = input<string | null>(null);
    label = input('Graphique');
    height = input('17rem');
    /** Couleur principale du graphique, à la place de celle de l'application. */
    color = input<string>();
    /** Rang de la barre ou de la part sur laquelle on clique. */
    picked = output<number>();
    /** Forme enregistrée pour toute la structure. */
    saved = input<string | null | undefined>(null);
    /** Nouvelle forme choisie, ou null si c'est celle qui est conseillée. */
    changed = output<Shape | null>();

    /** Forme réellement affichée, reprise dans les exports. */
    displayed = output<Shape>();

    private wanted = linkedSignal(() => this.saved() ?? null);
    choices = computed(() => shapesFor(this.data()));
    shape = computed(() => pickShape(this.choices(), this.wanted()));
    outdated = computed(() => !!this.saved() && this.wanted() === this.saved() && this.shape() !== this.saved() && SHAPES.some((s) => s.id === this.saved()));
    measureName = computed(() => (this.measure() ?? 'lignes').replaceAll('_', ' '));
    labels = computed(() => labelsOf(this.data()));
    drawn = computed(() => drawing(this.data(), this.shape(), this.measureName(), this.layout.isDarkTheme(), this.color()));

    constructor() {
        effect(() => this.displayed.emit(this.shape()));
    }

    choose(id: Shape) {
        this.wanted.set(id);
        this.changed.emit(this.choices().find((s) => s.id === id)?.advised ? null : id);
    }
}
