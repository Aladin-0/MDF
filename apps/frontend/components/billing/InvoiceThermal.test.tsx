import React from 'react';
import { render, screen } from '@testing-library/react';
import '@testing-library/jest-dom';
import { InvoiceThermal } from './InvoiceThermal';

describe('InvoiceThermal', () => {
    it('renders without crashing when createdAt is null', () => {
        const mockInvoice = {
            id: '1',
            items: [],
            grandTotal: 100,
            createdAt: null,
        };
        render(<InvoiceThermal invoice={mockInvoice as any} />);
    });

    it('renders without crashing when createdAt is malformed', () => {
        const mockInvoice = {
            id: '1',
            items: [],
            grandTotal: 100,
            createdAt: 'invalid-date-string',
        };
        render(<InvoiceThermal invoice={mockInvoice as any} />);
    });

    // `cgst` / `sgst` are the RATES (percent) on a saved bill; the money is in the *Amount fields
    const taxed = { id: '1', items: [], grandTotal: 1180, createdAt: null, cgst: 9, sgst: 9, igst: 0 };

    it('prints the tax in rupees, not the tax rate', () => {
        render(<InvoiceThermal invoice={{ ...taxed, cgstAmount: 90, sgstAmount: 90, igstAmount: 0 } as any} />);
        expect(screen.getByText('CGST+SGST:').parentElement).toHaveTextContent('180.00');
    });

    it('prints IGST on an inter-state bill', () => {
        render(<InvoiceThermal invoice={{ ...taxed, cgst: 0, sgst: 0, igst: 18, cgstAmount: 0, sgstAmount: 0, igstAmount: 180 } as any} />);
        expect(screen.getByText('IGST:').parentElement).toHaveTextContent('180.00');
        expect(screen.queryByText('CGST+SGST:')).toBeNull();
    });
});
