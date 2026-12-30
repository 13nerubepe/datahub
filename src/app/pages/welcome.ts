import { Component, computed, DestroyRef, ElementRef, inject, afterNextRender, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SessionService, Sector } from '@/app/core/session.service';
import { AppLogo } from '@/app/layout/component/app.logo';

/** Sept ventes telles qu'elles arrivent, puis nettoyées. La quatrième répète la première. */
const SALES = [
    { raw: ['DOUALA', '03/01/2026', '45 000 F'], clean: ['Douala', '3 janv. 2026', '45 000'], city: 0, amount: 45, spot: [0.02, 0.02, -7] },
    { raw: ['garoua ', '2026-01-03', '38000'], clean: ['Garoua', '3 janv. 2026', '38 000'], city: 2, amount: 38, spot: [0.36, 0.12, 5] },
    { raw: ['douala', '03-01-2026', '52 000'], clean: ['Douala', '3 janv. 2026', '52 000'], city: 0, amount: 52, spot: [0.06, 0.29, 3] },
    { raw: ['Douala', '2026/01/03', '45000'], clean: null, city: -1, amount: 0, spot: [0.32, 0.43, -9] },
    { raw: ['bafousam', '3 janv 26', '27.000'], clean: ['Bafoussam', '3 janv. 2026', '27 000'], city: 3, amount: 27, spot: [0, 0.56, -3] },
    { raw: ['Yaounde', '03/01/26', '61000'], clean: ['Yaoundé', '3 janv. 2026', '61 000'], city: 1, amount: 61, spot: [0.38, 0.7, 8] },
    { raw: ['YAOUNDÉ', '03.01.2026', '33 000 F'], clean: ['Yaoundé', '3 janv. 2026', '33 000'], city: 1, amount: 33, spot: [0.05, 0.84, -5] }
];
const CITIES = ['Douala', 'Yaoundé', 'Garoua', 'Bafoussam'].map((name, i) => ({ name, total: SALES.reduce((sum, s) => sum + (s.city === i ? s.amount : 0), 0) }));

