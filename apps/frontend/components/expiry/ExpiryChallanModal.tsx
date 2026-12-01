'use client';

import { useState } from 'react';
import { Printer, X } from 'lucide-react';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import type { ExpiryChallanDetail } from '@/lib/expiryApi';

type PrintSize = 'A4' | 'A5' | 'A5_LANDSCAPE';

const PRINT_SIZE_CONFIG: Record<PrintSize, { label: string; pageCss: string; sheetClass: string; compact: boolean }> = {
    A4: {
        label: 'A4',
        pageCss: 'A4 portrait',
        sheetClass: 'max-w-[210mm] text-[10.5px]',
        compact: false,
    },
    A5: {
        label: 'A5',
        pageCss: 'A5 portrait',
        sheetClass: 'max-w-[148mm] text-[8.5px]',
        compact: true,
    },
    A5_LANDSCAPE: {
        label: 'A5 Landscape',
        pageCss: 'A5 landscape',
        sheetClass: 'max-w-[210mm] text-[9px]',
        compact: true,
    },
};

const ONES = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten',
    'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen'];
const TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];

function twoDigits(n: number): string {
    if (n < 20) return ONES[n];
    return `${TENS[Math.floor(n / 10)]}${n % 10 ? ` ${ONES[n % 10]}` : ''}`;
}

function rupeesInWords(amount: number): string {
    const whole = Math.round(Math.abs(amount));
    if (whole === 0) return 'Rs. Zero only';
    const parts: string[] = [];
    const crore = Math.floor(whole / 10_000_000);
    const lakh = Math.floor((whole % 10_000_000) / 100_000);
    const thousand = Math.floor((whole % 100_000) / 1000);
    const hundred = Math.floor((whole % 1000) / 100);
    const rest = whole % 100;
    if (crore) parts.push(`${twoDigits(crore)} Crore`);
    if (lakh) parts.push(`${twoDigits(lakh)} Lakh`);
    if (thousand) parts.push(`${twoDigits(thousand)} Thousand`);
    if (hundred) parts.push(`${ONES[hundred]} Hundred`);
    if (rest) parts.push(parts.length ? `and ${twoDigits(rest)}` : twoDigits(rest));
    return `Rs. ${parts.join(' ')} only`;
}

const fmtDate = (iso: string | null | undefined) => {
    if (!iso) return '';
    const [y, m, d] = iso.slice(0, 10).split('-');
    return d && m && y ? `${d}-${m}-${y}` : iso;
};

const fmtExp = (iso: string) => {
    const [y, m] = iso.slice(0, 10).split('-');
    return m && y ? `${Number(m)}/${y.slice(2)}` : iso;
};

const fmtQty = (strips: number, loose: number) => (loose > 0 ? `${strips}:${loose}` : String(strips));
const fmtNum = (n: number | undefined) => (n ?? 0).toFixed(2);

