import React, { forwardRef, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { format } from 'date-fns';
import { SaleInvoice, PrintSettingsConfig, CartItem, Outlet } from '@/types';
import { useAuthStore } from '@/store/authStore';
import { useSettingsStore } from '@/store/settingsStore';
import { a4Columns } from '@/lib/printColumns';
import { toPaise } from '@/lib/billingMarginUtils';

interface InvoicePreviewProps {
    invoice: SaleInvoice;
    config?: PrintSettingsConfig;
    outlet?: Outlet;
    template?: 'A4' | 'A5';
    saleType?: 'RETAIL' | 'WHOLESALE';
    billedBy?: string;
}

const DEFAULT_CONFIG: PrintSettingsConfig = {
    template: 'A4',
    columns: [],
    header: { showLogo: true, showDrugLicense: true, showGstin: true, customText: "" },
    footer: { bankDetails: "", terms: "" }
};

// ─── Math & Format Helpers ────────────────────────────────────────────────
const ONES = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
    'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
    'Seventeen', 'Eighteen', 'Nineteen'];
const TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];

function toWords(n: number): string {
    if (!n || isNaN(n) || n <= 0) return '';
    n = Math.floor(n);
    if (n < 20) return ONES[n];
    if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? ' ' + ONES[n % 10] : '');
    if (n < 1000) return ONES[Math.floor(n / 100)] + ' Hundred' + (n % 100 ? ' ' + toWords(n % 100) : '');
    if (n < 100000) return toWords(Math.floor(n / 1000)) + ' Thousand' + (n % 1000 ? ' ' + toWords(n % 1000) : '');
    if (n < 10000000) return toWords(Math.floor(n / 100000)) + ' Lakh' + (n % 100000 ? ' ' + toWords(n % 100000) : '');
    return toWords(Math.floor(n / 10000000)) + ' Crore' + (n % 10000000 ? ' ' + toWords(n % 10000000) : '');
}

export function amountInWords(amount?: number | null): string {
    const validAmount = Number(amount) || 0;
    if (validAmount <= 0) return 'Rs. Zero Only';
    const intPart = Math.floor(validAmount);
    const decPart = Math.round((validAmount - intPart) * 100);
    let words = toWords(intPart) || 'Zero';
    if (decPart > 0) words += ' and ' + toWords(decPart) + ' Paise';
    return 'Rs. ' + words + ' Only';
}

