/** A quotation turned into a bill keeps a rupee discount as rupees, so the bill matches what the customer was quoted. */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import QuotationsList from '../QuotationsList';
import { useBillingStore } from '@/store/billingStore';
import { salesApi } from '@/lib/apiClient';

const push = jest.fn();
jest.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
jest.mock('@/components/billing/InvoicePreviewModal', () => ({ InvoicePreviewModal: () => null }));
jest.mock('@/hooks/useQuotations', () => ({
    useQuotationsList: () => ({
        data: { data: [{ id: 'q1', quotationNo: 'QT-2026-000001', status: 'saved', saleType: 'RETAIL', grandTotal: 7677, createdAt: '2026-11-28T16:30:00', items: [] }] },
        isLoading: false, refetch: jest.fn(),
    }),
}));

// as the server returns it: decimals are strings; the percent has only the two places the column keeps
const saved = (extra: object) => ({
    id: 'q1', quotationNo: 'QT-2026-000001', saleType: 'RETAIL', customer: null, extraDiscountPct: '1.29', ...extra,
    items: [{ batch: 'b1', product: 'p1', medicineName: 'X', batchNo: 'B1', qtyStrips: 1, qtyLoose: 0, packSize: 1, mrp: '7777.00', saleRate: '7777.00', rate: '7777.00', discountPct: '0.00', gstRate: '5.00', totalAmount: '7677.00' }],
});

async function convert(quotation: object) {
    useBillingStore.getState().resetBilling();
    push.mockClear();
    jest.spyOn(salesApi, 'getQuotationById').mockResolvedValue(quotation as any);
    global.fetch = jest.fn().mockResolvedValue({ ok: true, json: async () => [] }) as any;
    const view = render(<QuotationsList />);
    fireEvent.click(screen.getAllByRole('button', { name: /convert|bill/i })[0]);
    await waitFor(() => expect(push).toHaveBeenCalled());
    view.unmount();
    const state = useBillingStore.getState();
    return { draft: state.drafts[state.activeDraftId!], totals: state.getDraftTotals(state.activeDraftId!) };
}

describe('converting a quotation to a bill', () => {
    it('restores a rupee discount exactly', async () => {
        const { draft, totals } = await convert(saved({ extraDiscountRupees: '100.00' }));
        expect(draft.extraDiscountRupees).toBe(100);
        expect(totals.extraDiscountAmount).toBeCloseTo(100, 2);
    });

    it('keeps a percent discount as a percent', async () => {
        const { draft } = await convert(saved({ extraDiscountRupees: null }));
        expect(draft.extraDiscountRupees).toBeUndefined();
        expect(Number(draft.extraDiscountPct)).toBe(1.29);
    });
});