/** Page publique : en descendant, les mêmes ventes passent du désordre au résultat. */
@Component({
    imports: [RouterLink, AppLogo],
    template: `
        <header class="bar">
            <a routerLink="/accueil" class="brand"><app-logo />DataHub</a>
            @if (connected()) {
                <a routerLink="/" class="cta small">Ouvrir mon espace</a>
            } @else {
                <a routerLink="/connexion" class="quiet">Se connecter</a>
            }
        </header>

        <main>
            <section class="journey">
                <div class="view">
                    <div class="words">
                        <div class="panel">
                            <h1>Du désordre à la décision.</h1>
                            <p>DataHub rassemble les fichiers et les bases de votre structure, les nettoie, puis en tire les rapports de votre métier.</p>
                            <div class="actions">
                                @if (connected()) {
                                    <a routerLink="/" class="cta">Ouvrir mon espace</a>
                                } @else if (canSignUp()) {
                                    <a routerLink="/inscription" class="cta">Créer mon espace</a>
                                } @else {
                                    <a routerLink="/connexion" class="cta">Se connecter</a>
                                }
                                <button type="button" class="quiet" (click)="follow()">Suivre sept ventes<i class="pi pi-arrow-down" aria-hidden="true"></i></button>
                            </div>
                        </div>
                        <div class="panel">
                            <h2>Bronze, la copie fidèle</h2>
                            <p>Les ventes arrivent de plusieurs caisses. Chacun écrit les villes, les dates et les montants à sa façon. DataHub copie tout, sans toucher à vos originaux.</p>
                        </div>
                        <div class="panel">
                            <h2>Silver, une seule écriture</h2>
                            <p>Les mêmes noms de villes, le même format de date, de vrais nombres. La vente comptée deux fois disparaît.</p>
                        </div>
                        <div class="panel">
                            <h2>Gold, la réponse</h2>
                            <p>Chaque vente rejoint sa ville. Vous voyez d'un coup d'œil où se fait le chiffre.</p>
                        </div>
                    </div>
                    <div class="stage" role="img" aria-label="Sept ventes écrites en désordre sont alignées, nettoyées, puis additionnées par ville : Douala 97 000, Yaoundé 94 000, Garoua 38 000, Bafoussam 27 000.">
                        <div class="rows">
                            @for (c of cities; track c.name; let i = $index) {
                                <div class="city" [style.top.%]="i * 25">
                                    <span>{{ c.name }}</span><strong>{{ c.total }} 000</strong>
                                </div>
                            }
                            @for (s of sales; track $index) {
                                <div class="sale">
                                    @for (t of s.raw; track $index; let i = $index) {
                                        <span
                                            ><span class="raw">{{ t }}</span
                                            ><span class="clean">{{ s.clean?.[i] }}</span></span
                                        >
                                    }
                                </div>
                            }
                        </div>
                        <p class="note">Données d'exemple, montants en FCFA</p>
                    </div>
                </div>
            </section>

            @if (sectors().length) {
                <section class="trades">
                    <h2>{{ sectors().length }} métiers, chacun avec ses rapports</h2>
                    @for (line of lines(); track $index) {
                        <ul class="line">
                            @for (s of line; track s.id) {
                                <li>{{ s.libelle }}</li>
                            }
                        </ul>
                    }
                </section>
            }

            <section class="morning">
                <div>
                    <h2>Vous ouvrez DataHub, vous savez quoi traiter.</h2>
                    <p>Les chiffres du mois sont comparés au mois d'avant. DataHub signale ce qui a bougé et montre d'où vient l'écart. Vous notez votre décision, puis vous suivez son effet.</p>
                </div>
                <div class="sample">
                    <p class="text-muted-color">Ventes, exemple d'un mois de novembre</p>
                    <p class="amount" aria-label="3 355 000">{{ amount() }}</p>
                    <svg viewBox="0 0 400 90" preserveAspectRatio="none" aria-hidden="true">
                        <path d="M2 34L101 30L200 27L299 8L398 62V90H2Z" class="wash" />
                        <path d="M2 34L101 30L200 27L299 8L398 62" class="curve" vector-effect="non-scaling-stroke" />
                    </svg>
                    <div class="point attention">
                        <i class="pi pi-exclamation-triangle" aria-hidden="true"></i>
                        <div>
                            <h3 class="font-semibold">Ventes : baisse de 30 %</h3>
                            <p class="text-muted-color">Le plus gros écart vient de Garoua : −780 500.</p>
                        </div>
                    </div>
                    <div class="point info">
                        <i class="pi pi-check" aria-hidden="true"></i>
                        <div>
                            <h3 class="font-semibold">Appeler le gérant de Garoua</h3>
                            <p class="text-muted-color">Décision confiée à Paul, pour le 8 janvier.</p>
                        </div>
                    </div>
                </div>
            </section>

            <section class="keep">
                <h2>Ce que vous gardez en main</h2>
                <dl>
                    @for (f of facts; track f[0]) {
                        <div>
                            <dt>{{ f[0] }}</dt>
                            <dd>{{ f[1] }}</dd>
                        </div>
                    }
                </dl>
            </section>

            <section class="end">
                <svg viewBox="0 0 28 20" aria-hidden="true">
                    <path d="M3 11h8l2.5 8H.5z" fill="#bd7a49" />
                    <path d="M17 11h8l2.5 8h-13z" fill="#b4bfcc" />
                    <path d="M10 1h8l2.5 8h-13z" fill="#d9ab4a" />
                </svg>
                <h2>Commencez avec un simple fichier Excel.</h2>
                @if (connected()) {
                    <a routerLink="/" class="cta">Ouvrir mon espace</a>
                } @else if (canSignUp()) {
                    <a routerLink="/inscription" class="cta">Créer mon espace</a>
                } @else {
                    <a routerLink="/connexion" class="cta">Se connecter</a>
                }
            </section>
        </main>
    `,
    styleUrl: './welcome.scss',
    host: { '[class.calm]': 'calm' }
})
export class Welcome {
    private session = inject(SessionService);
    private host: HTMLElement = inject(ElementRef).nativeElement;
    private scrollTo?: (y: number) => void;

