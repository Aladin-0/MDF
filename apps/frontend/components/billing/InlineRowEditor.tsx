'use client';

import { useState, useEffect, useRef, useMemo } from 'react';
import { CartItem, Batch, ProductSearchResult } from '@/types';
import { Input } from '@/components/ui/input';
import { useToast } from '@/hooks/use-toast';
import { getExpiryStatus } from '@/utils/expiry';
import { useQuery } from '@tanstack/react-query';
import { productsApi } from '@/lib/apiClient';
import { useOutletId } from '@/hooks/useOutletId';
import { format } from 'date-fns';
import { cn } from '@/lib/utils';
import { Check, X, Trash2, Loader2, AlertTriangle } from 'lucide-react';
import { calculateRowTotals } from '@/lib/cartUtils';
import { floorsOf } from '@/lib/billingMarginUtils';
import { useBillingStore } from '@/store/billingStore';
import { useShallow } from 'zustand/react/shallow';
import { allowsLoose } from '@/lib/packRules';
import { batchRemainingStock, reservedBatchUnitsMap } from '@/lib/cartLine';

interface InlineRowEditorProps {
    item: CartItem;
    saleType?: 'RETAIL' | 'WHOLESALE';
    onSave: (oldBatchId: string, newItem: CartItem) => void;
    onCancel: () => void;
    onRemove: () => void;
    /** Show the Est. Cost / Margin footer. Only for roles that may see margins (canViewBillingMargins); hidden by default so it can never leak. */
    showMargin?: boolean;
}

