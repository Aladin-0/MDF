'use client';

import { useState, useMemo, useEffect } from 'react';
import { useBillingStore } from '@/store/billingStore';
import { useShallow } from 'zustand/react/shallow';
import { useMagicSubmit } from '@/hooks/useMagicSubmit';
import { useAuthStore } from '@/store/authStore';
import { isInterstate as isInterstateBill } from '@/lib/gstState';
import { cn } from '@/lib/utils';
import { calculateTotalMargin } from '@/lib/billingMarginUtils';
import { canViewBillingMargins } from '@/lib/access';
import { useCheckout } from '@/hooks/useCheckout';
import { RevisionReasonModal } from './RevisionReasonModal';
import { BillDiscountShortfall } from './BillDiscountShortfall';
import { TrendingUp, Truck, AlertTriangle } from 'lucide-react';
import { billDiscountPctOf } from '@/lib/billDiscount';

export function BottomCheckoutBar() {
    const {
        drafts,
        activeDraftId,
        getDraftTotals,
        setDraftDocumentMode,
        setRevisionContext,
        showMarginInfo,
        activeStaff,
        landingCostIncludeGst,
    } = useBillingStore(
        useShallow((s) => ({
            drafts: s.drafts,
            activeDraftId: s.activeDraftId,
            getDraftTotals: s.getDraftTotals,
            setDraftDocumentMode: s.setDraftDocumentMode,
            setRevisionContext: s.setRevisionContext,
            showMarginInfo: s.showMarginInfo,
            activeStaff: s.activeStaff,
            landingCostIncludeGst: s.landingCostIncludeGst,
        })),
    );

    const isCashier = !canViewBillingMargins(activeStaff?.role);
    const canViewMargins = !isCashier && showMarginInfo;
    const { outlet } = useAuthStore();

    const draft = activeDraftId ? drafts[activeDraftId] : null;
    const isQuotation = draft?.documentMode === 'quotation';
    const paymentMethod = draft?.payment?.method || 'cash';
    const splitBreakdown = draft?.payment?.splitBreakdown || { cash: 0, upi: 0, card: 0, credit: 0 };

    const [pctDraft, setPctDraft] = useState<string>('');
    const [amtDraft, setAmtDraft] = useState<string>('');
    const [pctFocused, setPctFocused] = useState(false);
    const [amtFocused, setAmtFocused] = useState(false);

    const {
        handleCheckout,
        executeCheckout,
        canCheckout,
        checkoutError,
        reasonModalOpen,
        setReasonModalOpen,
        isLoading,
        isScheduleHValid,
        isCreditInvalid,
        splitTotal,
        isSplitInvalid,
        isSplitCreditInvalid,
        isLossSale,
        isGlobalLoss,
    } = useCheckout();

    useEffect(() => {
        if (draft?.saleType === 'WHOLESALE' && draft?.payment?.method !== 'credit') {
            const currentBreakdown = draft?.payment?.splitBreakdown || { cash: 0, upi: 0, card: 0, credit: 0 };
            useBillingStore.getState().setPayment({ method: 'credit', splitBreakdown: currentBreakdown });
        }
    }, [draft?.saleType]);

    useMagicSubmit(null, () => {
        if (canCheckout) {
            handleCheckout();
        }
    });

    const totals = activeDraftId ? getDraftTotals(activeDraftId) : null;

    const marginData = useMemo(() => {
        if (!draft || !totals) return null;
        return calculateTotalMargin(
            draft.cart,
            totals.grandTotal,
            totals.extraDiscountAmount,
            billDiscountPctOf(draft),
            draft.saleType || 'RETAIL',
            landingCostIncludeGst,
        );
    }, [draft, totals?.grandTotal, totals?.extraDiscountAmount, landingCostIncludeGst]);

    if (!activeDraftId || !draft || !totals) return null;

    const cart = draft.cart;
    const extraDiscountPct = billDiscountPctOf(draft);
    const typedRupees = draft.extraDiscountRupees || 0;
    const pctText = extraDiscountPct === 0 ? '' : String(parseFloat(extraDiscountPct.toFixed(2)));
    const amtText = typedRupees ? typedRupees.toFixed(2) : (totals.extraDiscountAmount === 0 ? '' : totals.extraDiscountAmount.toFixed(2));
    const isInterstate = isInterstateBill(outlet, draft.customer, draft.customerLedger);

    const setPaymentMethod = (mode: 'cash' | 'upi' | 'card' | 'credit' | 'split') => {
        const currentBreakdown = draft?.payment?.splitBreakdown || { cash: 0, upi: 0, card: 0, credit: 0 };
        const isCurrentEmpty = !currentBreakdown.cash && !currentBreakdown.upi && !currentBreakdown.card && !currentBreakdown.credit;
        useBillingStore.getState().setPayment({
            method: mode,
            splitBreakdown: mode === 'split' && isCurrentEmpty
                ? { cash: totals.grandTotal, upi: 0, card: 0, credit: 0 }
                : currentBreakdown,
        });
    };

    const updateSplitTender = (tender: 'cash' | 'upi' | 'card' | 'credit', value: number) => {
        const current = draft?.payment?.splitBreakdown || { cash: 0, upi: 0, card: 0, credit: 0 };
        useBillingStore.getState().setPayment({
            method: 'split',
            splitBreakdown: {
                ...current,
                [tender]: Number(value) || 0,
            },
        });
    };

    const commitPct = (raw: string) => {
        useBillingStore.getState().setExtraDiscountPct(Number(Math.min(100, Math.max(0, parseFloat(raw) || 0)).toFixed(2)));
    };

    const commitAmt = (raw: string) => {
        useBillingStore.getState().setExtraDiscountRupees(Math.max(0, parseFloat(raw) || 0));
    };

    const totalStrips = cart.reduce((s, i) => s + i.qtyStrips, 0);
    const totalLoose = cart.reduce((s, i) => s + i.qtyLoose, 0);
    const qtyLabel =
        totalStrips > 0 || totalLoose > 0
            ? `${totalStrips > 0 ? `${totalStrips} S` : ''}${totalStrips > 0 && totalLoose > 0 ? ' ' : ''}${totalLoose > 0 ? `${totalLoose} L` : ''}`
            : `${cart.reduce((s, i) => s + (i.totalQty || i.qtyStrips), 0)} Qty`;

    const hasWarning =
        !!checkoutError ||
        isLossSale ||
        isGlobalLoss ||
        (cart.length > 0 && !isScheduleHValid) ||
        (cart.length > 0 && isCreditInvalid) ||
        (paymentMethod === 'split' && (isSplitInvalid || isSplitCreditInvalid));

    return (
        <div className="shrink-0 bg-white border-t border-slate-300 shadow-[0_-2px_10px_rgba(15,23,42,0.06)] z-20">
            {/* Row 1: Light Tax, Discount & Margin Summary Strip */}
            <div className="bg-slate-100/90 border-b border-slate-200 px-3 lg:px-4 py-1.5 flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-xs">
                {/* Left: Items, Item Disc, Editable Bill Disc */}
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-semibold text-slate-700" data-testid="cart-summary-items">
                        {totals.itemCount} Items · {qtyLabel}
                    </span>
                    <span className="text-slate-300 hidden sm:inline">|</span>
                    <span className="font-medium text-emerald-700">
                        Item Disc: -₹{totals.discountAmount.toFixed(2)}
                    </span>
                    <span className="text-slate-300 hidden sm:inline">|</span>
                    <div className="flex items-center gap-1.5 text-blue-700 font-medium">
                        <span>Bill Disc:</span>
                        <div className="relative flex items-center">
                            <input
                                inputMode="decimal"
                                placeholder="0"
                                aria-label="Bill discount percentage"
                                value={pctFocused ? pctDraft : pctText}
                                className="w-12 h-6 text-center text-xs border border-blue-200 rounded px-1 pr-3 text-blue-700 bg-white focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-300 [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                                onFocus={(e) => {
                                    setPctFocused(true);
                                    setPctDraft(pctText);
                                    e.target.select();
                                }}
                                onChange={(e) => {
                                    setPctDraft(e.target.value);
                                    commitPct(e.target.value);
                                }}
                                onBlur={() => setPctFocused(false)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                                    if (e.key === 'Escape') {
                                        setPctDraft('');
                                        setPctFocused(false);
                                    }
                                }}
                            />
                            <span className="absolute right-1 text-[9px] text-blue-400 pointer-events-none select-none">%</span>
                        </div>
                        <div className="relative flex items-center">
                            <span className="absolute left-1.5 text-[9px] text-blue-400 pointer-events-none select-none">₹</span>
                            <input
                                inputMode="decimal"
                                placeholder="0.00"
                                aria-label="Bill discount amount"
                                value={amtFocused ? amtDraft : amtText}
                                className="w-16 h-6 text-center text-xs border border-blue-200 rounded px-1 pl-3.5 text-blue-700 bg-white focus:outline-none focus:border-blue-400 focus:ring-1 focus:ring-blue-300 [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                                onFocus={(e) => {
                                    setAmtFocused(true);
                                    setAmtDraft(amtText);
                                    e.target.select();
                                }}
                                onChange={(e) => {
                                    setAmtDraft(e.target.value);
                                    commitAmt(e.target.value);
                                }}
                                onBlur={() => setAmtFocused(false)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                                    if (e.key === 'Escape') {
                                        setAmtDraft('');
                                        setAmtFocused(false);
                                    }
                                }}
                            />
                        </div>
                    </div>
                </div>

                {/* Right: Taxable, GST, Round Off, Optional Margin */}
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-600 font-medium tabular-nums">
                    <span>Taxable: <strong className="text-slate-800">₹{(totals.taxableAmount ?? 0).toFixed(2)}</strong></span>
                    {isInterstate ? (
                        <span>IGST: <strong className="text-slate-800">₹{((totals.cgst ?? 0) + (totals.sgst ?? 0)).toFixed(2)}</strong></span>
                    ) : (
                        <>
                            <span>CGST: <strong className="text-slate-800">₹{(totals.cgst ?? 0).toFixed(2)}</strong></span>
                            <span>SGST: <strong className="text-slate-800">₹{(totals.sgst ?? 0).toFixed(2)}</strong></span>
                        </>
                    )}
                    <span>
                        Round Off:{' '}
                        <strong className="text-slate-800">
                            {(totals.roundOff ?? 0) > 0
                                ? `+₹${(totals.roundOff ?? 0).toFixed(2)}`
                                : (totals.roundOff ?? 0) < 0
                                ? `-₹${Math.abs(totals.roundOff ?? 0).toFixed(2)}`
                                : '₹0.00'}
                        </strong>
                    </span>
                    {canViewMargins && marginData && cart.length > 0 && (
                        <>
                            <span className="text-slate-300">|</span>
                            <span className="inline-flex items-center gap-1 text-sky-700">
                                <Truck className="w-3 h-3" />
                                Cost: <strong>₹{marginData.totalLandingCost.toFixed(2)}</strong>
                            </span>
                            <span className={cn('inline-flex items-center gap-1 font-bold', marginData.totalProfit >= 0 ? 'text-emerald-700' : 'text-rose-600')}>
                                <TrendingUp className="w-3 h-3" />
                                {marginData.totalProfit >= 0 ? '+' : ''}₹{marginData.totalProfit.toFixed(2)} ({marginData.profitMarginPct.toFixed(1)}%)
                            </span>
                        </>
                    )}
                </div>
            </div>

            {/* Optional Shortfall / Split Breakdown / Validation Strip */}
            {((totals.extraDiscountShortfall ?? 0) > 0 || (paymentMethod === 'split' && !isQuotation) || hasWarning) && (
                <div className="px-3 lg:px-4 py-1.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                    <BillDiscountShortfall totals={totals} />

                    {paymentMethod === 'split' && !isQuotation && (
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                            <span className="font-semibold text-slate-700">Split:</span>
                            {(['cash', 'upi', 'card', 'credit'] as const).map((tender) => (
                                <div key={tender} className="flex items-center gap-1 bg-white border border-slate-200 rounded px-1.5 py-0.5">
                                    <span className="text-[11px] font-semibold text-slate-500 capitalize">{tender}</span>
                                    <span className="text-[10px] text-slate-400">₹</span>
                                    <input
                                        type="number"
                                        step="0.01"
                                        min="0"
                                        value={splitBreakdown[tender] !== undefined && splitBreakdown[tender] !== 0 ? splitBreakdown[tender] : ''}
                                        onChange={(e) => updateSplitTender(tender, parseFloat(e.target.value) || 0)}
                                        placeholder="0"
                                        className="w-16 text-xs font-mono text-slate-800 focus:outline-none [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                                    />
                                    <button
                                        type="button"
                                        tabIndex={-1}
                                        onClick={() => updateSplitTender(tender, Math.max(0, totals.grandTotal - (splitTotal - (splitBreakdown[tender] || 0))))}
                                        className="text-[10px] font-bold text-blue-600 hover:underline"
                                    >
                                        Fill
                                    </button>
                                </div>
                            ))}
                            <span
                                className={cn(
                                    'font-mono text-[11px] font-bold',
                                    Math.abs(splitTotal - totals.grandTotal) < 0.01 ? 'text-emerald-600' : 'text-amber-600',
                                )}
                            >
                                ₹{splitTotal.toFixed(2)} / ₹{totals.grandTotal.toFixed(2)}
                            </span>
                        </div>
                    )}

                    {hasWarning && (
                        <div className="flex items-center gap-2 text-xs font-bold text-red-600 ml-auto" data-testid={isLossSale || isGlobalLoss ? 'loss-sale-lock-banner' : undefined}>
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                            <span>
                                {checkoutError ||
                                    ((isLossSale || isGlobalLoss) &&
                                        `Checkout Locked: selling below ${draft.saleType === 'WHOLESALE' ? 'purchase rate' : 'landing cost'}.`) ||
                                    (!isScheduleHValid && 'Missing Schedule H details') ||
                                    (isCreditInvalid && 'Customer is required for credit bills') ||
                                    (isSplitInvalid && `Split total (₹${splitTotal.toFixed(2)}) must equal ₹${totals.grandTotal.toFixed(2)}`) ||
                                    (isSplitCreditInvalid && 'Customer is required for credit tender in split payment')}
                            </span>
                        </div>
                    )}
                </div>
            )}

            {/* Row 2: Clean White Payment Mode + Net Payable + Collect Payment Anchor */}
            <div className="px-3 lg:px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 bg-white">
                {/* Left: Payment Mode Pills (or Convert to Invoice in Quotation) */}
                {!isQuotation ? (
                    <div
                        className="flex flex-col gap-1"
                        onKeyDown={(e) => {
                            if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                                e.preventDefault();
                                e.stopPropagation();
                                const buttons = Array.from(e.currentTarget.querySelectorAll('button[data-payment-mode]')) as HTMLButtonElement[];
                                const currentIndex = buttons.indexOf(document.activeElement as HTMLButtonElement);
                                if (currentIndex !== -1) {
                                    const nextIndex =
                                        e.key === 'ArrowRight'
                                            ? (currentIndex + 1) % buttons.length
                                            : (currentIndex - 1 + buttons.length) % buttons.length;
                                    buttons[nextIndex].focus();
                                }
                            }
                        }}
                    >
                        <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Payment Mode</span>
                        <div className="flex items-center gap-1.5">
                            {(['cash', 'upi', 'card', 'credit', 'split'] as const).map((mode) => (
                                <button
                                    key={mode}
                                    type="button"
                                    data-payment-mode="true"
                                    onClick={() => setPaymentMethod(mode)}
                                    onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === ' ') {
                                            e.preventDefault();
                                            e.stopPropagation();
                                            setPaymentMethod(mode);
                                        }
                                    }}
                                    className={cn(
                                        'px-3.5 h-9 rounded-md text-xs font-bold border transition-colors uppercase tracking-wide',
                                        paymentMethod === mode
                                            ? 'bg-blue-600 border-blue-600 text-white shadow-sm'
                                            : 'bg-slate-100 border-slate-300 text-slate-700 hover:bg-slate-200/70 hover:border-slate-400',
                                    )}
                                >
                                    {mode === 'upi' ? 'UPI' : mode}
                                </button>
                            ))}
                        </div>
                    </div>
                ) : (
                    <div className="flex items-center gap-2">
                        {draft.quotationId && (
                            <button
                                type="button"
                                onClick={() => setDraftDocumentMode(activeDraftId, 'invoice')}
                                className="px-4 h-9 border border-blue-500 text-blue-600 hover:bg-blue-50 font-bold text-xs rounded-md transition-colors"
                            >
                                CONVERT TO INVOICE
                            </button>
                        )}
                        <span className="text-xs font-medium text-slate-500">Quotation mode — no payment collected</span>
                    </div>
                )}

                {/* Right: Net Payable + Primary CTA */}
                <div className="flex items-center gap-4 ml-auto">
                    <div className="text-right">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 leading-none mb-0.5">
                            Net Payable
                        </div>
                        <div className="text-2xl font-black tracking-tight text-slate-900 tabular-nums leading-none" data-testid="grand-total-amount">
                            ₹ {totals.grandTotal.toFixed(2)}
                        </div>
                    </div>

                    <button
                        type="button"
                        data-testid="checkout-button"
                        onClick={handleCheckout}
                        disabled={!canCheckout}
                        className="h-11 px-5 rounded-lg bg-slate-900 hover:bg-slate-800 active:bg-slate-950 disabled:bg-slate-200 disabled:text-slate-400 text-white font-bold text-sm tracking-wide shadow-sm transition-colors flex items-center gap-2"
                    >
                        {isLoading ? (
                            'Processing...'
                        ) : isQuotation ? (
                            'SAVE QUOTATION'
                        ) : paymentMethod === 'credit' ? (
                            <>
                                <span>SAVE ON CREDIT</span>
                                <span className="text-[11px] font-normal text-slate-300 border border-slate-600 px-1.5 py-0.5 rounded bg-slate-800">
                                    Ctrl + Enter
                                </span>
                            </>
                        ) : (
                            <>
                                <span>COLLECT PAYMENT</span>
                                <span className="text-[11px] font-normal text-slate-300 border border-slate-600 px-1.5 py-0.5 rounded bg-slate-800">
                                    Ctrl + Enter
                                </span>
                            </>
                        )}
                    </button>
                </div>
            </div>

            <RevisionReasonModal
                open={reasonModalOpen}
                onOpenChange={setReasonModalOpen}
                onSubmit={async (code, text) => {
                    setRevisionContext(draft?.revisionAction || null, code, text);
                    setReasonModalOpen(false);
                    executeCheckout();
                }}
            />
        </div>
    );
}
