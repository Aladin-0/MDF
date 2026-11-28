'use client';

/**
 * What the printer gets for a sale bill: a copy of the invoice placed directly under <body>, with everything else hidden
 * while printing.
 *
 * It used to be printed from where it sat on screen. Inside the preview popup (fixed to the window, so the browser drew
 * it again on every sheet) each bill came out twice and a second sheet of lines could never be reached.
 */
import React, { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import type { InvoicePaper } from '@/types';

/** An A5 half sheet has the proportions of A4: the same invoice, this much smaller, fills it exactly. */
const HALF_SHEET = 210 / 297;

export const INVOICE_PAPERS: Record<InvoicePaper, { label: string; page: string; zoom: number }> = {
    a4: { label: 'A4 sheet', page: 'A4 landscape', zoom: 1 },
    // Half sheet fed wide edge first: to the printer it is an A4 page that ends after the top half, so the bill is drawn
    // there, upright. Nothing is turned and no paper size has to be set up in the printer.
    'half-wide': { label: 'Half sheet (A5), wide edge first', page: 'A4 portrait', zoom: HALF_SHEET },
    // Half sheet fed narrow edge first: the printer's own A5, which it turns to fit.
    'half-narrow': { label: 'Half sheet (A5), narrow edge first', page: 'A5 landscape', zoom: HALF_SHEET },
};

interface Props {
    /** the CSS page size, e.g. "A4 landscape" */
    page: string;
    zoom?: number;
    children: React.ReactNode;
}

export function InvoicePrintSheet({ page, zoom = 1, children }: Props) {
    const [body, setBody] = useState<HTMLElement | null>(null);
    useEffect(() => setBody(document.body), []);
    if (!body) return null;

    return createPortal(
        <div id="invoice-print-sheet" aria-hidden="true">
            <style dangerouslySetInnerHTML={{
                __html: `
                    /* off the screen, but laid out: the invoice measures its lines to split them over sheets */
                    #invoice-print-sheet { position: fixed; left: -100000px; top: 0; visibility: hidden; pointer-events: none; }
                    @media print {
                        @page { size: ${page}; margin: 0 !important; }
                        html, html body, html body[data-scroll-locked] {
                            height: auto !important; min-height: 0 !important; overflow: visible !important;
                            position: static !important; margin: 0 !important; padding: 0 !important; background: #fff !important;
                            -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important;
                        }
                        body > *:not(#invoice-print-sheet) { display: none !important; }
                        #invoice-print-sheet { position: static !important; color: #000; }
                        #invoice-print-sheet, #invoice-print-sheet * { visibility: visible !important; }
                        /* the whole stack of sheets, not each sheet: anything left wider than the paper makes the browser shrink
                           the page a second time (a half sheet printed at half size) */
                        #invoice-print-sheet .invoice-sheets { zoom: ${zoom.toFixed(5)}; }
                    }
                `,
            }} />
            {children}
        </div>,
        body,
    );
}
