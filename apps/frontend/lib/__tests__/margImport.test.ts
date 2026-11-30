import { COMPARE, blockingIssueCount, formatDay, formatValue, isRunning, packFile, type Problems } from '@/lib/margImport';
import fixture from '@/lib/permission-matrix.fixture.json';
import { fallbackPermissions } from '@/lib/access';

const problems = (issues: Problems['issues']): Problems => ({ issues, fixes: {}, questions: 0, notes: [], batchesWithoutSupplier: 0 });

describe('margImport helpers', () => {
    it('keeps polling only while the server works', () => {
        expect(['queued', 'checking', 'importing'].every((s) => isRunning(s as any))).toBe(true);
        expect(['checked', 'done', 'failed'].some((s) => isRunning(s as any))).toBe(false);
        expect(isRunning(undefined)).toBe(false);
    });

    it('counts only the items that cannot be billed', () => {
        expect(blockingIssueCount(null)).toBe(0);
        expect(blockingIssueCount(problems({
            mrp_missing: { label: 'MRP missing', count: 3, blocksBilling: true, rows: [] },
            cost_above_mrp: { label: 'Cost higher than MRP', count: 2, blocksBilling: true, rows: [] },
            tax_missing: { label: 'HSN or GST missing', count: 40, blocksBilling: false, rows: [] },
        }))).toBe(5);
    });

    it('formats money, counts and days the way the shop reads them', () => {
        expect(formatValue(123456.5, true)).toBe('₹1,23,456.50');
        expect(formatValue(1234, false)).toBe('1,234');
        expect(formatValue(undefined, true)).toBe('-');
        expect(formatDay('2026-11-24')).toBe('24-Nov-2026');
        expect(formatDay(null)).toBe('-');
    });

    it('compares every figure once', () => {
        const keys = COMPARE.flatMap((g) => g.rows.map((r) => r.key));
        expect(new Set(keys).size).toBe(keys.length);
    });

    it('sends an already gzipped file as it is', async () => {
        const gz = new File([new Uint8Array([0x1f, 0x8b, 1, 2])], 'daybook.xml.gz');
        if (!(gz as any).slice(0, 2).arrayBuffer) return;        // jsdom without Blob.arrayBuffer: nothing to check here
        expect(await packFile(gz)).toBe(gz);
    });
});

describe('import_marg_data permission', () => {
    it('is the super admin\'s only, as the server says', () => {
        for (const row of fixture as any[]) {
            const has = (row.permissions as string[]).includes('import_marg_data');
            expect(has).toBe(row.role === 'super_admin');
        }
        expect(fallbackPermissions({ role: 'super_admin' } as any)).toContain('import_marg_data');
        expect(fallbackPermissions({ role: 'admin' } as any)).not.toContain('import_marg_data');
    });
});