export function ExpiryChallanModal({ challan, onClose }: { challan: ExpiryChallanDetail | null; onClose: () => void }) {
    const [printSize, setPrintSize] = useState<PrintSize>('A4');
    if (!challan) return null;
    const t = challan.totals;
    const slabs = challan.gstSlabs ?? [];
    const totalGst = t ? t.sgstAmount + t.cgstAmount + t.igstAmount : 0;
    const cfg = PRINT_SIZE_CONFIG[printSize];
    const cellPad = cfg.compact ? 'p-0.5' : 'p-1';
    const tableText = cfg.compact ? 'text-[8px]' : 'text-[10px]';
    const metaText = cfg.compact ? 'text-[8.5px]' : 'text-[10px]';

    return (
        <Dialog open onOpenChange={(v) => { if (!v) onClose(); }}>
            <DialogContent className="expiry-challan-print max-w-5xl max-h-[92dvh] overflow-y-auto p-0 bg-slate-100 print:bg-white print:max-h-none print:max-w-none print:w-full print:overflow-visible print:border-none print:shadow-none">
                <style>{`
                    @page {
                        size: ${cfg.pageCss};
                        margin: ${cfg.compact ? '5mm' : '8mm'};
                    }
                    @media print {
                        html, body {
                            height: auto !important;
                            overflow: visible !important;
                            background: #fff !important;
                        }
                        body * { visibility: hidden; }
                        .expiry-challan-print, .expiry-challan-print * { visibility: visible; }
                        .expiry-challan-print {
                            position: absolute; left: 0; top: 0; width: 100% !important; max-width: none !important;
                            margin: 0 !important; padding: 0 !important; transform: none !important;
                            background: #fff !important; color: #000 !important;
                        }
                        .expiry-challan-sheet {
                            width: 100% !important; max-width: none !important;
                            margin: 0 !important; padding: 0 !important;
                            border: none !important; box-shadow: none !important;
                        }
                    }
                `}</style>

                {/* Top bar (screen only) */}
                <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-2 border-b bg-white px-4 py-3 print:hidden">
                    <div>
                        <h2 className="text-base font-semibold">
                            {challan.kind === 'RETURN' ? 'Expiry Return Challan' : 'Expiry Write-off Record'} · {challan.challanNo}
                        </h2>
                        <p className="text-xs text-muted-foreground">{challan.distributor.name} · {fmtDate(challan.challanDate)}</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                        <div className="inline-flex rounded-md border bg-slate-50 p-0.5 text-xs" role="group" aria-label="Paper size">
                            {(['A4', 'A5', 'A5_LANDSCAPE'] as PrintSize[]).map((sz) => (
                                <button
                                    key={sz}
                                    type="button"
                                    onClick={() => setPrintSize(sz)}
                                    className={`rounded px-2.5 py-1 font-medium transition-colors ${
                                        printSize === sz
                                            ? 'bg-primary text-primary-foreground shadow-sm'
                                            : 'text-muted-foreground hover:text-foreground'
                                    }`}
                                >
                                    {PRINT_SIZE_CONFIG[sz].label}
                                </button>
                            ))}
                        </div>
                        <Button type="button" size="sm" onClick={() => window.print()}>
                            <Printer className="mr-1.5 h-4 w-4" /> Print / PDF ({cfg.label})
                        </Button>
                        <Button type="button" size="icon" variant="ghost" onClick={onClose} aria-label="Close">
                            <X className="h-4 w-4" />
                        </Button>
                    </div>
                </div>

                {/* Marg-style GST INVOICE / CREDIT P.Return Challan Sheet */}
                <div className="p-3 sm:p-5 print:p-0">
                    <div className={`expiry-challan-sheet mx-auto w-full ${cfg.sheetClass} ${cfg.compact ? 'p-2.5' : 'p-4 sm:p-5'} leading-snug text-black bg-white font-sans border border-slate-300 shadow-sm`}>
                    {/* Header */}
                    <div className="grid grid-cols-12 border border-black">
                        <div className={`col-span-5 border-r border-black ${cfg.compact ? 'p-1.5' : 'p-2'}`}>
                            <p className={`${cfg.compact ? 'text-[11px]' : 'text-sm'} font-bold uppercase tracking-wide`}>{challan.outlet.name}</p>
                            <p className={`whitespace-pre-line ${metaText}`}>{challan.outlet.address}</p>
                            <p className={metaText}>Phone : {challan.outlet.phone || '—'}</p>
                            <p className={metaText}>Licence No. : {challan.outlet.drugLicenseNo || '—'}</p>
                            <p className={`${metaText} font-semibold`}>GSTIN : {challan.outlet.gstin || '—'}</p>
                        </div>
                        <div className={`col-span-2 border-r border-black ${cfg.compact ? 'p-1.5' : 'p-2'} flex flex-col items-center justify-between text-center`}>
                            <p className={`${cfg.compact ? 'text-[10px]' : 'text-xs'} font-bold uppercase tracking-wider`}>GST INVOICE</p>
                            <p className={`${metaText} font-medium`}>{challan.kind === 'RETURN' ? 'CREDIT P.Return' : 'EXPIRY WRITE-OFF'}</p>
                            <p className={metaText}>Page No...1</p>
                        </div>
                        <div className={`col-span-5 ${cfg.compact ? 'p-1.5' : 'p-2'} space-y-0.5`}>
                            <p className={`${cfg.compact ? 'text-[10px]' : 'text-xs'} font-bold uppercase`}>{challan.distributor.name}</p>
                            {challan.distributor.address && <p className={metaText}>{challan.distributor.address}</p>}
                            <p className={metaText}>Ph. No.: {challan.distributor.phone || '0'}</p>
                            <p className={metaText}>
                                GST : {challan.distributor.gstin || '—'} · Licence No. : {challan.distributor.drugLicenseNo || '—'}
                            </p>
                            <div className={`mt-1 grid grid-cols-2 border-t border-black/30 pt-1 ${metaText}`}>
                                <span className="font-semibold">CREDIT P.Return No.</span><span>: {challan.challanNo}</span>
                                <span className="font-semibold">Date</span><span>: {fmtDate(challan.challanDate)}</span>
                            </div>
                        </div>
                    </div>

                    {/* Items Table */}
                    <div className="overflow-x-auto print:overflow-visible border-x border-b border-black">
                        <table className={`w-full border-collapse ${tableText}`}>
                            <thead>
                                <tr className="border-b border-black bg-slate-50 print:bg-transparent text-left">
                                    <th className={`${cellPad} border-r border-black/30 text-center w-6`}>Sn.</th>
                                    <th className={`${cellPad} border-r border-black/30`}>Mfg</th>
                                    <th className={`${cellPad} border-r border-black/30`}>Item Name &amp; Pur. Inv.</th>
                                    <th className={`${cellPad} border-r border-black/30`}>Pack</th>
                                    <th className={`${cellPad} border-r border-black/30`}>Hsn</th>
                                    <th className={`${cellPad} border-r border-black/30`}>Batch</th>
                                    <th className={`${cellPad} border-r border-black/30 text-center`}>Exp.</th>
                                    <th className={`${cellPad} border-r border-black/30 text-right`}>Qty</th>
                                    <th className={`${cellPad} border-r border-black/30 text-right`}>Free</th>
                                    <th className={`${cellPad} border-r border-black/30 text-right`}>Mrp</th>
                                    {t && <>
                                        <th className={`${cellPad} border-r border-black/30 text-right`}>Rate</th>
                                        <th className={`${cellPad} border-r border-black/30 text-right`}>Dis</th>
                                        <th className={`${cellPad} border-r border-black/30 text-right`}>Sgst</th>
                                        <th className={`${cellPad} border-r border-black/30 text-right`}>Cgst</th>
                                        <th className={`${cellPad} text-right`}>Amount</th>
                                    </>}
                                </tr>
                            </thead>
                            <tbody>
                                {challan.items.map((it) => (
                                    <tr key={it.id} className="border-b border-black/15 align-top">
                                        <td className={`${cellPad} border-r border-black/20 text-center`}>{it.sn}.</td>
                                        <td className={`${cellPad} border-r border-black/20 uppercase`}>{(it.mfgName || '—').slice(0, 4)}</td>
                                        <td className={`${cellPad} border-r border-black/20`}>
                                            <div className="font-semibold">{it.productName}</div>
                                            <div className={`${cfg.compact ? 'text-[7.5px]' : 'text-[9px]'} text-slate-600 print:text-black`}>
                                                {it.sourceBillNo
                                                    ? `Pur. Bill No:${it.sourceBillNo}${it.sourceBillDate ? ` Dt.:${fmtDate(it.sourceBillDate)}` : ''}`
                                                    : 'Pur. Bill No: Opening Stock / N/A'}
                                            </div>
                                        </td>
                                        <td className={`${cellPad} border-r border-black/20`}>{it.packLabel || '—'}</td>
                                        <td className={`${cellPad} border-r border-black/20`}>{it.hsnCode || '—'}</td>
                                        <td className={`${cellPad} border-r border-black/20`}>{it.batchNo}</td>
                                        <td className={`${cellPad} border-r border-black/20 text-center`}>{fmtExp(it.expiryDate)}</td>
                                        <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtQty(it.qtyStrips, it.qtyLoose)}</td>
                                        <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{it.freeQty || ''}</td>
                                        <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtNum(it.mrp)}</td>
                                        {t && <>
                                            <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtNum(it.rate)}</td>
                                            <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtNum(it.discountPct)}</td>
                                            <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtNum(it.sgstPct)}</td>
                                            <td className={`${cellPad} border-r border-black/20 text-right tabular-nums`}>{fmtNum(it.cgstPct)}</td>
                                            <td className={`${cellPad} text-right font-medium tabular-nums`}>{fmtNum(it.taxableAmount)}</td>
                                        </>}
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>

                    {/* Footer: GST Slabs | Receiver | Totals */}
                    <div className="grid grid-cols-12 border-x border-b border-black">
                        <div className={`col-span-5 border-r border-black ${cfg.compact ? 'p-1' : 'p-1.5'}`}>
                            {t && (
                                <table className={`w-full border-collapse ${cfg.compact ? 'text-[7.5px]' : 'text-[9px]'} mb-1.5`}>
                                    <thead>
                                        <tr className="border-b border-black">
                                            <th className="text-left py-0.5">CLASS</th>
                                            <th className="text-right py-0.5">TOT.AMT.</th>
                                            <th className="text-right py-0.5">DISC.</th>
                                            <th className="text-right py-0.5">SGST</th>
                                            <th className="text-right py-0.5">CGST</th>
                                            <th className="text-right py-0.5">TOT.GST</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {slabs.map((s) => (
                                            <tr key={s.rate} className="border-b border-black/15">
                                                <td className="py-0.5">GST {s.rate.toFixed(2)}</td>
                                                <td className="text-right tabular-nums">{fmtNum(s.taxable)}</td>
                                                <td className="text-right tabular-nums">{fmtNum(s.discount)}</td>
                                                <td className="text-right tabular-nums">{fmtNum(s.sgst)}</td>
                                                <td className="text-right tabular-nums">{fmtNum(s.cgst)}</td>
                                                <td className="text-right tabular-nums">{fmtNum(s.totalGst)}</td>
                                            </tr>
                                        ))}
                                        <tr className="font-bold border-t border-black">
                                            <td className="py-0.5">TOTAL</td>
                                            <td className="text-right tabular-nums">{fmtNum(t.subtotal)}</td>
                                            <td className="text-right tabular-nums">{fmtNum(t.discountAmount)}</td>
                                            <td className="text-right tabular-nums">{fmtNum(t.sgstAmount)}</td>
                                            <td className="text-right tabular-nums">{fmtNum(t.cgstAmount)}</td>
                                            <td className="text-right tabular-nums">{fmtNum(totalGst)}</td>
                                        </tr>
                                    </tbody>
                                </table>
                            )}
                            {t && <p className={`font-semibold ${metaText}`}>{rupeesInWords(t.grandTotal)}</p>}
                            <p className={`${cfg.compact ? 'text-[7.5px]' : 'text-[9px]'} text-slate-700 print:text-black mt-0.5`}>
                                I/We declare that this invoice shows actual price of the goods and/or services described and that all particulars are true and correct.
                            </p>
                            <p className={`${metaText} font-semibold mt-1`}>Exp. Goods Not For Re-Use</p>
                        </div>

                        <div className={`col-span-4 border-r border-black ${cfg.compact ? 'p-1.5 min-h-[80px]' : 'p-2 min-h-[110px]'} flex flex-col justify-between`}>
                            <div className={`${cfg.compact ? 'text-[7.5px]' : 'text-[9px]'} space-y-0.5`}>
                                <p>Bank Name : —</p>
                                <p>A/c No. : —</p>
                                <p>IFSC : —</p>
                            </div>
                            <p className={`text-center ${metaText} font-semibold pt-4 border-t border-dashed border-black/30`}>
                                Receiver Stamp &amp; Sign
                            </p>
                        </div>

                        <div className={`col-span-3 ${cfg.compact ? 'p-1.5' : 'p-2'} flex flex-col justify-between`}>
                            {t ? (
                                <div className={`space-y-0.5 ${metaText}`}>
                                    <div className="flex justify-between"><span>SUB TOTAL</span><span className="tabular-nums">{fmtNum(t.subtotal)}</span></div>
                                    <div className="flex justify-between"><span>SGST PAYBLE</span><span className="tabular-nums">{fmtNum(t.sgstAmount)}</span></div>
                                    <div className="flex justify-between"><span>CGST PAYBLE</span><span className="tabular-nums">{fmtNum(t.cgstAmount)}</span></div>
                                    {t.igstAmount > 0 && <div className="flex justify-between"><span>IGST PAYBLE</span><span className="tabular-nums">{fmtNum(t.igstAmount)}</span></div>}
                                    <div className="flex justify-between"><span>ROUND</span><span className="tabular-nums">{fmtNum(t.roundOff)}</span></div>
                                    <div className={`flex justify-between border-t border-black pt-1 ${cfg.compact ? 'text-[10px]' : 'text-xs'} font-bold`}>
                                        <span>GRAND TOTAL</span><span className="tabular-nums">{fmtNum(t.grandTotal)}</span>
                                    </div>
                                </div>
                            ) : (
                                <p className={`${metaText} text-muted-foreground`}>Totals hidden (no rate permission)</p>
                            )}
                            <p className={`text-right ${cfg.compact ? 'text-[7.5px]' : 'text-[9px]'} font-semibold mt-4 pt-2 border-t border-black/20 uppercase`}>
                                For {challan.outlet.name}
                            </p>
                        </div>
                    </div>
                    </div>
                </div>
            </DialogContent>
        </Dialog>
    );
}
