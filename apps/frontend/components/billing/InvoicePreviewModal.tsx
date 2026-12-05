'use client';

import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Printer, Download, FileText, Edit, History, Undo2, FileImage, Loader2 } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { SaleInvoice } from '@/types';
import { useSettingsStore } from '@/store/settingsStore';
import { useAuthStore } from '@/store/authStore';
import { useBillingStore } from '@/store/billingStore';
import { InvoiceThermal } from './InvoiceThermal';
import { ManavataA4Invoice } from '@/components/print/ManavataA4Invoice';
import { InvoicePrintSheet } from '@/components/print/InvoicePrintSheet';
import { PaperSelect, pdfParamsForPaper, useInvoicePaper } from '@/components/print/PaperSelect';
import { cn } from '@/lib/utils';
import { useOutletSettings } from '@/hooks/useOutletSettings';
import { PrescriptionPreviewDialog } from './PrescriptionPreviewDialog';
import { printBackendPdf, downloadBackendPdf, fetchBackendHtml } from '@/lib/printPdf';

interface InvoicePreviewModalProps {
    isOpen: boolean;
    onClose: () => void;
    invoice: SaleInvoice | null;
    onNewBill?: () => void;
    onEdit?: (invoice: SaleInvoice) => void;
    onViewHistory?: (invoice: SaleInvoice) => void;
}

// Exact paper sizes at 96dpi (1mm = 3.7795px)
const A4_LANDSCAPE_WIDTH_PX = 1123;
const PAPER_SHEET_PX: Record<string, { width: number; height: number; pad: number }> = {
    a4: { width: 1123, height: 794, pad: 19 },
    'half-wide': { width: 794, height: 559, pad: 15 },
    'half-narrow': { width: 559, height: 794, pad: 15 },
};

