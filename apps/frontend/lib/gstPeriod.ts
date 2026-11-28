/** GST return periods are one calendar month, written MMYYYY ('102026'). */
import { format, parse, endOfMonth, isValid } from 'date-fns';
import type { DateRange } from 'react-day-picker';

/** '102026' -> { start: '2026-10-01', end: '2026-10-31' }; null when it is not a period. */
export function periodDates(period?: string | null): { start: string; end: string } | null {
    if (!period || !/^(0[1-9]|1[0-2])\d{4}$/.test(period)) return null;
    const first = parse(period, 'MMyyyy', new Date());
    return isValid(first) ? { start: format(first, 'yyyy-MM-dd'), end: format(endOfMonth(first), 'yyyy-MM-dd') } : null;
}

/**
 * The period a download is for. The dates on the screen win over a period picked earlier on another GST page (that used
 * to export October while November was shown). A range over several months has no single return: say so.
 */
export function exportPeriod(range: DateRange | undefined, ...picked: (string | null | undefined)[]): { period: string } | { error: string } {
    if (range?.from) {
        const month = format(range.from, 'MMyyyy');
        if (range.to && format(range.to, 'MMyyyy') !== month) return { error: 'A GST return covers one month. Choose dates within one month.' };
        return { period: month };
    }
    const period = picked.find(Boolean);
    return period ? { period } : { error: 'Please select a valid date range or GST month period.' };
}
