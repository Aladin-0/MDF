import React from 'react';
import '@testing-library/jest-dom';
import { render } from '@testing-library/react';
import { ManavataA4Invoice, billTime } from './ManavataA4Invoice';

jest.mock('@/store/authStore', () => ({
    useAuthStore: () => ({ user: { name: 'Admin Staff' } }),
}));

jest.mock('@/hooks/useOutletId', () => ({
    useOutletId: () => 'test-outlet-id',
}));

describe('ManavataA4Invoice Print Batch Word Wrapping', () => {
    it('renders batch with break-words whitespace-normal max-w-[80px]', () => {
        const mockInvoice = {
            id: 'inv-1',
            invoiceNo: 'INV-1001',
            invoiceDate: '2026-10-10',
            saleType: 'RETAIL',
            items: [
                {
                    productId: 'p-1',
                    name: 'Paracetamol 650',
                    batchNo: 'VERYLONGBATCHNUMBER1234567890',
                    qty: 1,
                    mrp: 30,
                    rate: 30,
                }
            ],
            totalAmount: 30,
        };

        const { container } = render(<ManavataA4Invoice invoice={mockInvoice as any} />);
        
        // Find the batch th and td
        const batchTh = container.querySelector('th.break-words.whitespace-normal');
        expect(batchTh).toBeInTheDocument();
        expect(batchTh?.textContent).toBe('Batch');

        const batchTd = container.querySelector('td.break-words.whitespace-normal');
        expect(batchTd).toBeInTheDocument();
        expect(batchTd?.textContent).toContain('VERYLONGBATCHNUMBER1234567890');
    });

    it('renders dynamic Billed By cashier name in signature footer', () => {
        const mockInvoice = {
            id: 'inv-2',
            invoiceNo: 'INV-1002',
            invoiceDate: '2026-10-10',
            saleType: 'RETAIL',
            billedByName: 'Shivraj Dongave',
            items: [],
            totalAmount: 100,
            grandTotal: 100,
        };

        const { getByText } = render(<ManavataA4Invoice invoice={mockInvoice as any} />);
        expect(getByText('Billed By')).toBeInTheDocument();
        expect(getByText('Shivraj Dongave')).toBeInTheDocument();
    });

    it('prioritizes explicit billedBy prop over invoice object', () => {
        const mockInvoice = {
            id: 'inv-3',
            invoiceNo: 'INV-1003',
            invoiceDate: '2026-10-10',
            saleType: 'RETAIL',
            billedByName: 'Old Cashier',
            items: [],
            totalAmount: 100,
            grandTotal: 100,
        };

        const { getByText, queryByText } = render(
            <ManavataA4Invoice invoice={mockInvoice as any} billedBy="Pratik Pardeshi" />
        );
        expect(getByText('Billed By')).toBeInTheDocument();
        expect(getByText('Pratik Pardeshi')).toBeInTheDocument();
        expect(queryByText('Old Cashier')).not.toBeInTheDocument();
    });
});


describe('the bill time on the A4 invoice', () => {
    const invoice = (extra: object) => ({ id: 'inv-t', invoiceNo: 'INV-T', saleType: 'RETAIL', items: [], grandTotal: 1, ...extra }) as any;

    it('prints the time under the date', () => {
        const { getByText } = render(<ManavataA4Invoice invoice={invoice({ invoiceDate: '2026-11-28T16:30:05.123456' })} />);
        expect(getByText('28-Nov-2026')).toBeInTheDocument();
        expect(getByText('Time:')).toBeInTheDocument();
        expect(getByText('04:30 PM')).toBeInTheDocument();
    });

    it('uses the creation time of a quotation, which has no invoice date', () => {
        const { getByText } = render(<ManavataA4Invoice invoice={invoice({ invoiceNo: 'QT-2026-000001', createdAt: '2026-11-28T09:05:00' })} />);
        expect(getByText('09:05 AM')).toBeInTheDocument();
    });

    it('prints no made-up time for a bill that has only a date', () => {
        for (const invoiceDate of ['2026-11-28', '2026-11-28T00:00:00']) {
            const { queryByText, unmount } = render(<ManavataA4Invoice invoice={invoice({ invoiceDate })} />);
            expect(queryByText('Time:')).not.toBeInTheDocument();
            unmount();
        }
        expect(billTime(undefined)).toBe('');
        expect(billTime('not a date T')).toBe('');
    });
});
