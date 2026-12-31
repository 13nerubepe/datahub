import { DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { MessageService } from 'primeng/api';
import { SelectModule } from 'primeng/select';
import { CountUp } from '@/app/core/count-up';
import { SessionService } from '@/app/core/session.service';
import { apiError, Board, BoardFilters, WarehouseApi } from '@/app/core/warehouse.api';
import { LayoutService } from '@/app/layout/service/layout.service';
import { topicColor } from '@/app/layout/theme';
import { ChartView } from './chart-view';

type Card = Board['cartes'][number];
type BoardReport = Board['rapports'][number];

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** Périodes toutes prêtes. Les mois finis sont entiers, pour se comparer à des mois entiers. */
function periods(): { id: string; label: string; du: string; au: string }[] {
    const now = new Date();
    const [y, m] = [now.getFullYear(), now.getMonth()];
    return [
        { id: 'tout', label: 'Tout', du: '', au: '' },
        { id: 'mois', label: 'Ce mois-ci', du: iso(new Date(y, m, 1)), au: iso(now) },
        { id: 'dernier', label: 'Mois dernier', du: iso(new Date(y, m - 1, 1)), au: iso(new Date(y, m, 0)) },
        { id: 'trois', label: '3 derniers mois', du: iso(new Date(y, m - 3, 1)), au: iso(new Date(y, m, 0)) },
        { id: 'annee', label: 'Cette année', du: iso(new Date(y, 0, 1)), au: iso(now) }
    ];
}

/** Tableau de bord : les filtres changent ensemble les chiffres, les graphiques et le détail. */
@Component({
    selector: 'app-board',
    imports: [FormsModule, RouterLink, SelectModule, ChartView, CountUp, DecimalPipe],
    template: `
        @if (error()) {
            <p class="card">{{ error() }}</p>
        }
        @if (board(); as b) {
            <div class="board" [class.busy]="busy()">
                <aside class="filters" [class.open]="unfolded()">
                    <div class="flex items-center justify-between gap-3">
                        <h2 class="font-semibold text-lg">Filtres</h2>
                        @if (count()) {
                            <button type="button" class="clear" (click)="reset()">Tout effacer</button>
                        }
                        <button type="button" class="fold" [attr.aria-expanded]="unfolded()" (click)="unfolded.set(!unfolded())">{{ unfolded() ? 'Fermer' : count() ? 'Modifier' : 'Ouvrir' }}</button>
                    </div>
                    <div class="groups">
                        @if (b.dates; as d) {
                            <fieldset>
                                <legend>Période</legend>
                                <div class="periods">
                                    @for (p of periods; track p.id) {
                                        <button type="button" [attr.aria-pressed]="period() === p.id" (click)="choosePeriod(p)">{{ p.label }}</button>
                                    }
                                </div>
                                <label>Du<input type="date" [min]="d.min" [max]="filters().au || d.max" [ngModel]="filters().du" (ngModelChange)="chooseDate('du', $event)" name="du" /></label>
                                <label>Au<input type="date" [min]="filters().du || d.min" [ngModel]="filters().au" (ngModelChange)="chooseDate('au', $event)" name="au" /></label>
                            </fieldset>
                        }
                        @for (f of b.filtres; track f.champ) {
                            <fieldset>
                                <legend>{{ f.libelle }}</legend>
                                <div class="values">
                                    @for (v of f.valeurs; track v) {
                                        <label
                                            ><input type="checkbox" [checked]="has(f.champ, v)" (change)="toggle(f.champ, v)" /><span>{{ v }}</span></label
                                        >
                                    }
                                </div>
                            </fieldset>
                        }
                    </div>
                </aside>

                <div class="min-w-0">
                    <p class="hidden print:block mb-3">{{ summary() }}</p>
                    <div class="kpis">
                        @for (c of b.cartes; track c.cle) {
                            <div class="kpi" [style.background]="solid(c.sujet)">
                                <p>{{ c.fiche }}</p>
                                <p class="value" [countUp]="c.valeur"></p>
                                <p>{{ c.libelle }}</p>
                                @if (c.sans_effet.length) {
                                    <p class="note">Sans le filtre {{ c.sans_effet.join(', ') }}</p>
                                } @else if (c.variation !== null) {
                                    <p class="note"><i class="pi" [class]="c.variation > 0 ? 'pi-arrow-up' : c.variation < 0 ? 'pi-arrow-down' : 'pi-minus'" aria-hidden="true"></i>{{ percent(c.variation) }} sur la période d'avant</p>
                                }
                                @if (spark(c); as d) {
                                    <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><path [attr.d]="d" /></svg>
                                }
                            </div>
                        }
                        <a class="kpi todo" routerLink="/decisions">
                            <p>À traiter</p>
                            <p class="value">{{ todo() ?? '…' }}</p>
                            <p>{{ (todo() ?? 0) > 1 ? 'points' : 'point' }}</p>
                            <p class="note">{{ urgent() ? urgent() + (urgent() > 1 ? ' urgents' : ' urgent') : 'Rien d’urgent' }}</p>
                        </a>
                    </div>

                    <div class="report-grid">
                        @for (r of b.rapports; track r.nom; let last = $last, even = $even) {
                            <section class="card mb-0! min-w-0" [style.--topic]="color(r.sujet)">
                                <app-chart-view
                                    [class.pickable]="r.champ"
                                    [data]="r.graphique"
                                    [measure]="r.mesure"
                                    [label]="r.titre"
                                    [saved]="r.forme"
                                    [color]="color(r.sujet)"
                                    [height]="last && even && r.graphique.libelles.length === 1 ? '6rem' : '14rem'"
                                    (picked)="pick(r, $event)"
                                    (changed)="save(r, $event)"
                                    (displayed)="displayed.emit([r.nom, $event])"
                                >
                                    <h2 class="topic">
                                        <a routerLink="/entrepot" [queryParams]="{ table: r.nom }">{{ r.titre }}</a>
                                    </h2>
                                    @if (r.sans_effet.length) {
                                        <p class="text-sm text-muted-color">Sans le filtre {{ r.sans_effet.join(', ') }}</p>
                                    } @else if (r.total) {
                                        <p class="text-sm text-muted-color tabular-nums">Total {{ r.graphique.total | number: '1.0-0' }}{{ r.par_jour ? ', jour par jour' : '' }}</p>
                                    }
                                </app-chart-view>
                            </section>
                        }
                    </div>

                    @if (b.detail; as d) {
                        <section class="card mt-5 mb-0!" [style.--topic]="color(d.sujet)">
                            <div class="flex flex-wrap items-center justify-between gap-3 mb-4">
                                <h2 class="topic">Le détail</h2>
                                <p-select [options]="d.choix" optionLabel="libelle" [ngModel]="current(d)" (ngModelChange)="detail.set($event)" size="small" appendTo="body" ariaLabel="Détail par" styleClass="w-72 max-w-full no-print" />
                            </div>
                            <div class="detail">
                                <table class="plain">
                                    <thead>
                                        <tr>
                                            <th>{{ d.titre }}</th>
                                            @for (c of d.colonnes; track c) {
                                                <th class="text-right">{{ c }}</th>
                                            }
                                            <th class="bar"></th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        @for (l of d.lignes; track $index) {
                                            <tr>
                                                <td>{{ l.nom }}</td>
                                                @for (v of l.valeurs; track $index) {
                                                    <td class="text-right">{{ v === null ? '–' : (v | number: '1.0-2') }}</td>
                                                }
                                                <td class="bar"><span [style.width.%]="share(d, l.valeurs[0])"></span></td>
                                            </tr>
                                        } @empty {
                                            <tr>
                                                <td [attr.colspan]="d.colonnes.length + 2" class="text-muted-color">Aucune ligne avec ces filtres.</td>
                                            </tr>
                                        }
                                    </tbody>
                                </table>
                            </div>
                            @if (d.groupes > d.lignes.length) {
                                <p class="text-sm text-muted-color mt-3">Les {{ d.lignes.length }} premiers sur {{ d.groupes | number }}.</p>
                            }
                        </section>
                    }
                </div>
            </div>
        } @else if (!error()) {
            <p class="text-muted-color">Chargement…</p>
        }
    `
})
export class BoardView {
    private api = inject(WarehouseApi);
    private session = inject(SessionService);
    private messages = inject(MessageService);
    private layout = inject(LayoutService);

    /** Change après chaque mise à jour des données, pour tout relire. */
    version = input(0);
    todo = input<number | null>(null);
    urgent = input(0);
    /** Forme affichée d'un rapport, reprise dans les fichiers exportés. */
    displayed = output<[string, string]>();
    filtered = output<boolean>();

    periods = periods();
    board = signal<Board | null>(null);
    filters = signal<BoardFilters>({ du: '', au: '', valeurs: {} });
    detail = signal<{ fiche: string; par: string } | null>(null);
    unfolded = signal(false);
    busy = signal(false);
    error = signal('');

    count = computed(() => {
        const f = this.filters();
        return (f.du || f.au ? 1 : 0) + Object.values(f.valeurs).reduce((n, v) => n + v.length, 0);
    });
    period = computed(() => this.periods.find((p) => p.du === this.filters().du && p.au === this.filters().au)?.id ?? null);
    summary = computed(() => {
        const f = this.filters();
        const names = new Map(this.board()?.filtres.map((x) => [x.champ, x.libelle]));
        const day = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('fr');
        return [f.du ? `Du ${day(f.du)}` : '', f.au ? `Jusqu'au ${day(f.au)}` : '', ...Object.entries(f.valeurs).map(([c, v]) => `${names.get(c) ?? c} : ${v.join(', ')}`)].filter(Boolean).join('. ');
    });

    constructor() {
        effect((onCleanup) => {
            this.version();
            const [filters, detail] = [this.filters(), this.detail()];
            this.busy.set(true);
            // Une réponse en retard ne doit pas remplacer celle du dernier filtre.
            const request = this.api.board(filters, detail ? { fiche: detail.fiche, par: detail.par } : undefined).subscribe({
                next: (b) => {
                    this.board.set(b);
                    this.error.set('');
                    this.busy.set(false);
                },
                error: (e) => {
                    this.error.set(apiError(e));
                    this.busy.set(false);
                }
            });
            untracked(() => this.filtered.emit(this.count() > 0));
            onCleanup(() => request.unsubscribe());
        });
    }

    color = (topic: number) => topicColor(topic, this.layout.isDarkTheme());
    /** Le texte des cartes est blanc : elles gardent la teinte foncée, même en mode sombre. */
    solid = (topic: number) => topicColor(topic, false);
    percent = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v * 100).toLocaleString('fr', { maximumFractionDigits: 0 })} %`;
    has = (field: string, value: string) => !!this.filters().valeurs[field]?.includes(value);
    current = (d: NonNullable<Board['detail']>) => d.choix.find((c) => c.fiche === d.fiche && c.par === d.par);

    share(d: NonNullable<Board['detail']>, value: number | null): number {
        const top = Math.max(...d.lignes.map((l) => l.valeurs[0] ?? 0));
        return top > 0 ? Math.max(0, ((value ?? 0) / top) * 100) : 0;
    }

    spark(c: Card): string {
        if (c.points.length < 2) return '';
        const top = Math.max(...c.points.map((p) => p.valeur), 0) || 1;
        const line = c.points.map((p, n) => `${((n * 100) / (c.points.length - 1)).toFixed(1)} ${(38 - (Math.max(p.valeur, 0) / top) * 34).toFixed(1)}`).join('L');
        return `M${line}V40H0Z`;
    }

    choosePeriod(p: { du: string; au: string }) {
        this.filters.update((f) => ({ ...f, du: p.du, au: p.au }));
    }

    chooseDate(side: 'du' | 'au', value: string) {
        this.filters.update((f) => ({ ...f, [side]: value ?? '' }));
    }

    toggle(field: string, value: string) {
        this.filters.update((f) => {
            const chosen = f.valeurs[field] ?? [];
            const next = chosen.includes(value) ? chosen.filter((v) => v !== value) : [...chosen, value];
            const { [field]: _, ...others } = f.valeurs;
            return { ...f, valeurs: next.length ? { ...others, [field]: next } : others };
        });
    }

    reset() {
        this.filters.set({ du: '', au: '', valeurs: {} });
    }

    /** Cliquer sur une barre filtre toute la page sur elle, et cliquer de nouveau enlève le filtre. */
    pick(r: BoardReport, index: number) {
        const value = r.graphique.libelles[index];
        const known = this.board()?.filtres.find((f) => f.champ === r.champ)?.valeurs;
        if (r.champ && known?.includes(value)) this.toggle(r.champ, value);
    }

    /** Un lecteur change la forme pour lui, le temps de la visite. Les autres la changent pour toute la structure. */
    save(r: BoardReport, shape: string | null) {
        if (!this.session.canEdit()) return;
        this.api.saveShape(r.nom, shape).subscribe({ error: (e) => this.messages.add({ severity: 'error', summary: 'Forme non enregistrée', detail: apiError(e) }) });
    }
}
