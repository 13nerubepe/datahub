import { Component, computed, effect, ElementRef, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ButtonModule } from 'primeng/button';
import { Conversation } from '@/app/core/conversation.service';
import { apiError, AssistantSettings, ReadyQuestion, WarehouseApi } from '@/app/core/warehouse.api';
import { ChartView } from './chart-view';

/** Questions et réponses sur les données de la structure. */
@Component({
    selector: 'app-assistant-chat',
    imports: [FormsModule, RouterLink, ButtonModule, ChartView],
    template: `
        <div class="chat-thread" aria-live="polite">
            @if (!chat.turns().length) {
                <div class="chat-start">
                    <h2 class="text-3xl font-semibold">Que voulez-vous savoir ?</h2>
                    @if (error()) {
                        <p class="text-muted-color">{{ error() }}</p>
                    } @else if (ready()?.length === 0) {
                        <p class="text-muted-color">L'assistant répond à partir de vos rapports. Préparez-en un pour commencer.</p>
                        <a pButton routerLink="/rapports">Préparer mes rapports</a>
                    } @else {
                        <ul>
                            @for (q of ready(); track q.question) {
                                <li>
                                    <button type="button" (click)="chat.ready(q)">{{ q.question }}<i class="pi pi-arrow-right" aria-hidden="true"></i></button>
                                </li>
                            }
                        </ul>
                    }
                </div>
            }

            @for (t of chat.turns(); track t.id) {
                <article>
                    <p class="chat-question">{{ t.question }}</p>
                    @if (t.answer; as a) {
                        <div class="chat-answer">
                            <p class="chat-sentence">{{ a.texte }}</p>
                            @if (a.graphique; as g) {
                                @if (g.libelles.length > 1) {
                                    <app-chart-view class="mt-4" [data]="g" [measure]="a.mesure" [label]="t.question" />
                                }
                            }
                            @if (a.points?.length) {
                                <div class="mt-2">
                                    @for (p of a.points; track p.cle) {
                                        <div class="point" [class]="p.gravite">
                                            <i class="pi" [class]="p.gravite === 'info' ? 'pi-info-circle' : 'pi-exclamation-triangle'" aria-hidden="true"></i>
                                            <div class="grow min-w-0">
                                                <h3 class="font-semibold">{{ p.titre }}</h3>
                                                <p class="text-muted-color">{{ p.detail }}</p>
                                            </div>
                                        </div>
                                    }
                                </div>
                                <a routerLink="/decisions" class="inline-block mt-4 text-primary hover:underline">Décider dans le tableau de décision</a>
                            }
                            @if (a.detail.length) {
                                <details class="mt-4">
                                    <summary>Comment ce chiffre est calculé</summary>
                                    <ul class="list-disc pl-5 mt-2">
                                        @for (d of a.detail; track $index) {
                                            <li>{{ d }}</li>
                                        }
                                    </ul>
                                    <a routerLink="/entrepot" [queryParams]="{ table: a.table }" class="inline-block mt-2 text-primary hover:underline">Voir les données</a>
                                </details>
                            }
                        </div>
                    } @else if (t.error) {
                        <div class="chat-answer" role="alert">
                            <p>{{ t.error }}</p>
                        </div>
                    } @else {
                        <div class="chat-answer">
                            <p class="chat-waiting"><span></span><span></span><span></span>{{ slow() ? 'L’IA réfléchit. Sur un ordinateur simple, cela peut prendre une minute.' : 'Je cherche dans vos données…' }}</p>
                        </div>
                    }
                </article>
            }
        </div>

        <div class="chat-bar">
            @if (chat.turns().length && ready()?.length) {
                <div class="chat-chips">
                    @for (q of ready(); track q.question) {
                        <button type="button" [disabled]="chat.waiting()" (click)="chat.ready(q)">{{ q.question }}</button>
                    }
                </div>
            }
            @if (settings()) {
                <form (ngSubmit)="send()">
                    <textarea
                        name="question"
                        rows="1"
                        maxlength="1000"
                        aria-label="Votre question"
                        [placeholder]="chat.turns().length ? 'Posez une autre question' : 'Par exemple : quel produit a le moins rapporté en novembre ?'"
                        [(ngModel)]="text"
                        (keydown.enter)="enter($event)"
                    ></textarea>
                    <p-button type="submit" icon="pi pi-arrow-up" ariaLabel="Envoyer" [disabled]="chat.waiting() || text().trim().length < 2" />
                </form>
                <div class="chat-options">
                    <label><input type="checkbox" name="samples" [(ngModel)]="samples" />Montrer à l'IA quelques valeurs, comme les noms de villes</label>
                    @if (chat.turns().length) {
                        <button type="button" class="text-primary hover:underline cursor-pointer" [disabled]="chat.waiting()" (click)="chat.clear()">Nouvelle discussion</button>
                    }
                </div>
            } @else {
                <div class="chat-connect">
                    <p>Les questions proposées marchent sans IA. Pour écrire les vôtres, reliez une IA : elle peut être gratuite, sur cet ordinateur.</p>
                    <p-button label="Relier une IA" icon="pi pi-link" severity="secondary" [outlined]="true" (onClick)="connect.emit()" />
                </div>
            }
        </div>
    `,
    host: { class: 'chat' }
})
export class AssistantChat {
    private api = inject(WarehouseApi);
    private host: HTMLElement = inject(ElementRef).nativeElement;
    chat = inject(Conversation);

    settings = input.required<AssistantSettings | null>();
    connect = output<void>();

    ready = signal<ReadyQuestion[] | null>(null);
    error = signal('');
    text = signal('');
    slow = signal(false);
    /** Une IA installée sur cet ordinateur ne fait rien sortir : elle peut voir les valeurs. */
    private localAi = computed(() => /\/\/(localhost|127\.0\.0\.1)[:/]/.test(this.settings()?.adresse ?? ''));
    samples = signal(false);

    constructor() {
        this.api.readyQuestions().subscribe({ next: (q) => this.ready.set(q), error: (e) => this.error.set(apiError(e)) });
        effect(() => this.samples.set(this.localAi()));
        effect((onCleanup) => {
            this.slow.set(false);
            if (!this.chat.waiting()) return;
            const timer = setTimeout(() => this.slow.set(true), 6000);
            onCleanup(() => clearTimeout(timer));
        });
        // La dernière question remonte en haut : sa réponse se lit depuis le début.
        effect(() => {
            if (!this.chat.turns().length) return;
            const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
            setTimeout(() => [...this.host.querySelectorAll('article')].at(-1)?.scrollIntoView({ block: 'start', behavior: calm ? 'auto' : 'smooth' }));
        });
    }

    /** Entrée envoie, Maj + Entrée passe à la ligne. */
    enter(event: Event) {
        const key = event as KeyboardEvent;
        if (key.shiftKey || key.isComposing) return;
        event.preventDefault();
        this.send();
    }

    send() {
        const question = this.text().trim();
        if (question.length < 2 || this.chat.waiting()) return;
        this.text.set('');
        this.chat.ask(question, this.samples());
    }
}
