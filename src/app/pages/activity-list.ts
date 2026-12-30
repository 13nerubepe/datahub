import { DatePipe } from '@angular/common';
import { Component, input } from '@angular/core';
import { Activity } from '@/app/core/session.service';

@Component({
    selector: 'app-activity-list',
    imports: [DatePipe],
    template: `
        @for (a of items(); track a.id) {
            <div class="flex flex-wrap gap-x-6 gap-y-1 py-2 border-b border-surface last:border-0">
                <span class="text-muted-color tabular-nums w-44">{{ a.quand | date: 'd MMM y, HH:mm' }}</span>
                <span class="grow min-w-0 break-words"
                    ><strong class="font-medium">{{ a.auteur }}</strong> {{ a.action }}</span
                >
            </div>
        } @empty {
            <p class="text-muted-color">Aucune activité pour le moment.</p>
        }
    `
})
export class ActivityList {
    items = input.required<Activity[]>();
}
