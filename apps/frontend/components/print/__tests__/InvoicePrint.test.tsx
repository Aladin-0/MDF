/** The printed bill: lines split over sheets, and the copy the printer gets sits directly under <body>. */
import React from 'react';
import '@testing-library/jest-dom';
import { render } from '@testing-library/react';
import { paginateRows, ManavataA4Invoice } from '../ManavataA4Invoice';
import { InvoicePrintSheet, INVOICE_PAPERS } from '../InvoicePrintSheet';

jest.mock('@/store/authStore', () => ({ useAuthStore: (pick: any) => pick({ outlet: { id: 'o1', name: 'Sai Medical' }, user: { name: 'Asha' } }) }));

const lines = (n: number, h = 30) => Array.from({ length: n }, () => h);
const everyLineOnce = (pages: [number, number][], n: number) =>
    expect(pages.flatMap(([a, b]) => Array.from({ length: b - a }, (_, i) => a + i))).toEqual(Array.from({ length: n }, (_, i) => i));

describe('splitting a bill over sheets', () => {
    it('keeps a bill that fits on one sheet', () => {
        expect(paginateRows(lines(3), 500, 300)).toEqual([[0, 3]]);
        expect(paginateRows([], 500, 300)).toEqual([[0, 0]]);
        expect(paginateRows(lines(10), 500, 300)).toEqual([[0, 10]]);
    });

    it('prints every line once and leaves room for the totals', () => {
        for (const n of [11, 16, 17, 18, 27, 40, 200]) {
            const pages = paginateRows(lines(n), 500, 300);
            everyLineOnce(pages, n);
            pages.slice(0, -1).forEach(([a, b]) => expect((b - a) * 30).toBeLessThanOrEqual(500));
            const [a, b] = pages[pages.length - 1];
            expect(b - a).toBeGreaterThan(0);
            expect((b - a) * 30).toBeLessThanOrEqual(300);
        }
    });

    it('never loops on a line taller than the sheet, and does nothing when nothing could be measured', () => {
        everyLineOnce(paginateRows([900, 30, 900], 500, 300), 3);
        expect(paginateRows(lines(40, 0), -26, 0)).toEqual([[0, 40]]);
    });
});

describe('the sheet sent to the printer', () => {
    it('is placed under <body>, hides everything else in print and names the paper', () => {
        const view = render(
            <div id="app"><InvoicePrintSheet {...INVOICE_PAPERS['half-wide']}><p>BILL</p></InvoicePrintSheet></div>,
        );
        const sheet = document.getElementById('invoice-print-sheet')!;
        expect(sheet.parentElement).toBe(document.body);
        expect(sheet).toHaveTextContent('BILL');
        const css = sheet.querySelector('style')!.textContent!;
        expect(css).toContain('body > *:not(#invoice-print-sheet) { display: none !important; }');
        expect(css).toContain('size: A4 portrait');
        // the whole 297mm stack is scaled: left wider than the paper, the browser shrank the page again
        expect(css).toContain('#invoice-print-sheet .invoice-sheets { zoom: 0.70707; }');
        view.unmount();
        expect(document.getElementById('invoice-print-sheet')).toBeNull();
    });
});

describe('printing a saved quotation', () => {
    it('names the shop and the medicines', () => {
        // as GET /quotations/ returns it: the outlet is an id, a line has medicineName and no name
        const quotation = {
            id: 'q1', quotationNo: 'QT-2026-000002', outlet: 'c8e92121-087b-4c23-9edc-f48bd0ae1b67', saleType: 'RETAIL', createdAt: '2026-10-01T15:31:00',
            grandTotal: '24.00', items: [{ medicineName: 'COTTON ROLL', batchNo: '24', qtyStrips: 1, mrp: '24.00', rate: '24.00', totalAmount: '24.00', gstRate: '5.00' }],
        } as any;
        const view = render(<ManavataA4Invoice invoice={quotation} outlet={quotation.outlet} />);
        expect(view.getByText('COTTON ROLL')).toBeInTheDocument();
        expect(view.getByRole('heading', { level: 1 })).toHaveTextContent('Sai Medical');
    });
});
