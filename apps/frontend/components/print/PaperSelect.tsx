'use client';

import { useSettingsStore } from '@/store/settingsStore';
import type { InvoicePaper } from '@/types';
import { INVOICE_PAPERS } from './InvoicePrintSheet';

export function pdfParamsForPaper(paper: InvoicePaper, outletId?: string | null): string {
    const parts = [`paper=${encodeURIComponent(paper)}`];
    if (outletId) {
        parts.push(`outletId=${encodeURIComponent(outletId)}`);
    }
    return parts.join('&');
}

/** The paper in this computer's printer. Chosen beside Print; remembered. */
export function useInvoicePaper() {
    const { invoicePaper, setInvoicePaper } = useSettingsStore();
    const value: InvoicePaper = invoicePaper && INVOICE_PAPERS[invoicePaper] ? invoicePaper : 'a4';
    return {
        value,
        ...INVOICE_PAPERS[value],
        set: setInvoicePaper,
    };
}

export function PaperSelect({ value, onChange }: { value: InvoicePaper; onChange: (paper: InvoicePaper) => void }) {
    return (
        <select aria-label="Paper" value={value} onChange={(e) => onChange(e.target.value as InvoicePaper)}
            className="h-9 w-full sm:w-auto max-w-full rounded-md border border-input bg-white px-2 text-xs font-semibold text-slate-700">
            {(Object.keys(INVOICE_PAPERS) as InvoicePaper[]).map((key) => (
                <option key={key} value={key}>{INVOICE_PAPERS[key].label}</option>
            ))}
        </select>
    );
}