    /** La personne a demandé moins d'animations dans les réglages de son appareil. */
    calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    sales = SALES;
    cities = CITIES;
    facts = [
        ['Vos originaux', "DataHub lit et copie. Il n'écrit jamais dans vos bases ni dans vos fichiers."],
        ['Votre espace', 'Chaque structure a le sien. Aucune autre ne voit vos données.'],
        ['Votre rythme', "Les données se mettent à jour toutes seules, à l'heure que vous choisissez."],
        ['Vos outils', 'Les rapports sortent en PowerPoint, Excel ou PDF, et un lien les ouvre dans Power BI.']
    ];

    connected = computed(() => !!this.session.session()?.connecte);
    canSignUp = computed(() => this.session.session()?.inscriptions !== false);
    sectors = signal<Sector[]>([]);
    lines = computed(() => {
        const all = this.sectors();
        const third = Math.ceil(all.length / 3);
        return [all.slice(0, third), all.slice(third, 2 * third), all.slice(2 * third)];
    });
    amount = signal((3355000).toLocaleString('fr'));

    constructor() {
        const destroyed = { yes: false };
        const undo: (() => void)[] = [];
        inject(DestroyRef).onDestroy(() => {
            destroyed.yes = true;
            undo.forEach((u) => u());
        });
        if (!this.session.session()) this.session.load();
        afterNextRender(async () => {
            // Les métiers changent la hauteur de la page : on les attend avant de mesurer.
            await new Promise<void>((done) => this.session.sectors().subscribe({ next: (s) => this.sectors.set(s), error: () => done(), complete: () => done() }));
            if (this.calm || destroyed.yes) return;
            const [{ gsap }, { ScrollTrigger }, { default: Lenis }] = await Promise.all([import('gsap'), import('gsap/ScrollTrigger'), import('lenis')]);
            await document.fonts.ready;
            if (destroyed.yes) return;
            gsap.registerPlugin(ScrollTrigger);

            const lenis = new Lenis({ lerp: 0.12 });
            lenis.on('scroll', ScrollTrigger.update);
            const beat = (time: number) => lenis.raf(time * 1000);
            gsap.ticker.add(beat);
            gsap.ticker.lagSmoothing(0);
            this.scrollTo = (y) => lenis.scrollTo(y, { duration: 1.6 });

            const scene = gsap.context(() => this.animate(gsap), this.host);
            undo.push(() => {
                scene.revert();
                gsap.ticker.remove(beat);
                lenis.destroy();
            });
        });
    }

    follow() {
        const y = this.host.querySelector<HTMLElement>('.journey')!.offsetHeight * 0.27;
        if (this.scrollTo) this.scrollTo(y);
        else this.host.querySelectorAll('.panel')[1].scrollIntoView();
    }

