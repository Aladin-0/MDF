import '@testing-library/jest-dom';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { InvoicePreviewModal } from './InvoicePreviewModal';

jest.mock('next/navigation', () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock('@/store/settingsStore', () => ({ useSettingsStore: () => ({ printerType: 'a4' }) }));
jest.mock('@/store/authStore', () => ({ useAuthStore: (sel: any) => sel({ outlet: null, user: { name: 'Asha' } }) }));
jest.mock('@/store/billingStore', () => ({ useBillingStore: () => null }));
jest.mock('@/hooks/useOutletSettings', () => ({ useOutletSettings: () => ({ settings: null }) }));
jest.mock('./InvoiceThermal', () => ({ InvoiceThermal: () => null }));
jest.mock('@/components/print/ManavataA4Invoice', () => ({ ManavataA4Invoice: () => <div>A4 INVOICE</div> }));

describe('InvoicePreviewModal: PDF', () => {
    beforeAll(() => { (global as any).ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; });

    it('the PDF and Print buttons fall back to window.print when backend PDF fetch is unavailable', async () => {
        const print = jest.spyOn(window, 'print').mockImplementation(() => {});
        render(<InvoicePreviewModal isOpen onClose={jest.fn()} invoice={{ id: 'i1', invoiceNo: 'INV-1' } as any} />);
        fireEvent.click(screen.getByRole('button', { name: /pdf/i }));
        await waitFor(() => expect(print).toHaveBeenCalledTimes(1));
        fireEvent.click(screen.getByRole('button', { name: /print/i }));
        await waitFor(() => expect(print).toHaveBeenCalledTimes(2));
        print.mockRestore();
    });

    it('loads backend HTML preview inside scaled light sheet and calls backend PDF on Print/PDF', async () => {
        const origFetch = global.fetch;
        const mockFetch = jest.fn().mockImplementation((url: string) => {
            if (url.includes('output=html')) {
                return Promise.resolve({
                    ok: true,
                    text: async () => '<html><body><div>WEASY HTML</div></body></html>',
                });
            }
            return Promise.resolve({
                ok: true,
                blob: async () => new Blob(['%PDF-1.4'], { type: 'application/pdf' }),
            });
        });
        (global as any).fetch = mockFetch;

        try {
            render(<InvoicePreviewModal isOpen onClose={jest.fn()} invoice={{ id: 'i1', invoiceNo: 'INV-1' } as any} />);
            const iframe = await screen.findByTitle(/Invoice INV-1 Preview/i);
            expect(iframe).toHaveAttribute('srcdoc', expect.stringContaining('WEASY HTML'));

            fireEvent.click(screen.getByRole('button', { name: /pdf/i }));
            await waitFor(() => expect(mockFetch).toHaveBeenCalledWith(expect.stringContaining('/sales/i1/pdf/?paper=a4'), expect.anything()));
        } finally {
            (global as any).fetch = origFetch;
        }
    });
});
