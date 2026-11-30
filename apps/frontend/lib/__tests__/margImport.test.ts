import { COMPARE, blockingIssueCount, choicesChanged, formatDay, formatValue, isRunning, mergeEdits, packFile, resumableRun, uploadPlan, type Edit, type FileKind, type ImportRun, type Problems } from '@/lib/margImport';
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

describe('which run the screen opens on', () => {
    const run = (o: Partial<ImportRun>): ImportRun => ({
        id: 'r', status: 'checked', statusLabel: '', error: '', company: '', stockDate: null, createdAt: '2026-11-30T10:00:00',
        createdBy: '', checkedAt: '2026-11-30T10:01:00', appliedAt: null, appliedBy: '', ...o,
    });
    const now = new Date('2026-11-30T12:00:00').getTime();

    it('resumes the newest run while it runs, or a fresh check', () => {
        expect(resumableRun({ runs: [run({ id: 'a', status: 'importing' })], lastImport: null }, now)?.id).toBe('a');
        expect(resumableRun({ runs: [run({ id: 'b' })], lastImport: null }, now)?.id).toBe('b');
    });

    it('never brings back an older check, a check older than a day, or one made before the last import', () => {
        const done = run({ id: 'done', status: 'done', createdAt: '2026-11-30T11:00:00', appliedAt: '2026-11-30T11:05:00' });
        expect(resumableRun({ runs: [done, run({ id: 'old' })], lastImport: done }, now)?.id).toBe('done');   // the result, not the old check
        expect(resumableRun({ runs: [run({ checkedAt: '2026-11-28T10:00:00' })], lastImport: null }, now)).toBeNull();
        expect(resumableRun({ runs: [run({ id: 'c' })], lastImport: done }, now)).toBeNull();
        expect(resumableRun({ runs: [], lastImport: null }, now)).toBeNull();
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

describe('which files may come alone (mirror of the server rule)', () => {
    const kept = { master: { id: 'm', date: '2026-11-30' }, stock: { id: 's', date: '2026-11-30' } };
    const plan = (k: FileKind[], kept?: Parameters<typeof uploadPlan>[1]) => uploadPlan(k, kept);
    it('takes the stock report (with or without a master), a daybook with the last master, and refuses a master alone', () => {
        expect(plan(['stock'], {}).mode).toBe('stock');
        expect(plan(['master', 'daybook', 'stock'], {}).mode).toBe('full');
        expect(plan(['master'], kept).ok).toBe(false);
        expect(plan(['master', 'stock'], {}).mode).toBe('stock');
        expect(plan(['daybook'], {}).ok).toBe(false);
        expect(plan(['daybook'], kept)).toMatchObject({ ok: true, mode: 'books' });
        expect(plan(['daybook'], { master: kept.master }).ok).toBe(false);      // no stock loaded yet
        expect(plan(['daybook', 'stock'], { master: kept.master }).mode).toBe('full');
        expect(plan([], kept).ok).toBe(false);
    });
});

describe('corrections and choices', () => {
    const e = (o: Partial<Edit>): Edit => ({ kind: 'mrp_missing', product: 'WALKER BOOT', batch: '', ...o });
    it('keeps one correction per row and drops an emptied one', () => {
        let edits = mergeEdits([], e({ mrp: 4500 }));
        edits = mergeEdits(edits, e({ mrp: 4600 }));
        expect(edits).toEqual([e({ mrp: 4600 })]);
        expect(mergeEdits(edits, e({}))).toEqual([]);
    });
    it('notices unsaved changes, not a different order', () => {
        const saved = { use: { hsn: 'mediflow' as const }, fillBlanks: false, edits: [e({ mrp: 1 }), e({ product: 'B', mrp: 2 })], picks: 0 };
        expect(choicesChanged(saved, { hsn: 'mediflow' }, false, [e({ product: 'B', mrp: 2 }), e({ mrp: 1 })], {})).toBe(false);
        expect(choicesChanged(saved, { hsn: 'marg' }, false, saved.edits, {})).toBe(true);
        expect(choicesChanged(saved, saved.use, true, saved.edits, {})).toBe(true);
        expect(choicesChanged(saved, saved.use, false, saved.edits, { gst: { k: { use: 'marg', mediflow: '5%', marg: '12%' } } })).toBe(true);
    });
});
