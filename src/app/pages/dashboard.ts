import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { MenuItem, MessageService } from 'primeng/api';
import { ButtonModule } from 'primeng/button';
import { MenuModule } from 'primeng/menu';
import { MessageModule } from 'primeng/message';
import { trendLine } from '@/app/core/trend';
import { CountUp } from '@/app/core/count-up';
import { SessionService } from '@/app/core/session.service';
import { SyncService } from '@/app/core/sync.service';
import { apiError, blobError, Indicator, Models, Report, saveBlob, Steering, WarehouseApi } from '@/app/core/warehouse.api';
import { ambiance } from '@/app/layout/theme';
import { StructureBadge } from '@/app/layout/component/structure-badge';
import { RecentImports } from './recent-imports';
import { ScheduleButton } from './schedule-button';
import { ReportCard } from './report-card';

/** Page de la structure : son identité et les rapports de son métier. */
@Component({
    imports: [CountUp, RouterLink, ButtonModule, MenuModule, MessageModule, RecentImports, ReportCard, ScheduleButton, StructureBadge, DatePipe, DecimalPipe],
    template: `
        <div class="page-head">
            <div class="flex items-center gap-4 min-w-0">
                <app-structure-badge [size]="52" />
                <div class="min-w-0">
                    <h1 class="text-2xl font-semibold break-words">{{ service.structure()?.nom ?? 'Tableau de bord' }}</h1>
                    @if (updated(); as date) {
                        <p class="hidden print:block text-muted-color">Données du {{ date | date: "d MMMM 'à' HH:mm" }}</p>
                    }
                </div>
            </div>
            @if (reports().length) {
                <div class="flex flex-wrap gap-2 no-print">
                    <p-menu #menu [model]="exports" [popup]="true" appendTo="body" />
                    <p-button label="Exporter" icon="pi pi-download" severity="secondary" [outlined]="true" [loading]="exporting()" (onClick)="menu.toggle($event)" />
                    @if (service.canEdit()) {
                        <app-schedule-button />
                        <a pButton severity="secondary" [outlined]="true" routerLink="/rapports">Choisir les rapports</a>
                        <span [title]="updated() ? 'Dernière mise à jour : ' + (updated() | date: 'd MMMM, HH:mm') : ''"><p-button label="Actualiser les données" icon="pi pi-sync" [loading]="sync.running()" (onClick)="refresh()" /></span>
                    }
                </div>
            }
        </div>

        @if (error()) {
            <p-message severity="error" styleClass="mb-6">{{ error() }}</p-message>
        } @else if (!loaded()) {
            <p class="text-muted-color">Chargement…</p>
        } @else if (reports().length) {
            @if (service.canEdit() && failed(); as f) {
                <p-message severity="warn" styleClass="mb-5">La dernière mise à jour a échoué, donc les rapports montrent les données précédentes. {{ f.message }}</p-message>
            }
            @if (brief(); as b) {
                <section class="cockpit" aria-label="L'essentiel du mois">
                    <div class="lead">
                        <p>{{ b.lead.fiche }}, {{ b.lead.libelle }} en {{ b.lead.mois }}</p>
                        <p class="huge" [countUp]="b.lead.valeur"></p>
                        <p [class]="tone(b.lead)">{{ change(b.lead) }}</p>
                        @if (b.trend; as t) {
                            <div class="trend">
                                <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                                    <path class="wash" [attr.d]="t.line + 'V100H0Z'" />
                                    <path class="curve" [attr.d]="t.line" vector-effect="non-scaling-stroke" />
                                </svg>
                                <ul>
                                    @for (m of t.months; track m.mois; let n = $index) {
                                        <li [style.left.%]="(n * 100) / (t.months.length - 1)" [title]="(m.mois | date: 'MMMM y') + ' : ' + (m.valeur | number: '1.0-0')">
                                            <span [style.top.%]="m.top"></span><small>{{ m.mois | date: 'MMM' }}</small>
                                        </li>
                                    }
                                </ul>
                            </div>
                        }
                    </div>
                    <div class="side">
                        @for (i of b.others; track i.cle) {
                            <div class="other">
                                <p>{{ i.fiche }}, {{ i.libelle }}</p>
                                <p class="big" [countUp]="i.valeur"></p>
                                <p class="text-sm" [class]="tone(i)">{{ change(i) }}</p>
                            </div>
                        }
                        <div class="todo">
                            <p>{{ b.points.length ? 'À traiter' : 'Rien à traiter pour le moment' }}</p>
                            <ul>
                                @for (p of b.points.slice(0, b.others.length > 1 ? 2 : 3); track p.cle) {
                                    <li [class]="p.gravite"><i class="pi" [class]="p.gravite === 'info' ? 'pi-info-circle' : 'pi-exclamation-circle'" aria-hidden="true"></i>{{ p.titre }}</li>
                                }
                            </ul>
                            <a routerLink="/decisions">{{ b.points.length > 1 ? 'Voir les ' + b.points.length + ' points' : 'Ouvrir le tableau de décision' }}</a>
                        </div>
                    </div>
                </section>
            }
            <div class="report-grid">
                @for (r of reports(); track r.nom + version()) {
                    <app-report-card [report]="r" (displayed)="shapes.set(r.nom, $event)" />
                }
            </div>
        } @else if (!service.canEdit()) {
            <div class="card"><p>Aucun rapport n'est encore prêt. Le responsable de votre structure doit d'abord ajouter les données.</p></div>
        } @else if (models(); as m) {
            <div class="card">
                <h2 class="text-xl font-semibold mb-1">Deux étapes avant vos premiers rapports</h2>
                <p class="text-muted-color mb-6">Comptez quelques minutes si vos données sont dans un fichier Excel ou CSV.</p>
                <ol class="steps">
                    <li [class.done]="m.tables.length">
                        <h3 class="font-semibold">Ajoutez vos données</h3>
                        @if (m.tables.length) {
                            <p class="text-muted-color mb-3">C'est fait : {{ m.tables.length }} {{ m.tables.length > 1 ? 'tables copiées' : 'table copiée' }}.</p>
                            <a pButton severity="secondary" [outlined]="true" size="small" routerLink="/sources/fichiers">Ajouter d'autres données</a>
                        } @else {
                            <p class="text-muted-color mb-3">Envoyez un fichier, ou connectez la base de données de votre logiciel.</p>
                            <div class="flex flex-wrap gap-2">
                                <a pButton routerLink="/sources/fichiers"><i class="pi pi-upload"></i> Envoyer un fichier</a>
                                <a pButton severity="secondary" [outlined]="true" routerLink="/sources/ajouter">Connecter une base</a>
                            </div>
                        }
                    </li>
                    <li>
                        <h3 class="font-semibold">Indiquez où se trouve chaque information</h3>
                        <p class="text-muted-color mb-3">DataHub reconnaît la plupart des colonnes, et vous corrigez si besoin.</p>
                        <a pButton routerLink="/rapports" [class.p-disabled]="!m.tables.length" [attr.aria-disabled]="!m.tables.length" [attr.tabindex]="m.tables.length ? null : -1">Préparer mes rapports</a>
                    </li>
                </ol>
            </div>
            <div class="card">
                <h2 class="text-xl font-semibold mb-1">Ce que vous obtiendrez</h2>
                <p class="text-muted-color mb-5">Rapports préparés pour : {{ m.secteur }}</p>
                <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-x-8 gap-y-6">
                    @for (f of m.fiches; track f.id) {
                        <div>
                            <h3 class="font-semibold mb-2">{{ f.titre }}</h3>
                            <ul class="flex flex-col gap-1 text-muted-color">
                                @for (r of f.rapports; track r) {
                                    <li>{{ r }}</li>
                                }
                            </ul>
                        </div>
                    }
                </div>
            </div>
        }

        <app-recent-imports class="no-print" />
    `
})
export class Dashboard {
    private api = inject(WarehouseApi);
    service = inject(SessionService);
    sync = inject(SyncService);

