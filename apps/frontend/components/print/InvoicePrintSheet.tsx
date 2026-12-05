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
    a4: { label: 'A4 (Landscape)', page: 'A4 landscape', zoom: 1 },
    // A5 landscape paper (horizontal)
    'half-wide': { label: 'A5 (Landscape)', page: 'A5 landscape', zoom: HALF_SHEET },
    // A5 portrait paper (vertical half-cut A4 sheet)
    'half-narrow': { label: 'A5 (Portrait)', page: 'A5 portrait', zoom: HALF_SHEET },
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
                        #invoice-print-sheet { position: static !important; left: auto !important; top: auto !important; color: #000; width: auto !important; height: auto !important; overflow: visible !important; }
                        #invoice-print-sheet, #invoice-print-sheet * { visibility: visible !important; }
                        ${zoom !== 1 ? `#invoice-print-sheet .invoice-sheets { zoom: ${zoom.toFixed(5)}; }` : ''}
                        #invoice-print-sheet .invoice-sheet { break-inside: avoid; page-break-inside: avoid; }
                    }
                `,
            }} />
            {children}
        </div>,
        body,
    );
}
