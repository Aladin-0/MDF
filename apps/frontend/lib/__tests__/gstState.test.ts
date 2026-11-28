import { codeFromState, isInterstate } from '../gstState';

const shop = { state: 'Maharashtra', gstin: '27ABCDE1234F1Z5' };

describe('one inter-state rule (mirrors apps/core/gst_state.py)', () => {
    it.each([['Gujarat', '24'], [' gujarat ', '24'], ['24-Gujarat', '24'], ['24', '24'], ['Orissa', '21'], ['Jammu and Kashmir', '01'], ['Narnia', ''], ['', '']])(
        '%p reads as %p', (text, code) => expect(codeFromState(text)).toBe(code));

    it('the GSTIN wins over the state name', () => {
        expect(isInterstate(shop, { state: 'Maharashtra', gstin: '29ABCDE1234F1Z5' })).toBe(true);
        expect(isInterstate(shop, { state: 'Gujarat', gstin: '27ABCDE1234F1Z5' })).toBe(false);
    });

    it('falls back to the ledger when the customer record has no state', () => {
        expect(isInterstate(shop, { state: '' }, { state: 'Gujarat' })).toBe(true);
    });

    it('never reads a party stateCode: a local customer with no state is not inter-state', () => {
        expect(isInterstate(shop, { state: '', stateCode: '29' } as never)).toBe(false);
    });

    it('nothing known is intra-state; an unmappable name is compared as typed', () => {
        expect(isInterstate(shop)).toBe(false);
        expect(isInterstate(shop, null, undefined)).toBe(false);
        expect(isInterstate(shop, { state: 'Narnia' })).toBe(true);
    });
});
