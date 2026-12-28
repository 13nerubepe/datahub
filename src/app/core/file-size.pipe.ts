import { Pipe, PipeTransform } from '@angular/core';

@Pipe({ name: 'fileSize' })
export class FileSizePipe implements PipeTransform {
    transform(bytes: number): string {
        const units = ['o', 'Ko', 'Mo', 'Go'];
        const power = bytes ? Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024))) : 0;
        return `${(bytes / 1024 ** power).toLocaleString('fr', { maximumFractionDigits: 1 })} ${units[power]}`;
    }
}
