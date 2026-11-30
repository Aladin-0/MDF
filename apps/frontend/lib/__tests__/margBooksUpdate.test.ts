import { gstWarning, monthWords } from '@/lib/margBooksUpdate';

describe('bills update words', () => {
    it('names months the way people say them', () => {
        expect(monthWords('2026-06')).toBe('Jun 2026');
    });
    it('warns about months whose GST return is probably filed, and is silent otherwise', () => {
        expect(gstWarning({ gstFiledMonths: [] })).toBe('');
        expect(gstWarning({ gstFiledMonths: [{ month: '2026-06', documents: 3 }, { month: '2026-07', documents: 1 }] }))
            .toBe("4 bill(s) you are adding fall in months whose GST return is probably already filed: Jun 2026 (3), Jul 2026 (1). Adding them changes those months' GST figures.");
    });
});
