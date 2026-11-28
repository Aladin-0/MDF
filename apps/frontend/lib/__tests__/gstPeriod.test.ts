import { exportPeriod, periodDates } from '../gstPeriod';

describe('GST periods', () => {
    it('turns MMYYYY into the whole month', () => {
        expect(periodDates('022028')).toEqual({ start: '2028-02-01', end: '2028-02-29' });
        expect(periodDates('2026-10-01')).toBeNull();
        expect(periodDates('132026')).toBeNull();
        expect(periodDates('')).toBeNull();
    });

    it('the dates on screen win over a period picked elsewhere', () => {
        const nov = { from: new Date(2026, 10, 1), to: new Date(2026, 10, 30) };
        expect(exportPeriod(nov, '102026')).toEqual({ period: '112026' });
    });

    it('refuses a range over two months instead of exporting only the first', () => {
        expect(exportPeriod({ from: new Date(2026, 9, 1), to: new Date(2026, 10, 30) })).toEqual({ error: expect.stringContaining('one month') });
    });

    it('uses the picked period when the page has no date range', () => {
        expect(exportPeriod(undefined, null, '102026')).toEqual({ period: '102026' });
        expect(exportPeriod(undefined)).toHaveProperty('error');
    });
});