export function fmtAmt(n: number) {
    return (n || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function fmtExpiry(dateStr?: string) {
    if (!dateStr) return '—';
    try { return format(new Date(dateStr), 'MM/yy'); } catch { return dateStr; }
}

export function abbrevMfg(manufacturer?: string) {
    if (!manufacturer) return '—';
    return manufacturer.substring(0, 5).toUpperCase();
}

/**
 * The clock time a bill was made, or '' when none was recorded: a bare date would read as 05:30 AM and an imported bill
 * (stored at midnight) as 12:00 AM.
 */
export function billTime(value?: string | null): string {
    if (!value || !value.includes('T')) return '';
    const at = new Date(value);
    if (isNaN(at.getTime()) || (at.getHours() === 0 && at.getMinutes() === 0 && at.getSeconds() === 0)) return '';
    return format(at, 'hh:mm a');
}

/**
 * Which lines go on which sheet, as [from, to) pairs. `full` is the room for lines on a sheet without the totals,
 * `last` the room above the totals. A bill that fits stays on one sheet; the totals sheet always has a line with it.
 */
export function paginateRows(heights: number[], full: number, last: number): [number, number][] {
    const pages: [number, number][] = [];
    let from = 0;
    const rest = () => heights.slice(from).reduce((sum, h) => sum + h, 0);
    while (full > 0 && rest() > last) {
        let to = from, used = 0;
        while (to < heights.length && used + heights[to] <= full) used += heights[to++];
        to = Math.min(Math.max(to, from + 1), heights.length - 1);   // a very tall line still prints; one stays for the totals
        if (to <= from) break;
        pages.push([from, to]);
        from = to;
    }
    pages.push([from, heights.length]);
    return pages;
}

const CONTINUED_STRIP_PX = 31;      // the "continued on the next page" strip and the empty row that fills the table

// ─── Main Component ───────────────────────────────────────────────────────
export const ManavataA4Invoice = forwardRef<HTMLDivElement, InvoicePreviewProps>(({ invoice, config, outlet, template, saleType, billedBy }, ref) => {
    const authData = typeof useAuthStore === 'function' ? useAuthStore((s: any) => s?.outlet || s?.user?.outlet) : undefined;
    const authOutlet: Outlet | undefined = (authData as any)?.id ? authData : ((authData as any)?.outlet || (authData as any)?.user?.outlet);
    const authUser = typeof useAuthStore === 'function' ? useAuthStore((s: any) => s?.user) : undefined;
    const settingsState = typeof useSettingsStore === 'function' ? useSettingsStore() : undefined;
    // a quotation carries only its outlet's id: taken as the outlet, the page printed "PHARMACY" with no address or GSTIN
    const effectiveOutlet = [outlet, invoice.outlet, authOutlet].find((o): o is Outlet => !!o && typeof o === 'object');

    const billedByName = billedBy
        || invoice.billedByName
        || (invoice as any)?.createdBy?.name
        || (typeof (invoice as any)?.createdBy === 'string' && (invoice as any)?.createdBy !== 'Unknown' ? (invoice as any)?.createdBy : undefined)
        || (invoice as any)?.staff?.name
        || (invoice as any)?.cashier?.name
        || (invoice.billedBy && isNaN(Number(invoice.billedBy)) && !/^[0-9a-f]{8}-[0-9a-f]{4}/i.test(invoice.billedBy) ? invoice.billedBy : undefined)
        || (config as any)?.billedBy
        || (config as any)?.footer?.billedBy
        || authUser?.name
        || authUser?.username
        || 'Authorized Signatory';

    const activeConfig = config || DEFAULT_CONFIG;
    const isWholesale = saleType?.toUpperCase() === 'WHOLESALE' || invoice.saleType?.toUpperCase() === 'WHOLESALE';
    
    const customer = invoice.customer || (invoice as any).patientName;
    // A bill made for a person on a shared family account prints that person, not "Sharma Family Account".
    const customerName = (invoice as any).patientMemberName || (invoice as any).patientName || customer?.name || (invoice as any).walkInName || 'Cash Customer';
    const customerAddress = invoice.patientAddress || customer?.address || '—';
    const customerPhone = customer?.phone || '—';
    const customerGstin = customer?.gstin || '—';
    const invoiceDate = invoice.invoiceDate || invoice.createdAt;
    const invoiceTime = billTime(invoiceDate);
    const items = invoice.items || [];
    
    const isQuotation = !!invoice.quotationNo || invoice.invoiceNo?.startsWith('QT-');

    const sortedColumns = a4Columns(activeConfig.columns, isWholesale);

    const calculateRowMath = (item: CartItem & { b_qty?: number, f_qty?: number, rate?: number }) => {
        // Calculate true fractional quantity (Strips + Loose/PackSize) to ensure math aligns with Pack-based MRP
        const packSize = Number(item.packSize || 1);
        const qtyStrips = Number(item.qtyStrips || 0);
        const qtyLoose = Number(item.qtyLoose || 0);
        
        let qty = 0;
        if (item.qtyStrips !== undefined || item.qtyLoose !== undefined) {
            qty = qtyStrips + (qtyLoose / packSize);
        } else {
            qty = Number(item.b_qty ?? item.totalQty ?? 0);
        }

        const freeQty = Number(item.f_qty ?? item.freeQtyStrips ?? 0);
        const mrp = Number(item.mrp ?? 0);
        // A retail bill prints the price it was sold at (a reprint also carries the batch's PTR, the supplier's price)
        const ptr = Number((isWholesale ? item.ptr ?? item.rate : item.rate ?? item.ptr) ?? 0);
        const pts = Number(item.pts ?? 0);
        const gstPct = Number(item.gstRate ?? item.gstPct ?? 0);

        // Print what was SAVED (the thermal slip does the same). `rate` is already the price after the line discount:
        // multiplying by the discount again printed 162 for a line billed at 180.
        const net = Number(item.rate ?? item.ptr ?? 0) * qty * (isWholesale ? 1 + gstPct / 100 : 1);
        const amount = Number((item as any).totalAmount ?? net);
        const taxable = Number((item as any).taxableAmount ?? amount / (1 + gstPct / 100));
        const gstAmount = amount - taxable;

        return { qty, qtyStrips, qtyLoose, freeQty, mrp, ptr, pts, gstPct, taxable, gstAmount, amount, disc: Number(Number(item.discountPct || 0).toFixed(2)) };
    };

    const renderCell = (item: CartItem & any, columnId: string, idx: number) => {
        const { qty, qtyStrips, qtyLoose, freeQty, mrp, ptr, pts, gstPct, taxable, amount, disc } = calculateRowMath(item);

        switch (columnId) {
            case 'sn': return idx + 1;
            case 'productName': {
                const name = item.name || item.productName || item.medicineName || '—';      // quotation lines: medicineName
                const mfg = item.manufacturer ? abbrevMfg(item.manufacturer) : '';
                const comp = item.composition || (item as any)?.genericName || '';
                const metadata = comp && mfg ? `${comp} • ${mfg}` : (comp || mfg);

                return (
                    <>
                        <span className="font-bold text-gray-900 leading-none uppercase text-[0.78rem]">{name}</span>
                        {metadata ? (
                            <span className="text-gray-500 leading-none ml-1.5 uppercase text-[0.68rem]">
                                {metadata}
                            </span>
                        ) : null}
                    </>
                );
            }
            case 'hsn': return item.hsnCode || '—';
            case 'batch': return <span className="break-words whitespace-normal max-w-[80px] inline-block">{item.batchNo || item.batch}</span>;
            case 'exp': return fmtExpiry(item.expiryDate);
            case 'qty': 
                if (qtyStrips > 0 || qtyLoose > 0) {
                    return <span className="font-bold">{qtyStrips > 0 ? `${qtyStrips} S` : ''}{qtyLoose > 0 ? ` ${qtyLoose} L` : ''}</span>;
                }
                return <span className="font-bold">{qty}</span>;
            case 'b_qty': 
                if (qtyStrips > 0 || qtyLoose > 0) {
                    return <span className="font-bold">{qtyStrips > 0 ? `${qtyStrips} S` : ''}{qtyLoose > 0 ? ` ${qtyLoose} L` : ''}</span>;
                }
                return <span className="font-bold">{qty}</span>;
            case 'f_qty': return freeQty || 0;
            case 'mrp': return fmtAmt(mrp);
            case 'ptr': return fmtAmt(ptr);
            case 'pts': return fmtAmt(pts || ptr);
            case 'disc': return `${disc}%`;
            case 'gst': return `${gstPct}%`;
            case 'taxable': return fmtAmt(taxable);
            case 'amount': return <span className="font-semibold">{fmtAmt(amount)}</span>;
            default: return '—';
        }
    };

    const { summary: taxSummary, totalTaxable, totalSgst, totalCgst } = useMemo(() => {
        const summary: Record<string, { taxable: number, sgst: number, cgst: number }> = {};
        let totalTaxable = 0, totalSgst = 0, totalCgst = 0;

        items.forEach(item => {
            const { gstPct, taxable: rowTaxable, gstAmount: rowGst } = calculateRowMath(item);
            const rateStr = gstPct.toFixed(2);
            if (!summary[rateStr]) summary[rateStr] = { taxable: 0, sgst: 0, cgst: 0 };
            
            // split to the paisa as the server books it: CGST rounded down, SGST the rest (halving both printed
            // 14.29 + 14.29 for a tax of 28.57)
            const gstPaise = Math.round(rowGst * 100);
            const cgst = Math.floor(gstPaise / 2) / 100;
            const sgst = (gstPaise - Math.floor(gstPaise / 2)) / 100;

            summary[rateStr].taxable += rowTaxable;
            summary[rateStr].sgst += sgst;
            summary[rateStr].cgst += cgst;

            totalTaxable += rowTaxable;
            totalSgst += sgst;
            totalCgst += cgst;
        });
        return { summary, totalTaxable, totalSgst, totalCgst };
    }, [items]);

    const totalQty = items.reduce((sum, item) => sum + (item.totalQty || item.qtyStrips || 0), 0);
    const totalGst = totalSgst + totalCgst;          // the rows' whole tax (an inter-state IGST figure is the same money)
    const isIgst = Number(invoice.igstAmount ?? 0) > 0;      // billed as inter-state: one IGST figure, not two halves

    // The totals box is worked out from the printed lines, so it adds up. It used to print `invoice.subtotal` (the value
    // before GST) beside a discount measured from MRP: 571.43 - 339.00 over a grand total of 600.00.
    //   retail:    MRP total - discount (+/- rupee rounding) = grand total
    //   wholesale: taxable amount + GST (+/- rounding)       = grand total   (its rates are before GST; MRP is no basis)
    const rows = items.map((item) => calculateRowMath(item));
    const linesTotal = toPaise(rows.reduce((sum, r) => sum + r.amount, 0));
    const mrpTotal = toPaise(rows.reduce((sum, r) => sum + toPaise(r.mrp * r.qty), 0));
    const grandTotal = Number(invoice.grandTotal ?? linesTotal);
    // What the grand total differs from its lines by: up to Rs 1 is rounding. Some older bills kept the bill discount off
    // their lines (a larger shortfall is that discount); anything larger the other way is shown as an adjustment.
    const gap = items.length === 0 ? 0 : toPaise(grandTotal - linesTotal);
    const unlistedDiscount = gap < -1 ? -gap : 0;
    const adjustment = gap > 1 ? gap : 0;
    const roundOff = Math.abs(gap) <= 1 ? gap : 0;
    const atMrp = !isWholesale && mrpTotal > linesTotal;
    const beforeDiscount = items.length === 0 ? Number(invoice.subtotal ?? grandTotal) : (atMrp ? mrpTotal : linesTotal);
    const discountAmt = isWholesale || items.length === 0 ? 0 : toPaise(beforeDiscount - linesTotal + unlistedDiscount);
    const signed = (n: number) => `${n < 0 ? '-' : '+'}₹${fmtAmt(Math.abs(n))}`;

    // Dynamic Store Identity & Branding
    const customText = (activeConfig.header?.customText || '').trim();
    const isLegacyHardcodedText = customText.toLowerCase() === 's.p.s manavata pharma' || customText.toLowerCase() === 'sps manavata pharma';
    const storeName = (!isLegacyHardcodedText && customText)
        || effectiveOutlet?.name
        || settingsState?.outletName
        || "PHARMACY";

    const addressLine1 = effectiveOutlet?.address || settingsState?.outletAddress || activeConfig.header?.address || '';
    const city = effectiveOutlet?.city || settingsState?.outletCity;
    const state = effectiveOutlet?.state || settingsState?.outletState;
    const pincode = effectiveOutlet?.pincode || settingsState?.outletPincode;
    const cityStatePinParts = [city, state, pincode].filter(Boolean);
    const addressLine2 = cityStatePinParts.length > 0 ? cityStatePinParts.join(', ') : '';
    const hasAddress = Boolean(addressLine1 || addressLine2);

    const phone = effectiveOutlet?.phone || settingsState?.outletPhone || activeConfig.header?.phone;
    const showGstin = activeConfig.header?.showGstin !== false;
    const gstin = showGstin ? (effectiveOutlet?.gstin || settingsState?.outletGstin || activeConfig.header?.gstin) : '';

    const showDl = activeConfig.header?.showDrugLicense !== false;
    const dl1 = effectiveOutlet?.dl20b || (effectiveOutlet as any)?.dl_number_1 || activeConfig.header?.dl20b;
    const dl2 = effectiveOutlet?.dl21b || (effectiveOutlet as any)?.dl_number_2 || activeConfig.header?.dl21b;
    const rawDl = effectiveOutlet?.drugLicenseNo || settingsState?.outletDrugLicenseNo || (effectiveOutlet as any)?.drug_license_no;

    let dlString = '';
    if (dl1 && dl2) {
        dlString = `20B: ${dl1} | 21B: ${dl2}`;
    } else if (dl1) {
        dlString = `20B: ${dl1}`;
    } else if (dl2) {
        dlString = `21B: ${dl2}`;
    } else if (rawDl) {
        dlString = rawDl;
    }

    const hasContactLine = Boolean(phone || gstin);
    const hasDlLine = Boolean(showDl && dlString);
    const hasContactOrTaxInfo = hasContactLine || hasDlLine;

    // Header Tagline from Outlet Settings
    const headerTagline = (effectiveOutlet as any)?.invoiceHeader || settingsState?.invoiceHeader;

    // Footer variables
    const rawBank = activeConfig.footer?.bankDetails || effectiveOutlet?.bankDetails;
    const isLegacyBank = rawBank && rawBank.includes('Bank: HDFC, A/C: 1234');
    const bankDetails = isLegacyBank ? '' : rawBank;

    const terms = activeConfig.footer?.terms || effectiveOutlet?.terms;
    const upiId = activeConfig.footer?.upiId || effectiveOutlet?.upiId;
    const logoUrl = (activeConfig.header?.showLogo !== false)
        ? (effectiveOutlet?.logoUrl || settingsState?.outletLogoUrl || (effectiveOutlet as any)?.logo_url)
        : undefined;

    const bottomFooterMessage = effectiveOutlet?.invoiceFooter || settingsState?.invoiceFooter || "Thank You For Your Visit • Wish You A Speedy Recovery";

    // One A4 sheet holds only so many lines. They are measured as drawn (names wrap, the footer grows with the GST rates
    // and the terms) and split over as many sheets as they need; they used to run over the totals and off the page.
    const sheetsRef = useRef<HTMLDivElement | null>(null);
    const [fontsReady, setFontsReady] = useState(false);
    useEffect(() => { (document as any).fonts?.ready?.then(() => setFontsReady(true)); }, []);
    const layoutKey = JSON.stringify([fontsReady, items, activeConfig, effectiveOutlet, billedByName, invoice.grandTotal]);
    const [layout, setLayout] = useState<{ key: string; rows: number[]; full: number; last: number; spare: number; pages: [number, number][] } | null>(null);
    const measured = layout?.key === layoutKey;
    const pages: [number, number][] = measured ? layout!.pages : [[0, items.length]];

    useLayoutEffect(() => {
        const root = sheetsRef.current;
        if (!measured) {
            const frame = root?.querySelector<HTMLElement>('[data-invoice-frame]');
            const part = (name: string) => frame?.querySelector<HTMLElement>(`[data-part="${name}"]`)?.offsetHeight ?? 0;
            const rows = Array.from(frame?.querySelectorAll<HTMLElement>('tr[data-line]') ?? []).map((r) => r.offsetHeight);
            const room = (frame?.clientHeight ?? 0) - part('header') - (frame?.querySelector<HTMLElement>('.pdf-table thead')?.offsetHeight ?? 0) - 4;
            const full = Math.max(0, room - CONTINUED_STRIP_PX);
            const last = Math.max(0, room - part('footer'));
            setLayout({ key: layoutKey, rows, full, last, spare: 0, pages: paginateRows(rows, full, last) });
            return;
        }
        // Only re-paginate if actual item rows overflow the body container; never collapse below a single row height.
        const over = Math.max(0, ...Array.from(root?.querySelectorAll<HTMLElement>('table.pdf-table') ?? [])
            .map((table) => table.offsetHeight - (table.parentElement?.clientHeight ?? 0)));
        const spare = layout!.spare + over + 1;
        if (over > 2 && layout!.full - spare >= 40 && layout!.last - spare >= 40) {
            setLayout({ ...layout!, spare, pages: paginateRows(layout!.rows, layout!.full - spare, layout!.last - spare) });
        }
    }, [layoutKey, measured, layout]);

    const renderSheet = ([from, to]: [number, number], page: number) => {
        const isLast = page === pages.length - 1;
        return (
            <div key={page} className="invoice-sheet bg-white" style={{ width: '297mm', height: '208mm', padding: '6mm 8mm', boxSizing: 'border-box', overflow: 'hidden', breakAfter: isLast ? 'auto' : 'page', pageBreakAfter: isLast ? 'auto' : 'always' }}>
            <div data-invoice-frame className={`flex flex-col relative bg-white border-[2px] border-gray-900`} style={{ width: '281mm', height: '196mm' }}>
                {/* Horizontal Header: 3 Columns */}
                <div data-part="header" className={`flex flex-shrink-0 border-b-[2px] border-gray-900 items-stretch`}>
                    
                    {/* Col 1: Logo & Company (40% retail, 35% wholesale) */}
                    <div className={`${isWholesale ? 'w-[35%]' : 'w-[40%]'} p-1.5 flex gap-2 items-center border-r-[2px] border-gray-900 bg-gray-50/50`}>
                        {logoUrl && (
                            <div className="flex-shrink-0">
                                <img src={logoUrl} alt={storeName} className="h-10 w-auto max-w-[50px] object-contain" />
                            </div>
                        )}
                        <div className="flex-grow">
                            <h1 className="font-bold text-gray-900 tracking-wide uppercase leading-tight text-[1.05rem]">
                                {storeName}
                            </h1>
                            {headerTagline && (
                                <p className="text-gray-500 font-medium leading-tight text-[0.65rem] mt-0.5">
                                    {headerTagline}
                                </p>
                            )}
                            {hasAddress && (
                                <p className="text-gray-700 leading-tight mt-0.5 text-[0.7rem]">
                                    {addressLine1 && <span>{addressLine1}</span>}
                                    {addressLine1 && addressLine2 && <br/>}
                                    {addressLine2 && <span>{addressLine2}</span>}
                                </p>
                            )}
                            {hasContactOrTaxInfo && (
                                <p className="text-gray-600 leading-tight mt-0.5 text-[0.65rem]">
                                    {phone && <><span className="font-semibold text-gray-800">Ph:</span> {phone}</>}
                                    {phone && gstin && ' • '}
                                    {gstin && <><span className="font-semibold text-gray-800">GSTIN:</span> {gstin}</>}
                                    {hasContactLine && hasDlLine && <br/>}
                                    {hasDlLine && <><span className="font-semibold text-gray-800">DL:</span> {dlString}</>}
                                </p>
                            )}
                        </div>
                    </div>

                    {/* Col 2: Buyer Details (35%) */}
                    <div className="w-[35%] p-1.5 border-r-[2px] border-gray-900 flex flex-col justify-center">
                        <h3 className="font-bold text-gray-800 uppercase border-b border-gray-300 pb-0.5 mb-1 inline-block text-[0.72rem]">
                            {isWholesale ? 'Bill To / Buyer Details' : 'Bill To / Patient Details'}
                        </h3>
                        {isWholesale ? (
                            <>
                                <p className="font-bold text-gray-900 leading-tight truncate text-[0.92rem] uppercase">{customerName}</p>
                                <p className="text-gray-700 leading-tight text-[0.72rem] truncate">{customerAddress}</p>
                                <p className="text-gray-600 leading-tight mt-0.5 text-[0.68rem]">
                                    <span className="font-semibold text-gray-800">GSTIN:</span> {customerGstin}<br/>
                                    {invoice.placeOfSupply && <><span className="font-semibold text-gray-800">Place of Supply:</span> {invoice.placeOfSupply}</>}
                                </p>
                            </>
                        ) : (
                            <div className="flex justify-between items-start">
                                <div className="w-1/2 pr-1">
                                    <p className="text-gray-500 uppercase leading-none text-[0.62rem]">Patient</p>
                                    <p className="font-bold text-gray-900 leading-tight break-words text-[0.92rem] uppercase">{customerName}</p>
                                    <p className="text-gray-700 leading-tight break-words text-[0.72rem]">{customerPhone}</p>
                                </div>
                                <div className="w-1/2 pl-1 border-l border-gray-200">
                                    <p className="text-gray-500 uppercase leading-none text-[0.62rem]">Doctor</p>
                                    <p className="font-bold text-gray-900 leading-tight break-words text-[0.92rem] uppercase">{(invoice as any).doctorName || 'Self'}</p>
                                </div>
                            </div>
                        )}
                    </div>

                    {/* Col 3: Invoice Info */}
                    <div className={`${isWholesale ? 'w-[30%]' : 'w-[25%]'} p-1.5 flex flex-col bg-gray-50/50 justify-center`}>
                        <div className="bg-gray-800 text-white rounded px-2 py-0.5 shadow-sm text-center w-full mb-1.5">
                            <h2 className="font-bold uppercase tracking-wider leading-tight text-[0.85rem]">
                                {isQuotation ? 'QUOTATION' : 'TAX INVOICE'} 
                                <span className="font-normal text-gray-300 text-[0.62rem]">({isWholesale ? 'Wholesale' : 'Retail'})</span>
                            </h2>
                        </div>
                        <div className="flex justify-between items-start w-full gap-2">
                            <div className="flex-grow">
                                <table className="w-full text-right text-[0.72rem]">
                                    <tbody>
                                        <tr><td className="font-semibold text-gray-600 py-0.5">Inv No:</td><td className="font-bold text-gray-900 py-0.5">{invoice.invoiceNo || invoice.quotationNo}</td></tr>
                                        <tr><td className="font-semibold text-gray-600 py-0.5">Date:</td><td className="font-bold text-gray-900 py-0.5">{format(new Date(invoiceDate), 'dd-MMM-yyyy')}</td></tr>
                                        {invoiceTime && <tr><td className="font-semibold text-gray-600 py-0.5">Time:</td><td className="font-bold text-gray-900 py-0.5 whitespace-nowrap">{invoiceTime}</td></tr>}
                                        {isWholesale && invoice.eway_bill_no && <tr><td className="font-semibold text-gray-600 py-0.5">E-Way:</td><td className="font-bold text-gray-900 py-0.5">{invoice.eway_bill_no}</td></tr>}
                                    </tbody>
                                </table>
                            </div>
                            {isWholesale && invoice.qr_code && (
                                <div className="flex items-center justify-center flex-shrink-0 mt-0.5">
                                    <QRCodeSVG value={invoice.qr_code} size={50} />
                                </div>
                            )}
                        </div>
                    </div>
                </div>

                {/* The lines: full-height bold column dividers via background grid so table.offsetHeight stays true to actual rows */}
                <div className="flex-grow flex flex-col bg-white min-h-0 overflow-hidden relative">
                        <table aria-hidden="true" className="w-full h-full table-fixed pointer-events-none absolute inset-0 z-0" style={{ borderCollapse: 'collapse' }}>
                            <tbody>
                                <tr>
                                    {sortedColumns.map((col, idx) => (
                                        <td
                                            key={`bg-${col.id}`}
                                            className={idx === sortedColumns.length - 1 ? 'border-r-0' : 'border-r-[1.5px] border-gray-800'}
                                            style={{ width: col.width }}
                                        />
                                    ))}
                                </tr>
                            </tbody>
                        </table>
                        <table className="w-full text-left pdf-table table-fixed relative z-10" style={{ borderCollapse: 'collapse', fontSize: isWholesale ? '0.78rem' : '0.85rem' }}>
                            <thead>
                                <tr>
                                    {sortedColumns.map((col, idx) => (
                                        <th 
                                            key={col.id} 
                                            className={`py-1 px-1.5 text-[0.72rem] font-bold text-gray-800 uppercase tracking-wide border-b-[2px] border-gray-900 ${col.id === 'batch' ? 'break-words whitespace-normal max-w-[80px]' : ''} ${idx === sortedColumns.length - 1 ? 'border-r-0' : 'border-r-[1.5px] border-gray-800'} ${['mrp', 'ptr', 'pts', 'amount', 'taxable'].includes(col.id) ? 'text-right' : ['sn', 'qty', 'b_qty', 'f_qty', 'disc', 'gst', 'exp', 'hsn'].includes(col.id) ? 'text-center' : 'text-left'}`}
                                            style={{ width: col.width }}
                                        >
                                            {col.label}
                                        </th>
                                    ))}
                                </tr>
                            </thead>
                            <tbody className="align-top">
                                {items.slice(from, to).map((item, i) => { const idx = from + i; return (
                                    <tr key={idx} data-line className="break-inside-avoid">
                                        {sortedColumns.map((col, cIdx) => (
                                            <td 
                                                key={col.id} 
                                                className={`py-1 px-1.5 leading-tight ${col.id === 'batch' ? 'break-words whitespace-normal max-w-[80px]' : ''} ${cIdx === sortedColumns.length - 1 ? 'border-r-0' : 'border-r-[1.5px] border-gray-800'} ${['mrp', 'ptr', 'pts', 'amount', 'taxable'].includes(col.id) ? 'text-right' : ['sn', 'qty', 'b_qty', 'f_qty', 'disc', 'gst', 'exp', 'hsn'].includes(col.id) ? 'text-center' : 'text-left'}`}
                                            >
                                                {renderCell(item, col.id, idx)}
                                            </td>
                                        ))}
                                    </tr>
                                ); })}
                            </tbody>
                        </table>
                </div>

                {!isLast ? (
                <div className="bg-gray-100 border-t-[2px] border-gray-900 text-center py-1 flex-shrink-0 font-bold uppercase text-gray-800 text-[0.65rem]">
                    Page {page + 1} of {pages.length} • continued on the next page
                </div>
                ) : (
                <div data-part="footer" className="flex-shrink-0 relative z-10 bg-white">
                <div className="flex border-t-[2px] border-gray-900 bg-white items-stretch">
                    
                    {/* Left Block (72%) */}
                    <div className="w-[72%] flex flex-col border-r-[2px] border-gray-900">
                        
                        <div className="flex flex-grow items-stretch border-b-[1.5px] border-gray-700">
                            
                            {/* Terms & Bank */}
                            <div className={`${isWholesale ? 'w-[50%]' : 'w-[45%]'} p-1.5 border-r-[1.5px] border-gray-700 flex flex-col justify-between`}>
                                {isWholesale ? (
                                    <>
                                        {bankDetails && (
                                            <div className="flex gap-2 mb-1">
                                                <div className="w-full">
                                                    <h4 className="font-bold text-gray-800 uppercase mb-0.5 text-[0.65rem]">Bank Details</h4>
                                                    <p className="text-gray-700 leading-tight text-[0.62rem] whitespace-pre-wrap">
                                                        {bankDetails}
                                                    </p>
                                                </div>
                                            </div>
                                        )}
                                        {upiId && (
                                            <div className="mt-1 flex items-center gap-1.5">
                                                <div className="w-5 h-5 border border-gray-300 rounded flex items-center justify-center bg-gray-50 flex-shrink-0 shadow-sm">
                                                    <svg xmlns="http://www.w3.org/2000/svg" className="w-3 h-3 text-gray-600" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 4v1m6 11h2m-6 0h-2v4m0-11v3m0 0h.01M12 12h4.01M16 20h4M4 12h4m12 0h.01M5 8h2a1 1 0 001-1V5a1 1 0 00-1-1H5a1 1 0 00-1 1v2a1 1 0 001 1zm14 0h2a1 1 0 001-1V5a1 1 0 00-1-1h-2a1 1 0 00-1 1v2a1 1 0 001 1zM5 20h2a1 1 0 001-1v-2a1 1 0 00-1-1H5a1 1 0 00-1 1v2a1 1 0 001 1z"></path></svg>
                                                </div>
                                                <div>
                                                    <p className="text-gray-500 uppercase leading-none text-[0.55rem]">Pay via UPI</p>
                                                    <p className="font-bold text-gray-900 mt-0.5 text-[0.65rem]">{upiId}</p>
                                                </div>
                                            </div>
                                        )}
                                        {terms && (
                                            <div className="mt-auto pt-1 border-t border-gray-100">
                                                <h4 className="font-bold text-gray-800 uppercase mb-0.5 text-[0.65rem]">Terms & Conditions</h4>
                                                <p className="text-gray-500 text-[0.58rem] leading-[1.2] whitespace-pre-wrap">
                                                    {terms}
                                                </p>
                                            </div>
                                        )}
                                    </>
                                ) : (
                                    <>
                                        {bankDetails && (
                                            <div className="mb-1">
                                                <h4 className="font-bold text-gray-800 uppercase mb-0.5 text-[0.65rem]">Bank Details</h4>
                                                <p className="text-gray-700 leading-tight text-[0.62rem] whitespace-pre-wrap">
                                                    {bankDetails}
                                                </p>
                                            </div>
                                        )}
                                        {terms && (
                                            <div>
                                                <h4 className="font-bold text-gray-800 uppercase mb-0.5 text-[0.65rem]">Terms & Conditions</h4>
                                                <p className="text-gray-700 text-[0.58rem] leading-[1.2] whitespace-pre-wrap">
                                                    {terms}
                                                </p>
                                            </div>
                                        )}
                                        {upiId && (
                                            <div className="mt-1 pt-1.5 border-t border-gray-100 flex items-center gap-1.5">
                                                <div className="w-6 h-6 border border-gray-300 rounded flex items-center justify-center bg-gray-50 flex-shrink-0 shadow-sm">
                                                    <svg xmlns="http://www.w3.org/2000/svg" className="w-3.5 h-3.5 text-gray-600" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 4v1m6 11h2m-6 0h-2v4m0-11v3m0 0h.01M12 12h4.01M16 20h4M4 12h4m12 0h.01M5 8h2a1 1 0 001-1V5a1 1 0 00-1-1H5a1 1 0 00-1 1v2a1 1 0 001 1zm14 0h2a1 1 0 001-1V5a1 1 0 00-1-1h-2a1 1 0 00-1 1v2a1 1 0 001 1zM5 20h2a1 1 0 001-1v-2a1 1 0 00-1-1H5a1 1 0 00-1 1v2a1 1 0 001 1z"></path></svg>
                                                </div>
                                                <div>
                                                    <p className="text-gray-500 uppercase leading-none text-[0.55rem]">Pay via UPI</p>
                                                    <p className="font-bold text-gray-900 mt-0.5 text-[0.65rem]">{upiId}</p>
                                                </div>
                                            </div>
                                        )}
                                    </>
                                )}
                            </div>

                            {/* GST Summary Cards */}
                            <div className={`${isWholesale ? 'w-[50%]' : 'w-[55%]'} p-1.5 bg-gray-50/50 flex flex-col justify-center`}>
                                <h4 className="font-bold text-gray-800 uppercase mb-1 flex justify-between items-end text-[0.65rem]">
                                    <span>GST Breakdown</span>
                                    <span className="text-gray-500 font-normal normal-case text-[0.55rem]">Total Tax: ₹{fmtAmt(totalGst)}</span>
                                </h4>
                                
                                <div className="flex flex-col gap-1">
                                    {Object.entries(taxSummary).filter(([_, vals]) => vals.taxable > 0).map(([rate, vals]) => (
                                        <div key={rate} className="flex justify-between items-center bg-white border border-gray-200 rounded px-1.5 py-1 shadow-sm">
                                            <div className="flex flex-col">
                                                <span className="font-bold text-gray-900 leading-tight text-[0.65rem]">GST {rate}%</span>
                                                <span className="text-gray-500 leading-tight mt-0.5 text-[0.55rem]">Taxable: ₹{fmtAmt(vals.taxable)}</span>
                                            </div>
                                            <div className="flex gap-2 text-center">
                                                {isIgst ? (
                                                <div className="leading-tight"><span className="block text-gray-400 uppercase text-[0.48rem]">IGST</span><span className="font-semibold text-gray-700 text-[0.6rem]">₹{fmtAmt(vals.cgst + vals.sgst)}</span></div>
                                                ) : (
                                                <>
                                                <div className="leading-tight"><span className="block text-gray-400 uppercase text-[0.48rem]">CGST</span><span className="font-semibold text-gray-700 text-[0.6rem]">₹{fmtAmt(vals.cgst)}</span></div>
                                                <div className="leading-tight"><span className="block text-gray-400 uppercase text-[0.48rem]">SGST</span><span className="font-semibold text-gray-700 text-[0.6rem]">₹{fmtAmt(vals.sgst)}</span></div>
                                                </>
                                                )}
                                            </div>
                                            <div className="text-right leading-tight">
                                                <span className="block text-gray-400 uppercase text-[0.48rem]">Tax</span>
                                                <span className="font-bold text-gray-800 text-[0.65rem]">₹{fmtAmt(vals.cgst + vals.sgst)}</span>
                                            </div>
                                        </div>
                                    ))}
                                </div>
                            </div>
                        </div>

                        {/* Amount in Words */}
                        <div className="p-1.5 flex items-center bg-white h-[7mm]">
                            <span className="text-gray-500 uppercase mr-1.5 text-[0.6rem]">Amount in Words:</span>
                            <span className="font-bold text-gray-900 uppercase text-[0.68rem]">{amountInWords(invoice.grandTotal)}</span>
                        </div>
                    </div>

                    {/* Right Block: Totals & Signature (28%) */}
                    <div className="w-[28%] flex flex-col bg-white">
                        
                        <div className="bg-gray-100 flex flex-col border-b-[1.5px] border-gray-700">
                            <div className="p-1.5 space-y-1" data-testid="invoice-totals">
                                {isWholesale ? (
                                <>
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>Taxable Amount</span>
                                    <span className="font-semibold text-gray-900">₹{fmtAmt(totalTaxable)}</span>
                                </div>
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>GST</span>
                                    <span className="font-semibold text-gray-900">+₹{fmtAmt(totalGst)}</span>
                                </div>
                                </>
                                ) : (
                                <>
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>{atMrp ? 'MRP Total' : 'Subtotal'} ({items.length} Items, {totalQty} Qty)</span>
                                    <span className="font-semibold text-gray-900">₹{fmtAmt(beforeDiscount)}</span>
                                </div>
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>Discount Savings</span>
                                    <span className="font-bold">-₹{fmtAmt(discountAmt)}</span>
                                </div>
                                </>
                                )}
                                {isWholesale && unlistedDiscount > 0 && (
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>Bill Discount</span>
                                    <span className="font-bold">-₹{fmtAmt(unlistedDiscount)}</span>
                                </div>
                                )}
                                {adjustment > 0 && (
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>Adjustment</span>
                                    <span className="font-semibold text-gray-900">{signed(adjustment)}</span>
                                </div>
                                )}
                                {Math.abs(roundOff) >= 0.005 && (
                                <div className="flex justify-between items-center text-gray-600 text-[0.68rem]">
                                    <span>Round Off</span>
                                    <span className="font-semibold text-gray-900">{signed(roundOff)}</span>
                                </div>
                                )}
                            </div>
                            <div className="bg-gray-800 text-white px-2 py-1 flex justify-between items-center shadow-inner">
                                <span className="font-bold uppercase tracking-wide text-[0.72rem]">Grand Total</span>
                                <span className="font-bold text-[1rem]">₹{fmtAmt(invoice.grandTotal)}</span>
                            </div>
                        </div>

                        {/* Signature Area */}
                        <div className="flex-grow flex flex-col items-center justify-end p-1.5 relative min-h-[14mm]">
                            <div className="font-bold text-gray-800 text-center absolute top-1.5 w-full leading-tight text-[0.62rem]">For {storeName}</div>
                            <div className="w-4/5 border-t border-gray-400 mt-6 pt-0.5 flex flex-col items-center">
                                <span className="text-gray-500 uppercase tracking-wide font-medium text-[0.45rem]">Billed By</span>
                                <span className="font-bold text-gray-800 uppercase text-[0.55rem] break-words w-full text-center">
                                    {billedByName}
                                </span>
                            </div>
                        </div>

                    </div>
                </div>
                
                {/* Bottom Brand Strip */}
                <div className="bg-gray-800 text-white text-center py-0.5 uppercase font-semibold text-[0.6rem] tracking-[0.1em]">
                    {bottomFooterMessage}{pages.length > 1 && ` • Page ${page + 1} of ${pages.length}`}
                </div>
                </div>
                )}

            </div>
            </div>
        );
    };

    return (
        <div ref={(node) => { sheetsRef.current = node; if (typeof ref === 'function') ref(node); else if (ref) (ref as React.MutableRefObject<HTMLDivElement | null>).current = node; }}
            className="invoice-sheets mx-auto bg-white font-sans" style={{ width: '297mm', fontFamily: 'Inter, Arial, RupeeFallback, sans-serif' }}>
            {pages.map(renderSheet)}
        </div>
    );
});
ManavataA4Invoice.displayName = 'ManavataA4Invoice';