export function InlineRowEditor({ item, saleType = 'RETAIL', onSave, onCancel, onRemove, showMargin = false }: InlineRowEditorProps) {
    const outletId = useOutletId();
    const { landingCostIncludeGst, drafts, activeDraftId } = useBillingStore(
        useShallow((s) => ({
            landingCostIncludeGst: s.landingCostIncludeGst,
            drafts: s.drafts,
            activeDraftId: s.activeDraftId,
        })),
    );
    const reservedByBatch = useMemo(
        () => reservedBatchUnitsMap(drafts, { draftId: activeDraftId, batchId: item.batchId }),
        [drafts, activeDraftId, item.batchId],
    );

    const [qtyStrips, setQtyStrips] = useState(item.qtyStrips.toString());
    const [qtyLoose, setQtyLoose] = useState(item.qtyLoose.toString());
    const [discountType, setDiscountType] = useState<'percentage' | 'amount'>(item.discountType || 'percentage');
    const [discountValue, setDiscountValue] = useState(
        item.discountType === 'amount' 
            ? (item.discountAmount?.toString() || '0')
            : (item.discountPct?.toString() || '0')
    );
    const [freeQtyStrips, setFreeQtyStrips] = useState(item.freeQtyStrips?.toString() || '0');
    const [freeQtyLoose, setFreeQtyLoose] = useState(item.freeQtyLoose?.toString() || '0');
    
    const [selectedBatchId, setSelectedBatchId] = useState(item.batchId);

    const isSameBatch = selectedBatchId === item.batchId;
    const historicalBaseRate = isSameBatch ? (item.saleRate || item.mrp) : undefined;
    const [customPtr, setCustomPtr] = useState(item.ptr?.toString() || historicalBaseRate?.toString() || '');
    const [customPts, setCustomPts] = useState(item.pts?.toString() || historicalBaseRate?.toString() || '');
    const qtyInputRef = useRef<HTMLInputElement>(null);

    // Fetch the product details to get all available batches
    const { data: searchResults, isFetching } = useQuery({
        queryKey: ['product', 'search', item.name, outletId],
        queryFn: () => {
            if (!outletId) return Promise.resolve([]);
            // Searching by name usually brings it up as the first result
            return productsApi.search(item.name, outletId, 'billing');
        },
        enabled: !!outletId,
    });

    const productInfo: ProductSearchResult | undefined = searchResults?.find((p: ProductSearchResult) => p.id === item.productId);
    
    // We can fall back to a mock batch if the API hasn't returned yet, or if it returned an empty array, so the UI doesn't crash
    const rawBatches: Batch[] = (productInfo?.batches?.length ? productInfo.batches : null) || [
        {
            id: item.batchId,
            outletId: '',
            outletProductId: '',
            batchNo: item.batchNo,
            expiryDate: item.expiryDate,
            mrp: item.mrp,
            purchaseRate: item.purchaseRate || 0,
            landingRate: item.landingRate ?? item.purchaseRate ?? 0,
            ...floorsOf(item),               // the stand-in batch keeps the line's cost floors
            saleRate: item.rate,
            qtyStrips: 0,
            qtyLoose: 0,
            packSize: item.packSize || 1,
            packUnit: item.packUnit || 'units',
            packType: 'Strip',
            isActive: true,
            createdAt: new Date().toISOString()
        }
    ];
    const availableBatches: Batch[] = useMemo(
        () => rawBatches.map((b) => {
            const rem = batchRemainingStock(b, reservedByBatch[b.id] || 0);
            return { ...b, qtyStrips: rem.qtyStrips, qtyLoose: rem.qtyLoose };
        }),
        // eslint-disable-next-line react-hooks/exhaustive-deps
        [productInfo, reservedByBatch, item.batchId],
    );

    const currentBatch = availableBatches.find(b => b.id === selectedBatchId) || availableBatches[0];

    // Focus input on mount
    useEffect(() => {
        qtyInputRef.current?.focus();
        qtyInputRef.current?.select();
    }, []);

    useEffect(() => {
        if (selectedBatchId !== item.batchId) {
            setCustomPtr(saleType === 'WHOLESALE' ? (currentBatch.ptr || currentBatch.mrp).toString() : currentBatch.mrp.toString());
            setCustomPts(saleType === 'WHOLESALE' ? (currentBatch.pts || currentBatch.mrp).toString() : currentBatch.mrp.toString());
        }
    }, [selectedBatchId, currentBatch.mrp, currentBatch.pts, currentBatch.ptr, item.batchId, saleType]);
    
    const canonicalPackType = currentBatch?.packType || productInfo?.packType || item.packType || '';
    // the server's answer (allowsLoose), not a local guess: a Loose entry it would refuse must not be offered
    const hasLoose = allowsLoose(currentBatch);
    const effectiveQtyLoose = hasLoose ? qtyLoose : '0';
    const effectiveFreeLoose = hasLoose ? freeQtyLoose : '0';

    const currentBaseRate = saleType === 'WHOLESALE' ? (parseFloat(customPts) || parseFloat(customPtr) || currentBatch.pts || currentBatch.ptr || currentBatch.mrp) : (historicalBaseRate ?? currentBatch.mrp);

    const {
        tQtyFractional, tQtyLoose, rate, sellAmount, dPct, dAmount,
        marginPct, isLowMargin, isNegativeMargin, exceedsStock,
        isDiscountInvalid, isQtyZero, isValid, taxableAmount, gstAmount,
        totalCost, marginAmount
    } = calculateRowTotals(
        currentBatch,
        qtyStrips,
        effectiveQtyLoose,
        discountType,
        discountValue,
        item.gstRate,
        currentBaseRate,
        saleType,
        landingCostIncludeGst
    );

    const commitSave = () => {
        if (!isValid) {
            // FIX: Prevent silent "Enter" failures by telling the cashier exactly what's wrong
            if (isNegativeMargin) alert("Cannot Save: Loss-making sale prevented.");
            else if (isQtyZero) alert("Cannot Save: Quantity must be greater than 0.");
            else if (isDiscountInvalid) alert("Cannot Save: Invalid discount.");
            return;
        }
        
        const currentBatch = availableBatches.find(b => b.id === selectedBatchId);
        if (!currentBatch) return;

        onSave(item.batchId, {
            ...item,
            batchId: currentBatch.id,
            batchNo: currentBatch.batchNo,
            expiryDate: currentBatch.expiryDate,
            qtyStrips: parseInt(qtyStrips) || 0,
            qtyLoose: hasLoose ? (parseInt(qtyLoose) || 0) : 0,
            freeQtyStrips: parseInt(freeQtyStrips) || 0,
            freeQtyLoose: hasLoose ? (parseInt(freeQtyLoose) || 0) : 0,
            totalQty: tQtyFractional,
            discountPct: dPct,
            discountType: discountType,
            discountAmount: discountType === 'amount' ? dAmount : undefined,
            rate: rate,
            totalAmount: sellAmount,
            mrp: currentBatch.mrp,
            saleRate: currentBaseRate,
            purchaseRate: currentBatch.purchaseRate,
            landingRate: currentBatch.landingRate ?? currentBatch.purchaseRate,
            ...floorsOf(currentBatch),       // a different batch has different cost floors
            packSize: currentBatch.packSize,
            packUnit: currentBatch.packUnit,
            taxableAmount,
            gstAmount,
            ptr: saleType === 'WHOLESALE' ? (parseFloat(customPtr) || undefined) : undefined,
            pts: saleType === 'WHOLESALE' ? (parseFloat(customPts) || undefined) : undefined
        });
    };

    const handleKeyDown = (e: React.KeyboardEvent) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            commitSave();
        } else if (e.key === 'Escape') {
            e.preventDefault();
            onCancel();
        }
    };
    const expiryStatus = getExpiryStatus(item.expiryDate);
    let statusBorder = '';
    if (expiryStatus === 'expired') {
        statusBorder = 'border-l-[6px] border-l-red-500';
    } else if (expiryStatus === 'expiring_soon') {
        statusBorder = 'border-l-[6px] border-l-amber-500';
    } else if (expiryStatus === 'near_expiry') {
        statusBorder = 'border-l-[6px] border-l-yellow-500';
    } else if (expiryStatus === 'good') {
        statusBorder = 'border-l-[6px] border-l-emerald-500';
    } else {
        statusBorder = 'border-l-[6px] border-l-transparent';
    }

    return (
        <tr data-cart-row="0" className="bg-blue-50/80 border-y-2 border-blue-400 shadow-[inset_0_2px_8px_rgba(0,0,0,0.05)] relative z-20">
            <td colSpan={saleType === 'WHOLESALE' ? 12 : 9} className={`p-0 relative ${statusBorder}`}>
                <div className="flex flex-col p-3 md:p-4 gap-4">
                    {/* Header Row */}
                    <div className="flex justify-between items-start border-b border-blue-200 pb-3">
                        <div>
                            <h3 className="font-bold text-lg text-slate-800 flex items-center gap-2">
                                {item.name}
                                {isFetching && <Loader2 className="w-4 h-4 text-blue-500 animate-spin" />}
                            </h3>
                            <p className="text-xs text-slate-500 font-medium">
                                {item.composition} • 1 Strip = {currentBatch.packSize} {currentBatch.packUnit}
                            </p>
                        </div>
                    </div>

                    <div className="flex flex-col md:flex-row gap-4 md:gap-6">
                        {/* Left Column: Batches */}
                        <div className="w-full md:w-[45%] border-b md:border-b-0 md:border-r border-blue-200 pb-4 md:pb-0 pr-0 md:pr-6">
                            <label className="text-[10px] font-bold text-slate-500 uppercase tracking-wider block mb-2">Select Batch</label>
                            <div className="flex flex-col gap-2 max-h-[160px] overflow-y-auto pr-1 custom-scrollbar">
                                {availableBatches.map(batch => {
                                    const isSelected = batch.id === selectedBatchId;
                                    const batchExpiryStatus = getExpiryStatus(batch.expiryDate);
                                    const isExpired = batchExpiryStatus === 'expired';
                                    return (
                                        <div 
                                            key={batch.id}
                                            onPointerDown={(e) => {
                                                if (!isExpired) {
                                                    e.preventDefault();
                                                    setSelectedBatchId(batch.id);
                                                }
                                            }}
                                            onClick={() => !isExpired && setSelectedBatchId(batch.id)}
                                            className={cn(
                                                "p-2 rounded border flex flex-col cursor-pointer transition-all select-none",
                                                isSelected ? "border-blue-500 bg-blue-100 ring-1 ring-blue-500" : "border-slate-200 bg-white hover:border-blue-300 active:bg-blue-50",
                                                isExpired ? "opacity-50 cursor-not-allowed bg-slate-50" : ""
                                            )}
                                        >
                                            <div className="flex justify-between items-center mb-1">
                                                <span className="font-mono font-bold text-slate-800 text-sm">{batch.batchNo}</span>
                                                <span className={cn("text-xs font-bold flex items-center gap-1", isExpired ? "text-red-500" : "text-slate-600")}>
                                                    Exp: {batch.expiryDate ? (typeof batch.expiryDate === 'string' && batch.expiryDate.includes('-') && batch.expiryDate.length > 7 && !isNaN(new Date(batch.expiryDate).getTime()) ? format(new Date(batch.expiryDate), 'MM/yy') : String(batch.expiryDate)) : '—'}
                                                    {batchExpiryStatus === 'expired' && (
                                                        <span className="inline-flex items-center px-1 py-0.5 rounded text-[8px] font-bold uppercase bg-red-100 text-red-700">Expired</span>
                                                    )}
                                                    {batchExpiryStatus === 'expiring_soon' && (
                                                        <span className="inline-flex items-center px-1 py-0.5 rounded text-[8px] font-bold uppercase bg-amber-100 text-amber-700">Exp Soon</span>
                                                    )}
                                                </span>
                                            </div>
                                            <div className="mt-2 pt-2 border-t border-slate-100 flex items-center gap-1.5 flex-wrap">
                                                {(() => {
                                                    const typedUnits = isSelected
                                                        ? ((parseInt(qtyStrips) || 0) + (parseInt(freeQtyStrips) || 0)) * (batch.packSize || 1) +
                                                          (parseInt(effectiveQtyLoose) || 0) +
                                                          (parseInt(effectiveFreeLoose) || 0)
                                                        : 0;
                                                    const rem = batchRemainingStock(batch, typedUnits);
                                                    return (
                                                        <>
                                                            <span className={cn(
                                                                "px-2 py-1 rounded text-[10px] font-bold tracking-wider uppercase",
                                                                rem.remainingUnits > 0 ? "bg-blue-100 text-blue-700" : "bg-red-100 text-red-700"
                                                            )}>
                                                                {hasLoose && rem.qtyLoose > 0
                                                                    ? `${rem.qtyStrips} Str + ${rem.qtyLoose} Ls left`
                                                                    : `${rem.qtyStrips} ${batch.packUnit} left`}
                                                            </span>
                                                            {isSelected && typedUnits > 0 && (
                                                                <span className="text-[10px] font-medium text-slate-500">
                                                                    (max {batch.qtyStrips})
                                                                </span>
                                                            )}
                                                        </>
                                                    );
                                                })()}
                                            </div>
                                        </div>
                                    );
                                })}
                            </div>
                        </div>

                        {/* Right Column: Qty & Discount */}
                        <div className="flex-1 flex flex-col gap-4">
                            <div className="flex gap-4">
                                <div>
                                    <label className="text-[10px] font-bold text-blue-700 uppercase tracking-wider block mb-1">
                                        Qty ({hasLoose ? 'Strips' : (canonicalPackType || 'Unit')})
                                    </label>
                                    <Input 
                                        ref={qtyInputRef}
                                        type="number" 
                                        min="0" 
                                        data-testid="inline-qty-strips"
                                        value={qtyStrips}
                                        onChange={(e) => setQtyStrips(e.target.value)}
                                        onKeyDown={handleKeyDown}
                                        onFocus={(e) => e.target.select()}
                                        className="w-24 border-blue-400 focus-visible:ring-blue-600 font-bold text-center"
                                    />
                                </div>
                                {hasLoose && (
                                    <div>
                                        <label className="text-[10px] font-bold text-slate-500 uppercase tracking-wider block mb-1">
                                            Loose
                                        </label>
                                        <Input 
                                            type="number" 
                                            min="0" 
                                            data-testid="inline-qty-loose"
                                            value={qtyLoose}
                                            onChange={(e) => setQtyLoose(e.target.value)}
                                            onKeyDown={handleKeyDown}
                                            onFocus={(e) => e.target.select()}
                                            className="w-16 border-slate-300 focus-visible:ring-blue-500 font-bold text-center"
                                        />
                                    </div>
                                )}
                                {saleType === 'WHOLESALE' && (
                                    <>
                                        <div>
                                            <label className="text-[10px] font-bold text-amber-600 uppercase tracking-wider block mb-1">
                                                F-Qty {hasLoose ? '(S)' : ''}
                                            </label>
                                            <Input 
                                                type="number" 
                                                min="0" 
                                                value={freeQtyStrips}
                                                onChange={(e) => setFreeQtyStrips(e.target.value)}
                                                onKeyDown={handleKeyDown}
                                                onFocus={(e) => e.target.select()}
                                                className="w-16 border-amber-300 focus-visible:ring-amber-500 font-bold text-center"
                                            />
                                        </div>
                                        {hasLoose && (
                                            <div>
                                                <label className="text-[10px] font-bold text-amber-600 uppercase tracking-wider block mb-1">
                                                    F-Loose
                                                </label>
                                                <Input 
                                                    type="number" 
                                                    min="0" 
                                                    value={freeQtyLoose}
                                                    onChange={(e) => setFreeQtyLoose(e.target.value)}
                                                    onKeyDown={handleKeyDown}
                                                    onFocus={(e) => e.target.select()}
                                                    className="w-16 border-amber-300 focus-visible:ring-amber-500 font-bold text-center"
                                                />
                                            </div>
                                        )}
                                        {saleType === 'WHOLESALE' ? (
                                            <>
                                                <div>
                                                    <label className="text-[10px] font-bold text-indigo-600 uppercase tracking-wider block mb-1">
                                                        PTR (₹)
                                                    </label>
                                                    <Input 
                                                        type="number" 
                                                        min="0"
                                                        step="0.01"
                                                        value={customPtr}
                                                        onChange={(e) => setCustomPtr(e.target.value)}
                                                        onKeyDown={handleKeyDown}
                                                        onFocus={(e) => e.target.select()}
                                                        className="w-20 border-indigo-300 focus-visible:ring-indigo-500 font-bold text-center"
                                                    />
                                                </div>
                                                <div>
                                                    <label className="text-[10px] font-bold text-indigo-600 uppercase tracking-wider block mb-1">
                                                        PTS (₹)
                                                    </label>
                                                    <Input 
                                                        type="number" 
                                                        min="0"
                                                        step="0.01"
                                                        value={customPts}
                                                        onChange={(e) => setCustomPts(e.target.value)}
                                                        onKeyDown={handleKeyDown}
                                                        onFocus={(e) => e.target.select()}
                                                        className="w-20 border-indigo-300 focus-visible:ring-indigo-500 font-bold text-center"
                                                    />
                                                </div>
                                            </>
                                        ) : (
                                            <div>
                                                <label className="text-[10px] font-bold text-indigo-600 uppercase tracking-wider block mb-1">
                                                    Rate (₹)
                                                </label>
                                                <Input 
                                                    type="number" 
                                                    min="0"
                                                    step="0.01"
                                                    value={customPtr}
                                                    onChange={(e) => setCustomPtr(e.target.value)}
                                                    onKeyDown={handleKeyDown}
                                                    onFocus={(e) => e.target.select()}
                                                    className="w-20 border-indigo-300 focus-visible:ring-indigo-500 font-bold text-center"
                                                />
                                            </div>
                                        )}
                                    </>
                                )}
                                <div>
                                    <div className="flex items-center justify-between mb-1 gap-2">
                                        <label className="text-[10px] font-bold text-blue-700 uppercase tracking-wider block">
                                            Discount
                                        </label>
                                        <div className="flex bg-blue-100/50 rounded items-center overflow-hidden border border-blue-200">
                                            <button 
                                                type="button"
                                                onClick={() => {
                                                    setDiscountType('percentage');
                                                    setDiscountValue('0');
                                                }}
                                                className={cn("px-1.5 py-[1px] text-[9px] font-bold transition-colors", discountType === 'percentage' ? "bg-blue-600 text-white" : "text-blue-700 hover:bg-blue-200")}
                                            >
                                                %
                                            </button>
                                            <button 
                                                type="button"
                                                onClick={() => {
                                                    setDiscountType('amount');
                                                    setDiscountValue('0');
                                                }}
                                                className={cn("px-1.5 py-[1px] text-[9px] font-bold transition-colors", discountType === 'amount' ? "bg-blue-600 text-white" : "text-blue-700 hover:bg-blue-200")}
                                            >
                                                ₹
                                            </button>
                                        </div>
                                    </div>
                                    <Input 
                                        type="number" 
                                        min="0"
                                        max={discountType === 'percentage' ? "100" : undefined}
                                        value={discountValue}
                                        onChange={(e) => setDiscountValue(e.target.value)}
                                        onKeyDown={handleKeyDown}
                                        onFocus={(e) => e.target.select()}
                                        className="w-24 border-blue-400 focus-visible:ring-blue-600 font-bold text-center text-blue-700"
                                    />
                                </div>
                            </div>

                            {/* Profitability Footer */}
                            <div className="mt-auto bg-white p-3 rounded border border-slate-200 flex justify-between items-center shadow-sm">
                                {showMargin && (
                                    <div className="flex gap-6">
                                        <div>
                                            <div className="text-[9px] font-bold text-slate-400 uppercase">Est. Cost</div>
                                            <div className="text-sm font-semibold text-slate-600">₹{totalCost.toFixed(2)}</div>
                                        </div>
                                        <div>
                                            <div className="text-[9px] font-bold text-slate-400 uppercase">Margin</div>
                                            <div className={cn("text-sm font-bold", isLowMargin ? "text-amber-600" : "text-emerald-600")}>
                                                ₹{marginAmount.toFixed(2)} ({marginPct.toFixed(1)}%)
                                            </div>
                                        </div>
                                    </div>
                                )}
                                <div className="text-right ml-auto">
                                    <div className="text-[10px] font-bold text-slate-400 uppercase">Sell Amount</div>
                                    <div className="text-2xl font-black text-slate-800">
                                        ₹{sellAmount.toFixed(2)}
                                    </div>
                                </div>
                            </div>

                            {isNegativeMargin && (
                                <div className="flex items-center gap-1.5 text-xs font-bold text-red-600 mt-1">
                                    <AlertTriangle className="w-4 h-4" /> Loss-making sale: selling below cost price.
                                </div>
                            )}
                            {isDiscountInvalid && (
                                <div className="flex items-center gap-1.5 text-xs font-bold text-red-600 mt-1">
                                    <AlertTriangle className="w-4 h-4" /> Discount must be between 0 and 100%.
                                </div>
                            )}
                            {isQtyZero && (
                                <div className="flex items-center gap-1.5 text-xs font-bold text-red-600 mt-1">
                                    <AlertTriangle className="w-4 h-4" /> Quantity must be greater than 0.
                                </div>
                            )}
                            {exceedsStock && (
                                <div className="flex items-center gap-1.5 text-xs font-bold text-amber-600 mt-1">
                                    <AlertTriangle className="w-4 h-4" /> Warning: Qty exceeds available stock.
                                </div>
                            )}
                        </div>
                    </div>
                    
                    {/* Action Buttons (Rendered last for correct Tab order, positioned top-right) */}
                    <div className="absolute top-4 right-4 flex gap-2">
                        <button 
                            onClick={onRemove}
                            className="px-3 py-1.5 text-xs font-bold text-red-600 bg-red-100 hover:bg-red-200 rounded flex items-center gap-1 transition-colors"
                        >
                            <Trash2 className="w-3.5 h-3.5" /> Remove
                        </button>
                        <button 
                            onClick={onCancel}
                            className="px-3 py-1.5 text-xs font-bold text-slate-600 bg-slate-200 hover:bg-slate-300 rounded flex items-center gap-1 transition-colors"
                        >
                            <X className="w-3.5 h-3.5" /> Cancel
                        </button>
                        <button 
                            onClick={commitSave}
                            disabled={!isValid}
                            className="px-4 py-1.5 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 disabled:bg-slate-400 rounded flex items-center gap-1 shadow-sm transition-colors"
                        >
                            <Check className="w-3.5 h-3.5" /> Save [Enter]
                        </button>
                    </div>
                </div>
            </td>
        </tr>
    );
}
