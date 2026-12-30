import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { firstValueFrom, Observable } from 'rxjs';
import { ConfirmationService, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { DialogModule } from 'primeng/dialog';
import { InputTextModule } from 'primeng/inputtext';
import { MessageModule } from 'primeng/message';
import { SelectModule } from 'primeng/select';
import { TextareaModule } from 'primeng/textarea';
import { CountUp } from '@/app/core/count-up';
import { SessionService } from '@/app/core/session.service';
import { apiError, Decision, DecisionInput, Indicator, Point, Steering, WarehouseApi } from '@/app/core/warehouse.api';

const SEVERITY = { urgent: { label: 'Urgent', icon: 'pi-exclamation-circle' }, attention: { label: 'À surveiller', icon: 'pi-exclamation-triangle' }, info: { label: 'À savoir', icon: 'pi-info-circle' } } as const;
const STATUS = { a_faire: 'À faire', faite: 'Faite', abandonnee: 'Abandonnée' } as const;

/** Ce qui va, ce qui ne va pas, et ce qui a été décidé. */
@Component({
    imports: [CountUp, FormsModule, RouterLink, ButtonModule, DialogModule, InputTextModule, MessageModule, SelectModule, TextareaModule, DatePipe, DecimalPipe],
    template: `
        <div class="page-head">
            <h1 class="text-2xl font-semibold">Tableau de décision</h1>
            @if (edit() && data()?.indicateurs?.length) {
                <p-button label="Noter une décision" icon="pi pi-plus" styleClass="no-print" (onClick)="write()" />
            }
        </div>

        @if (error()) {
            <p-message severity="error">{{ error() }}</p-message>
        } @else if (!data()) {
            <p class="text-muted-color">Chargement…</p>
        } @else if (!data()!.indicateurs.length && !data()!.points.length) {
            <div class="card">
                <p class="mb-5">Cette page se remplit à partir de vos rapports. Préparez-en au moins un pour voir vos chiffres clés et les points à traiter.</p>
                @if (edit()) {
                    <a pButton routerLink="/rapports">Préparer mes rapports</a>
                }
            </div>
        }

        @if (data(); as d) {
            @if (d.indicateurs.length || d.points.length) {
                <section aria-labelledby="todo" class="card">
                    <h2 id="todo" class="text-xl font-semibold mb-1">Points à traiter</h2>
                    @for (p of d.points; track p.cle) {
                        <div class="point" [class]="p.gravite">
                            <i class="pi" [class]="severity[p.gravite].icon" aria-hidden="true"></i>
                            <div class="grow min-w-0">
                                <h3 class="font-semibold">{{ p.titre }}</h3>
                                <p class="text-muted-color">{{ p.detail }}</p>
                                <p class="text-sm mt-1 flex flex-wrap gap-x-5">
                                    <span class="level">{{ severity[p.gravite].label }}</span>
                                    @if (p.rapport) {
                                        <a routerLink="/entrepot" [queryParams]="{ table: p.rapport }" class="text-primary hover:underline">Voir le détail</a>
                                    }
                                    @if (decided(p)) {
                                        <span class="text-muted-color"><i class="pi pi-check mr-1"></i>Une décision est en cours</span>
                                    }
                                </p>
                            </div>
                            @if (edit() && !decided(p)) {
                                <p-button label="Décider" size="small" severity="secondary" [outlined]="true" styleClass="no-print" (onClick)="write(p)" />
                            }
                        </div>
                    } @empty {
                        <p class="text-muted-color mt-2">Rien à signaler d'après vos données.</p>
                    }
                </section>
            }

            @if (d.indicateurs.length) {
                <h2 class="text-xl font-semibold mt-8 mb-4">Chiffres clés</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5 mb-5">
                    @for (i of d.indicateurs; track i.cle) {
                        <div class="card mb-0!">
                            <p class="text-muted-color">{{ i.fiche }}, {{ i.libelle }}</p>
                            <p class="text-3xl font-semibold tabular-nums" [countUp]="i.valeur"></p>
                            <p class="text-sm text-muted-color">en {{ i.mois }}</p>
                            @if (curve(i); as c) {
                                <div class="spark" role="img" [attr.aria-label]="'Derniers mois : ' + trend(i)" [title]="trend(i)">
                                    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                                        <path class="wash" [attr.d]="c.line + 'V100H0Z'" />
                                        <path class="curve" [attr.d]="c.line" vector-effect="non-scaling-stroke" />
                                    </svg>
                                    <span [style.top.%]="c.end"></span>
                                </div>
                            }
                            <p class="mt-3" [class]="tone(i)">
                                @if (i.variation === null) {
                                    <span class="text-muted-color">Pas de mois précédent à comparer</span>
                                } @else {
                                    <i class="pi text-sm mr-1" [class.pi-arrow-up]="i.variation > 0" [class.pi-arrow-down]="i.variation < 0" [class.pi-minus]="i.variation === 0"></i><strong class="font-semibold">{{ percent(i.variation) }}</strong>
                                    <span class="text-muted-color"> par rapport à {{ i.mois_precedent }}</span>
                                }
                            </p>
                            @if (i.en_cours; as c) {
                                <p class="text-sm text-muted-color mt-1 first-letter:uppercase">{{ c.mois }}, jusqu'au {{ c.jusqu_au | date: 'd' }} : {{ c.valeur | number: '1.0-1' }}</p>
                            }
                            @if (i.objectif; as goal) {
                                <div class="mt-4">
                                    <p class="flex justify-between gap-3 text-sm">
                                        <span>{{ i.sens === 'bas' ? 'Plafond' : 'Objectif' }} par mois : {{ goal | number: '1.0-1' }}</span
                                        ><span class="tabular-nums">{{ (reached(i) / goal) * 100 | number: '1.0-0' }} %</span>
                                    </p>
                                    <div class="gauge" [class.full]="i.sens === 'bas' && reached(i) > goal"><span [style.width.%]="Math.min(100, (reached(i) / goal) * 100)"></span></div>
                                </div>
                            }
                            @if (edit()) {
                                <button type="button" class="text-sm text-primary hover:underline cursor-pointer mt-3 no-print" (click)="editGoal(i)">{{ i.objectif ? "Changer l'objectif" : 'Fixer un objectif' }}</button>
                            }
                        </div>
                    }
                </div>
                <p class="text-sm text-muted-color mb-8">Seuls des mois terminés sont comparés entre eux. Un mois en cours, plus court, ferait croire à une baisse.</p>
            }

            @if (d.decisions.length || d.indicateurs.length) {
                <section class="card" aria-labelledby="done">
                    <h2 id="done" class="text-xl font-semibold mb-2">Décisions</h2>
                    @for (x of d.decisions; track x.id) {
                        <div class="flex flex-wrap items-start gap-4 py-4 border-b border-surface last:border-0">
                            <div class="grow min-w-60" style="flex-basis: 20rem">
                                <p class="font-medium" [class.line-through]="x.statut === 'abandonnee'">{{ x.texte }}</p>
                                <p class="flex flex-wrap gap-x-5 text-sm text-muted-color">
                                    <span>{{ x.sujet }}</span>
                                    @if (x.responsable) {
                                        <span>Confiée à {{ x.responsable }}</span>
                                    }
                                    @if (x.echeance) {
                                        <span [class.text-red-500]="late(x)">{{ late(x) ? 'En retard, prévue le' : 'Pour le' }} {{ x.echeance | date: 'd MMMM y' }}</span>
                                    }
                                    <span>Notée par {{ x.auteur }} le {{ x.creee_le | date: 'd MMM' }}</span>
                                </p>
                                @if (x.disparu) {
                                    <p class="text-sm mt-1"><i class="pi pi-check mr-1"></i>Ce point n'apparaît plus dans vos données.</p>
                                } @else if (x.depart !== null && x.actuelle !== null) {
                                    <p class="text-sm mt-1">
                                        @if (x.depart === x.actuelle) {
                                            Pas encore de changement : {{ x.depart | number: '1.0-1' }}
                                        } @else {
                                            Le jour de la décision : {{ x.depart | number: '1.0-1' }}. Aujourd'hui : {{ x.actuelle | number: '1.0-1' }}
                                        }
                                    </p>
                                }
                            </div>
                            @if (edit()) {
                                <div class="flex items-center gap-1">
                                    <p-select [options]="statuses" optionLabel="label" optionValue="value" size="small" styleClass="w-36" [ngModel]="x.statut" (ngModelChange)="setStatus(x, $event)" ariaLabel="Statut" />
                                    <p-button icon="pi pi-pencil" severity="secondary" [text]="true" ariaLabel="Modifier la décision" (onClick)="write(undefined, x)" />
                                    <p-button icon="pi pi-trash" severity="danger" [text]="true" ariaLabel="Supprimer la décision" (onClick)="remove(x)" />
                                </div>
                            } @else {
                                <span>{{ status[x.statut] }}</span>
                            }
                        </div>
                    } @empty {
                        <p class="text-muted-color">Aucune décision notée. Quand vous en prenez une, écrivez-la ici : vous verrez ensuite si le chiffre a bougé.</p>
                    }
                </section>
            }
        }

        <p-dialog [visible]="!!draft()" (visibleChange)="draft.set(null)" [modal]="true" [draggable]="false" [header]="draft()?.id ? 'Modifier la décision' : 'Noter une décision'" [style]="{ width: '34rem', maxWidth: '94vw' }">
            @if (draft(); as f) {
                <form (ngSubmit)="save(f)" class="flex flex-col gap-4">
                    <div class="field">
                        <label for="subject">Sujet</label>
                        <input pInputText id="subject" name="subject" maxlength="200" [(ngModel)]="f.sujet" />
                    </div>
                    <div class="field">
                        <label for="action">Que décidez-vous de faire ?</label>
                        <textarea pTextarea id="action" name="action" rows="3" maxlength="1000" placeholder="Par exemple : relancer les 10 plus gros dossiers cette semaine" [(ngModel)]="f.texte"></textarea>
                    </div>
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                        <div class="field">
                            <label for="who">Qui s'en occupe ? (facultatif)</label>
                            <input pInputText id="who" name="who" maxlength="100" [(ngModel)]="f.responsable" />
                        </div>
                        <div class="field">
                            <label for="when">Pour quand ? (facultatif)</label>
                            <input pInputText id="when" name="when" type="date" [(ngModel)]="f.echeance" />
                        </div>
                    </div>
                    <p-button type="submit" label="Enregistrer" icon="pi pi-check" [loading]="busy()" [disabled]="f.sujet.trim().length < 2 || f.texte.trim().length < 2" />
                </form>
            }
        </p-dialog>

        <p-dialog [visible]="!!goal()" (visibleChange)="goal.set(null)" [modal]="true" [draggable]="false" header="Objectif par mois" [style]="{ width: '26rem', maxWidth: '94vw' }">
            @if (goal(); as i) {
                <form (ngSubmit)="saveGoal(i)" class="flex flex-col gap-4">
                    <div class="field">
                        <label for="goal">{{ i.fiche }}, {{ i.libelle }} {{ i.sens === 'bas' ? '(à ne pas dépasser)' : '(à atteindre)' }}</label>
                        <input pInputText id="goal" name="goal" type="number" min="0" step="any" [(ngModel)]="goalValue" />
                        <span class="text-sm text-muted-color">{{ i.mois }} : {{ i.valeur | number: '1.0-1' }}. Laissez vide pour ne pas avoir d'objectif.</span>
                    </div>
                    <p-button type="submit" label="Enregistrer" icon="pi pi-check" [loading]="busy()" />
                </form>
            }
        </p-dialog>
    `
})
export class SteeringPage {
    private api = inject(WarehouseApi);
    private confirm = inject(ConfirmationService);
    private messages = inject(MessageService);
    private session = inject(SessionService);

    Math = Math;
    severity = SEVERITY;
    status = STATUS;
    statuses = (Object.keys(STATUS) as (keyof typeof STATUS)[]).map((value) => ({ value, label: STATUS[value] }));

    edit = this.session.canEdit;
    data = signal<Steering | null>(null);
    error = signal('');
    busy = signal(false);
    draft = signal<(DecisionInput & { id?: string }) | null>(null);
    goal = signal<Indicator | null>(null);
    goalValue: number | null = null;

    private open = computed(
        () =>
            new Set(
                this.data()
                    ?.decisions.filter((d) => d.statut === 'a_faire' && d.point)
                    .map((d) => d.point)
            )
    );
    decided = (p: Point) => this.open().has(p.cle);
    late = (d: Decision) => d.statut === 'a_faire' && !!d.echeance && d.echeance < new Date().toLocaleDateString('sv');
    reached = (i: Indicator) => (i.en_cours ? i.en_cours.valeur : i.valeur) ?? 0;
    percent = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toLocaleString('fr', { maximumFractionDigits: Math.abs(v) < 0.1 ? 1 : 0 })} %`;
    trend = (i: Indicator) =>
        i.historique
            .filter((h) => h.valeur)
            .map((h) => `${new Date(h.mois + '-01T00:00').toLocaleDateString('fr', { month: 'short' })} ${h.valeur!.toLocaleString('fr')}`)
            .join(', ');

    constructor() {
        this.load();
    }

    private async load() {
        try {
            this.data.set(await firstValueFrom(this.api.steering()));
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    /** Couleur seulement quand la variation est franche, et quand on sait si elle est bonne ou mauvaise. */
    tone(i: Indicator): string {
        if (i.variation === null || i.sens === 'neutre' || Math.abs(i.variation) < 0.02) return '';
        return i.variation > 0 === (i.sens === 'haut') ? 'trend-good' : 'trend-bad';
    }

    /** Petite courbe à partir de zéro, pour ne pas exagérer les écarts. */
    curve(i: Indicator): { line: string; end: number } | null {
        const values = i.historique.map((h) => h.valeur ?? 0);
        // Les mois d'avant les premières données ne sont pas des zéros.
        while (values.length && !values[0]) values.shift();
        if (values.length < 2) return null;
        const top = Math.max(...values, 0) || 1;
        const low = Math.min(...values, 0);
        const y = values.map((v) => Math.round(96 - ((v - low) / (top - low)) * 88));
        return { line: 'M' + y.map((v, n) => `${((n * 100) / (y.length - 1)).toFixed(1)} ${v}`).join('L'), end: y[y.length - 1] };
    }

    private async act(action: Observable<unknown>) {
        this.busy.set(true);
        try {
            await firstValueFrom(action);
            this.draft.set(null);
            this.goal.set(null);
            await this.load();
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Non enregistré', detail: apiError(e), life: 8000 });
        } finally {
            this.busy.set(false);
        }
    }

    write(p?: Point, d?: Decision) {
        this.draft.set(d ? { ...d } : { sujet: p?.titre ?? '', texte: '', responsable: '', echeance: '', statut: 'a_faire', point: p?.cle ?? '' });
    }

    save = (d: DecisionInput & { id?: string }) => this.act(this.api.saveDecision({ sujet: d.sujet, texte: d.texte, responsable: d.responsable, echeance: d.echeance ?? '', statut: d.statut, point: d.point }, d.id));
    setStatus = (d: Decision, statut: Decision['statut']) => this.save({ ...d, statut });

    editGoal(i: Indicator) {
        this.goalValue = i.objectif;
        this.goal.set(i);
    }

    saveGoal = (i: Indicator) => this.act(this.api.setGoal(i.cle, this.goalValue || null));

    remove(d: Decision) {
        this.confirm.confirm({
            header: 'Supprimer cette décision ?',
            message: 'Pour garder une trace, choisissez plutôt le statut « Abandonnée ».',
            acceptLabel: 'Supprimer',
            rejectLabel: 'Annuler',
            acceptButtonProps: { severity: 'danger' },
            rejectButtonProps: { severity: 'secondary', outlined: true },
            accept: () => this.act(this.api.deleteDecision(d.id))
        });
    }
}
