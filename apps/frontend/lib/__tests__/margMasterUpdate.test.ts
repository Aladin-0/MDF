import { masterOptions, openingText, type MasterRow } from '@/lib/margMasterUpdate';

const row = (o: Partial<MasterRow>): MasterRow => ({ key: 'k', kind: 'new', type: 'customer', name: 'DR SHAH', marg: {}, choice: null, picked: null, ...o });

describe('customers & products update words', () => {
    it('offers plain choices for each kind', () => {
        expect(masterOptions(row({})).map((o) => o.label)).toEqual(['Add this customer', "Don't add"]);
        expect(masterOptions(row({ kind: 'lookalike', type: 'supplier' })).map((o) => o.use)).toEqual(['same', 'add']);
        expect(masterOptions(row({ kind: 'differ', type: 'product' })).map((o) => o.use)).toEqual(['keep', 'marg', 'fill']);
        expect(masterOptions(row({ kind: 'same' }))).toEqual([]);
    });
    it('writes an opening balance the way an accountant reads it', () => {
        expect(openingText(500, 'Dr')).toBe('₹500.00 Dr');
        expect(openingText(0, 'Cr')).toBe('₹0');
    });
});
