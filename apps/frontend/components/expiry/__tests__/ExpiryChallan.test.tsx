import React from 'react';
import '@testing-library/jest-dom';
import { fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ExpiryChallanModal } from '../ExpiryChallanModal';
import { ExpiryHistoryTab } from '../ExpiryHistoryTab';
import type { ExpiryChallanDetail } from '@/lib/expiryApi';

jest.mock('@/hooks/use-toast', () => ({ useToast: () => ({ toast: jest.fn() }) }));
jest.mock('@/lib/expiryApi', () => ({
    ...jest.requireActual('@/lib/expiryApi'),
    fetchExpiryChallans: jest.fn(async () => ({
        from: '2025-12-01',
        to: '2026-12-01',
        data: [
            {
                id: 'c1',
                challanNo: 'EXP-20261201-001',
                kind: 'RETURN',
                adjustmentType: 'EXPIRED',
                challanDate: '2026-12-01',
                distributorId: 'd1',
                distributorName: 'M/S AADINATH AGENCY',
                itemCount: 2,
                totalPacks: 5,
                notes: 'Exp. Goods Not For Re-Use',
                createdAt: '2026-12-01T10:00:00Z',
                grandTotal: 1251,
            },
        ],
    })),
}));

const SAMPLE_CHALLAN: ExpiryChallanDetail = {
    id: 'c1',
    challanNo: 'EXP-20261201-001',
    kind: 'RETURN',
    adjustmentType: 'EXPIRED',
    challanDate: '2026-12-01',
    notes: 'Exp. Goods Not For Re-Use',
    outlet: {
        name: 'SAI MEDICAL & GENERAL STORES',
        address: 'GAHTI HOSPITAL ROAD, AURANGABAD',
        phone: '240-2400230',
        gstin: '27AUVPM1625Q1ZR',
        drugLicenseNo: '20-33174/21-33175',
    },
    distributor: {
        id: 'd1',
        name: 'M/S AADINATH AGENCY',
        address: 'SAMARTH NAGAR, AURANGABAD',
        phone: '0',
        gstin: '27BAUPC0161M1ZH',
        drugLicenseNo: '20-33174 21-33175',
    },
    items: [
        {
            sn: 1,
            id: 'i1',
            productName: 'CAFNEON-2ML INJ',
            mfgName: 'NEON',
            packLabel: '2ML',
            hsnCode: '3004',
            batchNo: '2571040',
            expiryDate: '2025-08-31',
            sourceBillNo: 'AA-03505',
            sourceBillDate: '2024-10-15',
            qtyStrips: 2,
            qtyLoose: 0,
            packSize: 1,
            freeQty: 0,
            packs: 2,
            mrp: 525.94,
            rate: 197,
            discountPct: 0,
            gstRate: 5,
            sgstPct: 2.5,
            cgstPct: 2.5,
            igstPct: 0,
            taxableAmount: 394,
            cgstAmount: 9.85,
            sgstAmount: 9.85,
            igstAmount: 0,
            lineTotal: 413.7,
        },
    ],
    totals: {
        subtotal: 394,
        discountAmount: 0,
        cgstAmount: 9.85,
        sgstAmount: 9.85,
        igstAmount: 0,
        roundOff: 0.3,
        grandTotal: 414,
    },
    gstSlabs: [
        { rate: 0, taxable: 0, discount: 0, sgst: 0, cgst: 0, igst: 0, totalGst: 0 },
        { rate: 5, taxable: 394, discount: 0, sgst: 9.85, cgst: 9.85, igst: 0, totalGst: 19.7 },
        { rate: 12, taxable: 0, discount: 0, sgst: 0, cgst: 0, igst: 0, totalGst: 0 },
        { rate: 18, taxable: 0, discount: 0, sgst: 0, cgst: 0, igst: 0, totalGst: 0 },
        { rate: 28, taxable: 0, discount: 0, sgst: 0, cgst: 0, igst: 0, totalGst: 0 },
    ],
};

describe('ExpiryChallanModal & ExpiryHistoryTab', () => {
    it('renders the Marg-style GST INVOICE / CREDIT P.Return challan with bill no, GST slabs, and words', () => {
        render(<ExpiryChallanModal challan={SAMPLE_CHALLAN} onClose={jest.fn()} />);
        expect(screen.getByText('SAI MEDICAL & GENERAL STORES')).toBeInTheDocument();
        expect(screen.getByText('M/S AADINATH AGENCY')).toBeInTheDocument();
        expect(screen.getByText('CAFNEON-2ML INJ')).toBeInTheDocument();
        expect(screen.getByText(/Bill No:AA-03505/)).toBeInTheDocument();
        expect(screen.getByText('GST 5.00')).toBeInTheDocument();
        expect(screen.getByText('Exp. Goods Not For Re-Use')).toBeInTheDocument();
        expect(screen.getByText('Rs. Four Hundred and Fourteen only')).toBeInTheDocument();
        expect(screen.getByText(/Receiver Stamp & Sign/)).toBeInTheDocument();

        // Paper size switcher (A4 / A5 / A5 Landscape)
        fireEvent.click(screen.getByRole('button', { name: 'A5' }));
        expect(screen.getByRole('button', { name: /Print \/ PDF \(A5\)/ })).toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'A5 Landscape' }));
        expect(screen.getByRole('button', { name: /Print \/ PDF \(A5 Landscape\)/ })).toBeInTheDocument();
    });

    it('renders the 1-year Expiry History & Challans archive list', async () => {
        const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        render(
            <QueryClientProvider client={qc}>
                <ExpiryHistoryTab outletId="o1" onOpenChallan={jest.fn()} />
            </QueryClientProvider>,
        );
        expect(await screen.findAllByText('EXP-20261201-001')).not.toHaveLength(0);
        expect(await screen.findByText(/retained 1\+ year/)).toBeInTheDocument();
    });
});
