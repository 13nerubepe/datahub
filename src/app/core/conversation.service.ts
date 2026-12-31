import { inject, Injectable, signal } from '@angular/core';
import { firstValueFrom, Observable } from 'rxjs';
import { Answer, apiError, ReadyQuestion, WarehouseApi } from './warehouse.api';

export interface Turn {
    id: number;
    question: string;
    answer: Answer | null;
    error: string;
}

/** Discussion en cours avec l'assistant. Elle reste quand on change de page, et s'efface quand on ferme DataHub. */
@Injectable({ providedIn: 'root' })
export class Conversation {
    private api = inject(WarehouseApi);
    private count = 0;

    turns = signal<Turn[]>([]);
    waiting = signal(false);

    ready = (q: ReadyQuestion) => this.send(q.question, this.api.calculate(q.calcul));

    ask(question: string, samples: boolean) {
        // Les dernières questions suffisent pour comprendre « et à Douala ? ».
        const before = this.turns()
            .filter((t) => t.answer?.calcul)
            .slice(-4)
            .map((t) => ({ question: t.question, calcul: t.answer!.calcul }));
        return this.send(question, this.api.question(question, before, samples));
    }

    clear() {
        this.turns.set([]);
    }

    private async send(question: string, request: Observable<Answer>) {
        if (this.waiting()) return;
        const id = ++this.count;
        const finish = (change: Partial<Turn>) => this.turns.update((all) => all.map((t) => (t.id === id ? { ...t, ...change } : t)));
        this.turns.update((all) => [...all, { id, question, answer: null, error: '' }]);
        this.waiting.set(true);
        try {
            finish({ answer: await firstValueFrom(request) });
        } catch (e) {
            finish({ error: apiError(e) });
        } finally {
            this.waiting.set(false);
        }
    }
}