    reports = signal<Report[]>([]);
    models = signal<Models | null>(null);
    loaded = signal(false);
    error = signal('');
    version = signal(0);
    private steering = signal<Steering | null>(null);
    /** Le premier chiffre de chaque sujet : un en grand, deux à côté, puis ce qu'il faut traiter. */
    brief = computed(() => {
        const s = this.steering();
        if (!s?.indicateurs.length) return null;
        const [lead, ...others] = s.indicateurs.filter((i, n) => s.indicateurs.findIndex((x) => x.fiche === i.fiche) === n);
        return { lead, trend: trendLine(lead), others: others.slice(0, 2), points: s.points };
    });

    change(i: Indicator): string {
        if (i.variation === null) return 'Pas de mois précédent à comparer';
        const percent = Math.abs(Math.round(i.variation * 100));
        return percent ? `${i.variation > 0 ? '+' : '−'}${percent} % par rapport à ${i.mois_precedent}` : `Stable par rapport à ${i.mois_precedent}`;
    }

    /** Une couleur seulement si la variation est franche et qu'on sait si elle est bonne. */
    tone(i: Indicator): string {
        if (i.variation === null || i.sens === 'neutre' || Math.abs(i.variation) < 0.02) return '';
        return i.variation > 0 === (i.sens === 'haut') ? 'up' : 'down';
    }

