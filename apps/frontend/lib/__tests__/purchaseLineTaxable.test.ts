import { buildPurchasePayload } from '@/utils/payloadBuilders';
import { computePurchaseTotals, emptyItem } from '../purchaseEntry';

/** A bill discount lowers each line's taxable value, so the lines add up to the bill and match the GST charged on them. */
it('sends each line taxable value after the bill discount', () => {
    const items = [{ ...emptyItem(), productId: 'p', productName: 'X', batchNo: 'B', expiryDate: '2027-12-01', pkg: 10, qty: 10, purchaseRate: 100, gstRate: 12, mrp: 150 }] as any;
    const t = computePurchaseTotals({ items, invoiceDiscount: 100, freight: 0, isInterstate: false, ledgerAdjustment: 0, adjustmentSign: '+' } as any);
    const payload = buildPurchasePayload({ partyLedgerId: 'l', purchaseType: 'credit', invoiceNo: 'I', invoiceDate: '2026-11-01', invoiceDiscount: 100, freight: 0 }, items, 'o',
        t.goodsValue, 0, 0, t.taxableValue, t.totalGST, 0, 0, 0, '', 1008);
    expect(payload.taxableAmount).toBe(900);
    expect(payload.items[0]).toMatchObject({ taxableAmount: 900, gstAmount: 108, totalAmount: 1008 });
});
