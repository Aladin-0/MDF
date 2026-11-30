import { optionsOf, packOf, typedUnits, unitsText, type StockRow } from '@/lib/margStockUpdate';

const strip = { size: 10, unit: 'tablet', type: 'strip', loose: true };
const bottle = { size: 100, unit: 'ml', type: 'bottle', loose: false };
const row = (o: Partial<StockRow>): StockRow => ({
    key: 'k', kind: 'different', product: 'DOLO 650', batch: 'D1', expiry: null, newProduct: false,
    margUnits: 25, margPack: strip, mediflowUnits: 30, mediflowPack: strip, mediflowBatch: 'D1', choice: { use: 'keep' }, picked: null, ...o,
});

describe('stock update words', () => {
    it('says quantities the way the shop does', () => {
        expect(unitsText(25, strip)).toBe('2 strips + 5 tablets');
        expect(unitsText(30, strip)).toBe('3 strips');
        expect(unitsText(0, strip)).toBe('0');
        expect(unitsText(null, strip)).toBe('-');
    });

    it('offers each row only what makes sense, with the quantity it leaves', () => {
        expect(optionsOf(row({})).map((o) => o.label)).toEqual(["Keep MediFlow's (3 strips)", "Use Marg's (2 strips + 5 tablets)", 'Type the count']);
        expect(optionsOf(row({ margFits: false })).map((o) => o.use)).toEqual(['keep', 'own']);     // Marg's count does not fit the pack
        expect(optionsOf(row({ kind: 'new', mediflowUnits: undefined })).map((o) => o.use)).toEqual(['add', 'skip', 'own']);
        expect(optionsOf(row({ kind: 'lookalike' })).map((o) => o.use)).toEqual(['same_keep', 'same_marg', 'add']);
        expect(optionsOf(row({ kind: 'only_mediflow', margUnits: null })).map((o) => o.use)).toEqual(['keep', 'zero', 'own']);
        expect(optionsOf(row({ kind: 'same' }))).toEqual([]);
        expect(optionsOf(row({ kind: 'new', unclear: true, margFits: false })).map((o) => o.use)).toEqual(['skip', 'own']);   // never added on a guess
    });

    it('counts a typed number in the batch pack, and refuses loose pieces of a whole-only pack', () => {
        expect(typedUnits('2', '5', strip)).toEqual({ units: 25 });
        expect(typedUnits('', '', strip)).toEqual({ units: 0 });
        expect(typedUnits('1', '12', strip).error).toMatch(/less than 10/);
        expect(typedUnits('1', '5', bottle).error).toMatch(/sold whole only/);
        expect(typedUnits('-1', '', strip).error).toBeTruthy();
        expect(packOf(row({ kind: 'new', margPack: bottle }))).toBe(bottle);
    });
});
