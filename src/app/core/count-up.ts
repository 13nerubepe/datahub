import { Directive, ElementRef, effect, inject, input } from '@angular/core';

const format = (v: number, digits: number) => v.toLocaleString('fr', { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** Le nombre défile jusqu'à sa valeur, à l'ouverture puis à chaque changement. */
@Directive({ selector: '[countUp]' })
export class CountUp {
    private host: HTMLElement = inject(ElementRef).nativeElement;
    value = input.required<number | null>({ alias: 'countUp' });

    constructor() {
        let shown = 0;
        effect((onCleanup) => {
            const value = this.value();
            if (value === null) {
                this.host.textContent = '–';
                return;
            }
            const digits = Number.isInteger(Math.round(value * 10) / 10) ? 0 : 1;
            const from = shown;
            shown = value;
            // La vraie valeur est écrite d'abord : elle reste juste si l'animation ne peut pas se faire.
            this.host.textContent = format(value, digits);
            if (from === value || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
            let stop = () => {};
            let gone = false;
            onCleanup(() => {
                gone = true;
                stop();
            });
            import('gsap').then(({ gsap }) => {
                if (gone) return;
                const step = { v: from };
                const tween = gsap.to(step, { v: value, duration: 0.8, ease: 'power3.out', onUpdate: () => (this.host.textContent = format(step.v, digits)), onComplete: () => (this.host.textContent = format(value, digits)) });
                stop = () => tween.kill();
            });
        });
    }
}