    failed = computed(() => (this.sync.history()[0]?.statut === 'echouee' ? this.sync.history()[0] : null));
    updated = computed(() => this.sync.history().find((s) => s.statut === 'reussie' && s.mode !== 'construction')?.fin);

    /** Forme affichée de chaque rapport, pour que les fichiers exportés ressemblent à l'écran. */
    shapes = new Map<string, string>();
    exporting = signal(false);
    private messages = inject(MessageService);

    exports: MenuItem[] = [
        { label: 'PowerPoint (.pptx)', icon: 'pi pi-desktop', command: () => this.export('pptx') },
        { label: 'Excel (.xlsx)', icon: 'pi pi-file-excel', command: () => this.export('xlsx') },
        { label: 'Imprimer ou PDF', icon: 'pi pi-print', command: () => setTimeout(() => window.print(), 300) },
        ...(this.service.isManager() ? [{ separator: true }, { label: 'Power BI et autres…', icon: 'pi pi-link', routerLink: ['/connexions-externes'] }] : [])
    ];

    async export(format: 'pptx' | 'xlsx') {
        this.exporting.set(true);
        const shapes = this.reports()
            .map((r) => `${r.nom}:${this.shapes.get(r.nom) ?? 'barres'}`)
            .join(',');
        const { series, nav } = ambiance();
        try {
            const file = await firstValueFrom(this.api.exportReports(format, shapes, [...series, nav].map((c) => c.slice(1)).join(',')));
            saveBlob(file, `Rapports ${this.service.structure()?.nom ?? ''}.${format}`);
        } catch (e) {
            this.messages.add({ severity: 'error', summary: 'Export impossible', detail: await blobError(e), life: 9000 });
        } finally {
            this.exporting.set(false);
        }
    }

    constructor() {
        this.load();
    }

    private async load() {
        try {
            const [reports] = await Promise.all([firstValueFrom(this.api.reports()), this.sync.refresh()]);
            this.reports.set(reports);
            if (!reports.length && this.service.canEdit()) this.models.set(await firstValueFrom(this.api.models()));
            this.loaded.set(true);
            // Un résumé absent ne doit pas empêcher de voir les rapports.
            if (reports.length) this.api.steering().subscribe({ next: (s) => this.steering.set(s), error: () => this.steering.set(null) });
        } catch (e) {
            this.error.set(apiError(e));
        }
    }

    async refresh() {
        await this.sync.run('nouveautes');
        this.version.update((v) => v + 1);
        await this.load();
    }
}