    private animate(gsap: typeof import('gsap').gsap) {
        const box = this.host.querySelector<HTMLElement>('.rows')!;
        const rows = gsap.utils.toArray<HTMLElement>('.sale');
        const panels = gsap.utils.toArray<HTMLElement>('.panel');
        const W = () => box.clientWidth;
        const H = () => box.clientHeight;
        const height = () => rows[0].offsetHeight;
        const before = SALES.map((s, i) => SALES.slice(0, i).reduce((sum, x) => sum + (x.city === s.city ? x.amount : 0), 0));
        const scale = (amount: number) => (amount / CITIES[0].total) * W();

        // Les lignes tombent sur la page, une seule fois, à l'ouverture.
        gsap.set(rows, { x: (i) => SALES[i].spot[0] * W(), y: (i) => SALES[i].spot[1] * (H() - height()), rotation: (i) => SALES[i].spot[2], width: () => W() * 0.64 });
        gsap.fromTo('.rows', { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.4 });
        gsap.from(rows, { yPercent: -260, duration: 0.9, ease: 'bounce.out', stagger: { each: 0.07, from: 'end' } });

        const t = gsap.timeline({ defaults: { duration: 1, ease: 'power2.inOut' }, scrollTrigger: { trigger: '.journey', start: 'top top', end: 'bottom bottom', scrub: 0.5, invalidateOnRefresh: true } });
        const turn = (n: number, at: number) => {
            t.to(panels[n - 1], { autoAlpha: 0, y: -30, duration: 0.4, ease: 'power1.in' }, at).fromTo(panels[n], { autoAlpha: 0, y: 30 }, { autoAlpha: 1, y: 0, duration: 0.5, ease: 'power1.out' }, at + 0.45);
        };
        const each = 0.05;
        // Bronze
        turn(1, 0.25);
        t.to(rows, { x: 0, y: (i) => (i * (H() - height())) / 6, rotation: 0, width: W, backgroundColor: '#ecd3c0', stagger: each }, 0.25);
        // Silver
        turn(2, 2.2);
        t.to(rows[3], { y: () => H() * 1.15, rotation: 14, autoAlpha: 0, ease: 'power2.in' }, 2.2)
            .to('.raw', { opacity: 0, duration: 0.35, stagger: 0.02 }, 2.3)
            .to('.clean', { opacity: 1, duration: 0.35, stagger: 0.02 }, 2.55)
            .to(
                rows.filter((_, i) => i !== 3),
                { y: (i) => (i * (H() - height())) / 5, backgroundColor: '#dde4ec', stagger: each },
                2.5
            );
        // Gold
        turn(3, 4.3);
        const good = rows.filter((_, i) => i !== 3);
        const of = (i: number) => (i < 3 ? i : i + 1);
        t.to('.clean', { opacity: 0, duration: 0.3 }, 4.3)
            .to(good, { x: (i) => scale(before[of(i)]), y: (i) => (SALES[of(i)].city * H()) / 4 + 34, width: (i) => scale(SALES[of(i)].amount) - 2, backgroundColor: '#d9ab4a', stagger: each }, 4.45)
            .fromTo('.city', { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.5, stagger: each }, 5.2)
            .to({}, { duration: 0.8 });

        gsap.utils.toArray<HTMLElement>('.line').forEach((line, i) => {
            const shift = () => Math.max(0, line.scrollWidth - innerWidth);
            gsap.fromTo(line, { x: () => (i % 2 ? -shift() : 0) }, { x: () => (i % 2 ? 0 : -shift()), ease: 'none', scrollTrigger: { trigger: '.trades', start: 'top bottom', end: 'bottom top', scrub: 0.5, invalidateOnRefresh: true } });
        });

        const count = { v: 4776500 };
        const show = () => this.amount.set((Math.round(count.v / 500) * 500).toLocaleString('fr'));
        gsap.timeline({ scrollTrigger: { trigger: '.sample', start: 'top 70%', once: true } })
            .fromTo('.sample svg', { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', duration: 1.3, ease: 'power1.inOut' })
            .to(count, { v: 3355000, duration: 0.7, ease: 'power2.out', onUpdate: show }, 0.8)
            .from('.sample .point', { autoAlpha: 0, x: 24, duration: 0.5, stagger: 0.35 }, 1.5);

        gsap.from('.end path', { y: -26, opacity: 0, duration: 0.7, ease: 'bounce.out', stagger: 0.18, scrollTrigger: { trigger: '.end', start: 'top 65%', once: true } });
    }
}