export function InvoicePreviewModal({ isOpen, onClose, invoice, onNewBill, onEdit, onViewHistory }: InvoicePreviewModalProps) {
    const { printerType } = useSettingsStore();
    const { settings } = useOutletSettings();
    const authOutlet = useAuthStore((s) => s.outlet || s.user?.outlet);
    const authUser = useAuthStore((s) => s.user);
    const activeStaff = useBillingStore((s) => s.activeStaff);
    const printRef = useRef<HTMLDivElement>(null);
    const router = useRouter();
    const paper = useInvoicePaper();

    // --- auto-fit (scale) logic for A4 preview ---
    const [viewportEl, setViewportEl] = useState<HTMLDivElement | null>(null);
    const [contentEl, setContentEl] = useState<HTMLDivElement | null>(null);
    const [scale, setScale] = useState(1);
    const [contentHeight, setContentHeight] = useState(0);
    const [htmlDocHeight, setHtmlDocHeight] = useState(0);
    const [rxPreviewOpen, setRxPreviewOpen] = useState(false);

    const isThermal = !!printerType?.startsWith('thermal');
    const isQuotation = !!(invoice?.invoiceNo?.startsWith('QT-') || (invoice as any)?.quotationNo);
    const resolvedOutletId = (invoice as any)?.outletId || invoice?.outlet?.id || authOutlet?.id || null;
    const pdfQueryPath = !isThermal && invoice?.id
        ? `${isQuotation ? `/quotations/${invoice.id}/pdf/` : `/sales/${invoice.id}/pdf/`}?${pdfParamsForPaper(paper.value, resolvedOutletId)}`
        : null;

    const [previewState, setPreviewState] = useState<{ key: string | null; html: string | null; loading: boolean; error: boolean }>({
        key: null,
        html: null,
        loading: false,
        error: false,
    });

    // Fetch exact backend-rendered invoice HTML (same template & QR as WeasyPrint PDF, without Chrome's dark PDF viewer background).
    useEffect(() => {
        if (!isOpen || !pdfQueryPath) {
            setPreviewState({ key: null, html: null, loading: false, error: false });
            setHtmlDocHeight(0);
            return;
        }

        let cancelled = false;
        const controller = new AbortController();
        setPreviewState((prev) => ({ ...prev, key: pdfQueryPath, loading: true, error: false }));

        (async () => {
            try {
                const html = await fetchBackendHtml(pdfQueryPath, controller.signal);
                if (cancelled) return;
                setHtmlDocHeight(0);
                setPreviewState({ key: pdfQueryPath, html, loading: false, error: false });
            } catch {
                if (cancelled || controller.signal.aborted) return;
                setPreviewState({ key: pdfQueryPath, html: null, loading: false, error: true });
            }
        })();

        return () => {
            cancelled = true;
            controller.abort();
        };
    }, [isOpen, pdfQueryPath]);

    const showFallbackHtml = isThermal || !invoice?.id || previewState.error;
    const sheetBox = PAPER_SHEET_PX[paper.value] || PAPER_SHEET_PX.a4;

    useLayoutEffect(() => {
        if (isThermal || !viewportEl) return;
        const update = () => {
            const availW = viewportEl.clientWidth - 48; // p-6 = 24px * 2
            const availH = viewportEl.clientHeight - 48;
            const targetW = showFallbackHtml ? A4_LANDSCAPE_WIDTH_PX : sheetBox.width;
            const targetH = showFallbackHtml ? contentHeight : sheetBox.height;
            const fitW = availW / targetW;
            const fitH = targetH > 0 ? availH / targetH : 1;
            setScale(Math.min(1, Math.max(0.25, Math.min(fitW, fitH))));
        };
        update();
        const ro = new ResizeObserver(update);
        ro.observe(viewportEl);
        return () => ro.disconnect();
    }, [viewportEl, isThermal, showFallbackHtml, contentHeight, sheetBox.width, sheetBox.height]);

    useEffect(() => {
        if (isThermal || !showFallbackHtml || !contentEl) return;
        const update = () => setContentHeight(contentEl.offsetHeight);
        update();
        const ro = new ResizeObserver(update);
        ro.observe(contentEl);
        return () => ro.disconnect();
    }, [contentEl, isThermal, showFallbackHtml]);

    const handlePrint = () => {
        if (pdfQueryPath) {
            void printBackendPdf(pdfQueryPath, () => {
                if (typeof window !== 'undefined') window.print();
            });
            return;
        }
        if (typeof window !== 'undefined') {
            window.print();
        }
    };

    const handlePrintRef = useRef(handlePrint);
    handlePrintRef.current = handlePrint;

    useEffect(() => {
        if (!isOpen) return;
        const onKeyDown = (e: KeyboardEvent) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'p') {
                e.preventDefault();
                handlePrintRef.current();
            }
        };
        window.addEventListener('keydown', onKeyDown);
        return () => window.removeEventListener('keydown', onKeyDown);
    }, [isOpen]);

    const handleDownloadPdf = () => {
        if (pdfQueryPath) {
            void downloadBackendPdf(pdfQueryPath, documentNumber || 'invoice', handlePrint);
            return;
        }
        handlePrint();
    };

    if (!invoice) return null;

    const isWholesale = invoice?.saleType?.toUpperCase() === 'WHOLESALE';
    const documentNumber = invoice.invoiceNo || (invoice as any).quotationNo;
    const activeConfig = isWholesale
        ? (settings?.printSettingsWholesale || { columns: [], header: {}, footer: {} })
        : (settings?.printSettingsRetail || { columns: [], header: {}, footer: {} });

    const bill = isThermal ? (
        <InvoiceThermal ref={printRef} invoice={invoice} config={activeConfig} />
    ) : (
        <ManavataA4Invoice
            invoice={invoice}
            config={activeConfig}
            outlet={invoice?.outlet || authOutlet || undefined}
            billedBy={invoice.billedByName || (invoice as any)?.createdBy?.name || activeStaff?.name || authUser?.name || authUser?.username}
        />
    );
    // 57mm thermal disabled (using A4 / A5 / 80mm thermal):
    // const thermalPage = printerType === 'thermal_80mm' ? '80mm auto' : '57mm auto';
    const thermalPage = '80mm auto';

    return (
        <Dialog open={isOpen} onOpenChange={(v) => !v && onClose()}>
            <DialogContent className={cn(
                "flex flex-col p-0 gap-0 overflow-hidden bg-slate-100/50 text-black",
                !isThermal
                    ? "w-[96vw] max-w-[1200px] sm:max-w-[1200px] h-[92vh]"
                    : "max-w-md max-h-[95vh]"
            )}>
                <DialogHeader className="px-4 sm:px-6 py-3 bg-white border-b border-slate-200 flex flex-row flex-wrap items-center justify-between gap-3 shrink-0 print:hidden space-y-0">
                    <div className="flex items-center gap-2 min-w-0">
                        <div className="p-2 bg-primary/10 rounded-lg shrink-0">
                            <FileText className="w-5 h-5 text-primary" />
                        </div>
                        <div className="min-w-0">
                            <DialogTitle className="whitespace-nowrap truncate">
                                {isQuotation ? 'Estimate / Quotation' : 'Invoice'} {documentNumber}
                            </DialogTitle>
                            <p className="text-xs text-slate-500 mt-0.5">
                                Preview generated for {isThermal ? 'Thermal Receipt' : paper.label}
                                {!isThermal && scale < 1 && ` · fit to ${Math.round(scale * 100)}%`}
                            </p>
                        </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 mr-6">
                        {(invoice as any).prescriptionImageUrl && (
                            <Button variant="outline" size="sm" onClick={() => setRxPreviewOpen(true)} className="text-emerald-700 border-emerald-200 hover:bg-emerald-50">
                                <FileImage className="w-4 h-4 mr-2" /> View Rx
                            </Button>
                        )}
                        {onViewHistory && (
                            <Button variant="outline" size="sm" onClick={() => onViewHistory(invoice)}>
                                <History className="w-4 h-4 mr-2" /> History
                            </Button>
                        )}
                        {!isQuotation && (
                            <Button variant="outline" size="sm" onClick={() => { onClose(); router.push(`/dashboard/accounts/sale-returns/new?invoiceId=${invoice.id}`); }}>
                                <Undo2 className="w-4 h-4 mr-2" /> Return
                            </Button>
                        )}
                        {onEdit && (
                            <Button variant="outline" size="sm" onClick={() => onEdit(invoice)}>
                                <Edit className="w-4 h-4 mr-2" /> Edit
                            </Button>
                        )}
                        {!isThermal && <PaperSelect value={paper.value} onChange={paper.set} />}
                        {/* it had an empty handler: nothing happened. The browser's print window saves a PDF ("Save as PDF"). */}
                        <Button variant="outline" size="sm" onClick={handleDownloadPdf} title="Download PDF">
                            <Download className="w-4 h-4 mr-2" /> PDF
                        </Button>
                        <Button size="sm" onClick={handlePrint}>
                            <Printer className="w-4 h-4 mr-2" /> Print
                        </Button>
                    </div>
                </DialogHeader>

                {/* Plain scroll container (min-h-0 is required so flex child can shrink and scroll) */}
                <div
                    ref={setViewportEl}
                    className="invoice-scroll-area flex-1 min-h-0 overflow-auto p-4 sm:p-6 bg-slate-100/80 print:bg-white text-black"
                >
                    {!showFallbackHtml ? (
                        <div
                            className="relative mx-auto bg-white shadow-xl border border-slate-200 overflow-hidden"
                            style={{
                                width: sheetBox.width * scale,
                                height: Math.max(sheetBox.height, htmlDocHeight + sheetBox.pad * 2) * scale,
                            }}
                        >
                            {previewState.html && (
                                <div
                                    style={{
                                        width: sheetBox.width,
                                        height: Math.max(sheetBox.height, htmlDocHeight + sheetBox.pad * 2),
                                        padding: sheetBox.pad,
                                        boxSizing: 'border-box',
                                        transform: `scale(${scale})`,
                                        transformOrigin: 'top left',
                                    }}
                                >
                                    <iframe
                                        key={previewState.key}
                                        srcDoc={previewState.html}
                                        title={`${isQuotation ? 'Quotation' : 'Invoice'} ${documentNumber || ''} Preview`}
                                        className="w-full h-full border-0 bg-white block"
                                        onLoad={(e) => {
                                            const h = e.currentTarget.contentDocument?.documentElement?.scrollHeight || 0;
                                            if (h > 0) setHtmlDocHeight(h);
                                        }}
                                    />
                                </div>
                            )}
                            {previewState.loading && (
                                <div className={cn(
                                    'absolute inset-0 flex flex-col items-center justify-center gap-2 text-slate-600 text-xs font-medium',
                                    previewState.html ? 'bg-white/75 backdrop-blur-[1px]' : 'bg-white'
                                )}>
                                    <Loader2 className="w-5 h-5 animate-spin text-primary" />
                                    <span>Generating {paper.label} preview...</span>
                                </div>
                            )}
                        </div>
                    ) : isThermal ? (
                        <div className="mx-auto bg-white shadow-xl min-h-[500px] print:shadow-none print:m-0 w-full">
                            <div className="w-full bg-white text-black">
                                {bill}
                            </div>
                        </div>
                    ) : (
                        <div
                            className="a4-scale-box mx-auto print:m-0"
                            style={{
                                width: A4_LANDSCAPE_WIDTH_PX * scale,
                                height: contentHeight ? contentHeight * scale : undefined,
                            }}
                        >
                            <div
                                ref={setContentEl}
                                className="a4-scale-inner bg-white shadow-xl print:shadow-none"
                                style={{
                                    width: A4_LANDSCAPE_WIDTH_PX,
                                    transform: `scale(${scale})`,
                                    transformOrigin: 'top left',
                                }}
                            >
                                <div className="w-full bg-white text-black">
                                    {bill}
                                </div>
                            </div>
                        </div>
                    )}
                </div>

                <DialogFooter className="px-6 py-3 bg-white border-t border-slate-200 shrink-0 sm:justify-between items-center print:hidden">
                    <p className="text-xs text-slate-500 hidden sm:block">Press <kbd className="bg-slate-100 border px-1 rounded-sm">Ctrl+P</kbd> to quick print</p>
                    <div className="flex items-center gap-2 w-full sm:w-auto">
                        <Button type="button" variant="ghost" onClick={onClose} className="flex-1 sm:flex-none">
                            Close Preview
                        </Button>
                        {onNewBill && (
                            <Button type="button" onClick={() => { onClose(); onNewBill(); }} className="flex-1 sm:flex-none">
                                Start New Bill
                            </Button>
                        )}
                    </div>
                </DialogFooter>
            </DialogContent>
            {isOpen && showFallbackHtml && (
                <InvoicePrintSheet page={isThermal ? thermalPage : paper.page} zoom={isThermal ? 1 : paper.zoom}>
                    {bill}
                </InvoicePrintSheet>
            )}
            <PrescriptionPreviewDialog
                open={rxPreviewOpen}
                onClose={() => setRxPreviewOpen(false)}
                activeUrl={(invoice as any).prescriptionImageUrl}
                title={`Prescription · ${documentNumber || ''}`}
            />
        </Dialog>
    );
}